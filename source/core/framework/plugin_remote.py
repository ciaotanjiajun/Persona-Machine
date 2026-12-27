#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件宿主里的远程层 —— 任务83（照 WhaleLife：宿主只通过 RPC 摸主进程）。

宿主进程里：
  - `核心.框架.运行状态` / `对话大脑` / `通道.消息通道` … 这些有状态的主干模块
    一律换成 `代理模块`：属性访问 = 一次 RPC，函数调用打回主进程执行，
    共享的 GLOBAL / SESSIONS / GROUP_RECENT / USER_LISTS 还是主进程那一份，
    不会在子进程里长出第二份内存状态。
  - `能力` / `服务` / `扩展接口` 换成宿主侧垫片：注册走 RPC 上报，取用走 RPC 取回代理。
  - 只有 插件基类 / 钩子 / 消息上下文 这几个纯数据结构是真 import。
"""

import sys
import threading
import types
from contextlib import contextmanager
from contextvars import ContextVar

from .plugin_rpc import 远程模块, 编值, 编引用, 解, 远程异常, 远程上下文


# 主进程里有状态、必须走 RPC 的模块（子进程不许长出第二份）
_代理模块们 = [
    "core.framework.runtime_state", "core.framework.brain", "core.framework.config_load",
    "core.framework.model_judge", "core.framework.media_process", "core.framework.command_parse",
    "core.framework.chat_archive", "core.framework.prompt_card", "core.framework.secret",
    "core.framework.sensitive_gate", "core.framework.plugin_ui", "core.framework.pipeline_entry",
    "core.framework.load_plugins", "core.framework.test_archive_route",
    "channels.message_channel", "channels.protocol_adapter", "channels.bilibili", "channels.douyin",
    "channels.quota_ledger",
]


class 代理模块(types.ModuleType):
    """主进程某个模块在宿主里的替身：属性访问一次 RPC。"""

    def __init__(self, 全名, 连接):
        super().__init__(全名)
        self.__dict__["_连接"] = 连接

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        连接 = self.__dict__["_连接"]
        m = 连接.请求({"t": "rpc", "op": "模块.属性", "模块": self.__name__,
                      "名": 名}, 连接.对象超时)
        if not m.get("ok"):
            raise AttributeError("%s.%s：%s" % (self.__name__, 名, m.get("错")))
        return 解(m.get("值"), 连接)

    def __repr__(self):
        return "<代理模块 %s>" % self.__name__


def _取(连接, 请求):
    m = 连接.请求(请求, 连接.对象超时)
    if not m.get("ok"):
        raise 远程异常(str(m.get("错") or "远程调用失败"))
    return 解(m.get("值"), 连接)


# ---------------------------------------------------------------- 能力垫片
def 建能力模块(连接, 插件名):
    模 = types.ModuleType("core.framework.capability")
    登记过 = []
    模.能力表 = {}
    for 名 in ("_归属", "_插件启用", "_归属前缀", "_当前插件"):
        模.__dict__[名] = {}

    def 取能力(名, 默认=None):
        m = 连接.请求({"t": "rpc", "op": "能力.取", "名": str(名)}, 连接.对象超时)
        if not m.get("ok"):
            raise 远程异常(str(m.get("错") or "取能力失败"))
        值 = 解(m.get("值"), 连接)
        return 默认 if 值 is None else 值

    def 注册能力(名, 值, 插件名_= ""):
        m = 连接.请求({"t": "rpc", "op": "能力.注册", "名": str(名),
                      "值": 编引用(值, 连接.对象表, 连接.主人, 值回=callable(值)),
                      "插件": str(插件名_ or 插件名)}, 连接.对象超时)
        if not m.get("ok"):
            raise 远程异常(str(m.get("错") or "注册能力失败"))
        if str(名) not in 登记过:
            登记过.append(str(名))
        return 值

    def 有(名):
        return 取能力(名) is not None

    def 能力清单(前缀=""):
        return _取(连接, {"t": "rpc", "op": "能力.清单", "前缀": str(前缀)}) or []

    def 插件状态(名, 开):
        return None

    def 注销(前缀):
        return 0

    def 注销插件(名):
        return 0

    @contextmanager
    def 注册上下文(名):
        yield

    模.取能力 = 取能力
    模.注册能力 = 注册能力
    模.有 = 有
    模.能力清单 = 能力清单
    模.插件状态 = 插件状态
    模.注销 = 注销
    模.注销插件 = 注销插件
    模.注册上下文 = 注册上下文
    模._登记过 = 登记过
    return 模


# ---------------------------------------------------------------- 服务垫片
def 建服务模块(连接, 插件名):
    模 = types.ModuleType("core.framework.service")
    服务表 = {}
    _当前服务 = ContextVar("扩展服务停止事件", default=None)

    def 继续运行():
        event = _当前服务.get()
        return bool(event is None or not event.is_set())

    def 等待(秒):
        event = _当前服务.get()
        if event is None:
            import time
            time.sleep(max(0.0, float(秒)))
            return True
        return not event.wait(max(0.0, float(秒)))

    def 注册服务(名, 函, 线程名="", 插件名_=""):
        old = 服务表.get(名)
        if old:
            old["停止"].set()
        服务表[名] = {"函": 函, "线程名": 线程名 or 名, "插件": 插件名,
                     "停止": threading.Event(), "线程": None, "已起": False}
        try:
            连接.请求({"t": "rpc", "op": "服务.登记", "名": str(名),
                      "线程名": str(线程名 or 名), "插件": str(插件名)},
                     连接.对象超时)
        except Exception:                                   # noqa: BLE001
            pass
        return 函

    def 停用插件(名_):
        n = 0
        for item in 服务表.values():
            if item["插件"] == str(名_) and not item["停止"].is_set():
                item["停止"].set()
                n += 1
        return n

    def 拉起(名):
        item = 服务表.get(名)
        if not item or item["已起"]:
            return False
        item["停止"].clear()

        def _跑():
            token = _当前服务.set(item["停止"])
            try:
                item["函"]()
            except Exception:                               # noqa: BLE001
                import traceback
                traceback.print_exc()
            finally:
                _当前服务.reset(token)
                item["已起"] = False

        t = threading.Thread(target=_跑, daemon=True, name=item["线程名"])
        item["线程"] = t
        item["已起"] = True
        t.start()
        return True

    def 拉起全部():
        return sum(1 for 名 in list(服务表) if 拉起(名))

    def 服务清单():
        return [{"名": k, "线程名": v["线程名"], "插件": v["插件"], "已起": v["已起"]}
                for k, v in 服务表.items()]

    @contextmanager
    def 注册上下文(名):
        yield

    模.服务表 = 服务表
    模.继续运行 = 继续运行
    模.等待 = 等待
    模.注册服务 = 注册服务
    模.停用插件 = 停用插件
    模.拉起 = 拉起
    模.拉起全部 = 拉起全部
    模.服务清单 = 服务清单
    模.注册上下文 = 注册上下文
    return 模


# ---------------------------------------------------------------- 扩展接口垫片
def 建扩展接口模块(连接, 插件名):
    模 = types.ModuleType("core.framework.extension_api")
    _启用 = {}
    _已发布 = {}

    def 模块(名):
        return 远程模块(str(名), 连接)

    def 发布(名, 命名空间):
        _已发布[str(名)] = True
        return None

    def 设置启用(名, 开):
        _启用[str(名)] = bool(开)

    def 启用插件(名):
        _启用[str(名)] = True

    def 注销(名):
        _启用[str(名)] = False

    def 已发布(名):
        return bool(_已发布.get(str(名)))

    def 导出(名, 名称, 默认=None):
        try:
            return getattr(模块(名), str(名称))
        except Exception:                                   # noqa: BLE001
            return 默认

    def 绑定模块(名, 路径):
        return None

    模.模块 = 模块
    模.发布 = 发布
    模.设置启用 = 设置启用
    模.启用插件 = 启用插件
    模.注销 = 注销
    模.已发布 = 已发布
    模.导出 = 导出
    模.绑定模块 = 绑定模块
    return 模


# ---------------------------------------------------------------- self.API
class _API方法:
    __slots__ = ("_连接", "_名")

    def __init__(self, 连接, 名):
        self._连接 = 连接
        self._名 = 名

    def __call__(self, *args, **kwargs):
        m = self._连接.请求({"t": "rpc", "op": "api", "方法": self._名,
                            "参数": [self._连接.编(a) for a in args],
                            "关键字": {k: self._连接.编(v) for k, v in kwargs.items()}},
                           self._连接.对象超时)
        if not m.get("ok"):
            raise 远程异常(str(m.get("错") or "插件API调用失败"))
        return 解(m.get("值"), self._连接)

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        return getattr(self(*()), 名)


class 远程API:
    """self.API 的宿主侧代理：属性 → 方法 → 打回主进程的插件API门面。"""

    __slots__ = ("_连接",)

    def __init__(self, 连接):
        object.__setattr__(self, "_连接", 连接)

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        return _API方法(object.__getattribute__(self, "_连接"), 名)


# ---------------------------------------------------------------- 安装
def 安装(连接, 插件名):
    """把宿主进程里的主干模块换成代理/垫片，必须在 import 插件之前调。"""
    import core.framework as 框架包

    for 全名 in _代理模块们:
        包名, _, 短名 = 全名.rpartition(".")
        if 包名 == "core.framework":
            代理 = 代理模块(全名, 连接)
            sys.modules[全名] = 代理
            setattr(框架包, 短名, 代理)
        else:
            try:
                __import__(包名)
            except Exception:                               # noqa: BLE001
                continue
            包 = sys.modules.get(包名)
            代理 = 代理模块(全名, 连接)
            sys.modules[全名] = 代理
            if 包 is not None:
                setattr(包, 短名, 代理)

    能力模 = 建能力模块(连接, 插件名)
    sys.modules["core.framework.capability"] = 能力模
    setattr(框架包, "能力", 能力模)

    服务模 = 建服务模块(连接, 插件名)
    sys.modules["core.framework.service"] = 服务模
    setattr(框架包, "服务", 服务模)

    扩展模 = 建扩展接口模块(连接, 插件名)
    sys.modules["core.framework.extension_api"] = 扩展模
    setattr(框架包, "扩展接口", 扩展模)

    return 能力模, 服务模, 扩展模
