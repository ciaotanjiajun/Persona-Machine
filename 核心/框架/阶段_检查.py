#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""管线阶段：前置检查（唤醒 / 白名单 / 会话状态 / 限频 / 内容安全）。

对齐 AstrBot 的 WakingCheckStage / WhitelistCheckStage / SessionStatusCheckStage /
RateLimitStage / ContentSafetyCheckStage。这 5 个是「要不要处理这条消息」的关卡，
任何一个判「不处理」就截断（返回 None）。

真实判断逻辑后续从 对话大脑.handle_message 逐段搬进来（先立骨架、确定职责边界）。
"""
from __future__ import annotations

from .管线 import 阶段, 注册阶段


@注册阶段
class 唤醒检查(阶段):
    """要不要唤醒机器人（群里是否 @ 了她 / 是否私聊 / 是否指令）。不接就截断。"""
    def 跑(self, 事件):
        # TODO: 从 handle_message 的「读空气 / @识别 / 指令识别」段搬进来
        return 事件


@注册阶段
class 白名单检查(阶段):
    """群/私聊白名单 + 黑名单 + 权限。没权限就截断。"""
    def 跑(self, 事件):
        # TODO: 从 handle_message 的「无权看的群 / 不看的人」段搬进来
        return 事件


@注册阶段
class 会话状态检查(阶段):
    """会话整体是否启用（睡着/忙/暂停）。"""
    def 跑(self, 事件):
        # TODO: 从 handle_message 的「睡觉判断 / 忙碌判断」段搬进来
        return 事件


@注册阶段
class 限频检查(阶段):
    """频率限制（刷屏/催促合并）。"""
    def 跑(self, 事件):
        # TODO: 从 handle_message 的「同一句短时间又发 / bump」段搬进来
        return 事件


@注册阶段
class 内容安全检查(阶段):
    """内容安全（拦截不该处理的系统提示/好友系统消息）。"""
    def 跑(self, 事件):
        # TODO: 从 handle_message 的「is_friend_note 拦截」段搬进来
        return 事件
