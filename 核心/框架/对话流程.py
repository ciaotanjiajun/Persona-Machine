#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对话流程 —— 把 对话大脑.handle_message 的巨型流程，拆成一组「阶段方法」。

每个方法 = 管线一个阶段的 `跑(消息上下文)`，方法体**照抄 handle_message 原文**，
只把局部变量改成读写 消息上下文（ctx）。逻辑零改动，结构重组。

这一步（第 1 批）先搬「事件类型分流」段（notice/request/message_sent/自说归档），
建立搬运模式。后续批次照此把 handle_message 余下各段搬进来，搬一段真机测一段。

阶段方法命名：`阶段_<名>(ctx)`，返回 True=继续、False=已处理/截断。
"""
from __future__ import annotations

from .消息上下文 import 消息上下文

# 从 对话大脑 复用的工具（延迟导入，避免循环依赖）
def _脑():
    from . import 对话大脑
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
                from 核心.框架.插件加载器 import 取加载器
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
            log("[事件] notice %s/%s user=%s target=%s group=%s" % (
                event.get("notice_type"), event.get("sub_type"),
                event.get("user_id"), event.get("target_id"), event.get("group_id")))
            if event.get("sub_type") == "poke":
                脑.handle_poke(event)
                return False
            if event.get("notice_type") in ("group_recall", "friend_recall"):
                脑.handle_recall(event)
                return False
        if event.get("post_type") == "request":
            try:
                from 核心.框架.能力 import 取能力
                _hr = 取能力("好友.handle_request")
                if _hr:
                    _hr(event)
            except Exception as e:                    # noqa: BLE001
                log("[好友] 处理申请出错: %s" % e)
            return False
        # 她自己发的消息（协议端开了 reportSelfMessage 会上报成 message_sent）：
        if event.get("post_type") == "message_sent":
            try:
                from 通道.消息通道 import 自己发过的 as _已记过
                from 核心.框架.聊天档案 import record as _record
                _t = segments_text(event.get("message"))
                _is_group = event.get("message_type") == "group"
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
                from 通道.消息通道 import 自己发过的 as _已记过
                from 核心.框架.聊天档案 import record as _record
                _t = segments_text(event.get("message"))
                if _t:
                    _is_group = event.get("message_type") == "group"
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
     group_allowed, member_blocked, is_admin, _is_owner_command,
     _strip_my_mentions, bump_epoch, send_epoch, touch_private, touch_group,
     jealous_message, note_group_message, save_incoming_files,
     save_incoming_images, save_incoming_records, save_incoming_videos,
     REPEAT_ECHO, LAST_GROUP_REPLY, LAST_MEDIA, LAST_FILES,
     LAST_REPLY_TARGET, _GLOBAL) = (
        脑.collect_images, 脑.collect_sticker_urls, 脑.collect_videos,
        脑.collect_files, 脑.collect_records, 脑.forward_text, 脑._ocr_images,
        脑._real_words, 脑._media_arrive, 脑._media_fill,
        脑.media_gate_take, 脑.collect_stickers, 脑.group_allowed,
        脑.member_blocked, 脑.is_admin, 脑._is_owner_command,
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
        from 核心.框架.能力 import 取能力
        _ifn = 取能力("好友.is_friend_note")
        if mtype == "private" and _ifn and _ifn(text):
            log("[好友] 这是加好友的系统提示，不当聊天内容：%s" % text)
            if "请求添加你为好友" in text:
                from 核心.框架.运行状态 import reply_like_human as _rlh0, cfg_get
                _rlh0("private", str(event.get("user_id")),
                      "加就加，别拿验证消息当开场白。", text)
            return False
    except Exception as e:                        # noqa: BLE001
        log("[好友] 系统提示判定失败: %s" % e)
    nickname = ((event.get("sender") or {}).get("card")
                or (event.get("sender") or {}).get("nickname") or "")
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
        _arch_ok = True
        if mtype == "group":
            _arch_ok = (cfg_get("群聊.enable")
                        and group_allowed(event.get("group_id"))
                        and not member_blocked(event.get("user_id")))
        if _arch_ok:
            from 核心.框架.聊天档案 import record as _archive
            _arch_text = text or ("[图片×%d]" % len(images) if images
                                  else ("[视频]" if videos else ""))
            # 她正忙/正睡的时候进来的消息，先记成「没看手机」
            try:
                from 核心.框架.能力 import 取能力
                _sit_fn = 取能力("情绪.situation", lambda: {})
                _away = _sit_fn().get("phase") in ("busy", "sleep")
            except Exception:                 # noqa: BLE001
                _away = False
            # 指令（"上下文""菜单"这类）和纯系统提示不算"他说的话"：
            # 照旧进档留证，但打上 sys，派生会话历史时跳过——
            # 不然她下一轮会以为"上下文"是他发来的一句话（真发生过）。
            _sys = bool(_is_owner_command(_strip_my_mentions(_arch_text, self_id),
                                          is_admin(event.get("user_id"))))
            _archive(mtype, nickname or str(event.get("user_id")), _arch_text,
                     me=False, sys=_sys,
                     chat=str(event.get("group_id") if mtype == "group"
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
    from 核心.框架.运行状态 import 谁在回 as _谁在回
    _owner = _谁在回(_ep_key)
    if _has_words:
        if mtype != "group" or not _owner or _owner == _uid_now:
            my_epoch = bump_epoch(_ep_key, _uid_now)   # 认领：这条回复正替谁说
        else:
            my_epoch = send_epoch(_ep_key)
            log("[打断] 别人（%s）说话，不打断她正在回 %s" % (_uid_now, _owner))
    else:
        # 表情/图片不算「又说话了」，也不认领 —— 它不该把 owner 卡在上一个人身上
        my_epoch = send_epoch(_ep_key)

    # ---- 跨频道感知：先记账，再做任何"要不要回"的判断 ----
    if is_admin(event.get("user_id")):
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
                    from 核心.框架.运行状态 import reply_like_human as _rlh1
                    if _rlh1("group", _gid_j, jealous, text,
                             at_qq=event.get("user_id")):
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
            from 核心.框架.媒体处理 import describe_video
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
            from 核心.框架.媒体处理 import describe_voice
            voice_note = describe_voice(saved_records)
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
    saved_videos = ctx.videos
    _prev_speaker = ctx._prev_speaker
    nickname = ctx.nickname
    pre_key = "%s:%s" % (mtype, gid or ctx.uid)
    is_admin = 脑.is_admin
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
    from 核心.框架.能力 import 取能力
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
        note_group_message(gid, nickname, _rec, event.get("user_id"))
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
                                    is_admin(event.get("user_id")))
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

            def _raw_有艾特_1(r):
                s = str(r or "")
                if "@" in s or "CQ:at" in s:
                    return True
                if isinstance(r, list):
                    return any(isinstance(x, dict) and x.get("type") == "at"
                               for x in r)
                return False
            _irt_hint = ""
            if _raw_有艾特_1(raw) and not at_me:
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
            from 核心.框架.运行状态 import 过闸 as _过闸_点名
            _闸_点名 = _过闸_点名(_点名类)
            if _闸_点名 is False:
                log("[节奏] 群里点名这档是「预设概率」，这条没轮到，不回")
                return False
            if _闸_点名 is None and not _is_cmd:
                from 核心.框架.运行状态 import should_interject as _si_点名
                _hint_点名 = ""
                if quote_me:
                    _hint_点名 = ("这条引用了你刚说的一句话（顺手引一下而已，"
                                 "不一定是在问你）。他要是在聊自己的事，就不用接。\n")
                if not at_me:
                    _hint_点名 += ("这条不是 @ 你、也不是引用你的话——"
                                  "是判出来说像在接你的话题。再看一眼：真在问你吗？\n")
                if not _si_点名(gid, nickname, text, at_follow=at_follow,
                                quote_hint=quote_me, addressed=True,
                                hint=_hint_点名, 过闸落=False):
                    log("[节奏] 群里点名这档是「模型判断」，读空气说这条不接")
                    return False
            if _ph == "sleep" and not _is_cmd:
                try:
                    from 核心.框架.能力 import 取能力
                    _pend_at = 取能力("生活.pending_add", lambda *a, **k: None)
                    _pend_at(gid, nickname, text, event.get("message_id"),
                             event.get("user_id"), why="睡觉")
                    log("[待回复] 睡着时被点名，记一笔，醒了再回：%s" % (text or "")[:24])
                except Exception as e:            # noqa: BLE001
                    log("[待回复] 记账失败: %s" % e)
                return False
            _bare_at = (not _strip_my_mentions(text, self_id)
                        and not images and not videos and not sticker_urls)
            if _bare_at:
                from 核心.框架.运行状态 import group_at_too_frequent as _at_gap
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
            log("被 @ 了（群 %s）" % gid)
        elif cfg_get("群聊.at_only"):
            if not _is_owner_command(_strip_my_mentions(text, self_id),
                                     is_admin(event.get("user_id"))):
                return False
        else:
            if not text and not images and not videos and not sticker_urls:
                return False
            if not (text or "").strip():
                return False
            if _is_cmd:
                log("[指令] 主人发的指令，跳过读空气")
                _cmd_now = (_strip_my_mentions(text, self_id).strip()
                            if mtype == "group" else str(text or "").strip())
                if _cmd_now in ("帮助", "菜单", "指令"):
                    _tid = (event.get("group_id") if mtype == "group"
                            else event.get("user_id"))
                    try:
                        from 核心.框架.指令解析 import menu_text
                        if is_admin(event.get("user_id")):
                            send_notice(mtype, _tid, menu_text())
                        else:
                            send_notice(mtype, _tid, "🎀 我只听主人的，指令表不外借。")
                    except Exception as e:            # noqa: BLE001
                        log("[指令] 菜单渲染失败: %s" % e)
                    return False
            if quote_me:
                log("[引用] 有人引用了她的话，交给读空气判断")
            addressed = bool(is_admin(event.get("user_id")))
            _hint = ""
            _words = re.sub(r"\[(图片|表情包|视频|语音|@)\]", "",
                            _strip_my_mentions(text, self_id)).strip()
            if addressed and images and not _words:
                _hint = ("\n又及：这张图是管理员本人单独发来的，没说别的——"
                         "她就是在拿图跟你搭话，这种一般要接一句。\n")
            if addressed:
                _hint += ("\n又及：这条是老主顾本人说的。是不是在跟你说话、"
                          "这会儿要不要应，你自己掂量。\n")
            if re.search(r"(死了|不理我|在吗|怎么不说话|为什么不接|说话啊|还活着|装死)",
                         str(text or "")):
                _hint += ("\n又及：这句是在催你回话（等你应一声），别装死——"
                          "回一句短的就行，不用解释。\n")

            def _raw_有艾特(r):
                s = str(r or "")
                if "@" in s:
                    return True
                if "CQ:at" in s:
                    return True
                if isinstance(r, list):
                    return any(isinstance(x, dict) and x.get("type") == "at"
                               for x in r)
                return False
            if not at_me and not quote_me and _raw_有艾特(raw):
                _hint += ("\n又及：这条 @ 的是别人，不是叫你——别当成在跟你说话；"
                          "真想插一句也行，但那不是回他。\n")
            _want = _is_cmd
            if not _want:
                # 明确指令（插件 @on_command 注册的，如 帮助/状态）无条件触发，
                # 不走读空气——用户点名要看菜单，不该被"这会儿别插话"拦掉。
                try:
                    from 核心.框架.插件加载器 import 取加载器 as _取
                    _指令名 = (_strip_my_mentions(text, self_id).strip()
                               if mtype == "group" else str(text or "").strip())
                    if _指令名 and any(_指令名 in 钩.get("command", {})
                                       for 钩 in (x["钩子"] for x in _取().实例们)):
                        _want = True
                        log("[指令] %r 是注册的插件指令，跳过读空气直接执行" % _指令名)
                except Exception:                     # noqa: BLE001
                    pass
            if not _want:
                _want = should_interject(
                    gid, nickname, text, at_follow=at_follow,
                    quote_hint=quote_me, addressed=False, hint=_hint)
            if not _want:
                SKIP_STAT["n"] += 1
                if SKIP_STAT["n"] % 20 == 0:
                    log("读空气判定不接，已跳过 %d 条群消息" % SKIP_STAT["n"])
                return False
            if _busy_now:
                from 核心.框架.能力 import 取能力
                WEIGHT_AT = 取能力("生活.WEIGHT_AT", 3.0)
                WEIGHT_QUOTE = 取能力("生活.WEIGHT_QUOTE", 2.0)
                _pend_add = 取能力("生活.pending_add", lambda *a, **k: None)
                _pressure = 取能力("生活.pressure_check", lambda *a, **k: True)
                _urgent = WEIGHT_AT if at_me else (WEIGHT_QUOTE if quote_me else 0)
                _why = ("睡觉" if _ph == "sleep"
                        else ("忙着" if _ph == "busy" else "洗漱准备睡"))
                if _ph == "sleep":
                    _pend_add(gid, nickname, text, event.get("message_id"),
                              event.get("user_id"), why=_why)
                    log("[待回复] 读空气判了该接，先记下，睡醒再回：%s" % (text or "")[:24])
                    return False
                if _urgent:
                    if not _pressure(_urgent):
                        _pend_add(gid, nickname, text, event.get("message_id"),
                                  event.get("user_id"), why=_why)
                        log("[待回复] 被点名，她在%s，等闲了再回" % _why)
                        return False
                    log("[紧急] 点名攒够了，现在就接")
            interject = True
    elif mtype == "private":
        uid = event.get("user_id")
        try:
            from 核心.框架.能力 import 取能力
            _feel = 取能力("情绪.feel", lambda *a, **k: None)
            _feel("开心", 6, "他来了")
            _feel("闷", -40, "他来了")
        except Exception:        # noqa: BLE001
            pass
        if str(uid) in [str(x) for x in CFG.get("owners")] and HELP_STATE.get("suspended"):
            HELP_STATE.update(suspended=False, ts=time.time())
            log("[求助] 主人回话了，解除挂起，继续")
        if not private_allowed(uid):
            log("私聊不在允许名单，忽略 %s" % uid)
            return False
        _ph_priv = ""
        try:
            from 核心.框架.能力 import 取能力
            _sit_p = 取能力("情绪.situation", lambda: {})
            _ph_priv = str(_sit_p().get("phase") or "")
        except Exception:        # noqa: BLE001
            _ph_priv = ""
        _is_cmd_priv = _is_owner_command(str(text or ""), is_admin(uid))
        if _ph_priv == "sleep" and not _is_cmd_priv:
            try:
                from 核心.框架.能力 import 取能力
                _pend_pv = 取能力("生活.pending_add", lambda *a, **k: None)
                _pend_pv(str(uid), nickname or str(uid), text,
                         event.get("message_id"), str(uid or ""),
                         why="睡觉", kind="private")
                log("[待回复] 睡着时来私信，记一笔，醒了再回：%s" % (text or "")[:24])
            except Exception as e:   # noqa: BLE001
                log("[待回复] 记账失败: %s" % e)
            return False
        try:
            from 核心.框架.运行状态 import clear_jealous_asked as _clear_ja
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
    is_admin = 脑.is_admin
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
    import threading
    import subprocess
    # 对话大脑的指令功能函数（动态取，避免逐个 import）
    (status_text, set_signature, post_qzone, delete_qzone, maybe_write_diary,
     get_history, reset_history, add_lesson, drop_lesson, load_lessons,
     add_memory, MEMORY, DIARY, forget_memory, record_expectation,
     schedule_text, parse_when, add_reminder, deepseek_balance) = (
        脑.status_text, 脑.set_signature, 脑.post_qzone, 脑.delete_qzone,
        脑.maybe_write_diary, 脑.get_history, 脑.reset_history, 脑.add_lesson,
        脑.drop_lesson, 脑.load_lessons, 脑.add_memory, 脑.MEMORY, 脑.DIARY,
        脑.forget_memory, 脑.record_expectation, 脑.schedule_text,
        脑.parse_when, 脑.add_reminder, 脑.deepseek_balance)
    # menu_text / _title 在段内延迟 import（核心.框架.指令解析），不在这解包

    prefix = CFG.get("trigger_prefix")
    if prefix and text.startswith(prefix):
        text = text[len(prefix):].strip()
    elif prefix:
        return False
    if not text and not images and not videos and not sticker_urls:
        return False

    key = "%s:%s" % (mtype, event.get("group_id") if mtype == "group" else event.get("user_id"))
    is_owner = is_admin(event.get("user_id"))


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
        from 核心.框架.能力 import 取能力
        _pchk = 取能力("生活.pledge_check", lambda: None)
        _pscan = 取能力("生活.pledge_scan", lambda *a, **k: None)
        _pchk()
        if text:
            _pscan(text, "his")
            from 核心.框架.能力 import 取能力
            _pdone = 取能力("生活.pledge_done", lambda *a, **k: None)
            if any(w in text for w in ("好了", "弄完了", "做好了", "给你了",
                                       "办了", "发了", "搞定了")):
                if _pdone("his", text):     # 他答应的事真做了：信任回一点
                    from 核心.框架.能力 import 取能力
                    _tc = 取能力("情绪.trust_change", lambda *a, **k: None)
                    _tc(6, "他答应了的事做到了")
    except Exception as e:                    # noqa: BLE001
        log("[承诺] 结算失败: %s" % e)

    if is_owner and mtype == "private":
        # 主人回「同意」「拒绝」：先兑现挂着的那条群请求，别当普通聊天
        try:
            from 核心.框架.能力 import 取能力
            _answer_req = 取能力("好友.answer_group_request")
            if _answer_req and _answer_req(cmd, target_id):
                return False
        except Exception as e:                    # noqa: BLE001
            log("[好友] 处理群请求确认失败: %s" % e)

    if is_owner:
        handled, out = handle_shell(cmd, key, mtype, target_id)
        if handled:
            # 指令回执/命令输出是内容，不是口气：整条原样发，不拆条也不截
            send_text(mtype, target_id, out, reply_to=quote_id, split=False)
            return False

    try:
        from 核心.框架.指令解析 import title as _title
    except Exception:                             # noqa: BLE001
        def _title(e, n, x=""):
            return ("%s %s%s" % (e, n, (" · " + x) if x else "")) + "\n" + "─" * 20

    # ---- 插件指令钩子：先让 @on_command 插件接，谁返回 dict 谁短路 ----
    try:
        from 核心.框架.插件加载器 import 取加载器
        _插件回 = 取加载器().调指令(cmd, ctx)
        if isinstance(_插件回, dict):
            return False      # 插件已处理（或已发通知），不再走下面的原指令分支
    except Exception as e:                        # noqa: BLE001
        log("[插件] 指令钩子调度出错: %s" % e)

    if cmd in ("更新梗库", "更新梗词典"):
        if not is_owner:
            send_notice(mtype, target_id, "🔒 这个只有主人能开。")
            return False
        send_notice(mtype, target_id, "📚 去拉新词库了，十几兆，稍等。")

        def _upd():
            try:
                from 核心.框架.能力 import 取能力
                _udb = 取能力("梗.update_db")
                if not _udb:
                    send_text("private", str((CFG.get("owners") or [""])[0]),
                              "📚 梗词典插件没装。")
                    return
                ok, msg = _udb()
                send_text("private", str((CFG.get("owners") or [""])[0]),
                          ("📚 " if ok else "📚 没成：") + msg)
            except Exception as e:            # noqa: BLE001
                log("[梗百科] 更新失败: %s" % e)
                send_text("private", str((CFG.get("owners") or [""])[0]),
                          "📚 更新出错了：%s" % e)

        threading.Thread(target=_upd, daemon=True, name="meme-update").start()
        return False

    if cmd in ("她的私梗", "私梗"):
        try:
            from 核心.框架.能力 import 取能力
            _or = 取能力("梗.own_report")
            send_notice(mtype, target_id, _or() if _or else "私梗插件没装。")
        except Exception as e:                # noqa: BLE001
            log("[梗百科] 私梗清单失败: %s" % e)
            send_notice(mtype, target_id, "📚 私梗读不出来：%s" % e)
        return False

    if cmd in ("帮助", "菜单", "指令"):
        try:
            from 核心.框架.指令解析 import menu_text
            if is_owner:
                send_notice(mtype, target_id, menu_text())
            else:
                send_notice(mtype, target_id, "🎀 我只听主人的，指令表不外借。")
        except Exception as e:                        # noqa: BLE001
            log("[指令] 菜单渲染失败: %s" % e)
        return False

    if cmd in ("状态",):
        # 状态类指令：只有主人能看到输出，其他人不回
        if is_owner:
            send_notice(mtype, target_id,
                      _voice("主人想看你的运行状态，数字附在后面。"
                             "用一句话起个头。",
                             _title("📊", "状态",
                                    time.strftime("%m-%d %H:%M")) + "\n" + status_text()))
        else:
            log("[权限] 非主人 %s 发了状态指令，已忽略" % event.get("user_id"))
        return False

    if is_owner:
        for prefix in ("改签名", "签名"):
            if cmd.startswith(prefix):
                value = cmd[len(prefix):].strip(" :：")
                if not value:
                    send_notice(mtype, target_id,
                              _voice("主人让你改签名，但没说要改成什么。"
                                     "用一句话让他说清楚。"))
                    return False
                ok, info = set_signature(value)
                if ok:
                    out = _voice("主人让你把签名改成「%s」，你改好了。"
                                 "用一句话应一声。" % info)
                else:
                    out = _voice("主人让你改签名，但没改成，原因是「%s」。"
                                 "用一句话告诉他。" % info)
                send_notice(mtype, target_id, out)
                return False

        for prefix in ("发说说", "说说"):
            if cmd.startswith(prefix):
                value = cmd[len(prefix):].strip(" :：")
                if not value:
                    send_notice(mtype, target_id,
                              _voice("主人让你发说说，但没说要写什么。"
                                     "用一句话让他说清楚。"))
                    return False
                ok, info = post_qzone(value, routine=True)  # 老主顾当场让发的
                if ok:
                    out = _voice("主人让你发一条说说，已经发出去了。"
                                 "用一句话应一声，别提编号。",
                                 "tid=%s" % info)
                else:
                    out = _voice("主人让你发说说，但没发成，原因是「%s」。"
                                 "用一句话告诉他。" % info)
                send_notice(mtype, target_id, out)
                return False

        for prefix in ("删说说",):
            if cmd.startswith(prefix):
                tid = text[len(prefix):].strip(" :：")
                ok, info = delete_qzone(tid)
                if ok:
                    out = _voice("主人让你删一条说说，删掉了。"
                                 "用一句话应一声，别提编号。",
                                 "tid=%s" % info)
                else:
                    out = _voice("主人让你删说说，但没删成，原因是「%s」。"
                                 "用一句话告诉他。" % info)
                send_notice(mtype, target_id, out)
                return False

    if cmd in ("上下文", "上下文用量", "用量"):
        if is_owner:
            try:
                from 核心.框架.能力 import 取能力
                _cu = 取能力("记忆.context_usage")
                u = _cu() if _cu else {}
                window = u.get("模型上限") or 0
                used = u.get("总字数") or 0
                warn = u.get("压缩阈值", 0.8)
                pct = ("%.2f" % (used * 100.0 / window)).rstrip("0").rstrip(".") if window else "0"
                send_notice(mtype, target_id,
                          _title("📈", "上下文用量") + "\n"
                          + "已用 %s 字 ≈ %s token，占上限 %s 的 %s%%\n"
                          "到 %s 也就是八成时开始自动压缩"
                          % ("{:,}".format(used), "{:,}".format(used),
                             "{:,}".format(window), pct,
                             "{:,}".format(int(window * warn))))
            except Exception as e:                        # noqa: BLE001
                log("[上下文] 查询失败: %s" % e)
        return False
    if cmd in ("重置对话", "清空对话"):
        maybe_write_diary(key, event.get("user_id"),
                          list(get_history(key)), "reset", force=True)
        reset_history(key)
        if is_owner:
            instr = ("主人让你把这段对话的记忆清空，你照做了，还有点嫌他费你脑子。"
                     "用一句话傲娇地应一声，让他重新说。")
        else:
            instr = "老主顾让你把这段对话的记忆清空，你照做了。用一句话说句重新开始。"
        send_notice(mtype, target_id, _voice(instr))
        return False

    uid = str(event.get("user_id") or "")
    for prefix in ("教 ", "教："):
        if cmd.startswith(prefix):
            body = text[len(prefix):].strip(" :：，,")
            n, dup = add_lesson(body)
            if dup:
                instr = ("老主顾又教了你一条你早就会的经验。用一句话应一声，"
                         "别显得不耐烦也别啰嗦。")
            elif n:
                instr = ("你把这条收进了自己的经验里，现在攒着第 %d 条；"
                         "它跟别的经验一样，以后能不能站住，看它被印证还是被推翻。"
                         "用一句话应一声。" % n)
            else:
                instr = "老主顾想塞给你一条经验，但没塞成（太空或没内容）。用一句话说清没成。"
            send_notice(mtype, target_id, _voice(instr))
            return False

    for prefix in ("示范 ", "示范："):
        if cmd.startswith(prefix):
            body = text[len(prefix):].strip(" :：，,")
            ok = record_expectation(body, "来自 %s" % uid)
            instr = ("你收下了一个例子，攒进样本里，下次总结时跟别人的话一起看，"
                     "不是什么标准答案。用一句话应一声。" if ok else
                     "老主顾发了 /示范 但没说清要示范什么。用一句话让他说明白。")
            send_notice(mtype, target_id, _voice(instr))
            return False

    if text.strip() in ("/示范", "#示范", "／示范"):
        send_notice(mtype, target_id,
                  _voice("老主顾只敲了 /示范 三个字、没带内容，你不知道他要示范什么。"
                         "用一句话告诉他后面要跟一句话。"))
        return False

    if text.strip() in ("/教", "#教", "／教"):
        lessons = load_lessons()
        if not lessons:
            send_notice(mtype, target_id,
                      _voice("老主顾想看你还学了什么，可你现在一条经验都没有。"
                             "用一句话应一声。"))
            return False
        lines = ["%d. %s" % (i + 1, x) for i, x in enumerate(lessons)]
        # 经验不再设条数上限，清单会很长：分条发，别截断也别撑爆一条消息
        head = _voice("老主顾想看你现在攒下的经验，一共 %d 条，清单附在后面。"
                      "用一句话起个头。" % len(lessons))
        send_notice(mtype, target_id, head)
        _buf = ""
        for ln in lines:
            if len(_buf) + len(ln) + 1 > 1200:
                send_notice(mtype, target_id, _buf)
                _buf = ""
            _buf += ln + "\n"
        if _buf.strip():
            send_notice(mtype, target_id, _buf)
        return False

    for prefix in ("忘教 ", "忘教："):
        if cmd.startswith(prefix):
            arg = text[len(prefix):].strip()
            if not arg.isdigit():
                send_notice(mtype, target_id,
                          _voice("老主顾想删一条经验，但没给序号。"
                                 "用一句话让他报个数。"))
                return False
            item = drop_lesson(int(arg))
            if item:
                instr = ("你按老主顾给的序号删掉了一条经验，删掉的是「%s」。"
                         "用一句话应一声。" % item)
            else:
                instr = ("老主顾想删的经验没有第 %s 条。用一句话告诉他。"
                         % arg)
            send_notice(mtype, target_id, _voice(instr))
            return False

    for prefix in ("记住",):
        if cmd.startswith(prefix):
            fact = text[len(prefix):].strip(" :：，,")
            if not fact:
                send_notice(mtype, target_id,
                          _voice("老主顾让你记一件事，但没说要记什么。"
                                 "用一句话让他说明白。"))
                return False
            n = add_memory(uid, fact)
            if n > 0:
                log("[记忆] %s -> %s" % (uid, fact))
                instr = ("你把老主顾说的事记下来了，这是他这边第 %d 条。"
                         "用一句话应一声。" % n)
            elif n == -1:
                instr = "老主顾让你记的这条你已经记过了。用一句话告诉他重复了。"
            else:
                instr = "老主顾让你记的事没记成。用一句话应一声。"
            send_notice(mtype, target_id, _voice(instr))
            return False

    if cmd in ("记忆",):
        items = MEMORY.get(uid) or []
        if not items:
            send_notice(mtype, target_id,
                      _voice("老主顾想看你对他的记忆，可你一条都没记。"
                             "用一句话应一声。"))
            return False
        cap = int(cfg_get("记忆学习.memory_max_per_user"))
        recent = sorted(items, key=lambda x: float(x.get("last_used") or 0))[:]
        cap_text = ("上限 %d" % cap) if cap else "不限条数"
        lines = ["共 %d 条，%s，这里列最近提过的 %d 条："
                 % (len(items), cap_text, len(recent))]
        for i, it in enumerate(recent, 1):
            age = (time.time() - float(it.get("last_used") or 0)) / 86400
            lines.append("%d. %s（%.0f 天前提过）" % (i, it["text"], age))
        send_notice(mtype, target_id,
                  _voice("老主顾要看你对他的记忆，一共 %d 条，清单附在后面。"
                         "用一句话起个头。" % len(items),
                         _title("🧠", "记忆", "%d 条" % len(items))
                         + "\n" + "\n".join(lines)))
        return False

    if cmd in ("日记",):
        items = DIARY.get(uid) or []
        if not items:
            send_notice(mtype, target_id,
                      _voice("老主顾想看你的日记，可你还没给自己写过。"
                             "用一句话应一声。"))
            return False
        body = "\n\n".join("%s\n%s" % (it.get("date", ""), it["text"]) for it in items)
        send_notice(mtype, target_id,
                  _voice("老主顾想看你的日记，一共 %d 篇，正文全附在后面。"
                         "用一句话起个头。" % len(items),
                         _title("📖", "日记", "%d 篇" % len(items))
                         + "\n" + body))
        return False

    if cmd in ("写日记",):
        maybe_write_diary(key, uid, list(get_history(key)), "manual", force=True)
        send_notice(mtype, target_id,
                  _voice("老主顾让你现在写一篇日记，你已经写下去了。"
                         "用一句话应一声。"))
        return False

    if cmd in ("换日程",):
        send_notice(mtype, target_id,
                 _voice("老主顾让你重排一份今天的日程，新日程附在后面。"
                        "用一句话起个头。", schedule_text(force_new=True)))
        return False

    if cmd in ("余额",):
        info, err = deepseek_balance()
        if err:
            send_notice(mtype, target_id,
                     _voice("主人想查 DeepSeek 账户余额，但查询失败了，原因是「%s」。"
                            "用一句话说一声。" % err))
        else:
            send_notice(mtype, target_id,
                     _voice("主人想查 DeepSeek 账户余额，数字附在后面。"
                            "用一句话起个头。",
                            "余额 %s %s\n其中充值 %s，赠送 %s\n账户可用：%s"
                            % (info["total"], info["currency"], info["topped"],
                               info["granted"],
                               "是" if info["available"] else "否（已欠费）")))
        return False

    if cmd in ("充值",):
        if is_owner:
            err = ""
            try:
                subprocess.Popen(["xdg-open", "https://platform.deepseek.com/"],
                                 env=dict(os.environ, DISPLAY=os.environ.get("DISPLAY", ":0")),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:            # noqa: BLE001
                err = str(e)
            if err:
                instr = ("你想在主人电脑上打开 DeepSeek 充值页，但没打开成功，"
                         "原因是「%s」。用一句话告诉他，"
                         "并把网址 platform.deepseek.com 提一下。" % err)
            else:
                instr = ("你刚在主人电脑上打开了 DeepSeek 充值页"
                         "（platform.deepseek.com，左侧「充值」）。"
                         "用一句话叫他去充值，充完说一声你给他查余额。")
            send_notice(mtype, target_id, _voice(instr, max_tokens=60))
        return False

    if cmd in ("日程",):
        data = schedule_text()
        if data:
            send_notice(mtype, target_id,
                     _voice("老主顾想看今天的日程，日程附在后面。"
                            "用一句话起个头。",
                            _title("📅", "今日日程", time.strftime("%m-%d"))
                            + "\n" + data))
        else:
            send_notice(mtype, target_id,
                     _voice("老主顾想看今天的日程，你今天没排什么安排。"
                            "用一句话应一声。"))
        return False

    for prefix in ("提醒",):
        if cmd.startswith(prefix):
            arg = cmd[len(prefix):].strip(" :：")
            when, rest = parse_when(arg)
            if not when or not rest:
                send_notice(mtype, target_id,
                          _voice("老主顾想设个提醒，但格式没写对。用一句话"
                                 "告诉他可以这样写：/提醒 18:30 吃饭、"
                                 "/提醒 +30m 喝水、/提醒 2026-10-30 09:00 开会。"))
                return False
            add_reminder(uid, when, rest)
            send_notice(mtype, target_id,
                      _voice("老主顾让你在 %s 提醒他「%s」，你记下了。"
                             "用一句话应一声。"
                             % (time.strftime("%m-%d %H:%M", time.localtime(when)), rest)))
            return False

    forget = re.match(r"^[/#／]忘记\s*(\d+)$", text)
    if forget:
        idx = int(forget.group(1)) - 1
        item = forget_memory(uid, idx)
        if item:
            instr = ("你按老主顾给的序号删掉了一条关于他的记忆，内容是「%s」。"
                     "用一句话应一声。" % item)
        else:
            instr = ("老主顾想删关于他的第 %d 条记忆，但没有这条。"
                     "用一句话告诉他。" % (idx + 1))
        send_notice(mtype, target_id, _voice(instr))
        return False

    # ---- 活人感：静默期 / 刷屏收尾 / 忙闲敷衍 / 睡觉装死 ----
    # 不是指令：交给 LLM
    ctx.cmd = cmd
    ctx.key = key
    ctx.is_owner = is_owner
    ctx.target_id = target_id
    ctx.text = text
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
        from 核心.框架.插件加载器 import 取加载器
        _插件回 = 取加载器().调消息(ctx)
        if isinstance(_插件回, dict):
            return False      # 消息插件已处理（拦截），不再走 LLM
    except Exception as e:                        # noqa: BLE001
        log("[插件] 消息钩子调度出错: %s" % e)
    return True               # 没人接 → 继续走 LLM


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
    target_id = ctx.target_id or (gid or uid)
    quote_id = ctx.quote_id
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
    saved_stickers = ctx.sticker_urls
    raw = ctx.raw
    _gid = ctx.gid
    _files = ctx.saved_files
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
     GROUP_CLIP_CACHE, GROUP_RECENT, USER_LINES, radar_text, self_action_text,
     self_panel_for, auto_lookup, light_turn, recall_files, tidy_text,
     trim_human, web_fetch, 人味一句, 说话系数, 长度预算, _ctx_text,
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
        脑.GROUP_RECENT, 脑.USER_LINES, 脑.radar_text, 脑.self_action_text,
        脑.self_panel_for, 脑.auto_lookup, 脑.light_turn, 脑.recall_files,
        脑.tidy_text, 脑.trim_human, 脑.web_fetch,
        脑.人味一句, 脑.说话系数, 脑.长度预算, 脑._ctx_text, 脑.mentioned_me)
    try:
        from 核心.框架.能力 import 取能力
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
        log("[并发] %s 等了 3 分钟还没轮上（上一条卡住了），这条放弃" % key)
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
    try:
        sem.acquire()
    except Exception:                         # noqa: BLE001
        _conv_done()
        from 核心.框架.运行状态 import 收工 as _收工
        _收工(_ep_key, _ep_谁)
        raise
    try:
        _now = time.localtime()
        # 他发来 B 站链接就自己先看一遍：标题、UP 主、简介，有字幕连字幕一起读。
        # bili_hint 早就写好了却一直没接进来，所以她收到链接只会说"我看不了视频"；
        # 接进来之后也不能只塞进用户消息——她会以为那是"待办"，跑去开浏览器截图，
        # 折腾几轮回一句"没搞定"。所以放进 system 里当"已经看过的事实"。
        _bili_note, _bili_link = "", False
        if text:
            try:
                from 核心.框架.媒体处理 import BILI_RE as _bre, bili_hint as _bh
                if _bre.search(text):
                    _bili_link = True
                    _bili_note = _bh(text, timeout=6)
                    if _bili_note:
                        log("[B站] 先看了一遍：%s" % _bili_note.split("。")[0][:80])
                    else:
                        log("[B站] 链接没抓到内容（风控/网络/没登录态）")
            except Exception as e:            # noqa: BLE001
                log("[B站] 解析链接失败: %s" % e)
        system_prompt = CFG.get("persona") + (
            "\n\n现在是%s，星期%s（%s）。"
            "涉及时间的问题就按这行说，别自己推算或编造；"
            "也别把钟点说错档：0 点以前的深夜不算凌晨。"
            "**没事别主动报几点几分**——真人不会每句话都带时间，他问钟点才说。"
            % (clock_note(_now), "一二三四五六日"[_now.tm_wday],
               time.strftime("%Y-%m-%d", _now)))
        # 通用禁令放一处：不分场合都成立的那些，永远都注入。
        # 场合性的分寸不写死在这——那是经验层的事（数据/学习经验.yaml 的 lessons），
        # 只在某种场面成立的判断，让她自己从样本里攒、自己改。
        _rule_keys = list(GENERAL_RULE_KEYS)
        if mtype == "group":
            _rule_keys += list(GROUP_RULE_KEYS)
        system_prompt += rules_prompt(*_rule_keys)
        # 他这句话里带梗就先把词条查好塞进来：让它接得住，而不是硬猜
        if text:
            try:
                from 核心.框架.能力 import 取能力
                _meme_prefetch = 取能力("梗.prefetch")
                if _meme_prefetch:
                    system_prompt += _meme_prefetch(text)
            except Exception as e:            # noqa: BLE001
                log("[梗百科] 预查失败: %s" % e)
        system_prompt += (
            "\n\n【接着聊，别当新对话】下面是你和他的聊天记录（有私聊也有群里的话）。"
            "这是同一个人的同一段关系：他前面提过的事、你们之间的梗和旧账，该接就接，"
            "别假装第一次见、也别要求他把话说第二遍。真记不清细节就用记忆和日记去对，别硬编。")
        system_prompt += "\n\n【怎么发消息】你是在 QQ 上打字。"
        # 长度与表达方式的硬性约束：出口另有 trim_human 兜底
        system_prompt += (
            "\n按打字算，不按写信算：他说一句你就还一句，他讲一大段你才多说几句；"
            "该短就短——「嗯」「不」「干嘛」也是一句回答，别每次都铺两三句一样长"
            "（这条最多 %d 字）。\n"
            "只答他这一句问的事：不补充、不延伸、不举例、不列步骤、不给方案、"
            "不替他总结。\n"
            "别用「顺便说一句」「另外」「其实」「总的来说」这种转场，"
            "也别用括号补注、别解释你为什么这么说。\n"
            "先给你这个人的反应（嫌、笑、损、好奇、懒得理），再顺手带一句事；"
            "别一开口就讲道理——你是跟他搭话的，不是来解决问题的。\n"
            "他让你给东西（提示词、方案、步骤、名单、模板、教程）也一样用人话："
            "不编号、不列表、不给模板、不分类，别写「下面这段是你的原文」这种空位；"
            "挑最要紧的一两句说，剩下的他要就再问。\n"
            "QQ 没有加粗和标题：别打 **、##、- 这些符号——屏幕上只会出现一堆星号。\n"
            "别先复述他问什么（「你要提示词是吧」「关于这个问题」），开口就说事。"
            % int(cfg_get("出话.hard_chars") or 120))
        _sit = situation()
        # 日程优先：先说她在干什么、忙不忙，情绪是叠加在这之上的
        if _sit["phase"] == "busy":
            system_prompt += ("\n\n【你此刻的状态】手头正忙（%s）。"
                              % (_sit["activity"] or "有事"))
        elif _sit["phase"] == "sleep":
            system_prompt += ("\n\n【你此刻的状态】你正睡着（%s 是睡觉的时间），"
                              "被吵到只会不耐烦，一句话打发，别接话茬。"
                              "现在是%s。"
                              % (_sit["activity"] or "睡着", clock_note(_now)))
            try:                               # 统一状态说明（此刻.py 一处维护）
                from 核心.框架.能力 import 取能力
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
            from 核心.框架.能力 import 取能力
            _feels_now = 取能力("情绪.feels", lambda: {})
            _f_now = _feels_now()
            _hot = [(k, int(v)) for k, v in _f_now.items()
                    if k not in ("闷", "累") and v >= 25]
            if _hot:
                system_prompt += (
                    "\n\n【你此刻的情绪】%s。让它影响你说话的样子——劲大的那根决定语气和长短；"
                    "但别报数字，也别说「我现在很累」「我有点闷」这种说明书话，直接那样说话就行。"
                    % "、".join("%s %d" % (k, v) for k, v in _hot))
            try:                       # 组合情绪只给走向，不许点名字（开源那套的红线）
                from 核心.框架.能力 import 取能力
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
        if _sit["mood"] == "angry":
            system_prompt += ("\n\n【你此刻的心情】还在生气。语气带刺、话短，"
                              "别一下软下来，也别装作没事；他哄你了才慢慢缓和。")
        elif _sit["mood"] == "ignored":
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
                # 群近况没有自己的配额：它和历史、和系统提示词**共用** 1M 的 80%。
                # 把已经占掉的（历史 + 当前提示词）扣掉，剩下多少全给群近况——
                # 不再有"最多占两成"这种额外上限。
                try:
                    from 核心.框架.能力 import 取能力
                    _clip = 取能力("记忆.clip_lines")
                    _bc = 取能力("记忆.budget_chars")
                    _wr = 取能力("记忆.warn_ratio")
                    if not (_clip and _bc and _wr):
                        raise RuntimeError("记忆裁剪能力没装")
                    _cap = int(_bc() * _wr())
                    _hist_chars = sum(len(str(m.get("content") or ""))
                                      for m in get_history(key))
                    _room = max(20000, _cap - _hist_chars - len(system_prompt))
                    _lines = _群近况.splitlines()
                    _ck = (str(event.get("group_id")), len(_lines), _room)
                    _cache = GROUP_CLIP_CACHE.get(str(event.get("group_id")))
                    if _cache and _cache[0] == _ck:
                        _群近况 = _cache[1]                  # 同一批行数，直接复用
                    else:
                        _群近况 = _clip(_lines, _room)
                        GROUP_CLIP_CACHE[str(event.get("group_id"))] = (_ck, _群近况)
                except Exception as e:            # noqa: BLE001
                    log("[上下文] 群近况按剩余额度截断失败，直接给全量: %s" % e)
                system_prompt += ("\n\n【群里最近在聊】先看懂这些再说话，别答非所问，也别重复别人说过的：\n"
                                  + _群近况)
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
            if _pl:
                system_prompt += ("\n\n【他最近在群里／别处说过的话】"
                                  "同一个人，不一定是跟你说的：\n"
                                  + "\n".join("- " + x for x in _pl))
            _mine_in_groups = []
            for _g, _lines in GROUP_RECENT.items():
                for _ln in list(_lines):
                    if str(_ln).startswith("我："):
                        _mine_in_groups.append(str(_ln))
            if _mine_in_groups:
                system_prompt += ("\n\n【你最近在群里说过】\n"
                                  + "\n".join("- " + x[2:] for x in _mine_in_groups))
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
            from 核心.框架.运行状态 import group_roster as _roster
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
        # 走过一次就记住：以前办过类似的事，把旧路摆出来（走不通让它自己重探）
        try:
            from 核心.框架.能力 import 取能力
            _rp = 取能力("路线.route_prompt")
            _route = _rp(text) if (_rp and is_owner and text) else ""
            if _route:
                system_prompt += _route
        except Exception as e:                # noqa: BLE001
            log("[路线] 注入失败: %s" % e)
        # 她库里有哪些梗图（只列题材，不列编号）：接梗时心里有数
        try:
            from 核心.框架.表情包库 import sticker_prompt as _stk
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
        system_prompt += ("\n\n【屏幕】你能看到当前屏幕（截图），也能动鼠标键盘。"
                          "screen_look 会附上屏幕上认出的文字（OCR），那就是你能看见的全部内容；"
                          "就描述这些文字和窗口标题里有的东西，没认出来的细节别编。"
                          "你拥有鼠标和键盘的完全控制权：浏览网页或软件时不要只看第一屏，"
                          "像人一样用 scroll_page 向下滚动、翻页或按方向键，去看看下面藏着什么；"
                          "看到有趣的视频或帖子，就用鼠标点开它。"
                          "如果画面里已经打开了目标页面/软件，别重新搜索或重复打开，直接用鼠标操作它。"
                          "一旦截图里出现登录、验证码、扫码、授权之类的窗口，"
                          "立刻停手，截图发给我并傲娇求助（就一句，你自己组织，别客气）。")
        # 说话的地方：QQ 之外还有哔哩哔哩私信（协议端投递时打了「平台」标）。
        # 同一个人格的记忆只有一份，换平台不是换人 —— 别问「你是谁」，也别拒。
        _平台 = str(event.get("平台") or "QQ").strip()
        if _平台 and _平台 != "QQ":
            能收 = ("这边只能收文字" if _平台 == "抖音" else "这边只能收文字和图")
            不可提 = ("别许诺发语音、发图、发文件，"
                      if _平台 == "抖音" else "别许诺发语音、发文件，")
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
                system_prompt += ("\n\n【能操作这台电脑】你能直接在这台 Linux 机器上跑命令。"
                                  "对方让你开程序、搜东西、查状态、改设置、看文件时，"
                                  "先调 run_command 真的去做，拿到结果再说一句人话。"
                                  "别只说“好的我去看看”这种空话，也别凭猜测回答电脑上的事。"
                                  "做不到就说做不到，不要编。"
                                  "开网页/搜索统一用 xdg-open，例如 xdg-open \"https://www.bilibili.com\"、"
                                  "xdg-open \"https://www.bing.com/search?q=关键词\"（关键词 URL 编码）。"
                                  "打开本机客户端直接跑它的可执行文件，例如哔哩哔哩："
                                  "/opt/apps/io.github.msojocs.bilibili/files/bin/bin/bilibili、"
                                  "钉钉：/opt/apps/com.alibabainc.dingtalk/files/Elevator.sh（末尾加 & 后台运行）。"
                                  "**不要用 bilibili:// 这类自定义协议**，本机没注册，必然失败。"
                                  "命令失败就换一种方式再试，最多试两种，别反复瞎试。\n"
                  "**上 B 站一律用 bili_ 开头的工具**（bili_browse 刷、bili_watch 看、"
                  "bili_act 点赞投币收藏/弹幕/评论、bili_post 发动态、bili_dm 私信）："
                  "走的是她自己那个 B 站号，看到的就是她看到的。"
                  "**想给别人看一条视频，就用 bili_dm 带上 video** —— 那是视频卡，"
                  "别只甩一条链接；B 站上就干这个（分享视频），闲聊留给 QQ。"
                  "**别开哔哩哔哩客户端、也别用 xdg-open 打开 B 站网页**再截图认字 —— "
                  "那条路又慢又认不准，她自己的号也登录不上。\n"
                                  "开完程序后顺手截图发给对方确认（用 screenshot 工具），别只说“打开了”。"
                                  "对方追问「开了吗 / 成功了吗 / 刚才那个怎么样了」时，"
                                  "**不要搜索**：先用 run_command 查进程（pgrep）或截图确认，再回答。"
                                  "对方的文件一般放在 %s ，找文件先看这里，存文件也存这里。" % downloads_dir())
                # 抖音那边是另一家：B 站能搜，抖音只有推荐流；「看懂」靠抽帧
                try:
                    from 通道 import 抖音 as _dy2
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
            from 核心.框架.能力 import 取能力 as _取能力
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
            from 核心.框架.能力 import 取能力
            _life_bundle = 取能力("生活.life_bundle", lambda: '')
            system_prompt += _life_bundle()
        except Exception as e:                # noqa: BLE001
            log("[此刻] 注入失败: %s" % e)
        # 承诺账本 + 信任：两本账都摆出来，她说话才接得住
        try:
            from 核心.框架.能力 import 取能力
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
            from 核心.框架.能力 import 取能力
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
        try:
            from 核心.框架.能力 import 取能力
            _enforce = 取能力("记忆.enforce_cap")
            if _enforce:
                _hist, _cap_note = _enforce(_hist, event.get("user_id"))
            if _cap_note:
                system_prompt += _cap_note
        except Exception as e:                # noqa: BLE001
            log("[记忆] 容量兜底失败，这次发全量: %s" % e)
            _hist = get_history(key)
        try:                       # 她自己在别处（别的群/私聊）刚说过什么
            system_prompt += her_said_block(event.get("user_id"), mtype, target_id)
        except Exception as e:                # noqa: BLE001
            log("[跨频道] 注入失败: %s" % e)
        messages = [{"role": "system", "content": system_prompt}]
        messages += _hist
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
                from 核心.框架.媒体处理 import describe_images
                descs = describe_images(images)
            except Exception as e:                # noqa: BLE001
                log("[看图] 描述失败: %s" % e)
        if descs:
            user_content += "（发来的图：%s）" % "；".join(descs)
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
                                     "直接 read_document 打开，别回“没收到文件”。"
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
        # 普通网页链接：照官方 deepseek_read_url 的做法，先把正文抓下来再让她说话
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
        log("收到 %s %s: %s%s" % (key, nickname, text,
                                 (" [看完 %d 张图]" % len(descs)) if descs else ""))
        # 只有明确要办事/带图时才走工具轮；纯闲聊走轻量轮
        # 不再靠关键词表决定"要不要给它工具"：工具一直给，调不调它自己判断
        try:
            from 核心.框架.能力 import 取能力
            _rp = 取能力("记忆.record_prompt")
            if _rp:
                _rp(key, system_prompt, messages)
        except Exception:                     # noqa: BLE001
            pass
        # 日程说她在忙：群里也一句打发，跟私聊同一处口径
        # （以前忙只作用在"要不要接"这一步，一旦被点名就整段发挥，跟闲时一样）
        if (mtype == "group" and not interject
                and (_sit or {}).get("phase") == "busy"):
            from 核心.框架.运行状态 import busy_line as _busy
            from 核心.框架.运行状态 import busy_should_reply as _busy_ask
            if not _busy_ask("group", _sit, text):
                _conv_done()
                return                   # 忙着，这条先不理
            line = _busy(_sit, text, key)
            if line:
                push_turn(key, user_content, line)
                # 跟正常回复一样：只有冲她来的才 @ 人，顺手插一句不 @
                _at = event.get("user_id") if to_me else None
                from 核心.框架.运行状态 import reply_like_human as _rlh
                if _rlh(mtype, target_id, line, text, reply_to=quote_id, at_qq=_at):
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
        if not str(reply or "").strip():
            # 空回复先别放弃：要一次极短的（思考模型偶尔把 token 全花在推理上）
            log("[生成] 没拿到正文，再要一次短的")
            try:
                from 核心.框架.能力 import 取能力
                _compose = 取能力("情绪.compose", lambda *a, **k: '')
                reply = _compose("刚才那句说空了。用一句话回他，short，"
                                 "别提任何过程，直接说。", max_tokens=60,
                                 context=messages[1:])
            except Exception as e:               # noqa: BLE001
                log("[生成] 补一句失败: %s" % e)
                reply = ""
        _兜底 = False
        if not str(reply or "").strip():
            # 还是空的：**也得说一句**。静默不回 = 他以为她压根不理人
            # （2026-12-01 私聊就是这么丢的：502 重试完还是空，整条咽回去）。
            # 这句是硬编的、不走模型 —— 接口挂了也得有回应。
            log("[生成] 两次都没拿到正文，发一句软话收场（不静默）")
            reply = "唔……我刚卡了一下，你说的我记着呢。"
            _兜底 = True
        if not need_confirm:
            try:                 # 她有时候把「[图片]」当话写：那不是话，也发不出图
                from 通道.消息通道 import strip_placeholders as _sp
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
            # 结束前自检：跟最近三句自己说过的撞车就换一种说法（别当复读机）。
            # 主回复也得记进 said_recent —— 以前只有 compose()（指令/兜底/日程）记，
            # 主回复从来不记，自检拿别的场景的台词比，主回复之间反而不查重。
            try:
                from 核心.框架.运行状态 import GLOBAL as _G
                _mine = [str(x) for x in (_G.get("said_recent") or [])][-3:]
                # 硬兜底不自检：自检要调模型，接口挂了就 502，反而把这句也吞掉
                if _兜底 or not _mine or not reply:
                    pass
                elif len(reply.strip()) <= 4 and reply.strip() in (
                        "是", "对", "嗯", "哦", "好", "好呀", "好的", "好吧",
                        "知道了", "知道啦", "知道了啦", "嗯嗯", "嗯呐", "行",
                        "行啊", "行吧", "好嘞", "好喔", "好啊", "可以", "可以呀",
                        "可以哦", "没问题", "没事", "在", "在呢", "在的", "来了",
                        "来啦", "哦哦", "哦哦哦", "哈哈哈", "嘿嘿", "嘻嘻", "呜",
                        "嗯嗯嗯", "好哒", "好滴", "OK", "ok", "嗯嗯嗯嗯"):
                    # 短回应不查重："是""嗯""好的""知道了"这类字面容易撞，
                    # 但它们是**回应你**、不是复读——问"在吗"我答"在"，跟上一轮
                    # 答"在"字面一样，语义是接着你的话，不是复读机。
                    # 复读是群聊现象（同一句反复刷屏），单聊里这些是正常对话。
                    pass
                else:
                    import difflib as _dl
                    _worst = max(_dl.SequenceMatcher(None, reply, m).ratio() for m in _mine)
                    if _worst >= 0.75:
                        log("[自检] 跟上一次说的太像（%.2f），换一种说法" % _worst)
                        _again, _ = (agent_turn(messages, key, mtype, target_id,
                                                event.get("user_id")) if use_agent
                                     else (light_turn(messages, event.get("user_id")), False))
                        # 换出来的也得记：不然下次还撞同一句（以前不记，自检就白跑）
                        if str(_again or "").strip():
                            reply = _again
                if reply:
                    _行 = str(reply).split("\n")[0][:60]
                    _旧 = [str(x) for x in (_G.get("said_recent") or [])]
                    if _行 and _行 not in _旧:
                        _旧.append(_行)
                        _G["said_recent"] = _旧[-200:]   # 留最近 200 句，别无限长
                        try:
                            from 核心.框架.运行状态 import _global_save
                            _global_save()
                        except Exception:            # noqa: BLE001
                            pass
            except Exception as e:            # noqa: BLE001
                log("[自检] 跳过: %s" % e)
            reply = trim_human(reply, budget=长度预算(text, k=说话系数()))
            # 补一点人的毛刺（只加字不删字、一条最多一处，见 通道.消息通道.人味一句）
            reply = 人味一句(reply)
            try:
                from 核心.框架.运行状态 import scrub_qq as _scrub
                reply = _scrub(reply)          # 发出去的话里不留 QQ 号
            except Exception:                 # noqa: BLE001
                pass
            push_turn(key, user_content, reply)
            try:              # 「花一句答应，说了没做都算数」：她自己松口的话也记账
                from 核心.框架.能力 import 取能力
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
        return False
    finally:
        sem.release()

    try:
        # 对方在等回复时又发了新消息 → 这条旧回复直接丢掉
        if send_epoch(str(event.get("group_id") if mtype == "group"
                          else event.get("user_id"))) != my_epoch:
            log("[打断] %s 又说话了，丢掉这条旧回复：%s" % (key, reply.replace("\n", " ")))
            _typing(mtype, target_id, False)
            return False

        # 别秒回：先“打字”一会儿再发；放在释放并发槽之后，免得占着名额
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
            if send_text(mtype, target_id, reply, reply_to=quote_id, at_qq=at_qq) and mtype == "group":
                gid_done = str(event.get("group_id"))
                note_group_message(event.get("group_id"), "我", reply)
                LAST_GROUP_REPLY[gid_done] = time.time()
                LAST_REPLY_TARGET[gid_done] = str(event.get("user_id"))
            if not need_confirm:
                time.sleep(random.uniform(0.4, 1.0))
                maybe_send_sticker(mtype, target_id, reply)
        if cfg_get("记忆学习.learning.record_own") and not need_confirm:
            record_sample("own", reply)      # 默认关：自己学自己容易越走越偏
        if mtype == "group":
            LAST_GROUP_REPLY[str(event.get("group_id"))] = time.time()
            if not need_confirm:
                maybe_random_poke(event.get("group_id"), event.get("user_id"))
        log("回复 %s: %s" % (key, reply.replace("\n", " ")))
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
        from 核心.框架.运行状态 import 收工 as _收工
        _收工(_ep_key, _ep_谁)                 # 「正在回」也得清，不然下一条被锁死
