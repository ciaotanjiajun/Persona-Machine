"""操作路线：走过一次就记住，下次照着走；走不通就退回重探。

参考 chenkezhen480/evolution-computer-use 的「自进化」那套：第一次一步步探，
第二次记住路，第三次直接走；环境一变就先退回旧路，旧路不通再重新探一条记下来。
区别在于——那边是 Windows + 独立 Edge，本机一个浏览器都没有，所以这里记的是
**桌面操作**：开软件、滚动、点、截图。

存的是「目标 → 步骤摘要 + 验证关键词 + 成功/失败计数」，给人看也够，给模型看也够；
不做严格回放（回放一旦对不上坐标就是死路），让模型按摘要自己走，走不通它会重探。
"""

import re
import time

from 核心.框架.运行状态 import _data_path, log, yaml_dump, yaml_load

ROUTE_PATH = _data_path("路线状态.yaml")
MAX_ROUTES = 60          # 只留最近用得多的那些，别无限长
FAIL_LIMIT = 2           # 同一条连续失败两次就丢掉，让它重新探


def _load():
    doc = yaml_load(ROUTE_PATH, {}) or {}
    rows = doc.get("路线") if isinstance(doc, dict) else {}
    return rows if isinstance(rows, dict) else {}


def _save(rows):
    yaml_dump(ROUTE_PATH, {"路线": rows})


def _key(goal):
    """目标名：去掉称呼和标点，压成一句短话当键。"""
    t = re.sub(r"@\S+", " ", str(goal or ""))
    t = re.sub(r"[，。！？、,.!?~～\s]+", "", t)
    return t[:24] or "（没说清）"


def _grams(text):
    t = str(text or "")
    return {t[i:i + 2] for i in range(max(0, len(t) - 1))}


def find(goal, limit=2):
    """按相似度找走过的路线：返回 [(名字, 记录)]。"""
    rows = _load()
    if not rows or not goal:
        return []
    mine = _grams(_key(goal))
    scored = []
    for name, rec in rows.items():
        if not isinstance(rec, dict):
            continue
        score = len(mine & _grams(name))
        if score >= 2:
            scored.append((score, name, rec))
    scored.sort(key=lambda x: (-x[0], -int(x[2].get("成功") or 0)))
    return [(name, rec) for _s, name, rec in scored[:limit]]


def record(goal, steps, expect="", ok=True):
    """记一条路线：同一个目标只留最新那份，成功次数累加。"""
    steps = [str(x) for x in (steps or []) if str(x).strip()][:12]
    if not steps:
        return None
    rows = _load()
    name = _key(goal)
    rec = rows.get(name) if isinstance(rows.get(name), dict) else {}
    rec.update({
        "步骤": steps,
        "验证": str(expect or "")[:60],
        "成功": int(rec.get("成功") or 0) + (1 if ok else 0),
        "失败": 0 if ok else int(rec.get("失败") or 0) + 1,
        "最后": time.strftime("%Y-%m-%d %H:%M"),
    })
    rows[name] = rec
    if len(rows) > MAX_ROUTES:                    # 只留最近用过的
        order = sorted(rows.items(), key=lambda kv: str((kv[1] or {}).get("最后") or ""))
        for old, _v in order[:len(rows) - MAX_ROUTES]:
            rows.pop(old, None)
    _save(rows)
    log("[路线] 记下「%s」：%s" % (name, " → ".join(steps)[:60]))
    return name


def fail(goal, why=""):
    """这条路没走通：失败计数 +1，连续两次就丢掉（让它重新探）。"""
    rows = _load()
    name = _key(goal)
    rec = rows.get(name)
    if not isinstance(rec, dict):
        return False
    rec["失败"] = int(rec.get("失败") or 0) + 1
    rec["最后"] = time.strftime("%Y-%m-%d %H:%M")
    if rec["失败"] >= FAIL_LIMIT:
        rows.pop(name, None)
        log("[路线] 「%s」连着 %d 次没走通，丢掉，下次重新探（%s）"
            % (name, rec["失败"], why or "没说原因"))
    else:
        log("[路线] 「%s」没走通（第 %d 次），先留着" % (name, rec["失败"]))
    _save(rows)
    return True


def route_prompt(goal, limit=2):
    """把相关的旧路摆进提示词：照着走，走不通就自己重探。"""
    hits = find(goal, limit=limit)
    if not hits:
        return ""
    lines = []
    for name, rec in hits:
        steps = rec.get("步骤") or []
        if not steps:
            continue
        line = "- %s：%s" % (name, " → ".join(str(s) for s in steps))
        if rec.get("验证"):
            line += "（做完应该能看到「%s」）" % rec["验证"]
        if int(rec.get("成功") or 0) > 1:
            line += "（走过 %d 次）" % int(rec["成功"])
        lines.append(line)
    if not lines:
        return ""
    return ("\n\n【你走过的路】以前办过类似的事，可以照这个走；"
            "环境变了走不通，就退回来自己重新找一条，别硬撞：\n" + "\n".join(lines))


def report(limit=8):
    """面板/自检用：现在记住了哪些路。"""
    rows = _load()
    order = sorted(rows.items(), key=lambda kv: str((kv[1] or {}).get("最后") or ""),
                   reverse=True)[:limit]
    return ["%s（成 %s / 败 %s）：%s" % (k, (v or {}).get("成功", 0), (v or {}).get("失败", 0),
                                    " → ".join((v or {}).get("步骤") or [])[:60])
            for k, v in order]


def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("路线.record", record)
        注册能力("路线.fail", fail)
        注册能力("路线.route_prompt", route_prompt)
    except Exception:            # noqa: BLE001
        pass


_注册能力()
