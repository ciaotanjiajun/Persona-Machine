#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试历史上限.py —— 会话历史的独立字数上限（永久测试，不连网）。

2026-12-18：主群 922305427 的会话历史涨到 1207 条 / 3.8 万字，而唯一的
闸门 记忆.enforce_cap 是「窗口 × 0.8 = 21.7 万字」—— 那是防爆上下文的，
不是防贵的；每轮整包重发，包越大越容易被上游整包风控。

改法：对话大脑.截历史上限(hist, cap)，cap 取 `context_history_chars`
（0 / 留空 / 脏值 = 不限，等于老行为）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试历史上限.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework.brain import 截历史上限, _条字数  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _造(轮数, 每句=50):
    """造 轮数 轮问答：user 一句、assistant 一句。"""
    out = []
    for i in range(轮数):
        out.append({"role": "user", "content": "他说的第 %d 句" % i + "x" * 每句})
        out.append({"role": "assistant", "content": "她回的第 %d 句" % i + "y" * 每句})
    return out


def 测_不限就原样():
    h = _造(50)
    for cap in (0, None, "", "abc"):
        是(len(截历史上限(h, cap)) == len(h), "cap=%r 不该裁" % (cap,))
    是(截历史上限([], 100) == [], "空历史要原样返回")


def 测_按上限截且留最近():
    h = _造(100, 每句=100)
    total = sum(_条字数(m) for m in h)
    小 = 截历史上限(h, total // 4)
    是(sum(_条字数(m) for m in 小) <= total // 4, "没截到上限内")
    是(len(小) < len(h), "该丢掉一部分")
    是(小[-1] is h[-1], "最新一条必须留着")
    是(小[0] is not h[0], "最老的该丢掉")


def 测_不切断一次问答():
    h = _造(60, 每句=200)
    total = sum(_条字数(m) for m in h)
    小 = 截历史上限(h, total // 3)
    是(小[0].get("role") == "user", "历史不能从「她回的那句」开头，会像自言自语")
    # 相邻的问答必须成套：user 后面紧跟 assistant
    for i in range(0, len(小) - 1, 2):
        是(小[i].get("role") == "user" and 小[i + 1].get("role") == "assistant",
           "第 %d 对问答错位了" % i)


def 测_最后一条本身超上限():
    h = _造(10, 每句=50) + [{"role": "user", "content": "长" * 5000}]
    小 = 截历史上限(h, 100)
    是(len(小) == 1 and 小[-1] is h[-1], "最后一条再长也得留着（否则她看不见刚说的话）")


def 测_条字数口径():
    是(_条字数({"content": "abc"}) == 3, "纯文本按字数")
    是(_条字数({"content": None}) == 0, "空内容算 0")
    是(_条字数({"content": [{"type": "text", "text": "ab"},
                            {"type": "image_url", "image_url": {"url": "http://x/1.jpg"}}]})
       == 2 + len("http://x/1.jpg"), "图文混排要按两段之和")


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
