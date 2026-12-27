# -*- coding: utf-8 -*-
"""主动行为与跨频道仲裁：全局状态触碰、能不能做、待补发队列、吃醋、暂停。

依赖 全局状态/人格提示/回复策略；插件能力通过 能力.取能力 延迟获取。
"""

import time

from core.framework.config import cfg_get
from core.framework.logger import log
from core.framework.group_chat import LAST_GROUP_REPLY
from core.framework.channel_interface import _通道接口
from core.framework.global_state import GLOBAL, _global_save
from core.framework.persona_prompt import minutes_since, ago_text
from core.framework.reply_policy import ASK_JEALOUS, _say, reply_like_human


def touch_private():
    GLOBAL["last_private"] = time.time()
    from core.framework.capability import 取能力
    cheer_up = 取能力("情绪.cheer_up", lambda *a, **k: None)        # 延迟导入，避免循环
    if cheer_up("老主顾私聊来了"):
        log("[仲裁] 老主顾私聊来了，情绪恢复正常")
        # 哄好了就把攒着的吃醋消息清掉，别再补发
        try:
            _pending_clear("jealous")
        except Exception:
            pass
    _global_save()


def touch_group(gid=None):
    GLOBAL["last_group"] = time.time()
    if gid:
        # 记下他在哪个群说话：抓包要当众抓，得知道往哪个群发
        GLOBAL["last_group_gid"] = str(gid)
    _global_save()


def group_chatting(minutes=None):
    """他们正在群里聊：老主顾最近在群里说话，她最近也在群里接过话。

    这种情况不能再私聊吃醋/追问——明明在群里跟他说得好好的，
    私聊再来一句「你冷落我」就成自相矛盾了。
    """
    cfg = cfg_get("情绪引擎.interaction")
    win = float(minutes if minutes is not None
                else cfg["group_chat_window_minutes"] or 15) * 60
    now = time.time()
    if now - (GLOBAL.get("last_group") or 0.0) > win:
        return False
    mine = [(GLOBAL.get("last_group_mine") or 0.0)]
    mine += [float(ts or 0) for ts in (LAST_GROUP_REPLY or {}).values()]
    return any(now - ts <= win for ts in mine if ts)


def touch_qzone():
    GLOBAL["last_qzone"] = time.time()
    _global_save()


ACTION_LABEL = {"greet": "主动搭话", "jealous": "吃醋", "poke": "戳一戳", "qzone": "post_moment",
                "signature": "change_signature", "profile_like": "名片点赞", "play": "冲浪分享",
                "comment": "动态评论", "browse": "逛空间", "interject": "群里插嘴",
                "reply": "私聊回复"}


def can_do(action, sit=None):
    """唯一出口：这个动作现在能不能做。返回 (bool, 原因)。"""
    from core.framework.capability import 取能力
    situation = 取能力("情绪.situation", lambda: {})      # 延迟导入，避免循环
    s = sit or situation()

    # 回复永远放行，睡觉也交给 private_guard 的极简分支去处理
    if action == "reply":
        return True, "ok"

    # 睡着了就不主动：不搭话、不发说说、不戳人、不吃醋、不自己开软件逛。
    # 被吵醒要不要回，另走 private_guard 的睡眠分支，不归这里管。
    if s.get("phase") == "sleep":
        return False, "她在睡觉"
    # 忙的时候不主动看手机玩电脑：真人忙着就不会顺手开软件刷动态点赞，
    # 这些一律排到闲下来再做（只有 reply 例外，已经在上面放行了）
    if s.get("phase") == "busy":
        return False, "她手头正忙"

    # 睡前收尾（洗漱、收拾、钻被窝）：人已经准备睡了，不会再去开电脑玩。
    # 回话仍然可以——只是短，档位由 situation 的 reply_mode 管。
    if s.get("wind_down"):
        return False, "她准备睡了"

    # 到这里只剩一件事：日程说她在闲，剩下的交给模型判断。
    # 心情、刚聊过、上次做过没有，都写进提示词当上下文，不再一票否决。
    if action == "jealous":
        if not s.get("private_cold_enough"):
            return False, "私聊还没冷场"
        if not s.get("group_active"):
            return False, "群里也不活跃"

    return True, "ok"


def set_active_lock(minutes=None):
    """主动消息发出后只记一笔「最近活跃」，不再上冷却锁。"""
    GLOBAL["last_active"] = time.time()
    _global_save()


def _pending_add(kind, payload=None):
    pend = GLOBAL.setdefault("pending", [])
    pend = [x for x in pend if x.get("kind") != kind]      # 同类只留最新一条
    pend.append({"kind": kind, "since": time.time(), "payload": payload or {}})
    GLOBAL["pending"] = pend[:]
    _global_save()
    return len(GLOBAL["pending"])


