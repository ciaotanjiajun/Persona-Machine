#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件基类 —— 照 AstrBot 的 Star / StarMetadata，每个插件继承它。

一个插件 = 一个继承 `插件` 的类，用 `@注册插件` 登记，用 `@on_message` 等钩子
挂上消息/指令/事件处理。框架的加载器负责扫 `核心/插件/`、import、实例化、
按优先级调度。插件本身不管消息怎么来、怎么发，只管「收到什么 → 回什么」。

    from 核心.框架.插件基类 import 插件
    from 核心.框架.插件注册 import 注册插件
    from 核心.框架.钩子 import on_message, on_command

    @注册插件(名="天气", 作者="伊蕾娜", 简介="查天气", 版本="1.0", 优先级=40)
    class 天气(插件):
        @on_message
        def 收到(self, ctx):
            if "天气" in ctx.text:
                return {"text": "晴"}
            return None

元数据（name/author/desc/version）对齐 AstrBot 的 StarMetadata，便于面板/帮助列插件。
优先级数字小的先跑（默认 50），基础对话最末。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class 插件元数据:
    """插件元数据（对齐 AstrBot 的 StarMetadata）。"""
    名: str = ""                 # 插件名
    作者: str = ""               # 作者
    简介: str = ""               # 一句话简介
    版本: str = ""               # 版本
    仓库: str = ""               # 仓库地址（可空）
    优先级: int = 50             # 调度优先级，小的先跑
    保留: bool = False           # 是否核心保留插件（框架自带）
    模块路径: str = ""           # import 路径，如 核心.插件.生活.今日运势
    目录名: str = ""             # 所在插件目录名
    实例: Any = None             # 插件类实例（加载后填）
    启用: bool = True            # 是否启用（可热停）


class 插件:
    """插件基类。子类用 @on_message / @on_command / @on_event 挂钩子。

    留了 3 个生命周期钩子：载入时 `当载入()`、卸载时 `当卸载()`、每轮配置刷新
    `当配置(配置)`。不需要就不覆盖。
    """

    def __init__(self):
        self.元数据 = 插件元数据()
        self.API = None            # 加载器注入的插件 API 门面（发消息/取配置等）

    # ---- 生命周期（可选覆盖）----
    def 当载入(self):
        """插件被加载、实例化后调用一次。"""
        pass

    def 当卸载(self):
        """插件被卸载/热重载前调用。清理资源。"""
        pass

    def 当配置(self, 配置):
        """配置刷新时调用。"""
        pass

    # ---- 便捷方法（委托 API 门面，由加载器注入）----
    @property
    def 配置(self):
        return self.API.配置() if self.API else {}
