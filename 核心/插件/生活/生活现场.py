"""生活现场：她此刻的处境——心里挂着什么、屏幕上看到什么，以及给提示词的那一包。

分工（按"谁管那张卡"来分，不再按概念拆）：
  · 作息与发生的事  日程管理.py    作息卡（作息状态.yaml）里的 blocks / events / carry
  · 目的            本模块         目的状态.yaml
  · 屏幕所见        本模块         屏幕所见.yaml
  · 闸门/打包       本模块         phase() / is_sleep() / sleep_note() / life_bundle()

**生活化的上下文只从 life_bundle() 出，睡着时整包为空。**
"""

import hashlib
import random
import time

from 核心.框架.运行状态 import _data_path, cfg_get, log, yaml_dump, yaml_load




#### 承诺账本 ####
# 「花一句答应，说了没做都算数」：她自己松口答应的事、他答应她的事，各记一笔。
# 到点没做先欠 1 分，再没做翻倍 2 → 4 → 8（封顶 8）——不第一次就气，
# 因为人不是那样的：第一次提醒，第二次记住，第三次才真的不高兴。
# 以前这些只在上下文里飘着，想不起来就等于没这回事。

PLEDGE_PATH = _data_path("承诺状态.yaml")
# 只有这几类才算承诺：说了时间，又说要给她/帮他做点什么
PLEDGE_TIME = ("等下", "待会", "一会儿", "回头", "明天", "后天", "今晚", "晚上",
               "过两天", "下次", "马上", "这几天", "周末")
PLEDGE_ACT = ("给你", "帮你", "带你", "帮我", "帮你画", "画", "查", "写", "找", "发",
              "问问", "弄", "做", "带", "讲", "改", "修")
_PLEDGE = {"mine": [], "his": []}


def _pledge_load():
    doc = yaml_load(PLEDGE_PATH, {}) or {}
    if isinstance(doc, dict):
        for k in ("mine", "his"):
            rows = doc.get(k)
            if isinstance(rows, list):
                _PLEDGE[k] = [r for r in rows if isinstance(r, dict)]


def _pledge_save():
    yaml_dump(PLEDGE_PATH, {"mine": _PLEDGE["mine"], "his": _PLEDGE["his"]})


def pledge_scan(text, whose="mine"):
    """一句话里像是在答应一件有具体时间点的事，就记一笔（同一件事不重复记）。"""
    body = " ".join(str(text or "").split())
    if not body or len(body) > 200:
        return None
    if whose not in _PLEDGE:
        return None
    if not any(w in body for w in PLEDGE_TIME):
        return None
    if not any(w in body for w in PLEDGE_ACT):
        return None
    # 「明天」「回头」这类相对时间，先记个大概到期：12 小时内算今天，其余明天
    now = time.time()
    due = now + (6 * 3600 if any(w in body for w in ("等下", "待会", "一会儿", "马上"))
                 else 20 * 3600)
    for r in _PLEDGE[whose]:
        if not r.get("done") and body[:20] in str(r.get("what") or ""):
            return None
    _PLEDGE[whose].append({"what": body[:80], "made": now, "due": due,
                           "done": False, "owed": 0, "note": ""})
    _PLEDGE[whose] = _PLEDGE[whose][-40:]
    _pledge_save()
    log("[承诺] 记一笔（%s）：%s" % ("她自己" if whose == "mine" else "他", body[:40]))
    return body[:80]


def pledge_done(whose="mine", word=""):
    """兑现了：把最像的那条划掉。"""
    hit = None
    for r in _PLEDGE.get(whose, []):
        if r.get("done"):
            continue
        if not word or word[:10] in str(r.get("what") or ""):
            hit = r
            break
    if hit:
        hit.update(done=True, done_ts=time.time())
        _pledge_save()
    return bool(hit)


