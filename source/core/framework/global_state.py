# -*- coding: utf-8 -*-
"""全局状态（全局状态.yaml）：跨频道共享的那一份内存状态、读写、群请求快照。

只依赖 路径/存储/日志 叶子模块；所有名字仍由 运行状态.py re-export。
"""

import time

from core.framework.path import _data_path
from core.framework.logger import log
from core.framework.storage import yaml_load, yaml_dump


GLOBAL_PATH = _data_path("global_state.yaml")

GLOBAL = {
    "memory_maint_day": "",   # 记忆维护今天跑过没有（日期串，重启不重复）
    "last_private": 0.0,      # 最后一次私聊交流
    "last_group": 0.0,        # 老主顾最后一次在群里说话
    "last_group_mine": 0.0,   # 她最后一次在群里说话（落盘，重启也记得）
    "last_qzone": 0.0,        # 最后一次空间互动
    "lock_until": 0.0,        # 主动消息冷却锁
    "jealous_at": 0.0,        # 上次「抓包」时间
    "jealous_last_line": "",   # 上次说过的那句
    "jealous_recent": [],      # 最近三句，避免连着重复
    "pending": [],            # 被拦下的主动动作，等条件满足再补发
    "last_active": 0.0,       # 最后一次主动发消息的时间
    "last_play": 0.0,         # 最后一次自己玩电脑（冲浪）的收尾时间
    "pause": False,           # 自我层 PAUSE：在的时候自主动作只提议，不动手
    "panel_injected": "",     # 面板注入记录 "日期:会话"，保证一个会话只注一次
}


def _global_load():
    try:
        d = yaml_load(GLOBAL_PATH, {}) or {}
        if isinstance(d, dict):
            # 文件里有的键都载入：只认识 GLOBAL 里预置的那几个，
            # 新增的状态键（比如 memory_maint_day）重启就会丢。
            for k, v in d.items():
                if isinstance(k, str):
                    GLOBAL[k] = v
        if not isinstance(GLOBAL.get("pending"), list):
            GLOBAL["pending"] = []
    except Exception:
        pass




def clear_jealous_asked():
    """他一回私聊，吃醋这笔账就结了：下次冷场才允许再抓一次。"""
    if GLOBAL.get("jealous_asked"):
        GLOBAL["jealous_asked"] = False
        _global_save()
        log("[仲裁] 他回私聊了，吃醋这笔账结了")




def _global_save():
    try:
        doc = yaml_load(GLOBAL_PATH, {})
        if not isinstance(doc, dict):
            doc = {}
        for k, v in GLOBAL.items():
            doc[k] = v
        yaml_dump(GLOBAL_PATH, doc)
    except Exception:
        pass


def 群请求快照():
    """挂着的群邀请/加群申请（纯值拷贝）。

    插件宿主进程是 RPC 代理，直接拿 GLOBAL["群请求"] 只会得到代理对象，
    isinstance(..., list) 为假 → 每次都被当成空列表重建，待表态的请求就丢了。
    所以读写都走这里：主进程里取/存，过线时是纯 list[dict]。
    """
    rows = GLOBAL.get("群请求")
    if not isinstance(rows, list):
        return []
    return [dict(r) for r in rows if isinstance(r, dict)]


def 存群请求(rows):
    """写回挂着的群请求并落盘（只留最近 10 条）。"""
    GLOBAL["群请求"] = [dict(r) for r in (rows or []) if isinstance(r, dict)][-10:]
    _global_save()
    return list(GLOBAL["群请求"])


def 待回复快照():
    """读空气判了该接、当时没空回的话（纯值拷贝）。

    生活现场插件跑在独立宿主进程里，GLOBAL 是主进程的 RPC 代理，
    直接拿 GLOBAL["待回复"] 得到代理列表，isinstance(..., list) 为假，
    每次都会当成空表重建，补回队列就丢了。读写都走这里。
    """
    rows = GLOBAL.get("待回复")
    if not isinstance(rows, list):
        return []
    return [dict(r) for r in rows if isinstance(r, dict)]


def 存待回复(rows):
    """写回待回复队列并落盘（只留最近 40 条）。"""
    GLOBAL["待回复"] = [dict(r) for r in (rows or []) if isinstance(r, dict)][-40:]
    _global_save()
    return list(GLOBAL["待回复"])


def 说过快照():
    """最近说过的话（纯值拷贝），供情绪引擎宿主避开重复台词。"""
    rows = GLOBAL.get("said_recent")
    if not isinstance(rows, list):
        return []
    return [str(x) for x in rows]


def 存说过(lines):
    """写回最近说过的话并落盘（只留最近 200 句）。"""
    GLOBAL["said_recent"] = [str(x) for x in (lines or []) if str(x).strip()][-200:]
    _global_save()
    return list(GLOBAL["said_recent"])




_global_load()
