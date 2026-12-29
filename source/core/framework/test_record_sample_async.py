#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试学习样本旁路派发：慢插件/坏插件不能把主对话链路卡住（永久测试，不连网）。

样本采集点在「判断接否」「私聊」「回复后」，都不用 record() 的返回值；
而 record() 是同步插件 RPC，学习卡片积压时会逼近 30s 对象超时，
把每条消息的主链路一起拖死。这里锁住：record_sample 立即返回、后台尽力执行、
异常不外泄。
"""

import os
import sys
import threading
import time

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import brain as 脑  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_慢插件不阻塞():
    原lc = 脑._lc
    门 = threading.Event()
    收到 = []
    try:
        脑._lc = lambda 名, 默认=None: (lambda *a, **k: (收到.append((a, k)), 门.wait(1.5))) if 名 == "学习.record" else 默认
        t0 = time.time()
        回 = 脑.record_sample("group", "某群：你好", extra="回的是：X")
        耗时 = time.time() - t0
        是(回 is None, "旁路采样不返回值")
        是(耗时 < 0.3, "慢插件不该阻塞主链路，实际 %.3fs" % 耗时)
        门.set()
        for _ in range(30):
            if 收到:
                break
            time.sleep(0.02)
        是(len(收到) == 1, "后台要真的派发一次：%r" % 收到)
        是(收到[0][0] == ("group", "某群：你好"), "参数要原样透传：%r" % 收到)
        是(收到[0][1].get("extra") == "回的是：X", "extra 要透传：%r" % 收到)
    finally:
        门.set()
        脑._lc = 原lc


def 测_坏插件不外泄():
    原lc = 脑._lc
    跑完 = threading.Event()
    try:
        def 坏(*a, **k):
            try:
                raise RuntimeError("插件挂了")
            finally:
                跑完.set()

        脑._lc = lambda 名, 默认=None: 坏 if 名 == "学习.record" else 默认
        回 = 脑.record_sample("chat", "对方：在吗")
        是(回 is None, "坏插件也返回 None")
        是(跑完.wait(1.0), "后台仍要尝试执行")
    finally:
        脑._lc = 原lc


def 测_无能力优雅降级():
    原lc = 脑._lc
    try:
        脑._lc = lambda 名, 默认=None: None
        是(脑.record_sample("own", "我：好") is None, "没有学习.record 时直接跳过")
    finally:
        脑._lc = 原lc


if __name__ == "__main__":
    测_慢插件不阻塞()
    测_坏插件不外泄()
    测_无能力优雅降级()
    print("PASS —— 测试学习样本旁路 全绿，共 %d 断言" % 断言数[0])
