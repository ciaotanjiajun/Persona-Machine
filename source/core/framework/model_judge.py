"""让模型来做「要不要做、做什么」的判断。

设计原则：
  - 每个动作先问模型，模型给出结构化结论（JSON）；
  - 模型不可用 / 输出不合规 → 返回 None，这一次不做，不拿规则替它答；
  - 所有判断都写日志，方便回溯她「为什么这么做」。
"""

from core.framework.loose_json import 解析JSON对象
from core.framework.runtime_state import log, persona_name

# 判断提示词统一「固定骨架在前、每轮动态在后」：
# 中转站按前缀缓存，llm_quick 又是单条 user message，所以只有从头开始的最长相同段
# 才吃得到缓存。dynamic= 里装每轮会变的现场/输入，一律拼在最后；
# 学习经验仍由 学习.learning_prompt 每轮动态取，不固化进静态段（插件是动态的）。
ASK_WANT_PIC = (
    "你刚写好一句话，准备发出去。\n"
    "要不要再配一张插画一起发？能想出画面（在某个地方、看见什么、手上拿着什么、心情特别）就配，\n"
    "纯吐槽一句、什么画面都没有就不用——配了也别是凑数的一张。"
)

def _extract_json(text):
    """模型按约定只回一个 JSON 对象；不是对象就当它没答，不补字段、不改语义。

    真实回包偶尔带格式噪声：```json 代码围栏（12-19 02:58 目的提炼整轮被丢）、
    内嵌 ASCII 引号、尾逗号、JSON 后多一个 } / 反引号 / 说明——交给共享的
    宽松JSON 只修这些噪声；被 max_tokens 截断的半截 JSON 修不了，仍返回 None。
    """
    return 解析JSON对象(text)


def _query(instruction, format_hint, max_tokens=300, dynamic=""):
    """问模型要一个 JSON 结论；失败返回 None。

    instruction 是固定骨架（人设 + 规矩 + 输出契约），dynamic 是每轮会变的现场/输入，
    拼在最后，别插进骨架中间——否则前缀到第一行就断，缓存命中率永远上不去。
    """
    try:
        from core.framework.brain import llm_quick          # 延迟导入，避免循环
    except Exception:                             # noqa: BLE001
        return None

    prompt = ("%s\n\n只输出一个 JSON 对象，不要解释、不要代码块。\n格式：%s"
              % (instruction, format_hint))
    try:                                    # 判断也要照她自己攒的经验来；经验块放最前，前缀缓存才吃得到
        from core.framework.capability import 取能力
        _lp = 取能力("学习.learning_prompt")
        if _lp:
            _lessons = _lp() or ""
            if _lessons:
                prompt = _lessons + "\n" + prompt
    except Exception:                       # noqa: BLE001
        pass
    if dynamic:
        prompt = prompt + "\n\n" + dynamic
    try:
        text = llm_quick(prompt, max_tokens=max_tokens, temperature=0.7)
    except Exception as e:                        # noqa: BLE001
        log("[判断] 调用失败: %s" % e)
        return None

    if not str(text or "").strip():
        # 模型没回（接口 502/超时/冷却中，llm_quick 会返回空串/None）—— 不是格式错，
        # 别记成「输出不是 JSON」，不然查日志会误以为解析层挂了。
        log("[判断] 模型没回，这轮不判")
        return None
    data = _extract_json(text)
    if not isinstance(data, dict):
        log("[判断] 输出不是 JSON: %s" % str(text))
        return None
    return data


def ask(instruction, max_tokens=300, dynamic=""):
    """问模型一个"做不做"的问题；失败返回 None。

    max_tokens 300：do/reason/extra（配图画面的描述）常超过 120 token，
    12-17～12-18 有 6 次写到一半被截断（半截 JSON 解析不了，整轮白丢）。
    """
    return _query(instruction,
                  '{"do": true 或 false, "reason": "一句话", "extra": "可选"}',
                  max_tokens, dynamic=dynamic)


def should_reply(kind, sit, text, extra=""):
    """要不要回这条消息。返回 (True/False, 理由)；模型不可用返回 (None, ...)。

    这里只摆事实：她在干什么、忙不忙、心情如何、对方说了什么。
    "这时候该不该应声"是她自己的分寸，写在她攒下的经验里——不在代码里替她定调。
    固定人设与问法在前，每轮变的现场/消息放 dynamic 末尾，前缀缓存才吃得到。
    """
    phase = sit.get("phase")
    scene = {"sleep": "你正睡着，被这条消息吵醒", "busy": "你正忙着手上的事",
             "free": "你正好闲着"}.get(phase, "你在发呆")

    where = "群聊" if kind == "group" else "私聊"
    instruction = (
        "你是 %s，有点自恋、毒舌但心软的旅行魔女。\n"
        "这是%s里刚收到的一条消息。要不要回，照你自己攒的经验拿分寸；\n"
        "问题：这条消息你现在要回吗？"
        % (persona_name(), where))
    dynamic = (
        "%s；心情 %s；手头在「%s」。\n"
        "消息：%s%s"
        % (scene, sit.get("mood"), sit.get("activity") or "发呆",
           str(text or "").replace("\n", " "),
           ("\n" + str(extra)) if extra else ""))

    data = ask(instruction, max_tokens=300, dynamic=dynamic)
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


def yes_no(instruction, tag="", dynamic=""):
    """是非判断：模型说做就做，说不做就不做；模型没答返回 None（这次不做）。"""
    data = ask(instruction, max_tokens=240, dynamic=dynamic)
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
    return yes_no(ASK_WANT_PIC, dynamic=("你刚写好：「%s」" % str(text or "")), tag=tag)


def delay_seconds(reply, incoming="", sit=None, cap=90.0, floor=0.4):
    """这条回复该"打"多久。交给模型估；模型没给出秒数就只等 floor。"""
    from core.framework.capability import 取能力
    situation = 取能力("情绪.situation", lambda: {})

    sit = sit or situation()
    data = _query(
        "你是 %s，正在 QQ 上回消息。\n"
        "估算你读完再敲完需要多少秒。忙或懒就慢些，顺手就快些；"
        "别超过 %.0f 秒。"
        % (persona_name(), cap),
        '{"delay": 秒数（数字）, "reason": "一句话"}', max_tokens=80,
        dynamic=(
            "对方发来：%s（%d 字）\n你要回：%s（%d 字）\n"
            "你此刻%s，心情 %s。"
            % (str(incoming or ""), len(incoming or ""),
               str(reply or ""), len(reply or ""),
               {"sleep": "在睡觉", "busy": "正忙"}.get(sit.get("phase"), "闲着"),
               sit.get("mood"))))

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
        "表情（😂）和问号感叹号保留。间隔别超过 %.0f 秒。" % (6, cap),
        '{"msgs": [{"text": "这条内容", "gap": 到下一条的秒数}], "reason": "一句话"}',
        max_tokens=800, dynamic=("要发的回复：「%s」" % raw))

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
