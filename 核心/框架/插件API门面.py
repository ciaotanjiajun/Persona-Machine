#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件 API 门面 —— 照 AstrBot 的 astrbot/api。插件调它，不直接摸底层。

加载器把这门面注入到每个插件的 `self.API`。插件里：

    self.API.发消息(ctx, "收到")     # 回消息
    self.API.配置()                  # 取配置
    self.API.日志("xxx")             # 记日志
    self.API.总线.发("某事件", {})    # 发事件

门面把「底层怎么发消息/怎么取配置」藏起来，插件只管用。底层函数由外部
（对话大脑/消息通道）在启动时注入进来，这样插件不依赖具体平台/通道。
"""
from __future__ import annotations

from typing import Callable, Optional


class 插件API门面:
    """给插件的统一接口。底层动作由外部注入（发送器/配置器/日志器）。"""

    def __init__(self, 事件总线=None):
        self.总线 = 事件总线
        self._发送: Optional[Callable] = None       # 发消息 (ctx, 回复dict|str) -> None
        self._配置: Optional[Callable] = None       # 取配置 () -> dict
        self._日志: Optional[Callable] = None       # 记日志 (级别, 文本) -> None
        self._存: Optional[Callable] = None         # 持久化 (键, 值) -> None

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
        if self._存:
            self._存(键, 值)

    def 发事件(self, 事件种, 载荷=None):
        if self.总线:
            self.总线.发(事件种, 载荷)
