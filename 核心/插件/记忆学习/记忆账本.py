#!/usr/bin/env python3
"""记忆账本：证明记忆库「没丢过」。

文档 B（记忆系统实施单）第 5.2 章那道保险——记忆可以忘了，但不能**悄悄丢了**。
做法和文档一致：每条记忆存一个 sha256 指纹，之后逐条比对；
正文被改、条目被删，verify 就报错并以退出码 1 结束。

账本本身是**只增不改的流水**，和 chat_history / sessions 一样用 .jsonl：
首行是元信息，之后一行一条指纹；新增就是追加，删除才整份重写。

    python 机器/核心/记忆账本.py --init     # 第一次建账
    python 机器/核心/记忆账本.py --sync     # 只补新条目，老记录绝不覆盖
    python 机器/核心/记忆账本.py --verify   # 比对；不一致退出码 1
    python 机器/核心/记忆账本.py --verify --quiet

纪律（文档原话）：**先 sync 再 verify**，反过来会把新记忆误报成「丢了」。
"""

import argparse
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from 核心.框架.运行状态 import (SUBDIR_STREAM, _data_path, account_dir,      # noqa: E402
                           jsonl_read, log, ts_out, yaml_load)


def _paths():
    # 记忆卡片现在在 配置/自动维护/ 下面，路径别再自己拼
    return (_data_path("记忆卡片.yaml"),
            os.path.join(account_dir(SUBDIR_STREAM), "记忆账本.jsonl"))


