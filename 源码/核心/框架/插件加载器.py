#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件加载器 —— 照 AstrBot 的 StarLoader / star_manager。

职责：扫 `核心/插件/<类>/` 下每个 .py，import 它（@注册插件 自动登记），
把登记的插件类实例化、注入 API 门面、收好钩子索引，然后提供统一的调度入口。
支持热重载/启停。

    加载器 = 插件加载器(API门面)
    加载器.载入全部("核心/插件")        # 扫目录加载所有插件
    回 = 加载器.调消息(ctx)             # 消息进来调度
    回 = 加载器.调指令("天气", ctx)     # 指令调度
    回 = 加载器.调事件("notice", ctx)   # 事件调度

调度约定（对齐 AstrBot pipeline 的"谁接谁短路"）：按优先级跑钩子，
谁返回 dict 就短路不再往下，全 None 就返回 None 让基础对话（对话大脑）接。
"""
from __future__ import annotations

import importlib
import json
import os
import pkgutil
import sys

from .插件注册 import 插件注册表
from .钩子 import 收钩子

# 基础对话最末（没有插件接才轮到它）
基础对话优先级 = 100


# ---------------------------------------------------------------- 启停落盘
# 插件的启用/停用要跨进程记住：控制台改的是盘上的这份，机器人这边读它恢复。
# 默认全启用，所以文件里大多是「停用的那几个」；没记的按默认（启用）走。
def _状态路径():
    try:
        from .运行状态 import _machine_path
        return _machine_path("插件状态.json")
    except Exception:                      # noqa: BLE001
        return os.path.join("数据", "配置", "插件状态.json")


def _读状态() -> dict:
    """读启停状态 {插件名: bool}。坏文件当空。"""
    try:
        with open(_状态路径(), encoding="utf-8") as f:
            书 = json.load(f)
        return 书 if isinstance(书, dict) else {}
    except Exception:                      # noqa: BLE001
        return {}


def _写状态(书: dict):
    """把 {插件名: bool} 落盘。坏盘/权限错也不拖垮调用。"""
    try:
        路 = _状态路径()
        os.makedirs(os.path.dirname(路), exist_ok=True)
        with open(路, "w", encoding="utf-8") as f:
            json.dump(书, f, ensure_ascii=False, indent=2)
    except Exception:                      # noqa: BLE001
        pass


class 插件加载器:
    """加载 + 调度插件。"""

    def __init__(self, API=None):
        self.API = API                  # 插件 API 门面（发消息/取配置等）
        self.实例们 = []                 # [{"元","实例","钩子","优先级"}]
        self.已载 = []                   # 已加载的模块路径

    # ------------------------------------------------------------ 加载
    def 载入全部(self, 目录, 包前缀="核心.插件") -> list:
        """扫 `目录` 下每个子目录（=一个插件类），import 里的 .py，实例化登记的插件。"""
        self.已载 = []
        if not os.path.isdir(目录):
            return self.已载
        for 子 in sorted(os.listdir(目录)):
            子路 = os.path.join(目录, 子)
            if not os.path.isdir(子路) or 子.startswith(("_", ".")):
                continue
            for 信息 in pkgutil.iter_modules([子路]):
                if 信息.name.startswith("_"):
                    continue
                模块路径 = "%s.%s.%s" % (包前缀, 子, 信息.name)
                try:
                    模 = importlib.import_module(模块路径)
                    self._实例化(模, 模块路径)
                    self.已载.append(模块路径)
                except Exception as e:      # noqa: BLE001 —— 单个插件坏了不拖垮整体
                    self._日志("%s 加载失败：%s: %s" % (模块路径, type(e).__name__, e), "错误")
        self._排序()
        return self.已载

    def 载入外部(self, 目录) -> list:
        """扫外部插件目录里每个 .py，按文件路径 import（不依赖 核心.插件 包）。

        别人写插件：把 .py 丢进外部目录（默认 ~/.persona-plugins/）即生效，
        不用碰主仓库、不用管包路径。每个 .py 顶层 @注册插件 自动登记。
        支持二级子目录（按类分组），也支持直接平铺 .py。
        """
        import importlib.util
        if not 目录 or not os.path.isdir(目录):
            return []
        外部前缀 = "外部插件"
        已载 = []
        # 收集要加载的 .py：平铺的 + 二级子目录里的
        待载 = []   # (显示名, 文件路径)
        for 条目 in sorted(os.listdir(目录)):
            全 = os.path.join(目录, 条目)
            if 条目.startswith(("_", ".")):
                continue
            if os.path.isfile(全) and 条目.endswith(".py"):
                待载.append((os.path.splitext(条目)[0], 全))
            elif os.path.isdir(全):
                for 子 in sorted(os.listdir(全)):
                    子路 = os.path.join(全, 子)
                    if 子.startswith(("_", ".")) or not os.path.isfile(子路) or not 子.endswith(".py"):
                        continue
                    待载.append(("%s.%s" % (条目, os.path.splitext(子)[0]), 子路))
        for 显示名, 文件路 in 待载:
            模块路径 = "%s.%s" % (外部前缀, 显示名.replace(os.sep, "."))
            try:
                spec = importlib.util.spec_from_file_location(模块路径, 文件路)
                if spec is None or spec.loader is None:
                    continue
                模 = importlib.util.module_from_spec(spec)
                # 先登记进 sys.modules，插件内部互引/重载才找得到
                sys.modules[模块路径] = 模
                spec.loader.exec_module(模)
                self._实例化(模, 模块路径)
                已载.append(模块路径)
            except Exception as e:      # noqa: BLE001 —— 单个插件坏了不拖垮整体
                self._日志("外部插件 %s 加载失败：%s: %s" % (显示名, type(e).__name__, e), "错误")
        self._排序()
        return 已载

    # ------------------------------------------------------------ 热重载（含外部插件）

    def _日志(self, 文本, 级别="常规"):
        """写日志（走 API 门面；没挂就落 stderr）。"""
        if self.API:
            try:
                self.API.日志(文本, 级别)
                return
            except Exception:      # noqa: BLE001
                pass
        print("[插件] " + 文本, file=sys.stderr)

    def _实例化(self, 模, 模块路径):
        """把模块里刚登记（且还没实例化）的插件类实例化、注入 API、收钩子。

        实例化后按盘上的「插件状态.json」恢复启停 —— 控制台改的那份，这里读回来。
        """
        状态 = getattr(self, "_启停", None)
        if 状态 is None:
            状态 = _读状态()
            self._启停 = 状态
        for 元 in 插件注册表:
            if 元.模块路径 != 模块路径 or 元.实例 is None:
                continue
            if isinstance(元.实例, type):   # 还是「类」，没实例化过
                类 = 元.实例
                try:
                    实例 = 类()
                except Exception as e:      # noqa: BLE001 —— 构造坏了跳过本插件
                    self._日志("%s 实例化失败：%s: %s" % (元.名, type(e).__name__, e), "错误")
                    continue
                实例.元数据 = 元
                实例.API = self.API
                # 恢复启停：盘上记了就按盘上的来，没记就用默认（注册时的 元.启用）
                if 元.名 in 状态:
                    元.启用 = bool(状态[元.名])
                try:
                    实例.当载入()
                except Exception as e:      # noqa: BLE001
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
        """按优先级跑所有插件，谁返回 dict 短路。单个插件钩子抛异常不拖垮整体。"""
        for 项 in self.实例们:
            if not 项["元"].启用:
                continue
            try:
                回 = 测(项["钩子"], 项["实例"])
            except Exception as e:      # noqa: BLE001 —— 插件钩子崩了跳过，继续下一个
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
        """调指令钩子。精确匹配优先，再前缀匹配（"记住xxx" 命中 @on_command("记住")）。"""
        def 测(钩, 实例):
            # 1. 精确匹配
            for 函 in 钩["command"].get(指令, []):
                回 = 函(ctx)
                if isinstance(回, dict):
                    return 回
            # 2. 前缀匹配（带参数的指令，如 "记住xxx" → @on_command("记住")）
            for 名, 函们 in 钩["command"].items():
                if 名 and 指令.startswith(名):
                    for 函 in 函们:
                        回 = 函(ctx)
                        if isinstance(回, dict):
                            return 回
            return None
        return self._跑(测, ctx)

    def 调事件(self, 事件种们, ctx):
        """调事件钩子。`事件种们` 可以是 str 或 list[str]，按顺序匹配，
        再兜底 `@on_event("*")`。谁返回 dict 谁短路。

        约定：@on_event("poke") 匹配细种（notice_type），
        @on_event("notice") 匹配大类（post_type），@on_event("*") 全收。
        """
        if isinstance(事件种们, str):
            事件种们 = [事件种们]
        def 测(钩, 实例):
            桶 = 钩["event"]
            顺序 = []
            for 种 in list(事件种们) + ["*"]:
                if 种 not in 顺序:
                    顺序.append(种)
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
        for x in self.实例们:
            if x["元"].名 == 名:
                x["元"].启用 = False
                self._存启停(名, False)
                return True
        return False

    def 启用(self, 名):
        for x in self.实例们:
            if x["元"].名 == 名:
                x["元"].启用 = True
                self._存启停(名, True)
                return True
        return False

    def _存启停(self, 名, 开):
        """把一个插件的启停落盘（跨进程：控制台也写同一份）。"""
        书 = _读状态()
        书[名] = bool(开)
        _写状态(书)
        self._启停 = 书

    # ------------------------------------------------------------ 热重载
    def _卸载模块(self, 模块路径):
        """卸载某模块的插件：调当卸载、从 实例们/注册表 摘掉。返回卸掉的元数据列表。"""
        摘 = []
        for x in list(self.实例们):
            if x["元"].模块路径 != 模块路径:
                continue
            try:
                x["实例"].当卸载()
            except Exception as e:                  # noqa: BLE001
                self._日志("%s.当卸载() 出错：%s" % (x["元"].名, e), "错误")
            self.实例们.remove(x)
            摘.append(x["元"])
        from .插件注册 import 按模块清理
        按模块清理(模块路径)
        if 模块路径 in self.已载:
            self.已载.remove(模块路径)
        return 摘

    def 重载(self, 名) -> bool:
        """热重载一个插件（按插件名或模块路径）。卸旧 → reload 模块 → 重新实例化。"""
        self._启停 = None       # 重载前重读盘上的启停（控制台可能刚改）
        # 先定位模块路径
        模块路径 = None
        for x in self.实例们:
            if x["元"].名 == 名 or x["元"].模块路径 == 名:
                模块路径 = x["元"].模块路径
                break
        if not 模块路径:
            模块路径 = 名 if 名.startswith("核心.插件.") else None
        if not 模块路径:
            return False
        self._卸载模块(模块路径)
        try:
            模 = sys.modules.get(模块路径)
            if 模 is not None:
                模 = importlib.reload(模)          # 重跑 @注册插件，重新登记
            else:
                模 = importlib.import_module(模块路径)
            self._实例化(模, 模块路径)
            if 模块路径 not in self.已载:
                self.已载.append(模块路径)
            self._排序()
            return True
        except Exception as e:                      # noqa: BLE001 —— 重载坏了不拖垮整体
            self._日志("%s 热重载失败：%s: %s" % (模块路径, type(e).__name__, e), "错误")
            return False

    def 重载全部(self) -> int:
        """热重载所有已载插件。返回成功个数。"""
        模块们 = list(self.已载)
        成功 = 0
        for 模块路径 in 模块们:
            if self.重载(模块路径):
                成功 += 1
        return 成功


# ---------------------------------------------------------------- 全局单例
_全局加载器 = None


def 取加载器(API=None):
    """取全局插件加载器（懒建）。对话流程用它调度插件钩子。"""
    global _全局加载器
    if _全局加载器 is None:
        _全局加载器 = 插件加载器(API)
    return _全局加载器


def 载入全部插件(目录="核心/插件", API=None):
    """载入插件目录里所有钩子插件。返回已载模块列表。"""
    return 取加载器(API).载入全部(目录)
