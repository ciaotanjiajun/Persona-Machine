#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""管线上下文 + 调度器 —— 照 AstrBot 的 PipelineContext + bootstrap。

`管线上下文` 串起一次消息处理要用的东西（配置、插件加载器、API 门面、发送器、
事件总线）。`管线` 负责按 `阶段顺序` 依次跑各阶段，谁返回 None 谁截断。

    管 = 管线(上下文)
    管.跑(事件)          # 一条消息从进到出，走完 9 个阶段

这替换掉原来 `handle_message` 里那条巨型 if-else 流程 —— 流程拆进各阶段，
插件钩子在「处理」阶段被调度。
"""
from __future__ import annotations

from .管线 import 已注册阶段, 阶段顺序


class 管线上下文:
    """一次消息处理的共享上下文。"""

    def __init__(self, 配置=None, 加载器=None, API=None, 总线=None, 发送=None):
        self.配置 = 配置 or {}
        self.加载器 = 加载器          # 插件加载器
        self.API = API                # 插件 API 门面
        self.总线 = 总线              # 事件总线
        self.发送 = 发送              # 发送器 (ctx, 回复) -> None


class 管线:
    """按阶段顺序跑一条消息。"""

    def __init__(self, 上下文: 管线上下文):
        self.上下文 = 上下文
        self.阶段们 = self._建阶段()

    def _建阶段(self):
        """按 阶段顺序 找到已注册的阶段类，实例化。"""
        按名 = {c.__name__: c for c in 已注册阶段}
        们 = []
        for 名 in 阶段顺序:
            类 = 按名.get(名)
            if 类 is not None:
                们.append(类(self.上下文))
        return 们

    def 跑(self, 事件):
        """依次跑各阶段。谁返回 None 谁截断（已处理完），全过则返回 None。"""
        当前 = 事件
        for 阶 in self.阶段们:
            当前 = 阶.跑(当前)
            if 当前 is None:
                return None
        return 当前

    def 阶段表(self):
        return [type(阶).__name__ for 阶 in self.阶段们]
