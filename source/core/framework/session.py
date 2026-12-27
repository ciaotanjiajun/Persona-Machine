"""会话上下文与历史：SESSIONS 有序表、历史读写、已发去重与重建。

只依赖配置/日志/文本这些叶子模块；运行状态.py 原样 re-export，调用方无需改动。
"""

import threading
import time
from collections import OrderedDict

from core.framework.config import cfg_get
from core.framework.logger import log
from core.framework.text import _平文本


SESSIONS = OrderedDict()

LAST_ME_TS = {}

SKIP_STAT = {"n": 0}

_IRT_COOLDOWN = {}   # gid -> 上次调读空气的时间戳（同群 5 秒内不重复调）

SENT_IDS = OrderedDict()

SENT_LOCK = threading.Lock()

def remember_sent(mid):
    with SENT_LOCK:
        SENT_IDS[str(mid)] = time.time()
        while len(SENT_IDS) > 3000:
            SENT_IDS.popitem(last=False)

def sent_by_me(mid):
    with SENT_LOCK:
        return str(mid) in SENT_IDS

SESS_MAX = int(cfg_get("基础.会话缓存条数"))

SESS_LOCK = threading.Lock()

def get_history(key, 工具=False):
    with SESS_LOCK:
        hist = SESSIONS.get(key)
        if hist is None:
            hist = []
            SESSIONS[key] = hist
            while SESS_MAX and len(SESSIONS) > SESS_MAX:   # 0 = 不限会话数
                SESSIONS.popitem(last=False)
        else:
            SESSIONS.move_to_end(key)
        return hist

SESS_LOCK_KEEP = True          # 会话历史不再单独存，直接从 对话/全聊全档 派生

def rebuild_sessions():
    """开机把会话历史**从聊天全档派生**出来，不再单独存一份。

    为什么能这样：全档里每条消息都带 `me` 标记——
      她发的（me=True）= assistant；
      紧挨着它前面的那条（他/群友发的）= 触发她的 user。
    所以"她参与的对话轮次"本身就是全档的一个视图，没必要再写第二个文件。
    重置对话会在全档里追加一条 reset 记录，重建时以它为界。
    """
    try:
        from core.framework.chat_archive import all_items
        rows = all_items()
    except Exception as e:                             # noqa: BLE001
        log("[会话] 读聊天全档失败: %s" % e)
        return
    SESSIONS.clear()
    pend = {}          # (kind, chat) -> [(uid, 文本, 昵称, 时间)] 这一串还没被她回的话
    cut = {}           # (kind, chat) -> 重置时间
    LAST_ME_TS.clear()  # 上一条"她说的"时间：连着发的几个气泡并成一条
    for it in rows:
        kind = str(it.get("kind") or "")
        chat = str(it.get("chat") or "")
        if not chat:
            continue
        k = (kind, chat)
        key = "%s:%s" % (kind, chat)
        try:
            ts = float(it.get("ts") or 0)
        except (TypeError, ValueError):
            ts = 0.0
        if it.get("reset"):
            SESSIONS.pop(key, None)
            pend.pop(k, None)
            cut[k] = ts
            continue
        if ts < cut.get(k, 0) or it.get("sys"):
            continue                              # 指令/系统提示不进对话
        text = str(it.get("text") or "")
        if not text:
            continue
        if it.get("me"):
            hist = SESSIONS.setdefault(key, [])
            waiting = pend.pop(k, [])
            # 她主动开口（报备/问候）没有"他在说"的前一句：隔太久的不配对，
            # 否则会把十分钟前的一句话当成她这句在回答的内容。
            waiting = [x for x in waiting if (ts - x[3]) <= 600]
            if waiting:
                if kind == "group":
                    # 群里中间夹着别人的话，接她的就是最后那一句；说话人以**那条消息自己**的
                    # uid 为准（她自己那档 uid 存的是群号），老档案没号码的退回昵称
                    _uid, prev, _who, _ = waiting[-1]
                    _who = ("QQ%s" % _uid) if _uid else (_who or "一位群友")
                    merged = "%s说：%s" % (_who, prev)
                else:
                    # 私聊里他一口气连发三五条（"这句话分两句发" + 三行示范 + "给我学"）
                    # 本来就是一件事：只留最后一条，她看到"给我学"根本不知道要学什么。
                    merged = "\n".join(x[1] for x in waiting)
                hist.append({"role": "user", "content": merged})
            # 一条回复被拆成好几个气泡发出去时，全档里就是连着几条 me=True。
            # 它们是同一句话，得并回一条 assistant，否则派生出来的历史是
            # "她一口气说了四句互不相干的话"，她照着这个上下文接话自然接歪。
            last_ts = LAST_ME_TS.get(key) or 0.0
            if (hist and hist[-1].get("role") == "assistant"
                    and last_ts and (ts - last_ts) <= 120):
                # 同一条回复以前会被记三遍（引用气泡 / 第二个气泡 / 整条）：
                # 并进来之前先看这句是不是已经在那条里了 —— 不是的话她会
                # 「一句话说三遍」，模型照着这个上下文接话就前言不搭后语。
                _旧 = str(hist[-1].get("content") or "")
                _平新, _平旧 = _平文本(text), _平文本(_旧)
                if _平新 and _平新 in _平旧:
                    LAST_ME_TS[key] = ts
                    continue
                if _平旧 and _平旧 in _平新:
                    hist[-1]["content"] = text        # 整条到了，把刚才那几个分片换掉
                    LAST_ME_TS[key] = ts
                    continue
                hist[-1]["content"] = _旧 + "\n" + text
            else:
                hist.append({"role": "assistant", "content": text})
            LAST_ME_TS[key] = ts
        else:
            entry = (str(it.get("uid") or ""), text, str(it.get("who") or ""), ts)
            if kind == "group":
                pend[k] = [entry]        # 群里只要最后那句，别把别人的话掺进她的历史
            else:
                pend.setdefault(k, []).append(entry)     # 私聊连发的一串全留着
    if SESSIONS:
        log("[会话] 从聊天全档派生 %d 个会话、共 %d 条历史"
            % (len(SESSIONS), sum(len(v) for v in SESSIONS.values())))

def push_turn(key, user_text, reply_text):
    """只更新内存里的对话；落盘由聊天全档负责（它已经记了她这句）。"""
    key = str(key)
    with SESS_LOCK:
        hist = SESSIONS.setdefault(key, [])
        hist.append({"role": "user", "content": user_text})
        hist.append({"role": "assistant", "content": reply_text})

def reset_history(key):
    """重置对话：内存清掉，并在聊天全档里记一条 reset，重建时以此为界。"""
    key = str(key)
    with SESS_LOCK:
        SESSIONS.pop(key, None)
    try:
        kind, _, chat = key.partition(":")
        from core.framework.chat_archive import mark_reset
        mark_reset(kind or "private", chat)
    except Exception as e:                             # noqa: BLE001
        log("[会话] 记重置标记失败: %s" % e)
