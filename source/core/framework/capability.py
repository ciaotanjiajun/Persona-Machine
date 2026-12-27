#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扩展能力注册表：以稳定名字连接框架和可选扩展。"""

from contextvars import ContextVar
from typing import Any

能力表: dict = {}
_归属: dict = {}
_插件启用: dict = {}
_归属前缀 = {
    "记忆.": "记忆学习", "学习.": "记忆学习",
    "情绪.": "情绪引擎", "生活.": "生活现场",
    "好友.": "好友关系", "路线.": "动作路线", "动作.": "动作路线",
    "换装.": "换装皮肤", "网络.": "网络梗库", "梗.": "网络梗库",
    "冲浪.": "网络梗库", "定时任务.": "定时维护",
    "夜间维护.": "定时维护",
}
_当前插件 = ContextVar("扩展能力归属", default="")

_模块归属 = {
    "core.plugin.memory_learning.memory_learning": "memory_learning",
    "core.plugin.life_scene.life_scene": "life_scene",
    "core.plugin.emotion_engine.emotion_engine": "emotion_engine",
    "core.plugin.meme_bank.meme_bank": "meme_bank",
    "core.plugin.maintenance.maintenance": "maintenance",
    "core.plugin.friendships.friend_request": "friendships",
    "core.plugin.换装皮肤.换装皮肤": "换装皮肤",
    "core.plugin.action_routes.action_routes": "action_routes",
}


def 注册上下文(插件名: str):
    """返回归属上下文管理器，供加载器包住模块导入。"""
    from contextlib import contextmanager

    @contextmanager
    def _范围():
        token = _当前插件.set(str(插件名 or ""))
        try:
            yield
        finally:
            _当前插件.reset(token)
    return _范围()


def 插件状态(插件名: str, 启用: bool):
    _插件启用[str(插件名)] = bool(启用)


def 注册能力(名: str, 值: Any, 插件名: str = "") -> Any:
    """登记能力；优先使用显式归属，否则继承加载器的插件上下文。"""
    能力表[名] = 值
    owner = str(插件名 or "")
    if not owner:
        owner = next((n for p, n in sorted(_归属前缀.items(), key=lambda x: -len(x[0]))
                      if str(名).startswith(p)), "")
    if not owner:
        owner = _当前插件.get()
    if owner:
        _归属[名] = owner
    else:
        _归属.pop(名, None)
    return 值


def 取能力(名: str, 默认: Any = None) -> Any:
    owner = _归属.get(名)
    if owner and _插件启用.get(owner) is False:
        return 默认
    return 能力表.get(名, 默认)


def 有(名: str) -> bool:
    return 取能力(名) is not None


def 注销(前缀: str) -> int:
    删 = [k for k in 能力表 if k.startswith(前缀)]
    for k in 删:
        能力表.pop(k, None)
        _归属.pop(k, None)
    return len(删)


def 注销插件(插件名: str) -> int:
    owner = str(插件名)
    删 = [k for k, v in _归属.items() if v == owner]
    for k in 删:
        能力表.pop(k, None)
        _归属.pop(k, None)
    _插件启用[owner] = False
    return len(删)


def 能力清单(前缀: str = "") -> list:
    return sorted(k for k in 能力表 if k.startswith(前缀) and 取能力(k) is not None)
