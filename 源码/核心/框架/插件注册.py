#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件注册器 —— 照 AstrBot 的 register / star_registry / star_map。

`@注册插件(...)` 是类装饰器：把插件类登记进全局 `插件注册表` / `插件映射`，
填好元数据。加载器（插件加载器.py）负责真正 import、实例化、注入 API。

    from 核心.框架.插件注册 import 注册插件

    @注册插件(名="天气", 简介="查天气", 优先级=40)
    class 天气(插件):
        ...

注册表按优先级排序。`插件映射` 以「模块路径」为 key，便于热重载定位。
"""
from __future__ import annotations

from typing import Optional

from .插件基类 import 插件元数据

# 全局注册表：list[插件元数据]，按优先级排序。对齐 AstrBot 的 star_registry。
插件注册表: list = []

# key = 模块路径（如 核心.插件.生活.今日运势），value = 插件元数据。对齐 star_map。
插件映射: dict = {}


def 注册插件(
    名: Optional[str] = None,
    作者: str = "",
    简介: str = "",
    版本: str = "",
    仓库: str = "",
    优先级: int = 50,
    保留: bool = False,
):
    """类装饰器：注册一个插件类。名缺省用类名。"""
    def 装饰(类):
        模块路径 = 类.__module__
        目录名 = ""
        if 模块路径.startswith("核心.插件."):
            段 = 模块路径.split(".")
            if len(段) >= 3:
                目录名 = 段[2]
        元 = 插件元数据(
            名=名 or 类.__name__,
            作者=作者,
            简介=简介,
            版本=版本,
            仓库=仓库,
            优先级=优先级,
            保留=保留,
            模块路径=模块路径,
            目录名=目录名,
        )
        # 记「类」，实例化交给加载器（那时 API 门面才注入得进去）
        元.实例 = 类
        插件注册表.append(元)
        插件注册表.sort(key=lambda x: x.优先级)
        插件映射[模块路径] = 元
        return 类
    return 装饰


def 按模块清理(模块路径: str):
    """清掉某模块的所有注册条目（热重载前调，避免 reload 后重复登记）。

    注意原地修改（不重新绑定 插件注册表），否则别处 `from ... import 插件注册表`
    拿到的还是旧列表，reload 新登记的条目它们看不见。
    """
    留 = [元 for 元 in 插件注册表 if 元.模块路径 != 模块路径]
    插件注册表[:] = 留
    插件映射.pop(模块路径, None)


def 查插件(名或路径: str) -> Optional[插件元数据]:
    """按插件名或模块路径查元数据。"""
    for 元 in 插件注册表:
        if 元.名 == 名或路径 or 元.模块路径 == 名或路径:
            return 元
    return 插件映射.get(名或路径)


def 插件清单() -> list:
    """列所有已注册插件的元数据（按优先级）。"""
    return list(插件注册表)
