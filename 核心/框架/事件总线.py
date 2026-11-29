#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""事件总线 —— 照 AstrBot 的 event_bus。插件间、平台间的事件解耦分发。

插件可以「发」事件，别的插件「订」事件。和消息钩子不同：钩子是「消息怎么回」，
事件总线是「发生了某件事，谁关心谁响应」（如：日程到了 → 记账插件记一条；
好感变了 → 通知插件发个提示）。

    总线 = 事件总线()
    总线.订阅("日程到点", 我的处理)
    总线.发("日程到点", {"名": "喝水"})

处理返回值被忽略（事件是广播，不是请求应答）。一个处理出错不拖垮其他订阅者。
"""
from __future__ import annotations

import sys
from collections import defaultdict
from typing import Callable


class 事件总线:
    """简单发布/订阅事件总线。"""

    def __init__(self):
        self._订 = defaultdict(list)      # 事件种 -> [处理...]

    def 订阅(self, 事件种: str, 处理: Callable):
        """订阅一个事件种。"""
        self._订[事件种].append(处理)
        return 处理                       # 可当装饰器用

    def 退订(self, 事件种: str, 处理: Callable):
        if 处理 in self._订.get(事件种, []):
            self._订[事件种].remove(处理)

    def 发(self, 事件种: str, 载荷=None):
        """广播一个事件给所有订阅者。"""
        for 处理 in list(self._订.get(事件种, [])) + list(self._订.get("*", [])):
            try:
                处理(载荷)
            except Exception as e:        # noqa: BLE001 —— 单个订阅者坏了不拖垮广播
                print("[事件总线] %s 处理出错：%s" % (事件种, e), file=sys.stderr)

    def 订阅表(self):
        return {种: len(函s) for 种, 函s in self._订.items()}
