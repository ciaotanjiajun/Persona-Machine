#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试聊天档案清理后时间戳格式不坏（永久测试，不连网、不读现网档案）。

purge_old 读出来的是浮点秒，写回必须过 _ts_walk("out") 转回 TS_FMT；
直接 json.dumps 会留下裸数字，下次 jsonl_read 按 0 处理、再下次清理全删。
"""

import json
import os
import sys
import tempfile
import time

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import chat_archive as 档  # noqa: E402
from core.framework.storage import TS_FMT, jsonl_append, jsonl_read  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_清理后幸存记录时间仍是可读格式():
    原路径 = dict(档.HISTORY_PATHS)
    with tempfile.TemporaryDirectory() as td:
        群 = os.path.join(td, "群聊全档.jsonl")
        档.HISTORY_PATHS = {"group": 群, "private": os.path.join(td, "私聊全档.jsonl")}
        旧 = time.time() - 20 * 86400
        新 = time.time() - 3600
        jsonl_append(群, {"ts": 旧, "kind": "group", "text": "旧消息"})
        jsonl_append(群, {"ts": 新, "kind": "group", "text": "新消息"})
        try:
            删 = 档.purge_old(days=7)
            是(删 == 1, "应只删掉 1 条过期消息：%d" % 删)
            原行 = [json.loads(l) for l in open(群, encoding="utf-8") if l.strip()]
            是(len(原行) == 1 and 原行[0]["text"] == "新消息", "幸存消息内容要在")
            是(isinstance(原行[0]["ts"], str), "磁盘上的 ts 必须是可读字符串，不能是裸数字：%r" % 原行[0]["ts"])
            time.strptime(原行[0]["ts"], TS_FMT)
            读回 = jsonl_read(群)
            是(len(读回) == 1 and abs(读回[0]["ts"] - 新) < 2,
               "读回后浮点秒要保住，不能被按 0 处理：%r" % 读回)
            是(档.purge_old(days=7) == 0, "再清一次不该误删幸存消息")
        finally:
            档.HISTORY_PATHS = 原路径


if __name__ == "__main__":
    测_清理后幸存记录时间仍是可读格式()
    print("PASS —— 测试档案清理格式 全绿，共 %d 断言" % 断言数[0])
