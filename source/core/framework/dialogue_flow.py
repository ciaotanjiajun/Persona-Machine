#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对话流程 —— 把 对话大脑.handle_message 的巨型流程，拆成一组「阶段方法」。

from __future__ import annotations
每个方法 = 管线一个阶段的 `跑(消息上下文)`，方法体**照抄 handle_message 原文**，
只把局部变量改成读写 消息上下文（ctx）。逻辑零改动，结构重组。

这一步（第 1 批）先搬「事件类型分流」段（notice/request/message_sent/自说归档），
建立搬运模式。后续批次照此把 handle_message 余下各段搬进来，搬一段真机测一段。

阶段方法命名：`阶段_<名>(ctx)`，返回 True=继续、False=已处理/截断。
"""

from .message import 消息上下文

# 从 对话大脑 复用的工具（延迟导入，避免循环依赖）
def _脑():
    from . import brain as 对话大脑
    return 对话大脑


def 阶段_事件分流(ctx: 消息上下文) -> bool:
    """handle_message 开头：事件类型分流 + 自说消息归档。

    照抄 原 handle_message 1815-1878。返回 True=是待处理的 message 继续，
    False=已处理/不该处理（notice/request/message_sent/自己发）直接结束。
    """
    脑 = _脑()
    event = ctx.事件
    log = 脑.log
    segments_text = 脑.segments_text

    try:
        脑.maybe_reload_config()
        # ---- 事件钩子：非 message 事件先过 @on_event 插件，谁返回 dict 谁拦 ----
        # 事件种两层匹配：细种（notice_type/子类）→ 大类（post_type）→ "*" 全收。
        _post_type = event.get("post_type")
        if _post_type != "message":
            try:
                from core.framework.plugin_loader import 取加载器
                _种们 = [s for s in (
                    event.get("notice_type"), event.get("request_type"),
                    event.get("sub_type"), event.get("meta_event_type"),
                    _post_type,
                ) if s]
                _ev = _种们[0] if _种们 else (_post_type or "unknown")
                ctx.事件种 = _ev
                _插件回 = 取加载器().调事件(_种们, ctx)
                if isinstance(_插件回, dict):
                    return False      # 事件插件已拦截，不再走下面的默认分流
            except Exception as e:                    # noqa: BLE001
                log("[插件] 事件钩子调度出错: %s" % e)

        if event.get("post_type") == "notice":
            _通知类 = {"group_recall": "群撤回", "friend_recall": "私聊撤回",
                       "group_increase": "有人入群", "group_decrease": "有人退群",
                       "group_admin": "群管理变动", "group_ban": "禁言",
                       "friend_add": "加好友", "notify": "reminder", "poke": "戳一戳",
                       "group_upload": "group_file"}.get(event.get("notice_type"),
                                                    event.get("notice_type") or "通知")
            _通知子 = {"poke": "戳一戳", "group_poke": "群里戳一戳",
                       "friend_poke": "私聊戳一戳", "recall": "撤回",
                       "lift_ban": "解除禁言", "ban": "禁言"}.get(
                           event.get("sub_type"), event.get("sub_type") or "")
            log("[事件] 通知：%s%s 用户：%s 对象：%s 群：%s" % (
                _通知类, ("/" + _通知子) if _通知子 and _通知子 != _通知类 else "",
                event.get("user_id") or "-", event.get("target_id") or "-",
                event.get("group_id") or "-"))
            if event.get("sub_type") == "poke":
                脑.handle_poke(event)
                return False
            if event.get("notice_type") in ("group_recall", "friend_recall"):
                脑.handle_recall(event)
                return False
        if event.get("post_type") == "request":
            try:
                from core.framework.capability import 取能力
                _hr = 取能力("好友.handle_request")
                if _hr:
                    _hr(event)
            except Exception as e:                    # noqa: BLE001
                log("[好友] 处理申请出错: %s" % e)
            return False
        # 她自己发的消息（协议端开了 reportSelfMessage 会上报成 message_sent）：
        if event.get("post_type") == "message_sent":
            try:
                from channels.message_channel import 自己发过的 as _已记过
                from core.framework.chat_archive import record as _record, 归档kind
                _t = segments_text(event.get("message"))
                # kind 按真实群号判（归档kind：>0 才是群），不信 message_type——协议层把私聊错报成 group 会污染群档
                _is_group = 归档kind(event.get("group_id")) == "group"
                _chat = event.get("group_id") or event.get("target_id")
                if _t and _chat and not _已记过("group" if _is_group else "private",
                                                _chat, _t):
                    _record("group" if _is_group else "private", "我", _t, me=True,
                            chat=str(_chat), uid=str(_chat))
            except Exception as e:                    # noqa: BLE001
                log("[档案] 她自己说的话入档失败: %s" % e)
            return False
        if event.get("post_type") != "message":
            return False
        if str(event.get("user_id")) == str(event.get("self_id")):
            try:
                from channels.message_channel import 自己发过的 as _已记过
                from core.framework.chat_archive import record as _record, 归档kind
                _t = segments_text(event.get("message"))
                if _t:
                    _is_group = 归档kind(event.get("group_id")) == "group"
                    _chat = event.get("group_id") if _is_group else event.get("target_id")
                    if _chat and not _已记过("group" if _is_group else "private", _chat, _t):
                        _record("group" if _is_group else "private", "我", _t, me=True,
                                chat=str(_chat),
                                uid=str(event.get("group_id") or event.get("user_id") or ""))
            except Exception as e:                    # noqa: BLE001
                log("[档案] 她自己说的话入档失败: %s" % e)
            return False
    except Exception as e:                            # noqa: BLE001
        log("[入站] 事件分流出错: %s" % e)
        return False

    # 是待处理的 message：填 ctx 骨架，继续
    ctx.mtype = event.get("message_type")
    ctx.raw = event.get("message")
    ctx.text = segments_text(ctx.raw)
    return True


def _私聊剩余额度(key, system_prompt):
    """私聊里还能给「他说的 / 我说的」多少字。

    跟群聊那边同一笔账：预算 × 压缩线，减掉历史、减掉已经拼进提示词的部分。
    拿不到预算就退一个保守值，别让提示词无上限地长。
    """
    脑 = _脑()
    try:
        from core.framework.capability import 取能力
        _bc, _wr = 取能力("记忆.budget_chars"), 取能力("记忆.warn_ratio")
        if not (_bc and _wr):
            return 4000
        _cap = int(_bc() * _wr())
        _hist = sum(len(str(m.get("content") or "")) for m in 脑.get_history(key))
        return max(2000, _cap - _hist - len(system_prompt))
    except Exception as e:                        # noqa: BLE001
        脑.log("[上下文] 算私聊剩余额度失败，按 4000 字给: %s" % e)
        return 4000


def _群近况上限(剩余):
    """群近况自己的上限（字）。

    群近况是整段提示词的大头（十几万字、六成），而它又是**每次请求都全量
    重发**的一块；上游按整条消息做内容审核，包越大越容易被整包挡下来
    （12-15 起主回复包涨到 16-20 万 token，风控率从 15% 翻到 30-40%）。
    所以给它单独一道闸：配了 `context_group_chars` 就按它，
    没配就退回老行为（只用剩余额度，等于不额外限制）。
    """
    try:
        from core.framework.capability import 取能力
        _g = 取能力("记忆.group_chars")
        if _g:
            _v = int(_g()) if callable(_g) else int(_g)
            if _v > 0:                            # 0 / 留空 = 不额外限制
                return min(max(2000, _v), max(2000, int(剩余)))
    except Exception as e:                        # noqa: BLE001
        _脑().log("[上下文] 读群近况上限失败，按剩余额度 %s 走: %s" % (剩余, e))
    return 剩余


def _截行(rows, budget):
    """把一串行截到预算内，只留最近的那一截（自己算，不指望能力装没装）。"""
    rows = [str(x) for x in (rows or []) if str(x).strip()]
    budget = max(500, int(budget))
    total = sum(len(x) + 1 for x in rows)
    if total <= budget:
        return "\n".join(rows)
    used, cut = 0, len(rows)
    for i in range(len(rows) - 1, -1, -1):
        used += len(rows[i]) + 1
        if used > budget:
            cut = i + 1
            break
        cut = i
    cut = max(1, cut)
    _脑().log("[上下文] 这几段太长（%d 行 / %d 字，预算 %d），只留最近 %d 行"
              % (len(rows), total, budget, len(rows) - cut))
    return "\n".join(rows[cut:])


_GROUP_NOTE_CACHE = {}          # gid -> {"n": 已收行数, "text": 快照正文}
_PREFIX_FP = {}                 # key -> [(hash, 前60字)] 上一次请求的消息指纹


# ---------------------------------------------------------------- 群近况里的卡片/链接压缩
_网址_RE = __import__("re").compile(r"https?://[^\s\u3000]+")
_域名_RE = __import__("re").compile(r"https?://([^/\s?#]+)")


def _压卡片行(行):
    """群近况的一行带链接就压成一句：留发言人和域名，丢掉 URL 本体与卡片广告语。

    2026-12-19 07:38 实锤：她闪传发文件后，自己收到的卡片气泡原文进了 群聊全档 →
    群近况（每轮全量重发），一条就是 200-400 字，其中绝大部分是 URL；
    那段「对方通过QQ闪传发送文件给你…」还是广告语，模型容易顺着「对方」的口气
    以为东西是别人发给她的，而且「请打开链接查看：」这类残句还被读成她的话。
    所以整行压成「（发了条链接：域名）」——发言人和「发过东西」保住，URL 与广告语都丢。
    """
    import re as _re
    行 = str(行 or "")
    if "http://" not in 行 and "https://" not in 行:
        return 行
    头, 隔, 余 = 行.partition("：")
    发言人 = (头 + 隔) if 隔 and len(头) <= 24 else ""
    正文 = 余 if 发言人 else 行
    域 = _re.search(r"https?://([^/\s?#]+)", 正文)
    域名 = 域.group(1) if 域 else ""
    人话 = _re.sub(r"https?://[^\s\u3000]+", " ", 正文)
    人话 = _re.sub(r"\s+", " ", 人话).strip(" []【】（）()\t")
    # 卡片广告尾巴（「请打开链接查看：」「更新QQ立享…」这类）不是人话，整段不要
    if 域名 == "qfile.qq.com":
        尾 = "发了条闪传文件"
        _m = _re.search(r"qfile\.qq\.com/q/([A-Za-z0-9_-]+)", 正文)
        if _m:
            尾 += "（口令 %s）" % _m.group(1)
    elif 域名:
        尾 = "发了条链接：%s" % 域名
    else:
        尾 = "发了条链接"
    话 = "（%s）" % 尾
    return (发言人 + 话) if 发言人 else 话


def _记前缀(key, messages):
    """记一次请求的消息指纹，和同一会话上一次比：前几条相同、第几条开始不同。"""
    import hashlib
    now = []
    for m in messages:
        c = str(m.get("content") or "")
        h = hashlib.sha1(("%s\x00%s" % (m.get("role"), c)).encode("utf-8", "replace")).hexdigest()[:12]
        now.append((h, c[:60].replace("\n", " ")))
    old = _PREFIX_FP.get(key)
    _PREFIX_FP[key] = now
    if not old:
        return
    n = min(len(old), len(now))
    i = 0
    while i < n and old[i][0] == now[i][0]:
        i += 1
    if i < n:
        显示 = str(key)
        if ":" in 显示:
            _类, _号 = 显示.split(":", 1)
            显示 = "%s %s" % ({"group": "群", "private": "私聊"}.get(_类, _类), _号)
        _脑().log("[指纹] %s 前 %d 条相同；第 %d 条不同：旧「%s」→ 新「%s」"
                  % (显示, i, i, old[i][1], now[i][1]))
    elif len(old) != len(now):
        显示 = str(key)
        if ":" in 显示:
            _类, _号 = 显示.split(":", 1)
            显示 = "%s %s" % ({"group": "群", "private": "私聊"}.get(_类, _类), _号)
        _脑().log("[指纹] %s 前 %d 条全部相同（旧 %d 条 / 新 %d 条）"
                  % (显示, n, len(old), len(now)))


def _群近况快照(gid, rows, budget):
    """群近况做成「冻结快照」：大块只读，新消息另放小块。

    为什么不把新行接在大块末尾：中转站/上游按「整条消息」缓存，
    大块只要变一个字节，整块都不算命中。所以大块冻结，最新几句单独放
    动态段（历史之后）；新行攒到 300 条或快照超过半小时才重建一次。
    """
    import time
    gid = str(gid)
    budget = max(500, int(budget))
    rows = [str(x) for x in (rows or []) if str(x).strip()]
    snap = _GROUP_NOTE_CACHE.get(gid)
    if snap is not None and snap["n"] > len(rows):
        snap = None                                   # 行数变少（重启/重建），快照作废

    def _take_recent():
        used, cut = 0, len(rows)
        for i in range(len(rows) - 1, -1, -1):
            used += len(rows[i]) + 1
            if used > budget:
                cut = i + 1
                break
            cut = i
        cut = max(0, cut)
        if cut >= len(rows) and rows:
            # 最后一行本身就超预算：至少要留这一行，交给 _按上限收 去截。
            # （以前这里返回空串，_按上限收 见「没超」就放行 → 整块群近况变空）
            cut = len(rows) - 1
        return {"n": len(rows), "text": "\n".join(rows[cut:]), "ts": time.time(),
                "budget": budget}

    def _按上限收(text, n):
        """按行截不住就按句截、再不行按字截 —— 上限是硬的。

        一行可能就几万字（转发记录、长段复制），只按行截会出现「只留 1 行
        还超上限」，上限形同虚设。这里保证结果一定不超过 budget：
        先留尾巴（最新的话在最后），再往回退到断点。
        """
        if len(text) <= budget:
            return {"n": n, "text": text, "ts": time.time(), "budget": budget}
        tail = text[-budget:]
        cut = max(tail.find("\n"), tail.find("。"), tail.find("！"), tail.find("？"))
        if cut > budget // 2:
            tail = tail[cut + 1:]
        elif "\n" in tail:
            tail = tail.split("\n", 1)[1]
        elif cut >= 0:
            tail = tail[cut + 1:]                     # 断句符后面接上
        _脑().log("[上下文] 群近况整段超限（%d 字 / 上限 %d），留最新 %d 字"
                  % (len(text), budget, len(tail)))
        return {"n": n, "text": tail, "ts": time.time(), "budget": budget}

    if snap is None:
        snap = _按上限收(_take_recent()["text"], len(rows))
        _GROUP_NOTE_CACHE[gid] = snap
    elif snap.get("budget", budget) > budget:
        # 上限调小了（改配置不用重启）：按新上限重来一遍
        snap = _按上限收(_take_recent()["text"], len(rows))
        _GROUP_NOTE_CACHE[gid] = snap
        return snap["text"], []
    fresh = rows[snap["n"]:]
    if len(fresh) >= 300 or (fresh and time.time() - snap["ts"] > 7200):
        snap = _按上限收(_take_recent()["text"], len(rows))   # 重建这一轮会冷一下，之后重新暖
        _GROUP_NOTE_CACHE[gid] = snap
        fresh = []
    return snap["text"], fresh


def raw_有艾特(r):
    """原始消息里有没有 @（不管 @ 的是谁）——判断接否的两处提示都要用。

    以前两处各写了一份嵌套函数，逻辑漂过一回（一边 `"@" in s or "CQ:at" in s`
    一边拆两个 if），收成一处。
    """
    s = str(r or "")
    if "@" in s or "CQ:at" in s:
        return True
    if isinstance(r, list):
        return any(isinstance(x, dict) and x.get("type") == "at"
                   for x in r)
    return False


def 阶段_预处理(ctx: 消息上下文) -> bool:
    """handle_message 预处理段（原 1878-2118）：好友提示拦截 + 媒体落地 + 归档 +
    重复检测 + 打断 epoch + 跨频道感知 + 群记账 + @识别。

    照抄原文，段头从 ctx 解包局部变量（保持原名零改写），段尾把跨段状态写回 ctx。
    返回 True=继续往下（读空气判断），False=已处理/截断。
    """
    脑 = _脑()
    log = 脑.log
    event = ctx.事件
    cfg_get = 脑.cfg_get
    # 从 ctx 解包（值已在 事件分流/从事件 里填好）
    mtype = ctx.mtype
    raw = ctx.raw
    text = ctx.text
    self_id = ctx.self_id
    gid = ctx.gid
    # 复用对话大脑的模块级 helper
    (collect_images, collect_sticker_urls, collect_videos, collect_files,
     collect_records, forward_text, _ocr_images, _real_words,
     _media_arrive, _media_fill, media_gate_take, collect_stickers,
     group_allowed, member_blocked, _is_owner_command,
     _strip_my_mentions, bump_epoch, send_epoch, touch_private, touch_group,
     jealous_message, note_group_message, save_incoming_files,
     save_incoming_images, save_incoming_records, save_incoming_videos,
     REPEAT_ECHO, LAST_GROUP_REPLY, LAST_MEDIA, LAST_FILES,
     LAST_REPLY_TARGET, _GLOBAL) = (
        脑.collect_images, 脑.collect_sticker_urls, 脑.collect_videos,
        脑.collect_files, 脑.collect_records, 脑.forward_text, 脑._ocr_images,
        脑._real_words, 脑._media_arrive, 脑._media_fill,
        脑.media_gate_take, 脑.collect_stickers, 脑.group_allowed,
        脑.member_blocked, 脑._is_owner_command,
        脑._strip_my_mentions, 脑.bump_epoch, 脑.send_epoch, 脑.touch_private,
        脑.touch_group, 脑.jealous_message, 脑.note_group_message,
        脑.save_incoming_files, 脑.save_incoming_images,
        脑.save_incoming_records, 脑.save_incoming_videos, 脑.REPEAT_ECHO,
        脑.LAST_GROUP_REPLY, 脑.LAST_MEDIA, 脑.LAST_FILES,
        脑.LAST_REPLY_TARGET, 脑._GLOBAL)
    import time
    # QQ 自己的好友系统提示（「请求添加你为好友」「我们已成功添加为好友」）不是他在说话：
    # 递给模型它就照陌生人客服的口吻答，甚至自称「AI 助手」。这里当场拦掉。
    try:
        from core.framework.capability import 取能力
        _ifn = 取能力("好友.is_friend_note")
        if mtype == "private" and _ifn and _ifn(text):
            log("[好友] 这是加好友的系统提示，不当聊天内容：%s" % text)
            if "请求添加你为好友" in text:
                from core.framework.runtime_state import reply_like_human as _rlh0, cfg_get
                _rlh0("private", str(event.get("user_id")),
                      "加就加，别拿验证消息当开场白。", text)
            return False
    except Exception as e:                        # noqa: BLE001
        log("[好友] 系统提示判定失败: %s" % e)
    nickname = ((event.get("sender") or {}).get("card")
                or (event.get("sender") or {}).get("nickname") or "")
    # QQ 协议端的群消息 sender 只有 user_id/uid，没有 card/nickname；
    # 不补这一下，日志只会打「群友」，档案里也只剩 QQ 号。
    if mtype == "group" and event.get("group_id"):
        try:
            from core.framework.runtime_state import GROUP_MEMBERS, GROUP_NAMES
            _gid_n = str(event.get("group_id") or "")
            if event.get("group_name"):
                GROUP_NAMES[_gid_n] = str(event.get("group_name"))
            if not nickname:
                nickname = str((GROUP_MEMBERS.get(_gid_n) or {}).get(
                    str(event.get("user_id") or "")) or "")
        except Exception:                    # noqa: BLE001
            pass
    at_blank = False          # 群聊里"只@不说话"，后面要单独提示她
    _prev_ask = ""            # 他"先问问题再@人"时，被问的那句
    _media_ask = False        # 他"先发图/表情，再@人"：要答的是那张图
    fwd_text = ""
    try:
        if cfg_get("转发.enable"):
            fwd_text = forward_text(raw)
            if fwd_text:
                log("[转发] 收到合并转发的聊天记录 %d 行" % len(fwd_text.splitlines()))
    except Exception as e:                    # noqa: BLE001
        log("[转发] 读取失败: %s" % e)
    images = collect_images(raw) if cfg_get("网络梗库.image.enable") else []
    # 表情包单独一路：不当"发来的图"描述、不做 OCR，只可能被收进表情库
    sticker_urls = (collect_sticker_urls(raw)
                    if cfg_get("网络梗库.image.enable") else [])
    videos = collect_videos(raw)
    pre_key = "%s:%s" % (mtype, event.get("group_id") if mtype == "group"
                         else event.get("user_id"))
    if images:
        _media_arrive(pre_key, event.get("user_id"), images)
    # 收发的消息都留一份档：她闲着会自己翻（chat_archive）。
    # 无权看的群（关掉的、黑名单群）和不看的人，不入档——她没看见，就不该翻得到
    try:
        # 归档 kind 按真实群号判（归档kind：>0 才是群），不信 message_type——协议层把私聊错报成 group 会污染群档
        from core.framework.chat_archive import 归档kind
        _arch_kind = 归档kind(event.get("group_id"))
        _arch_ok = True
        if _arch_kind == "group":
            _arch_ok = (cfg_get("群聊.enable")
                        and group_allowed(event.get("group_id"))
                        and not member_blocked(event.get("user_id")))
        if _arch_ok:
            from core.framework.chat_archive import record as _archive
            _arch_text = text or ("[图片×%d]" % len(images) if images
                                  else ("[视频]" if videos else ""))
            # 她正忙/正睡的时候进来的消息，先记成「没看手机」
            try:
                from core.framework.capability import 取能力
                _sit_fn = 取能力("情绪.situation", lambda: {})
                _away = _sit_fn().get("phase") in ("busy", "sleep")
            except Exception:                 # noqa: BLE001
                _away = False
            # 指令（"上下文""菜单"这类）和纯系统提示不算"他说的话"：
            # 照旧进档留证，但打上 sys，派生会话历史时跳过——
            # 不然她下一轮会以为"上下文"是他发来的一句话（真发生过）。
            _sys = bool(_is_owner_command(_strip_my_mentions(_arch_text, self_id),
                                          ctx.is_owner))
            _archive(_arch_kind, nickname or str(event.get("user_id")), _arch_text,
                     me=False, sys=_sys,
                     chat=str(event.get("group_id") if _arch_kind == "group"
                              else event.get("user_id")),
                     uid=str(event.get("user_id") or ""), away=_away)
    except Exception as e:                    # noqa: BLE001
        log("[档案] 记录失败: %s" % e)

    if fwd_text:
        # 合并转发的内容当正文用：她能读到"谁说了什么"
        text = (text + "\n" if text else "") + "（合并转发的聊天记录）" + fwd_text
    # 新消息 = 物理打断：旧的分片队列作废、还在路上的旧回复也作废。
    # 但纯表情包/纯图片不算"又说话了"——群里刷个表情就把她刚想好的回复丢掉，
    # 表现就是"问了不答、只回了个表情"。
    # 注意：表情/图片在 text 里是占位符（"[表情包]"），strip 之后非空，
    # 所以不能只看"有没有字"，得看"除了占位符还剩不剩字"。
    _has_words = bool(_real_words(text))
    _ep_key = str(event.get("group_id") if mtype == "group" else event.get("user_id"))
    # 同一人短时间内把同一句又发一遍，多半是在催上一条：
    # 以前每来一条就 bump，连问三遍等于把三条回复全打断，屏幕上一条都没有。
    _sig = (str(event.get("user_id") or ""),
            " ".join(str(text or "").split()))
    _prev_sig, _prev_ts = REPEAT_ECHO.get(_ep_key, (None, 0.0))
    if (_has_words and _sig == _prev_sig
            and (time.time() - _prev_ts) < 20):
        REPEAT_ECHO[_ep_key] = (_sig, time.time())
        log("[重复] %s 又发了一遍同一句，这条不重新回，上一条照发" % _ep_key)
        return False
    REPEAT_ECHO[_ep_key] = (_sig, time.time())
    # 群里换个人说话，不该把她正在给上一个人的回复作废——
    # 一群人聊天时每来一句都 bump，她永远被打断（日志里 22:05:57 就是这样：
    # 回复都写好了「这问题太大，一句两句说不清…」，被别人的下一句顶掉了）。
    _uid_now = str(event.get("user_id") or "")
    from core.framework.runtime_state import 谁在回 as _谁在回
    _owner = _谁在回(_ep_key)
    # 群聊一视同仁：主人也按普通群友处理，不抢别人的回复
    # （2026-12-17 用户：「群聊不搞特殊，回复都是一样的」）。
    if _has_words:
        if (mtype != "group" or not _owner or _owner == _uid_now):
            my_epoch = bump_epoch(_ep_key, _uid_now)   # 认领：这条回复正替谁说
        else:
            my_epoch = send_epoch(_ep_key)
            谁说话 = _uid_now
            谁在回谁 = _owner
            if mtype == "group":
                try:
                    from core.framework.runtime_state import 群友显示名
                    谁说话 = 群友显示名(event.get("group_id"), _uid_now, nickname)
                    谁在回谁 = 群友显示名(event.get("group_id"), _owner)
                except Exception:              # noqa: BLE001
                    谁说话 = "群友"
                    谁在回谁 = "群友"
            log("[打断] 别人（%s）说话，不打断她正在回 %s" % (谁说话, 谁在回谁))
    else:
        # 表情/图片不算「又说话了」，也不认领 —— 它不该把 owner 卡在上一个人身上
        my_epoch = send_epoch(_ep_key)

    # ---- 跨频道感知：先记账，再做任何"要不要回"的判断 ----
    if ctx.is_owner:
        if mtype == "private":
            touch_private()
        elif mtype == "group":
            touch_group(event.get("group_id"))   # 记下他在群里活跃（哪个群也要记）
            jealous = jealous_message()
            if jealous:
                # 抓包就该当众抓：他就坐在这群里说话，私聊骂他等于没抓到。
                # 群不允许/没开，才退回私聊，别把这句话弄丢。
                _gid_j = str(event.get("group_id")
                             or _GLOBAL.get("last_group_gid") or "")
                _ok_group = (_gid_j and cfg_get("群聊.enable")
                             and group_allowed(_gid_j))
                if _ok_group:
                    log("[仲裁] 私聊不回、群里活跃 → 群里当众抓包")
                    from core.framework.runtime_state import reply_like_human as _rlh1
                    if _rlh1("group", _gid_j, jealous, text,
                             at_qq=event.get("user_id"), at_name=nickname):
                        note_group_message(_gid_j, "我", jealous)
                        LAST_GROUP_REPLY[_gid_j] = time.time()
                        LAST_REPLY_TARGET[_gid_j] = str(event.get("user_id"))
                else:
                    log("[仲裁] 群开不了口（没记到群号/群没开），改私聊")
                    _rlh1("private", str(event.get("user_id")), jealous, text)
    _files = collect_files(event.get("message"))
    saved_files = save_incoming_files(pre_key, _files) if _files else []
    # 文件一落盘就记住路径：这一条哪怕被读空气判成不接，后面那句
    # "读一下这个文件" 也还能把路径捞回来。群聊里尤其如此——
    # 群消息是两条独立事件，被打断/被跳过一次，路径就再也没人提了。
    if saved_files:
        LAST_FILES["%s|%s" % (pre_key, event.get("user_id"))] = {
            "ts": time.time(), "paths": list(saved_files)}
    saved_images = save_incoming_images(pre_key, images) if images else []
    saved_stickers = (save_incoming_images(pre_key, sticker_urls)
                      if sticker_urls else [])
    image_text = ""
    if saved_images and cfg_get("网络梗库.image.ocr"):
        image_text = _ocr_images(saved_images)
    if images:
        _media_fill(pre_key, paths=saved_images, ocr=image_text)
    saved_videos = save_incoming_videos(pre_key, videos) if videos else []
    video_note = ""
    if saved_videos:
        try:
            from core.framework.media_process import describe_video
            video_note = describe_video(saved_videos[0])
        except Exception as e:                    # noqa: BLE001
            video_note = "收到一个视频，已存到本机：%s" % saved_videos[0]
            log("[视频] 解析失败: %s" % e)
    # 语音：QQ 存的是 SILK（文件名骗人，写的是 .amr），转码和"说人话"都在
    # 媒体处理.describe_voice 里；这里只负责把段捞出来、落盘、拿一句话
    voice_note = ""
    saved_records = []
    try:
        saved_records = save_incoming_records(pre_key, collect_records(event.get("message")))
        if saved_records:
            from core.framework.media_process import describe_voice
            # 语音转文字按平台能力表给（有的平台协议端有 pttTrans，有的没有；
            # 权限被拒时平台适配会动态报不可用，省一次必然失败的请求）
            from core.framework.caps import 可用 as _平台可用
            _语音平台 = str(event.get("平台") or "QQ")
            voice_note = describe_voice(
                saved_records,
                message_id=event.get("message_id") if _平台可用(_语音平台, "语音转文字", False) else None,
                平台=_语音平台)
    except Exception as e:                        # noqa: BLE001
        log("[语音] 处理失败: %s" % e)
    # 记住"他刚发了条带图的"：很多人是先发图、再 @ 一下问她这是什么。
    # 光杆 @ 的时候要把这条捞回来（见下面 at_blank），否则她只能干巴巴回一句
    # "又@，这回又是什么事"。
    if images or sticker_urls or videos:
        LAST_MEDIA["%s|%s" % (pre_key, event.get("user_id"))] = {
            "ts": time.time(),
            "urls": list(images), "paths": list(saved_images),
            "ocr": image_text, "stickers": list(saved_stickers),
            "videos": list(saved_videos), "video_note": video_note,
        }
    # 他只发了个字（"这是什么"），图刚刚才到、还在认——先把那张图等回来并进这条。
    if not images:
        _late = media_gate_take(pre_key, event.get("user_id"))
        if _late and _late.get("urls"):
            images = list(_late["urls"])
            saved_images = list(_late.get("paths") or [])
            image_text = _late.get("ocr") or ""
            log("[并图] 他刚发的图还在认，这条按含图处理：%s"
                % (image_text or "（图上没字）"))
            # 他只是 @ 了一下、字都还没打：别把"@100000001"当正文递给模型
            if not _strip_my_mentions(text, self_id):
                text = "（他先发来这张图，然后只 @ 了一下，没再写字）"
                _media_ask = True
    # 别人发来的图里，像表情包又感兴趣的，她自己收进库（群内黑名单/未授权群不收）
    # 只有表情包才可能进表情库；普通照片/截图不再被"顺手收藏"
    if saved_stickers and (mtype == "private"
                           or (group_allowed(event.get("group_id"))
                               and not member_blocked(event.get("user_id")))):
        collect_stickers(saved_stickers, context=text, kind=mtype, sender=nickname)
    # ---- 段尾：把跨段状态写回 ctx ----
    ctx.nickname = nickname
    ctx.at_blank = at_blank
    ctx._prev_ask = _prev_ask
    ctx._media_ask = _media_ask
    ctx.images = images
    ctx.videos = videos
    ctx.sticker_urls = sticker_urls
    ctx.text = text
    ctx.gid = str(gid or "")
    ctx.image_text = image_text
    ctx.video_note = video_note
    ctx.voice_note = voice_note
    ctx.fwd_text = fwd_text
    ctx.saved_files = saved_files
    ctx.saved_images = saved_images
    ctx.saved_stickers = saved_stickers    # 本机路径，别让下游拿 sticker_urls 顶替
    ctx.saved_videos = saved_videos
    ctx.files = _files                     # 原始 URL：和 saved_files 一起判「没下下来」
    ctx.my_epoch = my_epoch
    ctx._ep_key = _ep_key
    return True


def 阶段_判断接否(ctx: 消息上下文) -> bool:
    """判断这条要不要接（唤醒检查 + 会话状态检查）。

    群分支：群开关/黑白名单 → 点名分类/过闸 → 睡觉记账 → 光杆@检测 → 读空气
            should_interject → 睡/忙记账 → interject=True。
    私聊分支：情绪 → 黑白名单 → 睡觉记账 → 承诺/群请求 → interject=True。
    返回 True=该接（走指令/LLM），False=不接（已记账/被过滤）。
    """
    脑 = _脑()
    log = 脑.log
    event = ctx.事件
    cfg_get = 脑.cfg_get
    CFG = 脑.CFG
    mtype = ctx.mtype
    raw = ctx.raw
    text = ctx.text
    self_id = ctx.self_id
    gid = ctx.gid
    at_me = ctx.at_me
    quote_me = ctx.quote_me
    to_me = ctx.to_me
    at_blank = ctx.at_blank
    _prev_ask = ctx._prev_ask
    _media_ask = ctx._media_ask
    images = ctx.images
    videos = ctx.videos
    sticker_urls = ctx.sticker_urls
    image_text = ctx.image_text
    video_note = ctx.video_note
    saved_images = ctx.saved_images
    saved_videos = ctx.saved_videos
    _prev_speaker = ctx._prev_speaker
    nickname = ctx.nickname
    pre_key = "%s:%s" % (mtype, gid or ctx.uid)
    _is_owner_command = 脑._is_owner_command
    _strip_my_mentions = 脑._strip_my_mentions
    should_interject = 脑.should_interject
    looks_reply_to_me = 脑.looks_reply_to_me
    is_reply_to_me = 脑.is_reply_to_me
    group_allowed = 脑.group_allowed
    member_blocked = 脑.member_blocked
    private_allowed = 脑.private_allowed
    record_sample = 脑.record_sample
    note_group_message = 脑.note_group_message
    maybe_auto_memory = 脑.maybe_auto_memory
    mentioned_me = 脑.mentioned_me
    quoted_me = 脑.quoted_me
    recall_media = 脑.recall_media
    GROUP_RECENT = 脑.GROUP_RECENT
    AT_PENDING = 脑.AT_PENDING
    SKIP_STAT = 脑.SKIP_STAT
    from core.framework.runtime_state import _IRT_COOLDOWN
    LAST_GROUP_REPLY = 脑.LAST_GROUP_REPLY
    LAST_GROUP_SPEAKER = 脑.LAST_GROUP_SPEAKER
    HELP_STATE = 脑.HELP_STATE
    USER_LINES = 脑.USER_LINES
    _GLOBAL = 脑._GLOBAL
    bump_stats = 脑.bump_stats
    send_notice = 脑.send_notice
    _voice = 脑._voice
    _ = (_GLOBAL, bump_stats, _voice)   # 后续「指令处理」阶段要用，先解包备用
    import time
    import re
    from core.framework.capability import 取能力
    _sit_fn = 取能力("情绪.situation", lambda: {})

    interject = False
    if mtype == "group":
        if not cfg_get("群聊.enable"):
            SKIP_STAT["n"] += 1
            if SKIP_STAT["n"] % 50 == 0:
                log("群聊已关闭，已忽略 %d 条群消息" % SKIP_STAT["n"])
            return False
        if member_blocked(event.get("user_id")):
            SKIP_STAT["n"] += 1
            if SKIP_STAT["n"] % 20 == 0:
                log("群内黑名单用户发言，已忽略（累计 %d 条）" % SKIP_STAT["n"])
            return False
        if not group_allowed(gid):
            return False
        # 自己拼的句子（"（他先发来这张图…）"）别写进群聊记录和学习样本：
        _rec = "" if str(text or "").startswith("（他") else text
        if not _rec and not _strip_my_mentions(text, self_id):
            _rec = ("[图片]" if images else ("[视频]" if videos else
                    ("[表情包]" if sticker_urls else "[@]")))
        note_group_message(gid, nickname, _rec, event.get("user_id"),
                           group_name=str(event.get("group_name") or ""))
        _prev_speaker = LAST_GROUP_SPEAKER.get(str(gid))     # 上一条是谁说的
        LAST_GROUP_SPEAKER[str(gid)] = str(event.get("user_id"))
        if text and text[:1] not in ("/", "#", "／", "!", "！"):
            record_sample("group", "%s：%s" % (nickname or event.get("user_id"), text))
        if text:
            uid_g = str(event.get("user_id"))
            from collections import deque
            lines = USER_LINES.setdefault(
                uid_g, deque(maxlen=(int(cfg_get("框架.上限.跨会话发言条数")) or None)))
            lines.append(text)
            if cfg_get("群聊.memory") and len(lines) % 10 == 0:
                maybe_auto_memory("group-any:%s" % uid_g, uid_g,
                                  [{"role": "user", "content": x} for x in list(lines)])
        at_me = mentioned_me(raw, self_id)
        quote_me = (not at_me) and quoted_me(raw, self_id)
        to_me = at_me
        # ---- 点名分类 + 过闸 ----
        _st = _sit_fn()
        _ph = _st.get("phase")
        _is_cmd = _is_owner_command(_strip_my_mentions(text, self_id),
                                    ctx.is_owner)
        _busy_now = bool(not _is_cmd
                         and (_ph in ("sleep", "busy") or _st.get("wind_down")))
        at_follow = False
        try:
            _gid = str(gid)
            _win = float(cfg_get("群聊.interject.at_follow_seconds"))
            if (at_me and not _strip_my_mentions(text, self_id)
                    and not images and not videos and not sticker_urls):
                AT_PENDING[_gid] = (str(event.get("user_id")), time.time())
            elif not to_me:
                _p = AT_PENDING.get(_gid)
                if _p:
                    _gap = time.time() - float(_p[1])
                    if (_p[0] == str(event.get("user_id")) and _gap <= _win
                            and str(_prev_speaker or "") in ("", "None", _p[0])):
                        at_follow = True
                    elif _gap > _win:
                        AT_PENDING.pop(_gid, None)
        except Exception:                     # noqa: BLE001
            pass
        if not to_me and text:
            since = time.time() - LAST_GROUP_REPLY.get(str(gid), 0)
            _sg = _sit_fn()
            _quiet = _sg.get("phase") in ("sleep", "busy") or _sg.get("wind_down")

            _irt_hint = ""
            if raw_有艾特(raw) and not at_me:
                _irt_hint = "这条 @ 的是别人，不是叫你。"
            if quote_me:
                _irt_hint += "这条引用了你刚说的一句话（顺手引一下而已，不一定在问你）。"
            if at_follow:
                _irt_hint += "他刚光杆 @ 过你，这条很可能是接着在问你。"
            if (not _quiet and 0 < since < 180 and looks_reply_to_me(text)
                    and is_reply_to_me(gid, nickname, text, hint=_irt_hint)):
                to_me = True
                log("上下文判断：这条在接我的话题，直接回")
        if to_me:
            if at_me:
                _点名类 = "group_at"
            else:
                _点名类 = "group_at_soft"
            # 群聊一视同仁：主人点名也走同一道概率闸（指令除外）。
            from core.framework.runtime_state import 过闸 as _过闸_点名
            _闸_点名 = None if _is_cmd else _过闸_点名(_点名类)
            if _闸_点名 is False:
                return False
            # @ 她 / 引用她 = 冲她来的，跳过读空气直接回。
            # 2026-12-14 用户：「QQ 回复太慢」——读空气每条 5 秒 LLM，
            # 10 条里 8 条判「不接」白等。@ 了就该回，不用问模型。
            if _闸_点名 is None and not _is_cmd and not at_me and not quote_me:
                from core.framework.runtime_state import should_interject as _si_点名
                _hint_点名 = ""
                _hint_点名 += ("这条不是 @ 你、也不是引用你的话——"
                              "是判出来说像在接你的话题。再看一眼：真在问你吗？\n")
                if not _si_点名(gid, nickname, text, at_follow=at_follow,
                                quote_hint=quote_me, addressed=True,
                                hint=_hint_点名, 过闸落=False,
                                msg_id=event.get("message_id")):
                    return False
            if _ph == "sleep" and not _is_cmd:
                try:
                    from core.framework.capability import 取能力
                    _pend_at = 取能力("生活.pending_add", lambda *a, **k: None)
                    _pend_at(gid, nickname, text, event.get("message_id"),
                             event.get("user_id"), why="睡觉",
                             msg_seq=event.get("message_seq"),
                             sender_uid=(event.get("sender") or {}).get("uid") or "")
                    log("[待回复] 睡着时被点名，记一笔，醒了再回：%s" % (text or "")[:24])
                except Exception as e:            # noqa: BLE001
                    log("[待回复] 记账失败: %s" % e)
                return False
            _bare_at = (not _strip_my_mentions(text, self_id)
                        and not images and not videos and not sticker_urls)
            if _bare_at:
                from core.framework.runtime_state import group_at_too_frequent as _at_gap
                _too, _sec = _at_gap(gid)
                if _too:
                    log("[@] 刚在群里说过话（%d 秒前），这条先不回" % _sec)
                    return False
            if (not _strip_my_mentions(text, self_id)
                    and not images and not videos and not sticker_urls):
                text = "只 @ 了一下 没写字"
                at_blank = True
                if at_me:
                    _uid_now = str(event.get("user_id"))
                    _prev = ""
                    _mine = list(GROUP_RECENT.get(str(gid), []))
                    if _mine and _mine[-1].startswith("QQ%s：" % _uid_now):
                        _tail = _mine[-1].split("：", 1)[1].strip()
                        if _tail == _strip_my_mentions(text, self_id) or \
                                not _strip_my_mentions(_tail, self_id):
                            _mine = _mine[:-1]
                    for _line in reversed(_mine):
                        if _line.startswith("QQ%s：" % _uid_now):
                            _prev = _line.split("：", 1)[1].strip()
                            break
                    _pm = recall_media(pre_key, _uid_now)
                    if _prev.startswith("（他"):
                        _prev = ""
                    if _pm:
                        images = list(_pm.get("urls") or [])
                        saved_images = list(_pm.get("paths") or [])
                        image_text = _pm.get("ocr") or image_text
                        saved_videos = list(_pm.get("videos") or [])
                        video_note = _pm.get("video_note") or video_note
                        _what = ("张图" if images else
                                 ("个视频" if saved_videos else "个表情包"))
                        if _prev and _prev not in ("[图片]", "[表情包]", "[视频]"):
                            text = ("（他先发了一%s，嘴边说的是「%s」，然后又只 @ 了一下）"
                                    % (_what, _prev))
                        else:
                            text = ("（他先发了一%s，紧接着只 @ 了一下，没再写字）" % _what)
                        at_blank = False
                        _prev_ask = ""
                        _media_ask = True
                    elif _prev:
                        text = "（他刚才说：%s）然后只 @ 了一下，没再说别的" % _prev
                        at_blank = False
                        _prev_ask = _prev
            try:
                from core.framework.runtime_state import 群显示名 as _群显示名
                log("被 @ 了（%s）" % _群显示名(gid))
            except Exception:             # noqa: BLE001
                log("被 @ 了")
        elif cfg_get("群聊.at_only"):
            if not _is_owner_command(_strip_my_mentions(text, self_id),
                                     ctx.is_owner):
                return False
        else:
            if not text and not images and not videos and not sticker_urls:
                return False
            if not (text or "").strip():
                return False
            if _is_cmd:
                # menu_text 12-03 已随「不要菜单」砍掉，这里曾漏删：import 必失败、
                # except 吞掉后 return False——帮助/菜单/指令 在群里永远没人回。
                # 现在没有菜单可渲染，这句就当普通话交给 LLM。
                log("[指令] 主人发的指令，跳过读空气")
            if quote_me:
                log("[引用] 有人引用了她的话，交给读空气判断")
            # 群聊不搞特殊：主人也按普通群友判断，只有 @ / 引用才算「冲她来的」。
            addressed = False
            _hint = ""
            if re.search(r"(死了|不理我|在吗|怎么不说话|为什么不接|说话啊|还活着|装死)",
                         str(text or "")):
                _hint += ("\n又及：这句是在催你回话（等你应一声），别装死——"
                          "回一句短的就行，不用解释。\n")

            if not at_me and not quote_me and raw_有艾特(raw):
                _hint += ("\n又及：这条 @ 的是别人，不是叫你——别当成在跟你说话；"
                          "真想插一句也行，但那不是回他。\n")
            _want = _is_cmd
            if not _want:
                # 明确指令（插件 @on_command 注册的，如 帮助/状态）无条件触发，
                # 不走读空气——用户点名要看菜单，不该被"这会儿别插话"拦掉。
                try:
                    from core.framework.plugin_loader import 取加载器 as _取
                    _指令名 = (_strip_my_mentions(text, self_id).strip()
                               if mtype == "group" else str(text or "").strip())
                    if _指令名 and _指令名 in _取().指令名们():
                        _want = True
                        log("[指令] %r 是注册的插件指令，跳过读空气直接执行" % _指令名)
                except Exception:                     # noqa: BLE001
                    pass
            if not _want:
                # 同群 5 秒内不重复调读空气（一视同仁，主人也不跳过）。
                _irt_cd = _IRT_COOLDOWN.get(str(gid), 0)
                if time.time() - _irt_cd < 5.0:
                    try:
                        from core.framework.runtime_state import 群显示名, 群友显示名
                        _群标 = 群显示名(gid)
                        _谁标 = 群友显示名(gid, event.get("user_id"), nickname)
                    except Exception:             # noqa: BLE001
                        _群标, _谁标 = "QQ群 %s" % gid, nickname or str(event.get("user_id") or "群友")
                    log("[读空气] %s | %s：「%s」冷却中，跳过"
                        % (_群标, _谁标, str(text or "").strip()[:24]))
                    SKIP_STAT["n"] += 1
                    return False
                _IRT_COOLDOWN[str(gid)] = time.time()
                _want = should_interject(
                    gid, nickname, text, at_follow=at_follow,
                    quote_hint=quote_me, addressed=addressed, hint=_hint,
                    uid=str(event.get("user_id") or ""),
                    msg_id=event.get("message_id"))
            if not _want:
                SKIP_STAT["n"] += 1
                return False
            if _busy_now:
                from core.framework.capability import 取能力
                WEIGHT_AT = 取能力("生活.WEIGHT_AT", 3.0)
                WEIGHT_QUOTE = 取能力("生活.WEIGHT_QUOTE", 2.0)
                _pend_add = 取能力("生活.pending_add", lambda *a, **k: None)
                _pressure = 取能力("生活.pressure_check", lambda *a, **k: True)
                _urgent = WEIGHT_AT if at_me else (WEIGHT_QUOTE if quote_me else 0)
                _why = ("睡觉" if _ph == "sleep"
                        else ("忙着" if _ph == "busy" else "洗漱准备睡"))
                if _ph == "sleep":
                    _pend_add(gid, nickname, text, event.get("message_id"),
                              event.get("user_id"), why=_why,
                              msg_seq=event.get("message_seq"),
                              sender_uid=(event.get("sender") or {}).get("uid") or "")
                    log("[待回复] 读空气判了该接，先记下，睡醒再回：%s" % (text or "")[:24])
                    return False
                if _urgent:
                    if not _pressure(_urgent):
                        _pend_add(gid, nickname, text, event.get("message_id"),
                                  event.get("user_id"), why=_why,
                                  msg_seq=event.get("message_seq"),
                                  sender_uid=(event.get("sender") or {}).get("uid") or "")
                        log("[待回复] 被点名，她在%s，等闲了再回" % _why)
                        return False
                    log("[紧急] 点名攒够了，现在就接")
            interject = True
    elif mtype == "private":
        uid = event.get("user_id")
        try:
            from core.framework.capability import 取能力
            _feel = 取能力("情绪.feel", lambda *a, **k: None)
            _feel("开心", 6, "他来了")
            _feel("无聊", -40, "他来了")
        except Exception:        # noqa: BLE001
            pass
        # is_admin 认「号@平台」；裸比对整串永远撞不上（2026-12-01 名单改格式后这里失效）。
        # ctx.is_owner 在 从事件 里已按 (平台, 号) 判好，别再裸调 is_admin(uid)。
        if ctx.is_owner and HELP_STATE.get("suspended"):
            HELP_STATE.update(suspended=False, ts=time.time())
            log("[求助] 主人回话了，解除挂起，继续")
        from core.framework.config_load import _事件台 as _认台_事件
        if not private_allowed(uid, _认台_事件(event)):
            log("私聊不在允许名单，忽略 %s" % uid)
            return False
        _ph_priv = ""
        try:
            from core.framework.capability import 取能力
            _sit_p = 取能力("情绪.situation", lambda: {})
            _ph_priv = str(_sit_p().get("phase") or "")
        except Exception:        # noqa: BLE001
            _ph_priv = ""
        _is_cmd_priv = _is_owner_command(str(text or ""), ctx.is_owner)
        # 睡着时主人回「同意」「拒绝」也要先兑现挂着的群请求，不能只记成待回复
        if _ph_priv == "sleep" and ctx.is_owner:
            try:
                from core.framework.capability import 取能力
                _ans_sleep = 取能力("好友.answer_group_request")
                if _ans_sleep and _ans_sleep(text):
                    log("[好友] 睡着时主人回「%s」，群请求已处理" % (text or "")[:12])
                    return False
            except Exception as e:   # noqa: BLE001
                log("[好友] 睡着时处理群请求确认失败: %s" % e)
        if _ph_priv == "sleep" and not _is_cmd_priv:
            try:
                from core.framework.capability import 取能力
                _pend_pv = 取能力("生活.pending_add", lambda *a, **k: None)
                _pend_pv(str(uid), nickname or str(uid), text,
                         event.get("message_id"), str(uid or ""),
                         why="睡觉", kind="private",
                         msg_seq=event.get("message_seq"),
                         sender_uid=(event.get("sender") or {}).get("uid") or "")
                log("[待回复] 睡着时来私信，记一笔，醒了再回：%s" % (text or "")[:24])
            except Exception as e:   # noqa: BLE001
                log("[待回复] 记账失败: %s" % e)
            return False
        try:
            from core.framework.runtime_state import clear_jealous_asked as _clear_ja
            _clear_ja()
        except Exception:                         # noqa: BLE001
            pass
        if text and text[:1] not in ("/", "#", "／", "!", "！"):
            record_sample("chat", "对方：%s" % text)
        interject = True
    else:
        return False

    # ---- 段尾：把跨段状态写回 ctx ----
    ctx.to_me = to_me
    ctx.at_me = at_me            # 群里算完要写回：LLM 阶段靠它挂「对方引用了你」等提示
    ctx.quote_me = quote_me
    ctx.at_blank = at_blank
    ctx._prev_ask = _prev_ask
    ctx._media_ask = _media_ask
    ctx.text = text
    ctx.images = images
    ctx.videos = videos
    ctx.sticker_urls = sticker_urls
    ctx.image_text = image_text
    ctx.video_note = video_note
    ctx.saved_images = saved_images
    ctx.saved_videos = saved_videos     # 群 @ 补图路径里 _pm 会覆盖它，得写回
    ctx.interject = interject
    return True

def 阶段_指令处理(ctx: 消息上下文) -> bool:
    """处理指令（该接的消息里，是主人指令就执行）。

    前缀剥离 + cmd/key/is_owner 计算 + 指令权限 + 承诺结算 + 群请求确认 +
    handle_shell + 各 if cmd in 指令分支（原 2443-2865）。
    返回 False=已处理指令（不走 LLM），True=不是指令（走 LLM）。
    """
    脑 = _脑()
    log = 脑.log
    event = ctx.事件
    CFG = 脑.CFG
    cfg_get = 脑.cfg_get
    mtype = ctx.mtype
    text = ctx.text
    self_id = ctx.self_id
    uid = ctx.uid
    images = ctx.images
    videos = ctx.videos
    sticker_urls = ctx.sticker_urls
    quote_id = ctx.quote_id
    # 引用要带群序号（seq）和发送者 uid：协议端 reply 段的 #1 是 seq，
    # 不是 message_id（只给 id 会显示成「自己 · 1970/01/01 08:00」）
    quote_ref = {"id": quote_id, "seq": ctx.quote_seq, "uid": ctx.quote_uid}
    _strip_my_mentions = 脑._strip_my_mentions
    send_notice = 脑.send_notice
    send_text = 脑.send_text
    _voice = 脑._voice
    handle_shell = 脑.handle_shell
    _GLOBAL = 脑._GLOBAL
    bump_stats = 脑.bump_stats
    import os
    import re
    import time
    import subprocess
    # 指令的实现都在 指令面板 插件里（调指令 派发）；这里只留没有插件的
    # 充值/日程/忘记 三个分支，它们用到的函数动态取。
    forget_memory = 脑.forget_memory
    schedule_text = 脑.schedule_text
    # _title 在段内延迟 import（核心.框架.指令解析），不在这解包

    # 触发词检查要按「剥掉 @机器人 之后」的正文判：群里「@机器人 触发词指令」
    # 原文以 @ 开头、startswith 触发词永远 False，整条被 return False 静默丢掉。
    _裸文 = _strip_my_mentions(text, self_id).strip() if mtype == "group" else str(text or "").strip()
    prefix = CFG.get("trigger_prefix")
    if prefix and _裸文.startswith(prefix):
        text = _裸文[len(prefix):].strip()
        ctx.text = text          # 剥掉的前缀别留给下游（消息钩子/LLM 看到的是干净正文）
    elif prefix:
        return False
    if not text and not images and not videos and not sticker_urls:
        return False

    key = "%s:%s" % (mtype, event.get("group_id") if mtype == "group" else event.get("user_id"))
    is_owner = ctx.is_owner


    # 群里 @ 她的时候，正文前面会挂着「@机器人QQ」；指令要按剥掉它的文本认，
    # 否则「@100000001 菜单」既不是 "菜单" 也不以 / # 开头，永远匹配不上。
    cmd = _strip_my_mentions(text, self_id).strip() if mtype == "group" else str(text or "").strip()

    # 指令类消息只有主人能触发，其他人直接忽略
    if cmd[:1] in ("!", "！") and not is_owner:
        log("[权限] 非主人 %s 发了指令 %r，已忽略" % (event.get("user_id"), cmd))
        return False
    target_id = event.get("group_id") if mtype == "group" else event.get("user_id")
    bump_stats()
    if text:
        _GLOBAL["last_user_line"] = str(text)[:80]     # 事件结算时当「起因」用
    # 承诺账本：到点没做的先结账（欠分翻倍，攒够了才影响情绪），
    # 再看他这句里有没有答应什么——「说了没做都算数」。
    try:
        from core.framework.capability import 取能力
        _pchk = 取能力("生活.pledge_check", lambda: None)
        _pscan = 取能力("生活.pledge_scan", lambda *a, **k: None)
        _pchk()
        if text:
            _pscan(text, "his")
            from core.framework.capability import 取能力
            _pdone = 取能力("生活.pledge_done", lambda *a, **k: None)
            if any(w in text for w in ("好了", "弄完了", "做好了", "给你了",
                                       "办了", "发了", "搞定了")):
                if _pdone("his", text):     # 他答应的事真做了：信任回一点
                    from core.framework.capability import 取能力
                    _tc = 取能力("情绪.trust_change", lambda *a, **k: None)
                    _tc(6, "他答应了的事做到了")
    except Exception as e:                    # noqa: BLE001
        log("[承诺] 结算失败: %s" % e)

    if is_owner and mtype == "private":
        # 主人回「同意」「拒绝」：先兑现挂着的那条群请求，别当普通聊天
        try:
            from core.framework.capability import 取能力
            _answer_req = 取能力("好友.answer_group_request")
            if _answer_req and _answer_req(cmd, target_id):
                return False
        except Exception as e:                    # noqa: BLE001
            log("[好友] 处理群请求确认失败: %s" % e)

    if is_owner:
        handled, out = handle_shell(cmd, key, mtype, target_id)
        if handled:
            # 指令回执/命令输出是内容，不是口气：整条原样发，不拆条也不截
            send_text(mtype, target_id, out, reply_to=quote_ref, split=False)
            return False

    try:
        from core.framework.command_parse import title as _title
    except Exception:                             # noqa: BLE001
        def _title(e, n, x=""):
            return ("%s %s%s" % (e, n, (" · " + x) if x else "")) + "\n" + "─" * 20

    # ---- 敏感门：主人回复「确认」兑现挂着的敏感指令 ----
    if is_owner:
        try:
            from core.framework.sensitive_gate import 处理确认文本
            _确认回 = 处理确认文本(ctx)
            if _确认回:
                # 标记已确认，让下面的插件钩子正常跑（安全门会放行）
                ctx._已确认 = True
                cmd = _确认回.get("指令", cmd)
                ctx.cmd = cmd
        except Exception as e:                    # noqa: BLE001
            log("[敏感门] 确认处理出错: %s" % e)

    # ---- 插件指令钩子：先让 @on_command 插件接，谁返回 dict 谁短路 ----
    # ctx.cmd/key/… 必须在派发前就位：插件全靠 ctx.cmd 切参数、ctx.key 找会话，
    # 以前这两项到段尾（return True 前）才写，指令插件一碰就 AttributeError，
    # 被 _跑 吞掉后静默落到内置分支——插件成了摆设、内置成了影子正本。
    ctx.cmd = cmd
    ctx.key = key
    ctx.is_owner = is_owner
    ctx.target_id = target_id
    ctx.text = text
    try:
        from core.framework.plugin_loader import 取加载器
        _插件回 = 取加载器().调指令(cmd, ctx)
        if isinstance(_插件回, dict):
            return False      # 插件已处理（或已发通知），不再走下面的内置分支
    except Exception as e:                        # noqa: BLE001
        log("[插件] 指令钩子调度出错: %s" % e)

    # （更新梗库/私梗/状态/帮助 等指令已全部由 指令面板 插件实现，不再内置影子分支
    #  ——插件被「插件 停用 X」关掉就该真的不响，留内置会让停用变成假成功。
    #  帮助/菜单/指令 没有插件：12-03「不要菜单」后 menu_text 已删，交给 LLM 直接回。）
    if cmd in ("充值",):
        if is_owner:
            err = ""
            _充值页 = str(CFG["模型"].get("balance_url") or CFG["模型"]["base_url"]).rstrip("/")
            try:
                from system.factory import 当前后端
                if not 当前后端().打开网页(_充值页):
                    err = "浏览器没能打开"
            except Exception as e:            # noqa: BLE001
                err = str(e)
            if err:
                instr = ("你想在主人电脑上打开模型充值页，但没打开成功，"
                         "原因是「%s」。用一句话告诉他，"
                         "让他自己去模型接口的站点充值。" % err)
            else:
                instr = ("你刚在主人电脑上打开了模型接口的站点"
                         "（让他找「充值」入口）。"
                         "用一句话叫他去充值，充完说一声你给他查余额。")
            send_notice(mtype, target_id, _voice(instr, max_tokens=60))
        return False

    if cmd in ("日程",):
        data = schedule_text()
        if data:
            send_notice(mtype, target_id,
                     _voice("", _title("📅", "今日日程", time.strftime("%m-%d"))
                            + "\n" + data))
        else:
            send_notice(mtype, target_id,
                     "今天没排什么安排。")
        return False

    # 忘记没有插件版，留内置；按 cmd 认（剥过 @ 的正文）——用 text 的话群里
    # 「@机器人 /忘记1」永远匹配不上 ^[/#／]忘记。
    forget = re.match(r"^[/#／]忘记\s*(\d+)$", cmd)
    if forget:
        idx = int(forget.group(1)) - 1
        item = forget_memory(uid, idx)
        if item:
            send_notice(mtype, target_id, "删了：%s" % item)
        else:
            send_notice(mtype, target_id, "没有第 %d 条。" % (idx + 1))
        return False

    # ---- 活人感：静默期 / 刷屏收尾 / 忙闲敷衍 / 睡觉装死 ----
    # 不是指令：交给 LLM（ctx.cmd/key 等在上面派发前已写好）
    return True


def 阶段_消息钩子(ctx: 消息上下文) -> bool:
    """消息钩子调度 —— 让 @on_message 插件拦截/改写普通消息。

    在「阶段_指令处理」判定不是指令（返回 True）之后、「阶段_LLM回复」之前跑。
    指令消息已被上一阶段短路，走不到这里；到这儿的都是要走 LLM 的普通消息。

    约定（与 @on_command 一致）：插件钩子返回 dict（如 {"已处理": True}）即拦截，
    由插件自己负责发消息；返回 None 继续下一个插件 / 基础对话（LLM）。
    """
    脑 = _脑()
    log = 脑.log
    try:
        from core.framework.plugin_loader import 取加载器
        _插件回 = 取加载器().调消息(ctx)
        if isinstance(_插件回, dict):
            return False      # 消息插件已处理（拦截），不再走 LLM
    except Exception as e:                        # noqa: BLE001
        log("[插件] 消息钩子调度出错: %s" % e)
    return True               # 没人接 → 继续走 LLM


# 两次都没拿到正文时的兜底话术（硬编、不走模型 —— 接口挂了也得有回应）。
# 2026-12-18：以前这里是一句死台词「唔……我刚卡了一下，你说的我记着呢。」，
# bot.log 实锤 12-14 起念了 41 遍，群里时不时就冒一句「刚卡了一下」。
# 改成从池子里挑一句最近没说过的；池子只放「没接住，请你再说一遍」这类话，
# 不编「我记着呢」—— 风控时压根没读懂他刚才说啥，说记着是假的。
兜底软话池 = (
    "嗯？刚才那句我没接住，你再说一遍？",
    "唔，我走神了一下，你刚说啥来着？",
    "等等，我刚才没听清，再说一次？",
    "哎，刚才那下脑子空了，你重说一遍？",
    "啊……刚才那句我漏了，你再讲一次？",
)


def 兜底软话():
    """挑一句最近没说过的兜底话；全撞车了（池子小）就随机来一句。"""
    import random
    try:
        from core.framework.runtime_state import GLOBAL as _G
        说过 = {str(x).strip() for x in (_G.get("said_recent") or [])}
    except Exception:                            # noqa: BLE001
        说过 = set()
    候选 = [s for s in 兜底软话池 if s not in 说过] or list(兜底软话池)
    return random.choice(候选)


def 阶段_LLM回复(ctx: 消息上下文) -> bool:
    """LLM 回复：组装 system_prompt + 调 agent_turn + 分片发送。管线终点。"""
    脑 = _脑()
    log = 脑.log
    event = ctx.事件
    CFG = 脑.CFG
    cfg_get = 脑.cfg_get
    mtype = ctx.mtype
    text = ctx.text
    self_id = ctx.self_id
    gid = ctx.gid
    uid = ctx.uid
    key = ctx.key or ("%s:%s" % (mtype, gid or uid))
    from core.framework.runtime_state import 会话显示名 as _会话文
    target_id = ctx.target_id or (gid or uid)
    quote_id = ctx.quote_id
    # 引用要带群序号（seq）和发送者 uid：协议端 reply 段的 #1 是 seq，
    # 不是 message_id（只给 id 会显示成「自己 · 1970/01/01 08:00」）
    quote_ref = {"id": quote_id, "seq": ctx.quote_seq, "uid": ctx.quote_uid}
    pre_key = "%s:%s" % (mtype, gid or uid)
    is_owner = ctx.is_owner
    at_blank = ctx.at_blank
    _media_ask = ctx._media_ask
    _prev_ask = ctx._prev_ask
    images = ctx.images
    videos = ctx.videos
    sticker_urls = ctx.sticker_urls
    image_text = ctx.image_text
    video_note = ctx.video_note
    voice_note = ctx.voice_note
    saved_images = ctx.saved_images
    saved_files = ctx.saved_files
    nickname = ctx.nickname
    to_me = ctx.to_me
    my_epoch = ctx.my_epoch
    at_me = ctx.at_me
    quote_me = ctx.quote_me
    interject = ctx.interject
    saved_stickers = ctx.saved_stickers
    raw = ctx.raw
    _gid = ctx.gid
    _files = ctx.files                       # 原始 URL：和 saved_files 一起判「没下下来」
    at_qq = event.get("user_id") if mtype == "group" else None
    sem = ctx.信号量
    _ep_key = ctx._ep_key                      # 这条会话的 key（用来清「正在回」）
    _uid_now = str(event.get("user_id") or "")  # 这条是谁发的
    from collections import deque
    import time
    import re
    import random
    # 对话大脑 helper（只解包 LLM 段真正用到的）
    (clock_note, rules_prompt, agent_turn, send_text, get_history, push_turn,
     private_guard, drain_pending, _key_lock, maybe_write_diary, memory_prompt,
     learning_prompt, schedule_prompt, her_said_block, _typing,
     GENERAL_RULE_KEYS, GROUP_RULE_KEYS,
     note_group_message, LAST_GROUP_REPLY, LAST_REPLY_TARGET, DIARY_SEEN,
     maybe_send_voice, maybe_send_sticker, maybe_random_poke, human_pause,
     record_sample, send_epoch, apps_prompt, dm_state, downloads_dir,
     GROUP_CLIP_CACHE, GROUP_RECENT, USER_LINES, 跨渠道_LINES, radar_text, self_action_text,
     self_panel_for, auto_lookup, light_turn, recall_files, tidy_text,
     trim_human, web_fetch, 说话系数, 长度预算, _ctx_text,
     mentioned_me) = (
        脑.clock_note, 脑.rules_prompt, 脑.agent_turn, 脑.send_text,
        脑.get_history, 脑.push_turn, 脑.private_guard, 脑.drain_pending,
        脑._key_lock, 脑.maybe_write_diary, 脑.memory_prompt,
        脑.learning_prompt, 脑.schedule_prompt, 脑.her_said_block, 脑._typing,
        脑.GENERAL_RULE_KEYS, 脑.GROUP_RULE_KEYS,
        脑.note_group_message, 脑.LAST_GROUP_REPLY, 脑.LAST_REPLY_TARGET,
        脑.DIARY_SEEN, 脑.maybe_send_voice, 脑.maybe_send_sticker,
        脑.maybe_random_poke, 脑.human_pause, 脑.record_sample, 脑.send_epoch,
        脑.apps_prompt, 脑.dm_state, 脑.downloads_dir, 脑.GROUP_CLIP_CACHE,
        脑.GROUP_RECENT, 脑.USER_LINES, 脑.跨渠道_LINES, 脑.radar_text, 脑.self_action_text,
        脑.self_panel_for, 脑.auto_lookup, 脑.light_turn, 脑.recall_files,
        脑.tidy_text, 脑.trim_human, 脑.web_fetch,
        脑.说话系数, 脑.长度预算, 脑._ctx_text, 脑.mentioned_me)
    try:
        from core.framework.capability import 取能力
        situation = 取能力("情绪.situation", lambda: {})
    except Exception:            # noqa: BLE001
        situation = None
    # ---- 活人感：静默期 / 刷屏收尾 / 忙闲敷衍 / 睡觉装死 ----
    if mtype == "private":
        drain_pending()          # 主人来了，优先把攒着的事办了
        verdict = private_guard(pre_key, text, mtype, target_id, quote_id,
                                is_owner=bool(ctx.is_owner))
        if verdict in ("drop", "replied"):
            return False

    _conv_lock = _key_lock("%s:%s" % (mtype, target_id))
    # 上一条还在跑就排队等，不丢消息（以前等 90 秒就扔，他连发几条全没了）。
    # 等到 3 分钟还没轮上才放弃 —— 那是真出事了，日志里也说清楚。
    if not _conv_lock.acquire(timeout=180):
        log("[并发] %s 等了 3 分钟还没轮上（上一条卡住了），这条放弃" % _会话文(key))
        return False

    def _conv_done():
        try:
            if _conv_lock.locked():
                _conv_lock.release()
        except Exception:                     # noqa: BLE001
            pass

    # 从这里到函数结尾，锁/sem/「正在回」三样都必须在 finally 里放开：
    # 502、空回复、异常、被新消息打断 —— 任何一条路都不许把它们留在身上，
    # 否则下一条消息会被「上一条还没处理完」「不打断她正在回」永远挡在外面。
    _ep_谁 = _uid_now
    # sem.acquire() 不能无限等：LLM 调用慢（大上下文/中转站抖）时上一条攥着 sem，
    # 这条一等就是永远 —— _conv_lock 不放，后面全排队 3 分钟放弃。
    # 给 120 秒上限：等不到就当这条处理不了，放开锁和 owner，别把会话锁死。
    if not sem.acquire(timeout=120):
        log("[并发] %s 并发槽等了 2 分钟没等到，这条放弃" % _会话文(key))
        _conv_done()
        from core.framework.runtime_state import 收工 as _收工
        _收工(_ep_key, _ep_谁)
        return False
    try:
        _now = time.localtime()
        # 他发来 B 站链接就自己先看一遍：标题、UP 主、简介，有字幕连字幕一起读。
        # bili_hint 早就写好了却一直没接进来，所以她收到链接只会说"我看不了视频"；
        # 接进来之后也不能只塞进用户消息——她会以为那是"待办"，跑去开浏览器截图，
        # 折腾几轮回一句"没搞定"。所以放进 system 里当"已经看过的事实"。
        _bili_note, _bili_link = "", False
        if text:
            try:
                from core.framework.media_process import BILI_RE as _bre, bili_hint as _bh
                if _bre.search(text):
                    _bili_link = True
                    _bili_note = _bh(text, timeout=6)
                    if _bili_note:
                        log("[B站] 先看了一遍：%s" % _bili_note.split("。")[0][:80])
                    else:
                        log("[B站] 链接没抓到内容（风控/network/没登录态）")
            except Exception as e:            # noqa: BLE001
                log("[B站] 解析链接失败: %s" % e)
        # 前缀缓存：最前面放「人设 + 行事规矩」这种每轮都不变的静态段，
        # 历史紧跟在后面；时间、状态、记忆这些每轮都变的动态段挪到历史之后
        # （见下面 messages 的组装）。这样上一轮发过的「静态段 + 历史」
        # 在这一轮能整段命中缓存——以前时间戳卡在 persona 后面（约 250 token 处），
        # 分钟一变后面十几万字全作废，命中率永远是 0。
        # 通用禁令放一处：不分场合都成立的那些，永远都注入。
        # 场合性的分寸不写死在这——那是经验层的事（数据/学习经验.yaml 的 lessons），
        # 只在某种场面成立的判断，让她自己从样本里攒、自己改。
        _rule_keys = list(GENERAL_RULE_KEYS)
        if mtype == "group":
            _rule_keys += list(GROUP_RULE_KEYS)
        # 前缀缓存：这几块「每轮字节完全相同」的固定说明（跟人设、规矩一样不随轮次变）
        # 归到静态段，跟历史一起整段命中；以前它们混在历史后的动态段里，内容明明没变
        # 却因同段的时间/状态每轮变而跟着一起作废，白丢几百 token 的命中。
        static_prompt = (
            CFG.get("人格") + rules_prompt(*_rule_keys)
            + "\n\n【接着聊，别当新对话】下面是你和他的聊天记录（有私聊也有群里的话）。"
            "这是同一个人的同一段关系：他前面提过的事、你们之间的梗和旧账，该接就接，"
            "别假装第一次见、也别要求他把话说第二遍。真记不清细节就用记忆和日记去对，别硬编。"
            + "\n\n【怎么发消息】你是在 QQ 上打字。"
            # 表达约定以人格卡和相处经验为主；这里只约束事实、隐私和可执行格式。
            "\n像平时相处那样回应：先听懂他这句话的意思和情绪，再用你自己的口吻接话。"
            "可以追问、补充、分享联想或认真帮忙，按话题需要决定长短；不用每次都先吐槽或先表态。"
            "他明确要步骤、名单、模板或方案时，给他真正能用的内容，格式清楚即可。"
            "不确定的事实就说明不确定；没发生过的事不要编。涉及隐私或实际操作时照常谨慎。"
            "避免套话和重复刚说过的句式，但不必为了显得像人而故意加语气词或错字。"
            + "\n\n【屏幕】你能看到当前屏幕（截图），也能动鼠标键盘。"
            "screen_look 会附上屏幕上认出的文字（OCR），那就是你能看见的全部内容；"
            "就描述这些文字和窗口标题里有的东西，没认出来的细节别编。"
            "你拥有鼠标和键盘的完全控制权：浏览网页或软件时不要只看第一屏，"
            "像人一样用 scroll_page 向下滚动、翻页或按方向键，去看看下面藏着什么；"
            "看到有趣的视频或帖子，就用鼠标点开它。"
            "如果画面里已经打开了目标页面/软件，别重新搜索或重复打开，直接用鼠标操作它。"
            "一旦截图里出现登录、验证码、扫码、授权之类的窗口，"
            "立刻停手，截图发给我并傲娇求助（就一句，你自己组织，别客气）。")
        # system_prompt 从这里开始只装「每轮会变」的动态段，最后放在历史之后
        group_block = ""      # 群聊近况：单独放在历史之前，做成稳定前缀（见下）
        system_prompt = (
            "\n\n现在是%s，星期%s（%s）。"
            "涉及时间的问题就按这行说，别自己推算或编造；"
            "也别把钟点说错档：0 点以前的深夜不算凌晨；"
            "他发「早上好」就按早上接，别反过来说中午/下午；"
            "季节冷热按这个日期说，别凭感觉。"
            "**没事别主动报几点几分**——真人不会每句话都带时间，他问钟点才说。"
            % (clock_note(_now), "一二三四五六日"[_now.tm_wday],
               time.strftime("%Y-%m-%d", _now)))
        _sit = situation()
        # 日程优先：先说她在干什么、忙不忙，情绪是叠加在这之上的
        if _sit.get("phase") == "busy":
            system_prompt += ("\n\n【你此刻的状态】手头正忙（%s）。"
                              "醒了就是醒了，别再扯回笼觉、还想睡、补觉——作息卡没写「睡」就一个字都别往睡上靠。"
                              % (_sit.get("activity") or "有事"))
        elif _sit.get("phase") == "sleep":
            system_prompt += ("\n\n【你此刻的状态】你正睡着（%s 是睡觉的时间），"
                              "被吵到只会不耐烦，一句话打发，别接话茬。"
                              "现在是%s。"
                              % (_sit.get("activity") or "睡着", clock_note(_now)))
            try:                               # 统一状态说明（此刻.py 一处维护）
                from core.framework.capability import 取能力
                _sleep_note = 取能力("生活.sleep_note", lambda *a, **k: '')
                system_prompt += _sleep_note()
            except Exception:                  # noqa: BLE001
                pass
        elif _sit.get("wind_down"):
            system_prompt += ("\n\n【你此刻的状态】你正准备睡（%s），过一会儿就躺下了。"
                              "困了、想睡了，话自然短；他要没什么要紧事就说句「困了」「先睡了」"
                              "这类收尾的话，别硬撑着聊。"
                              % (_sit.get("activity") or "睡前收尾"))
        # 多维情绪摆给她自己看：不是面板数字，是"今天这股劲"
        try:
            from core.framework.capability import 取能力
            _feels_now = 取能力("情绪.feels", lambda: {})
            _f_now = _feels_now()
            _hot = [(k, int(v)) for k, v in _f_now.items()
                    if v >= 25]
            if _hot:
                system_prompt += (
                    "\n\n【你此刻的情绪】%s。让它影响你说话的样子——劲大的那根决定语气和长短；"
                    "但别报数字，也别说「我现在很累」「我有点闷」这种说明书话，直接那样说话就行。"
                    % "、".join("%s %d" % (k, v) for k, v in _hot))
            try:                       # 组合情绪只给走向，不许点名字（开源那套的红线）
                from core.framework.capability import 取能力
                _ct = 取能力("情绪.combo_tone", lambda: '')
                _tone = _ct()
                if _tone:
                    system_prompt += (
                        "\n（这会儿说话往这个方向走：%s。"
                        "但「嫉妒」「委屈」「撒娇」这类词一个都不许说出口——"
                        "说出来就成了台词，人不会这么讲话。）" % _tone)
            except Exception:          # noqa: BLE001
                pass
        except Exception:                      # noqa: BLE001
            pass
        if _sit.get("mood") == "angry":
            system_prompt += ("\n\n【你此刻的心情】还在生气。语气带刺、话短，"
                              "别一下软下来，也别装作没事；他哄你了才慢慢缓和。")
        elif _sit.get("mood") == "ignored":
            system_prompt += ("\n\n【你此刻的心情】被晾着了，有点闷，回得敷衍点，"
                              "别主动热络。也别当面跟他算账、别提你等了多久——"
                              "心里不痛快，话自然淡一点就够了。")
        if mtype != "group" and text:
            # 私聊说的也记进 USER_LINES：群聊那边才看得见他刚在私聊里说过什么
            # 〔私聊〕这个标是给群聊那边看的：认人用，内容不许搬进群
            _ul = USER_LINES.setdefault(
                str(event.get("user_id")), deque(maxlen=(int(cfg_get("框架.上限.跨会话发言条数")) or None)))
            _line = "〔私聊〕" + str(text)
            if not _ul or list(_ul)[-1] != _line:
                _ul.append(_line)
        # 跨渠道：同一个人在 QQ/B站/抖音说的话统一记，换平台不断片
        if text:
            from core.framework.config_load import 统一身份 as _统一
            _uid_cross = _统一(str(event.get("user_id") or ""),
                               str(event.get("平台") or ""))
            if _uid_cross:
                _xul = 跨渠道_LINES.setdefault(
                    _uid_cross, deque(maxlen=(int(cfg_get("框架.上限.跨会话发言条数")) or None)))
                _xline = "〔%s〕%s" % (str(event.get("平台") or ""), str(text))
                if not _xul or list(_xul)[-1] != _xline:
                    _xul.append(_xline)
        mem = memory_prompt(event.get("user_id"), text)
        if mem:
            system_prompt += mem
        if mtype == "group":
            prev = list(USER_LINES.get(str(event.get("user_id")), []))
            prev = [x for x in prev if str(x).strip()]
            # 私聊里说的话不打进群聊上下文：他私聊里让你读文件、跟你算账、
            # 说家里的事，群里一个字都不该出现（2026-11-15 就这么把私聊
            # 测试读文件的事聊到群里去了）。人还是认得出来的——群近况里
            # 有他刚说的话，记忆里也有人。
            _priv = [x for x in prev if str(x).startswith("〔私聊〕")]
            prev = [x for x in prev if not str(x).startswith("〔私聊〕")]
            if len(prev) > 1:
                system_prompt += ("\n\n【他之前在别的群跟你说过】\n"
                                  + "\n".join("- " + x for x in prev[:-1]))
            if _priv:
                system_prompt += ("\n\n【私事别外传】他在私聊里跟你说的话、"
                                  "你们私聊里在做什么，都属于你们俩的私事："
                                  "群里一个字都不许提，也别接着那边的话头往下说——"
                                  "群里按大家在聊的说。")
            _群近况 = _ctx_text(event.get("group_id"))
            if _群近况:
                # 群近况是整段提示词的大头（十几万字），不能每轮按「最近 N 行」重截：
                # 开头每轮都往后滑，上一轮的前缀就整段作废。改成「冻结快照」，
                # 新行另放动态段，并把大块并在静态 system 里（见 messages 组装），
                # 这样上一轮发出去的整段群块能原样命中缓存。
                # 带链接的卡片气泡（闪传/分享/图片地址）先压成一句：URL 本体不进提示词，
                # 一条卡片就是几百字，每轮全量重发会把包撑到十几万 token（2026-12-19 实锤）
                _lines = [_压卡片行(x) for x in _群近况.splitlines()]
                _room = _群近况上限(_私聊剩余额度(key, static_prompt + system_prompt))
                _群近况, _新行 = _群近况快照(event.get("group_id"), _lines, _room)
                group_block = ("\n\n【群里最近在聊】先看懂这些再说话，别答非所问，也别重复别人说过的：\n"
                               + _群近况)
                if _新行:
                    system_prompt += ("\n\n【群里刚刚又有人说】\n" + "\n".join(_新行))
            # 群聊里的分寸不写死：归学习层的 lessons 管（她从那边的样本里学）
            if at_blank:
                system_prompt += (
                    "\n\n【他只@了你，什么都没说】他要找你的话还没打出来。"
                    "直接问他找你干嘛，就一句短话；"
                    "别自己猜题目、别编他问了什么、也别阴阳怪气。")
            elif _media_ask:
                system_prompt += (
                    "\n\n【他先发了东西，再把你@过来】他多半是在问刚才那张图/"
                    "那个表情包是什么意思、或者要你接着看图说话。"
                    "先看图上的字和画面内容再答；看得见什么就说什么，"
                    "别只回一句「叫我干嘛」，也别编图里没有的东西。")
            elif _prev_ask:
                system_prompt += (
                    "\n\n【他问的是这句】「%s」——他是发完这句才 @ 你的，"
                    "所以你要回答这个，别只回一句「叫我干嘛」；"
                    "不知道就直说不知道。" % _prev_ask)
            _cur = nickname or "群友"
            system_prompt += (
                "\n\n【这两条在说谁】上面那条消息是 %s 说的；你回的话就是回给他。\n"
                "群里有好几个人。聊天记录前面那个名字就是说话的人。\n"
                "**任何时候都别把 QQ 号念出来**——连你自己的号也别念，也别写成「QQ1xxxx」这种；"
                "要说谁就说名字或「你」。\n" % _cur)
            from core.framework.runtime_state import group_roster as _roster
            _rl = _roster(event.get("group_id"))
            if _rl:
                system_prompt += "\n\n【群里的人】%s" % _rl
            system_prompt += (
                "\n\n【场合】这是群聊，不是私聊，好几个人同时在说话。\n"
                "群友之间开玩笑、黑话、互骂是常态，别照字面当真"
                "（「他死了」多半是说游戏掉线，「傻逼」可能是互相闹着玩）；\n"
                "没看懂就先问一句「啥意思」，或者干脆不接，别硬接、别自己圆；\n"
                "别编他们没说过的话，也别猜谁是谁；拿不准的事就说不知道，"
                "你只是群里一个嘴碎的旅人，不是什么都知道。")
        else:
            # 私聊也带着他在群里说过的话：同一个人，不该一进私聊就断片
            _pl = []
            for _x in list(USER_LINES.get(str(event.get("user_id")), [])):
                _x = str(_x)
                if not _x.strip():
                    continue
                # 〔私聊〕这个标只给群聊那边看，私聊里不用摆出来
                _txt = _x.replace("〔私聊〕", "", 1)
                if _txt == str(text):
                    continue          # 这条就是他现在说的
                _pl.append(_txt)
            # 这两段以前是裸奔的：谁说话多、她说得多，就一直涨（有一天单人是 8 万字，
            # 加上她自己 3 万字，光提示词就 11 万）。现在跟群近况一个待遇 ——
            # 按「预算 × 压缩线 - 历史 - 已经拼进去的提示词」把剩下的额度分给它们。
            _额度 = _私聊剩余额度(key, static_prompt + system_prompt)
            if _pl:
                system_prompt += ("\n\n【他最近在群里／别处说过的话】"
                                  "同一个人，不一定是跟你说的：\n"
                                  + _截行(["- " + x for x in _pl], _额度 // 2))
            # 跨渠道：他在别的平台（B站/抖音）说过的话也带进来
            from core.framework.config_load import 统一身份 as _统一2
            _xkey = _统一2(str(event.get("user_id") or ""),
                           str(event.get("平台") or ""))
            _xpl = [x for x in list(跨渠道_LINES.get(_xkey, []))
                    if str(x).strip() and str(x) != "〔%s〕%s" % (str(event.get("平台") or ""), str(text))]
            if _xpl:
                system_prompt += ("\n\n【他在别的地方跟你说过】"
                                  "同一个人，换了个地方说话：\n"
                                  + _截行(["- " + x for x in _xpl], _额度 // 2))
            _mine_in_groups = []
            for _g, _lines in GROUP_RECENT.items():
                for _ln in list(_lines):
                    if str(_ln).startswith("我："):
                        _mine_in_groups.append(str(_ln))
            if _mine_in_groups:
                system_prompt += ("\n\n【你最近在群里说过】\n"
                                  + _截行(["- " + x[2:] for x in _mine_in_groups],
                                          _额度 // 2))
        # 走过一次就记住：以前办过类似的事，把旧路摆出来（走不通让它自己重探）
        try:
            from core.framework.capability import 取能力
            _rp = 取能力("路线.route_prompt")
            _route = _rp(text) if (_rp and is_owner and text) else ""
            if _route:
                system_prompt += _route
        except Exception as e:                # noqa: BLE001
            log("[路线] 注入失败: %s" % e)
        # 她库里有哪些梗图（只列题材，不列编号）：接梗时心里有数
        try:
            from core.framework.extension_api import 模块 as _扩展模块_1394
            _stk = getattr(_扩展模块_1394('网络梗库'), 'sticker_prompt')
            system_prompt += _stk()
        except Exception as e:                # noqa: BLE001
            log("[表情] 清单注入失败: %s" % e)
        system_prompt += learning_prompt(mtype)
        system_prompt += apps_prompt()
        if _bili_note:
            system_prompt += (
                "\n\n【他刚发来的视频，你已经看过了】\n%s\n"
                "这就是你看到的全部。**别去开浏览器、别截图、别跑命令「打开」它**——"
                "内容已经在你手里了，直接跟他聊；他问细节，你能答多少答多少，"
                "没看到的地方就说没注意，不许说「我打不开」「我试了几轮没搞定」。"
                "（「字幕原文」是视频里一句句说的话，你照着这个理解内容；"
                "简介和热评是别人写的、热评是别人看完说的——顺着聊就行，"
                "别当成你自己写的，也别大段念出来）"
                % _bili_note)
        elif _bili_link:
            system_prompt += (
                "\n\n【他刚发来的视频链接】你这会儿没打开（抓不到内容）。"
                "就直说打不开、让他把标题或内容说一句，别编、也别提什么工具。")
        # 说话的地方：QQ 之外还有哔哩哔哩私信（协议端投递时打了「平台」标）。
        # 同一个人格的记忆只有一份，换平台不是换人 —— 别问「你是谁」，也别拒。
        _平台 = str(event.get("平台") or "").strip()
        if _平台 and _平台 != "QQ":
            from core.framework.caps import 取 as _平台取
            能收 = _平台取(_平台, "能收", "这边只能收文字") or "这边只能收文字"
            不可提 = _平台取(_平台, "不可提", "别许诺发语音、发文件，") or "别许诺发语音、发文件，"
            system_prompt += (
                "\n\n【在哪儿说话】这条是从%s私信发来的，不是 QQ。\n"
                "你记着的人和事照旧算数：要是同一个人换了地方来找你，"
                "认得出就认，别装不认识、别问「你是谁」、也别说「我加不了你」。\n"
                "%s，所以%s"
                "也别提 QQ 上的功能（空间、说说、戳一戳）——"
                "那些在这儿没有。" % (_平台, 能收, 不可提))
        sp = schedule_prompt()
        if sp:
            system_prompt += sp
        if interject:
            system_prompt += ("\n\n【插话】没人叫你，是你自己听见了凑上去搭一句。"
                              "只回一句，短，别总结别追问太多，也别长篇大论。")
        elif quote_me:
            system_prompt += ("\n\n【对话背景】对方引用了你刚说的一句话，顺着那句话接下去，别当没看见。")
        elif is_owner:
            system_prompt += ("\n\n【看图规矩】只谈这条消息里带的图，"
                              "别拿以前发过的图顶替（他发了新图，就别再说上一张）。"
                              "图上的字认得清就照字说，认不清就说认不准，别编。")
            system_prompt += ("\n\n【图片】对方发来的图会自动存到本机，消息里会告诉你路径。"
                              "视频也一样：会自动存进 Videos 并附上时长、分辨率有没有声音；"
                              "别人发 B 站链接过来，你会自己点开看标题、UP 主、简介和字幕，"
                              "消息里会把看到的东西给你。"
                              "看不到画面内容就别硬编，就按收到的这个视频说人话；"
                              "**永远不许说「我没有看视频的功能」「我只能一屏一屏看截图」"
                              "「你看不了视频」这类话——那是拆自己的台**，看得见多少说多少就行。"
                              "要另存/移动就用 save_image 工具，"
                              "别去 .cache/thumbnails 或系统里用 ls/find 猜哪张是对方的图。")
            system_prompt += ("\n\n【对话对象】对方是你的老主顾、也是熟人，能给你结账的那种。"
                              "对他可以给折扣、可以损得更狠，也可以讨赏；他让你白干你就抱怨两句再照做。")
            if cfg_get("动作路线.agent.enable"):
                # 机器/系统相关的操作提示由系统后端给出：Linux 仍是原样，
                # Win/macOS 不写死 xdg-open / pgrep / 本机客户端路径。
                from system.factory import 当前后端
                system_prompt += 当前后端().agent命令提示(downloads_dir())
                system_prompt += ("\n\n**上 B 站一律用 bili_ 开头的工具**（bili_browse 刷、bili_watch 看、"
                                  "bili_act 点赞投币收藏/弹幕/评论、bili_post 发动态、bili_dm 私信）："
                                  "走的是她自己那个 B 站号，看到的就是她看到的。"
                                  "**想给别人看一条视频，就用 bili_dm 带上 video** —— 那是视频卡，"
                                  "别只甩一条链接；B 站上就干这个（分享视频），闲聊留给 QQ。"
                                  "**别开哔哩哔哩客户端、也别用 xdg-open 打开 B 站网页**再截图认字 —— "
                                  "那条路又慢又认不准，她自己的号也登录不上。\n")
                # 抖音那边是另一家：B 站能搜，抖音只有推荐流；「看懂」靠抽帧
                try:
                    from channels import douyin as _dy2
                    _有抖音 = _dy2.可用() and _dy2._开()
                except Exception:                 # noqa: BLE001
                    _有抖音 = False
                if _有抖音:
                    system_prompt += (
                        "\n\n【抖音】她还有个抖音号，那边用 douyin_ 开头的工具："
                        "douyin_browse 刷推荐流（只能一条条往下翻，没有搜索也没有热榜）、"
                        "douyin_watch 看懂一条作品（抽几帧真画面认出来，抖音没字幕可读）、"
                        "douyin_share 把作品当卡片分享到私信、douyin_act 点赞收藏关注/评论。"
                        "**有人发抖音分享链接或作品号过来，就直接 douyin_watch 看**，"
                        "别用浏览器去开抖音网页（登录不上，也看不见画面）。"
                        "想给他看一条好视频，用 douyin_share 发卡片，别甩链接。")
        elif CFG.get("owners"):
            system_prompt += ("\n\n【对话对象】对方是普通客人，报酬要算清楚，别轻易让价。")
        if mtype == "private":
            _rhythm = dm_state(key).pop("rhythm_hint", None)
            if _rhythm:
                system_prompt += ("\n\n【此刻的情况】%s。"
                                  "要不要照平时那样接话、还是敷衍一句、干脆不回，你自己拿捏；"
                                  "真要收场就好好收，别装作没事。" % _rhythm)
        if mtype == "private" and dm_state(key).pop("busy_hint", None):
            from core.framework.capability import 取能力 as _取能力
            _ca = _取能力("生活.current_activity")
            _act = _ca() if _ca else {}
            system_prompt += ("\n\n【隐藏提示】你此刻正在「%s」，很忙。"
                              "想让他等就直说。"
                              % ((_act or {}).get("title") or "忙"))

        # 「他只回几个字=敷衍」这种按字数判的规矩已经删了：
        # 「接」这种一两个字的回复往往正是在回答她上一句问的问题，
        # 硬塞「他太敷衍」会让她反过来追问「接什么」，等于自己打自己脸。
        # 短回复怎么理解，交给模型看上下文，规矩进经验。
        # 自我层面板（文档 A 的 P2）：只读、默认关、一个会话只注一次
        try:
            system_prompt += self_panel_for(key)
        except Exception:                  # noqa: BLE001
            pass
        # 生活化的上下文（今天的事 + 心里的目的 + 屏幕所见）只从这一处拿：
        # 睡眠时整包为空，不再靠每个模块自己判断"该不该注入"
        try:
            from core.framework.capability import 取能力
            _life_bundle = 取能力("生活.life_bundle", lambda: '')
            system_prompt += _life_bundle()
        except Exception as e:                # noqa: BLE001
            log("[此刻] 注入失败: %s" % e)
        # 承诺账本 + 信任：两本账都摆出来，她说话才接得住
        try:
            from core.framework.capability import 取能力
            _pb = 取能力("生活.pledge_block", lambda *a, **k: '')
            _hb = _pb("his")
            if _hb:
                system_prompt += ("\n\n" + _hb +
                                  "\n（他回来的时候可以把这笔账念一句，别一次全倒出来；"
                                  "他真做完了就算了。别报「欠 2 分」这种数字，那是你心里的事）")
            _mb = _pb("mine")
            if _mb:
                system_prompt += ("\n\n" + _mb +
                                  "\n（这是你自己欠他的：心里有点压力，可以主动提一句，"
                                  "别说成正式道歉，也别一次全还）")
        except Exception as e:                # noqa: BLE001
            log("[承诺] 注入失败: %s" % e)
        try:
            from core.framework.capability import 取能力
            _tl = 取能力("情绪.trust_level", lambda: 0)
            _lv = _tl()
            if _lv not in ("信任", "基本信"):
                system_prompt += ("\n\n【你对他】%s。不用说分数：疑心就说疑心的口气——"
                                  "他说什么你先掂量一下真假，可以追问「真的？」「你少来」，"
                                  "但别像审讯，也别把「信任」「怀疑」这些词说出口。"
                                  % _lv)
        except Exception as e:                # noqa: BLE001
            log("[信任] 注入失败: %s" % e)
        system_prompt += radar_text()
        # 她自己刚动过电脑的记录（冲浪日志 + 求助现场）：不给她这段，
        # 被问「你用迅雷干嘛」时她只能嘴硬否认
        system_prompt += self_action_text()

        # 记忆自己管容量：没到上限就用全量，到 1M 的 80% 会强制压一遍
        # （记忆卡片.enforce_cap：最老的对话转记忆 + 记忆卡强制降一档）
        _hist = get_history(key)
        _cap_note = ""
        from core.framework.capability import 取能力
        _enforce = 取能力("记忆.enforce_cap")
        if _enforce:
            _hist, _cap_note = _enforce(_hist, event.get("user_id"))
        # enforce_cap 那条线是「别把上下文撑爆」（窗口 × 0.8 = 21.7 万字），
        # 不是「别把包做大」：主群涨到一千多条也碰不到它。这里再加一道独立的
        # 历史字数上限（context_history_chars，0/留空 = 不限），按最老的先丢。
        try:
            from core.framework.brain import 截历史上限 as _截历史
            _hist = _截历史(_hist, CFG.get("context_history_chars"))
        except Exception as e:                # noqa: BLE001
            log("[上下文] 截历史失败: %s" % e)
        if _cap_note:
            system_prompt += _cap_note
        try:                       # 她自己在别处（别的群/私聊）刚说过什么
            system_prompt += her_said_block(event.get("user_id"), mtype, target_id)
        except Exception as e:                # noqa: BLE001
            log("[跨频道] 注入失败: %s" % e)
        # 口径收尾再钉一遍：上面块多，模型容易把开头的「现在是X」和「只认已发生」忘掉
        system_prompt += (
            "\n\n【口径】现在是%s。时间和时段就按这行说，别自己推算；"
            "今天做过的事只认【你今天的日子】里标着「已经发生」的，"
            "清单外的（日记场景、后面的安排、路上见闻）一个字都不许说成今天刚做的。"
            % clock_note(_now))
        # 穿着与处境：原先塞在 draw_image 的 tools 描述里，工具清单就会随场景/换装
        # 每轮变，整段前缀缓存被击穿（实测命中率 0%）。挪到历史之后的动态段，
        # 模型照样看得到，生图执行时 media_process 还会再补 scene_now()，语义不丢。
        try:
            from core.framework.runtime_state import (look_text as _lk_now,
                                                      scene_now as _sc_now)
            _lk_s, _sc_s = str(_lk_now() or "").strip(), str(_sc_now() or "").strip()
            if _lk_s or _sc_s:
                system_prompt += (
                    "\n\n【她此刻的样子与处境】穿着与外形：%s｜此刻的处境"
                    "（画她自己时背景与这个一致）：%s"
                    % (_lk_s or "按人设卡片的外貌", _sc_s or "按对方说的场景"))
        except Exception as e:                # noqa: BLE001
            log("[前缀缓存] 注入样子/处境失败: %s" % e)
        # 他这句话里带梗才查词条让用户接得住：依赖本轮输入、每轮都可能变，
        # 放在动态段最末尾，别顶在前面把后面本可命中的块一起带变。
        if text:
            try:
                from core.framework.capability import 取能力
                _meme_prefetch = 取能力("梗.prefetch")
                if _meme_prefetch:
                    system_prompt += _meme_prefetch(text)
            except Exception as e:            # noqa: BLE001
                log("[梗百科] 预查失败: %s" % e)
        # 静态 system → 群近况冻结快照 → 历史 → 每轮都变的动态 system → 本轮 user。
        # 实测当前中转站的 Prompt Cache 挂在 system 消息上、按 64-token 块对齐：
        # 人设/规矩那条永不重截，长驻缓存；群近况冻结快照单独一条，每半小时或
        # 攒够新行才重建，重建只作废自己、不再连累人设那条。两条连续 system 各自
        # 独立命中（见 probe：两条 system 首条稳定命中 6144、次条改动不影响）。
        messages = [{"role": "system", "content": static_prompt}]
        if group_block:
            messages.append({"role": "system", "content": group_block})
        messages += _hist
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        try:
            _记前缀(key, messages)
        except Exception:                     # noqa: BLE001
            pass
        user_content = text
        if mtype == "group" and nickname:
            # 身份只认 QQ 号：昵称会重名、会改、也可能取不到，号码是唯一的
            _who = nickname or "群友"
            try:
                _qq = str(event.get("user_id") or "")
                if _qq:
                    _who = "QQ%s" % _qq
            except Exception:                 # noqa: BLE001
                pass
            user_content = ("%s说：%s" % (_who, text) if text
                            else "%s发了个视频" % _who if videos
                            else "%s发了张图" % _who)
        elif not text:
            if videos:
                user_content = "发了个视频 没说话"
            elif images:
                user_content = "发了张图 没说话"
            elif sticker_urls:
                user_content = "只发了个表情包 没说话"
            else:
                user_content = "发了条空消息"
        # 图不再整张塞进上下文（base64 一张两万多字）：先让看图模型说一句人话，
        # 只把这句话带进来，省几十倍上下文，也不用压缩原图
        descs = []
        if images:
            try:
                from core.framework.media_process import describe_images
                descs = describe_images(images)
            except Exception as e:                # noqa: BLE001
                log("[看图] 描述失败: %s" % e)
        if descs:
            user_content += ("（发来的图：%s）\n"
                             "看图别当图注：别复述画面上有什么、别用「他做了什么动作」这种看图说话的口气。"
                             "像真人刷到图一样反应——笑一声、损一句、吐槽、好奇、懒得理，都行；"
                             "图上的字别念出来当回复，除非他让你读。"
                             "他一次发好几张就别张张都点评，挑一张有意思的说就够了。") % "；".join(descs)
        if saved_stickers:
            user_content += ("（发来 %d 个表情包；表情包不是照片，"
                             "按它的情绪或梗回应就行，别当成图片去描述内容）"
                             % len(saved_stickers))
        if saved_files:
            # 路径和工具名只给她自己看：她上一版把这句里的"路径"照搬进台词，
            # 开口就是"这条路径里的内容跟刚才那份是同一本"，一股机房味。
            user_content += ("（他发来文件，就存在 %s。想看内容你就用 read_document 打开它。"
                             "「路径」「工具」「字数」这些词一个字都不许说出口，"
                             "只说内容本身，用聊天的口气）"
                             % "、".join(saved_files))
        elif _files:
            user_content += ("（他发来 %d 个文件，但我这边没下下来，让他重发一次）"
                             % len(_files))
        else:
            # 他 @ 你、或者私聊直接跟你说话 = 在指使你做事，那就别管他说的是
            # 哪个词：刚发来的文件直接把路径给上（2026-11-15 群里 @ 一句
            # "读一下这个文件"，她手里没路径，只能回"没收到文件"）。
            # 只有没 @ 的闲聊才按"这句是不是在说文件"筛一下。
            _at_her = (mtype != "group") or bool(mentioned_me(raw, self_id))
            _lf = recall_files(pre_key, event.get("user_id"),
                               "" if _at_her else text)
            if _lf:
                # 他说的是刚才那个文件，不是新话题：路径直接给他，别再去翻目录
                if _at_her:
                    user_content += ("（他让你弄的就是刚才发来的那个文件，就在本机 %s；"
                                     "直接 read_document 打开，别回「没收到文件」。"
                                     "「路径」「工具」这些词不能出现在你的话里）"
                                     % "、".join(_lf))
                else:
                    user_content += ("（他刚才发来文件 %s，还在本机；"
                                     "要看内容就 read_document 打开。"
                                     "别把「路径」「工具」这类词说出来）"
                                     % "、".join(_lf))
                log("[文件] 这句问的是刚才那个文件，把路径一起带上")
        if saved_images:
            user_content += "（看到了这张图）"
        if image_text:
            user_content += "（图上的字：%s）" % image_text
        if video_note:
            user_content += "（%s）" % video_note
        if voice_note:
            user_content += "（%s）" % voice_note
        if _bili_note:
            user_content += "（他发来的是 B 站视频链接，内容你已经看过了，见上面那一段）"
        elif _bili_link:
            user_content += "（他发来的是一个 B 站视频链接，你这会儿没点开）"
        # 普通网页链接：照官方 read_url 工具的做法，先把正文抓下来再让她说话
        if text and not _bili_link:
            _u = re.search(r"https?://\S+", text)
            if _u:
                try:
                    _page = web_fetch(_u.group(0), timeout=15)[:1200]
                except Exception:             # noqa: BLE001
                    _page = ""
                if _page:
                    user_content += ("（他发来的链接，你点开看过了，正文摘要：%s）"
                                     % _page.replace("\n", " "))
                    log("[抓取] 链接正文 %d 字已读入" % len(_page))
        # 问的是陌生的人名/作品/事件：先查好再让她开口，别张口就说没听过
        _look = ""
        if text and not images and (mtype == "private" or at_me):
            try:
                _look = auto_lookup(text)
            except Exception as e:            # noqa: BLE001
                log("[查询] 失败: %s" % e)
        if _look:
            user_content += ("（你刚查了一下：%s。就用这些说，别说「我没听过」；"
                             "查到的跟问的对不上就当没用）" % _look)
        if images and not descs and not image_text:
            if saved_images:              # 图下载成功了，只是没认出内容
                user_content += "（图看到了但说不上来是什么，别硬编）"
            else:
                user_content += "（图没加载出来 让对方重发一张）"
        messages.append({"role": "user", "content": user_content})
        try:
            from core.framework.runtime_state import 群友显示名 as _群友文
            _收到对象 = _会话文(key)
            _收到谁 = _群友文(gid if mtype == "group" else "", uid, nickname)
        except Exception:                        # noqa: BLE001
            _收到对象, _收到谁 = key, nickname
        log("收到 %s %s: %s%s" % (_收到对象, _收到谁, text,
                                 (" [看完 %d 张图]" % len(descs)) if descs else ""))
        # 只有明确要办事/带图时才走工具轮；纯闲聊走轻量轮
        # 不再靠关键词表决定"要不要给它工具"：工具一直给，调不调它自己判断
        try:
            from core.framework.capability import 取能力
            _rp = 取能力("记忆.record_prompt")
            if _rp:
                _rp(key, static_prompt + group_block + system_prompt, messages)
        except Exception:                     # noqa: BLE001
            pass
        # 日程说她在忙：群里也一句打发，跟私聊同一处口径
        # （以前忙只作用在"要不要接"这一步，一旦被点名就整段发挥，跟闲时一样）
        if (mtype == "group" and not interject
                and (_sit or {}).get("phase") == "busy"):
            from core.framework.runtime_state import busy_line as _busy
            from core.framework.runtime_state import busy_should_reply as _busy_ask
            if not _busy_ask("group", _sit, text):
                _conv_done()
                return                   # 忙着，这条先不理
            line = _busy(_sit, text, key)
            if line:
                push_turn(key, user_content, line)
                # 跟正常回复一样：只有冲她来的才 @ 人，顺手插一句不 @
                _at = event.get("user_id") if to_me else None
                from core.framework.runtime_state import reply_like_human as _rlh
                if _rlh(mtype, target_id, line, text, reply_to=quote_ref, at_qq=_at,
                        at_name=(nickname if _at else None)):
                    note_group_message(event.get("group_id"), "我", line)
                    LAST_GROUP_REPLY[_gid] = time.time()
                    LAST_REPLY_TARGET[_gid] = str(event.get("user_id"))
                    log("[节奏] 日程说她正忙，群里一句打发：%s" % line)
                _conv_done()
                return False
        # 先亮「正在输入…」再生：真人是打着字出来的，凭空弹一整段太像机器。
        # 私聊才有这个状态；群聊接口不收群号。
        _typing(mtype, target_id, True)
        use_agent = is_owner and cfg_get("动作路线.agent.enable")
        # 这轮要是只甩了个链接过来，内容已经在手里了：不给她工具，
        # 免得她再去 which/xdg-open/截图，折腾半天回一句「没搞定」。
        if _bili_note and not re.sub(r"https?://\S+", "",
                                      str(text or "")).strip(" ，。！？、~～.\n"):
            use_agent = False
        reply, need_confirm = (agent_turn(messages, key, mtype, target_id,
                                          event.get("user_id"), goal=text) if use_agent
                               else (light_turn(messages, event.get("user_id")), False))
        _被风控 = False
        try:                     # 接口风控原文/报错句不是她的话，当没答上来（重生成再走软话）
            from core.framework.brain import 是系统报错 as _是系统报错
            if _是系统报错(reply):
                log("[生成] 接口回的是风控/报错原文，不当她的话发：「%s」" % str(reply)[:80])
                reply = ""
                _被风控 = True
        except Exception as e:                # noqa: BLE001
            log("[生成] 风控原文检查跳过: %s" % e)
        # 模型把「不回的理由」当台词发出来（（没点我，刷过去就行。这类）：
        # 她本就决定不说话，静默收场，不重生成、不兜底软话、更别带着引用/@ 发出去。
        try:
            from core.framework.brain import 是内心旁白 as _是内心旁白
            if _是内心旁白(reply):
                log("[生成] 这是沉默旁白不是台词，静默收场：%s" % str(reply)[:80])
                for _fn in (
                    lambda: _typing(mtype, target_id, False),
                    _conv_done,
                ):
                    try:
                        _fn()
                    except Exception:            # noqa: BLE001
                        pass
                try:
                    from core.framework.runtime_state import 收工 as _收工
                    _收工(_ep_key, _ep_谁)
                except Exception:                # noqa: BLE001
                    pass
                return False
        except Exception as e:                    # noqa: BLE001
            log("[生成] 旁白检查跳过: %s" % e)
        if not str(reply or "").strip():
            # 空回复先别放弃：要一次极短的（思考模型偶尔把 token 全花在推理上）
            log("[生成] 没拿到正文，再要一次短的")
            try:
                from core.framework.capability import 取能力
                _compose = 取能力("情绪.compose", lambda *a, **k: '')
                # 被风控挡的那次别让她复述刚才的话（复述多半再被挡一次）
                _话 = ("刚才那句被接口挡了（不是你写的）。别复述上面的话，"
                       "用一句很短的话随口接他。" if _被风控 else
                       "刚才那句说空了。用一句话回他，short，"
                       "别提任何过程，直接说。")
                reply = _compose(_话, max_tokens=60, context=messages[1:])
                from core.framework.brain import 是系统报错 as _是系统报错2
                if _是系统报错2(reply):
                    log("[生成] 补的那句还是风控/报错原文：「%s」" % str(reply)[:80])
                    reply = ""
            except Exception as e:               # noqa: BLE001
                log("[生成] 补一句失败: %s" % e)
                reply = ""
        if not str(reply or "").strip():
            # 网关明确把模型禁用了（404 disabled / not available for this group）：
            # 这是持续故障，重试只会刷 404；再发「没听清/你重说一遍」会每来一条刷一句，
            # 既误导人（其实是他发的她压根没读到，不是没听清）又刷屏（2026-12-25 实锤 23 句）。
            # 这种确定性不可用就静默收场，等网关恢复后一次成功请求自动解除。
            try:
                from core.framework.brain import 网关禁用中 as _网关禁用中
                _网关挂了 = _网关禁用中()
            except Exception:                    # noqa: BLE001
                _网关挂了 = False
            if _网关挂了:
                log("[生成] 模型被网关禁用，这条静默收场（不刷兜底软话）")
                try:
                    _typing(mtype, target_id, False)
                except Exception:                    # noqa: BLE001
                    pass
                try:
                    _conv_done()
                except Exception:                    # noqa: BLE001
                    pass
                try:
                    from core.framework.runtime_state import 收工 as _收工
                    _收工(_ep_key, _ep_谁)
                except Exception:                    # noqa: BLE001
                    pass
                return False
            # 还是空的：**也得说一句**。静默不回 = 他以为她压根不理人
            # （2026-12-01 私聊就是这么丢的：502 重试完还是空，整条咽回去）。
            # 这句是硬编的、不走模型 —— 接口挂了也得有回应。
            # 2026-12-18：不再死念同一句（「我刚卡了一下」念了 41 遍），池子轮换。
            reply = 兜底软话()
            log("[生成] 两次都没拿到正文，发一句兜底软话收场（不静默）：%s" % reply)
        if not need_confirm:
            try:                 # 她有时候把「[图片]」当话写：那不是话，也发不出图
                from channels.message_channel import strip_placeholders as _sp
                _clean, _ph = _sp(reply)
                if _ph and not _clean.strip():
                    log("[生成] 她只写了占位符（%s），重生成一次" % "、".join(_ph))
                    messages.append({"role": "system", "content":
                                     "（你刚才那条只写了「%s」这种占位符——那不是话，也发不出图。"
                                     "要发图只能调 draw_image；不发图就用嘴说一句话。）"
                                     % "、".join(_ph)})
                    _re, _ = (agent_turn(messages, key, mtype, target_id,
                                         event.get("user_id")) if use_agent
                              else (light_turn(messages, event.get("user_id")), False))
                    if str(_re or "").strip() and _sp(_re)[0].strip():
                        reply = _re
            except Exception as e:            # noqa: BLE001
                log("[生成] 占位符检查跳过: %s" % e)
            reply = tidy_text(reply)
            # 长度收口：句数与总字数上限见 通道.消息通道.trim_human。
            # 提示词约束不稳定，出口另行保证。
            # 长度按他这条说了多少来定档（不是死数），再乘上此刻的情绪：
            # 累、闷的时候话自然短，开心、好奇的时候愿意多说两句
            # 主回复也得记进 said_recent —— compose()（指令/兜底/日程）靠它避开重复，
            # 以前只有 compose 记、主回复不记，两边各说各的。
            try:
                from core.framework.runtime_state import GLOBAL as _G
                if reply:
                    _行 = str(reply).split("\n")[0][:60]
                    _旧 = [str(x) for x in (_G.get("said_recent") or [])]
                    if _行 and _行 not in _旧:
                        _旧.append(_行)
                        _G["said_recent"] = _旧[-200:]   # 留最近 200 句，别无限长
                        try:
                            from core.framework.runtime_state import _global_save
                            _global_save()
                        except Exception:            # noqa: BLE001
                            pass
            except Exception as e:            # noqa: BLE001
                log("[自检] 跳过: %s" % e)
            reply = trim_human(reply, budget=长度预算(text, k=说话系数()))
            try:
                from core.framework.runtime_state import scrub_qq as _scrub
                reply = _scrub(reply)          # 发出去的话里不留 QQ 号
            except Exception:                 # noqa: BLE001
                pass
            push_turn(key, user_content, reply)
            try:              # 「花一句答应，说了没做都算数」：她自己松口的话也记账
                from core.framework.capability import 取能力
                _pscan2 = 取能力("生活.pledge_scan", lambda *a, **k: None)
                _pscan2(reply, "mine")
            except Exception:                 # noqa: BLE001
                pass
            # 上下文不再"把丢掉的对话转成记忆"：记忆本来就由记忆卡在管
            # （日常 add_memory + 记忆卡片按期老化），上下文只是这一次能发多少。
            hist_now = get_history(key)
            # 历史不再有轮数上限，所以按「又攒了多少条」来触发写日记
            every = max(10, int(cfg_get("记忆学习.diary.every_messages")))
            seen = DIARY_SEEN.get(key, 0)
            if len(hist_now) - seen >= every:
                DIARY_SEEN[key] = len(hist_now)
                maybe_write_diary(key, event.get("user_id"), hist_now, "full")
    except Exception as e:                     # noqa: BLE001
        # 出错也要说清楚，别让「正在回」卡死后面的消息
        log("[错误] 这条消息没处理成：%s: %s" % (type(e).__name__, e))
        import traceback as _tb
        log("处理消息出错:\n" + _tb.format_exc())
        try:
            _typing(mtype, target_id, False)
        except Exception:                      # noqa: BLE001
            pass
        # LLM 阶段炸了也得放会话锁、清「正在回」—— 原来只有发送段的 finally
        # 才调 _conv_done，走到这儿锁就永远攥着，后面的消息排队 3 分钟全放弃。
        try:
            _conv_done()
        except Exception:                      # noqa: BLE001
            pass
        try:
            from core.framework.runtime_state import 收工 as _收工
            _收工(_ep_key, _ep_谁)
        except Exception:                      # noqa: BLE001
            pass
        return False
    finally:
        sem.release()

    try:
        # 对方在等回复时又发了新消息 → 这条旧回复直接丢掉
        if send_epoch(str(event.get("group_id") if mtype == "group"
                          else event.get("user_id"))) != my_epoch:
            log("[打断] %s 又说话了，丢掉这条旧回复：%s" % (_会话文(key), reply.replace("\n", " ")))
            _typing(mtype, target_id, False)
            return False

        # 别秒回：先「打字」一会儿再发；放在释放并发槽之后，免得占着名额
        human_pause(reply, text)
        # 语音、表情都由模型判断；没换成语音就发文字
        sent_voice = False
        if not need_confirm:
            sent_voice = maybe_send_voice(mtype, target_id, reply)
        if not sent_voice:
            at_qq = None
            # 只有「这条确实是冲她来的」（@ 她 / 引用她 / 接她的话）才 @ 回对方。
            # 顺着群里的话题插一句的时候不 @：18:20 那次就是这样——她接的是两分钟前
            # 另一个人的话，却 @ 了刚 @ 别人的那位，群里看着就是「认错人」。
            if mtype == "group" and to_me:
                at_qq = event.get("user_id")
            if send_text(mtype, target_id, reply, reply_to=quote_ref, at_qq=at_qq,
                         at_name=(nickname if at_qq else None)) and mtype == "group":
                gid_done = str(event.get("group_id"))
                note_group_message(event.get("group_id"), "我", reply)
                LAST_GROUP_REPLY[gid_done] = time.time()
                LAST_REPLY_TARGET[gid_done] = str(event.get("user_id"))
            if not need_confirm:
                time.sleep(random.uniform(0.4, 1.0))
                try:
                    from core.framework.runtime_state import 平台 as _表情平台
                    _表情平 = _表情平台()
                except Exception:                    # noqa: BLE001
                    _表情平 = ""
                maybe_send_sticker(mtype, target_id, reply, 平台名=_表情平)
        if cfg_get("记忆学习.learning.record_own") and not need_confirm:
            # 配对学习：她这句是接哪条话的，跟回复一起落样，让总结看得出她怎么接话
            record_sample("own", reply,
                          extra="回的是：%s：%s" % (nickname or "对方", text or ""))
        if mtype == "group":
            LAST_GROUP_REPLY[str(event.get("group_id"))] = time.time()
            if not need_confirm:
                maybe_random_poke(event.get("group_id"), event.get("user_id"))
        log("回复 %s: %s" % (_会话文(key), reply.replace("\n", " ")))
        return False
    except Exception as e:                     # noqa: BLE001
        log("[错误] 发送这条回复失败：%s: %s" % (type(e).__name__, e))
        return False
    finally:
        # 不管说没说成、发没发出去：正在输入熄掉、会话锁放开、「正在回」清掉。
        # 这三样留在身上就是「上一条还没处理完」「不打断她正在回」永远挡着后面的消息。
        try:
            _typing(mtype, target_id, False)   # 说完了，别再亮着"正在输入"
        except Exception:                      # noqa: BLE001
            pass
        _conv_done()                           # 这一条彻底说完，才放开这个会话
        from core.framework.runtime_state import 收工 as _收工
        _收工(_ep_key, _ep_谁)                 # 「正在回」也得清，不然下一条被锁死
