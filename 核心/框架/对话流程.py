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
                from 核心.插件.定时维护.好友申请 import handle_request
                handle_request(event)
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
    CFG = 脑.CFG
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
        from 核心.插件.定时维护.好友申请 import is_friend_note
        if mtype == "private" and is_friend_note(text):
            log("[好友] 这是加好友的系统提示，不当聊天内容：%s" % text)
            if "请求添加你为好友" in text:
                from 核心.框架.运行状态 import reply_like_human as _rlh0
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
        if cfg_get("forward.enable"):
            fwd_text = forward_text(raw)
            if fwd_text:
                log("[转发] 收到合并转发的聊天记录 %d 行" % len(fwd_text.splitlines()))
    except Exception as e:                    # noqa: BLE001
        log("[转发] 读取失败: %s" % e)
    images = collect_images(raw) if cfg_get("image.enable") else []
    # 表情包单独一路：不当"发来的图"描述、不做 OCR，只可能被收进表情库
    sticker_urls = (collect_sticker_urls(raw)
                    if cfg_get("image.enable") else [])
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
            _arch_ok = (CFG.get("group_enable")
                        and group_allowed(event.get("group_id"))
                        and not member_blocked(event.get("user_id")))
        if _arch_ok:
            from 核心.框架.聊天档案 import record as _archive
            _arch_text = text or ("[图片×%d]" % len(images) if images
                                  else ("[视频]" if videos else ""))
            # 她正忙/正睡的时候进来的消息，先记成「没看手机」
            try:
                from 核心.插件.情绪.情绪引擎 import situation as _sit_fn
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
    try:
        from 核心.框架.运行状态 import EPOCH_OWNER as _EPO
    except Exception:                        # noqa: BLE001
        _EPO = {}
    _owner = _EPO.get(_ep_key)
    if _has_words:
        if mtype != "group" or not _owner or _owner == _uid_now:
            my_epoch = bump_epoch(_ep_key)
        else:
            my_epoch = send_epoch(_ep_key)
            log("[打断] 别人（%s）说话，不打断她正在回 %s" % (_uid_now, _owner))
        _EPO[_ep_key] = _uid_now
    else:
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
                _ok_group = (_gid_j and CFG.get("group_enable")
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
    if saved_images and cfg_get("image.ocr"):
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
    from 核心.插件.情绪.情绪引擎 import situation as _sit_fn

    interject = False
    if mtype == "group":
        if not CFG.get("group_enable"):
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
                uid_g, deque(maxlen=(int(cfg_get("上限.跨会话发言条数")) or None)))
            lines.append(text)
            if CFG.get("group_memory") and len(lines) % 10 == 0:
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
            _win = float(cfg_get("group_interject.at_follow_seconds"))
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
                    from 核心.插件.生活.生活现场 import pending_add as _pend_at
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
        elif CFG.get("group_at_only"):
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
                _want = should_interject(
                    gid, nickname, text, at_follow=at_follow,
                    quote_hint=quote_me, addressed=False, hint=_hint)
            if not _want:
                SKIP_STAT["n"] += 1
                if SKIP_STAT["n"] % 20 == 0:
                    log("读空气判定不接，已跳过 %d 条群消息" % SKIP_STAT["n"])
                return False
            if _busy_now:
                from 核心.插件.生活.生活现场 import (WEIGHT_AT, WEIGHT_QUOTE,
                                          pending_add as _pend_add,
                                          pressure_check as _pressure)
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
            from 核心.插件.情绪.情绪引擎 import feel as _feel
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
            from 核心.插件.情绪.情绪引擎 import situation as _sit_p
            _ph_priv = str(_sit_p().get("phase") or "")
        except Exception:        # noqa: BLE001
            _ph_priv = ""
        _is_cmd_priv = _is_owner_command(str(text or ""), is_admin(uid))
        if _ph_priv == "sleep" and not _is_cmd_priv:
            try:
                from 核心.插件.生活.生活现场 import pending_add as _pend_pv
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
        from 核心.插件.生活.生活现场 import pledge_check as _pchk, pledge_scan as _pscan
        _pchk()
        if text:
            _pscan(text, "his")
            from 核心.插件.生活.生活现场 import pledge_done as _pdone
            if any(w in text for w in ("好了", "弄完了", "做好了", "给你了",
                                       "办了", "发了", "搞定了")):
                if _pdone("his", text):     # 他答应的事真做了：信任回一点
                    from 核心.插件.情绪.情绪引擎 import trust_change as _tc
                    _tc(6, "他答应了的事做到了")
    except Exception as e:                    # noqa: BLE001
        log("[承诺] 结算失败: %s" % e)

    if is_owner and mtype == "private":
        # 主人回「同意」「拒绝」：先兑现挂着的那条群请求，别当普通聊天
        try:
            from 核心.插件.定时维护.好友申请 import answer_group_request as _answer_req
            if _answer_req(cmd, target_id):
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

    if cmd in ("更新梗库", "更新梗词典"):
        if not is_owner:
            send_notice(mtype, target_id, "🔒 这个只有主人能开。")
            return False
        send_notice(mtype, target_id, "📚 去拉新词库了，十几兆，稍等。")

        def _upd():
            try:
                from 核心.插件.网络.网络梗库 import update_db
                ok, msg = update_db()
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
            from 核心.插件.网络.网络梗库 import own_report
            send_notice(mtype, target_id, own_report())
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
                from 核心.插件.记忆学习.记忆卡片 import context_usage
                u = context_usage()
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
        cap = int(cfg_get("memory_max_per_user"))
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
