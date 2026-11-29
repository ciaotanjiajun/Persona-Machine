"""日程与提醒：作息交给模型现排，另外查询状态、管理定时提醒。"""

import json
import os
import re
import threading
import time

from 核心.框架.运行状态 import (CFG, _data_path, cfg_get, log, yaml_dump,
                           yaml_load)


ASK_DAY = (
    "%s\n"
    "\n"
    "今天是 %s（星期%s），现在 %s。\n"
    "你此刻的心情：%s。\n"
    "\n"
    "按你自己的性子、心情和手头的情况，决定今天这一天怎么过：什么时候睡、什么时候起、几时吃饭、白天是赶路还是接委托还是蹲集市闲逛、哪几段是真的抽不开身。全由你自己拿主意，不用照谁给的清单填。\n"
    "\n"
    "格式要求：\n"
    "1. 从 00:00 排到 24:00，一段接一段，不能有空档，也不能重叠；"
    "起止时间一律写整点 HH:00，不用分钟；分钟只用在具体事件上。\n"
    "2. 真正睡着的那些段必须带 \"sleep\": true，busy 也写 true；躺着看书、打盹但还醒着不算睡。\n"
    "3. title 只写大类，2~6 个字：睡觉、早饭、午饭、晚饭、洗漱、出门办事、闲逛、看书、算账。"
    "不写地点、不写细节、不把两件事并在一句里——地点和细节是事件的事。\n"
    "4. 一天按 8-8-8 分：睡 8 小时、办事 8 小时、自己的时间 8 小时。"
    "三项各家在 7~9 小时之间随机浮动，别每天都一样，也别偏太多。"
    "每一项都可以拆成几段累计，不必连成一整块：办事可以是两个 4 小时，"
    "也可以 3+3+2；自己时间和睡觉同样，怎么拆都行，加够数就行。"
    "busy 标的就是那 8 小时办事：赶路、接委托、跑腿、正经活儿；"
    "吃饭、洗漱、闲逛、看书、发呆算自己的时间，busy 写 false。\n"
    "5. 分段按大类分，一天 5~9 段：睡 / 早饭 / 上午出门 / 午饭 / 下午 / 晚饭 / 夜里 / 睡前收尾。"
    "每段不少于 1 小时，洗漱收尾可以 30 分钟；别切成半小时一小块的细账。"
    "具体做了哪件小事、买了什么、跟谁拌嘴，那是事件，另外记，不写进这里。\n"
    "6. 夜里 23:00 到早上 07:00 你就是睡着，别在这段时间里排看书、算账、赶路这类清醒的事；真有事非熬夜不可再另说。\n"
    "7. 排完对一眼现在的钟点：%s 这一刻你在做什么，得和上面的安排对得上。\n"
    "8. 最后一段（收到 24:00 的那段）必须是你已经躺下睡着，带上 sleep 标记。\n"
    "9. 睡前要留 30~60 分钟收尾（回房、洗漱、收拾包袱、熄灯），这一段 sleep 写 false，也不能标 busy；躺下睡着是收尾之后的事，不许从正经活动直接跳到睡着。\n"
    "10. 三顿饭各占自己的一段，不许塞进赶路、看书那种长段里："
    "早饭落在 06:30~09:30，午饭 11:00~14:00，晚饭 17:00~20:00；"
    "标题就写「早饭」「午饭」「晚饭」，吃了什么算事件。"
    "忙起来可以晚一点，但晚饭不许晚过 20:00。\n"
    "11. 每段顺手定好这一段穿什么：写 \"outfit\"，只能从你自己的衣柜里挑：%s。睡着就是睡裙，在房间里歇着看书就穿便服，出门赶路、接委托、逛集市穿魔女装，去学园上课穿制服——按这一段在做什么来定。\n"
    "\n"
    "只输出 JSON，不要解释、不要代码块：\n"
    "%s"
)

def _hm_minutes(value, default=0):
    # ruamel 默认按 YAML 1.1 解析，没加引号的 "10:30" 会被读成六十进制整数 630。
    # 这里两种都认，免得整张卡的时间全变成一串数字。
    if isinstance(value, int) and 0 <= value < 1440:
        return value
    try:
        h, m = str(value).split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return default

