"""情绪与节奏引擎：心情惯性、拟人打字延迟、现场生成一句话。

情绪存在 `GLOBAL`（运行状态）里，本模块只负责「怎么演进、怎么表现」；
运行状态 需要读心情时用延迟导入，避免两个模块互相 import。

心情规则：
  - angry / ignored 都带截止时间，到点自然回落 normal，不会硬清零
  - 管理员主动来找 = 被哄，立刻回 normal
"""

import threading
import time

from core.framework.runtime_state import ( GLOBAL, _data_path, cfg_get, log,
                           yaml_dump, yaml_load)


# ---------------------------------------------------------------- 心情卡

# 情绪单独存一张卡：情绪.yaml（不再塞进 全局.yaml）
MOOD_PATH = _data_path("情绪状态.yaml")
_MOOD = {"mood": "normal", "reason": "", "since": 0.0, "until": 0.0}

# ---- 多维情绪：情绪是推力，不是指示灯 ----------------------------------
# 以前只有 mood=angry/ignored 一个开关，它只在提示词里加一句"你还在生气"——
# 面板上写着「不开心」，可她说话、说不说、说多长，一个字都没变。那就是指示灯。
# 下面这几根柱子会真的驱动行为：累、闷 → 话变短、少开口；开心、好奇、吃醋 → 想开口。
# 每根自己退烧（每小时回 25，见 feels()），不会一直挂在脸上。
# 十根柱子照 github.com/zxl176463834/dsh-emotion-state（开源的那套「会衰减、会欠账」）来：
# 每根 = 基线 + 半衰期（分钟）。不动的会自己回基线——开心掉得快、难过掉得慢、惊讶一闪就没。
# 它写进「设计红线」的两条也照搬：
#   ① 疲惫不半衰、只线性恢复，而且**只能拖慢别的情绪的衰减**，不能直接改它们的数值；
#      否则会滑成「难过 → 更累 → 更难过」的螺旋（我上一版就踩了：情绪被刷到 80+，
#      「想说话」直接被压成 0，一整天没主动开口）。
#   ② 组合情绪只决定语气和驱动，**不许把「我嫉妒了」这种名字念出来**——一念就成了台词。
FEEL_DEFS = {
    "好奇": (0, 90),    # 没有基线：待机给它涨，聊天时由判定给
    "开心": (25, 90),
    "担心": (10, 210),
    "难过": (5, 240),
    "无聊": (5, 90),
    "疲惫": (0, 0),     # 线性 -2/30 分钟；睡满一觉清零
    "吃醋": (0, 210),
    "生气": (0, 90),
    "惊讶": (0, 15),    # 瞬时：一次跳 40~80，一会儿就没了
    "压力": (0, 0),     # 别的根往上走时汇进来；自己 -1/30 分钟
}
_FEELS = {k: v[0] for k, v in FEEL_DEFS.items()}
_FEELS_TS = {"t": 0.0}


