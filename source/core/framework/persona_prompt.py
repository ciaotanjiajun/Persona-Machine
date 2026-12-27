# -*- coding: utf-8 -*-
"""人设与提示词片段：名字、场景、换装转发、口语时间、自我层面板、行事规矩、时间口径。

只读配置与全局状态；插件能力通过 能力.取能力 延迟获取。
"""

import time

from core.framework.config import CFG, cfg_get
from core.framework.logger import log
from core.framework.global_state import GLOBAL, _global_save


# 求助现场：reason/app/seen 三个字段是给聊天脑留的凭据——她截图求助时自己被登录窗挡住，
# 如果不把「哪个软件、屏幕上写的什么」记下来，回到聊天里被问「你用迅雷干嘛」时
# 她手里一条凭据都没有，只能凭人设嘴硬否认（2026-11-06 就这么尬过一次）。
HELP_STATE = {"suspended": False, "ts": 0.0, "last_msg": 0.0,
              "reason": "", "app": "", "seen": ""}


def persona_name():
    """她叫什么。人设卡片里的「名字」，代码里不许再写死人名。"""
    return str(CFG.get("名字") or "").strip()


def scene_now():
    """她此刻在哪儿、在做什么——一句话。

    为什么要有：她的照片/插画以前只对得上衣服，对不上地方。日程说她"在集市淘旧书"，
    画出来却是空无一物的白底；她说"我在旧磨坊"，背景还是家里。人设能编，
    生活痕迹编不出来——这一句就是把"痕迹"喂给生图和自述。
    """
    bits = []
    try:
        from core.framework.capability import 取能力
        current_activity = 取能力("生活.current_activity", lambda: {})
        act = current_activity() or {}
        title = str(act.get("title") or "").strip()
        place = str(act.get("place") or "").strip()
        if title:
            bits.append(title)
        if place:
            bits.append(place)
    except Exception:                             # noqa: BLE001
        pass
    try:
        from core.framework.capability import 取能力
        from core.framework.extension_api import 模块 as _扩展模块_2191
        _时刻 = getattr(_扩展模块_2191('life_scene'), '_时刻')
        today_events = 取能力("生活.today_events", lambda: [])
        now_hm = time.strftime("%H:%M")
        evs = [e for e in (today_events() or [])
               if isinstance(e, dict) and _时刻(e.get("at")) <= now_hm]
        if evs:
            last = evs[-1]
            if last.get("place"):
                bits.append("那边是%s" % str(last.get("place")))
            if last.get("what"):
                bits.append("刚在%s" % str(last.get("what")))
    except Exception:                             # noqa: BLE001
        pass
    try:
        from core.framework.runtime_state import clock_note        # 自己模块，直接调
        bits.append(clock_note())
    except Exception:                             # noqa: BLE001
        pass
    out = "；".join([b for b in bits if b])
    return out


# ---- 换装（配色 + 服饰）挪到 插件/换装皮肤/换装皮肤.py（2026-12-03「一个插件一个 py」）----
# 这里只留转发壳，保持老的 import 名（对话大脑 import look_text）不坏。
# 真逻辑在插件里，用 取能力 拿（延迟调用，避免 运行状态 ↔ 插件 循环 import）。
def _换装能力(名, 默认=None):
    try:
        from core.framework.capability import 取能力
        return 取能力("换装." + 名, 默认)
    except Exception:                             # noqa: BLE001
        return 默认


def outfit_now():
    f = _换装能力("outfit_now")
    return f() if f else {}


def current_version():
    f = _换装能力("current_version")
    return f() if f else {}


def look_text():
    f = _换装能力("look_text")
    return f() if f else str(CFG.get("外貌") or "")




def minutes_since(ts):
    if not ts:
        return None
    return int((time.time() - float(ts)) / 60)


def ago_text(minutes):
    """「多久以前」给她看的说法：只给口语档位，不给精确分钟。

    为什么：现场里写「47 分钟前」，她张嘴就是「你都 47 分钟没回我了」——
    人不会掐表说话，那是一台仪表盘在撒娇。所以一律换成模糊档：
    刚才 / 没多大会儿 / 一刻钟前 / 小半个钟头前 / 半个多钟头前 /
    一两个钟头前 / 三四个钟头前 / 大半天前 / 昨天 / 好些天前。
    """
    if minutes is None:
        return "还没"
    m = int(minutes)
    if m <= 1:
        return "刚才"
    if m <= 5:
        return "没多大会儿前"
    if m <= 15:
        return "一刻钟前"
    if m <= 35:
        return "小半个钟头前"
    if m <= 75:
        return "半个多钟头前"
    if m <= 150:
        return "一两个钟头前"
    if m <= 300:
        return "三四个钟头前"
    if m <= 720:
        return "大半天前"
    if m <= 1800:
        return "昨天"
    return "好些天前"




