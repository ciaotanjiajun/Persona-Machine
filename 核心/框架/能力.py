#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""能力注册表 —— 解耦「对话大脑」对具体插件的硬 import。

彻底解耦的核心机制：插件（情绪/记忆/日程/生活/网络…）把自己的函数「注册」进
这张全局表，对话大脑只按「能力名」取，取不到就用降级实现，不再 `import 核心.插件.X`。
这样插件就能真正拆出去、可插拔（停用/热重载/换实现都不影响框架）。

插件侧（模块加载时调一次）：
    from 核心.框架.能力 import 注册能力
    def situation(): ...
    注册能力("情绪.situation", situation)

框架侧（对话大脑/对话流程里）：
    from 核心.框架.能力 import 取能力
    _sit = 取能力("情绪.situation")           # 取不到返回 None
    _sit = 取能力("情绪.situation", 兜底)     # 取不到用兜底

能力命名约定：`<分类>.<名>`，如 情绪.feel / 记忆.add_memory / 日程.schedule_prompt。
用点号分层便于成组启停、面板展示。纯登记表，不做任何调度。
"""
from __future__ import annotations

from typing import Any

# 全局能力表：能力名 -> 可调用（函数/常量/对象都行）
能力表: dict = {}


def 注册能力(名: str, 值: Any) -> Any:
    """登记一个能力。重复登记以最后一次为准（热重载就靠这个换实现）。"""
    能力表[名] = 值
    return 值


def 取能力(名: str, 默认: Any = None) -> Any:
    """按能力名取。没有就返回 `默认`（不抛异常，让框架优雅降级）。"""
    return 能力表.get(名, 默认)


def 有(名: str) -> bool:
    """这个能力注册了没（用来判断某插件是否在跑）。"""
    return 名 in 能力表


def 注销(前缀: str) -> int:
    """按前缀成组注销（如 "情绪." 卸载情绪插件时清干净）。返回清掉个数。"""
    删 = [k for k in 能力表 if k.startswith(前缀)]
    for k in 删:
        能力表.pop(k, None)
    return len(删)


def 能力清单(前缀: str = "") -> list:
    """列出能力名（可按前缀过滤），给面板/调试用。"""
    return sorted(k for k in 能力表 if k.startswith(前缀))
