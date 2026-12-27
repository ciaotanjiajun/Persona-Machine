#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试记忆预算.py —— 每轮注入的记忆总预算（永久测试，不连网、不调模型）。

2026-12-18：`记忆学习.memory_max_chars` 读进来就没人用（0 = 不限），
`记忆.热层字数: 0`、`记忆.检索条数: 0` 也都是不限 —— 三条「不限」叠在一起，
每轮都把一整份记忆注入进去，而这块是每轮整包重发的。

改法：`memory_max_chars` 当真正的总预算 ——
  · 热层先吃六成（`hot_layer` 的 cap 取 min(热层字数, 总预算 × 0.6)）；
  · 检索结果按相关度一个个放，放不下就停（owner / permanent 允许多吃三成）；
  · 0 / 留空 = 不限 = 老行为。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试记忆预算.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

import core.plugin.memory_learning.memory_learning as M  # noqa: E402

断言数 = [0]
原配置 = dict(M.CFG.get("记忆学习") or {})


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _装记忆(条数=80, 每条=200):
    """造一份假记忆：不带 permanent（否则热层被 3650 天冻住，走不到预算那一层）。"""
    import time
    现在 = time.time()
    行 = [{"text": "第 %d 条记忆" % i + "记" * 每条, "tags": [],
           "hits": i, "created": 现在 - i * 3600, "due_at": 现在 + 86400 * 30,
           "state": 0, "rounds": 0, "last": 现在}
          for i in range(条数)]
    M.MEMORY["测试号"] = 行
    return 行


def 测_热层吃六成():
    M.CFG["记忆学习"]["memory_max_chars"] = 6000
    M.CFG["记忆学习"]["记忆"]["热层字数"] = 0          # 热层本身不限
    _装记忆()
    热 = M.hot_layer(M.MEMORY, "测试号")
    是(len(热) <= 6000 * 0.6 + 200, "热层没按总预算的六成收：%d" % len(热))
    是(len(热) > 0, "热层不该被掐成空")


def 测_检索按预算停():
    M.CFG["记忆学习"]["memory_max_chars"] = 6000
    M.CFG["记忆学习"]["记忆"]["热层字数"] = 0
    M.CFG["记忆学习"]["记忆"]["相关阈值"] = 0.0
    M.CFG["记忆学习"]["memory_max_per_user"] = 0
    _装记忆()
    注入 = M.memory_prompt("测试号", "第 3 条记忆")
    是(len(注入) <= 6000 + 600 + 200, "整块没按预算收：%d 字" % len(注入))
    是(len(注入) > 1000, "收得太狠，记忆几乎全没了：%d 字" % len(注入))


def 测_不限就原样():
    M.CFG["记忆学习"]["memory_max_chars"] = 0
    M.CFG["记忆学习"]["记忆"]["热层字数"] = 0
    M.CFG["记忆学习"]["记忆"]["相关阈值"] = 0.0
    M.CFG["记忆学习"]["memory_max_per_user"] = 0
    _装记忆()
    注入 = M.memory_prompt("测试号", "第 3 条记忆")
    # 不限 = 老行为：热层 + 检索原样都在，长度明显超过 6000
    是(len(注入) > 6000, "不限时不该裁剪：%d 字" % len(注入))


def 测_主人和永久的多吃一点():
    M.CFG["记忆学习"]["memory_max_chars"] = 2000
    M.CFG["记忆学习"]["记忆"]["热层字数"] = 0
    M.CFG["记忆学习"]["记忆"]["相关阈值"] = 0.0
    M.CFG["记忆学习"]["memory_max_per_user"] = 0
    行 = _装记忆(条数=40, 每条=100)
    for it in 行[:3]:
        it["tags"] = ["owner"]
    注入 = M.memory_prompt("测试号", "第 1 条记忆")
    是(len(注入) > 0, "主人记忆全被裁掉了")


def main():
    try:
        for 名, 函数 in list(globals().items()):
            if 名.startswith("测_") and callable(函数):
                函数()
    finally:
        M.CFG["记忆学习"] = 原配置
        M.MEMORY.pop("测试号", None)
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
