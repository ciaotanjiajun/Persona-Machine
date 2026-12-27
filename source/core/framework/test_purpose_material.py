#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试目的素材.py —— 目的提炼的素材上限（永久测试，不连网）。

2026-12-18：每 45 分钟一次的「目的提炼」把 12 个群的全部近况（5.7 万行 / 158 万字）
+ 全部记忆（8 万字）原样塞成一条提示词 → 整包 180 万字，被 clip 硬砍到 27 万字再发。
一天 32 次 × 27 万字；116 次「判断」风控里 62 次就是这条大包。

改法：`_goal_materials()` 按 `生活现场.目的素材字数`（默认 30000）封顶，
记着的事占四成、群里刚在聊占六成（每群只取最近 20 行）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试目的素材.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import runtime_state as 状态  # noqa: E402
from core.framework import extension_api as 扩展接口  # noqa: E402
import core.plugin.life_scene.life_scene as 现场  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


class _假记忆:
    MEMORY = {}

    @staticmethod
    def open_questions():
        return "为什么天是蓝的？"


class _假空记忆:
    MEMORY = {}

    @staticmethod
    def open_questions():
        return ""


def _装桩(记忆=_假记忆):
    """把扩展接口.模块 换成假插件：不连插件宿主，纯本进程算。"""
    扩展接口.模块 = lambda 名: 记忆


def 测_素材封顶():
    _装桩()
    原 = dict(状态.GROUP_RECENT)
    状态.GROUP_RECENT.clear()
    for g in range(12):
        状态.GROUP_RECENT[str(g)] = ["QQ%d：群里说的第 %d 句，随便聊点什么" % (i, i)
                                    for i in range(5000)]
    _假记忆.MEMORY = {"1": [{"text": "记着的事" * 20}] * 500}
    try:
        素材 = 现场._goal_materials()
    finally:
        状态.GROUP_RECENT.clear()
        状态.GROUP_RECENT.update(原)
    cap = 现场._素材上限()
    是(len(素材) <= cap + 500, "素材没封顶：%d 字（上限 %d）" % (len(素材), cap))
    是(len(素材) >= cap // 2, "截得太狠，素材都快没了：%d 字" % len(素材))
    是("群里刚在聊：" in 素材, "群聊那一路丢了")
    是("记着的事：" in 素材, "记忆那一路丢了")


def 测_每群只取最近二十行():
    _装桩(_假空记忆)
    原 = dict(状态.GROUP_RECENT)
    状态.GROUP_RECENT.clear()
    状态.GROUP_RECENT["g1"] = ["第 %d 行" % i for i in range(200)]
    状态.GROUP_RECENT["g2"] = ["甲 %d" % i for i in range(200)]
    try:
        素材 = 现场._goal_materials()
    finally:
        状态.GROUP_RECENT.clear()
        状态.GROUP_RECENT.update(原)
    是("第 199 行" in 素材, "最新的一行没留")
    是("第 0 行" not in 素材, "陈年老行也被塞进来了")
    是("甲 199" in 素材, "第二个群没带上")
    是("甲 0" not in 素材, "第二个群的陈年老行也被塞进来了")


def 测_小数据不误伤():
    _装桩(_假空记忆)
    原 = dict(状态.GROUP_RECENT)
    状态.GROUP_RECENT.clear()
    状态.GROUP_RECENT["g1"] = ["甲：早", "乙：早"]
    try:
        素材 = 现场._goal_materials()
    finally:
        状态.GROUP_RECENT.clear()
        状态.GROUP_RECENT.update(原)
    是("甲：早" in 素材 and "乙：早" in 素材, "小数据被误截了")
    是(len(素材) < 500, "小数据不该被撑大")


def 测_上限读配置():
    是(现场._素材上限() >= 2000, "上限必须至少 2000 字")
    原 = dict(状态.CFG.get("生活现场") or {})
    try:
        状态.CFG["生活现场"]["目的素材字数"] = 2000
        是(现场._素材上限() == 2000, "配了 2000 就该用 2000")
        状态.CFG["生活现场"]["目的素材字数"] = 10
        是(现场._素材上限() == 2000, "配得过小要兜到 2000 下限")
        状态.CFG["生活现场"]["目的素材字数"] = "abc"
        是(现场._素材上限() == 30000, "脏值要退回 30000")
        状态.CFG["生活现场"].pop("目的素材字数", None)
        是(现场._素材上限() == 30000, "缺项要退回 30000")
    finally:
        状态.CFG["生活现场"] = 原


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