def pledge_check():
    """到点没做的结一次账：欠分翻倍，攒够才记到她情绪上。

    返回这轮结出来的欠账条数（给日志用）。
    """
    now = time.time()
    left = 0
    for whose, rows in _PLEDGE.items():
        for r in rows:
            if r.get("done"):
                continue
            due = float(r.get("due") or 0)
            if not due or now < due:
                continue
            owed = int(r.get("owed") or 0)
            # 每过一个到期周期没做，欠分翻倍：1 → 2 → 4 → 8，8 封顶
            owed = 1 if owed <= 0 else min(8, owed * 2)
            r["owed"] = owed
            r["due"] = now + 20 * 3600      # 下一次结算放到明天
            left += 1
            if owed >= 8:                   # 攒够了：这才真的不高兴
                try:
                    from 核心.插件.情绪.情绪引擎 import feel as _feel
                    _feel("闷" if whose == "mine" else "吃醋", 30, "欠账攒够了")
                except Exception:           # noqa: BLE001
                    pass
            if whose == "his":              # 他答应了没做：信任跟着掉
                try:
                    from 核心.插件.情绪.情绪引擎 import trust_change as _tc
                    _tc(-10, "他答应的事没做：%s" % str(r.get("what") or "")[:20])
                except Exception:           # noqa: BLE001
                    pass
        _PLEDGE[whose] = [r for r in rows
                          if (now - float(r.get("made") or 0)) < 14 * 86400]
    if left:
        _pledge_save()
    return left


def pledge_block(who="his"):
    """把还欠着的账摆成一句话，给提示词用（他回来时她自己念一句）。"""
    rows = [r for r in _PLEDGE.get(who, []) if not r.get("done") and int(r.get("owed") or 0) > 0]
    if not rows:
        return ""
    rows.sort(key=lambda r: int(r.get("owed") or 0), reverse=True)
    if who == "his":
        head = "【他还欠着的】他之前答应过、到这会儿还没做的："
    else:
        head = "【你自己欠着的】你答应过、还没做的："
    return head + "\n" + "\n".join(
        "- %s（欠 %d 分）" % (str(r.get("what") or "")[:60], int(r.get("owed") or 0))
        for r in rows[:3])


_pledge_load()


#### 睡着时被消息吵 ####

PRESSURE = {"date": "", "score": 0.0, "awake_until": 0.0}

# 只有点名才涨紧急度：群里闲聊不加分
WEIGHT_QUOTE = 2.0        # 引用了她的话
WEIGHT_AT = 3.0           # 点名 @
WEIGHT_PRIVATE = 3.0      # 私聊（睡着时被砸）
WEIGHT_BUSY = 2.0         # 她在忙（没睡，只是腾不出手）—— 比"睡着被吵醒"轻一档，
                          # 但走的是**同一套**紧张度概率闸，不再每条都回


def pressure_check(weight=WEIGHT_AT, 保持清醒秒=900, 基准=0.08, 斜率=0.09, 封顶=0.95):
    """睡着或忙着的时候又被点名：攒的紧急度越高，越可能去看一眼。

    `保持清醒秒`：这次看了之后，接下来多久内「再看」不用掷骰子。
    睡着用默认 900（醒了这 15 分钟里的话都接得住）；忙着传 0 —— 忙是**每条都重新掷**
    （真忙的人不会因为回了一句，后面半小时的消息就条条都接）。
    `基准 / 斜率 / 封顶`：概率曲线 p = min(封顶, 基准 + 斜率 × 累计分)。
    睡着用默认（8%/分/95%）；忙着用更低的一档（5%/6%/60%）——理由同上：
    一天两段「忙」加起来八小时，用睡着的曲线等于忙时也在热聊。

    只有点名算数——引用了她的话 +2、点名 @ +3、私聊 +3；群里闲聊不加分。
    分值按天累计，命中一次就把分值清零并保持清醒 15 分钟——
    说明这波消息已经处理过了，别拿旧账继续催。
    返回 True 表示这次看了（照常处理），False 表示还没到那个份上。
    """
    now = time.time()
    today = time.strftime("%Y-%m-%d")
    if PRESSURE["date"] != today:
        PRESSURE["date"] = today
        PRESSURE["score"] = 0.0
        PRESSURE["awake_until"] = 0.0
    PRESSURE["score"] += float(weight or 1.0)
    if now < PRESSURE["awake_until"]:
        return True                       # 刚看过，这一阵别装睡
    p = min(float(封顶), float(基准) + float(斜率) * PRESSURE["score"])
    if random.random() < p:
        log("[紧急] 累计 %.0f 分，看了消息，概率 %.0f%%，保持清醒 15 分钟"
            % (PRESSURE["score"], p * 100))
        PRESSURE["score"] = 0.0
        # ⚠️ 别写成 `保持清醒秒 or 900`：传 0（忙着要每条重掷）会被 `or` 吃掉变成 900，
        #    于是一整天两段「忙」里只要掷中一次，后面 15 分钟每条都回 —— 忙又白设了。
        PRESSURE["awake_until"] = now + (900.0 if 保持清醒秒 is None else float(保持清醒秒))
        return True
    log("[紧急] 累计 %.0f 分，还没到看的份上，概率 %.0f%%"
        % (PRESSURE["score"], p * 100))
    return False


