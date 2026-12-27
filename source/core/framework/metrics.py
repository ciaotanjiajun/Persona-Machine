# -*- coding: utf-8 -*-
"""运行指标与心跳：启动时间、消息计数、各端点心跳（看门狗用）。"""

import threading
import time


BOT_START = time.time()

STATS = {"total": 0, "today": time.strftime("%Y-%m-%d"), "today_count": 0}

STATS_LOCK = threading.Lock()

def bump_stats():
    with STATS_LOCK:
        d = time.strftime("%Y-%m-%d")
        if d != STATS["today"]:
            STATS["today"], STATS["today_count"] = d, 0
        STATS["total"] += 1
        STATS["today_count"] += 1

WEB_CACHE = {}


META_STAT = {"heart": 0, "first": True, "last": 0.0,
             # 按号记：一个号一段。多号混成一份的话，一个掉线另一个还在跳，
             # 看门狗就永远看不出是谁掉了（2026-11-23 改）。
             "按号": {}}


def 记心跳(号, status=None):
    """哪个号推来的心跳记在哪个号上；返回 (这一号的记录, 是不是它第一次跳)。"""
    号 = str(号 or "").strip() or "?"
    条 = META_STAT["按号"].setdefault(
        号, {"心跳": 0, "最后": 0.0, "首": True, "在线": None, "健康": None})
    条["心跳"] += 1
    条["最后"] = time.time()
    首 = bool(条["首"])
    条["首"] = False
    if isinstance(status, dict):
        条["在线"] = status.get("online")
        条["健康"] = status.get("good")
        # 载荷健康：只有 QQ 那个协议端会报（B 站没有载荷这层，key 不出现就当没这回事）。
        # 从"开始坏"起记一个时间戳 —— 看门狗要判"坏了两分钟以上"才喊，
        # 免得 QQ 一次重启就让面板闪一条红。
        if "载荷" in status:
            条["载荷"] = bool(status.get("载荷"))
            if 条["载荷"]:
                条.pop("载荷坏起", None)
            else:
                条.setdefault("载荷坏起", time.time())
    META_STAT["heart"] = sum(x["心跳"] for x in META_STAT["按号"].values())
    META_STAT["last"] = max([x["最后"] for x in META_STAT["按号"].values()] or [0.0])
    return 条, 首


def 心跳们():
    """每个号最后一次心跳：{号: 记录}（看门狗按号判，别互相冒充）。"""
    return META_STAT.get("按号") or {}   # last = 最后一个心跳的时间

RECV_STAT = {"total": 0}
