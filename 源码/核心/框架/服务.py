#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务注册表 —— 让插件声明「我有后台服务（常驻线程）」，启动器扫描拉起。

和 能力.py 同构的解耦机制：插件模块加载时把自己的后台循环函数「注册」进来，
启动入口按名拉线程，不再 `from 核心.插件.X import y_loop` 硬 import。
这样拆仓后，插件仓库里的服务也能被启动器发现并拉起。

插件侧（模块加载时调一次）：
    from 核心.框架.服务 import 注册服务
    def auto_loop():
        while True: ...
    注册服务("定时任务.auto", auto_loop, 名字="auto-tasks")

启动器侧（启动入口）：
    from 核心.框架.服务 import 拉起全部
    拉起全部()          # 把所有已注册服务各开一个守护线程

服务 = 一个「无参、常驻循环」的函数。名字用于线程名（好排查）。
"""
from __future__ import annotations

from typing import Callable

# 全局服务表：服务名 -> {"函": 可调用, "线程名": str, "已起": bool}
服务表: dict = {}


def 注册服务(名: str, 函: Callable, 线程名: str = "") -> Callable:
    """登记一个后台服务。重复登记以最后一次为准（热重载换实现）。"""
    服务表[名] = {"函": 函, "线程名": 线程名 or 名, "已起": False}
    return 函


def 拉起(名: str) -> bool:
    """拉起一个已注册服务（开守护线程）。已起过就跳过。返回是否真的开了。"""
    项 = 服务表.get(名)
    if not 项 or 项["已起"]:
        return False
    import threading
    threading.Thread(target=项["函"], daemon=True, name=项["线程名"]).start()
    项["已起"] = True
    return True


def 拉起全部() -> int:
    """把所有已注册服务各开一个守护线程。返回拉起个数。"""
    n = 0
    for 名 in list(服务表):
        if 拉起(名):
            n += 1
    return n


def 服务清单() -> list:
    """列出已注册服务（给面板/调试）。"""
    return [{"名": k, "线程名": v["线程名"], "已起": v["已起"]}
            for k, v in 服务表.items()]