#### 读空气说要接、但她当时没空回的话 ####

PENDING_KEY = "待回复"          # 落在 全局状态.yaml 里，重启不丢
_PENDING_LAST_SAVE = {"ts": 0.0}


def _pending():
    from 核心.框架.运行状态 import GLOBAL
    rows = GLOBAL.get(PENDING_KEY)
    if not isinstance(rows, list):
        rows = []
        GLOBAL[PENDING_KEY] = rows
    return rows


def _pending_save():
    from 核心.框架.运行状态 import _global_save
    try:
        _global_save()
    except Exception as e:                             # noqa: BLE001
        log("[待回复] 落盘失败: %s" % e)


def pending_add(gid, nickname, text, msg_id="", uid="", why="", kind="group"):
    """读空气判定「该接」的那句话，她当时在忙或睡着，先记下来等闲了再回。

    why 记下她那会儿在干什么（睡觉、忙着、准备睡），补回时拿它当情境让她自己交代，
    不然对方会觉得她装死。
    """
    text = " ".join(str(text or "").split())
    if not str(gid or "") or not text:
        return False
    rows = _pending()
    rows.append({"gid": str(gid), "who": str(nickname or ""),
                 "uid": str(uid or ""), "text": text,
                 "msg_id": str(msg_id or ""), "why": str(why or ""),
                 "kind": str(kind or "group"),      # group / private：补回时发到哪儿
                 "ts": time.time()})
    # 只留最近 40 条：睡一整夜攒下的闲聊，补的时候也不可能条条都回
    if len(rows) > 40:
        del rows[:len(rows) - 40]
    now = time.time()
    if now - _PENDING_LAST_SAVE["ts"] > 5:         # 写盘节流，别每条都落
        _PENDING_LAST_SAVE["ts"] = now
        _pending_save()
    return True


def pending_all():
    return [r for r in _pending() if isinstance(r, dict)]


def pending_clear():
    from 核心.框架.运行状态 import GLOBAL
    GLOBAL[PENDING_KEY] = []
    _PENDING_LAST_SAVE["ts"] = 0.0
    _pending_save()


#### 心里挂着的事（目的）######## 心里挂着的事（目的）######## 心里挂着的事（目的）####

ASK_GOALS = (
    "你是伊蕾娜（在外旅行的魔女，嘴硬、好奇、爱钱）。下面是此刻你手上能拿到的东西：\n"
    "%s\n"
    "\n"
    "%s\n"
    "\n"
    "请从中提炼出你现在真正**挂着的事**——不是任务，是心里放不下的：\n"
    "- kind 只能是：弄明白（想搞清楚的）、想玩（想试的）、想分享（看到了想说给人听的）、想要（想跟他开口要的）；\n"
    "- 每条都要能落到具体的一句话上，别写「想了解主人」这种空话；\n"
    "- 跟上面已经挂着的重复就别再提（同一本书、同一件小事换句话说是同一件）；\n"
    "- conf 是你的把握（0~1）；risk 是提出来会不会尴尬（0~1，越高越别急）；\n"
    "- 别硬编，没有就给空数组。"
)

ASK_GOAL_DUP = (
    "这是伊蕾娜心里挂着的事。下面是【已经挂着的】和【这轮新提炼出来的】：\n"
    "【已经挂着的】\n"
    "%s\n"
    "【这轮新提炼的】\n"
    "%s\n"
    "\n"
    "判两件事：\n"
    "1) 新条目里每一条，是不是跟【已经挂着的】里某一条其实是**同一件事**——"
    "同一件东西、同一个话题都算，换个说法、换个问法、换个角度问都还是同一件；"
    "对应第几条就把序号写下来，都不是就写 -1；\n"
    "2) 新条目之间要是彼此重复，只留最靠前那条，其余的把序号写进 drop。\n"
    "dup_of 的顺序跟【这轮新提炼的】一致，一条一个位置。"
)


