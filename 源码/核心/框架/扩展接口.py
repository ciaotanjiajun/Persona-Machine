#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件扩展接口：插件以稳定名字发布能力，其他模块通过本接口消费。"""

from types import SimpleNamespace

_导出表: dict[str, dict] = {}
_启用表: dict[str, bool] = {}
_代理缓存: dict[str, object] = {}
_模块入口: dict[str, str] = {}


def 绑定模块(插件名: str, 模块路径: str):
    _模块入口[str(插件名)] = str(模块路径)


def 发布(插件名: str, 命名空间: dict):
    """发布插件导出；直接对象引用保留原有状态容器语义。"""
    _导出表[str(插件名)] = {k: v for k, v in 命名空间.items()
                         if not k.startswith("__")}


def 设置启用(插件名: str, 启用: bool):
    _启用表[str(插件名)] = bool(启用)


def 导出(插件名: str, 名称: str, 默认=None):
    名 = str(插件名)
    if _启用表.get(名) is False:
        return 默认
    return _导出表.get(名, {}).get(str(名称), 默认)


def _猜模块路径(插件名: str) -> str:
    """加载器没绑定入口时按「目录名=插件名」的惯例自己找，别让调用方全断。"""
    import importlib.util
    for 路径 in ("核心.插件.%s.%s" % (插件名, 插件名), "核心.插件.%s" % 插件名):
        try:
            if importlib.util.find_spec(路径) is not None:
                return 路径
        except Exception:                            # noqa: BLE001
            pass
    return ""


class _模块代理:
    def __init__(self, 插件名):
        object.__setattr__(self, "_插件名", str(插件名))

    def __getattr__(self, 名):
        import importlib
        from 核心.框架.能力 import _插件启用
        插件名 = self._插件名
        if _启用表.get(插件名) is False or _插件启用.get(插件名) is False:
            raise AttributeError("扩展 %s 当前已停用" % 插件名)
        路径 = _模块入口.get(插件名) or _猜模块路径(插件名)
        if not 路径:
            raise AttributeError("扩展 %s 没有模块入口" % 插件名)
        _模块入口[插件名] = 路径
        # 别的插件的 import 链可能先一步带进这个模块：那样它会跑在别人的注册上下文里，
        # 能力/服务会被记到别人名下（任务78 冒烟实锤：生活.goal → 好友关系）。
        # import 前套上目标插件自己的上下文，归属就按真实插件算。
        from 核心.框架.能力 import 注册上下文 as _能力上下文
        from 核心.框架.服务 import 注册上下文 as _服务上下文
        with _能力上下文(插件名), _服务上下文(插件名):
            模 = importlib.import_module(路径)
        发布(插件名, vars(模))
        值 = getattr(模, 名, None)
        if 值 is None:
            raise AttributeError("扩展 %s 未发布 %s" % (插件名, 名))
        return 值

    def __dir__(self):
        return sorted(_导出表.get(self._插件名, {}))


def 模块(插件名: str):
    名 = str(插件名)
    if 名 not in _代理缓存:
        _代理缓存[名] = _模块代理(名)
    return _代理缓存[名]


def 注销(插件名: str):
    _启用表[str(插件名)] = False
    _导出表.pop(str(插件名), None)


def 启用插件(插件名: str):
    _启用表[str(插件名)] = True


def 已发布(插件名: str) -> bool:
    return str(插件名) in _导出表