def _sha(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _load_memories(path):
    """读记忆库，产出 (账本键, 正文)。键 = 账号 + 正文指纹，正文改了键就变。"""
    doc = yaml_load(path, {}) or {}
    out = []
    if not isinstance(doc, dict):
        return out
    for qq, items in doc.items():
        if not isinstance(items, list):
            continue
        seen = {}
        for it in items:
            text = str((it or {}).get("text") or "").strip()
            if not text:
                continue
            digest = _sha(text)
            nth = seen.get(digest, 0)          # 同一账号里同正文出现第几次
            seen[digest] = nth + 1
            out.append(("%s:%s:%d" % (qq, digest, nth),
                        {"qq": str(qq), "sha256": digest, "len": len(text),
                         "text": text}))
    return out


LEDGER_VERSION = 2      # 1: qq:sha  2: qq:sha:nth（支持同正文重复出现）


def _migrate_legacy(path):
    """老的单份 记忆账本.json → 行式 .jsonl。跑一次就够，幂等。"""
    if not path.endswith(".jsonl"):
        return
    legacy = path[:-1]                                          # .jsonl → .json
    if os.path.exists(path) or not os.path.exists(legacy):
        return
    try:
        old = json.load(open(legacy, "r", encoding="utf-8")) or {}
        if isinstance(old, dict) and isinstance(old.get("entries"), dict):
            _save_ledger(path, old)
            os.remove(legacy)
            log("[账本] 已从 记忆账本.json 迁到 记忆账本.jsonl（%d 条）"
                % len(old["entries"]))
    except Exception as e:                                      # noqa: BLE001
        log("[账本] 老账本迁移失败：%s" % e)


def _load_ledger(path):
    _migrate_legacy(path)
    doc = {"version": LEDGER_VERSION, "created": 0.0, "entries": {}}
    try:
        for rec in jsonl_read(path):
            if not isinstance(rec, dict):
                continue
            if rec.get("_meta"):
                doc["version"] = int(rec.get("version") or 1)
                doc["created"] = rec.get("created") or 0
                doc["updated"] = rec.get("updated") or 0
            elif rec.get("k"):
                meta = {"qq": rec.get("qq"), "sha256": rec.get("sha256"),
                        "len": rec.get("len")}
                if rec.get("status"):
                    meta["status"] = rec["status"]
                    meta["dropped_at"] = rec.get("dropped_at")
                    meta["reason"] = rec.get("reason")
                doc["entries"][rec["k"]] = meta
    except FileNotFoundError:
        return {"version": LEDGER_VERSION, "created": 0.0, "entries": {}}
    except Exception as e:                                      # noqa: BLE001
        log("[账本] 读取失败，按空账处理：%s" % e)
        return {"version": LEDGER_VERSION, "created": 0.0, "entries": {}}
    return doc


def _save_ledger(path, doc):
    """整份重写（只在 init / sync / 合法删除时用；平时是追加）。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps({"_meta": True,
                            "version": int(doc.get("version") or LEDGER_VERSION),
                            "created": ts_out(doc.get("created") or time.time()),
                            "updated": ts_out(doc.get("updated") or time.time())},
                           ensure_ascii=False) + "\n")
        for key, meta in (doc.get("entries") or {}).items():
            rec = {"k": key}
            for k in ("qq", "sha256", "len", "status", "dropped_at", "reason"):
                if k in (meta or {}):
                    rec[k] = ts_out(meta[k]) if k == "dropped_at" else meta[k]
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp, path)                                       # 原子写


def cmd_init(mem_path, ledger_path):
    rows = _load_memories(mem_path)
    doc = {"version": LEDGER_VERSION, "created": time.time(), "entries": {}}
    for key, meta in rows:
        meta = dict(meta)
        meta.pop("text", None)                                  # 账本里不存正文
        doc["entries"][key] = meta
    _save_ledger(ledger_path, doc)
    print("建账完成：%d 条 → %s" % (len(doc["entries"]), ledger_path))
    return 0


def cmd_sync(mem_path, ledger_path):
    rows = _load_memories(mem_path)
    doc = _load_ledger(ledger_path)
    entries = doc.get("entries") if isinstance(doc.get("entries"), dict) else {}
    if int(doc.get("version") or 1) != LEDGER_VERSION:
        # 键格式升级过：按当前记忆库重建基线（只影响账本，不动记忆库）
        print("账本格式 v%s → v%d，按当前记忆库重建基线" % (
            doc.get("version") or 1, LEDGER_VERSION))
        entries = {}
        doc = {"version": LEDGER_VERSION, "created": doc.get("created") or time.time(),
               "entries": entries}
    doc["entries"] = entries
    added = 0
    for key, meta in rows:
        if key in entries:            # 老记录绝不覆盖（文档硬要求）
            continue
        meta = dict(meta)
        meta.pop("text", None)
        entries[key] = meta
        added += 1
    doc["updated"] = time.time()
    _save_ledger(ledger_path, doc)
    print("同步完成：新增 %d 条，账本共 %d 条" % (added, len(entries)))
    return 0


def cmd_verify(mem_path, ledger_path, quiet=False):
    rows = dict(_load_memories(mem_path))
    doc = _load_ledger(ledger_path)
    entries = doc.get("entries") if isinstance(doc.get("entries"), dict) else {}
    if int(doc.get("version") or 1) != LEDGER_VERSION:
        print("账本是旧格式（v%s），先跑 --sync 升级基线" % (doc.get("version") or 1))
        return 1
    if not entries:
        print("❌ 账本还不存在或为空，先跑 --init")
        return 1
    missing, changed, length_bad = [], [], []
    for key, meta in entries.items():
        if (meta or {}).get("status") == "dropped":
            continue                              # 合法注销过的不算丢
        cur = rows.get(key)
        if cur is None:
            # 同键不在库里：要么被删，要么正文被改过（键里带指纹）
            missing.append(key)
            continue
        if cur["sha256"] != meta.get("sha256"):
            changed.append(key)
        elif int(meta.get("len") or -1) not in (-1, cur["len"]):
            length_bad.append(key)
    new_keys = [k for k in rows if k not in entries]
    ok = not (missing or changed or length_bad)
    if not quiet:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        print("[memory-ledger] %s 库=%d 账本=%d 未入账=%d" % (
            stamp, len(rows), len(entries), len(new_keys)))
        if ok:
            print("✅ 正文与账本一致（未入账条目请跑 --sync）")
        if missing:
            print("❌ 有 %d 条账本里的记忆在库中找不到（被删或正文被改）：" % len(missing))
            for k in missing:
                print("   - %s（原文长度 %s）" % (k, entries[k].get("len")))
        if changed:
            print("❌ 有 %d 条正文被改：%s" % (len(changed), "、".join(changed)))
        if length_bad:
            print("❌ 有 %d 条长度对不上：%s" % (len(length_bad), "、".join(length_bad)))
    return 0 if ok else 1


def _keys_for(qq, text):
    """按账号+正文算出可能对应的账本键（含重复出现的那几个序号）。"""
    digest = _sha(str(text or "").strip())
    return ["%s:%s:%d" % (qq, digest[:16], n) for n in range(0, 5)]


def drop(qq, text, ledger_path=None, reason="forget"):
    """合法删除（TTL 淡忘 / 用户要求忘掉）→ 同步从账本划掉，别让 verify 误报。

    这条是文档 B「账本必须可信」的另一半：只报警“说不清的丢失”，
    不报警“她自己忘掉或用户让她忘掉”的那些。
    """
    _, default_path = _paths()
    path = ledger_path or default_path
    doc = _load_ledger(path)
    entries = doc.get("entries") if isinstance(doc.get("entries"), dict) else {}
    hit = 0
    now = time.time()
    for key in _keys_for(str(qq), text):
        if key in entries and (entries[key] or {}).get("status") != "dropped":
            entries[key] = dict(entries[key] or {})
            entries[key].update({"status": "dropped", "dropped_at": now,
                                 "reason": reason})
            hit += 1
    if hit:
        doc["entries"] = entries
        doc["updated"] = now
        _save_ledger(path, doc)
    return hit


def cmd_reconcile(mem_path, ledger_path, reason="reconcile"):
    """把账本里还挂着、但记忆库里已经没有的条目，按"历史缺口"注销掉。

    用途：修之前漏记的删除（比如容量裁剪删了记忆却没销账）。只标记 dropped，
    不删记录——什么时候、因为什么注销的，留在账本里。
    """
    rows = dict(_load_memories(mem_path))
    doc = _load_ledger(ledger_path)
    entries = doc.get("entries") if isinstance(doc.get("entries"), dict) else {}
    miss = [k for k, meta in entries.items()
            if (meta or {}).get("status") != "dropped" and k not in rows]
    now = time.time()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    for key in miss:
        entries[key] = dict(entries[key] or {})
        entries[key].update({"status": "dropped", "dropped_at": now,
                             "reason": "%s:%s" % (reason, stamp)})
    if miss:
        doc["entries"] = entries
        doc["updated"] = now
        _save_ledger(ledger_path, doc)
    print("注销 %d 条（账上有、库里没有）；账本现存 %d 条，其中 %d 条已注销"
          % (len(miss), len(entries),
             sum(1 for m in entries.values() if (m or {}).get("status") == "dropped")))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="记忆账本：init / sync / verify")
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--reconcile", action="store_true",
                    help="把账上有、库里没有的条目按历史缺口注销（只标记不删）")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--mem", help="覆盖记忆库路径（做负例测试时用）")
    ap.add_argument("--ledger", help="覆盖账本路径（做负例测试时用）")
    args = ap.parse_args(argv)

    mem_path, ledger_path = _paths()
    mem_path = args.mem or mem_path
    ledger_path = args.ledger or ledger_path
    if not os.path.exists(mem_path):
        print("记忆库不存在：%s" % mem_path)
        return 1
    if args.init:
        return cmd_init(mem_path, ledger_path)
    if args.sync:
        return cmd_sync(mem_path, ledger_path)
    if args.reconcile:
        return cmd_reconcile(mem_path, ledger_path)
    if args.verify:
        return cmd_verify(mem_path, ledger_path, quiet=args.quiet)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())