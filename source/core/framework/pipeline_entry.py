#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""管线入口 —— 消息流入口，跑「对话流程」的 6 个阶段方法。

from __future__ import annotations
彻底重构后，handle_message 的巨型流程拆成 6 个阶段方法（对话流程.py）：
    阶段_事件分流 → 阶段_预处理 → 阶段_判断接否 → 阶段_指令处理
                 → 阶段_消息钩子 → 阶段_LLM回复
每个返回 True=继续、False=已处理/截断。这里把 OneBot event 包成 消息上下文，
按序跑这 6 个阶段（替代原 handle_message）。

「阶段_消息钩子」是 @on_message 插件的落点：非指令的普通消息先过它，
插件可拦截/改写，返回 dict 短路；没人接才走 LLM。

    走管线(event, sem)     # 替代 直接调 handle_message
"""

from .message_context import 消息上下文
from .dialogue_flow import (
    阶段_事件分流, 阶段_预处理, 阶段_判断接否, 阶段_指令处理,
    阶段_消息钩子, 阶段_LLM回复,
)

# 阶段链：按序跑，谁返回 False 谁截断（已处理完）
_阶段链 = [
    阶段_事件分流,
    阶段_预处理,
    阶段_判断接否,
    阶段_指令处理,
    阶段_消息钩子,
    阶段_LLM回复,
]


def 走管线(event, sem):
    """消息流入口：把 event 包成消息上下文，依次跑 6 个阶段。"""
    if not isinstance(event, dict):
        event = dict(event) if event else {}
    try:
        ctx = 消息上下文.从事件(event, sem)
    except Exception:                       # noqa: BLE001 —— 解析失败就当普通消息
        ctx = 消息上下文()
        ctx.事件 = event
        ctx.信号量 = sem
    for 阶段 in _阶段链:
        try:
            _ret = 阶段(ctx)
            if not _ret:
                return None                 # 这条处理完了（或不接）
        except Exception:                   # noqa: BLE001 —— 单阶段出错不拖垮整条
            import traceback
            from .dialogue_flow import _脑
            try:
                _脑().log("[管线] %s 阶段出错：%s" % (阶段.__name__,
                                                    traceback.format_exc()))
            except Exception:               # noqa: BLE001
                pass
            return None
    return None
