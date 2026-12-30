#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日志单行规范回归测试（不连网、不写生产 bot.log）。

多行 traceback 塞进 log() 曾让堆栈行裸奔、行尾〔人格｜平台〕被挤成单独一行，
破坏 `^YYYY-MM-DD HH:MM:SS [标签]` 与按行筛选。这里锁住「一条 log = 一行」。
"""

import os
import re
import shutil
import sys
import tempfile

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import logger as 日志模块  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_普通消息不变():
    是(日志模块._单行("[缓存] 输入 453 / 命中 0（0.0%）") ==
       "[缓存] 输入 453 / 命中 0（0.0%）", "普通单行被误改")


def 测_多行堆栈压成单行摘要():
    tb = ("[管线] 阶段_判断接否 阶段出错：Traceback (most recent call last):\n"
          '  File "/home/Rinagi/Downloads/Bot/Machine/source/core/framework/pipeline_entry.py", line 47, in 走管线\n'
          "    _ret = 阶段(ctx)\n"
          "           ^^^^^^^^^\n"
          '  File "/home/Rinagi/Downloads/Bot/Machine/source/core/framework/plugin_rpc.py", line 423, in 请求\n'
          '    raise 宿主超时("等回复 %.1fs 超时" % 超时)\n'
          "core.framework.plugin_rpc.宿主超时: 等回复 30.0s 超时\n")
    out = 日志模块._单行(tb)
    是("\n" not in out, "堆栈折叠后仍有换行")
    是("plugin_rpc.py:423 请求" in out, "丢了关键帧")
    是("宿主超时: 等回复 30.0s 超时" in out, "丢了最终异常")
    是("^^^^" not in out, "源码指示行没去掉")


def 测_普通多行用竖线连接():
    out = 日志模块._单行("第一行\n第二行\n\n   ^^^^\n第三行")
    是(out == "第一行 | 第二行 | 第三行", "普通多行折叠不符：%r" % out)


def 测_落盘每条恰好一行且带行尾标记():
    原标记, 原路径 = 日志模块._是测试进程, 日志模块.LOG_PATH
    目录 = tempfile.mkdtemp(prefix="persona-logfmt-")
    临时 = os.path.join(目录, "bot.log")
    try:
        日志模块._是测试进程 = False
        日志模块.LOG_PATH = 临时
        日志模块.log("[管线] 出错：Traceback (most recent call last):\n"
                     '  File "/x/plugin_rpc.py", line 423, in 请求\n'
                     "    raise 超时()\n"
                     "宿主超时: 等回复 30.0s 超时\n")
        日志模块.log("[路线] 注入失败: 等回复 30.0s 超时")
        with open(临时, encoding="utf-8") as f:
            行们 = f.read().splitlines()
        是(len(行们) == 2, "应恰好 2 行，实际 %d 行：%r" % (len(行们), 行们))
        for 行 in 行们:
            是(bool(re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ", 行)),
               "缺时间戳：%r" % 行)
            是(行.endswith("〔伊蕾娜〕"), "缺行尾人格标记：%r" % 行)
    finally:
        日志模块._是测试进程 = 原标记
        日志模块.LOG_PATH = 原路径
        shutil.rmtree(目录, ignore_errors=True)


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
