"""让模型来做「要不要做、做什么」的判断。

设计原则：
  - 每个动作先问模型，模型给出结构化结论（JSON）；
  - 模型不可用 / 输出不合规 → 返回 None，这一次不做，不拿规则替它答；
  - 所有判断都写日志，方便回溯她「为什么这么做」。
"""

import json
import re

from 核心.框架.运行状态 import log, persona_name

ASK_WANT_PIC = (
    "你刚写好一句话，准备发出去：\n"
    "%s\n"
    "\n"
    "要不要再配一张插画一起发？能想出画面（在某个地方、看见什么、手上拿着什么、心情特别）就配，\n"
    "纯吐槽一句、什么画面都没有就不用——配了也别是凑数的一张。"
)

def _extract_json(text):
    """从模型输出里抠出 JSON 对象。容忍：前后废话、``` 包裹、模型自我修正
    （多段 JSON 混推理文本→取最后一个完整的）、零宽字符、结尾截断。"""
    if not text:
        return None
    raw = str(text)
    # 零宽字符（U+200B/C/D、U+FEFF）会混在字符串里让 json.loads 炸掉
    raw = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", raw)
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.M).strip()
    # 1) 直接整段就是 JSON
    try:
        return json.loads(raw)
    except Exception:
        pass
    # 2) 从后往前找 {…} 候选（模型自我修正时最后一段才是最终答案）
    candidates = []
    depth, start = 0, None
    for i, ch in enumerate(raw):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    candidates.append(raw[start:i + 1])
                    start = None
    for seg in reversed(candidates):
        try:
            return json.loads(seg)
        except Exception:
            continue
    # 3) 截断的 JSON：从最后一个 { 开始补括号救回来
    if not candidates:
        last = raw.rfind("{")
        if last >= 0:
            seg = raw[last:]
            for 补 in ('"}', '"}}', '}', '}}'):
                try:
                    return json.loads(seg + 补)
                except Exception:
                    continue
    elif candidates:
        seg = candidates[-1]
        for 补 in ('}', '"}', '}}', '"}}'):
            try:
                return json.loads(seg + 补)
            except Exception:
                continue
    return None


def _query(instruction, format_hint, max_tokens=120):
    """问模型要一个 JSON 结论；失败返回 None。"""
    try:
        from 核心.框架.对话大脑 import llm_quick          # 延迟导入，避免循环
    except Exception:                             # noqa: BLE001
        return None

    prompt = ("%s\n\n只输出一个 JSON 对象，不要解释、不要代码块。\n格式：%s"
              % (instruction, format_hint))
    try:                                    # 判断也要照她自己攒的经验来
        from 核心.框架.能力 import 取能力
        _wl = 取能力("学习.with_lessons")
        if _wl:
            prompt = _wl(prompt)
    except Exception:                       # noqa: BLE001
        pass
    try:
        text = llm_quick(prompt, max_tokens=max_tokens, temperature=0.7)
    except Exception as e:                        # noqa: BLE001
        log("[判断] 调用失败: %s" % e)
        return None

    data = _extract_json(text)
    if not isinstance(data, dict):
        log("[判断] 输出不是 JSON: %s" % str(text))
        return None
    return data


def ask(instruction, max_tokens=120):
    """问模型一个"做不做"的问题；失败返回 None。"""
    return _query(instruction,
                  '{"do": true 或 false, "reason": "一句话", "extra": "可选"}',
                  max_tokens)


def should_reply(kind, sit, text, extra=""):
    """要不要回这条消息。返回 (True/False, 理由)；模型不可用返回 (None, ...)。

    这里只摆事实：她在干什么、忙不忙、心情如何、对方说了什么。
    "这时候该不该应声"是她自己的分寸，写在她攒下的经验里——不在代码里替她定调。
    """
    phase = sit.get("phase")
    scene = {"sleep": "你正睡着，被这条消息吵醒", "busy": "你正忙着手上的事",
             "free": "你正好闲着"}.get(phase, "你在发呆")

    where = "群聊" if kind == "group" else "私聊"
    instruction = (
        "你是 %s，有点自恋、毒舌但心软的旅行魔女。\n"
        "%s；心情 %s；手头在「%s」。\n"
        "这是%s里刚收到的一条：%s\n%s\n"
        "问题：这条消息你现在要回吗？"
        % (persona_name(), scene, sit.get("mood"), sit.get("activity") or "发呆",
           where, str(text or "").replace("\n", " "), extra))

    data = ask(instruction, max_tokens=120)
    if not data or "do" not in data:
        return None, "模型不可用"
    decision = bool(data.get("do"))
    reason = str(data.get("reason") or "")
    log("[判断] %s消息 → %s（%s）" % ("群" if kind == "group" else "私聊",
                                     "回" if decision else "不回", reason or "无理由"))
    return decision, reason


