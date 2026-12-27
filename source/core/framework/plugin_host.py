#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件宿主进程 —— 任务83 插件进程级隔离（一刀切，照 WhaleLife 的 worker）。

启动：python3 插件宿主.py   （stdin 第一行 hello 里带 插件/目录/包前缀/manifest）
流程：读 hello → 装远程层（代理模块/垫片）→ import 插件模块 → 实例化 → 收钩子
      → 回 ready → 起服务 → 等 call → 回 result。

主进程不在自己进程里 import 任何一个 `core.plugin.*`；只通过 NDJSON 和这里说话。
"""

import importlib
import importlib.util
import json
import os
import queue
import sys
import threading
import time
import traceback

_本 = os.path.dirname(os.path.abspath(__file__))
_源码 = os.path.dirname(os.path.dirname(_本))
if _源码 not in sys.path:
    sys.path.insert(0, _源码)

from core.framework.plugin_rpc import (父连接, 解, 编值, 编引用, 编值或引用, 处理对象请求,
                              远程异常, 远程上下文)          # noqa: E402


def _限内存(上限MB):
    """RLIMIT_AS 上限（WhaleLife 的 maxOldGenerationSizeMb 在 Python 这边的等价物）。"""
    try:
        import resource
        字节 = int(上限MB) * 1024 * 1024
        软, 硬 = resource.getrlimit(resource.RLIMIT_AS)
        if 硬 == resource.RLIM_INFINITY or 硬 > 字节:
            resource.setrlimit(resource.RLIMIT_AS, (字节, 硬))
    except Exception:                                       # noqa: BLE001
        pass


def _模块文件(目录, 入口):
    路径们 = []
    首 = os.path.join(目录, str(入口) + ".py") if 入口 != "__init__" else os.path.join(目录, "__init__.py")
    if os.path.isfile(首):
        路径们.append(首)
    for 名 in sorted(os.listdir(目录)):
        if not 名.endswith(".py") or 名 == "__init__.py" or 名 == str(入口) + ".py":
            continue
        路 = os.path.join(目录, 名)
        if os.path.isfile(路):
            路径们.append(路)
    return 路径们


class 宿主:
    def __init__(self, hello, 连接):
        self.名 = str(hello.get("插件") or "")
        self.目录 = str(hello.get("目录") or "")
        self.包前缀 = str(hello.get("包前缀") or "core.plugin")
        self.连接 = 连接
        self.manifest = {}
        self.入口模块 = None
        self.钩子们 = []          # [(kind, 名/种, callable)]
        self.服务模 = None
        self.能力模 = None
        self.扩展模 = None

    def 载入(self):
        from core.framework.plugin_base import 插件, 插件元数据
        from core.framework.hook import 收钩子
        from core.framework.plugin_remote import 安装, 远程API

        self.能力模, self.服务模, self.扩展模 = 安装(self.连接, self.名)

        mpath = os.path.join(self.目录, "plugin.json")
        try:
            with open(mpath, encoding="utf-8") as f:
                self.manifest = json.load(f) or {}
        except Exception:                                   # noqa: BLE001
            self.manifest = {}
        入口 = str(self.manifest.get("入口") or "")
        模块们 = []
        if os.path.isfile(self.目录):
            # 外部插件：单文件
            spec = importlib.util.spec_from_file_location(self.包前缀 + "." + self.名, self.目录)
            if spec is not None and spec.loader is not None:
                模 = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = 模
                try:
                    spec.loader.exec_module(模)
                    模块们.append(模)
                    self.入口模块 = 模
                except Exception:                           # noqa: BLE001
                    traceback.print_exc()
        文件们 = [] if 模块们 else _模块文件(self.目录, 入口)
        模块名 = self.包前缀 + "." + os.path.basename(self.目录)
        for 路 in 文件们:
            stem = os.path.splitext(os.path.basename(路))[0]
            全名 = 模块名 if stem == "__init__" else 模块名 + "." + stem
            try:
                模 = importlib.import_module(全名)
            except Exception:                               # noqa: BLE001
                traceback.print_exc()
                continue
            模块们.append(模)
            if self.入口模块 is None and (stem == 入口 or 入口 == "__init__" or len(文件们) == 1):
                self.入口模块 = 模
        if self.入口模块 is None and 模块们:
            self.入口模块 = 模块们[0]

        for 模 in 模块们:
            for 属名 in dir(模):
                if 属名.startswith("_"):
                    continue
                对象 = getattr(模, 属名, None)
                if (isinstance(对象, type) and issubclass(对象, 插件) and 对象 is not 插件):
                    try:
                        实例 = 对象()
                        实例.元数据 = 插件元数据(名=self.名, 模块路径=模.__name__,
                                                目录名=os.path.basename(self.目录), 启用=True)
                        实例.API = 远程API(self.连接)
                        try:
                            实例.当载入()
                        except Exception:                   # noqa: BLE001
                            traceback.print_exc()
                        钩 = 收钩子(实例)
                        for 函 in 钩["message"]:
                            self.钩子们.append(("message", "", 函))
                        for 指令, 函们 in 钩["command"].items():
                            for 函 in 函们:
                                self.钩子们.append(("command", 指令, 函))
                        for 种, 函们 in 钩["event"].items():
                            for 函 in 函们:
                                self.钩子们.append(("event", 种, 函))
                    except Exception:                       # noqa: BLE001
                        traceback.print_exc()

    def 摘要(self):
        return {"t": "ready", "plugin": self.名,
                "hooks": {"n": len(self.钩子们),
                          "command": sorted({x[1] for x in self.钩子们 if x[0] == "command"}),
                          "event": sorted({x[1] for x in self.钩子们 if x[0] == "event"})},
                "services": sorted(self.服务模.服务表) if self.服务模 else [],
                "能力": list(getattr(self.能力模, "_登记过", [])),
                "导出": []}

    # ---- 钩子调度 ----
    def _跑(self, 测, ctx):
        for 种, 名, 函 in self.钩子们:
            try:
                回 = 测(种, 名, 函, ctx)
            except Exception:                               # noqa: BLE001
                traceback.print_exc()
                continue
            if isinstance(回, dict):
                return 回
        return None

    def 调(self, 请求):
        kind = str(请求.get("kind") or "")
        ctx = 解(请求.get("ctx"), self.连接)
        if not isinstance(ctx, 远程上下文):
            ctx = 远程上下文(ctx if isinstance(ctx, dict) else {})
        if kind == "message":
            回 = self._跑(lambda 种, 名, 函, c: 函(c) if 种 == "message" else None, ctx)
        elif kind == "command":
            cmd = str(请求.get("cmd") or "")

            def 测(种, 名, 函, c):
                if 种 != "command":
                    return None
                if 名 == cmd or (名 and cmd.startswith(名)):
                    return 函(c)
                return None
            回 = self._跑(测, ctx)
        elif kind == "event":
            顺序 = list(请求.get("kinds") or []) + ["*"]

            def 测(种, 名, 函, c):
                if 种 != "event":
                    return None
                if 名 in 顺序:
                    return 函(c)
                return None
            回 = self._跑(测, ctx)
        else:
            回 = None
        try:
            值 = 编值(回)
        except TypeError as e:
            return {"t": "result", "id": 请求.get("id"), "ok": False,
                    "error": "钩子返回值不能过线：%s" % e}
        return {"t": "result", "id": 请求.get("id"), "ok": True, "值": 值}

    # ---- 主进程发来的对象请求 ----
    def 处理请求(self, 连接, m):
        op = str(m.get("op") or "")
        if op == "扩展.属性":
            模 = self.入口模块
            if 模 is None:
                return {"ok": False, "错": "插件 %s 没有入口模块" % self.名}
            值 = getattr(模, m.get("名"), None)
            if 值 is None:
                return {"ok": False, "错": "扩展 %s 未发布 %s" % (self.名, m.get("名"))}
            return {"ok": True, "值": 编引用(值, 连接.对象表, self.名, 值回=callable(值))}
        if op == "扩展.调用":
            模 = self.入口模块
            if 模 is None:
                return {"ok": False, "错": "插件 %s 没有入口模块" % self.名}
            f = getattr(模, m.get("名"), None)
            if f is None:
                return {"ok": False, "错": "扩展 %s 未发布 %s" % (self.名, m.get("名"))}
            值 = f(*[解(a, 连接) for a in m.get("参数") or []],
                   **{k: 解(v, 连接) for k, v in (m.get("关键字") or {}).items()})
            return {"ok": True, "值": 编值或引用(值, 连接.对象表, self.名)}
        return 处理对象请求(连接.对象表, self.名, 连接, m)


def main():
    首行 = sys.stdin.readline()
    if not 首行:
        return 0
    try:
        hello = json.loads(首行)
    except Exception:                                       # noqa: BLE001
        return 0
    上限 = hello.get("内存上限MB")
    if 上限:
        _限内存(上限)
    try:
        # 线程池线程一多，默认 8MB/线程的栈把地址空间吃光（12-16 记忆学习宿主 523MB 顶到 512MB 上限，
        # can't start new thread → 读线程崩 → 宿主退出码 0）。压到 4MB 留余量。
        threading.stack_size(4 * 1024 * 1024)
    except Exception:                                       # noqa: BLE001
        pass

    连接 = 父连接(主人=str(hello.get("插件") or ""))
    # 宿主 → 主进程的 RPC：llm_quick/学习总结这类长调用在模型慢时要 30~90 秒，
    # 30 秒会直接判「等回复 30.0s 超时」（2026-12-16 学习总结失败 4 次）；放宽到 180 秒。
    # 主进程 → 宿主 的调用超时仍是 插件加载器.调用超时=30s（卡死宿主照样被杀）。
    连接.对象超时 = 180.0
    宿 = 宿主(hello, 连接)
    连接.处理器 = 宿.处理请求

    def _脉冲():
        while True:
            time.sleep(0.1)
            try:
                连接.发({"t": "pulse"})
            except Exception:                               # noqa: BLE001
                return

    threading.Thread(target=_脉冲, daemon=True, name="插件脉冲").start()
    连接.开读()

    try:
        宿.载入()
    except Exception:                                       # noqa: BLE001
        traceback.print_exc()

    就绪 = 宿.摘要()
    就绪["id"] = hello.get("id")
    连接.发(就绪)

    if 宿.服务模 is not None:
        try:
            宿.服务模.拉起全部()
        except Exception:                                   # noqa: BLE001
            traceback.print_exc()

    while True:
        请求 = 连接.钩子队列.get()
        t = 请求.get("t")
        if t == "shutdown":
            break
        if t == "disable":
            if 宿.服务模 is not None:
                for 名 in list(宿.服务模.服务表):
                    宿.服务模.停用插件(宿.名)
            continue
        if t == "enable":
            if 宿.服务模 is not None:
                宿.服务模.拉起全部()
            continue
        if t == "call":
            try:
                连接.发(宿.调(请求))
            except Exception as e:                          # noqa: BLE001
                连接.发({"t": "result", "id": 请求.get("id"), "ok": False,
                         "error": "%s: %s" % (type(e).__name__, e)})
            continue
    return 0


if __name__ == "__main__":
    sys.exit(main())
