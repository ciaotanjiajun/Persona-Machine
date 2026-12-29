#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件 API 门面 —— 照 AstrBot 的 astrbot/api。插件调它，不直接摸底层。

from __future__ import annotations
加载器把这门面注入到每个插件的 `self.API`。插件里：

    self.API.发消息(ctx, "收到")     # 回消息
    self.API.配置()                  # 取配置
    self.API.日志("xxx")             # 记日志
    self.API.总线.发("某事件", {})    # 发事件

门面把「底层怎么发消息/怎么取配置」藏起来，插件只管用。底层函数由外部
（对话大脑/消息通道）在启动时注入进来，这样插件不依赖具体平台/通道。
"""

from typing import Callable, Optional


class 插件API门面:
    """给插件的统一接口。底层动作由外部注入（发送器/配置器/日志器）。"""

    def __init__(self, 事件总线=None):
        self.总线 = 事件总线
        self._发送: Optional[Callable] = None       # 发消息 (ctx, 回复dict|str) -> None
        self._配置: Optional[Callable] = None       # 取配置 () -> dict
        self._日志: Optional[Callable] = None       # 记日志 (级别, 文本) -> None
        self._存: Optional[Callable] = None         # 持久化 (键, 值) -> None
        self._取: Optional[Callable] = None         # 读持久化 (键, 默认) -> 值

    # ---- 注入底层（启动时由对话大脑/消息通道挂上来）----
    def 挂发送(self, 函):
        self._发送 = 函

    def 挂配置(self, 函):
        self._配置 = 函

    def 挂日志(self, 函):
        self._日志 = 函

    def 挂存储(self, 函):
        self._存 = 函

    # ---- 插件用的方法 ----
    def 发消息(self, ctx, 回复):
        """回一条消息。回复可以是 str 或 dict（含 text/images 等）。"""
        if self._发送:
            self._发送(ctx, 回复)

    def 配置(self) -> dict:
        return self._配置() if self._配置 else {}

    def 日志(self, 文本, 级别="常规"):
        if self._日志:
            self._日志(级别, 文本)

    def 存(self, 键, 值):
        """写持久化存的值。没挂外部实现时落到 数据/插件数据.json（扁平 kv），
        键自己带前缀（如 "api示范.次数"）就不会跟别的插件撞。"""
        if self._存:
            self._存(键, 值)
            return
        try:
            import json, os
            try:
                from .runtime_state import 机器根 as _根
            except Exception:
                _根 = os.getcwd()
            路 = os.path.join(_根, "数据", "config", "插件数据.json")
            书 = {}
            if os.path.exists(路):
                with open(路, "r", encoding="utf-8") as f:
                    书 = json.load(f) or {}
            书[str(键)] = 值
            os.makedirs(os.path.dirname(路), exist_ok=True)
            with open(路, "w", encoding="utf-8") as f:
                json.dump(书, f, ensure_ascii=False, indent=2)
        except Exception:                          # noqa: BLE001
            pass

    def 发事件(self, 事件种, 载荷=None):
        if self.总线:
            self.总线.发(事件种, 载荷)

    # ================================================================
    # 开箱即用的常用能力。底层延迟 import（避免门面拖一串底层依赖、
    # 也避免循环 import）。插件只要 self.API.发文本(ctx, "hi") 就行，
    # 不用自己记 (kind, target_id) 这些底层参数。
    # ================================================================

    def _定位(self, ctx):
        """从 ctx 推断 (kind, target_id, quote_id)。群优先，退回私聊。"""
        ev = getattr(ctx, "事件", None) or {}
        mtype = getattr(ctx, "mtype", None) or ev.get("message_type")
        gid = getattr(ctx, "gid", None) or ev.get("group_id")
        uid = getattr(ctx, "uid", None) or ev.get("user_id")
        target = getattr(ctx, "target_id", None) or gid or uid
        if gid and mtype == "group":
            kind = "group"
        else:
            kind = "private" if mtype == "private" else ("group" if gid else "private")
        quote = getattr(ctx, "quote_id", None)
        return kind, target, quote

    # ---- 发送类 ----
    def 发文本(self, ctx, 文本, 回复引用=None, 艾特=None, 分片=True):
        """回一条文字。自动从 ctx 认群/私聊。"""
        from channels.message_channel import send_text
        kind, target, quote = self._定位(ctx)
        if 回复引用 is not None:
            quote = 回复引用
        elif quote:
            # 引用要带群序号/发送者 uid（协议端 reply 段要 seq，不是 id）
            quote = {"id": quote, "seq": getattr(ctx, "quote_seq", "") or "",
                     "uid": getattr(ctx, "quote_uid", "") or ""}
        return send_text(kind, target, 文本, reply_to=quote,
                         at_qq=艾特, split=分片)

    def 发通知(self, ctx, 文本):
        """发一条系统通知式消息（菜单/回执那种，不分片不 trim）。"""
        from channels.message_channel import send_notice
        kind, target, _ = self._定位(ctx)
        return send_notice(kind, target, 文本)

    def 发图片(self, ctx, 路径):
        """发一张本地图片。返回 (是否发出, 原因)。"""
        from channels.message_channel import send_image
        kind, target, _ = self._定位(ctx)
        return send_image(kind, target, 路径)

    def 发语音(self, ctx, 路径):
        """发一条语音（silk/wav/mp3）。返回 (是否发出, 原因)。"""
        from channels.message_channel import send_record
        kind, target, _ = self._定位(ctx)
        return send_record(kind, target, 路径)

    def 发戳一戳(self, ctx, 目标=None):
        """戳一下对方（群里戳群友，私聊戳好友）。"""
        from channels.message_channel import send_poke
        ev = getattr(ctx, "事件", None) or {}
        gid = getattr(ctx, "gid", None) or ev.get("group_id")
        uid = 目标 or getattr(ctx, "uid", None) or ev.get("user_id")
        return send_poke(gid, uid)

    def 发语音播(self, ctx, 文本):
        """让模型判断要不要发语音（不是纯发，是「她要不要开口」）。"""
        from core.framework.media_process import maybe_send_voice
        kind, target, _ = self._定位(ctx)
        return maybe_send_voice(kind, target, 文本)

    # ---- 内容类（图/语音/画图）----
    def 描述图片(self, url):
        """一张图 → 一句描述（看不出来返回空串）。"""
        from core.framework.media_process import describe_image
        return describe_image(url)

    def 描述视频(self, 路径, 要OCR=True, 最多字=160):
        """一段视频 → 文字描述。"""
        from core.framework.media_process import describe_video
        return describe_video(路径, want_ocr=要OCR, max_chars=最多字)

    def 画图(self, 提示词, 尺寸=None, 超时=None):
        """文生图。返回 (本地路径, 错误说明)，成功时错误为空串。"""
        from core.framework.media_process import draw_generate
        return draw_generate(提示词, size=尺寸, timeout=超时)

    def 文转语音(self, 文本):
        """合成一段语音，返回 mp3 路径；失败返回 None。"""
        from core.framework.media_process import tts_say
        return tts_say(文本)

    # ---- QQ 空间 / 签名 ----
    def 改签名(self, 文本):
        """改个性签名。"""
        from channels.message_channel import set_signature
        return set_signature(文本)

    def 发说说(self, 内容, 日常=False, 图片=None):
        """发一条空间说说。日常=True 走预授权老套路。"""
        from channels.message_channel import post_qzone
        return post_qzone(内容, routine=日常, images=图片)

    def 删说说(self, tid):
        """删一条空间说说。"""
        from channels.message_channel import delete_qzone
        return delete_qzone(tid)

    # ---- 身份 ----
    def 自己QQ(self):
        """她当前该以哪个号出面。"""
        from channels.message_channel import get_self_qq
        return get_self_qq()

    def 自己昵称(self):
        """她自己的 QQ 昵称。"""
        from channels.message_channel import get_self_nickname
        return get_self_nickname()

    # ---- 存取（补「取」，存已有）----
    def 取(self, 键, 默认=None):
        """读持久化存的值。没挂外部实现时从 数据/插件数据.json 读（扁平 kv）。"""
        if self._取:
            return self._取(键, 默认)
        try:
            import json, os
            try:
                from .runtime_state import 机器根 as _根
            except Exception:
                _根 = os.getcwd()
            路 = os.path.join(_根, "数据", "config", "插件数据.json")
            if not os.path.exists(路):
                return 默认
            with open(路, "r", encoding="utf-8") as f:
                书 = json.load(f) or {}
            return 书.get(str(键), 默认)
        except Exception:                          # noqa: BLE001
            return 默认

    def 挂取(self, 函):
        self._取 = 函

    # ---- 密钥（按功能名取，不用管存哪）----
    def 密钥(self, 名, 默认=""):
        """按功能名取一把密钥（生图 / 搜索 / 对话 / 自定义字段名）。

        同一把钩子（核心.框架.密钥.取密钥）：需要密钥的功能按名取，
        底层认的是 密钥配置.yaml 那几个字段。没配返回 `默认`（默认空串）。
        """
        from core.framework.secret import 取密钥
        return 取密钥(名, 默认)