def pick_index(question, count, tag=""):
    """让模型在 1..count 里挑一个编号，返回下标（0 起）。模型没给出返回 None。"""
    if count <= 0:
        return 0
    data = _query(question + "\n从 1 到 %d 里挑一个，不要挑别的。" % count,
                  '{"pick": 1 到 %d 之间的数字, "reason": "一句话"}' % count,
                  max_tokens=90)
    if not data:
        log("[判断] %s → 模型没给出编号" % (tag or "挑选"))
        return None
    raw = data.get("pick")
    try:
        idx = int(str(raw).strip()) - 1
    except Exception:                             # noqa: BLE001
        log("[判断] %s → 模型给的编号不是数字: %r" % (tag or "挑选", raw))
        return None
    if not (0 <= idx < count):
        log("[判断] %s → 模型给的编号超出范围: %r" % (tag or "挑选", raw))
        return None
    log("[判断] %s → 第 %d 个（%s）" % (tag or "挑选", idx + 1,
                                    str(data.get("reason") or "") or "无理由"))
    return idx


def yes_no(instruction, tag=""):
    """是非判断：模型说做就做，说不做就不做；模型没答返回 None（这次不做）。"""
    data = ask(instruction, max_tokens=90)
    if not data or "do" not in data:
        log("[判断] %s → 模型没答" % (tag or "是非"))
        return None
    decision = bool(data.get("do"))
    log("[判断] %s → %s（%s）" % (tag or "是非", "要" if decision else "不要",
                                 str(data.get("reason") or "") or "无理由"))
    return decision


def want_picture(text, tag="配图"):
    """这句话值不值得配一张插画一起发。交给她自己判断，不掷骰子。

    说说、主动开口都用这一处：值不值得配，她最清楚；掷概率就会"想配的没配上、
    随口一句却配了图"。
    """
    return yes_no(ASK_WANT_PIC % (str(text or ""),), tag=tag)


def delay_seconds(reply, incoming="", sit=None, cap=90.0, floor=0.4):
    """这条回复该"打"多久。交给模型估；模型没给出秒数就只等 floor。"""
    from 核心.框架.能力 import 取能力
    situation = 取能力("情绪.situation", lambda: {})

    sit = sit or situation()
    data = _query(
        "你是 %s，正在 QQ 上回消息。\n"
        "对方发来：%s（%d 字）\n你要回：%s（%d 字）\n"
        "你此刻%s，心情 %s。\n"
        "估算你读完再敲完需要多少秒。忙或懒就慢些，顺手就快些；"
        "别超过 %.0f 秒。"
        % (persona_name(), str(incoming or ""), len(incoming or ""),
           str(reply or ""), len(reply or ""),
           {"sleep": "在睡觉", "busy": "正忙"}.get(sit.get("phase"), "闲着"),
           sit.get("mood"), cap),
        '{"delay": 秒数（数字）, "reason": "一句话"}', max_tokens=80)

    wait = None
    if isinstance(data, dict) and isinstance(data.get("delay"), (int, float)):
        wait = float(data["delay"])

    if wait is None:
        log("[节奏] 模型没给出秒数，不等")
        return floor

    return max(floor, min(wait, cap if cap > 0 else wait))


def 拆条(text, cap=6.0):
    """把一条长回复拆成几条短消息分开发，间隔也一起定。模型判，挂了整条发。

    为什么交给模型：纯标点断句判不出「好家伙，还整上...了😂」该整句、「堵门上了呀，沫雪」
    该断——逗号前是感叹短语还是可断点，是语义的事。模型懂语义、连「该隔多久」一起给，
    才像真人连发。返回 [{'text': 这条, 'gap': 发完这条到下一条隔几秒}, ...]，最后一条 gap=0。
    """
    raw = str(text or "").strip()
    if not raw:
        return []
    data = _query(
        "你刚想好一句回复，准备发出去。真人会把它拆成几条短消息连发（一条一个意思），\n"
        "并在心里估每条之间隔多久（手上打字的停顿）。请把这句回复拆成 1~%d 条连发的消息，\n"
        "每条给一个到下一条的间隔秒数（最后一条给 0）。\n"
        "拆条要求：按语义断句，一条一个意思，别把「好家伙，还整上门了」这种完整感叹硬拆；\n"
        "句尾重复堆叠的笑声（哈哈/哈哈哈/呜呜呜）去掉，单个语气词（呀/啦/吗）留着；\n"
        "表情（😂）和问号感叹号保留。间隔别超过 %.0f 秒。\n"
        "要发的回复：「%s」" % (6, cap, raw),
        '{"msgs": [{"text": "这条内容", "gap": 到下一条的秒数}], "reason": "一句话"}',
        max_tokens=400)

    msgs = data.get("msgs") if isinstance(data, dict) else None
    if not isinstance(msgs, list) or not msgs:
        # 模型挂了 / 不合规：整条发
        return [{"text": raw, "gap": 0.0}]
    out = []
    for m in msgs:
        if not isinstance(m, dict):
            continue
        t = str(m.get("text") or "").strip()
        if not t:
            continue
        g = m.get("gap", 0.0)
        try:
            g = float(g)
        except (TypeError, ValueError):
            g = 0.0
        out.append({"text": t, "gap": max(0.0, min(g, cap))})
    if not out:
        return [{"text": raw, "gap": 0.0}]
    out[-1]["gap"] = 0.0          # 最后一条不等
    return out
