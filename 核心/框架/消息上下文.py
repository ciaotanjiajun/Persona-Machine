#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""消息上下文 —— 一条消息从进到出，各阶段共享的状态容器。

重构 handle_message 的关键：它那 3577 行里散落的局部变量（text/at_me/to_me/
_ph/_is_cmd/quote_id…）互相交织传递。把它们收进一个 `消息上下文` 对象，阶段链
（管线）各阶段读写它，替代原来函数内的局部变量传递。

阶段写完后，handle_message 拆成一组「阶段.跑(消息上下文)」，数据靠这个对象流。
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Optional, ClassVar


class _哨兵:
    """区分「字段值为 None」和「没这个字段」。"""
    def __repr__(self):
        return "<MISSING>"


_MISSING = _哨兵()


@dataclass
class 消息上下文:
    """一条消息的完整处理状态。字段对齐 handle_message 里的关键局部变量。"""

    # ---- 原始事件与解析 ----
    事件: dict = field(default_factory=dict)      # 原始 OneBot 事件
    信号量: Any = None                            # sem（发送节流）
    post_type: str = ""
    mtype: str = ""                               # group / private
    raw: Any = None                               # 原始 message（段/CQ）
    text: str = ""                                # 正文（segments_text 后）
    uid: str = ""                                 # user_id
    self_id: str = ""                             # 机器人自己
    gid: str = ""                                 # group_id（群才有）
    target_id: str = ""                           # 私聊对象/群
    quote_id: str = ""                            # 引用消息 id
    nickname: str = ""                            # 发言者名片/昵称
    is_owner: bool = False                        # 是否主人
    is_admin: bool = False                        # 是否管理员

    # ---- 媒体（预处理填）----
    images: list = field(default_factory=list)
    videos: list = field(default_factory=list)
    sticker_urls: list = field(default_factory=list)
    files: list = field(default_factory=list)
    voices: list = field(default_factory=list)
    语音文字: str = ""
    图片描述: str = ""

    # ---- 唤醒/判断（唤醒检查、会话状态填）----
    at_me: bool = False                           # 真被 @
    quote_me: bool = False                        # 引用了她
    to_me: bool = False                           # 必回（= at_me）
    at_follow: bool = False                       # 光杆 @ 后接着问
    at_blank: bool = False                        # 只 @ 不说话
    _prev_ask: str = ""                           # 先问问题再 @
    _media_ask: bool = False                      # 先发图再 @
    _is_cmd: bool = False                         # 是否主人指令
    该接: bool = False                            # 读空气结论：要不要接
    该接理由: str = ""                            # 为什么接（_irt_hint 等）

    # ---- 会话状态（会话状态检查填）----
    phase: str = ""                               # sleep / busy / idle
    wind_down: bool = False
    _busy_now: bool = False
    quiet: bool = False                           # 睡/忙/收尾，别读空气

    # ---- 归档/记忆 ----
    已归档: bool = False

    # ---- 媒体描述（预处理填，喂给 LLM）----
    image_text: str = ""
    video_note: str = ""
    voice_note: str = ""
    fwd_text: str = ""
    saved_files: list = field(default_factory=list)
    saved_images: list = field(default_factory=list)

    # ---- 打断/跟进状态 ----
    my_epoch: Any = None
    interject: bool = False
    _prev_speaker: str = ""
    _ep_key: str = ""

    # ---- 处理结果 ----
    需LLM: bool = False
    回复: Optional[dict] = None                   # 插件/LLM 产出的回复

    # ---- 工具 ----
    def 取(self, 键, 默认=None):
        return getattr(self, 键, 默认)

    # dict 风格别名：插件常写 ctx.get("文本") / ctx["uid"]，给它兼容。
    # 键名做一层别名映射（中文键 → 实际字段），取不到再退回属性名。
    _别名: ClassVar[dict] = {
        "文本": "text", "text": "text", "text_": "text",
        "用户": "nickname", "谁": "nickname", "nickname": "nickname",
        "user_id": "uid", "uid": "uid", "qid": "uid", "QQ": "uid",
        "群": "gid", "群号": "gid", "group_id": "gid", "gid": "gid",
        "群名": "gname", "gname": "gname",
        "sub_type": "sub_type", "notice_type": "notice_type", "post_type": "post_type",
        "类型": "mtype", "mtype": "mtype",
        "会话": "_ep_key", "session": "_ep_key", "event_key": "_ep_key",
    }

    def get(self, 键, 默认=None):
        别 = self._别名.get(键, 键)
        值 = getattr(self, 别, _MISSING)
        if 值 is _MISSING:
            # OneBot 事件专属键（sub_type/notice_type/…）从原始事件取
            值 = (self.事件 or {}).get(别, _MISSING)
        return 默认 if 值 is _MISSING else 值

    def __getitem__(self, 键):
        值 = self.get(键, _MISSING)
        if 值 is _MISSING:
            raise KeyError(键)
        return 值

    def __contains__(self, 键):
        return self.get(键, _MISSING) is not _MISSING

    def keys(self):
        return [f.name for f in fields(self)]

    def 设(self, 键, 值):
        setattr(self, 键, 值)
        return self

    @classmethod
    def 从事件(cls, 事件, 信号量=None):
        """从 OneBot 事件粗解析出上下文骨架（细节由各阶段补）。"""
        from .对话大脑 import segments_text        # 复用现有解析
        from .配置加载 import is_admin
        ctx = cls()
        ctx.事件 = 事件 or {}
        ctx.信号量 = 信号量
        ctx.post_type = str(事件.get("post_type") or "")
        ctx.mtype = str(事件.get("message_type") or "")
        ctx.raw = 事件.get("message")
        ctx.text = segments_text(ctx.raw) if ctx.raw is not None else ""
        ctx.uid = str(事件.get("user_id") or "")
        ctx.self_id = str(事件.get("self_id") or "")
        ctx.gid = str(事件.get("group_id") or "")
        ctx.target_id = str(事件.get("target_id") or "")
        ctx.quote_id = str(事件.get("message_id") or "")
        ctx.nickname = ((事件.get("sender") or {}).get("card")
                        or (事件.get("sender") or {}).get("nickname") or "")
        # 主人判定必须从 owners 名单来（2026-11-30 用户：「我发菜单说我没权限」——
        # ctx.is_owner 永远是默认 False，插件里那句 if ctx.is_owner 永远走 else）。
        # 按 (平台, 号) 锁定：同一个人在 QQ/B站/抖音是不同号，不标平台会认错人。
        from .配置加载 import _事件台
        ctx.is_owner = is_admin(ctx.uid, _事件台(事件)) if ctx.uid else False
        return ctx
