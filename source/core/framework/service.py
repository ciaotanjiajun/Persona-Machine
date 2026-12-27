#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扩展后台服务注册表：服务有归属、可停止、可在插件重载后重启。"""

import threading
from contextvars import ContextVar
from typing import Callable

服务表: dict = {}
_当前插件 = ContextVar("扩展服务归属", default="")
_插件启用: dict[str, bool] = {}
_当前服务 = ContextVar("扩展服务停止事件", default=None)
_服务归属 = {
    "好友.": "好友关系", "定时任务.": "定时维护", "夜间维护.": "定时维护",
    "生活.": "生活现场", "学习.": "记忆学习", "梗.": "网络梗库",
}


def 插件状态(插件名: str, 启用: bool):
    _插件启用[str(插件名)] = bool(启用)


def 继续运行() -> bool:
    event = _当前服务.get()
    return bool(event is None or not event.is_set())


def 等待(秒: float) -> bool:
    """等待服务周期；返回 False 表示插件已停用，可立即退出循环。"""
    event = _当前服务.get()
    if event is None:
        import time
        time.sleep(max(0.0, float(秒)))
        return True
    return not event.wait(max(0.0, float(秒)))


def 注册上下文(插件名: str):
    from contextlib import contextmanager

    @contextmanager
    def _范围():
        token = _当前插件.set(str(插件名 or ""))
        try:
            yield
        finally:
            _当前插件.reset(token)
    return _范围()


def 注册服务(名: str, 函: Callable, 线程名: str = "", 插件名: str = "") -> Callable:
    # 归属顺序跟 能力.注册能力 对齐：显式插件名 → 前缀表 → 当前注册上下文 → 函数所在模块。
    # （任务78：上下文会被提前 import 的链路跑偏——生活.goal 曾被记成 好友关系）
    owner = str(插件名 or "")
    if not owner:
        owner = next((n for p, n in sorted(_服务归属.items(), key=lambda x: -len(x[0]))
                      if str(名).startswith(p)), "")
    if not owner:
        owner = str(_当前插件.get() or "")
    if not owner:
        模块 = str(getattr(函, "__module__", "") or "")
        if 模块.startswith("core.plugin."):
            owner = 模块.split(".")[2]
    old = 服务表.get(名)
    if old:
        old["停止"].set()
    服务表[名] = {"函": 函, "线程名": 线程名 or 名, "插件": owner,
                  "停止": threading.Event(), "线程": None, "已起": False}
    return 函


def 登记远程(名: str, 线程名: str, 插件名: str):
    """宿主进程里的服务在主进程这边只登记（线程跑在宿主里）。"""
    old = 服务表.get(名)
    if old:
        old["停止"].set()
    服务表[名] = {"函": None, "线程名": 线程名 or 名, "插件": str(插件名),
                  "停止": threading.Event(), "线程": None, "已起": True, "远程": True}


def 停用插件(插件名: str) -> int:
    n = 0
    for item in 服务表.values():
        if item["插件"] == str(插件名) and not item["停止"].is_set():
            item["停止"].set()
            n += 1
    return n


def 拉起(名: str) -> bool:
    item = 服务表.get(名)
    if not item or item["已起"] or item.get("函") is None:
        return False
    if item["插件"] and _插件启用.get(item["插件"]) is False:
        return False
    item["停止"].clear()

    def _跑():
        token = _当前服务.set(item["停止"])
        try:
            item["函"]()
        finally:
            _当前服务.reset(token)
            item["已起"] = False

    t = threading.Thread(target=_跑, daemon=True, name=item["线程名"])
    item["线程"] = t
    item["已起"] = True
    t.start()
    return True


def 拉起全部() -> int:
    return sum(1 for 名 in list(服务表) if 拉起(名))


def 服务清单() -> list:
    return [{"名": k, "线程名": v["线程名"], "插件": v["插件"], "已起": v["已起"]}
            for k, v in 服务表.items()]