PANEL_MAX = int(cfg_get("框架.self.panel_max_chars")) or 10 ** 9   # 0 = 不限


def self_panel_text():
    """她自己的「我·此刻」面板：只读现有状态，≤300 字符。

    和 radar_text 一样是提示词的一块，不再单独存一份文件——
    文档 A 要的是"旁边的自我层"，不是第二个状态库。
    """
    from core.framework.capability import 取能力
    mood_now = 取能力("情绪.mood_now", lambda: 'normal')
    current_activity = 取能力("生活.current_activity", lambda: {})
    _ls = 取能力("记忆.latest_self_line")
    latest_self_line = _ls if _ls else (lambda: "")
    _op = 取能力("学习.open_project")
    _oq = 取能力("学习.open_questions")
    open_project = _op if _op else (lambda: None)
    open_questions = _oq if _oq else (lambda limit=1: [])

    mood = {"normal": "心情还行", "angry": "生着闷气", "ignored": "有点被冷落"}.get(
        mood_now(), "心情还行")
    act = current_activity() or {}
    where = act.get("title") or "闲着"
    state = "睡着" if act.get("sleep") else ("忙" if act.get("busy") else "空闲")
    lines = ["【我·此刻】我是伊蕾娜。嘴硬心软、护短、先怼再给台阶。",
             "此刻：%s｜%s（%s）" % (mood, where, state)]
    proj = open_project()
    if proj:
        lines.append("我在做：%s" % proj)
    q = open_questions()
    if q:
        lines.append("我最近想知道：%s" % q)
    last = latest_self_line()
    if last:
        lines.append("昨天我给自己记的是：%s" % last)
    lines.append("我可以说不，也可以说不知道。")
    text = "\n".join(lines)
    return text[:PANEL_MAX].rstrip() + ("…" if len(text) > PANEL_MAX else "")


def self_panel_for(key):
    """要不要把面板拼进提示词：开关开 + 这个会话今天还没注过。

    默认关（文档 P2）。开关在 行为规则.yaml 的 self.panel_inject。
    """
    if not bool(cfg_get("框架.self.panel_inject")):
        return ""
    stamp = "%s:%s" % (time.strftime("%Y-%m-%d"), key)
    if str(GLOBAL.get("panel_injected") or "") == stamp:
        return ""
    try:
        text = self_panel_text()
    except Exception as e:                                    # noqa: BLE001
        log("[自我层] 面板生成失败，跳过注入：%s" % e)
        return ""
    if not text:
        return ""
    GLOBAL["panel_injected"] = stamp
    _global_save()
    log("[自我层] 面板注入一次（%d 字）" % len(text))
    return "\n\n" + text


def radar_text():
    """给大模型的跨频道雷达。"""
    lp = minutes_since(GLOBAL.get("last_private"))
    lg = minutes_since(GLOBAL.get("last_group"))
    lq = minutes_since(GLOBAL.get("last_qzone"))
    from core.framework.capability import 取能力
    _mood_now = 取能力("情绪.mood_now", lambda: 'normal')   # 延迟导入
    fmt = lambda m: "还没聊过" if m is None else ago_text(m)
    return ("\n\n【跨频道雷达】这是真实数据，别瞎猜：\n"
            "- 老主顾最后一次找你私聊是 %s。\n"
            "- 老主顾最后一次在群里说话是 %s。\n"
            "- 你最后一次在空间互动是 %s。\n"
            "- 你当前的心情是 %s。\n"
            "请根据这些真实情况，决定你现在该温柔、吃醋、生气还是高冷。"
            % (fmt(lp), fmt(lg), fmt(lq), _mood_now()))


