#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""消息处理管线 —— 照 AstrBot 的 core/pipeline。

把 `handle_message` 那个巨型流程，拆成一条「阶段链」，每个阶段做一小段事，
按顺序跑完。这正是 AstrBot 的做法（9 个 Stage 依次 process）。

阶段（对齐 AstrBot 的 stage_order）：
  唤醒检查 → 白名单 → 会话状态 → 限频 → 内容安全 → 预处理 → 处理(插件/LLM) → 结果装饰 → 发送

每个阶段是一个 `阶段` 子类，实现 `跑(事件)`：
  - 返回 None           : 不往下走了（这阶段已经处理/拦截掉了）
  - 返回 事件(或原样)     : 继续走下一个阶段

插件钩子在「处理」阶段被调度（谁返回 dict 谁短路），其余阶段是框架自带的检查。
"""
from __future__ import annotations

import abc

# 已注册的阶段类列表（按注册顺序 = 执行顺序）
已注册阶段: list = []


def 注册阶段(类):
    """装饰器：登记一个阶段类。"""
    已注册阶段.append(类)
    return 类


class 阶段(abc.ABC):
    """管线的一个阶段。子类实现 `跑(事件)`。"""

    def __init__(self, 上下文=None):
        self.上下文 = 上下文          # 管线上下文（配置/加载器/API…）

    def 初始化(self, 上下文):
        self.上下文 = 上下文

    @abc.abstractmethod
    def 跑(self, 事件):
        """处理一个消息事件。返回 None=截断，返回事件=继续下一段。"""
        raise NotImplementedError


# 阶段执行顺序（对齐 AstrBot STAGES_ORDER）
阶段顺序 = [
    "唤醒检查",
    "白名单检查",
    "会话状态检查",
    "限频检查",
    "内容安全检查",
    "预处理",
    "处理",        # ← 插件钩子 + LLM 在这里
    "结果装饰",
    "发送",
]
