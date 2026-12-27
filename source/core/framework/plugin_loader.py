#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件加载器 —— 纯 supervisor（任务83：插件进程级隔离，一刀切，照 WhaleLife）。

每个插件一个 `插件宿主.py` 子进程：
  spawn → hello → ready（15s 超时）→ call（30s 超时）→ pulse（5s 心跳）→ kill。
  failed 只记状态，不改启用位；重载 = 换一个新进程。
主进程不 import 任何 `core.plugin.*`；能力/服务/扩展接口全走 RPC 代理。

    plugin.json 格式：
    {
        "名": "记忆学习", "版本": "1.0.0", "作者": "Rinagi",
        "简介": "记着谁、怎么学、日记", "优先级": 50,
        "入口": "记忆学习", "依赖": [], "敏感指令": []
    }

调度约定：按优先级跑钩子，谁返回 dict 就短路不再往下。
"""

import importlib
import json
import os
import sys
import threading
import time

from .plugin_rpc import (宿主连接, 宿主超时, 宿主已死, 远程异常, 解, 编引用, 编值,
                     编值或引用, 处理对象请求, 值列表, 延迟属性)
from . import capability as _能力表
from . import service as _服务表
from . import extension_api as _扩展接口

# 基础对话最末（没有插件接才轮到它）
基础对话优先级 = 100

# WhaleLife 的 pluginRuntimeOptions 对应值（call 从 600s 收到 30s：消息主链等不起 10 分钟）
启动超时 = 15.0
调用超时 = 30.0
心跳超时 = 5.0
停止超时 = 1.0
内存上限MB = 1024

# 「自己动手做一件事」的动作（刷空间顺手评论、发说说、自主冲浪）不是消息主链，
# 等得起：一次里要 LLM 写一句 + 连发几条，中间还歇几秒，30 秒会半路认输、当成失败重排
# （2026-12-18 17:55、19:55 的「宿主超时: 等回复 30.0s」都是 qzone_comment）。
# 名单只放这类动作：读空气、取记忆这些主链上一个都不能放宽，卡住就得立刻报。
活动动作 = frozenset((
    "do_auto_qzone_comment", "do_auto_qzone", "do_auto_qzone_browse",
    "do_auto_profile_like", "do_auto_bili", "do_auto_douyin", "do_auto_play",
    "do_auto_greet",
))

# 夜间维护里跨插件调的慢动作（下词库、批量补表情标签、LLM 排今天的事/提炼目的、预建向量）：
# 同样不是消息主链，等得起。此前宿主→宿主经主进程转发一律按 30s 硬等，
# 12-19 00:20 梗库更新、00:21 目的提炼各白判一次超时（实际还在干）。
维护动作 = frozenset((
    "label_recent", "update_db", "life_seed", "goal_refresh", "_embed",
))


def 调用时限(名):
    """主进程等这一次插件调用最多多久（秒）。"""
    if str(名) in 活动动作 or str(名) in 维护动作:
        try:
            from core.framework.runtime_state import CFG
            v = float((CFG.get("框架") or {}).get("超时", {}).get("活动调用") or 0)
            if v > 0:
                return v
        except Exception:                       # noqa: BLE001
            pass
    return 调用超时

_宿主脚本 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugin_host.py")
_源码根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ---------------------------------------------------------------- 启停落盘
def _状态路径():
    try:
        from .runtime_state import _machine_path
        return _machine_path("插件状态.json")
    except Exception:                                       # noqa: BLE001
        return os.path.join("数据", "config", "插件状态.json")


def _读状态() -> dict:
    try:
        with open(_状态路径(), encoding="utf-8") as f:
            书 = json.load(f)
        return 书 if isinstance(书, dict) else {}
    except Exception:                                       # noqa: BLE001
        return {}


def _写状态(书: dict):
    try:
        路 = _状态路径()
        os.makedirs(os.path.dirname(路), exist_ok=True)
        with open(路, "w", encoding="utf-8") as f:
            json.dump(书, f, ensure_ascii=False, indent=2)
    except Exception as e:                                  # noqa: BLE001
        print("[插件] manifest 保存失败: %s" % e, file=sys.stderr)


# ---------------------------------------------------------------- manifest
def _读manifest(插件目录: str):
    路 = os.path.join(插件目录, "plugin.json")
    if not os.path.isfile(路):
        return None
    try:
        with open(路, encoding="utf-8") as f:
            m = json.load(f)
        if not isinstance(m, dict) or not m.get("名") or not m.get("入口"):
            return None
        return m
    except Exception:                                       # noqa: BLE001
        return None


def _依赖排序(清单):
    """按 plugin.json 做稳定拓扑排序；缺依赖不连坐，只有成环整组跳过。"""
    按名 = {str(m.get("名")): m for m in 清单}
    缺 = []
    for 名, m in 按名.items():
        for d in (m.get("依赖") or []):
            if str(d) not in 按名:
                缺.append((名, str(d)))
    坏 = set()
    入度 = {n: 0 for n in 按名}
    后继 = {n: [] for n in 入度}
    for 名 in 入度:
        for d in (按名[名].get("依赖") or []):
            d = str(d)
            if d in 入度:
                入度[名] += 1
                后继[d].append(名)

    def _顺序键(n):
        return (int(按名[n].get("优先级", 50)), n)

    ready = sorted((n for n, d in 入度.items() if d == 0), key=_顺序键)
    顺序 = []
    while ready:
        名 = ready.pop(0)
        顺序.append(按名[名])
        for child in 后继[名]:
            入度[child] -= 1
            if 入度[child] == 0:
                ready.append(child)
                ready.sort(key=_顺序键)
    坏.update(set(入度) - {str(m.get("名")) for m in 顺序})
    有变 = True
    while 有变:
        有变 = False
        for 名, m in 按名.items():
            if 名 not in 坏 and any(str(d) in 坏 for d in (m.get("依赖") or [])):
                坏.add(名)
                有变 = True
    return [m for m in 顺序 if str(m.get("名")) not in 坏], sorted(坏), 缺


def _ctx快照(ctx) -> dict:
    """消息上下文 → 只带白名单里的纯数据（信号量/锁/函数一律不过线）。"""
    d = {}
    try:
        原 = vars(ctx)
    except TypeError:
        原 = {}
    for k, v in 原.items():
        if k in ("信号量",):
            continue
        try:
            json.dumps(v, ensure_ascii=False)
        except Exception:                                   # noqa: BLE001
            continue
        d[k] = v
    return d


# ---------------------------------------------------------------- 插件项
class 插件项:
    def __init__(self, manifest, 目录名, 目录, 包前缀):
        self.manifest = manifest
        self.名 = str(manifest.get("名"))
        self.目录名 = 目录名
        self.目录 = 目录
        self.包前缀 = 包前缀
        self.优先级 = int(manifest.get("优先级", 50))
        self.模块路径 = "%s.%s.%s" % (包前缀, 目录名, manifest.get("入口"))
        self.连接 = None
        self.状态 = "stopped"          # starting / running / failed / stopped
        self.错误 = ""
        self.启用 = True
        self.指令 = []
        self.事件 = []
        self.能力 = []
        self.服务 = []
        self.退出次数 = 0              # 连续非主动退出次数（稳定满 60s 清零）
        self.重试线程 = None           # 正在执行自动拉起的线程
        self.重试时刻 = 0.0            # 下次允许自动拉起的时间戳（由看门狗轮询执行）
        self.启动时间 = 0.0            # 最近一次握手成功的时间戳

    def 摘要(self):
        return {"名": self.名, "简介": str(self.manifest.get("简介") or ""),
                "版本": str(self.manifest.get("版本") or ""), "优先级": self.优先级,
                "启用": self.启用, "模块": self.模块路径,
                "状态": self.状态, "错误": self.错误}


# ---------------------------------------------------------------- 加载器
class 插件加载器:
    """纯 supervisor：起子进程、握手、调度、看心跳、杀。"""

    def __init__(self, API=None):
        self.API = API
        self.插件们 = {}               # 名 -> 插件项
        self.对象表 = None             # 主进程共享句柄表（所有连接共用一张）
        self._锁 = threading.RLock()
        self._启停 = {}
        self._看门狗 = None
        from .plugin_rpc import 对象表
        self.对象表 = 对象表()

    # ------------------------------------------------------------ 日志
    def _日志(self, 文本, 级别="常规"):
        if self.API:
            try:
                self.API.日志(文本, 级别)
                return
            except Exception:                               # noqa: BLE001
                pass
        print("[插件] " + 文本, file=sys.stderr)

    # ------------------------------------------------------------ 载入
    def 载入全部(self, 目录, 包前缀="core.plugin") -> list:
        if not os.path.isdir(目录):
            try:
                import importlib
                _包 = importlib.import_module(包前缀)
                候选 = list(getattr(_包, "__path__", []) or [])[0]
                if 候选 and os.path.isdir(候选):
                    目录 = 候选
            except Exception:                               # noqa: BLE001
                pass
        if not os.path.isdir(目录):
            self._日志("插件目录不存在：%s" % 目录, "错误")
            return []
        清单, 目录映射 = [], {}
        for 子 in sorted(os.listdir(目录)):
            子路 = os.path.join(目录, 子)
            if not os.path.isdir(子路) or 子.startswith(("_", ".")):
                continue
            manifest = _读manifest(子路)
            if manifest is None:
                continue
            清单.append(manifest)
            目录映射[str(manifest["名"])] = (子, 子路)
        有序, 坏, 缺 = _依赖排序(清单)
        if 缺:
            self._日志("插件依赖缺失（照常加载，缺的调用会自己报错）：%s"
                       % "、".join("%s→%s" % x for x in 缺), "警告")
        if 坏:
            self._日志("插件依赖成环，已跳过：%s" % "、".join(坏), "错误")
        self._启停 = _读状态()
        for manifest in 清单:
            名 = str(manifest["名"])
            子, 子路 = 目录映射[名]
            项 = 插件项(manifest, 子, 子路, 包前缀)
            项.启用 = bool(self._启停.get(名, True))
            self.插件们[名] = 项
            _能力表.插件状态(名, 项.启用)
            _服务表.插件状态(名, 项.启用)
            _扩展接口.设置启用(名, 项.启用)
        for manifest in 有序:
            self._起(self.插件们[str(manifest["名"])])
        self._开看门狗()
        return [项.名 for 项 in self.插件们.values() if 项.状态 == "running"]

    def _起(self, 项) -> bool:
        with self._锁:
            if 项.连接 is not None:
                return True
            项.状态 = "starting"
            项.错误 = ""
            try:
                连接 = 宿主连接(
                    [sys.executable, _宿主脚本],
                    # MALLOC_ARENA_MAX=2：glibc 每个线程默认开 64MB arena，Python 子进程的
                    # RLIMIT_AS 512MB 会被空虚拟地址吃光 → 线程池一长线程就
                    # RuntimeError: can't start new thread，_读主 崩→_全醒→「宿主进程已退出」。
                    # 限 2 个 arena 后 19 线程 VmSize 只有 290MB（默认 6 线程就 451MB）。
                    环境={"PYTHONPATH": _源码根, "PYTHONUNBUFFERED": "1",
                          "MALLOC_ARENA_MAX": "2",
                          # OpenBLAS/OMP 默认按核数开线程，每线程几 MB 映射保留；
                          # 512MB RLIMIT_AS 下记忆学习首次 jieba/numpy 分词就
                          # "OpenBLAS error: Memory allocation still failed after 10 retries" 退 1。
                          "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
                          "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1"},
                    超时=调用超时,
                    处理器=self._处理请求)
            except Exception as e:                          # noqa: BLE001
                项.状态 = "failed"
                项.错误 = "起不来：%s: %s" % (type(e).__name__, e)
                self._日志("%s %s" % (项.名, 项.错误), "错误")
                return False
            连接.对象表 = self.对象表
            项.连接 = 连接
        try:
            回复 = 连接.请求({"t": "hello", "plugin": 项.名, "目录": 项.目录,
                            "包前缀": 项.包前缀, "manifest": 项.manifest,
                            "内存上限MB": 内存上限MB}, 启动超时)
        except Exception as e:                              # noqa: BLE001
            self._杀(项, "启动超时/失败：%s" % e)
            return False
        if not 回复.get("ok", True) or 回复.get("t") != "ready":
            self._杀(项, "握手失败：%s" % (回复.get("错") or 回复.get("t")))
            return False
        钩 = 回复.get("hooks") or {}
        项.指令 = list(钩.get("command") or [])
        项.事件 = list(钩.get("event") or [])
        项.能力 = list(回复.get("能力") or [])
        项.服务 = list(回复.get("services") or [])
        项.状态 = "running"
        项.启动时间 = time.time()
        项.重试时刻 = 0.0
        if not 项.启用:
            try:
                连接.发({"t": "disable"})
            except Exception:                               # noqa: BLE001
                pass
        self._日志("%s 宿主已就绪（pid=%s，钩子 %s，服务 %s）"
                   % (项.名, 连接.进程.pid, 钩.get("n"), len(项.服务)), "常规")
        return True

    def _杀(self, 项, 原因=""):
        with self._锁:
            连接 = 项.连接
            项.连接 = None
        项.状态 = "failed"
        项.错误 = 原因 or 项.错误
        尾 = []
        码文 = ""
        if 连接 is not None:
            尾 = [str(x) for x in 连接.杂行[-4:]]
            码 = 连接.进程.poll()
            if 码 is None:
                # stdout 先关、进程还活着：不是真退出，是管道这一头断了，直接收尸
                码文 = "，stdout 已关但进程未退"
                try:
                    连接.进程.kill()
                except Exception:                           # noqa: BLE001
                    pass
            elif 码 < 0:
                码文 = "，被信号 %d 杀掉" % -码
            else:
                码文 = "，退出码 %d" % 码
            try:
                连接.关(超时=停止超时)
            except Exception:                               # noqa: BLE001
                pass
        self._日志("%s 已停：%s%s%s" % (项.名, 项.错误, 码文,
                                     "｜" + " / ".join(尾) if 尾 else ""), "错误")

    def _安排重起(self, 项):
        """宿主没了 → 定一个退避时刻，由看门狗轮询拉起（不自建等待线程，看门狗不怕死）。"""
        if not 项.启用 or self.插件们.get(项.名) is not 项:
            return
        项.退出次数 += 1
        if 项.退出次数 > 5:
            self._日志("%s 连续退出 %d 次，停手等人工处理" % (项.名, 项.退出次数), "错误")
            return
        延 = min(2 ** (项.退出次数 - 1), 30)
        项.重试时刻 = max(项.重试时刻, time.time() + 延)

    def _重试起(self, 项):
        好 = False
        try:
            if (self.插件们.get(项.名) is 项 and 项.启用
                    and 项.连接 is None):
                好 = self._起(项)
        except Exception as e:                              # noqa: BLE001
            self._日志("%s 自动拉起异常：%s: %s" % (项.名, type(e).__name__, e), "错误")
        finally:
            项.重试线程 = None
        if 好:
            self._同步启停(项.名, True)
        else:
            self._安排重起(项)          # 起不来也算一次，继续退避；满 5 次停手

    def _看一圈(self):
        now = time.time()
        for 项 in list(self.插件们.values()):
            连接 = 项.连接
            if 项.状态 == "running" and 连接 is not None:
                if not 连接.存活():
                    self._杀(项, "宿主进程已退出")
                    self._安排重起(项)
                    continue
                if now - 连接.脉冲 > 心跳超时:
                    self._杀(项, "心跳超时（%.0fs 没 pulse）" % 心跳超时)
                    self._安排重起(项)
                    continue
                # 稳定跑满 1 分钟才算「这次真好了」，清零连续退出计数
                if 项.退出次数 and now - 项.启动时间 > 60:
                    项.退出次数 = 0
                continue
            # 非 running：到点就试一次自动拉起
            if (项.重试时刻 and now >= 项.重试时刻
                    and 项.启用 and self.插件们.get(项.名) is 项):
                线 = 项.重试线程
                if 线 is not None and 线.is_alive():
                    continue
                项.重试时刻 = 0.0
                self._日志("%s 自动拉起（第 %d 次）" % (项.名, 项.退出次数), "常规")
                try:
                    线 = threading.Thread(target=self._重试起, args=(项,),
                                          daemon=True, name="插件重起-" + 项.名)
                    项.重试线程 = 线
                    线.start()
                except Exception as e:                      # noqa: BLE001
                    项.重试线程 = None
                    项.重试时刻 = time.time() + 5
                    self._日志("%s 起自动拉起线程失败：%s" % (项.名, e), "错误")

    def _开看门狗(self):
        if self._看门狗 is not None:
            return

        def _巡():
            while True:
                time.sleep(0.25)
                try:
                    self._看一圈()
                except Exception as e:                      # noqa: BLE001
                    # 任何单次异常都不能打掉看门狗（09:07 记忆学习退出后再没拉起过）
                    try:
                        self._日志("插件看门狗出错（继续跑）：%s: %s"
                                   % (type(e).__name__, e), "错误")
                    except Exception:                       # noqa: BLE001
                        pass

        self._看门狗 = threading.Thread(target=_巡, daemon=True, name="插件看门狗")
        self._看门狗.start()

    # ------------------------------------------------------------ RPC 服务端
    def _处理请求(self, 连接, m):
        t = m.get("t")
        if t == "log":
            self._日志(str(m.get("文本") or ""), str(m.get("级别") or "常规"))
            return {"ok": True, "值": None}
        op = str(m.get("op") or "")
        if op == "能力.取":
            值 = _能力表.取能力(str(m.get("名") or ""))
            if 值 is None:
                return {"ok": True, "值": None}
            return {"ok": True, "值": 编引用(值, self.对象表, "", 值回=callable(值))}
        if op == "能力.注册":
            _能力表.注册能力(str(m.get("名") or ""), 解(m.get("值"), 连接),
                           str(m.get("插件") or ""))
            return {"ok": True, "值": None}
        if op == "能力.清单":
            return {"ok": True, "值": 编引用(值列表(_能力表.能力清单(str(m.get("前缀") or ""))),
                                          self.对象表, "")}
        if op == "服务.登记":
            _服务表.登记远程(str(m.get("名") or ""), str(m.get("线程名") or ""),
                           str(m.get("插件") or ""))
            return {"ok": True, "值": None}
        if op == "模块.属性":
            模名 = str(m.get("模块") or "")
            模 = sys.modules.get(模名)
            if 模 is None:
                try:
                    模 = importlib.import_module(模名)
                except Exception as e:                      # noqa: BLE001
                    return {"ok": False, "错": "主进程没有模块 %s：%s" % (模名, e)}
            if not hasattr(模, str(m.get("名"))):
                return {"ok": False, "错": "%s 没有 %s" % (m.get("模块"), m.get("名"))}
            值 = getattr(模, str(m.get("名")))
            return {"ok": True, "值": 编引用(值, self.对象表, "", 值回=callable(值))}
        if op in ("扩展.属性", "扩展.调用"):
            return self._路由扩展(m)
        if op == "api":
            return self._调门面(连接, m)
        属 = str(m.get("属") or "")
        if 属:
            项 = self.插件们.get(属)
            if not 项 or 项.连接 is None:
                return {"ok": False, "错": "插件 %s 不在线" % 属}
            请求 = dict(m)
            请求.pop("属", None)
            return 项.连接.请求(请求, 调用超时)
        return 处理对象请求(self.对象表, "", 连接, m)

    def _调门面(self, 连接, m):
        门面 = self.API
        if 门面 is None:
            return {"ok": False, "错": "没有插件 API 门面"}
        方法 = str(m.get("方法") or "")
        函 = getattr(门面, 方法, None)
        if 函 is None:
            return {"ok": False, "错": "插件 API 没有 %s" % 方法}
        值 = 函(*[解(a, 连接) for a in m.get("参数") or []],
               **{k: 解(v, 连接) for k, v in (m.get("关键字") or {}).items()})
        return {"ok": True, "值": 编值或引用(值, self.对象表, "")}

    def _路由扩展(self, m):
        插件 = str(m.get("插件") or "")
        项 = self.插件们.get(插件)
        if not 项 or 项.状态 != "running" or 项.连接 is None:
            return {"ok": False, "错": "扩展 %s 不在线" % 插件}
        请求 = {"t": "rpc", "op": m.get("op"), "名": m.get("名")}
        if m.get("op") == "扩展.调用":
            请求["参数"] = m.get("参数")
            请求["关键字"] = m.get("关键字")
            return 项.连接.请求(请求, 调用时限(m.get("名")))
        return 项.连接.请求(请求, 调用超时)

    # ------------------------------------------------------------ 外部插件
    def 载入外部(self, 目录) -> list:
        """外部插件目录：每个 .py 也起一个宿主（同进程加载已删）。"""
        if not 目录 or not os.path.isdir(目录):
            return []
        已载 = []
        for 条目 in sorted(os.listdir(目录)):
            全 = os.path.join(目录, 条目)
            if 条目.startswith(("_", ".")):
                continue
            if not (os.path.isfile(全) and 条目.endswith(".py")):
                continue
            显示名 = os.path.splitext(条目)[0]
            manifest = {"名": 显示名, "入口": 显示名, "优先级": 80}
            项 = 插件项(manifest, 显示名, os.path.dirname(全), "外部插件")
            项.目录 = 全                       # 外部插件是单文件
            self.插件们[显示名] = 项
            if self._起(项):
                已载.append(显示名)
        return 已载

    # ------------------------------------------------------------ 调度
    def _有序(self):
        return sorted(self.插件们.values(), key=lambda x: (x.优先级, x.名))

    def _调钩子(self, kind, ctx, cmd=None, kinds=None):
        快照 = {"$ctx": 编值(_ctx快照(ctx))}
        for 项 in self._有序():
            if not 项.启用 or 项.状态 != "running" or 项.连接 is None:
                continue
            请求 = {"t": "call", "kind": kind, "ctx": 快照}
            if cmd is not None:
                请求["cmd"] = cmd
            if kinds is not None:
                请求["kinds"] = list(kinds)
            try:
                回复 = 项.连接.请求(请求, 调用超时)
            except 宿主超时:
                self._杀(项, "钩子调用超时（%.0fs）" % 调用超时)
                continue
            except 宿主已死:
                self._杀(项, "宿主进程已退出")
                continue
            if not 回复.get("ok"):
                self._日志("%s 钩子出错：%s" % (项.名, 回复.get("error") or 回复.get("错")),
                          "错误")
                continue
            值 = 解(回复.get("值"))
            if isinstance(值, dict):
                return 值
        return None

    def 调消息(self, ctx):
        return self._调钩子("message", ctx)

    def 调指令(self, 指令, ctx):
        return self._调钩子("command", ctx, cmd=指令)

    def 调事件(self, 事件种们, ctx):
        if isinstance(事件种们, str):
            事件种们 = [事件种们]
        return self._调钩子("event", ctx, kinds=事件种们)

    def 指令名们(self):
        名们 = set()
        for 项 in self.插件们.values():
            名们.update(项.指令)
        return 名们

    # ------------------------------------------------------------ 扩展接口（主进程侧）
    def 扩展调用(self, 插件, 名, 参数, 关键字):
        项 = self.插件们.get(str(插件))
        if not 项 or 项.状态 != "running" or 项.连接 is None:
            raise 远程异常("扩展 %s 不在线" % 插件)
        请求 = {"t": "rpc", "op": "扩展.调用", "名": str(名),
               "参数": [编引用(a, self.对象表, "") for a in 参数],
               "关键字": {k: 编引用(v, self.对象表, "") for k, v in 关键字.items()}}
        回复 = 项.连接.请求(请求, 调用时限(名))
        if not 回复.get("ok"):
            raise 远程异常(str(回复.get("错") or "扩展调用失败"))
        return 解(回复.get("值"), 项.连接)

    def 扩展属性(self, 插件, 名):
        项 = self.插件们.get(str(插件))
        if not 项 or 项.状态 != "running" or 项.连接 is None:
            raise 远程异常("扩展 %s 不在线" % 插件)
        回复 = 项.连接.请求({"t": "rpc", "op": "扩展.属性", "名": str(名)}, 调用超时)
        if not 回复.get("ok"):
            raise 远程异常(str(回复.get("错") or "扩展属性失败"))
        return 解(回复.get("值"), 项.连接)

    # ------------------------------------------------------------ 管理
    def 插件表(self):
        return [项.摘要() for 项 in self._有序()]

    def 停用(self, 名):
        项 = self.插件们.get(str(名))
        if 项 is None:
            return False
        项.启用 = False
        if 项.连接 is not None:
            try:
                项.连接.发({"t": "disable"})
            except Exception:                               # noqa: BLE001
                pass
        self._同步启停(项.名, False)
        _服务表.停用插件(项.名)
        self._存启停(项.名, False)
        return True

    def 启用(self, 名):
        项 = self.插件们.get(str(名))
        if 项 is None:
            return False
        self._存启停(项.名, True)
        项.启用 = True
        项.退出次数 = 0                # 人工启用 = 重新给自动拉起机会
        项.重试时刻 = 0.0
        self._同步启停(项.名, True)
        if 项.状态 == "running" and 项.连接 is not None:
            try:
                项.连接.发({"t": "enable"})
            except Exception:                               # noqa: BLE001
                pass
            return True
        return self._起(项)

    def 卸下(self, 名):
        项 = self.插件们.pop(str(名), None)
        if 项 is None:
            return False
        if 项.连接 is not None:
            try:
                项.连接.关(超时=停止超时)
            except Exception:                               # noqa: BLE001
                pass
            项.连接 = None
        self._同步启停(项.名, False)
        _能力表.注销插件(项.名)
        _服务表.停用插件(项.名)
        _扩展接口.注销(项.名)
        self._存启停(项.名, False)
        return True

    def _同步启停(self, 名, 开):
        _能力表.插件状态(名, bool(开))
        _服务表.插件状态(名, bool(开))
        _扩展接口.设置启用(名, bool(开))

    def _存启停(self, 名, 开):
        书 = _读状态()
        书[名] = bool(开)
        _写状态(书)
        self._启停 = 书

    # ------------------------------------------------------------ 热重载
    def 重载(self, 名) -> bool:
        """整插件热重载 = 杀掉旧宿主、起一个新进程（自然拾取子模块改动）。"""
        项 = self.插件们.get(str(名))
        if 项 is None:
            return False
        if 项.连接 is not None:
            try:
                项.连接.关(超时=停止超时)
            except Exception:                               # noqa: BLE001
                pass
            项.连接 = None
        _能力表.注销插件(项.名)
        _服务表.停用插件(项.名)
        _扩展接口.注销(项.名)
        项.状态 = "stopped"
        项.错误 = ""
        项.退出次数 = 0               # 人工重载 = 从头数
        项.重试时刻 = 0.0
        self._同步启停(项.名, 项.启用)
        好 = self._起(项)
        if 好 and 项.启用:
            self._同步启停(项.名, True)
        return 好

    def 重载全部(self) -> int:
        return sum(1 for 名 in list(self.插件们) if self.重载(名))


# ---------------------------------------------------------------- 全局单例
_全局加载器 = None


def 取加载器(API=None):
    global _全局加载器
    if _全局加载器 is None:
        _全局加载器 = 插件加载器(API)
    return _全局加载器


def 载入全部插件(目录="core/plugin", API=None):
    return 取加载器(API).载入全部(目录)