def _pending_clear(kind):
    """某个动作已经真发过了，就把队列里的同类清掉，别重复补发。"""
    pend = [x for x in (GLOBAL.get("pending") or []) if x.get("kind") != kind]
    if len(pend) != len(GLOBAL.get("pending") or []):
        GLOBAL["pending"] = pend
        _global_save()


def _run_pending(item):
    """真正执行一条攒下来的动作。"""
    from core.framework.extension_api import 模块 as _扩展模块_2364
    do_auto_greet = getattr(_扩展模块_2364('maintenance'), 'do_auto_greet')
    do_auto_play = getattr(_扩展模块_2364('maintenance'), 'do_auto_play')
    do_auto_qzone = getattr(_扩展模块_2364('maintenance'), 'do_auto_qzone')
    do_auto_signature = getattr(_扩展模块_2364('maintenance'), 'do_auto_signature')
    do_auto_profile_like = getattr(_扩展模块_2364('maintenance'), 'do_auto_profile_like')
    do_auto_qzone_comment = getattr(_扩展模块_2364('maintenance'), 'do_auto_qzone_comment')
    do_auto_qzone_browse = getattr(_扩展模块_2364('maintenance'), 'do_auto_qzone_browse')
    kind = item.get("kind")
    if kind == "jealous":
        # 到点重新判一次：冷却过了没有、这会儿忙不忙、他是不是还在群里说
        line = jealous_message()
        if not line:
            log("[仲裁] pending 吃醋到点重判，这次不吃")
            return
        owner = str(cfg_get("owners")[0])
        reply_like_human("private", owner, line)
        set_active_lock()
        return
    if kind == "poke":
        戳一戳 = _通道接口.get("do_random_poke")
        if 戳一戳 is not None:
            戳一戳()
        else:
            log("[仲裁] 通道接口 do_random_poke 未注入，跳过戳一戳")
        return
    fn = {"greet": do_auto_greet, "play": do_auto_play, "qzone": do_auto_qzone,
          "signature": do_auto_signature, "profile_like": do_auto_profile_like,
          "comment": do_auto_qzone_comment, "browse": do_auto_qzone_browse}.get(kind)
    if fn:
        fn()


def drain_pending():
    """把攒着的主动动作补发出去。返回补发条数。"""
    pend = list(GLOBAL.get("pending") or [])
    if not pend:
        return 0
    if time.time() - (GLOBAL.get("last_active") or 0.0) < 60:
        log("[仲裁] 60 秒内刚发过消息，pending 稍后再补")
        return 0
    # 她自己在睡、或者手头正忙的时候，攒着的那几条主动话就作废：
    # 忙完再翻旧账更奇怪，直接清掉
    from core.framework.capability import 取能力
    situation = 取能力("情绪.situation", lambda: {})
    phase = situation().get("phase")
    if phase in ("sleep", "busy"):
        log("[仲裁] 她正在%s，攒着的 %d 条主动动作作废"
            % ("睡觉" if phase == "sleep" else "忙", len(pend)))
        GLOBAL["pending"] = []
        _global_save()
        return 0

    now = time.time()
    keep, done = [], 0
    for item in pend:
        kind = item.get("kind")
        # since 可能被 yaml 存成字符串（'2026-12-13 20:24:24'），必须强转 float
        # 不转就是 TypeError: float - str，阶段_LLM回复 直接崩 → 全平台不回复
        _since = item.get("since")
        try:
            _since = float(_since) if _since is not None else now
        except (TypeError, ValueError):
            _since = now
        if now - _since > 7200:
            log("[仲裁] pending 过期丢弃：%s" % ACTION_LABEL.get(kind, kind))
            continue
        ok, why = can_do(kind)
        if not ok:
            keep.append(item)
            continue
        try:
            _run_pending(item)
            done += 1
            log("[仲裁] pending 补发：%s" % ACTION_LABEL.get(kind, kind))
        except Exception as e:
            log("[仲裁] pending 执行失败 %s: %s" % (kind, e))
            keep.append(item)
    GLOBAL["pending"] = keep[:]
    _global_save()
    return done




def check_can_trigger(kind):
    """薄壳：统一走 can_do。"""
    return can_do(kind)




