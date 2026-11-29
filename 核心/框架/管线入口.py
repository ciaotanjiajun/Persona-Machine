#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""管线入口 —— 把消息流接进管线，但「处理」阶段先委托给现有 handle_message。

这是「彻底重构」的第 1 步（零风险地基）：管线已经接管消息流，但核心处理仍由
现有 `对话大脑.handle_message` 完成，行为完全不变。之后每一步把 handle_message
的一段逻辑搬进某个阶段、或把一处硬编码插件调用改成钩子，搬一步真机测一步。

    走管线(event, sem)     # 替代 直接调 handle_message

「处理」委托由外部注入（避免 对话大脑 ↔ 管线 循环依赖）：
    挂处理器(handle_message)
"""
from __future__ import annotations

from typing import Callable, Optional

from .管线调度 import 管线, 管线上下文

# 真正的处理函数（对话大脑.handle_message），由外部注入
_处理函数: Optional[Callable] = None

# 一条跑好的管线（懒建、复用）
_管 = None


def 挂处理器(函):
    """注入「处理」阶段要委托的函数（=现有 handle_message）。"""
    global _处理函数
    _处理函数 = 函


class _委托处理:
    """「处理」阶段：直接调现有 handle_message（保持行为不变）。

    不注册进 管线.已注册阶段 —— 它是「桥」，搬完逻辑后会被真正的 处理 阶段取代。
    """

    def __init__(self, 上下文=None):
        self.上下文 = 上下文

    def 跑(self, 事件):
        if _处理函数 and isinstance(事件, dict):
            _处理函数(事件, 事件.get("_信号量"))
        return None     # handle_message 自己管发送，到此为止


def 走管线(event, sem):
    """消息流入口：跑管线。当前「处理」阶段委托给 handle_message。"""
    global _管
    if _管 is None:
        # 触发各阶段注册（@注册阶段 装饰器在 import 时登记）
        from . import 阶段_检查, 阶段_处理
        _ = (阶段_检查, 阶段_处理)   # 仅触发注册
        上下文 = 管线上下文()
        _管 = 管线(上下文)
        # 用「委托处理」顶替默认的 处理 阶段（保持行为 = 现在）
        for i, 阶 in enumerate(_管.阶段们):
            if type(阶).__name__ == "处理":
                _管.阶段们[i] = _委托处理(上下文)
                break
    if not isinstance(event, dict):
        event = dict(event) if event else {}
    event["_信号量"] = sem
    # 前面的检查阶段先空转透传（逻辑后续搬进来），到「委托处理」时调 handle_message
    return _管.跑(event)