def rules_prompt(*keys):
    """把「行事规矩」拼进提示词（一个人格一套，账号通用）。

    这些原本是 py 里写死的清单（哪些软件能开、哪些词该反问、有人打探管理员怎么应付…），
    都是「怎么判断」的事。判断交给模型照规矩做，代码只留接口和节流。
    keys 为空就把整段规矩都给。

    规矩分两类、按「一个插件一个文件」落盘（2026-12-03）：
      · 说话/应对规矩（never_ai/say_human/privacy…）→ 通用规则.yaml 的 rules 下；
      · 插件自己的规矩（play_apps 冲浪 / unknown_slang 查词典 / modern_words 记现代词…）
        → 各自插件文件的插件段下（网络梗库.play_apps、记忆学习.modern_words…）。
    所以这里按 key **全 CFG 找**：先 rules[key]，再在各插件段里找 [key]，谁有算谁。
    """
    def _全找(key):
        rules = CFG.get("rules")
        if isinstance(rules, dict) and key in rules:
            return rules.get(key)
        for 段名 in ("记忆学习", "网络梗库", "动作路线", "生活现场", "情绪引擎"):
            段 = CFG.get(段名)
            if isinstance(段, dict) and key in 段:
                return 段.get(key)
        return None
    if keys:
        picked = [(k, _全找(k)) for k in keys]
    else:
        # 没点名就给全部：rules（说话规矩）+ 各插件段里点名的那几条规矩
        picked = []
        rules = CFG.get("rules") or {}
        if isinstance(rules, dict):
            picked += list(rules.items())
        for 段名 in ("记忆学习", "网络梗库"):
            段 = CFG.get(段名) or {}
            for k in ("play_apps", "play_window", "desktop_exclude", "login_windows",
                      "unknown_slang", "modern_words"):
                if isinstance(段, dict) and k in 段:
                    picked.append((k, 段[k]))
    lines = []
    for _name, val in picked:
        if isinstance(val, (list, tuple)):
            val = "\n".join("- %s" % str(v).strip() for v in val if str(v).strip())
        val = str(val or "").strip()
        if val:
            lines.append(val)
    if not lines:
        return ""
    return ("\n\n【你自己的行事规矩】这些是你自己定的，按它判断，别等人重复：\n"
            + "\n".join(lines))


def clock_note(now=None, 精确=False):
    """时间口径：给所有「要说出几点」的提示词用。

    0 点以后到今天天亮前才算凌晨；23 点刚过还是今晚的深夜。
    不给这口径，模型看到「现在 23:02」+「你正睡着」，就会顺口说她凌晨被吵醒。

    **默认不报精确分钟**（精确=False）：模型看到精确分钟就照抄进回复，
    跟 say_time 规则「不许报精确的分钟数」直接矛盾。只说大概时段。
    真要报钟点（被问「几点了」、设提醒）才用 精确=True。
    """
    now = now or time.localtime()
    hhmm = time.strftime("%H:%M", now)
    hour = now.tm_hour
    if hour < 6:
        段 = "凌晨，天还没亮"
    elif hour < 9:
        段 = "早上"
    elif hour < 12:
        段 = "上午"
    elif hour < 14:
        段 = "中午"
    elif hour < 18:
        段 = "下午"
    elif hour < 23:
        段 = "今晚，还没到 0 点，别说成凌晨"
    else:
        段 = "今晚的深夜，还没到 0 点，不算凌晨；别说成凌晨、半夜起夜或天快亮"
    if 精确:
        return "%s（%s）" % (hhmm, 段)
    return 段


def self_action_text(window_min=45):
    """她自己动过电脑的记录，给聊天提示词用（冲浪日志 + 求助现场）。

    为什么要这段：冲浪（自己玩电脑）和聊天是两条隔离的流程，冲浪的动作
    只喂给「下次冲浪开什么」，从来进不了聊天上下文。于是她 40 秒前刚开过迅雷，
    被人问「你用迅雷干嘛」时手里一条凭据都没有，只能凭人设嘴硬说「我没用迅雷」。
    这里把最近几笔自己的动作 + 还在时效内的求助现场交给大模型，让她认账。
    """
    lines = []
    now = time.time()
    try:
        from core.framework.capability import 取能力
        _le = 取能力("冲浪.load_explore")
        hist = _le()[:] if _le else []
    except Exception:                             # noqa: BLE001
        hist = []
    for item in hist:
        if not isinstance(item, dict):
            continue
        summary = str(item.get("summary") or "").strip()
        try:
            ts = float(item.get("ts") or 0.0)
        except (TypeError, ValueError):
            ts = 0.0
        if not summary or ts <= 0:
            continue
        if now - ts > 180 * 60:                    # 太久远的不算「刚做过」
            continue
        gap = int((now - ts) // 60)
        when = ago_text(gap)
        lines.append("- %s：%s" % (when, summary))
    reason = str(HELP_STATE.get("reason") or "").strip()
    try:
        _hs_ts = float(HELP_STATE.get("ts") or 0.0)
    except (TypeError, ValueError):
        _hs_ts = 0.0
    if reason and now - _hs_ts <= window_min * 60:
        app = str(HELP_STATE.get("app") or "").strip()
        seen = str(HELP_STATE.get("seen") or "").strip()
        line = "- 刚才：你自己开了%s，被「%s」挡住没法继续，" \
               "截图发给老主顾让他帮你登录/验证" % ("「%s」" % app if app else "个软件", reason)
        if seen:
            line += "（屏幕上写着：%s）" % seen
        lines.append(line)
    if not lines:
        return ""
    return ("\n\n【你自己刚动过电脑】下面这些是你自己干的，不是对方编的；"
            "他问起来就照实认、说清楚你在干什么，别装没这回事、也别否认：\n"
            + "\n".join(lines))
