"""日志写入：时间戳 + 行尾〔人格｜平台?〕，测试进程不落盘。
"""


import os
import re
import sys
import threading
import time

from core.framework.path import LOG_PATH, 人格
from core.framework.context import 平台

_TB_HEAD = "Traceback (most recent call last):"
_TB_FRAME = re.compile(r'^\s*File "(.+)", line (\d+), in (.+?)\s*$')


def _单行(msg):
    """把可能多行的消息压成一行，守住「一行一条」铁律。

    多处把 traceback.format_exc()（多行、末尾还自带 \\n）整块塞进 log()：
    以前只有第一行带时间戳，堆栈行裸奔，行尾〔人格｜平台〕还被挤成单独一行，
    日志页看着乱、也断了 `^YYYY-MM-DD HH:MM:SS [标签]` 的行正则。
    这里统一折叠：堆栈抽「文件:行 函数 → … → 异常」摘要，普通多行用 ' | '
    连接，保证每条日志恰好一行、时间戳开头、行尾标记收尾。
    """
    rows = [r.rstrip() for r in str(msg if msg is not None else "").splitlines()]
    rows = [r for r in rows if r.strip() and set(r.strip()) != {"^"}]
    if not rows:
        return ""
    if any(_TB_HEAD in r for r in rows):
        prefix, frames, last = "", [], ""
        for r in rows:
            s = r.strip()
            if _TB_HEAD in s:                      # 「阶段出错：Traceback…」同行时留前缀
                prefix = s.split(_TB_HEAD, 1)[0].strip()
                continue
            if set(s) == {"^"}:
                continue
            m = _TB_FRAME.match(s)
            if m:
                frames.append("%s:%s %s" % (os.path.basename(m.group(1)), m.group(2), m.group(3)))
            elif not r.startswith((" ", "\t")):   # 顶格的是最终异常行，缩进的是源码行
                last = s
        out = " → ".join(frames[-4:])             # 留最近 4 帧，够定位又不刷屏
        if last:
            out = (out + " → " if out else "") + last
        body = out or "堆栈异常"
        if prefix:
            sep = "" if prefix.endswith(("：", ":")) else "："
            return prefix + sep + body
        return body
    return " | ".join(" ".join(r.split()) for r in rows)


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
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), _单行(msg))
    _尾 = "〔%s%s〕" % (人格, ("｜" + 平台()) if 平台() else "")
    with _log_lock:
        if not _是测试进程:
            try:
                with open(LOG_PATH, "a", encoding="utf-8") as f:
                    f.write(line + _尾 + "\n")
            except Exception:
                pass
        print(line + _尾, flush=True)
