#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件钩子 —— 照 AstrBot 的 handler/filter，标记插件方法「什么时候被调用」。

from __future__ import annotations
加载器（插件加载器.py）在实例化插件时，把这些标记好的方法收进「钩子索引」，
按消息/指令/事件分桶，调度时直接查桶，不再靠 dir() 反射（快、准）。

钩子方法签名统一 `def 方法(self, ctx)`，返回：
  - None / 不返回 : 不拦截，继续走下一个插件 / 基础对话
  - dict          : 拦截，直接当回复（含 text / images / 等）
  - 其他          : 视为不拦截（保持简单）

可用钩子：
  @on_message              每条消息都过
  @on_command("天气")      指令 = 天气 时触发
  @on_event("notice")      非消息事件（入群/戳一戳/通知等）
  @on_event("*")           任意事件
"""


def on_message(函):
    """消息钩子：每条消息都调用。"""
    函._插件钩子 = "message"
    return 函


def on_command(名: str, 敏感: bool = False):
    """指令钩子：只在用户指令命中 `名` 时调用。

    敏感=True 表示这条指令对外有不可逆影响（发说说/删数据等），
    框架会拦一道安全门：配置默认关 + 开了要主人二次确认 + 全量留痕。
    敏感性由插件自己声明，框架不硬编码哪些指令敏感。
    """
    def 装饰(函):
        函._插件钩子 = "command"
        函._插件指令 = 名
        if 敏感:
            函._插件敏感 = True
        return 函
    return 装饰


def on_event(种: str = "*"):
    """事件钩子：非消息事件。`*` 匹配任意事件种。"""
    def 装饰(函):
        函._插件钩子 = "event"
        函._插件事件 = 种
        return 函
    return 装饰


def 收钩子(实例) -> dict:
    """扫一个插件实例的钩子方法，按种类分桶返回。

    返回 {"message": [方法...], "command": {指令: [方法...]}, "event": {事件种: [方法...]}}
    只收插件实例自己定义的方法（含继承的、但要带 _插件钩子 标记）。
    """
    桶 = {"message": [], "command": {}, "event": {}}
    for 属 in dir(实例):
        if 属.startswith("_"):
            continue
        函 = getattr(实例, 属, None)
        if not callable(函) or not hasattr(函, "_插件钩子"):
            continue
        标 = 函._插件钩子
        if 标 == "message":
            桶["message"].append(函)
        elif 标 == "command":
            桶["command"].setdefault(函._插件指令, []).append(函)
        elif 标 == "event":
            桶["event"].setdefault(函._插件事件, []).append(函)
    return 桶