GOAL_PATH = _data_path("目的状态.yaml")


def _goal_load():
    doc = yaml_load(GOAL_PATH, {}) or {}
    return doc if isinstance(doc, dict) else {}


def _goal_save(doc):
    try:
        yaml_dump(GOAL_PATH, doc)
    except Exception as e:                             # noqa: BLE001
        log("[目的] 写目的状态失败: %s" % e)


def _goal_gid(text):
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()


def _goal_materials():
    """攒素材：只取现成的，不额外调用。"""
    bits = []
    try:
        from 核心.插件.生活.生活现场 import goal_block as _life
        life = (_life() or "").strip()
        if life:
            bits.append(life.replace("\n", " "))
    except Exception:                                  # noqa: BLE001
        pass
    try:
        from 核心.插件.记忆学习.学习引擎 import open_questions
        q = open_questions()
        if q:
            bits.append("她没弄明白的事：" + q)
    except Exception:                                  # noqa: BLE001
        pass
    try:
        from 核心.插件.记忆学习.记忆卡片 import MEMORY
        rows = []
        for uid, items in list(MEMORY.items()):
            for it in (items or []):
                t = str((it or {}).get("text") or "").strip()
                if t:
                    rows.append(t)
        if rows:
            bits.append("记着的事：" + "；".join(rows[:]))
    except Exception:                                  # noqa: BLE001
        pass
    try:
        from 核心.框架.运行状态 import GROUP_RECENT
        tail = []
        for gid, lines in list(GROUP_RECENT.items()):
            tail += [str(x) for x in list(lines)]
        if tail:
            bits.append("群里刚在聊：" + " / ".join(tail[:]))
    except Exception:                                  # noqa: BLE001
        pass
    return "\n".join("- " + b for b in bits)


def _goal_judge(old_rows, new_rows):
    """让模型自己判「这几条新提炼的，是不是已经挂着的那件事」。

    以前是拿字面重合率拍个阈值（4 个字一样就算一件），同一件事换个说法就漏过去，
    池子里能堆出七八条"渡鸦"。这里把两边一起摆给它，认不认得出是它的事。
    返回 (dup_of, drop)：dup_of[i] = 跟已有清单第几条是同一件（0 起，-1 = 不是）；
    drop = 新条目里彼此重复、该丢掉的序号。判不出来返回 None。
    """
    from 核心.框架.模型判断 import _query
    old_txt = "\n".join("%d. %s" % (i, str(g.get("text")))
                        for i, g in enumerate(old_rows)) or "（现在没挂着什么事）"
    new_txt = "\n".join("%d. %s" % (i, str(g.get("text")))
                        for i, g in enumerate(new_rows))
    from 核心.框架.提示词卡 import prompt as _prompt
    data = _query(
        _prompt("目的判重", old=old_txt, new=new_txt),
        '{"dup_of": [-1, 0, 2], "drop": []}',
        max_tokens=200)
    if not isinstance(data, dict):
        return None
    dup = data.get("dup_of")
    if not isinstance(dup, list) or len(dup) != len(new_rows):
        return None
    out = []
    for x in dup:
        try:
            out.append(int(x))
        except Exception:                              # noqa: BLE001
            out.append(-1)
    drop = []
    for x in (data.get("drop") or []):
        try:
            n = int(x)
        except Exception:                              # noqa: BLE001
            continue
        if 0 <= n < len(new_rows):
            drop.append(n)
    return out, drop


