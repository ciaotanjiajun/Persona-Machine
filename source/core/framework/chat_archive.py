"""聊天档案：按时间顺序记下收发过的所有消息。

存成 append-only 的 JSONL，**群聊和私聊分两个文件**（按"群聊就群聊、私聊就私聊"）：

    数据/<QQ>/对话/群聊全档.jsonl   群里发生的每一条消息（含群友闲聊、她没接的）
    数据/<QQ>/对话/私聊全档.jsonl   私聊里的每一条消息

每来一条只追加一行，不整文件重写、不设条数上限；翻的时候一次读进内存。
只给她自己翻着看，不进上下文、不进提示词，所以每条 text 截断。
"""

import os
import threading
import time

from core.framework.runtime_state import _data_path, _ts_walk, jsonl_append, jsonl_read, log, TS_FMT

HISTORY_PATHS = {"group": _data_path("群聊全档.jsonl"),
                 "private": _data_path("私聊全档.jsonl")}

def 归档kind(group_id):
    """会话该进哪份档：真实群号 >0 才算群，否则私聊。

    刻意**不看 message_type**——协议端把私聊错报成 group 时，照 message_type 分流
    会把私聊污染进群聊全档（2026-12-13 真机踩过：私聊被劈成两半、一半错投群档）。
    群号>0 是「真是个群」唯一的硬信号。group_id 可能是 int 或数字串，都扛。
    """
    try:
        return "group" if int(group_id or 0) > 0 else "private"
    except (TypeError, ValueError):
        return "private"

LOCK = threading.Lock()

def record(kind, who, text, me=False, chat="", uid="", away=False, sys=False):
    """记一条。away=True 表示这条进来时她正忙/正睡，手机没看，之后要补看。"""
    line = " ".join(str(text or "").split())
    if not line:
        return
    rec = {"ts": time.time(), "kind": str(kind or ""),
           "chat": str(chat or ""), "uid": str(uid or ""),
           "who": str(who or ""), "me": bool(me), "text": line,
           "away": bool(away)}
    if sys:
        rec["sys"] = True                     # 指令/系统提示：不进对话历史
    with LOCK:
        try:
            path = HISTORY_PATHS.get(str(kind) or "", HISTORY_PATHS["private"])
            jsonl_append(path, rec)
        except Exception as e:                    # noqa: BLE001
            log("[档案] 记录失败: %s" % e)


def mark_reset(kind, chat):
    """记一条"这个会话被重置过"：会话历史从全档派生时以它为界。"""
    rec = {"ts": time.strftime(TS_FMT), "kind": str(kind or ""),
           "chat": str(chat or ""), "uid": "", "who": "系统",
           "me": False, "text": "[重置对话]", "reset": True}
    path = HISTORY_PATHS.get(str(kind) or "", HISTORY_PATHS["private"])
    with LOCK:
        try:
            jsonl_append(path, rec)
        except Exception as e:                    # noqa: BLE001
            log("[档案] 记重置失败: %s" % e)


def all_items(kind=""):
    """整份档案（可按 kind 只取群聊/私聊），按时间顺序。"""
    paths = [HISTORY_PATHS[k] for k in (kind,) if k in HISTORY_PATHS] \
        if kind else list(HISTORY_PATHS.values())
    rows = []
    for p in paths:
        rows += [rec for rec in jsonl_read(p) if rec.get("text")]
    if kind:
        return rows
    return sorted(rows, key=lambda r: float(r.get("ts") or 0))


def unseen(since=0.0, limit=0):
    """她没看过的消息：进来时正忙/正睡，而且之后她在那个会话里也没再出过声。

    「之后出过声」= 她后来回过那个人/那个群，说明这条已经处理掉了，
    不算没看过——睡觉被吵醒敷衍一句那种也在里面，不会重复回。
    """
    items = all_items()
    last_mine = {}
    for it in items:
        if not it.get("me"):
            continue
        key = (it.get("kind"), str(it.get("chat") or ""))
        ts = (it.get("ts") or 0.0)
        if ts > last_mine.get(key, 0):
            last_mine[key] = ts
    out = []
    for it in items:
        if it.get("me") or not it.get("away"):
            continue
        ts = (it.get("ts") or 0.0)
        if ts <= float(since or 0):
            continue
        key = (it.get("kind"), str(it.get("chat") or ""))
        if ts < last_mine.get(key, 0):
            continue                     # 之后她说过话，这条算看过了
        out.append(it)
    # limit=0 表示不设上限：忙时进来的全给（要多少由调用方按字数预算裁）
    if limit and int(limit) > 0:
        return out[-int(limit):]
    return out


def fmt_list(items, text_len=60):
    """把待补看的消息排成带编号的一列，交给模型挑。"""
    lines = []
    for n, it in enumerate(items, 1):
        d = time.strftime("%m-%d %H:%M", time.localtime((it.get("ts") or 0.0)))
        where = ("群 %s" % it.get("chat")) if it.get("kind") == "group" else "私聊"
        body = str(it.get("text") or "").replace("\n", " ")[:int(text_len)]
        lines.append("#%d %s [%s] %s：%s" % (n, d, where, it.get("who") or "某人", body))
    return lines


def purge_old(days=0, kind=""):
    """按天数清理旧消息（0=不清理）。

    抄 NRM 的 MESSAGE_RETAIN_DAYS：只删早于 N 天的行，每批 5000 行。
    配置：行为规则.yaml 的 聊天保留天数（0=永远不清理）。
    撤回墓碑、记忆卡片、日记不受影响。
    """
    days = int(days or 0)
    if days <= 0:
        return 0
    cutoff = time.time() - days * 86400
    total = 0
    kinds = (kind,) if kind in HISTORY_PATHS else tuple(HISTORY_PATHS.keys())
    for k in kinds:
        p = HISTORY_PATHS[k]
        if not os.path.exists(p):
            continue
        with LOCK:
            try:
                rows = jsonl_read(p)
            except Exception as e:  # noqa: BLE001
                log("[档案] 清理 %s 读取失败: %s" % (k, e))
                continue
            kept = [r for r in rows if float(r.get("ts") or 0) >= cutoff]
            dropped = len(rows) - len(kept)
            if dropped <= 0:
                continue
            try:
                # jsonl_read 出来的是内存浮点秒，写回必须过 _ts_walk("out") 转回
                # TS_FMT；直接 json.dumps 会留下裸数字，下次读按 0 处理，
                # 再下次清理就把幸存消息全当过期删光。原子替换避免半写毁档。
                import json
                tmp = "%s.tmp.%d" % (p, os.getpid())
                with open(tmp, "w", encoding="utf-8") as f:
                    for r in kept:
                        f.write(json.dumps(_ts_walk(dict(r), "out"),
                                           ensure_ascii=False, default=str) + "\n")
                os.replace(tmp, p)
                total += dropped
                log("[档案] 清理 %s：删掉 %d 条早于 %d 天前的" % (k, dropped, days))
            except Exception as e:  # noqa: BLE001
                log("[档案] 清理 %s 写盘失败: %s" % (k, e))
    return total


def auto_purge():
    """定时清理入口：读配置里的 聊天保留天数，>0 就清。"""
    try:
        from core.framework.config import cfg_get
        days = int(cfg_get("框架.聊天保留天数") or 0)
        if days > 0:
            return purge_old(days)
    except Exception:  # noqa: BLE001
        pass
    return 0