def _min_to_hm(minutes):
    minutes %= 1440
    return "%02d:%02d" % (minutes // 60, minutes % 60)

SCHEDULE_STATE_PATH = _data_path("日程状态.yaml")

# 作息卡的版本号：排程方式一变就加一，旧卡下次读取时自动重排
SCHEDULE_VERSION = 13

# 只给格式示例，具体内容全由模型现写
PLAN_HINT = ('{"blocks": [{"start": "00:00", "end": "07:35", "title": "……", '
             '"busy": true, "sleep": true, "outfit": "睡裙"}, '
             '{"start": "07:35", "end": "08:10", "title": "……", "busy": false, '
             '"sleep": false, "outfit": "便服"}]}')


def _outfit_names():
    """衣柜里有哪几套（服饰段里的名字），排程时让模型从这里面挑。"""
    return [str(x.get("名称") or "") for x in (CFG.get("服饰") or []) if x.get("名称")]


def _min_to_clock(minutes):
    """分钟转 HH:MM；1440 写成 24:00，表示一天收尾。"""
    minutes = int(minutes)
    if minutes >= 1440:
        return "24:00"
    return _min_to_hm(minutes)


def _norm_hm(value):
    """把模型给的时间统一成 HH:MM；不合法返回 None。"""
    m = re.match(r"^\s*(\d{1,2})\s*[:：]\s*(\d{1,2})", str(value or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h == 24 and mi == 0:
        return "24:00"
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return "%02d:%02d" % (h, mi)


def _load_json(text):
    raw = re.sub(r"^```(?:json)?|```$", "", str(text or "").strip(),
                 flags=re.M).strip()
    try:
        return json.loads(raw)
    except Exception:
        pass
    m = re.search(r"\{.*\}", raw, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None


def _plan_prompt():
    """把「今天怎么过」的现场摆给模型：人设、日期、此刻的心情。"""
    from 核心.插件.情绪.情绪引擎 import mood_now
    now = time.localtime()
    persona = str(CFG.get("persona") or "").strip()
    mood = {"angry": "心里还堵着火，看什么都不顺眼",
            "ignored": "有点发闷，提不起劲",
            "normal": "还行，没什么特别"}.get(mood_now(), "还行，没什么特别")
    clock = time.strftime("%H:%M")     # 卡里「现在几点」出现两次，两次都要填
    return ASK_DAY % (persona, time.strftime("%Y-%m-%d"),
                      "一二三四五六日"[now.tm_wday], clock,
                      mood, clock,
                      "、".join(_outfit_names()) or "魔女装", PLAN_HINT)


def _repair_blocks(raw):
    """把模型给的段收成一张连续的 24 小时卡；结构不成立返回 None 让它重排。"""
    items = []
    for b in (raw if isinstance(raw, list) else []):
        if not isinstance(b, dict):
            continue
        s, e = _norm_hm(b.get("start")), _norm_hm(b.get("end"))
        title = str(b.get("title") or "").strip()
        if not s or not e or not title:
            continue
        s0, e0 = _hm_minutes(s), _hm_minutes(e)
        if e0 <= s0:
            continue
        outfit = str(b.get("outfit") or "").strip()
        if outfit not in _outfit_names():
            outfit = ""
        items.append({"s": s0, "e": e0, "title": title,
                      "busy": bool(b.get("busy")), "sleep": bool(b.get("sleep")),
                      "outfit": outfit})
    if len(items) < 3:
        log("[日程] 模型给的段太少（%d 段），重排" % len(items))
        return None
    items.sort(key=lambda x: x["s"])

    # 跨零点那两段必须接住 00:00 和 24:00
    if items[0]["s"] > 0:
        if not items[0]["sleep"]:
            log("[日程] 作息从 %s 才开始，零点那段缺了，重排"
                % _min_to_clock(items[0]["s"]))
            return None
        items[0]["s"] = 0
    if items[-1]["e"] < 1440:
        if not items[-1]["sleep"]:
            log("[日程] 作息到 %s 就断了，重排" % _min_to_clock(items[-1]["e"]))
            return None
        items[-1]["e"] = 1440

    out = []
    for it in items:
        if it["e"] <= it["s"]:
            continue
        if out and it["s"] != out[-1]["e"]:
            gap = it["s"] - out[-1]["e"]
            if gap > 180:
                log("[日程] 中间空了 %d 分钟，重排" % gap)
                return None
            out[-1]["e"] = it["s"]            # 小缝补上、小重叠裁掉
            if out[-1]["e"] - out[-1]["s"] < 10:
                out.pop()
        out.append(it)

    # 短于 10 分钟的碎段并进前一段
    merged = []
    for it in out:
        if merged and it["e"] - it["s"] < 25:
            merged[-1]["e"] = it["e"]
            continue
        merged.append(it)
    if len(merged) < 3:
        log("[日程] 合并碎段之后只剩 %d 段，重排" % len(merged))
        return None
    merged[0]["s"] = 0
    merged[-1]["e"] = 1440

    if len(merged) > 24:
        log("[日程] %d 段太碎了，重排" % len(merged))
        return None
    sleep_min = sum(b["e"] - b["s"] for b in merged if b["sleep"])
    if not (390 <= sleep_min <= 570):
        log("[日程] 睡了 %d 小时，8-8-8 里睡觉该在 6.5~9.5 小时，重排"
            % round(sleep_min / 60.0, 1))
        return None
    busy_min = sum(b["e"] - b["s"] for b in merged
                   if b["busy"] and not b["sleep"])
    if not (390 <= busy_min <= 570):
        log("[日程] 办事 %d 小时，8-8-8 里该在 6.5~9.5 小时，重排"
            % round(busy_min / 60.0, 1))
        return None
    if not any(b["sleep"] and b["e"] - b["s"] >= 120 for b in merged):
        log("[日程] 排出来没有一整段正经觉，重排")
        return None

    # 睡前得有过渡：晚上入睡那段的上一段至少 30 分钟，而且不是忙活、也不是睡
    for i, b in enumerate(merged):
        if not b["sleep"] or i == 0 or b["s"] < 1200:
            continue
        prev = merged[i - 1]
        gap = b["s"] - prev["s"]
        if gap < 30:
            log("[日程] 睡前只有 %d 分钟，没收尾的时间，重排" % gap)
            return None
        if prev["busy"] or prev["sleep"]:
            log("[日程] 睡前那段还在忙/还在睡，没有过渡，重排")
            return None

    # 标题只准写大类：长了、或者把两件事并在一句里，都是把事件写进日程了
    for b in merged:
        t = str(b["title"])
        if len(t) > 10 or "，" in t or "," in t:
            log("[日程] 标题太长或并了两件事：「%s」，重排" % t)
            return None

    # 校验用餐段：须独立成段且落在合理时间范围内
    for b in merged:
        title = str(b["title"])
        if not MEAL_RE.search(title):
            continue
        if b["e"] - b["s"] > MAX_BLOCK_MIN:
            log("[日程] 「%s」这段 %d 分钟，吃饭挂在长段里没有落点，重排"
                % (title, b["e"] - b["s"]))
            return None
        if re.search(r"晚餐|晚饭", title) and not (16 * 60 <= b["s"] <= 20 * 60 + 30):
            log("[日程] 晚饭落在 %s，太晚了，重排" % _min_to_clock(b["s"]))
            return None

    # 时段边界吸附到整点：日程按整点划分，分钟留给事件
    snapped = []
    for b in merged:
        # 向下取整：边界提前而不是推后，避免把段内刚发生的事件挤到上一段
        s0 = (b["s"] // 60) * 60
        e0 = (b["e"] // 60) * 60
        if snapped:
            s0 = snapped[-1]["e"]                # 前后相接，不留缝不重叠
        if e0 <= s0:
            continue                             # 吸附后长度为零，丢掉
        item = dict(b)
        item["s"], item["e"] = s0, e0
        snapped.append(item)
    if snapped:
        snapped[0]["s"] = 0
        snapped[-1]["e"] = 1440
    merged = snapped or merged

    return [{"start": _min_to_clock(b["s"]), "end": _min_to_clock(b["e"]),
             "title": b["title"], "busy": b["busy"], "sleep": b["sleep"],
             "outfit": b.get("outfit") or ""}
            for b in merged]


def _wake_time(blocks):
    """起床时间：中午之前那截最长的睡眠结束的点。"""
    best = None
    for b in blocks:
        if not b.get("sleep") or _hm_minutes(b["end"]) > 720:
            continue
        dur = _hm_minutes(b["end"]) - _hm_minutes(b["start"])
        if best is None or dur > best[0]:
            best = (dur, b["end"])
    if best:
        return best[1]
    for b in blocks:
        if not b.get("sleep"):
            return b["start"]
    return blocks[0]["end"] if blocks else ""


def _bed_time(blocks):
    """入睡时间：晚上那段睡眠的开始；夜里才睡的，取最长那觉的起点。"""
    late = [b["start"] for b in blocks
            if b.get("sleep") and _hm_minutes(b["start"]) >= 1200]
    if late:
        return late[-1]
    best = None
    for b in blocks:
        if not b.get("sleep"):
            continue
        dur = _hm_minutes(b["end"]) - _hm_minutes(b["start"])
        if best is None or dur > best[0]:
            best = (dur, b["start"])
    return best[1] if best else _wake_time(blocks)


def _ask_plan():
    """问模型要今天的一整天；两次都不成，就返回空（不塞任何预设）。"""
    try:
        from 核心.框架.对话大脑 import deepseek_quick
    except Exception as e:                        # noqa: BLE001
        log("[日程] 拿不到模型: %s" % e)
        return []
    prompt = _plan_prompt()
    for attempt in (1, 2, 3, 4):
        text = deepseek_quick(prompt, max_tokens=1200, temperature=0.9)
        if not text:
            log("[日程] 第 %d 次问模型，没回话" % attempt)
            continue
        data = _load_json(text)
        blocks = _repair_blocks(data.get("blocks") if isinstance(data, dict) else None)
        if blocks:
            return blocks
        log("[日程] 第 %d 次排出来的不合规，重来" % attempt)
    return []


def _gen_day_blocks():
    """一天怎么过全交给模型现写；排不出来就空着，不留写死的活动。"""
    blocks = _ask_plan()
    if not blocks:
        log("[日程] 今天的作息没排出来，先空着")
        return []
    busy_min = sum(_hm_minutes(b["end"]) - _hm_minutes(b["start"])
                   for b in blocks if b.get("busy") and not b.get("sleep"))
    log("[日程] 她排好了今天：%d 段，忙 %d 小时，%s 起、%s 睡"
        % (len(blocks), busy_min // 60, _wake_time(blocks), _bed_time(blocks)))
    return blocks

def load_schedule_state():
    try:
        data = yaml_load(SCHEDULE_STATE_PATH, {})
        data = data if isinstance(data, dict) else {}
        # 老卡可能把 "10:30" 存成了 630：读的时候统一修回 HH:MM
        fixed = False
        for b in (data.get("blocks") or []):
            if not isinstance(b, dict):
                continue
            for k in ("start", "end"):
                v = b.get(k)
                if not isinstance(v, str):
                    b[k] = _min_to_clock(_hm_minutes(v, 0))
                    fixed = True
        if fixed:
            save_schedule_state(data)
        return data
    except FileNotFoundError:
        return {}
    except Exception as e:
        log("读取 日程.yaml 失败: %s" % e)
        return {}

def _quote_hm(doc):
    """把 blocks 里的 start/end 转成带引号的字符串，防止再被读成 630 这种数字。"""
    try:
        from ruamel.yaml.scalarstring import SingleQuotedScalarString as SQ
        for b in (doc.get("blocks") or []):
            for k in ("start", "end"):
                if isinstance(b.get(k), str):
                    b[k] = SQ(b[k])
    except Exception:                             # noqa: BLE001
        pass
    return doc


def save_schedule_state(state):
    try:
        yaml_dump(SCHEDULE_STATE_PATH, _quote_hm(state))
    except Exception as e:
        log("写入 日程.yaml 失败: %s" % e)

# 用餐段不参与相邻合并，保证饭点独立成段
MEAL_RE = re.compile(r"早餐|早饭|午餐|午饭|晚餐|晚饭|吃饭|啃|喝汤|汤|面包|饭堂|饭馆")
MAX_BLOCK_MIN = 300            # 单段最长时长，分钟

_GEN_LOCK = threading.Lock()


def _ready(state, today):
    return (state.get("date") == today
            and state.get("blocks")
            and int(state.get("ver") or 0) == SCHEDULE_VERSION)


def _cooldown(state, today):
    return (state.get("date") == today
            and not state.get("blocks")
            and (state.get("retry_at") or 0.0) > time.time())


def today_blocks(force_new=False):
    """今天的作息卡：一天只问模型一次；排不出来就空着，十分钟后再试。"""
    today = time.strftime("%Y-%m-%d")
    state = load_schedule_state()
    if not force_new:
        if _ready(state, today):
            return state["blocks"]
        if _cooldown(state, today):
            return []                      # 刚试过没排出来，别每条消息都去问模型
    with _GEN_LOCK:
        state = load_schedule_state()      # 排队的时候可能已经被别的线程排好了
        if not force_new:
            if _ready(state, today):
                return state["blocks"]
            if _cooldown(state, today):
                return []
        old_evs = []
        for b in (state.get("blocks") or []):
            for e in (b.get("events") or []):
                if isinstance(e, dict) and e.get("what"):
                    old_evs.append(dict(e))
        blocks = _coalesce(_gen_day_blocks())
        if old_evs and blocks:
            for e in old_evs:                  # 大段重排了，小事还在：按时间重新挂
                b = _block_at({"blocks": blocks}, e.get("at"))
                if b is not None:
                    b.setdefault("events", []).append(e)
        doc = {"date": today, "ver": SCHEDULE_VERSION, "blocks": blocks}
        # 同一张卡里的另外两段不能丢：具体的小事、欠着的账
        for keep_key in ("carry", "昨天", "提醒"):
            if state.get(keep_key):
                doc[keep_key] = state[keep_key]
        if state.get("date") and state.get("date") != today:
            # 跨天了：昨天没办完的（带 follow 的）转成今天的欠账
            carry = list(doc.get("carry") or [])
            known = {str(c.get("what") or "") for c in carry}
            for e in old_evs:
                if e.get("follow") and str(e.get("what") or "") not in known:
                    carry.append({"what": str(e.get("what") or ""),
                                  "follow": str(e.get("follow") or ""),
                                  "from": str(state.get("date") or "")})
            doc["carry"] = carry
        if not blocks:
            doc["retry_at"] = time.time() + 600
        save_schedule_state(doc)
        return blocks


#### 今天的小事（挂在作息卡的段下面） ####

# 具体的小事不再单独存一张卡：日程是大类（一天几大段），事件是段下面的事，
# 都写在 作息卡（日程状态.yaml）里——同一段时间本来就该只有一份记录。


def _life_today():
    return time.strftime("%Y-%m-%d")


def _migrate_life_card():
    """老的 生活事件.yaml 并进作息卡：今天的事挂到对应段下面，欠着的抄进 carry。"""
    try:
        from 核心.框架.运行状态 import _find_card
        old = _find_card("生活事件.yaml")
    except Exception:                                  # noqa: BLE001
        return
    if not old or not os.path.exists(old):
        return
    try:
        doc = yaml_load(old, {}) or {}
        days = doc.get("天") if isinstance(doc.get("天"), dict) else {}
        today = _life_today()
        n = 0
        for ev in (days.get(today) or []):
            if isinstance(ev, dict) and ev.get("what"):
                if add_event(ev.get("at") or "", ev.get("what"),
                                   ev.get("place") or "", ev.get("follow") or "",
                                   bool(ev.get("done"))):
                    n += 1
        carry = []
        for day in sorted(days.keys()):
            if day >= today:
                continue
            for ev in (days.get(day) or []):
                if isinstance(ev, dict) and ev.get("follow") and not ev.get("done"):
                    carry.append({"what": str(ev.get("what") or ""),
                                  "follow": str(ev.get("follow") or ""),
                                  "from": day})
        if carry:
            set_carry(carry)
        digest = []
        for day in sorted(days.keys()):
            if day >= today:
                continue
            digest += [str(ev.get("what")) for ev in (days.get(day) or [])
                       if isinstance(ev, dict) and ev.get("what")]
        if digest:
            set_yesterday_digest(digest[-8:])
        os.remove(old)
        log("[生活] 生活事件.yaml 已并进 作息卡（今天 %d 件，欠着 %d 件）" % (n, len(carry)))
    except Exception as e:                             # noqa: BLE001
        log("[生活] 合并生活事件失败: %s" % e)


def today_events():
    """今天的具体小事（挂在日程各段下面）。"""
    try:
            return all_events()
    except Exception as e:                             # noqa: BLE001
        log("[生活] 取今天的事失败: %s" % e)
        return []


def life_events_passed():
    """今天已经发生的小事（按日程顺序）。

    单独提出来是因为"报备"一次只能说其中一件：整块倒给模型，它就会把
    点零钱、喝汤、看书串成一坨报出来。
    """
    now_hm = time.strftime("%H:%M")
    return [e for e in today_events()
            if e.get("done") or str(e.get("at") or "99:99") <= now_hm]


def _life_scene():
    """给她生成事件用的现场：日程大段、昨天做过的、还欠着的。"""
    from 核心.框架.运行状态 import clock_note
    act = ["%s-%s %s" % (b.get("start"), b.get("end"), b.get("title"))
           for b in (today_blocks() or []) if b.get("title")]
    carry = get_carry()
    last = yesterday_digest()
    lines = ["现在：%s（%s）" % (clock_note(), time.strftime("%Y-%m-%d 星期%w"))]
    if act:
        lines.append("今天的日程（大段）：\n" + "\n".join("- " + x for x in act))
    if last:
        lines.append("昨天做过的事（今天**别再演一遍**，地点和情节换新的）："
                     + "；".join(last))
    if carry:
        lines.append("还没办完、今天得接着办的：" +
                     "；".join("-%s（%s）" % (c.get("what"), c.get("follow"))
                               for c in carry))
    return "\n".join(lines)


def life_seed(force=False):
    """给今天排几件具体的小事，挂到日程各段下面。一天只生成一次，除非 force。"""
    if not cfg_get("生活.每天事件数"):
        return []
    if today_events() and not force:
        return today_events()
    if force:                                  # 重排：先清空当天旧事件，不然会叠加
        st = load_schedule_state()
        for b in (st.get("blocks") or []):
            if isinstance(b, dict):
                b.pop("events", None)
        save_schedule_state(st)
    n = int(cfg_get("生活.每天事件数") or 4)
    from 核心.框架.模型判断 import _query
    data = _query(
        "你是伊蕾娜（一个在外旅行的魔女）。这是你今天的现场：\n%s\n\n"
        "请把今天排成 %d 件具体的小事，让它像一个人真实的一天：\n"
        "- 日程只写大类，细节全放在事件里：买了什么、什么坏了、路上撞见谁、跟谁拌嘴、读到哪一段；\n"
        "- 每个大段都至少有一件，长的时段可以两三件；\n"
        "- 时间写到分钟，落在那一段的起止之间；\n"
        "- place 要写清是在屋里还是在外面（屋里：旅店房间、楼下饭堂、铺子里、床上；"
        "外面：集市摊子、街上、溪谷、公会、酒馆、赶路途中）——她能不能开电脑玩、"
        "她这会儿是在屋里还是在外面，就靠这个地点判断；\n"
        "- 标着 sleep 的时段是睡着的，别往里面排事；\n"
        "- 事件要跟着日程走，前后接得上：写清从哪来、到哪去，换段的时候要有过渡"
        "（收尾、结账、赶路、换装、进门），别上一段的事突然断掉，也别直接跳到下一段。\n"
        "- **最多留一件拖到明天**（follow 写清什么没做完），别每件都办完，也别天天欠着；\n"
        "- **昨天出现过的地方和剧情今天要换掉**：换条街、换个摊子、换个麻烦；\n"
        "- 别写成待办清单，也别写成任务，就是今天发生的事。"
        % (_life_scene(), n),
        '{"events": [{"at": "08:20", "what": "具体做了什么", '
        '"place": "在哪", "follow": "没做完就留一句，办完留空", '
        '"calm": 这件事算不算解闷/消遣（看书、喝酒、闲逛、发呆、晒太阳、逗猫这类写 true，'
        '办事跑腿写 false）}]}',
        max_tokens=1600)
    evs = []
    for x in (data or {}).get("events") or []:
        if not isinstance(x, dict):
            continue
        what = str(x.get("what") or "").strip()
        if not what:
            continue
        ev = {"at": str(x.get("at") or ""), "what": what,
              "place": str(x.get("place") or ""),
              "follow": str(x.get("follow") or ""), "done": False}
        ev["calm"] = bool(x.get("calm")) if isinstance(x.get("calm"), bool) else is_calm(ev)
        evs.append(ev)
    if not evs:
        log("[生活] 今天的事没排出来，下次再说")
        return []
    evs.sort(key=lambda e: e.get("at") or "99:99")
    blocks_now = today_blocks()
    for e in evs:
        if (_block_at({"blocks": blocks_now}, e["at"]) or {}).get("sleep"):
            # 排在睡着时段里的事件直接丢：挪时间会跟内容对不上
            log("[生活] 这条排在睡着的时段，丢掉：%s" % e["what"][:20])
            continue
        if not add_event(e["at"], e["what"], e["place"], e["follow"],
                               e["done"], extra={"calm": bool(e.get("calm"))}):
            log("[生活] 这件没挂上去（日程还没排好）：%s" % e["what"][:20])
    # 今天没办完的（follow）不写进"欠着"：欠账是**跨天**才滚的，
    # 明天重排作息卡时那张卡自己会把它转过去。
    log("[生活] 今天排了 %d 件事：%s"
        % (len(evs), "；".join("%s %s" % (e["at"], e["what"]) for e in evs)))
    try:                                  # 排完就把「到点更新情绪」的钩子挂上
        schedule_event_hooks()
    except Exception as e:                # noqa: BLE001
        log("[事件] 挂钩子失败: %s" % e)
    return evs


def life_tick():
    """兜底：万一哪条钩子没挂上（比如中途改了日程），这里补标一遍。

    主路径是 schedule_event_hooks() 的到点钩子，不走这个循环。
    """
    try:
            mark_events_done()
    except Exception as e:                             # noqa: BLE001
        log("[生活] 标记事件失败: %s" % e)


def life_event_line(idx):
    """报备只说一件：按 life_events_passed() 的序号取一件事，配成一句话。

    没这一条就返回空——宁可这轮不报备，也别把整块日子倒出去。
    """
    evs = life_events_passed()
    try:
        i = int(idx)
    except Exception:                                  # noqa: BLE001
        return ""
    if not (0 < i <= len(evs)):
        return ""
    e = evs[i - 1]
    place = str(e.get("place") or "").strip()
    return "%s %s%s" % (e.get("at"), e.get("what"),
                        ("（%s）" % place) if place else "")


def life_block(numbered=False):
    """给提示词用：今天已经发生的事、还欠着的事。

    **只给她已经发生过的**：未来只留一句"后面还有安排"，不写细节，
    否则她凌晨一点会说"刚收拾好，正打算去街角面包店"。

    numbered=True 时把每件已发生的事编号——报备要挑其中一件说，
    挑完再用 life_event_line() 只把那一条摆出来。
    """
    evs = today_events()
    if not evs:
        return ""

    def _fmt(e):
        place = str(e.get("place") or "").strip()
        return "%s %s%s" % (e.get("at"), e.get("what"),
                            ("（%s）" % place) if place else "")

    passed = life_events_passed()
    ahead = [e for e in evs if e not in passed]
    lines = []
    # 你现在正在干嘛：这一大段里已经发生的那件事比大段标题准——
    # 情绪把安排临时改了的时候（比如闷得跑出去），以这条为准
    cur = current_activity() or {}
    now_hm = time.strftime("%H:%M")
    cur_evs = [e for e in (cur.get("events") or [])
               if isinstance(e, dict) and str(e.get("at") or "99:99") <= now_hm]
    if cur_evs:
        _e = cur_evs[-1]
        lines.append("你现在：%s%s" % (
            _fmt(_e),
            "（这一段的安排临时改了：心里堵得慌，你半路扔下手里的活跑出去了）"
            if _e.get("out") else ""))
    if passed:
        if numbered:
            lines.append("今天已经发生的（说这些是真的发生过）：\n" +
                         "\n".join("%d. %s" % (n, _fmt(e))
                                   for n, e in enumerate(passed, 1)))
        else:
            lines.append("今天已经发生的（说这些是真的发生过）：" +
                         "；".join(_fmt(e) for e in passed))
    if ahead:
        lines.append("今天后面还有安排（**还没发生**，别当成现在、别提前演）：" +
                     "、".join(str(e.get("at") or "") for e in ahead))
    _calm = [e for e in passed if is_calm(e)][-3:]
    if _calm:
        lines.append("你惯用的解闷法子（闷上来就干这些，不用另找）：" +
                     "；".join(_fmt(e) for e in _calm))
    try:
            carry = get_carry()
    except Exception:                                  # noqa: BLE001
        carry = []
    if carry:
        lines.append("昨天欠着的：" + "；".join(
            "%s（%s）" % (c.get("what"), c.get("follow")) for c in carry))
    if not lines:
        return ""
    return ("\n\n【你今天的日子】这些是你自己过的，不是任务清单；"
            "只有标着「已经发生」的才发生过，别把后面的事说成正在做/刚做完：\n"
            + "\n".join(lines))


_migrate_life_card()



def warm_up():
    """启动后先在后台把今天的作息排出来，别等第一条消息才现问模型。"""
    try:
        time.sleep(3)
        blocks = today_blocks()
        if blocks:
            log("[日程] 启动预热完成，今天共 %d 段" % len(blocks))
            try:
                settle_pending()              # 停机期间做完没结算的，补一次（就几件）
                schedule_event_hooks()        # 剩下的挂到点钩子
            except Exception as e:            # noqa: BLE001
                log("[事件] 挂钩子失败: %s" % e)
        else:
            log("[日程] 启动预热：今天的作息没排出来")
    except Exception as e:                 # noqa: BLE001
        log("[日程] 启动预热失败: %s" % e)

def _coalesce(blocks, limit=9):
    """合并相邻同类时段，最多保留 limit 段。

    仅合并忙闲一致、均非睡眠、均非用餐的相邻段，合并后时长不得超过 MAX_BLOCK_MIN。
    睡眠、忙碌与空闲的边界始终保留，阶段判断与着装依赖该边界；
    用餐段独立保留，避免饭点落点丢失。
    """
    items = [dict(b) for b in (blocks or []) if isinstance(b, dict)]
    while len(items) > limit:
        best = None
        for i in range(len(items) - 1):
            a, b = items[i], items[i + 1]
            if bool(a.get("sleep")) or bool(b.get("sleep")):
                continue
            if bool(a.get("busy")) != bool(b.get("busy")):
                continue
            if MEAL_RE.search(str(a.get("title") or "")) or \
                    MEAL_RE.search(str(b.get("title") or "")):
                continue                       # 用餐段不合并
            span = _hm_minutes(a.get("end"), 0) - _hm_minutes(a.get("start"), 0)
            if (_hm_minutes(b.get("end"), 0) - _hm_minutes(a.get("start"), 0)
                    > MAX_BLOCK_MIN):
                continue                       # 合并后超出单段上限，跳过
            if best is None or span < best[0]:
                best = (span, i)
        if best is None:
            break                       # 没有能并的了，就这样
        i = best[1]
        a, b = items[i], items[i + 1]
        merged = dict(a)
        merged["end"] = b.get("end")
        merged["title"] = str(a.get("title") or "")   # 合并后标题只留大类，不拼接
        merged["events"] = list(a.get("events") or []) + list(b.get("events") or [])
        merged["sleep"] = bool(a.get("sleep"))
        merged["busy"] = bool(a.get("busy"))
        items[i:i + 2] = [merged]
    return items


def _block_at(state, at):
    """at（HH:MM）落在哪一段：按时间找；落在空档里就跟着前一段走。"""
    blocks = state.get("blocks") or []
    if not blocks:
        return None
    cur = _hm_minutes(at, 0)
    for b in blocks:
        s0 = _hm_minutes(b.get("start"), 0)
        e0 = _hm_minutes(b.get("end"), 0)
        if s0 <= cur < e0:
            return b
    return blocks[-1]


def add_event(at, what, place="", follow="", done=False, extra=None):
    """记一件具体的小事：挂到它所在的那一段下面（日程是大类，事件是这一类里的小事）。"""
    state = load_schedule_state()
    if not state.get("blocks"):
        return False
    b = _block_at(state, at)
    if b is None:
        return False
    ev = {"at": str(at or ""), "what": str(what or ""),
          "place": str(place or ""), "follow": str(follow or ""),
          "done": bool(done)}
    if isinstance(extra, dict):
        ev.update(extra)
    evs = b.get("events") if isinstance(b.get("events"), list) else []
    evs.append(ev)
    evs.sort(key=lambda e: str(e.get("at") or "99:99"))
    b["events"] = evs
    save_schedule_state(state)
    return True


# 什么叫「解闷的事」：日程里本来就有不少休闲的事，它们本身就是解法。
# 情绪上来的时候，先用手边这些，不必非得再插一条新的。
CALM_WORDS = ("看书", "翻书", "翻着", "翻阅", "翻", "读书", "读那", "闲逛", "逛街", "逛",
              "发呆", "晒太阳", "听曲", "听人", "喝酒", "喝汤", "喝茶", "泡", "散步",
              "溜达", "喂猫", "摆弄", "睡懒觉", "啃", "吃", "写", "缝", "修", "画",
              "哼", "逗", "靠在", "躺", "坐", "煮", "熬")


def is_calm(e):
    """这件事算不算解闷的法子（书、酒、闲逛、发呆这些都算）。"""
    if not isinstance(e, dict):
        return False
    if isinstance(e.get("calm"), bool):
        return e["calm"]
    t = str(e.get("what") or "") + " " + str(e.get("place") or "")
    return any(w in t for w in CALM_WORDS)


def calm_events(passed_only=True):
    """今天能拿来解闷的那些事（默认只要已经发生的）。"""
    rows = life_events_passed() if passed_only else today_events()
    return [e for e in rows if is_calm(e)]


# 事件反过来也会动情绪：笑了一场就高兴，跑了一整天就累，跟人拌两句嘴心里就堵。
# 这两条规矩是给模型判断失败时的兜底（关键词），准头一般，胜在不花钱。
FEEL_RULES = (
    (("笑", "好吃", "得手", "夸", "塞给我", "白送", "便宜", "赚", "热乎"), {"开心": 6}),
    (("骂", "吵", "拌嘴", "嫌", "被拒", "碰壁", "翻了个白眼", "碰了一鼻子灰"), {"闷": 5}),
    (("赶路", "走了", "扛", "拧", "敲", "搬", "冻得", "一整", "跑"), {"累": 6}),
    (("看见", "听说", "奇怪", "新奇", "怪事", "传闻", "没见过", "打听"), {"好奇": 6}),
)


def _feel_by_words(what):
    """关键词兜底：这一件事大概让哪根柱子动、动多少。"""
    out = {}
    for words, delta in FEEL_RULES:
        if any(w in str(what or "") for w in words):
            for k, v in delta.items():
                out[k] = out.get(k, 0) + v
    return out


def _settle_rows(rows):
    """把这几件事结算成情绪：一条只算一次，先问模型，问不到就按关键词。

    日程是规划，事件是细节——事件发生了不能白发生：她笑过、累过、被呛过，
    心里该留下痕迹。以前事件只用来叙事、情绪只靠聊天涨，两边互不相干。
    """
    todo = [e for e in (rows or []) if isinstance(e, dict) and not e.get("settled")]
    if not todo:
        return 0
    judged = {}
    try:                       # 一次问清这几件事各自让她心里怎么动
        from 核心.框架.模型判断 import _query
        listing = "\n".join("%d. %s（%s）%s" % (
            i + 1, str(e.get("what") or "")[:60], str(e.get("place") or ""),
            "（消遣）" if is_calm(e) else "") for i, e in enumerate(todo))
        data = _query(
            "你是伊蕾娜（嘴硬心软的旅行魔女）。刚刚发生了下面这几件事，"
            "看每一件各自让你心里哪根柱子动一点、动多少（0~10，别夸张）：\n%s\n"
            "柱子只有这几根：好奇 开心 累 闷 吃醋。消遣类的事（看书、闲逛、喝酒、发呆）"
            "会让闷下去、开心起来——给负数也算数。没事发生的那件就别给。" % listing,
            '{"events": [{"i": 序号, "feel": {"开心": 6}, "why": "两三个字"}]}',
            max_tokens=300)
        for x in (data or {}).get("events") or []:
            if not isinstance(x, dict):
                continue
            try:
                judged[int(x.get("i")) - 1] = x
            except (TypeError, ValueError):
                continue
    except Exception as e:                            # noqa: BLE001
        log("[事件] 判断情绪失败，按关键词算: %s" % e)

    from 核心.插件.情绪.情绪引擎 import feel as _feel
    # 起因：这一轮之前他刚说的那句话（存进事件里，回头能追"为什么那天她闷"）
    cause = ""
    try:
        from 核心.框架.运行状态 import GLOBAL as _G
        cause = str(_G.get("last_user_line") or "")[:40]
    except Exception:                                 # noqa: BLE001
        pass
    n = 0
    for i, e in enumerate(todo):
        if cause and not e.get("cause"):
            e["cause"] = cause
        res = judged.get(i) or {}
        deltas = res.get("feel") if isinstance(res.get("feel"), dict) else {}
        if not deltas:
            deltas = _feel_by_words(e.get("what"))
        for k, v in (deltas or {}).items():
            try:
                _feel(k, max(-10.0, min(10.0, float(v))),
                      "今天：%s" % str(e.get("what") or "")[:16])
            except (TypeError, ValueError):
                continue
        e["settled"] = True
        n += 1
    if n:
        log("[事件] 结算 %d 件，情绪跟着动了" % n)
    return n


_EVENT_TIMERS = []
_HOOK_LOCK = threading.RLock()


def _seconds_until(hm):
    """离今天这个钟点还有多少秒（已经过了就返回 0）。"""
    try:
        h, m = str(hm).split(":")
        target = int(h) * 3600 + int(m) * 60
    except Exception:                                 # noqa: BLE001
        return 0.0
    now = time.localtime()
    now_s = now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec
    return 0.0 if target <= now_s else float(target - now_s)


def _settle_by_at(hm):
    """钩子本体：这个钟点到了，把这一刻的事结算掉（一件一条账）。"""
    with _HOOK_LOCK:
        st = load_schedule_state()
        rows = []
        for b in (st.get("blocks") or []):
            for e in (b.get("events") or []):
                if not isinstance(e, dict) or e.get("settled"):
                    continue
                if str(e.get("at") or "") != str(hm):
                    continue
                e["done"] = True
                rows.append(e)
        if not rows:
            return 0
        n = _settle_rows(rows)
        save_schedule_state(st)
        if n:
            log("[事件] %s 这 %d 件事做完了，情绪已更新" % (hm, n))
        return n


def schedule_event_hooks():
    """给今天还没到点的事各挂一个一次性钩子：到点叫醒一次，不用循环盯着。

    事件是事先排好的，几点发生是定死的——到那一刻触发一次就够了。
    服务重启、日程重排之后重挂一遍（旧的先撤掉，免得同一件事算两次）。
    """
    with _HOOK_LOCK:
        for t in list(_EVENT_TIMERS):
            try:
                t.cancel()
            except Exception:                         # noqa: BLE001
                pass
        _EVENT_TIMERS.clear()
        st = load_schedule_state()
        n = 0
        for b in (st.get("blocks") or []):
            for e in (b.get("events") or []):
                if not isinstance(e, dict) or e.get("settled") or e.get("done"):
                    continue
                at = str(e.get("at") or "")
                delay = _seconds_until(at)
                if delay <= 0:
                    continue
                t = threading.Timer(delay, _settle_by_at, args=(at,))
                t.daemon = True
                t.start()
                _EVENT_TIMERS.append(t)
                n += 1
        if n:
            log("[事件] 挂上 %d 个到点钩子" % n)
        return n


def settle_pending():
    """补漏：今天已经标成做完、但还没结算情绪的，一次算清。

    只有服务停过（或者刚开机）才会有这种账，一天也就几件，不用设什么时间窗。
    """
    st = load_schedule_state()
    rows = []
    for b in (st.get("blocks") or []):
        for e in (b.get("events") or []):
            if isinstance(e, dict) and e.get("done") and not e.get("settled"):
                rows.append(e)
    n = _settle_rows(rows)
    if n:
        save_schedule_state(st)
    return n


def live_event(reason="心里堵得慌"):
    """临时加一件「这会儿正在做的事」。

    它就是一条普通事件，跟日程里排的那些没有区别——不同只在于：
    日程排的事件是**事先定好**的，这条是**情绪上来说做就做**的。
    加完记进这一段，当场结算一次情绪（跟别的事件一条账）。
    返回这一条；冷却中、或者这会儿正忙正睡，返回 None。
    """
    from 核心.框架.运行状态 import GLOBAL as _G
    last = float(_G.get("last_live_event") or 0.0)
    if last and (time.time() - last) < 90 * 60:      # 一个半钟头内别反复加
        return None
    at = time.strftime("%H:%M")
    cur = current_activity() or {}
    if not cur or cur.get("sleep") or cur.get("busy"):
        return None
    # 这一段本来就有消遣的事（看书、闲逛、发呆）——那就是现成的，不必再加一条
    cur_calm = [e for e in (cur.get("events") or [])
                if isinstance(e, dict) and is_calm(e)]
    if cur_calm:
        e = cur_calm[-1]
        _G["last_live_event"] = time.time()
        try:
            from 核心.框架.运行状态 import _global_save
            _global_save()
        except Exception:                             # noqa: BLE001
            pass
        log("[生活] %s → 这一段本来就有消遣的事（%s），就用它"
            % (reason, str(e.get("what") or "")[:24]))
        return {"at": e.get("at"), "what": e.get("what"),
                "place": e.get("place"), "used": True}
    place0 = current_place() or str(cur.get("title") or "")
    what = place = ""
    try:
        from 核心.框架.模型判断 import _query
        data = _query(
            "你是伊蕾娜，一个在外旅行的魔女。现在是 %s，你%s，人在「%s」。\n"
            "手里那件事做不下去了，就随手换了一件当下想做的：去哪、干了什么、"
            "回来时心里松快些没有。一句话，别写成清单。" % (at, reason, place0),
            '{"what": "这会儿具体做了什么、看见什么", '
            '"place": "在哪（写清具体地点）"}',
            max_tokens=200)
        what = str((data or {}).get("what") or "").strip()
        place = str((data or {}).get("place") or "").strip()
    except Exception as e:                            # noqa: BLE001
        log("[生活] 写这一件失败: %s" % e)
    if not what:
        what = "坐不住了，把手里的东西一放，随手干点别的，过了好一阵才回来"
    if not place:
        place = place0
    if not add_event(at, what, place, "", False, extra={"calm": True}):
        return None
    _G["last_live_event"] = time.time()
    try:
        from 核心.框架.运行状态 import _global_save
        _global_save()
    except Exception:                                 # noqa: BLE001
        pass
    log("[生活] %s → 临时加了一件：%s（%s）" % (reason, what[:30], place))
    try:                                  # 刚发生的这一件立刻结算
        st = load_schedule_state()
        row = None
        for b in (st.get("blocks") or []):
            for e in (b.get("events") or []):
                if isinstance(e, dict) and e.get("what") == what and not e.get("settled"):
                    row = e
        if row:
            _settle_rows([row])
            save_schedule_state(st)
    except Exception as e:                # noqa: BLE001
        log("[生活] 立刻结算失败: %s" % e)
    return {"at": at, "what": what, "place": place}


def all_events():
    """今天所有具体的小事（带上它属于哪一段）。"""
    out = []
    for b in load_schedule_state().get("blocks") or []:
        for e in (b.get("events") or []):
            if not isinstance(e, dict):
                continue
            item = dict(e)
            item["block"] = str(b.get("title") or "")
            out.append(item)
    out.sort(key=lambda e: str(e.get("at") or "99:99"))
    return out


def mark_events_done(now_hm=None):
    """到点就把事标成过去了，并且当场结算一次情绪。

    结算就挂在「这件事做完了」这一刻：一件算一次，不是定时去翻账。
    事件不是一直有的，到点才有；没到点就什么都不做（不发请求）。
    服务停过一阵才回来时，这里也会把攒下的「做完但没算」一次补齐——
    也就那么几件，不至于冲爆情绪。
    """
    now_hm = now_hm or time.strftime("%H:%M")
    state = load_schedule_state()
    fresh = []
    for b in state.get("blocks") or []:
        for e in (b.get("events") or []):
            if not isinstance(e, dict):
                continue
            if str(e.get("at") or "99:99") > now_hm:
                continue
            if not e.get("done"):
                e["done"] = True
            if not e.get("settled"):
                fresh.append(e)
    if not fresh:
        return 0
    n = _settle_rows(fresh)
    save_schedule_state(state)          # done 和 settled 一起落盘
    return n


def get_carry():
    """昨天没办完、今天还欠着的事。"""
    items = load_schedule_state().get("carry")
    return [c for c in (items or []) if isinstance(c, dict)]


def set_carry(items):
    state = load_schedule_state()
    state["carry"] = [c for c in (items or []) if isinstance(c, dict)]
    save_schedule_state(state)


def yesterday_digest():
    """昨天都干过什么（只留一句话），用来提醒今天别再演一遍。"""
    items = load_schedule_state().get("昨天")
    return [str(x) for x in (items or []) if str(x).strip()]


def set_yesterday_digest(items):
    state = load_schedule_state()
    state["昨天"] = [str(x) for x in (items or []) if str(x).strip()]
    save_schedule_state(state)


def current_activity(ts=None):
    blocks = today_blocks()
    if not blocks:
        return None
    now = time.localtime(ts or time.time())
    cur = now.tm_hour * 60 + now.tm_min
    for block in blocks:
        start = _hm_minutes(block.get("start"), 0)
        end = _hm_minutes(block.get("end"), 0)
        inside = (start <= cur < end) if start <= end else (cur >= start or cur < end)
        if inside:
            return block
    return None


# 在屋里还是在外头：日程卡写了 indoor 就用它；老卡没这字段，按标题猜
# 先认屋里，再认外头（屋里的词都是明确名词，不会误伤户外）
INDOOR_WORDS = ("旅店", "房间", "房里", "屋里", "客栈", "家里", "床上", "桌前",
                "饭堂", "书房", "浴室", "被窝", "店内", "铺子里", "楼上", "屋顶下",
                "睡觉", "睡了", "睡着")
OUT_WORDS = ("集市", "市集", "街", "摊", "城外", "路上", "小路", "赶路", "途中",
             "酒馆", "公会", "郊外", "村口", "港口", "森林", "溪谷", "镇上", "广场",
             "码头", "山道", "桥", "田", "塔", "门口", "屋外", "院子", "出门", "外出")


def current_place():
    """她此刻具体在哪：取最近一件已经发生的事件的 place。

    日程是两层：大段（规划）只说到「出门办事」，具体在哪条街、哪间屋，
    细节在事件里。所以判断"屋里还是外头"先看事件的 place，别拿大段标题凑。
    """
    now_hm = time.strftime("%H:%M")
    cur = current_activity() or {}
    # 只认「当前这一大段里」已经发生的那件事：16:20 的夜市摊不能代表
    # 23:30 的位置——她早就回旅店了。
    rows = [e for e in (cur.get("events") or []) if isinstance(e, dict)]
    passed = [e for e in rows
              if str(e.get("at") or "99:99") <= now_hm and str(e.get("place") or "").strip()]
    if passed:
        return " ".join(str(passed[-1].get("place") or "").split())
    return ""


def in_house(block=None):
    """她这会儿是不是在屋里（True/False；说不准返回 None）。

    先看细节（最近那件事的 place），再退回规划（这段的标题）。
    「出去一趟」只有待在屋里才成立：人本来就在集市上，谈不上再出门。
    """
    place = current_place()
    if place:
        if any(w in place for w in INDOOR_WORDS):
            return True
        if any(w in place for w in OUT_WORDS):
            return False
    b = block if isinstance(block, dict) else (current_activity() or {})
    title = str(b.get("title") or "")
    if any(w in title for w in INDOOR_WORDS):
        return True
    if any(w in title for w in OUT_WORDS):
        return False
    return None


def wind_down_now(ts=None):
    """此刻是不是「睡前收尾」那一段：她还没睡，但下一段就要睡了。

    收尾段（洗漱、收拾、钻被窝）既不算忙，也不等于闲着能开电脑玩儿，
    所以单拎出来：能回话，但不该主动去冲浪、发说说、改签名。
    """
    blocks = today_blocks()
    if not blocks:
        return False
    now = time.localtime(ts or time.time())
    cur = now.tm_hour * 60 + now.tm_min
    for i, b in enumerate(blocks):
        start = _hm_minutes(b.get("start"), 0)
        end = _hm_minutes(b.get("end"), 0)
        inside = (start <= cur < end) if start <= end else (cur >= start or cur < end)
        if not inside:
            continue
        if b.get("sleep"):
            return False
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if not (nxt and nxt.get("sleep")):
            return False
        # 只有贴着睡觉的那一小段才算收尾：一段五小时的闲逛后面接睡觉不算，
        # 不然整个傍晚都会被当成"准备睡"，群里一句都不回
        return (end - cur) <= 60
    return False


def schedule_text(force_new=False):
    """当天日程：时间段与当前所处时段。

    只输出日程本身。挂在时段上的事件属于另一层，不在这里列出。
    """
    blocks = today_blocks(force_new=force_new)
    if not blocks:
        return ""
    lines = ["%s-%s %s" % (b.get("start"), b.get("end"), b.get("title"))
             for b in blocks]
    act = current_activity()
    out = "今天的日程：\n" + "\n".join(lines)
    if act:
        out += "\n现在在做：%s" % act.get("title")
    return out


def schedule_prompt():
    blocks = today_blocks()
    if not blocks:
        return ""
    now = time.localtime()
    cur = now.tm_hour * 60 + now.tm_min
    act, nxt = None, None
    for i, block in enumerate(blocks):
        start = _hm_minutes(block.get("start"), 0)
        end = _hm_minutes(block.get("end"), 0)
        inside = (start <= cur < end) if start <= end else (cur >= start or cur < end)
        if inside:
            act = block
            if i + 1 < len(blocks):
                nxt = blocks[i + 1]
            break
    wake = _wake_time(blocks)
    bed = _bed_time(blocks)
    if _hm_minutes(bed, 0) and _hm_minutes(bed, 0) < _hm_minutes(wake, 0):
        bedtime = "今晚要熬到 %s 才睡" % bed
    else:
        bedtime = "%s 左右睡" % bed
    text = ("\n\n【你今天的安排】是你自己的事，不是等对方的消息。"
            "今天 %s 起、%s。聊天时随口带过就行，别每次都复述自己在做什么。"
            % (wake, bedtime))
    if act:
        text += "\n现在这个点，你正在「%s」。" % act.get("title")
        if act.get("busy"):
            text += "手头有正事，语气可以敷衍一点、话更短，但别不回。"
        if nxt:
            text += "接下来是 %s 的「%s」。" % (nxt.get("start"), nxt.get("title"))
    return text

REM_LOCK = threading.Lock()


def _migrate_reminders():
    """老的 提醒队列.yaml 并进作息卡的「提醒」段（只做一次）。"""
    try:
        from 核心.框架.运行状态 import _find_card
        old = _find_card("提醒队列.yaml")
        if not old or not os.path.exists(old):
            return
        d = yaml_load(old, {}) or {}
        rows = [r for r in (d.get("reminders") or []) if isinstance(r, dict)]
        state = load_schedule_state()
        if rows and not state.get("提醒"):
            state["提醒"] = rows
            save_schedule_state(state)
        os.remove(old)
        log("[提醒] 提醒队列.yaml 已并进作息卡的「提醒」段")
    except Exception as e:                             # noqa: BLE001
        log("[提醒] 合并提醒队列失败: %s" % e)


def load_reminders():
    try:
        data = load_schedule_state().get("提醒")
        return [r for r in (data or []) if isinstance(r, dict) and r.get("when")]
    except Exception as e:
        log("读取作息卡里的提醒失败: %s" % e)
        return []

_migrate_reminders()
REMINDERS = load_reminders()

def save_reminders():
    """落盘：一条不丢（提醒是她答应过人的事）。"""
    try:
        with REM_LOCK:
            keep = sorted([r for r in REMINDERS],
                          key=lambda r: r.get("when", 0))
        state = load_schedule_state()
        state["提醒"] = keep
        save_schedule_state(state)
    except Exception as e:
        log("写入 提醒.yaml 失败: %s" % e)

def add_reminder(uid, when_ts, text):
    with REM_LOCK:
        rid = int(time.time() * 1000) % 100000000
        REMINDERS.append({"id": rid, "uid": str(uid), "when": float(when_ts),
                          "text": str(text), "sent": False})
    save_reminders()
    return rid

def parse_when(arg):
    """解析「18:30」「10-30 09:00」「2026-10-30 09:00」「+30m」「2h」。"""
    arg = (arg or "").strip()
    m = re.match(r"^\+?(\d+)\s*(m|min|分钟|h|hour|小时)\s*(?:后|之后|以后)?\s*(.*)$", arg)
    if m:
        seconds = int(m.group(1)) * (3600 if m.group(2) in ("h", "hour", "小时") else 60)
        return time.time() + seconds, m.group(3).strip()
    now = time.localtime()
    for fmt, feed in (("%Y-%m-%d %H:%M", None), ("%m-%d %H:%M", now.tm_year), ("%H:%M", None)):
        try:
            if feed:
                ts = time.mktime(time.strptime("%d-%s" % (feed, arg[:11]), "%Y-%m-%d %H:%M"))
                rest = arg[11:].strip()
            else:
                ts = time.mktime(time.strptime(arg[:len(time.strftime(fmt))], fmt))
                rest = arg[len(time.strftime(fmt)):].strip()
        except Exception:
            continue
        if fmt == "%H:%M":
            lt = time.localtime(ts)
            ts = time.mktime((now.tm_year, now.tm_mon, now.tm_mday,
                              lt.tm_hour, lt.tm_min, 0, 0, 0, -1))
            if ts <= time.time():
                ts += 86400
        return ts, rest
    return 0, arg



# ================================================================
# 能力自注册 —— 把日程能力登记进框架的「能力表」，对话大脑按名取，
# 不再 import 本模块（彻底解耦，日程可插拔/拆仓）。取不到时对话大脑降级。
# ================================================================
def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("日程.life_block", life_block)
        注册能力("日程.warm_up", warm_up)
        注册能力("日程.current_activity", current_activity)
        注册能力("日程.schedule_text", schedule_text)
        注册能力("日程.schedule_prompt", schedule_prompt)
        注册能力("日程.add_reminder", add_reminder)
        注册能力("日程.parse_when", parse_when)
        注册能力("日程.load_schedule_state", load_schedule_state)
        注册能力("日程.save_schedule_state", save_schedule_state)
        注册能力("日程.today_events", today_events)
    except Exception:            # noqa: BLE001 —— 框架能力表没就绪时不挡模块加载
        pass


_注册能力()


def _注册服务():
    try:
        from 核心.框架.服务 import 注册服务
        注册服务("日程.warm_up", warm_up, 线程名="schedule")
    except Exception:            # noqa: BLE001
        pass


_注册服务()
