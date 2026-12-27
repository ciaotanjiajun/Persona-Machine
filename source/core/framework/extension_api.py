#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件扩展接口（主进程侧）—— 任务83：不再同进程 import 别的插件。

`模块('X')` 返回一个延迟代理：`.fn(...)` 走 RPC 到 X 的宿主进程执行，
X 不在线就抛 远程异常。旧 `_猜模块路径` / `_模块代理` 的同进程 import 路径已删。
"""

from .plugin_rpc import 延迟属性, 编参, 编引用


_启用表: dict[str, bool] = {}
_已发布: dict[str, bool] = {}
_代理缓存: dict[str, object] = {}
_模块入口: dict[str, str] = {}


def 绑定模块(插件名: str, 模块路径: str):
    _模块入口[str(插件名)] = str(模块路径)


def 发布(插件名: str, 命名空间: dict):
    _已发布[str(插件名)] = True


def 设置启用(插件名: str, 启用: bool):
    _启用表[str(插件名)] = bool(启用)


def 启用插件(插件名: str):
    _启用表[str(插件名)] = True


def 注销(插件名: str):
    _启用表[str(插件名)] = False
    _已发布.pop(str(插件名), None)


def 已发布(插件名: str) -> bool:
    return bool(_已发布.get(str(插件名)))


class _主路由:
    """延迟属性 → 加载器 → 宿主进程。"""

    def 编参(self, x):
        from .plugin_loader import 取加载器
        return 编参(x, 取加载器().对象表, "")

    def 模块调用(self, 插件, 名, 参数, 关键字):
        from .plugin_loader import 取加载器
        return 取加载器().扩展调用(插件, 名, 参数, 关键字)

    def 模块属性(self, 插件, 名):
        from .plugin_loader import 取加载器
        return 取加载器().扩展属性(插件, 名)


_路由 = _主路由()


class 主模块:
    """主进程里的 `扩展接口.模块(X)`：属性拿到的是延迟属性，调用时才 RPC。"""

    __slots__ = ("插件", "_连接")

    def __init__(self, 插件):
        self.插件 = str(插件)
        self._连接 = _路由

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        if _启用表.get(self.插件) is False:
            raise AttributeError("扩展 %s 当前已停用" % self.插件)
        return 延迟属性(self, 名)

    def __repr__(self):
        return "<扩展模块 %s>" % self.插件


def 模块(插件名: str):
    名 = str(插件名)
    if 名 not in _代理缓存:
        _代理缓存[名] = 主模块(名)
    return _代理缓存[名]


def 导出(插件名: str, 名称: str, 默认=None):
    try:
        return getattr(模块(插件名), str(名称))
    except Exception:                                       # noqa: BLE001
        return 默认
