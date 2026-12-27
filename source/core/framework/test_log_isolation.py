#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试日志隔离.py —— 永久测试不许把假故障写进生产 bot.log（永久测试，不连网）。

2026-12-19 01:28/01:37 bot.log 里出现
  [目的] 读素材上限失败，按 30000 字走: invalid literal for int() with base 10: 'abc'
  [上下文] 读群近况上限失败，按剩余额度 50000 走: invalid literal ... 'abc'
看着像线上配置被写脏，其实全是 `测试目的素材.py` / `测试群近况上限.py` 在进程内
把 `状态.CFG` 改成脏值测兜底时，插件里的 log() 照常写生产 bot.log 留下的。
一次全套测试 6 个文件往 bot.log 写 17 行假「失败」，看日志的人会当真。

改法：`运行状态._是测试进程`（argv[0] 是 `测试*.py`）；测试进程 log() 只打印不落盘，
线上进程（启动入口 / 插件宿主 / 控制台后端）照写不变。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试日志隔离.py
"""

import os
import shutil
import sys
import tempfile

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import runtime_state as 状态  # noqa: E402
import core.plugin.life_scene.life_scene as 现场  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _日志快照():
    try:
        st = os.stat(状态.LOG_PATH)
        with open(状态.LOG_PATH, "rb") as f:
            return st.st_size, st.st_mtime_ns, f.read()
    except FileNotFoundError:
        return None


def 测_测试进程被认出来():
    是(状态._是测试进程 is True, "跑测试脚本时 _是测试进程 应为 True")
    是(os.path.basename(sys.argv[0]).startswith("test_"), "argv[0] 应指向 test_*.py")


def 测_测试里logs只打印不落盘():
    前 = _日志快照()
    状态.log("【测试探针】这句话不该进生产 bot.log")
    后 = _日志快照()
    是(前 == 后, "测试进程直接调 log() 改动了生产 bot.log")


def 测_插件函数里的日志也不落盘():
    前 = _日志快照()
    旧 = 状态.CFG.get("生活现场")
    备份 = dict(旧) if isinstance(旧, dict) else None
    try:
        if not isinstance(状态.CFG.get("生活现场"), dict):
            状态.CFG["生活现场"] = {}
        状态.CFG["生活现场"]["目的素材字数"] = "abc"
        cap = 现场._素材上限()
    finally:
        if 备份 is None:
            状态.CFG.pop("生活现场", None)
        else:
            状态.CFG["生活现场"] = 备份
    后 = _日志快照()
    是(cap == 30000, "脏值仍应回落 30000（顺带确认这条路径真的走了 log）")
    是(前 == 后, "插件函数里的「读素材上限失败」不该写进生产 bot.log")


def 测_线上进程照写不误伤():
    from core.framework import logger as 日志模块
    原标记 = 日志模块._是测试进程
    原路径 = 日志模块.LOG_PATH
    目录 = tempfile.mkdtemp(prefix="persona-log-test-")
    临时 = os.path.join(目录, "bot.log")
    try:
        日志模块._是测试进程 = False
        日志模块.LOG_PATH = 临时
        状态.log("【线上探针】该落盘")
        with open(临时, encoding="utf-8") as f:
            内容 = f.read()
        是("【线上探针】该落盘" in 内容, "非测试进程的日志没有落盘")
        是("〔伊蕾娜" in 内容, "行尾人格标记丢了")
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