def _compose_jealous(sit):
    """现场写一句吃醋的话，最近说过的三句明确要求别再重复。

    写不出来返回空串：宁可不吃醋，也不念写死的台词。
    """
    recent = [str(x) for x in (GLOBAL.get("jealous_recent") or [])]
    avoid = ("\n下面这几句说过，别再重复：\n- " + "\n- ".join(recent)) if recent else ""
    cold = sit.get("private_cold")
    hot = sit.get("group_hot")
    instruction = ASK_JEALOUS % (
        (("%d 来分钟" % cold) if (cold is not None and cold <= 120) else "好一阵"),
        ago_text(hot) if hot is not None else "刚才",
        avoid,
        (ago_text(minutes_since(GLOBAL.get("jealous_at")))
         if GLOBAL.get("jealous_at") else "还没抓过"),
        # 刚在私聊开过口这件事，只当现场说给她听：要不要跑群里阴阳，她自己定
        ("\n你%s刚在私聊里开口，还在等他的回音——这会儿跑群里说一句，"
         "他可能觉得你在追着他念。"
         % ago_text((time.time() - float(GLOBAL.get("last_bot_private") or 0)) / 60)
         if GLOBAL.get("last_bot_private") else ""))
    line = _say(instruction, max_tokens=40)
    if not line:
        log("[仲裁] 吃醋的话没写出来，这次不抓包")
        return ""
    recent.append(line)
    GLOBAL["jealous_recent"] = recent[:]
    GLOBAL["jealous_last_line"] = line
    _global_save()
    return line


def jealous_message():
    """私聊冷场、他却在群里聊得正欢 → 吃醋抓包。返回要发的话或 None。"""
    from core.framework.capability import 取能力
    situation = 取能力("情绪.situation", lambda: {})      # 延迟导入，避免循环
    sit = situation()

    # 日程优先：她自己睡着、或者手头正忙的时候，根本没空盯他在群里说过什么
    if sit.get("phase") in ("sleep", "busy"):
        return None

    # 你们正在同一个群里聊着：这不是冷落，是人家在群里跟你说话呢
    if group_chatting():
        return None

    now = time.time()

    # 她刚在私聊里开口（报备/追问）还在等回音这件事，不再拦她——只写进台词提示里
    # 让她自己掂量（07:50 那次报备完一分钟就在群里说"私聊就装失忆"，太怪）。

    acfg = cfg_get("情绪引擎.arbiter")
    # 同一个"他到底理不理我"只问一遍：她上次抓包之后，只要他还没回私聊，
    # 就不能接着抓——他在群里说十句，她就连着私聊问十遍，那不叫吃醋，那叫刷屏。
    if GLOBAL.get("jealous_asked"):
        log("[仲裁] 上次抓包他还没回私聊，不追第二遍")
        return None
    # 冷却：抓过包之后这段时间内不再抓（他回话会立刻解开这条）
    cool = float(acfg["jealous_cooldown_minutes"] or 0) * 60
    if cool and now - (GLOBAL.get("jealous_at") or 0.0) < cool:
        return None
    ok, why = can_do("jealous", sit)
    if not ok:
        _pending_add("jealous", {"reason": why})   # 只记一笔，台词到点再写
        log("[仲裁] 吃醋被拦（%s），先记着，条件满足再补" % why)
        return None

    if not bool(acfg.get("jealous_burst")):
        # 默认不跑去群里当众抓包：真人被晾着，顶多是心里堵、回话冷淡，
        # 不会掐着他正活跃的时候跳出来点名算账（那样一眼是剧本）。
        GLOBAL["jealous_at"] = now
        GLOBAL["jealous_asked"] = True
        from core.framework.capability import 取能力
        _set_mood = 取能力("情绪.set_mood", lambda *a, **k: None)      # 延迟导入
        from core.framework.capability import 取能力
        _feel = 取能力("情绪.feel", lambda *a, **k: None)
        _set_mood("ignored")
        _feel("吃醋", 35, "私聊被晾着，他在群里说得正欢")
        log("[仲裁] 私聊被晾着，心里记一笔，回话自然冷下来（不主动抓包）")
        return None

    text = _compose_jealous(sit)
    if not text:
        return None                       # 写不出来就不抓这个包
    GLOBAL["jealous_at"] = now
    GLOBAL["jealous_asked"] = True         # 这笔账挂着，等他回私聊才消
    from core.framework.capability import 取能力
    set_mood = 取能力("情绪.set_mood", lambda *a, **k: None)
    _feel2 = 取能力("情绪.feel", lambda *a, **k: None)   # 延迟导入，避免循环
    set_mood("angry", acfg["angry_minutes"])
    _feel2("吃醋", 50, "当众抓包了他")
    _pending_clear("jealous")          # 已经发了，队列里那条别留着重复补
    _global_save()
    log("[仲裁] 抓包：私聊冷了 %s 分钟，群里 %s 分钟前还在说 → 吃醋（发群里 %s）"
        % (sit.get("private_cold"), sit.get("group_hot"), GLOBAL.get("last_group_gid") or "无"))
    return text


def paused():
    """PAUSE 在 = 只提议不动手（文档 A R9）。写在 全局.yaml，重启也认。"""
    return bool(GLOBAL.get("pause"))
