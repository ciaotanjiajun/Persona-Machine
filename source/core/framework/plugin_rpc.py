#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件进程 RPC —— 任务83 插件进程级隔离（照 WhaleLife 的 PluginRPC 做对象引用）。

两个进程之间只走 NDJSON，一行一条：
  主 → 子：hello / call / rpc / rpc_reply / shutdown / ping
  子 → 主：ready / pulse / result / rpc / rpc_reply / pong / log

值怎么过线（跟 WhaleLife 一样：数据过值、对象过引用）：
  None/bool/int/float/str  → 原样
  bytes                    → {"$b": base64}
  其它对象（含 list/dict）  → 句柄 {"$h": id, "$p": 属主插件名}，对面拿到的是 代理
  要整块搬走的数据           → 用 值列表/值字典（$l/$d）显式编成值

调用结果的方向约定（跟 WhaleLife 的 call 一样）：
  - 调函数（op=call / 模块调用）：结果能当值就编成值，编不了才回句柄；
  - 其它（attr / call_method / getitem / iter …）：一律回引用，
    这样 记忆.MEMORY.setdefault(...) 拿回来的还是同一个容器，改得回去。
"""

import base64
import json
import os
import queue
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor


class 宿主超时(RuntimeError):
    pass


class 宿主已死(RuntimeError):
    pass


class 远程异常(RuntimeError):
    pass


class 值列表(list):
    """标记：编引用时按「值」整块搬走（$l），不生成句柄。"""


class 值字典(dict):
    """标记：编引用时按「值」整块搬走（$d），不生成句柄。"""


class 远程上下文:
    """消息上下文过线后的样子：只带白名单纯数据，字段当属性读。"""

    __slots__ = ("数据",)

    def __init__(self, 数据):
        object.__setattr__(self, "数据", dict(数据 or {}))

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        数据 = object.__getattribute__(self, "数据")
        if 名 in 数据:
            return 数据[名]
        raise AttributeError(名)

    def get(self, 名, 默认=None):
        return object.__getattribute__(self, "数据").get(名, 默认)

    def __repr__(self):
        return "<远程上下文 %s>" % sorted(object.__getattribute__(self, "数据"))


# ---------------------------------------------------------------- 编 / 解
def 编值(x):
    """严格值编码：只允许能整块搬走的数据；对象一律 TypeError。"""
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    if isinstance(x, bytes):
        return {"$b": base64.b64encode(x).decode("ascii")}
    if isinstance(x, 值列表):
        return {"$l": [编值(i) for i in x]}
    if isinstance(x, 值字典):
        return {"$d": {str(k): 编值(v) for k, v in x.items()}}
    if isinstance(x, list):
        return {"$l": [编值(i) for i in x]}
    if isinstance(x, tuple):
        return {"$t": [编值(i) for i in x]}
    if isinstance(x, (set, frozenset)):
        return {"$s": [编值(i) for i in x]}
    if isinstance(x, dict):
        return {"$d": {str(k): 编值(v) for k, v in x.items()}}
    raise TypeError("不可传值：%s" % type(x).__name__)


def 解(x, 连接=None):
    """解编码：值 / 句柄 / 模块引用 / slice 一起认。"""
    if isinstance(x, dict):
        if "$b" in x:
            return base64.b64decode(x["$b"])
        if "$l" in x:
            return [解(i, 连接) for i in x["$l"]]
        if "$t" in x:
            return tuple(解(i, 连接) for i in x["$t"])
        if "$s" in x:
            return set(解(i, 连接) for i in x["$s"])
        if "$d" in x:
            return {k: 解(v, 连接) for k, v in x["$d"].items()}
        if "$slice" in x:
            a = x["$slice"]
            return slice(a[0], a[1], a[2])
        if "$ctx" in x:
            return 远程上下文(解(x["$ctx"], 连接))
        if "$h" in x:
            if 连接 is None:
                raise 远程异常("收到句柄但没有连接")
            return 连接.代理(x["$h"], x.get("$p") or "", bool(x.get("$c")))
        if "$mod" in x:
            if 连接 is None:
                raise 远程异常("收到模块引用但没有连接")
            return 连接.模块(x["$mod"])
    return x


def 编引用(x, 表, 主人, 值回=False):
    """引用编码：基础类型原样，其它对象一律进对象表换句柄。

    值回=True：这个句柄是「函数」，调它的结果按值搬（编值优先）；
    值回=False：调它的结果仍按引用回（共享容器/属性）。
    """
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    if isinstance(x, bytes):
        return {"$b": base64.b64encode(x).decode("ascii")}
    if isinstance(x, (值列表, 值字典)):
        return 编值(x)
    if isinstance(x, 远程上下文):
        return {"$ctx": 编值(x.数据)}
    if isinstance(x, slice):
        return {"$slice": [x.start, x.stop, x.step]}
    if isinstance(x, 代理):
        return {"$h": x.句柄, "$p": x.属, "$c": 1 if (值回 or x.可调) else 0}
    if isinstance(x, 远程模块):
        return {"$mod": x.插件}
    return {"$h": 表.放(x), "$p": 主人, "$c": 1 if 值回 else 0}


def 编值或引用(x, 表, 主人):
    try:
        return 编值(x)
    except TypeError:
        return 编引用(x, 表, 主人)


def 编参(x, 表, 主人):
    """参数编码：本地纯数据整块搬（值），代理/对象保留引用。"""
    if isinstance(x, (代理, 远程模块)):
        return 编引用(x, 表, 主人)
    try:
        return 编值(x)
    except TypeError:
        return 编引用(x, 表, 主人)


# ---------------------------------------------------------------- 对象表
class 对象表:
    """本进程里能被对面引用的对象：句柄 ↔ 对象（同一个对象永远同一个句柄）。"""

    def __init__(self):
        self._锁 = threading.Lock()
        self._表 = {}
        self._反 = {}
        self._序 = 0

    def 放(self, 对象):
        with self._锁:
            k = self._反.get(id(对象))
            if k is not None and self._表.get(k) is 对象:
                return k
            self._序 += 1
            k = self._序
            self._表[k] = 对象
            self._反[id(对象)] = k
            return k

    def 取(self, k):
        with self._锁:
            return self._表.get(k)

    def 清(self):
        with self._锁:
            self._表.clear()
            self._反.clear()


# ---------------------------------------------------------------- 代理
class 代理:
    """远程对象的本地代理：属性、调用、容器操作、with 全打回对面进程。"""

    __slots__ = ("_连接", "_句柄", "_属", "_可调")

    def __init__(self, 连接, 句柄, 属="", 可调=False):
        object.__setattr__(self, "_连接", 连接)
        object.__setattr__(self, "_句柄", 句柄)
        object.__setattr__(self, "_属", 属)
        object.__setattr__(self, "_可调", bool(可调))

    @property
    def 句柄(self):
        return self._句柄

    @property
    def 属(self):
        return self._属

    @property
    def 可调(self):
        return self._可调

    def _求(self, op, **kw):
        kw["op"] = op
        kw["句柄"] = self._句柄
        kw["属"] = self._属
        return self._连接.对象请求(kw)

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        return self._求("attr", 名=名)

    def __call__(self, *args, **kwargs):
        return self._求("call", 要值=1 if self._可调 else 0,
                        参数=[self._连接.编参(a) for a in args],
                        关键字={k: self._连接.编参(v) for k, v in kwargs.items()})

    def __getitem__(self, 键):
        return self._求("getitem", 键=self._连接.编参(键))

    def __setitem__(self, 键, 值):
        self._求("setitem", 键=self._连接.编参(键), 值=self._连接.编参(值))

    def __delitem__(self, 键):
        self._求("delitem", 键=self._连接.编参(键))

    def __len__(self):
        return self._求("len")

    def __iter__(self):
        return iter(self._求("iter"))

    def __contains__(self, 键):
        return self._求("contains", 键=self._连接.编参(键))

    def __bool__(self):
        return bool(self._求("bool"))

    def __repr__(self):
        return self._求("repr")

    def __str__(self):
        return self._求("str")

    def __enter__(self):
        return self._求("enter")

    def __exit__(self, *a):
        return self._求("exit")


class 远程模块:
    """子进程里的 `扩展接口.模块(X)`：属性调用打回主进程，由主进程路由到 X 的宿主。"""

    __slots__ = ("插件", "_连接")

    def __init__(self, 插件, 连接):
        self.插件 = str(插件)
        self._连接 = 连接

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        return _延迟属性(self, 名)

    def __repr__(self):
        return "<远程模块 %s>" % self.插件


class _延迟属性:
    """模块属性拿到手先不解析：调用时一次往返（模块调用），取值时再走属性。"""

    __slots__ = ("_模块", "_名")

    def __init__(self, 模块, 名):
        self._模块 = 模块
        self._名 = 名

    def __call__(self, *args, **kwargs):
        return self._模块._连接.模块调用(
            self._模块.插件, self._名,
            [self._模块._连接.编参(a) for a in args],
            {k: self._模块._连接.编参(v) for k, v in kwargs.items()})

    def __getattr__(self, 名):
        if 名.startswith("__") and 名.endswith("__"):
            raise AttributeError(名)
        return getattr(self._模块._连接.模块属性(self._模块.插件, self._名), 名)

    def __repr__(self):
        return "<延迟属性 %s.%s>" % (self._模块.插件, self._名)


延迟属性 = _延迟属性


# ---------------------------------------------------------------- 对象操作
def 处理对象请求(表, 主人, 连接, 请求):
    """在本地对象表上执行一条 op，返回 {"ok":bool,"值":编码,"错":str}。"""
    op = str(请求.get("op") or "")
    try:
        if op == "attr":
            值 = getattr(表.取(请求["句柄"]), 请求["名"])
            return {"ok": True, "值": 编引用(值, 表, 主人)}
        if op == "call":
            f = 表.取(请求["句柄"])
            值 = f(*[解(a, 连接) for a in 请求.get("参数") or []],
                   **{k: 解(v, 连接) for k, v in (请求.get("关键字") or {}).items()})
            if 请求.get("要值"):
                return {"ok": True, "值": 编值或引用(值, 表, 主人)}
            return {"ok": True, "值": 编引用(值, 表, 主人)}
        if op == "call_method":
            f = getattr(表.取(请求["句柄"]), 请求["名"])
            值 = f(*[解(a, 连接) for a in 请求.get("参数") or []],
                   **{k: 解(v, 连接) for k, v in (请求.get("关键字") or {}).items()})
            return {"ok": True, "值": 编引用(值, 表, 主人)}
        if op == "getitem":
            return {"ok": True, "值": 编引用(表.取(请求["句柄"])[解(请求.get("键"), 连接)], 表, 主人)}
        if op == "setitem":
            表.取(请求["句柄"])[解(请求.get("键"), 连接)] = 解(请求.get("值"), 连接)
            return {"ok": True, "值": None}
        if op == "delitem":
            del 表.取(请求["句柄"])[解(请求.get("键"), 连接)]
            return {"ok": True, "值": None}
        if op == "len":
            return {"ok": True, "值": len(表.取(请求["句柄"]))}
        if op == "iter":
            对象 = 表.取(请求["句柄"])
            return {"ok": True, "值": {"$l": [编引用(i, 表, 主人) for i in 对象]}}
        if op == "contains":
            return {"ok": True, "值": 解(请求.get("键"), 连接) in 表.取(请求["句柄"])}
        if op == "bool":
            return {"ok": True, "值": bool(表.取(请求["句柄"]))}
        if op == "repr":
            return {"ok": True, "值": repr(表.取(请求["句柄"]))}
        if op == "str":
            return {"ok": True, "值": str(表.取(请求["句柄"]))}
        if op == "enter":
            值 = 表.取(请求["句柄"]).__enter__()
            return {"ok": True, "值": 编引用(值, 表, 主人)}
        if op == "exit":
            return {"ok": True, "值": bool(表.取(请求["句柄"]).__exit__(None, None, None))}
        return {"ok": False, "错": "不认识的 op：%s" % op}
    except Exception as e:                                  # noqa: BLE001
        return {"ok": False, "错": "%s: %s" % (type(e).__name__, e)}


# ---------------------------------------------------------------- 连接
class 基连接:
    """两个方向共用：请求/等回复 + 对象请求 + 句柄解码。"""

    def __init__(self, 主人=""):
        self.主人 = 主人                    # "" = 主进程；否则是插件名
        self.对象表 = 对象表()
        self.对象超时 = 30.0
        self._等 = {}
        self._锁 = threading.Lock()
        self._序 = 0
        self._写锁 = threading.Lock()
        self._死 = threading.Event()
        self.池 = ThreadPoolExecutor(max_workers=16)

    # ---- 编解码（带自己的对象表）----
    def 编(self, x):
        return 编引用(x, self.对象表, self.主人)

    def 编参(self, x):
        return 编参(x, self.对象表, self.主人)

    def 代理(self, 句柄, 属="", 可调=False):
        return 代理(self, 句柄, 属, 可调)

    def 模块(self, 名):
        return 远程模块(名, self)

    # ---- 收发 ----
    def 发(self, 对象):
        raise NotImplementedError

    def 下个id(self):
        with self._锁:
            self._序 += 1
            return self._序

    def 请求(self, 消息, 超时):
        id = self.下个id()
        消息 = dict(消息)
        消息["id"] = id
        槽 = [None, threading.Event()]
        with self._锁:
            self._等[id] = 槽
        try:
            self.发(消息)
        except Exception:
            with self._锁:
                self._等.pop(id, None)
            raise
        槽[1].wait(超时)
        with self._锁:
            self._等.pop(id, None)
        if 槽[0] is None:
            if self._死.is_set():
                raise 宿主已死("对端已退出")
            raise 宿主超时("等回复 %.1fs 超时" % 超时)
        return 槽[0]

    def _收回复(self, m):
        with self._锁:
            槽 = self._等.get(m.get("id"))
        if 槽 is not None:
            槽[0] = m
            槽[1].set()

    def _全醒(self):
        self._死.set()
        with self._锁:
            槽们 = list(self._等.values())
            self._等.clear()
        for 槽 in 槽们:
            槽[1].set()

    def 对象请求(self, 请求):
        消息 = {"t": "rpc"}
        消息.update(请求)
        m = self.请求(消息, self.对象超时)
        if not m.get("ok"):
            raise 远程异常(str(m.get("错") or "远程调用失败"))
        return 解(m.get("值"), self)

    def 存活(self):
        return not self._死.is_set()


class 宿主连接(基连接):
    """主进程 → 插件宿主子进程 的那条连接。"""

    def __init__(self, 命令, 环境=None, 超时=30.0, 处理器=None):
        super().__init__(主人="")
        self.对象超时 = float(超时)
        self.处理器 = 处理器               # (连接, 请求) -> {"ok":..,"值":..,"错":..}
        self.杂行 = []
        self.脉冲 = time.time()
        env = dict(os.environ)
        if 环境:
            env.update({str(k): str(v) for k, v in 环境.items()})
        self.进程 = subprocess.Popen(
            命令, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            bufsize=1, env=env)
        threading.Thread(target=self._读输出, daemon=True, name="插件RPC读").start()
        threading.Thread(target=self._读错误, daemon=True, name="插件RPC错").start()

    def 发(self, 对象):
        行 = json.dumps(对象, ensure_ascii=False, separators=(",", ":"))
        with self._写锁:
            try:
                self.进程.stdin.write(行 + "\n")
                self.进程.stdin.flush()
            except Exception as e:                          # noqa: BLE001
                raise 宿主已死("写宿主 stdin 失败：%s" % e)

    def _读输出(self):
        try:
            for 行 in self.进程.stdout:
                行 = 行.strip()
                if not 行:
                    continue
                try:
                    m = json.loads(行)
                except Exception:                           # noqa: BLE001
                    self.杂行.append(行[:500])
                    continue
                t = m.get("t")
                if t == "pulse":
                    self.脉冲 = time.time()
                    continue
                if t == "rpc":
                    self.池.submit(self._处理rpc, m)
                    continue
                if t in ("result", "rpc_reply", "pong", "ready"):
                    self._收回复(m)
                    continue
                if t == "log":
                    if self.处理器:
                        self.处理器(self, {"t": "log", "级别": m.get("级别"),
                                          "文本": m.get("文本")})
                    continue
                self.杂行.append(str(m)[:300])
        finally:
            self._全醒()

    def _读错误(self):
        try:
            for 行 in self.进程.stderr:
                if 行.strip():
                    self.杂行.append(("[stderr] " + 行.strip())[:500])
                    if len(self.杂行) > 200:
                        del self.杂行[:100]
        except Exception:                                   # noqa: BLE001
            pass

    def _处理rpc(self, m):
        try:
            回复 = self.处理器(self, m) if self.处理器 else {"ok": False, "错": "没有处理器"}
        except Exception as e:                              # noqa: BLE001
            回复 = {"ok": False, "错": "%s: %s" % (type(e).__name__, e)}
        回复 = dict(回复)
        回复["t"] = "rpc_reply"
        回复["id"] = m.get("id")
        try:
            self.发(回复)
        except Exception:                                   # noqa: BLE001
            pass

    def 关(self, 超时=1.0):
        """shutdown → 等 1s → 不退就 kill。"""
        if self.进程.poll() is not None:
            self._全醒()
            return
        try:
            self.发({"t": "shutdown", "id": self.下个id()})
        except Exception:                                   # noqa: BLE001
            pass
        try:
            self.进程.wait(timeout=超时)
        except Exception:                                   # noqa: BLE001
            try:
                self.进程.kill()
                self.进程.wait(timeout=1)
            except Exception:                               # noqa: BLE001
                pass
        self._全醒()


class 父连接(基连接):
    """插件宿主子进程 → 主进程 的那条连接。"""

    def __init__(self, 主人, 处理器=None):
        super().__init__(主人=主人)
        self.处理器 = 处理器
        self.钩子队列 = queue.Queue()
        self.其他队列 = queue.Queue()

    def 发(self, 对象):
        行 = json.dumps(对象, ensure_ascii=False, separators=(",", ":"))
        with self._写锁:
            sys.stdout.write(行 + "\n")
            sys.stdout.flush()

    def 开读(self):
        threading.Thread(target=self._读主, daemon=True, name="插件父连接读").start()

    def _读主(self):
        try:
            for 行 in sys.stdin:
                行 = 行.strip()
                if not 行:
                    continue
                try:
                    m = json.loads(行)
                except Exception:                           # noqa: BLE001
                    continue
                t = m.get("t")
                if t == "call":
                    self.钩子队列.put(m)
                elif t == "rpc":
                    self.池.submit(self._处理rpc, m)
                elif t in ("rpc_reply", "result", "pong"):
                    self._收回复(m)
                elif t == "ping":
                    self.发({"t": "pong", "id": m.get("id")})
                elif t in ("shutdown", "disable", "enable", "stop_service"):
                    self.钩子队列.put(m)
                    if t == "shutdown":
                        break
        finally:
            self._全醒()
            self.钩子队列.put({"t": "shutdown"})       # 主进程没了 → 宿主跟着退

    def _处理rpc(self, m):
        try:
            回复 = self.处理器(self, m) if self.处理器 else {"ok": False, "错": "没有处理器"}
        except Exception as e:                              # noqa: BLE001
            回复 = {"ok": False, "错": "%s: %s" % (type(e).__name__, e)}
        回复 = dict(回复)
        回复["t"] = "rpc_reply"
        回复["id"] = m.get("id")
        try:
            self.发(回复)
        except Exception:                                   # noqa: BLE001
            pass

    def 模块调用(self, 插件, 名, 参数, 关键字):
        m = self.请求({"t": "rpc", "op": "扩展.调用", "插件": 插件, "名": 名,
                      "参数": 参数, "关键字": 关键字}, self.对象超时)
        if not m.get("ok"):
            raise 远程异常(str(m.get("错") or "扩展调用失败"))
        return 解(m.get("值"), self)

    def 模块属性(self, 插件, 名):
        m = self.请求({"t": "rpc", "op": "扩展.属性", "插件": 插件, "名": 名}, self.对象超时)
        if not m.get("ok"):
            raise 远程异常(str(m.get("错") or "扩展属性失败"))
        return 解(m.get("值"), self)
