#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试兜底软话.py —— 两次都没拿到正文时的兜底话术（永久测试，不连网）。

2026-12-18 用户：「为什么群里时不时就说自己刚卡了一下」。
bot.log 实锤：那句写死的「唔……我刚卡了一下，你说的我记着呢。」从 12-14 起
念了 41 遍（全是上游风控挡住、两次都没拿到正文）。改成池子轮换、避开
said_recent 里最近说过的句子。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试兜底软话.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework.dialogue_flow import 兜底软话, 兜底软话池  # noqa: E402
from core.framework.runtime_state import GLOBAL  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_池子本身():
    是(len(兜底软话池) >= 4, "池子太小，轮换不起来")
    for s in 兜底软话池:
        是(bool(str(s).strip()), "池子里有空的句子")
        是(len(s) <= 40, "兜底话术不该太长：%s" % s)
        是("我刚卡了一下" not in s, "别再念「我刚卡了一下」那句死台词")
    是(len(set(兜底软话池)) == len(兜底软话池), "池子里有重复句")


def 测_返回值在池子里():
    for _ in range(50):
        是(兜底软话() in 兜底软话池, "兜底软话() 返回了池子外的句子")


def 测_避开最近说过的():
    旧 = GLOBAL.get("said_recent")
    try:
        说过 = list(兜底软话池[:-1])
        GLOBAL["said_recent"] = 说过
        for _ in range(50):
            是(兜底软话() == 兜底软话池[-1],
               "最近说过的还被挑中：said_recent 没被避开")
    finally:
        if 旧 is None:
            GLOBAL.pop("said_recent", None)
        else:
            GLOBAL["said_recent"] = 旧


def 测_全说过也不崩():
    旧 = GLOBAL.get("said_recent")
    try:
        GLOBAL["said_recent"] = list(兜底软话池)
        是(兜底软话() in 兜底软话池, "全撞车时也该返回池子里的一句")
    finally:
        if 旧 is None:
            GLOBAL.pop("said_recent", None)
        else:
            GLOBAL["said_recent"] = 旧


if __name__ == "__main__":
    测_池子本身()
    测_返回值在池子里()
    测_避开最近说过的()
    测_全说过也不崩()
    print("PASS —— 测试兜底软话 全绿，共 %d 断言" % 断言数[0])
