#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件加载器 —— plugin.json 唯一声明，加载 + 调度 + 热重载。

from __future__ import annotations
每个插件目录放一个 `plugin.json`，声明元数据（名/版本/作者/简介/优先级/依赖/敏感指令）。
加载器读 manifest → 检查依赖 → import 入口文件 → 找 `插件` 子类 → 实例化 → 收钩子。

    plugin.json 格式：
    {
        "名": "记忆学习",
        "版本": "1.0.0",
        "作者": "Rinagi",
        "简介": "记着谁、怎么学、日记",
        "优先级": 50,
        "入口": "记忆学习",
        "依赖": [],
        "敏感指令": []
    }

调度约定：按优先级跑钩子，谁返回 dict 就短路不再往下。
"""

import importlib
import json
import os
import sys

from .钩子 import 收钩子
from .插件基类 import 插件, 插件元数据
from . import 能力 as _能力表
from . import 服务 as _服务表
from . import 扩展接口 as _扩展接口

# 基础对话最末（没有插件接才轮到它）
基础对话优先级 = 100


# ---------------------------------------------------------------- 启停落盘
def _状态路径():
    try:
        from .运行状态 import _machine_path
        return _machine_path("插件状态.json")
    except Exception:
        return os.path.join("数据", "配置", "插件状态.json")


def _读状态() -> dict:
    try:
        with open(_状态路径(), encoding="utf-8") as f:
            书 = json.load(f)
        return 书 if isinstance(书, dict) else {}
    except Exception:
        return {}


def _写状态(书: dict):
    try:
        路 = _状态路径()
        os.makedirs(os.path.dirname(路), exist_ok=True)
        with open(路, "w", encoding="utf-8") as f:
            json.dump(书, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("[插件] manifest 保存失败: %s" % e, file=sys.stderr)


# ---------------------------------------------------------------- manifest
def _读manifest(插件目录: str) -> dict | None:
    """读 plugin.json。没有或坏了返回 None。"""
    路 = os.path.join(插件目录, "plugin.json")
    if not os.path.isfile(路):
        return None
    try:
        with open(路, encoding="utf-8") as f:
            m = json.load(f)
        if not isinstance(m, dict):
            return None
        # 必填字段
        if not m.get("名") or not m.get("入口"):
            return None
        return m
    except Exception:
        return None


def _建元数据(m: dict, 模块路径: str, 目录名: str) -> 插件元数据:
    """从 manifest 构造插件元数据。"""
    return 插件元数据(
        名=str(m.get("名", "")),
        作者=str(m.get("作者", "")),
        简介=str(m.get("简介", "")),
        版本=str(m.get("版本", "")),
        仓库=str(m.get("仓库", "")),
        优先级=int(m.get("优先级", 50)),
        保留=bool(m.get("保留", False)),
        模块路径=模块路径,
        目录名=目录名,
        启用=True,
    )


def _依赖排序(清单):
    """按 plugin.json 做稳定拓扑排序。

    缺依赖**不再连坐**：缺谁只记一条「缺」，这个插件照常按优先级出场 ——
    它自己 import 时若真用了缺的那家，会在 _载入插件 的 try/except 里失败，
    只死它自己，别的插件照常加载。
    只有**循环依赖**（拓扑排不出来，会死循环）才整组跳过。
    返回 (有序, 坏, 缺)。
    """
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
    cycle = set(入度) - {str(m.get("名")) for m in 顺序}
    坏.update(cycle)
    有变 = True
    while 有变:
        有变 = False
        for 名, m in 按名.items():
            if 名 not in 坏 and any(str(d) in 坏 for d in (m.get("依赖") or [])):
                坏.add(名)
                有变 = True
    return [m for m in 顺序 if str(m.get("名")) not in 坏], sorted(坏), 缺


def _模块文件(目录, 入口):
    """返回插件入口及同目录实现模块，命令插件包也能载入子模块。"""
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


# ---------------------------------------------------------------- 加载器
class 插件加载器:
    """加载 + 调度插件。"""

    def __init__(self, API=None):
        self.API = API
        self.实例们 = []       # [{"元","实例","钩子","优先级"}]
        self.已载 = []         # 已加载的模块路径

    def 载入全部(self, 目录, 包前缀="核心.插件") -> list:
        """读取所有 manifest，按依赖拓扑序导入插件入口及同目录指令模块。"""
        self.已载 = []
        if not os.path.isdir(目录):
            # 相对路径按包根找：服务的工作目录不一定在源码/，
            # 以前在这里静默返回空表——钩子插件一个都没载上，整个插件层形同虚设。
            try:
                _包 = importlib.import_module(包前缀)
                候选 = list(getattr(_包, "__path__", []) or [])[0]
                if 候选 and os.path.isdir(候选):
                    目录 = 候选
            except Exception:                        # noqa: BLE001
                pass
        if not os.path.isdir(目录):
            self._日志("插件目录不存在：%s" % 目录, "错误")
            return self.已载
        清单, 目录映射 = [], {}
        for 子 in sorted(os.listdir(目录)):
            子路 = os.path.join(目录, 子)
            if not os.path.isdir(子路) or 子.startswith(("_", ".")):
                continue
            manifest = _读manifest(子路)
            if manifest is None:
                self._日志("跳过 %s：没有 plugin.json 或格式不对" % 子, "警告")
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
        self._插件入口 = {}
        for manifest in 清单:
            插件名 = str(manifest["名"])
            子, 子路 = 目录映射[插件名]
            入口 = str(manifest.get("入口", ""))
            入口路径 = ("%s.%s" % (包前缀, 子) if 入口 == "__init__"
                       else "%s.%s.%s" % (包前缀, 子, 入口))
            self._插件入口[插件名] = (manifest, 子, 子路, 包前缀)
            _扩展接口.绑定模块(插件名, 入口路径)
            启用 = bool(self._启停.get(插件名, True))
            _能力表.插件状态(插件名, 启用)
            _服务表.插件状态(插件名, 启用)
            _扩展接口.设置启用(插件名, 启用)
        for manifest in 有序:
            名 = str(manifest["名"])
            子, 子路 = 目录映射[名]
            self._载入插件(manifest, 子, 子路, 包前缀)
        self._排序()
        return self.已载

    def _载入插件(self, manifest, 子, 子路, 包前缀) -> int:
        """按 manifest 载入插件入口及同目录实现模块；注册期归属插件名。"""
        名 = str(manifest["名"])
        入口 = str(manifest.get("入口", ""))
        路径们 = _模块文件(子路, 入口)
        if not 路径们:
            self._日志("跳过 %s：入口文件不存在" % 名, "错误")
            return 0
        好 = 0
        for 文件路 in 路径们:
            stem = os.path.splitext(os.path.basename(文件路))[0]
            模块路径 = ("%s.%s" % (包前缀, 子) if stem == "__init__"
                      else "%s.%s.%s" % (包前缀, 子, stem))
            try:
                with _能力表.注册上下文(名), _服务表.注册上下文(名):
                    模 = importlib.import_module(模块路径)
                    self._实例化(模, 模块路径, manifest, 子)
                if 模块路径 not in self.已载:
                    self.已载.append(模块路径)
                好 += 1
            except Exception as e:
                self._日志("%s 加载失败：%s: %s" %
                            (模块路径, type(e).__name__, e), "错误")
        return 好

    def 载入外部(self, 目录) -> list:
        """扫外部插件目录里每个 .py（含 plugin.json 的优先）。"""
        if not 目录 or not os.path.isdir(目录):
            return []
        外部前缀 = "外部插件"
        已载 = []
        待载 = []
        for 条目 in sorted(os.listdir(目录)):
            全 = os.path.join(目录, 条目)
            if 条目.startswith(("_", ".")):
                continue
            if os.path.isfile(全) and 条目.endswith(".py"):
                待载.append((os.path.splitext(条目)[0], 全, os.path.dirname(全)))
            elif os.path.isdir(全):
                for 子 in sorted(os.listdir(全)):
                    子路 = os.path.join(全, 子)
                    if 子.startswith(("_", ".")) or not os.path.isfile(子路) or not 子.endswith(".py"):
                        continue
                    待载.append(("%s.%s" % (条目, os.path.splitext(子)[0]), 子路, 全))
        for 显示名, 文件路, 插件目录 in 待载:
            模块路径 = "%s.%s" % (外部前缀, 显示名.replace(os.sep, "."))
            manifest = _读manifest(插件目录) or {}
            try:
                spec = importlib.util.spec_from_file_location(模块路径, 文件路)
                if spec is None or spec.loader is None:
                    continue
                模 = importlib.util.module_from_spec(spec)
                sys.modules[模块路径] = 模
                with _能力表.注册上下文(显示名), _服务表.注册上下文(显示名):
                    spec.loader.exec_module(模)
                    self._实例化(模, 模块路径, manifest, 显示名)
                已载.append(模块路径)
            except Exception as e:
                self._日志("外部插件 %s 加载失败：%s: %s" % (显示名, type(e).__name__, e), "错误")
        self._排序()
        return 已载

    # ------------------------------------------------------------ 实例化
    def _日志(self, 文本, 级别="常规"):
        if self.API:
            try:
                self.API.日志(文本, 级别)
                return
            except Exception:
                pass
        print("[插件] " + 文本, file=sys.stderr)

    def _实例化(self, 模, 模块路径, manifest=None, 目录名=""):
        """找模块里的 `插件` 子类，用 manifest 建元数据，实例化。"""
        if manifest is None:
            manifest = {}
        状态 = getattr(self, "_启停", None)
        if 状态 is None:
            状态 = _读状态()
            self._启停 = 状态

        # 找插件子类（继承 插件 的、且不是插件 本身）
        类们 = []
        for 属名 in dir(模):
            if 属名.startswith("_"):
                continue
            对象 = getattr(模, 属名, None)
            if (isinstance(对象, type) and issubclass(对象, 插件)
                    and 对象 is not 插件):
                类们.append(对象)

        for 类 in 类们:
            元 = _建元数据(manifest, 模块路径, 目录名)
            try:
                实例 = 类()
            except Exception as e:
                self._日志("%s 实例化失败：%s: %s" % (元.名, type(e).__name__, e), "错误")
                continue
            实例.元数据 = 元
            实例.API = self.API
            if 元.名 in 状态:
                元.启用 = bool(状态[元.名])
            try:
                实例.当载入()
            except Exception as e:
                self._日志("%s.当载入() 出错：%s" % (元.名, e), "错误")
            元.实例 = 实例
            self.实例们.append({
                "元": 元, "实例": 实例,
                "钩子": 收钩子(实例), "优先级": 元.优先级,
            })

    def _排序(self):
        self.实例们.sort(key=lambda x: x["优先级"])

    # ------------------------------------------------------------ 调度
    def _跑(self, 测, ctx):
        for 项 in self.实例们:
            if not 项["元"].启用:
                continue
            try:
                回 = 测(项["钩子"], 项["实例"])
            except Exception as e:
                self._日志("%s 钩子出错：%s: %s" % (项["元"].名, type(e).__name__, e), "错误")
                continue
            if isinstance(回, dict):
                return 回
        return None

    def 调消息(self, ctx):
        def 测(钩, 实例):
            for 函 in 钩["message"]:
                回 = 函(ctx)
                if isinstance(回, dict):
                    return 回
            return None
        return self._跑(测, ctx)

    def 调指令(self, 指令, ctx):
        """调指令钩子。精确匹配优先，再前缀匹配。

        敏感指令（@on_command(敏感=True)）在执行前过安全门。
        """
        def 测(钩, 实例):
            def _跑前过闸(函):
                if not getattr(函, "_插件敏感", False):
                    return True, ""
                from 核心.框架.敏感门 import 闸
                return 闸(指令, ctx)
            for 函 in 钩["command"].get(指令, []):
                拦, 回 = _跑前过闸(函)
                if 拦:
                    return {"text": 回}
                回 = 函(ctx)
                if isinstance(回, dict):
                    return 回
            for 名, 函们 in 钩["command"].items():
                if 名 and 指令.startswith(名):
                    for 函 in 函们:
                        拦, 回 = _跑前过闸(函)
                        if 拦:
                            return {"text": 回}
                        回 = 函(ctx)
                        if isinstance(回, dict):
                            return 回
            return None
        return self._跑(测, ctx)

    def 调事件(self, 事件种们, ctx):
        if isinstance(事件种们, str):
            事件种们 = [事件种们]
        def 测(钩, 实例):
            桶 = 钩["event"]
            顺序 = list(事件种们) + ["*"]
            for 种 in 顺序:
                for 函 in 桶.get(种, []):
                    回 = 函(ctx)
                    if isinstance(回, dict):
                        return 回
            return None
        return self._跑(测, ctx)

    # ------------------------------------------------------------ 管理
    def 插件表(self):
        return [{"名": x["元"].名, "简介": x["元"].简介, "版本": x["元"].版本,
                 "优先级": x["元"].优先级, "启用": x["元"].启用,
                 "模块": x["元"].模块路径} for x in self.实例们]

    def 停用(self, 名):
        """停用一个插件：钩子实例、能力、服务、扩展导出一起关门。

        只有模块级注册（没有插件子类实例）的插件也要能停，
        所以按 manifest 名字兜底，不能只认实例。
        """
        命中 = False
        for x in self.实例们:
            if x["元"].名 == 名:
                x["元"].启用 = False
                命中 = True
        if not 命中 and str(名) not in getattr(self, "_插件入口", {}):
            return False
        self._同步启停(名, False)
        _服务表.停用插件(名)
        self._存启停(名, False)
        return True

    def 卸下(self, 名):
        """把插件从进程里整个摘掉（不重新载）：实例/能力/服务/导出/模块缓存全清。

        用于「删插件」后立刻生效 —— 只摘这一个，不重排、不动别的插件。
        """
        名 = str(名)
        路们 = list(dict.fromkeys(
            x["元"].模块路径 for x in self.实例们 if x["元"].名 == 名))
        命中 = bool(路们)
        for p in 路们:
            self._卸载模块(p)
        入口 = getattr(self, "_插件入口", {})
        if 名 in 入口:
            命中 = True
            入口.pop(名, None)
        self._同步启停(名, False)
        self._存启停(名, False)
        return 命中

    def 启用(self, 名):
        命中 = next((x for x in self.实例们 if x["元"].名 == 名), None)
        if 命中:
            self._存启停(名, True)
            return self.重载(名)
        插件项 = getattr(self, "_插件入口", {}).get(str(名))
        if not 插件项:
            return False
        self._存启停(名, True)
        manifest, 子, 子路, 包前缀 = 插件项
        好 = self._载入插件(manifest, 子, 子路, 包前缀)
        if not 好:
            self._日志("%s 启用失败：模块载入出错" % 名, "错误")
            return False
        self._同步启停(名, True)
        self._排序()
        _服务表.拉起全部()
        return True

    def _同步启停(self, 名, 开):
        """统一能力/服务/扩展接口的插件启用位。"""
        _能力表.插件状态(名, bool(开))
        _服务表.插件状态(名, bool(开))
        _扩展接口.设置启用(名, bool(开))

    def _存启停(self, 名, 开):
        书 = _读状态()
        书[名] = bool(开)
        _写状态(书)
        self._启停 = 书

    # ------------------------------------------------------------ 热重载
    def _清模块(self, 插件名):
        for 路径 in list(sys.modules):
            if 路径.startswith("核心.插件.%s." % 插件名) or 路径 == "核心.插件.%s" % 插件名:
                sys.modules.pop(路径, None)
        _扩展接口.注销(插件名)

    def _卸载模块(self, 模块路径):
        摘 = []
        for x in list(self.实例们):
            if x["元"].模块路径 != 模块路径:
                continue
            名 = x["元"].名
            try:
                x["实例"].当卸载()
            except Exception as e:
                self._日志("%s.当卸载() 出错：%s" % (名, e), "错误")
            self.实例们.remove(x)
            摘.append(x["元"])
            _服务表.停用插件(名)
            _能力表.注销插件(名)
            _扩展接口.注销(名)
            self._清模块(名)
        if 模块路径 in self.已载:
            self.已载.remove(模块路径)
        return 摘

    def 重载(self, 名) -> bool:
        """整插件热重载：卸干净（实例/能力/服务/导出/模块缓存）再按 manifest 重新载入。"""
        self._启停 = None
        插件名, 模块路径 = str(名), None
        for x in self.实例们:
            if x["元"].名 == 名 or x["元"].模块路径 == 名:
                插件名 = x["元"].名
                模块路径 = x["元"].模块路径
                break
        插件项 = getattr(self, "_插件入口", {}).get(插件名)
        if not 插件项 and not 模块路径:
            模块路径 = 名 if str(名).startswith(("核心.插件.", "外部插件.")) else None
        if not 插件项 and not 模块路径:
            return False
        # 卸掉该插件的所有实例模块（命令插件可能有多个实现文件）
        路径们 = []
        for x in list(self.实例们):
            if x["元"].名 == 插件名 and x["元"].模块路径 not in 路径们:
                路径们.append(x["元"].模块路径)
        if not 路径们 and 模块路径:
            路径们 = [模块路径]
        for p in 路径们:
            self._卸载模块(p)
        try:
            if 插件项:
                manifest, 子, 子路, 包前缀 = 插件项
                好 = self._载入插件(manifest, 子, 子路, 包前缀)
                if not 好:
                    raise RuntimeError("模块载入出错")
            else:
                with _能力表.注册上下文(插件名), _服务表.注册上下文(插件名):
                    模 = sys.modules.get(模块路径)
                    if 模 is not None:
                        模 = importlib.reload(模)
                    else:
                        模 = importlib.import_module(模块路径)
                    self._实例化(模, 模块路径, {"名": 插件名}, "")
                if 模块路径 not in self.已载:
                    self.已载.append(模块路径)
            开 = bool(_读状态().get(插件名, True))
            self._同步启停(插件名, 开)
            if 开:
                _服务表.拉起全部()
            self._排序()
            return True
        except Exception as e:
            self._日志("%s 热重载失败：%s: %s" % (插件名, type(e).__name__, e), "错误")
            return False

    def 重载全部(self) -> int:
        模块们 = list(self.已载)
        return sum(1 for m in 模块们 if self.重载(m))


# ---------------------------------------------------------------- 全局单例
_全局加载器 = None


def 取加载器(API=None):
    global _全局加载器
    if _全局加载器 is None:
        _全局加载器 = 插件加载器(API)
    return _全局加载器


def 载入全部插件(目录="核心/插件", API=None):
    return 取加载器(API).载入全部(目录)
