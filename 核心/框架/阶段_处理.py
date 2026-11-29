#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""管线阶段：预处理 / 处理 / 结果装饰 / 发送。

对齐 AstrBot 的 PreProcessStage / ProcessStage / ResultDecorateStage / RespondStage。

  预处理   : 归档、媒体（图/语音/视频/文件）落地取描述、合并转发展开、正文抽取
  处理     : ★核心★ 跑插件钩子（谁返回 dict 谁短路），没人接就交给 LLM（对话大脑）
  结果装饰 : 回复加前缀、表情包、语音、分片
  发送     : 真正发出去

「处理」阶段是插件化的核心 —— 插件钩子在这里被调度，这就是「可插拔」的落点。
"""
from __future__ import annotations

from .管线 import 阶段, 注册阶段


@注册阶段
class 预处理(阶段):
    """归档 + 媒体落地 + 正文抽取。把事件整理成「干净的对话上下文」。"""
    def 跑(self, 事件):
        # TODO: 从 handle_message 的「归档 record / describe_voice / describe_video /
        #       OCR / 合并转发展开 / _real_words / _strip_my_mentions」段搬进来
        return 事件


@注册阶段
class 处理(阶段):
    """★核心★ 插件钩子调度 + LLM 兜底。

    先按优先级跑插件钩子（message/command/event），谁返回 dict 谁短路当回复；
    全 None 就交给基础对话（对话大脑/LLM）生成回复。
    """
    def 跑(self, 事件):
        加载器 = getattr(self.上下文, "加载器", None)
        if 加载器 is None:
            return 事件
        ctx = 事件 if isinstance(事件, dict) else {}
        # 1. 插件钩子（谁接谁短路）
        指令 = ctx.get("指令")
        if 指令:
            回 = 加载器.调指令(指令, ctx)
        else:
            回 = 加载器.调消息(ctx)
        if isinstance(回, dict):
            事件["回复"] = 回
            return 事件
        # 2. 没人接 → 交给 LLM（对话大脑）。这里只标记，真正 LLM 调用由发送前的
        #    「结果装饰」或外部对话大脑接入（保留现有 agent_turn 逻辑）。
        事件["需LLM"] = True
        return 事件


@注册阶段
class 结果装饰(阶段):
    """给回复加前缀/表情/语音/分片等。"""
    def 跑(self, 事件):
        # TODO: 从 handle_message 的「reply_like_human / 分片队列 / 表情 / 语音」段搬进来
        return 事件


@注册阶段
class 发送(阶段):
    """把回复真正发出去。发完截断（返回 None）。"""
    def 跑(self, 事件):
        发送器 = getattr(self.上下文, "发送", None)
        回复 = 事件.get("回复") if isinstance(事件, dict) else None
        if 发送器 and 回复:
            发送器(事件, 回复)
        return None     # 发完就到此为止