def goal_refresh(force=False):
    """提炼新的目的。同一批素材不会反复抬分（看过的不再算新证据）。"""
    gap = float(cfg_get("间隔.目的提炼分钟"))
    doc = _goal_load()
    now = time.time()
    if not force and now - float(doc.get("上次提炼") or 0) < gap * 60:
        return 0
    doc["上次提炼"] = now
    mat = _goal_materials()
    if not mat.strip():
        _goal_save(doc)
        return 0
    seen = set(doc.get("看过") or [])
    from 核心.框架.模型判断 import _query
    cur_now = [g for g in (doc.get("目的") or []) if isinstance(g, dict)]
    have = ("现在心里已经挂着的（**同一件事别再提一条新的**，换个说法也算同一件）：\n"
            + "\n".join("- " + str(g.get("text")) for g in cur_now)
            if cur_now else "现在心里没挂着什么事。")
    from 核心.框架.提示词卡 import prompt as _prompt
    data = _query(
        _prompt("目的提炼", material=mat, have=have),
        '{"goals": [{"kind": "弄明白", "text": "一句话说清想要什么", '
        '"conf": 0.6, "risk": 0.2, "why": "哪条素材让你这么想"}]}',
        max_tokens=380)
    goals = data.get("goals") if isinstance(data, dict) else None
    if not isinstance(goals, list) or not goals:
        _goal_save(doc)
        return 0
    cur = [g for g in (doc.get("目的") or []) if isinstance(g, dict)]
    old = {_goal_gid(g.get("text") or "") for g in cur}
    # 先把候选整理出来（同一段原文重复的就不要了），再交给她自己判是不是同一件事
    cand = []
    for g in goals:
        if not isinstance(g, dict):
            continue
        text = str(g.get("text") or "").strip()
        if not text:
            continue
        gid = _goal_gid(text)
        if gid in old or gid in seen:
            continue
        old.add(gid)
        cand.append({"id": gid, "kind": str(g.get("kind") or ""), "text": text,
                     "conf": float(g.get("conf") or 0.5),
                     "risk": float(g.get("risk") or 0.2),
                     "why": str(g.get("why") or ""),
                     "born": now, "用掉": 0})
    # 是不是同一件事，交给她自己认（不再拿字面重合率拍阈值）
    judged = _goal_judge(cur, cand) if cand else ([], [])
    if judged is None:
        log("[目的] 这轮没判出哪条重复，先不挂（下轮再提炼）")
        _goal_save(doc)
        return 0
    dup_of, drop = judged
    added = 0
    for i, item in enumerate(cand):
        dup = dup_of[i] if i < len(dup_of) else -1
        if isinstance(dup, int) and 0 <= dup < len(cur):
            # 跟已经挂着的是同一件事：并回那条，只把把握抬高，不另挂一条
            cur[dup]["conf"] = max(float(cur[dup].get("conf") or 0.5),
                                   float(item.get("conf") or 0.5))
            log("[目的] 「%s」跟「%s」是同一件事，并掉了"
                % (item["text"], str(cur[dup].get("text"))))
            continue
        if i in drop:
            log("[目的] 「%s」跟这轮另一条重复，不要了" % item["text"])
            continue
        cur.append(item)
        added += 1
    # 过期：挂太久还没说出口的，自然凉掉
    keep_h = float(cfg_get("目的.过期小时") or 72)
    cur = [g for g in cur if now - float(g.get("born") or 0) < keep_h * 3600]
    doc["目的"] = cur
    doc["看过"] = list(seen)[:]
    _goal_save(doc)
    if added:
        log("[目的] 新挂了 %d 件事：%s" % (added, "；".join(
            "%s（%s）" % (g["text"], g["kind"]) for g in cur[-added:])))
    return added


def goal_pick():
    """挑一个现在最该开口说的目的：把握大、尴尬风险小、还没说过。"""
    doc = _goal_load()
    now = time.time()
    cand = [g for g in (doc.get("目的") or [])
            if isinstance(g, dict) and not int(g.get("用掉") or 0)]
    if not cand:
        return None
    cand.sort(key=lambda g: (float(g.get("conf") or 0.5)
                             - float(g.get("risk") or 0.2) * 0.5), reverse=True)
    g = cand[0]
    # 太老的不提（挂了半天了，早不是这会儿的心情）
    if now - float(g.get("born") or 0) > 8 * 3600:
        return None
    return g


def goal_mark_used(gid, ok=True):
    doc = _goal_load()
    for g in (doc.get("目的") or []):
        if isinstance(g, dict) and str(g.get("id")) == str(gid):
            g["用掉"] = int(g.get("用掉") or 0) + 1
            g["说过"] = time.strftime("%Y-%m-%d %H:%M")
            g["成了"] = bool(ok)
    _goal_save(doc)


def goal_rows(limit=3):
    """她心里还挂着的事（没开口说过的），按挂上去的顺序给。limit=0 表示不限。

    开口那一趟要让她用序号指认「这轮说的是哪条」，所以序号只能从这一处出——
    清单和序号一份真相，别的地方不要自己再排一遍。
    """
    rows = [g for g in (_goal_load().get("目的") or [])
            if isinstance(g, dict) and not int(g.get("用掉") or 0)]
    return rows[:limit] if limit else rows


