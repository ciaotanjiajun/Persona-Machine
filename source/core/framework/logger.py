"""日志写入：时间戳 + 行尾〔人格｜平台?〕，测试进程不落盘。
"""


import os
import sys
import threading
import time

from core.framework.path import LOG_PATH, 人格
from core.framework.context import 平台


def _early_log(msg):
    """在 log() 还没定义的时候也能说话（早期启动阶段）。"""
    try:
        log(msg)
    except Exception:                             # noqa: BLE001
        print(msg, flush=True)

_是测试进程 = os.path.basename(sys.argv[0] or "").startswith(("test_", "测试"))

_log_lock = threading.Lock()

def log(msg):
    """流水一行。行尾补一句〔人格｜平台〕—— 控制台的日志页靠它在同一个 bot.log 里
    分出「谁、在哪个平台」说的话。

    为什么放**行尾**而不是时间戳后面：今日统计和日志清理都是按
    `^YYYY-MM-DD HH:MM:SS [标签]` 认行的，时间戳后插字段会把它们的正则弄断。
    """
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    _尾 = "〔%s%s〕" % (人格, ("｜" + 平台()) if 平台() else "")
    with _log_lock:
        if not _是测试进程:
            try:
                with open(LOG_PATH, "a", encoding="utf-8") as f:
                    f.write(line + _尾 + "\n")
            except Exception:
                pass
        print(line + _尾, flush=True)
