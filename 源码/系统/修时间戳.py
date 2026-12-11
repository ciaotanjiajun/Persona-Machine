#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修时间戳 —— 把状态卡里写成「数字」的时间改回可读时间。

为什么要有这个：
    磁盘上的时间只有一种写法 `2026-11-14 10:25:01`（见 核心/运行状态.py 的 ts_in/ts_out）。
    读取器是**故意**报错的 —— 出现数字说明有地方写错了，早点炸出来才好查。
    但有一种情况不是"写错了"，是"从很旧的备份恢复回来的"：那份文件是好几版之前
    程序写的数字秒，一读就报「磁盘上的时间只写 '%Y-%m-%d %H:%M:%S' 形式」，
    而且**每次启动都报**（情绪、学习卡片都这么刷过三条），人只能手工去改。

    这个脚本就是那把手工改的替代：按名字认时间字段（跟读取器同一套判据
    TS_KEYS / TS_SUFFIXES），把数字秒就地写成可读时间，注释和顺序原样不动。

用法：
    python3 机器/系统/修时间戳.py                    # 默认扫 机器/数据
    python3 机器/系统/修时间戳.py Bot/备份            # 也扫一遍备份（恢复回来才是对的格式）
    python3 机器/系统/修时间戳.py 路径1 路径2 --dry  # 只看会改哪些，不动文件
"""

import os
import re
import sys
import time

TS_FMT = "%Y-%m-%d %H:%M:%S"

# 跟 核心/运行状态.py 保持同一套判据：**只看名字**，不看值的大小或长相。
TS_KEYS = frozenset({
    "ts", "since", "until", "created", "updated", "seen_user",
    "last_used", "last_send", "last_check", "last_sent", "last_ask",
    "last_private", "last_group", "last_group_mine", "last_qzone",
    "last_active", "last_talk", "last_play", "last_bot", "last_user",
    "last_summary",
})
TS_SUFFIXES = ("_at", "_ts", "_until")

数字 = re.compile(r"^-?\d+(\.\d+)?$")


def 是时间键(键):
    k = str(键 or "")
    return k in TS_KEYS or k.endswith(TS_SUFFIXES)


def 扫一份(路):
    """返回 [(行号, 键, 旧值, 新值)] —— 只认「键名像时间 + 值是裸数字」的行。"""
    出 = []
    try:
        with open(路, encoding="utf-8") as f:
            行们 = f.read().splitlines()
    except OSError:
        return 出
    for i, 行 in enumerate(行们):
        文 = 行.split("#")[0].rstrip()
        if not 文.strip() or ":" not in 文:
            continue
        键, 值 = 文.strip().split(":", 1)
        键, 值 = 键.strip(), 值.strip()
        if not 是时间键(键) or not 数字.match(值):
            continue
        秒 = float(值)
        if 秒 <= 0:
            continue                      # 0 = 「没有发生过」，本来就该是 0
        出.append((i, 键, 值, time.strftime(TS_FMT, time.localtime(秒))))
    return 出


def 修一份(路, 干跑=False):
    """就地改：只替换值，缩进/注释/顺序一个不动。返回改了几处。"""
    try:
        with open(路, encoding="utf-8") as f:
            行们 = f.read().splitlines()
    except OSError:
        return 0
    改 = {行号: (键, 旧, 新) for 行号, 键, 旧, 新 in 扫一份(路)}
    if not 改 or 干跑:
        return len(改)
    for 行号, (键, 旧, 新) in 改.items():
        原 = 行们[行号]
        缩进 = 原[:len(原) - len(原.lstrip())]
        尾 = ''
        if "#" in 原:                     # 行尾注释留着
            尾 = "  " + 原[原.index("#"):]
        行们[行号] = "%s%s: %s%s" % (缩进, 键, 新, 尾)
    with open(路, "w", encoding="utf-8") as f:
        f.write("\n".join(行们) + "\n")
    return len(改)


def main(argv):
    干跑 = "--dry" in argv
    路们 = [a for a in argv[1:] if not a.startswith("-")]
    if not 路们:
        本层 = os.path.dirname(os.path.abspath(__file__))      # 机器/系统
        路们 = [os.path.join(os.path.dirname(本层), "数据", "人格")]     # 机器/数据/人格
    总文件 = 总处 = 0
    for 根 in 路们:
        for 目, _子, 文们 in os.walk(根):
            if "__pycache__" in 目:
                continue
            for 名 in sorted(文们):
                if not 名.endswith((".yaml", ".yml")):
                    continue
                路 = os.path.join(目, 名)
                坏 = 扫一份(路)
                if not 坏:
                    continue
                n = 修一份(路, 干跑=干跑)
                总文件 += 1
                总处 += n
                print("%s %s" % ("会改" if 干跑 else "已改", 路))
                for 行号, 键, 旧, 新 in 坏:
                    print("    第 %d 行 %s: %s → %s" % (行号 + 1, 键, 旧, 新))
    if not 总文件:
        print("没有写成数字的时间字段 —— 一个都不用改")
    else:
        print("%s %d 个文件、%d 处%s" % ("要改" if 干跑 else "一共改了",
                                        总文件, 总处, "（干跑，没动文件）" if 干跑 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