def _feels_load():
    doc = yaml_load(MOOD_PATH, {}) or {}
    if not isinstance(doc, dict):
        return
    raw = doc.get("feels") or {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k not in FEEL_DEFS:
                continue
            try:
                _FEELS[k] = float(v or 0.0)
            except (TypeError, ValueError):
                _FEELS[k] = FEEL_DEFS[k][0]
    try:
        _FEELS_TS["t"] = float(doc.get("feels_ts") or 0.0)
    except (TypeError, ValueError):
        _FEELS_TS["t"] = 0.0


def _feels_save():
    doc = yaml_load(MOOD_PATH, {}) or {}
    doc = doc if isinstance(doc, dict) else {}
    doc["feels"] = {k: round(v, 1) for k, v in _FEELS.items()}
    doc["feels_ts"] = _FEELS_TS["t"]
    yaml_dump(MOOD_PATH, doc)


def feels():
    """当前各根情绪（0~100），带自然衰减：不动的会自己回基线。"""
    now = time.time()
    t0 = _FEELS_TS["t"] or now          # 第一次读：从现在算起，别把存的值一口气吹没
    minutes = max(0.0, (now - t0) / 60.0)
    if minutes > 0:
        # 疲惫只拖慢别人的衰减（红线①），自己线性恢复
        slow = 1.0 + float(_FEELS.get("疲惫", 0.0)) / 150.0
        快慢 = max(0.1, float(cfg_get("情绪引擎.情绪.凉得快慢")))      # 半衰期倍数：调大凉得快
        恢复 = float(cfg_get("情绪引擎.情绪.疲惫恢复"))               # 疲惫每 30 分钟回多少
        for k, (base, half) in FEEL_DEFS.items():
            v = float(_FEELS.get(k, base))
            if half > 0:
                v = base + (v - base) * (0.5 ** (minutes / (half * slow / 快慢)))
            elif k == "疲惫":
                v = v - 恢复 * minutes / 30.0
            elif k == "压力":
                v = v - 1.0 * minutes / 30.0
            _FEELS[k] = max(0.0, min(100.0, v))
        _FEELS_TS["t"] = now
    out = {k: round(float(_FEELS.get(k, FEEL_DEFS[k][0])), 1) for k in FEEL_DEFS}
    return out


# 同类事件短时间内反复来会递减（CC-emotion-plugin 的做法：一件事连环来，不该一加再加）
_RECENT_FEEL = {}


def feel(name, delta, why=""):
    """推一下某根柱子：软饱和 + 同类递减。

    - 惊讶可以一次跳 40~80，别的根一步最多 ±12；
    - 越接近 100 涨得越慢（软饱和）：一句夸奖不会顶格，也不会三句话就把人夸满；
    - 同一根柱子半小时内被反复推，增量对半砍（同一件事连环来，感受会钝）。
    """
    if name not in FEEL_DEFS:
        return 0.0
    feels()                             # 先把之前的衰减算掉
    d = float(delta)
    lim = 80.0 if name == "惊讶" else 12.0
    d = max(-lim, min(lim, d))
    old = _FEELS[name]
    if d > 0:
        d *= max(0.15, 1.0 - (old / 100.0) ** 1.5)     # 软饱和
        now = time.time()
        hits = [t for t in _RECENT_FEEL.get(name, []) if now - t < 1800]
        if hits:
            d *= 0.5 ** min(3, len(hits))              # 同类递减（最多砍到 1/8）
        hits.append(now)
        _RECENT_FEEL[name] = hits[-6:]
    _FEELS[name] = max(0.0, min(100.0, old + d))
    # 别的根往上走，压力跟着汇进来（它自己不感受，是别人撑出来的）
    if d > 0 and name != "压力":
        _FEELS["压力"] = min(100.0, _FEELS.get("压力", 0.0) + d * 0.3)
    _FEEL_TS_SAVE()
    if abs(_FEELS[name] - old) >= 5:
        log("[情绪] %s %+.0f → %.0f（%s）"
            % (name, _FEELS[name] - old, _FEELS[name], why or "没写原因"))
    return _FEELS[name]


def _FEEL_TS_SAVE():
    _FEELS_TS["t"] = time.time()
    _feels_save()


# 组合情绪：两根都过线才成立，只决定语气走向，不报名字（红线②）
COMBOS = (
    ("嫉妒", {"吃醋": 40, "难过": 40}, 0),
    ("心疼", {"担心": 28, "难过": 28}, 0),
    ("委屈", {"难过": 28, "生气": 28}, 0),
    ("甜", {"开心": 35}, 80),
    ("撒娇", {"难过": 28}, 80),
    ("烦躁", {"疲惫": 40, "生气": 28}, 0),
    ("麻木", {"疲惫": 40, "无聊": 30}, 0),
    ("来劲", {"开心": 35, "好奇": 40}, 0),
    ("赌气", {"生气": 30, "吃醋": 30}, 0),
    ("焦躁", {"压力": 30, "担心": 28}, 0),
)
# 语气往哪走——给提示词看的，不是给嘴用的
COMBO_TONE = {
    "嫉妒": "话里带刺，想问又拉不下脸问",
    "心疼": "语气软下来，想照看他两句",
    "委屈": "声音低、话短，想被哄",
    "甜": "说话轻，愿意多说两句",
    "撒娇": "语气发软，带点讨要",
    "烦躁": "短促、没耐心",
    "麻木": "平平淡淡，敷衍两句",
    "来劲": "话多，想分享",
    "赌气": "硬邦邦的，不肯先松口",
    "焦躁": "急着要个准话，反复确认",
}


def combos():
    """现在成立的是哪几种组合（只有名字，控制注入用）。"""
    f = feels()
    t = trust()
    out = []
    for name, need, gate in COMBOS:
        if gate and t < gate:
            continue
        if all(f.get(k, 0) >= v for k, v in need.items()):
            out.append(name)
    return out


def combo_tone():
    """组合合成的一句话，给提示词用：怎么说话，不许点名字。"""
    got = combos()
    if not got:
        return ""
    return "；".join("%s" % COMBO_TONE.get(n, "") for n in got if COMBO_TONE.get(n))


# ---- 信任：她会开始怀疑你说的话 ----------------------------------------
# 不是"好感度"，是"你这人说的话我信几分"。档位和门槛照开源那套：
# 交心 / 亲近 / 平常 / 收着 / 存疑 / 不信。难建易崩：涨得慢、掉得快。
TRUST_LEVELS = ((85, "交心"), (70, "亲近"), (50, "平常"),
                (30, "收着"), (20, "存疑"), (0, "不信"))
_TRUST = {"v": 60.0}


def _trust_load():
    doc = yaml_load(MOOD_PATH, {}) or {}
    if isinstance(doc, dict):
        try:
            _TRUST["v"] = float(doc.get("trust") if doc.get("trust") is not None
                               else float(cfg_get("情绪引擎.情绪.信任起手")))
        except (TypeError, ValueError):
            _TRUST["v"] = float(cfg_get("情绪引擎.情绪.信任起手"))


def trust():
    """当前信任值 0~100（默认 60：不熟但也不防着）。"""
    return float(_TRUST["v"])


def trust_level():
    """六档里她现在在哪一档。"""
    v = trust()
    for floor, name in TRUST_LEVELS:
        if v >= floor:
            return name
    return "不信"


def trust_change(delta, why=""):
    """信任加减：难建易崩——往上走打对折，往下掉加五成。"""
    old = trust()
    d = float(delta)
    d = d * 0.5 if d > 0 else d * 1.5
    _TRUST["v"] = max(0.0, min(100.0, old + d))
    doc = yaml_load(MOOD_PATH, {}) or {}
    doc = doc if isinstance(doc, dict) else {}
    doc["trust"] = round(_TRUST["v"], 1)
    yaml_dump(MOOD_PATH, doc)
    if abs(_TRUST["v"] - old) >= 3:
        log("[信任] %+.0f → %.0f（%s）" % (_TRUST["v"] - old, _TRUST["v"], why or "没写原因"))
    return _TRUST["v"]


def 说话系数():
    """这股劲决定她这条说多长：疲惫、无聊 → 短；开心、好奇 → 话多。

    接在 长度预算 上：同一句话，累的时候回得更短——状态改变输出，而不是面板上晾个数字。
    """
    f = feels()
    k = 1.0
    k += 0.25 * (f["开心"] / 100.0)
    k += 0.15 * (f["好奇"] / 100.0)
    k -= 0.35 * (f["疲惫"] / 100.0)
    k -= 0.25 * (f["无聊"] / 100.0)
    if f["生气"] >= 40 or mood_now() == "angry":
        k -= 0.15
    return max(0.45, min(1.4, k))


def 想说():
    """0~1：这会儿有多想主动开口找他。看情绪和信任，不看钟。"""
    f = feels()
    v = float(cfg_get("情绪引擎.情绪.开口基线"))
    v += 0.40 * (f["开心"] / 100.0)
    v += 0.35 * (f["好奇"] / 100.0)
    v += 0.30 * min(1.0, f["吃醋"] / 40.0)      # 吃醋满格按 40 算，比其他柱子容易满
    v -= 0.30 * (f["疲惫"] / 100.0)
    v -= 0.25 * (f["无聊"] / 100.0)
    v -= 0.20 * (f["生气"] / 100.0)
    v += (trust() - 50) / 250.0                 # 信得深就更想凑近
    if mood_now() == "angry":
        v -= 0.20
    return max(0.0, min(1.0, v))


def _mood_load():
    doc = yaml_load(MOOD_PATH, {}) or {}
    if isinstance(doc, dict):
        for key in _MOOD:
            if key in doc:
                _MOOD[key] = doc[key]
    if _MOOD.get("mood") not in ("normal", "angry", "ignored"):
        _MOOD["mood"] = "normal"


def _mood_save():
    """只改心情那四个键，别把整份卡覆盖掉。

    以前这里是 `yaml_dump(MOOD_PATH, dict(_MOOD))` —— 一份只含 mood/reason/since/until
    的新文档整个写回去，于是同一张卡上的 feels / feels_ts（还有 trust）全被抹掉：
    面板「她现在」那张卡上的各个情绪数值就是这么做没的（2026-11-22 21:24 那次改心情之后
    文件里只剩四个键）。心情一到期回落（mood_now）也会走这里，所以得先读再合并。
    """
    doc = yaml_load(MOOD_PATH, {}) or {}
    doc = doc if isinstance(doc, dict) else {}
    doc.update(_MOOD)
    yaml_dump(MOOD_PATH, doc)


_JUDGE = {"at": 0.0, "mood": "", "busy": False, "gen": 0}   # 模型判断的心情缓存
_JUDGE_LOCK = threading.Lock()


def _judge_clear():
    """心情被显式改写（set_mood / cheer_up / 到期回落）时，作废模型判断缓存，
    下一次 mood_now 立刻按新的 _MOOD 重新问，别让旧判断压住「被哄立刻回 normal」。
    同时把代次 +1：清缓存前已经在路上的那次模型问话，结果回来也不算数。"""
    with _JUDGE_LOCK:
        _JUDGE["at"] = 0.0
        _JUDGE["mood"] = ""
        _JUDGE["gen"] = int(_JUDGE.get("gen") or 0) + 1


def _心情判断扫(代):
    """后台问一次模型「现在心情怎样」，结果写进 _JUDGE 缓存。

    模型判断是热路径（situation/说话系数/想说 每条消息都要读）——
    以前在这里同步问模型，中转站抖一下一个请求能挂 60 秒，主进程等 30 秒就
    宿主超时，整条消息的「判断接否」阶段直接崩掉（2026-12-16 15:13 那一串）。
    现在热路径只读缓存，缓存过期才在后台问一次。
    """
    try:
        from core.framework.model_judge import _query
        情 = feels()
        现在 = _MOOD.get("mood") or "normal"
        data = _query(
            "你现在的心情是「%s」（%s），各情绪量表：%s。此刻感觉怎样？"
            % (现在, _MOOD.get("reason") or "无特别原因",
               "、".join("%s=%.0f" % (k, v) for k, v in 情.items())),
            '{"mood": "normal|angry|ignored", "reason": "一句话"}',
            max_tokens=60)
        if isinstance(data, dict) and data.get("mood") in ("normal", "angry", "ignored"):
            用 = False
            with _JUDGE_LOCK:
                if _JUDGE["gen"] == 代:
                    _JUDGE["mood"] = str(data["mood"])
                    用 = True
            if 用:
                log("[情绪] 模型判断心情：%s（%s）"
                    % (data["mood"], data.get("reason") or "没写原因"))
    except Exception as e:                        # noqa: BLE001
        log("[情绪] 模型判断心情失败: %s" % e)
    finally:
        with _JUDGE_LOCK:
            if _JUDGE["gen"] == 代:
                _JUDGE["at"] = time.time()      # 失败也记时间：一个间隔只问一次，别刷屏
            _JUDGE["busy"] = False


def mood_now():
    """当前心情；到期的情绪自然回落，不做「每天重置」。

    「预设」档：按 凉得快慢/疲惫恢复/开口基线 那几个数字算（可预测、省一次调用）。
    「模型判断」档：问模型「现在心情怎样」，结果按 判断间隔分钟 缓存，
    过期在后台刷新，热路径不等模型。
    """
    if _MOOD.get("mood") != "normal" and time.time() > (_MOOD.get("until") or 0.0):
        _MOOD.update(mood="normal", reason="", until=0.0)
        _mood_save()
        _judge_clear()
    现在 = _MOOD.get("mood") or "normal"
    try:
        from core.framework.runtime_state import 是预设
        if 是预设("情绪引擎"):
            return 现在
        间隔 = float(cfg_get("情绪引擎.情绪.判断间隔分钟")) * 60.0
        with _JUDGE_LOCK:
            缓存 = _JUDGE.get("mood") or ""
            代 = int(_JUDGE.get("gen") or 0)
            该问 = ((time.time() - float(_JUDGE.get("at") or 0.0)) >= 间隔
                    and not _JUDGE.get("busy"))
            if 该问:
                _JUDGE["busy"] = True
        if 该问:
            threading.Thread(target=_心情判断扫, args=(代,), daemon=True,
                             name="mood-judge").start()
        if 缓存:
            return 缓存
    except Exception:                             # noqa: BLE001
        pass
    return 现在


def set_mood(mood, minutes=120, reason=""):
    """设置心情，并给它一个自然衰减的期限。"""
    now = time.time()
    _MOOD.update(mood=mood, reason=reason, since=now, until=now + minutes * 60)
    _mood_save()
    _judge_clear()
    log("[情绪] %s（%s），预计 %.0f 分钟后自然平复"
        % (mood, reason or "无特别原因", minutes))


def cheer_up(why="老主顾来了"):
    """被哄：立刻恢复正常，并清掉吃醋待办。"""
    if _MOOD.get("mood") == "normal":
        return False
    _MOOD.update(mood="normal", reason="", until=0.0)
    _mood_save()
    _judge_clear()
    log("[情绪] %s，情绪恢复正常" % why)
    return True


_mood_load()
_feels_load()
_trust_load()




_LAST_PHASE = {}          # 上一次算出来的阶段：用来抓"刚闲下来"这一刻


def situation():
    """一次算出她此刻的完整状态：做事阶段、心情、冷却、牵挂。"""
    from core.framework.extension_api import 模块 as _扩展模块_370
    current_activity = getattr(_扩展模块_370('生活现场'), 'current_activity')
    wind_down_now = getattr(_扩展模块_370('生活现场'), 'wind_down_now')

    act = current_activity() or {}
    title = str(act.get("title") or "")
    wind_down = bool(wind_down_now())
    # 睡没睡由作息卡自己带的标记说了算，不再靠标题里有没有「睡」字
    if act.get("sleep"):
        phase = "sleep"
    elif act.get("busy"):
        phase = "busy"
    else:
        phase = "free"

    # 刚闲下来（睡/忙/收尾 → 闲）这一刻，把当时该接没接的话补回去：只触发一次，不轮询
    state = "wind_down" if (wind_down and phase == "free") else phase
    prev_phase = _LAST_PHASE.get("v")
    _LAST_PHASE["v"] = state
    if prev_phase in ("sleep", "busy", "wind_down") and state == "free":
        try:
            from core.framework.extension_api import 模块 as _扩展模块_389
            reply_pending = getattr(_扩展模块_389('定时维护'), 'reply_pending')
            threading.Thread(target=reply_pending, daemon=True,
                             name="reply-pending").start()
        except Exception as e:                        # noqa: BLE001
            log("[未读] 触发读消息失败: %s" % e)

    now = time.time()
    acfg = cfg_get("情绪引擎.arbiter")
    last_private = (GLOBAL.get("last_private") or 0.0)
    last_group = (GLOBAL.get("last_group") or 0.0)
    lock_until = (GLOBAL.get("lock_until") or 0.0)
    cold_minutes = float(acfg["private_cold_minutes"] or 0)
    hot_minutes = float(acfg["group_hot_minutes"] or 0)
    recent_minutes = float(acfg["recent_chat_minutes"] or 0)

    if phase == "sleep":
        reply_mode = "silent"        # 睡着就装死，被吵醒只怼一句
    elif phase == "busy":
        reply_mode = "terse"         # 忙就只能一句话，不许展开、不许追问
    elif wind_down:
        reply_mode = "terse"         # 已经钻被窝了，回话也别长篇大论
    else:
        reply_mode = "normal"

    # 宿主进程里 GLOBAL 是主进程的远程代理，GLOBAL.get("pending") 的元素也是代理；
    # 把代理塞进返回值会让 编值或引用 退化成「返回句柄」，调用方 situation().get("phase")
    # 就成了对远程 dict.get 代理再取 .get → 'builtin_function_or_method' object has no attribute 'get'。
    # pending 只是快照诊断字段（待办明细由 生活现场.pending_all 单独提供），过不了线就给空列表，
    # 保证 situation() 整个返回值始终是能过线的纯数据。
    try:
        pend = list(GLOBAL.get("pending") or [])
        from core.framework.plugin_rpc import 编值
        编值(pend)
    except Exception:                                  # noqa: BLE001
        pend = []

    return {
        "phase": phase,
        "wind_down": wind_down,
        "reply_mode": reply_mode,
        "activity": title,
        "mood": mood_now(),
        "locked": now < lock_until,
        "lock_left": int(max(0.0, lock_until - now) / 60),
        "private_cold": None if not last_private else int((now - last_private) / 60),
        "group_hot": None if not last_group else int((now - last_group) / 60),
        "private_cold_enough": bool(last_private) and (now - last_private) >= cold_minutes * 60,
        "group_active": bool(last_group) and (now - last_group) <= hot_minutes * 60,
        "recent_chat": bool(last_private) and (now - last_private) < recent_minutes * 60,
        "pending": pend,
        "ts": now,
    }


# ---------------------------------------------------------------- 打字延迟

def reply_delay_seconds(reply, incoming=""):
    """这条回复该等多久——由模型估。"""
    cfg = cfg_get("出话.delay")
    cap = float(cfg["max"] or 0)

    from core.framework.model_judge import delay_seconds
    return delay_seconds(reply, incoming, cap=cap or 90.0)


def reply_delay(reply, incoming=""):
    """返回该停顿的秒数（不睡——睡由主进程做，避免占着宿主 RPC 超过 30s 超时）。"""
    if not cfg_get("出话.delay.enable"):
        return 0.0
    try:
        return float(reply_delay_seconds(reply, incoming) or 0.0)
    except Exception:                             # noqa: BLE001
        return 0.0


def human_pause(reply, incoming=""):
    """真的 sleep 一会儿，模拟打字。

    开关和上限都在 平台配置.yaml 的 出话.delay 段（2026-11-30 出话规矩
    从这里搬到平台配置）。以前读的 情绪引擎.reply_delay.enable 是老键名，
    配置里早就没有了 —— cfg_get 缺键当场抛 KeyError，整条回复跟着崩
    （2026-12-01 私聊不回就是这么来的：human_pause 一崩，话还没发就死了）。
    """
    if not cfg_get("出话.delay.enable"):
        return
    time.sleep(reply_delay_seconds(reply, incoming))


# ---------------------------------------------------------------- 现场生成

def _said_recent(limit=6):
    """最近说过的话（落盘在 global_state，重启也不会重复昨晚那句）。

    宿主进程里 GLOBAL 是主进程的 RPC 代理，直接遍历它的 list 字段拿到的是
    代理元素，str(x) 会变成代理字符串并写回污染主进程去重表，读写走纯值接口。
    """
    try:
        from core.framework.runtime_state import 说过快照
        rows = 说过快照()
    except Exception:                                  # noqa: BLE001
        rows = [str(x) for x in (GLOBAL.get("said_recent") or [])]
    lines = [str(x) for x in rows if str(x).strip()]
    return lines[-limit:]


def _remember_said(line):
    lines = _said_recent(limit=200)
    if line and line not in lines:
        lines.append(line)
    try:
        from core.framework.runtime_state import 存说过
        存说过(lines[-200:])
    except Exception:                             # noqa: BLE001
        pass


def compose(instruction, max_tokens=60, temperature=0.9, avoid_repeat=True,
            context=None):
    """让模型现写一句话。写不出来就返回空串，调用方据此干脆不说。

    所有"说出来"的内容都该走这里，绝不用写死的台词池——
    接 AI 就是为了像真人聊天，念固定句子一眼就能看出是死程序。
    同一个情境下模型容易给出同一句话（"大半夜发什么消息还让不让人睡"），
    所以这里把最近说过的几句塞进提示词，撞车了就再要一次。

    context 传最近的对话（[{"role","content"}...]）：现场编的话如果不知道刚才聊了什么，
    就会和自己前后矛盾——比如刚催人家快去上班，转头又吃醋"上班和我谁重要"。
    """
    try:
        from core.framework.brain import llm_quick          # 延迟导入，避免循环
        from channels.message_channel import tidy_text
    except Exception:                             # noqa: BLE001
        return ""

    # 模板两个 %s：「你是谁」+「这次要她说什么」。以前只传 instruction，
    # 第一个 %s 永远空着 → TypeError: not enough arguments for format string →
    # 整轮 compose 全废（[待回复] 补话出错 就是这个，2026-12-04 08:00）。
    try:
        from core.framework.runtime_state import persona_name
        谁 = persona_name() or "她"
    except Exception:                             # noqa: BLE001
        谁 = "她"
    prompt = ("你是谁：你是「%s」，人称灰之魔女，毒舌、自恋、爱钱、嘴硬心软。"
              "说话短，不用客服腔，不喊「您好」，不说场面话。"
              "没根据的事一件都别编——他没说过没做过的别说（「刚不是赶着走吗」这种都不行），"
              "你自己没做过的也别说；上下文里没有的事就别提。\n\n"
              "%s\n\n只输出这一句话本身：不要引号、不要解释、不要换行。"
              % (谁, instruction))
    # 同一个话题常常聊十几条，只看最后几句会丢掉话题开头，这里按配置多带一些
    keep = max(2, int(cfg_get("context_messages")))
    conv = []
    for msg in (context or [])[-keep:]:
        if not isinstance(msg, dict) or not str(msg.get("content") or "").strip():
            continue
        who = "对方" if msg.get("role") == "user" else "你"
        conv.append("%s：%s" % (who, str(msg.get("content")).replace("\n", " ")))
    if conv:
        prompt += ("\n\n你们刚才的对话：\n" + "\n".join(conv) +
                   "\n\n说话要和上面**你自己说过的话**保持一致，不能前后矛盾；"
                   "刚让对方去忙、去上班，转头就别拿这件事吃醋；"
                   "也不要问「X 和我谁更重要」这种话。")
    said = _said_recent() if avoid_repeat else []
    if said:
        prompt += ("\n下面这些是你最近已经说过的，不要重复，也别只换一两个字：\n- "
                   + "\n- ".join(said))

    def ask(extra=""):
        try:
            try:                                  # 说话照她自己攒的经验来；经验块放最前，前缀缓存才吃得到
                from core.framework.extension_api import 模块 as _扩展模块_538
                _lp = getattr(_扩展模块_538('记忆学习'), 'learning_prompt')
                _lessons = (_lp() or "") if _lp else ""
                _p = (_lessons + "\n" if _lessons else "") + prompt + extra
            except Exception:                     # noqa: BLE001
                _p = prompt + extra
            text = llm_quick(_p, max_tokens=max_tokens,
                                  temperature=temperature) or ""
        except Exception as e:                    # noqa: BLE001
            log("[生成] 失败，这条不说: %s" % e)
            return ""
        text = tidy_text(text)
        text = str(text).strip().strip("\"'“”「」")
        return text.split("\n")[0].strip()

    text = ask()
    if text and said and text in said:
        text = ask("\n换一种完全不同的说法：句式、开头、骂人的角度都要换。")
        if text in said:
            text = ""
    if not text:
        # 模型写不出来就不说：绝不退备用句、不念稿
        log("[生成] 没写出来，这条跳过")
        return ""
    if text:
        _remember_said(text)
    return text


def _注册能力():
    try:
        from core.framework.capability import 注册能力
        注册能力("情绪.human_pause", human_pause)
        注册能力("情绪.reply_delay", reply_delay)
        注册能力("情绪.situation", situation)
        注册能力("情绪.说话系数", 说话系数)
        注册能力("情绪.compose", compose)
        注册能力("情绪.feel", feel)
        注册能力("情绪.feels", feels)
        注册能力("情绪.combo_tone", combo_tone)
        注册能力("情绪.trust_change", trust_change)
        注册能力("情绪.trust_level", trust_level)
        注册能力("情绪.cheer_up", cheer_up)
        注册能力("情绪.set_mood", set_mood)
        注册能力("情绪.mood_now", mood_now)
        # UI Schema：插件自己定义 UI，框架只负责加载和显示
        注册能力("情绪引擎.ui_schema", {
            "段": [
                {
                    "标题": "这几件小功能",
                    "类型": "chips",
                    "数据源": "项",
                    "字段": {"名": "名", "状态": "开"}
                },
                {
                    "标题": "她什么滋味",
                    "类型": "text",
                    "数据源": "心情",
                    "字段": {"文本": "原因"}
                },
                {
                    "标题": "",
                    "类型": "pill",
                    "数据源": "心情",
                    "字段": {"文本": "心情", "级别": "心情"}
                },
                {
                    "标题": "",
                    "类型": "progress",
                    "数据源": "心情.感觉",
                    "字段": {"名": "名", "值": "值"}
                }
            ]
        })
    except Exception:            # noqa: BLE001
        pass


_注册能力()