def goal_block(numbered=False):
    """给主动开口的现场用：她现在心里挂着什么。

    状态闸门在 核心/此刻.py 的 life_bundle()：睡眠时整包不注入
    （她半夜读到"今天在旧磨坊…"就当成现在，说过"收拾包袱、天亮赶路"）。
    """
    rows = goal_rows(3)
    if not rows:
        return ""
    if numbered:
        lines = ["%d. %s（%s）" % (i, str(g.get("text")), str(g.get("kind") or "事"))
                 for i, g in enumerate(rows, 1)]
    else:
        lines = ["- %s（%s）" % (str(g.get("text")), str(g.get("kind") or "事"))
                 for g in rows]
    return ("\n\n【你心里挂着的事】这些是你自己想弄明白/想试/想分享的，"
            "开口时可以挑一件说，也可以不挑——但别装作心里什么都没有：\n"
            + "\n".join(lines))


def goal_loop():
    """常驻：定时提炼目的，顺手把今天的事推进一格。"""
    log("[目的] 挂了事再开口：每 %.0f 分钟看一眼她心里想要什么"
        % float(cfg_get("间隔.目的提炼分钟")))
    while True:
        try:
            time.sleep(float(cfg_get("间隔.目的提炼分钟")) * 60)
            goal_refresh()
            from 核心.插件.日程.日程管理 import life_seed as seed, life_tick as tick
            tick()
            seed()
        except Exception as e:                         # noqa: BLE001
            log("[目的] 循环出错: %s" % e)
            time.sleep(300)



#### 状态闸门 ####

def phase():
    """她此刻的状态：sleep / busy / free。判据只认作息卡的 sleep/busy 标记。"""
    try:
        from 核心.插件.情绪.情绪引擎 import situation
        return str(situation().get("phase") or "free")
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 取状态失败: %s" % e)
        return "free"


def is_sleep():
    return phase() == "sleep"


def life_bundle():
    """生活化上下文打包：今天的事 + 心里的目的 + 屏幕所见。

    睡着时整包为空——不是每个来源自己判断，而是这里一次性掐掉。
    """
    if is_sleep():
        return ""
    parts = []
    try:
        
        from 核心.插件.日程.日程管理 import life_block as _life_block
        parts.append((_life_block() or "").strip())
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 生活块失败: %s" % e)
    try:
        
        parts.append((goal_block() or "").strip())
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 目的块失败: %s" % e)
    try:
        
        from 核心.插件.网络.本地冲浪 import seen_block as _seen_block
        parts.append((_seen_block() or "").strip())
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 看过块失败: %s" % e)
    return "".join(p for p in parts if p)


def sleep_note():
    """给提示词的一行状态说明；不是睡着的时候返回空串。"""
    if not is_sleep():
        return ""
    return ("\n\n【你此刻的状态】你正睡着。今天白天的安排一件都还没发生——"
            "他要是问「你在干嘛」，就照实说在睡/刚被吵醒；"
            "**别把白天的行程、明天要办的事说成正在做或刚做完**。")


def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("生活.pending_add", pending_add)
        注册能力("生活.pledge_check", pledge_check)
        注册能力("生活.pledge_scan", pledge_scan)
        注册能力("生活.pledge_done", pledge_done)
        注册能力("生活.pledge_block", pledge_block)
        注册能力("生活.sleep_note", sleep_note)
        注册能力("生活.life_bundle", life_bundle)
        注册能力("生活.pressure_check", pressure_check)
        # 权重常量（压力计算用）
        注册能力("生活.WEIGHT_AT", WEIGHT_AT)
        注册能力("生活.WEIGHT_QUOTE", WEIGHT_QUOTE)
        注册能力("生活.WEIGHT_PRIVATE", WEIGHT_PRIVATE)
        注册能力("生活.WEIGHT_BUSY", WEIGHT_BUSY)
    except Exception:            # noqa: BLE001
        pass


_注册能力()


def _注册服务():
    try:
        from 核心.框架.服务 import 注册服务
        注册服务("生活.goal", goal_loop, 线程名="purpose")
    except Exception:            # noqa: BLE001
        pass


_注册服务()
