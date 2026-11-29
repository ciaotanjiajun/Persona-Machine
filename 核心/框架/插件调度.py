#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件调度器 —— 基础框架只管收发/会话/指令/人格/对话，其余都是插件扩展。

仿 AstrBot 的分层：核心是「消息收发 + 会话 + 指令 + 人格 + 对话」，其余（生活、
情绪、换装、日程、记忆、自定义动作、网络、定时维护）都是插件，挂在钩子上跑。

插件怎么写（放 核心/插件/<类别>/<名>.py，或任何地方，只要注册进来）：

    from 核心.框架.插件调度 import 注册, on_message, on_command, on_event

    @注册("我的插件", 优先级=50)
    class 我的插件:
        @on_message
        def 收到消息(self, ctx):
            '''每条消息都会过这里。ctx 是消息上下文（event/text/mtype/...）。
            返回 None = 不拦截，继续走下一个插件/基础对话；
            返回 dict = 拦截并直接用它当回复（含 text/images 等）。'''
            if "查天气" in (ctx.get("text") or ""):
                return {"text": "今天晴"}
            return None

        @on_command("天气")
        def 指令天气(self, ctx):
            '''只在用户发「天气」指令时触发。'''
            return {"text": "晴，25 度"}

        @on_event("notice")
        def 通知(self, ctx):
            '''非消息事件（入群/退群/戳一戳等）。'''
            return None

优先级：数字小的先跑（默认 50）。返回 dict 就短路（不再走后面的插件和基础对话），
返回 None 就传给下一个。基础对话（对话大脑）优先级最末，是「没有插件接才轮到它」。
"""
import importlib
import pkgutil

# 优先级约定：基础对话最末（没有插件接才轮到它）。
基础对话优先级 = 100


# ---------------------------------------------------------------- 钩子标记
def on_message(函):
    """标记「消息钩子」。"""
    函._插件钩子 = "message"
    return 函


def on_command(名):
    """标记「指令钩子」。@on_command("天气") 只在指令=天气 时触发。"""
    def 装饰(函):
        函._插件钩子 = "command"
        函._插件指令 = 名
        return 函
    return 装饰


def on_event(种):
    """标记「事件钩子」。@on_event("notice") 等。"""
    def 装饰(函):
        函._插件钩子 = "event"
        函._插件事件 = 种
        return 函
    return 装饰


# ---------------------------------------------------------------- 注册表
_插件们 = []      # [{"名", "优先级", "实例"}]


def 注册(名, 优先级=50):
    """类装饰器：把插件类注册进调度表。实例化一次、常驻。"""
    def 装饰(类):
        _插件们.append({"名": 名, "优先级": 优先级, "类": 类, "实例": 类()})
        _插件们.sort(key=lambda x: x["优先级"])
        return 类
    return 装饰


def 插件表():
    """当前注册的插件（按优先级排好）。"""
    return [(p["名"], p["优先级"]) for p in _插件们]


# ---------------------------------------------------------------- 调度
def _遍历钩子(种类, ctx, 指令=None, 事件种=None):
    """按优先级跑所有插件的某类钩子。谁返回 dict 就短路。"""
    for p in _插件们:
        实例 = p["实例"]
        for 属 in dir(实例):
            函 = getattr(实例, 属, None)
            if not callable(函) or not hasattr(函, "_插件钩子"):
                continue
            标 = 函._插件钩子
            if 标 == "message" and 种类 == "message":
                回 = 函(ctx)
            elif 标 == "command" and 种类 == "command" and 函._插件指令 == 指令:
                回 = 函(ctx)
            elif 标 == "event" and 种类 == "event" and 函._插件事件 == 事件种:
                回 = 函(ctx)
            else:
                continue
            if isinstance(回, dict):
                return 回
    return None


def 调消息(ctx):
    """消息进来：先跑插件 message 钩子，谁接谁回；没人接返回 None（让基础对话接）。"""
    return _遍历钩子("message", ctx)


def 调指令(指令, ctx):
    """指令消息：跑插件 command 钩子。"""
    return _遍历钩子("command", ctx, 指令=指令)


def 调事件(事件种, ctx):
    """非消息事件：跑插件 event 钩子。"""
    return _遍历钩子("event", ctx, 事件种=事件种)


# ---------------------------------------------------------------- 自动发现/加载
def 载入插件目录(目录):
    """扫 插件/ 下每个子目录，import 其里的 .py（模块顶层 @注册 会自动登记）。"""
    import os
    已载 = []
    for 子 in sorted(os.listdir(目录)) if os.path.isdir(目录) else []:
        子路 = os.path.join(目录, 子)
        if not os.path.isdir(子路) or 子.startswith(("_", ".")):
            continue
        for 信息 in pkgutil.iter_modules([子路]):
            if 信息.name.startswith("_"):
                continue
            try:
                importlib.import_module("核心.插件.%s.%s" % (子, 信息.name))
                已载.append("%s.%s" % (子, 信息.name))
            except Exception as e:          # noqa: BLE001 —— 单个插件坏了不拖垮整体
                import sys
                print("[插件] %s.%s 加载失败：%s" % (子, 信息.name, e), file=sys.stderr)
    return 已载
