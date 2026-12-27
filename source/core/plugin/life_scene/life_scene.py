"""生活现场：她此刻的处境——心里挂着什么、屏幕上看到什么，以及给提示词的那一包。

分工（按"谁管那张卡"来分，不再按概念拆）：
  · 作息与发生的事  日程管理.py    作息卡（作息状态.yaml）里的 blocks / events / carry
  · 目的            本模块         目的状态.yaml
  · 屏幕所见        本模块         屏幕所见.yaml
  · 闸门/打包       本模块         phase() / is_sleep() / sleep_note() / life_bundle()

**生活化的上下文只从 life_bundle() 出，睡着时整包为空。**
"""

import hashlib
import json
import random
import re
import threading
import time
from core.framework.runtime_state import persona_name

from core.framework.runtime_state import (CFG, _data_path, cfg_get, log, yaml_dump,
                           yaml_load, TS_FMT)




#### 承诺账本 ####
# 「花一句答应，说了没做都算数」：她自己松口答应的事、他答应她的事，各记一笔。
# 到点没做先欠 1 分，再没做翻倍 2 → 4 → 8（封顶 8）——不第一次就气，
# 因为人不是那样的：第一次提醒，第二次记住，第三次才真的不高兴。
# 以前这些只在上下文里飘着，想不起来就等于没这回事。

PLEDGE_PATH = _data_path("承诺状态.yaml")
# 只有这几类才算承诺：说了时间，又说要给她/帮他做点什么
PLEDGE_TIME = ("等下", "待会", "一会儿", "回头", "明天", "后天", "今晚", "晚上",
               "过两天", "下次", "马上", "这几天", "周末")
PLEDGE_ACT = ("给你", "帮你", "带你", "帮我", "帮你画", "画", "查", "写", "找", "发",
              "问问", "弄", "做", "带", "讲", "改", "修")
_PLEDGE = {"mine": [], "his": []}


def _pledge_load():
    doc = yaml_load(PLEDGE_PATH, {}) or {}
    if isinstance(doc, dict):
        for k in ("mine", "his"):
            rows = doc.get(k)
            if isinstance(rows, list):
                _PLEDGE[k] = [r for r in rows if isinstance(r, dict)]


def _pledge_save():
    yaml_dump(PLEDGE_PATH, {"mine": _PLEDGE["mine"], "his": _PLEDGE["his"]})


def pledge_scan(text, whose="mine"):
    """一句话里像是在答应一件有具体时间点的事，就记一笔（同一件事不重复记）。"""
    body = " ".join(str(text or "").split())
    if not body or len(body) > 200:
        return None
    if whose not in _PLEDGE:
        return None
    if not any(w in body for w in PLEDGE_TIME):
        return None
    if not any(w in body for w in PLEDGE_ACT):
        return None
    # 「明天」「回头」这类相对时间，先记个大概到期：12 小时内算今天，其余明天
    now = time.time()
    due = now + (6 * 3600 if any(w in body for w in ("等下", "待会", "一会儿", "马上"))
                 else 20 * 3600)
    for r in _PLEDGE[whose]:
        if not r.get("done") and body[:20] in str(r.get("what") or ""):
            return None
    _PLEDGE[whose].append({"what": body[:80], "made": now, "due": due,
                           "done": False, "owed": 0, "note": ""})
    _PLEDGE[whose] = _PLEDGE[whose][-40:]
    _pledge_save()
    log("[承诺] 记一笔（%s）：%s" % ("她自己" if whose == "mine" else "他", body[:40]))
    return body[:80]


def pledge_done(whose="mine", word=""):
    """兑现了：把最像的那条划掉。"""
    hit = None
    for r in _PLEDGE.get(whose, []):
        if r.get("done"):
            continue
        if not word or word[:10] in str(r.get("what") or ""):
            hit = r
            break
    if hit:
        hit.update(done=True, done_ts=time.time())
        _pledge_save()
    return bool(hit)


def pledge_check():
    """到点没做的结一次账：欠分翻倍，攒够才记到她情绪上。

    返回这轮结出来的欠账条数（给日志用）。
    """
    now = time.time()
    left = 0
    for whose, rows in _PLEDGE.items():
        for r in rows:
            if r.get("done"):
                continue
            due = float(r.get("due") or 0)
            if not due or now < due:
                continue
            owed = int(r.get("owed") or 0)
            # 每过一个到期周期没做，欠分翻倍：1 → 2 → 4 → 8，8 封顶
            owed = 1 if owed <= 0 else min(8, owed * 2)
            r["owed"] = owed
            r["due"] = now + 20 * 3600      # 下一次结算放到明天
            left += 1
            if owed >= 8:                   # 攒够了：这才真的不高兴
                try:
                    from core.framework.extension_api import 模块 as _扩展模块_117
                    _feel = getattr(_扩展模块_117('情绪引擎'), 'feel')
                    _feel("无聊" if whose == "mine" else "吃醋", 30, "欠账攒够了")
                except Exception:           # noqa: BLE001
                    pass
            if whose == "his":              # 他答应了没做：信任跟着掉
                try:
                    from core.framework.extension_api import 模块 as _扩展模块_123
                    _tc = getattr(_扩展模块_123('情绪引擎'), 'trust_change')
                    _tc(-10, "他答应的事没做：%s" % str(r.get("what") or "")[:20])
                except Exception:           # noqa: BLE001
                    pass
        _PLEDGE[whose] = [r for r in rows
                          if (now - float(r.get("made") or 0)) < 14 * 86400]
    if left:
        _pledge_save()
    return left


def pledge_block(who="his"):
    """把还欠着的账摆成一句话，给提示词用（他回来时她自己念一句）。"""
    rows = [r for r in _PLEDGE.get(who, []) if not r.get("done") and int(r.get("owed") or 0) > 0]
    if not rows:
        return ""
    rows.sort(key=lambda r: int(r.get("owed") or 0), reverse=True)
    if who == "his":
        head = "【他还欠着的】他之前答应过、到这会儿还没做的："
    else:
        head = "【你自己欠着的】你答应过、还没做的："
    return head + "\n" + "\n".join(
        "- %s（欠 %d 分）" % (str(r.get("what") or "")[:60], int(r.get("owed") or 0))
        for r in rows[:3])


_pledge_load()


#### 睡着时被消息吵 ####

PRESSURE = {"date": "", "score": 0.0, "awake_until": 0.0}

# 只有点名才涨紧急度：群里闲聊不加分
WEIGHT_QUOTE = 2.0        # 引用了她的话
WEIGHT_AT = 3.0           # 点名 @
WEIGHT_PRIVATE = 3.0      # 私聊（睡着时被砸）
WEIGHT_BUSY = 2.0         # 她在忙（没睡，只是腾不出手）—— 比"睡着被吵醒"轻一档，
                          # 但走的是**同一套**紧张度概率闸，不再每条都回


def pressure_check(weight=WEIGHT_AT, 保持清醒秒=900, 基准=0.08, 斜率=0.09, 封顶=0.95):
    """睡着或忙着的时候又被点名：攒的紧急度越高，越可能去看一眼。

    `保持清醒秒`：这次看了之后，接下来多久内「再看」不用掷骰子。
    睡着用默认 900（醒了这 15 分钟里的话都接得住）；忙着传 0 —— 忙是**每条都重新掷**
    （真忙的人不会因为回了一句，后面半小时的消息就条条都接）。
    `基准 / 斜率 / 封顶`：概率曲线 p = min(封顶, 基准 + 斜率 × 累计分)。
    睡着用默认（8%/分/95%）；忙着用更低的一档（5%/6%/60%）——理由同上：
    一天两段「忙」加起来八小时，用睡着的曲线等于忙时也在热聊。

    只有点名算数——引用了她的话 +2、点名 @ +3、私聊 +3；群里闲聊不加分。
    分值按天累计，命中一次就把分值清零并保持清醒 15 分钟——
    说明这波消息已经处理过了，别拿旧账继续催。
    返回 True 表示这次看了（照常处理），False 表示还没到那个份上。
    """
    now = time.time()
    today = time.strftime("%Y-%m-%d")
    if PRESSURE["date"] != today:
        PRESSURE["date"] = today
        PRESSURE["score"] = 0.0
        PRESSURE["awake_until"] = 0.0
    PRESSURE["score"] += float(weight or 1.0)
    if now < PRESSURE["awake_until"]:
        return True                       # 刚看过，这一阵别装睡
    p = min(float(封顶), float(基准) + float(斜率) * PRESSURE["score"])
    if random.random() < p:
        log("[紧急] 累计 %.0f 分，看了消息，概率 %.0f%%，保持清醒 15 分钟"
            % (PRESSURE["score"], p * 100))
        PRESSURE["score"] = 0.0
        # ⚠️ 别写成 `保持清醒秒 or 900`：传 0（忙着要每条重掷）会被 `or` 吃掉变成 900，
        #    于是一整天两段「忙」里只要掷中一次，后面 15 分钟每条都回 —— 忙又白设了。
        PRESSURE["awake_until"] = now + (900.0 if 保持清醒秒 is None else float(保持清醒秒))
        return True
    log("[紧急] 累计 %.0f 分，还没到看的份上，概率 %.0f%%"
        % (PRESSURE["score"], p * 100))
    return False


#### 读空气说要接、但她当时没空回的话 ####

PENDING_KEY = "待回复"          # 落在 全局状态.yaml 里，重启不丢
_PENDING_LAST_SAVE = {"ts": 0.0}


def _pending():
    """待补回的话（纯值列表拷贝）。

    插件跑在独立宿主进程里，GLOBAL 是主进程的 RPC 代理：直接拿
    GLOBAL["待回复"] 得到的是代理，isinstance(..., list) 为假，
    每次都会被当成空表重建，补回队列就丢了。读写走主进程的纯值接口。
    """
    try:
        from core.framework.runtime_state import 待回复快照
        return 待回复快照()
    except Exception:                                  # noqa: BLE001
        from core.framework.runtime_state import GLOBAL
        rows = GLOBAL.get(PENDING_KEY)
        return [dict(r) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _pending_save(rows):
    from core.framework.runtime_state import 存待回复
    try:
        存待回复(rows)
    except Exception as e:                             # noqa: BLE001
        log("[待回复] 落盘失败: %s" % e)


def pending_add(gid, nickname, text, msg_id="", uid="", why="", kind="group",
                 msg_seq="", sender_uid=""):
    """读空气判定「该接」的那句话，她当时在忙或睡着，先记下来等闲了再回。

    why 记下她那会儿在干什么（睡觉、忙着、准备睡），补回时拿它当情境让她自己交代，
    不然对方会觉得她装死。
    """
    text = " ".join(str(text or "").split())
    if not str(gid or "") or not text:
        return False
    rows = _pending()
    rows.append({"gid": str(gid), "who": str(nickname or ""),
                 "uid": str(uid or ""), "text": text,
                 "msg_id": str(msg_id or ""), "msg_seq": str(msg_seq or ""),
                 "sender_uid": str(sender_uid or ""),
                 "why": str(why or ""),
                 "kind": str(kind or "group"),      # group / private：补回时发到哪儿
                 "ts": time.time()})
    # 只留最近 40 条：睡一整夜攒下的闲聊，补的时候也不可能条条都回
    _PENDING_LAST_SAVE["ts"] = time.time()
    _pending_save(rows)
    return True


def pending_all():
    return _pending()


def pending_clear():
    _PENDING_LAST_SAVE["ts"] = 0.0
    _pending_save([])


#### 心里挂着的事（目的）######## 心里挂着的事（目的）######## 心里挂着的事（目的）####

ASK_GOALS = (
    "你是 %s（在外旅行的魔女，嘴硬、好奇、爱钱）。下面是此刻你手上能拿到的东西：\n"
    "%s\n"
    "\n"
    "%s\n"
    "\n"
    "请从中提炼出你现在真正**挂着的事**——不是任务，是心里放不下的：\n"
    "- kind 只能是：弄明白（想搞清楚的）、想玩（想试的）、想分享（看到了想说给人听的）、想要（想跟他开口要的）；\n"
    "- 每条都要能落到具体的一句话上，别写「想了解主人」这种空话；\n"
    "- 跟上面已经挂着的重复就别再提（同一本书、同一件小事换句话说是同一件）；\n"
    "- conf 是你的把握（0~1）；risk 是提出来会不会尴尬（0~1，越高越别急）；\n"
    "- 别硬编，没有就给空数组。"
)

ASK_GOAL_DUP = (
    "这是伊蕾娜心里挂着的事。下面是【已经挂着的】和【这轮新提炼出来的】：\n"
    "【已经挂着的】\n"
    "%s\n"
    "【这轮新提炼的】\n"
    "%s\n"
    "\n"
    "判两件事：\n"
    "1) 新条目里每一条，是不是跟【已经挂着的】里某一条其实是**同一件事**——"
    "同一件东西、同一个话题都算，换个说法、换个问法、换个角度问都还是同一件；"
    "对应第几条就把序号写下来，都不是就写 -1；\n"
    "2) 新条目之间要是彼此重复，只留最靠前那条，其余的把序号写进 drop。\n"
    "dup_of 的顺序跟【这轮新提炼的】一致，一条一个位置。"
)


GOAL_PATH = _data_path("目的状态.yaml")


def _goal_load():
    doc = yaml_load(GOAL_PATH, {}) or {}
    return doc if isinstance(doc, dict) else {}


def _goal_save(doc):
    try:
        yaml_dump(GOAL_PATH, doc)
    except Exception as e:                             # noqa: BLE001
        log("[目的] 写目的状态失败: %s" % e)


def _goal_gid(text):
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()


def _素材上限():
    """「目的提炼」一次摆给模型的素材上限（字）。

    以前这里把 12 个群的全部近况（5.7 万行 / 158 万字）+ 全部记忆（8 万字）
    原样塞成一条提示词：整包 180 万字，被 clip 硬砍到 27 万字才发出去。
    每 45 分钟一次 = 一天 32 次 × 27 万字，又贵又容易撞上上游整包风控
    （2026-12-18 查：116 次「判断」风控里 62 次就是这条大包）。
    """
    try:
        return max(2000, int(cfg_get("生活现场.目的素材字数")))
    except Exception as e:                             # noqa: BLE001
        log("[目的] 读素材上限失败，按 30000 字走: %s" % e)
        return 30000


def _goal_materials():
    """攒素材：只取现成的，不额外调用。两路大料各按总上限的比例分，别整库倒。

    - 记着的事：占四成，按条攒到上限为止；
    - 群里刚在聊：占六成，**每群只取最近 20 行**（新的话才有用，旧的都是陈年流水）。
    """
    cap = _素材上限()
    bits = []
    try:
        life = (goal_block() or "").strip()
        if life:
            bits.append(life.replace("\n", " "))
    except Exception:                                  # noqa: BLE001
        pass
    try:
        from core.framework.extension_api import 模块 as _扩展模块_322
        open_questions = getattr(_扩展模块_322('记忆学习'), 'open_questions')
        q = open_questions()
        if q:
            bits.append("她没弄明白的事：" + q)
    except Exception:                                  # noqa: BLE001
        pass
    try:
        from core.framework.extension_api import 模块 as _扩展模块_329
        MEMORY = getattr(_扩展模块_329('记忆学习'), 'MEMORY')
        rows, used, m_cap = [], 0, int(cap * 0.4)
        for uid, items in list(MEMORY.items()):
            for it in (items or []):
                t = str((it or {}).get("text") or "").strip()
                if not t:
                    continue
                if used + len(t) > m_cap:
                    break
                rows.append(t)
                used += len(t) + 1
        if rows:
            bits.append("记着的事：" + "；".join(rows))
    except Exception:                                  # noqa: BLE001
        pass
    try:
        from core.framework.runtime_state import GROUP_RECENT
        tail, used, g_cap = [], 0, int(cap * 0.6)
        for gid, lines in list(GROUP_RECENT.items()):
            for x in list(lines)[-20:]:
                s1 = str(x)
                if used + len(s1) > g_cap:
                    break
                tail.append(s1)
                used += len(s1) + 3
        if tail:
            bits.append("群里刚在聊：" + " / ".join(tail))
    except Exception:                                  # noqa: BLE001
        pass
    return "\n".join("- " + b for b in bits)


def _目的判重_字面(old_rows, new_rows):
    """预设档的字面判重：4 个字以上重合算同一件。简单、可预测。"""
    def _key(t):
        return set(str(t or ""))
    dup = []
    for i, n in enumerate(new_rows):
        nset = _key(n.get("text"))
        命中 = -1
        for j, o in enumerate(old_rows):
            共 = len(nset & _key(o.get("text")))
            if 共 >= 4:
                命中 = j
                break
        dup.append(命中)
    return dup, []


def _goal_judge(old_rows, new_rows):
    """让模型自己判「这几条新提炼的，是不是已经挂着的那件事」。

    以前是拿字面重合率拍个阈值（4 个字一样就算一件），同一件事换个说法就漏过去，
    池子里能堆出七八条"渡鸦"。这里把两边一起摆给它，认不认得出是它的事。
    返回 (dup_of, drop)：dup_of[i] = 跟已有清单第几条是同一件（0 起，-1 = 不是）；
    drop = 新条目里彼此重复、该丢掉的序号。判不出来返回 None。
    """
    # 「预设」档：不问模型，按字面重合率判重（老办法，可预测）。
    # 「模型判断」档：把两边摆给模型，认不认得出是同一件是它的事。
    from core.framework.runtime_state import 是预设
    if 是预设("生活现场"):
        return _目的判重_字面(old_rows, new_rows)
    from core.framework.model_judge import _query
    old_txt = "\n".join("%d. %s" % (i, str(g.get("text")))
                        for i, g in enumerate(old_rows)) or "（现在没挂着什么事）"
    new_txt = "\n".join("%d. %s" % (i, str(g.get("text")))
                        for i, g in enumerate(new_rows))
    from core.framework.prompt_card import prompt as _prompt
    data = _query(
        _prompt("目的判重", old=old_txt, new=new_txt),
        '{"dup_of": [-1, 0, 2], "drop": []}',
        max_tokens=200)
    if not isinstance(data, dict):
        return None
    dup = data.get("dup_of")
    if not isinstance(dup, list) or len(dup) != len(new_rows):
        return None
    out = []
    for x in dup:
        try:
            out.append(int(x))
        except Exception:                              # noqa: BLE001
            out.append(-1)
    drop = []
    for x in (data.get("drop") or []):
        try:
            n = int(x)
        except Exception:                              # noqa: BLE001
            continue
        if 0 <= n < len(new_rows):
            drop.append(n)
    return out, drop


def goal_refresh(force=False):
    """提炼新的目的。同一批素材不会反复抬分（看过的不再算新证据）。"""
    gap = float(cfg_get("生活现场.目的提炼分钟"))
    doc = _goal_load()
    now = time.time()
    if not force and now - float(doc.get("上次提炼") or 0) < gap * 60:
        return 0
    doc["上次提炼"] = now
    mat = _goal_materials()
    if not mat.strip():
        _goal_save(doc)
        return 0
    seen = set(doc.get("看过") or [])
    from core.framework.model_judge import _query
    cur_now = [g for g in (doc.get("目的") or []) if isinstance(g, dict)]
    have = ("现在心里已经挂着的（**同一件事别再提一条新的**，换个说法也算同一件）：\n"
            + "\n".join("- " + str(g.get("text")) for g in cur_now)
            if cur_now else "现在心里没挂着什么事。")
    from core.framework.prompt_card import prompt as _prompt
    data = _query(
        _prompt("目的提炼", material=mat, have=have),
        '{"goals": [{"kind": "弄明白", "text": "一句话说清想要什么", '
        '"conf": 0.6, "risk": 0.2, "why": "哪条素材让你这么想"}]}',
        max_tokens=380)
    goals = data.get("goals") if isinstance(data, dict) else None
    if not isinstance(goals, list) or not goals:
        _goal_save(doc)
        return 0
    cur = [g for g in (doc.get("目的") or []) if isinstance(g, dict)]
    old = {_goal_gid(g.get("text") or "") for g in cur}
    # 先把候选整理出来（同一段原文重复的就不要了），再交给她自己判是不是同一件事
    cand = []
    for g in goals:
        if not isinstance(g, dict):
            continue
        text = str(g.get("text") or "").strip()
        if not text:
            continue
        gid = _goal_gid(text)
        if gid in old or gid in seen:
            continue
        old.add(gid)
        cand.append({"id": gid, "kind": str(g.get("kind") or ""), "text": text,
                     "conf": float(g.get("conf") or 0.5),
                     "risk": float(g.get("risk") or 0.2),
                     "why": str(g.get("why") or ""),
                     "born": now, "用掉": 0})
    # 是不是同一件事，交给她自己认（不再拿字面重合率拍阈值）
    judged = _goal_judge(cur, cand) if cand else ([], [])
    if judged is None:
        log("[目的] 这轮没判出哪条重复，先不挂（下轮再提炼）")
        _goal_save(doc)
        return 0
    dup_of, drop = judged
    added = 0
    for i, item in enumerate(cand):
        dup = dup_of[i] if i < len(dup_of) else -1
        if isinstance(dup, int) and 0 <= dup < len(cur):
            # 跟已经挂着的是同一件事：并回那条，只把把握抬高，不另挂一条
            cur[dup]["conf"] = max(float(cur[dup].get("conf") or 0.5),
                                   float(item.get("conf") or 0.5))
            log("[目的] 「%s」跟「%s」是同一件事，并掉了"
                % (item["text"], str(cur[dup].get("text"))))
            continue
        if i in drop:
            log("[目的] 「%s」跟这轮另一条重复，不要了" % item["text"])
            continue
        cur.append(item)
        added += 1
    # 过期：挂太久还没说出口的，自然凉掉
    keep_h = float(cfg_get("生活现场.目的.过期小时") or 72)
    cur = [g for g in cur if now - float(g.get("born") or 0) < keep_h * 3600]
    doc["目的"] = cur
    doc["看过"] = list(seen)[:]
    _goal_save(doc)
    if added:
        log("[目的] 新挂了 %d 件事：%s" % (added, "；".join(
            "%s（%s）" % (g["text"], g["kind"]) for g in cur[-added:])))
    return added


def goal_pick():
    """挑一个现在最该开口说的目的：把握大、尴尬风险小、还没说过。"""
    doc = _goal_load()
    now = time.time()
    cand = [g for g in (doc.get("目的") or [])
            if isinstance(g, dict) and not int(g.get("用掉") or 0)]
    if not cand:
        return None
    cand.sort(key=lambda g: (float(g.get("conf") or 0.5)
                             - float(g.get("risk") or 0.2) * 0.5), reverse=True)
    g = cand[0]
    # 太老的不提（挂了半天了，早不是这会儿的心情）
    if now - float(g.get("born") or 0) > 8 * 3600:
        return None
    return g


def goal_mark_used(gid, ok=True):
    doc = _goal_load()
    for g in (doc.get("目的") or []):
        if isinstance(g, dict) and str(g.get("id")) == str(gid):
            g["用掉"] = int(g.get("用掉") or 0) + 1
            g["说过"] = time.strftime(TS_FMT)
            g["成了"] = bool(ok)
    _goal_save(doc)


def goal_rows(limit=3):
    """她心里还挂着的事（没开口说过的），按挂上去的顺序给。limit=0 表示不限。

    开口那一趟要让她用序号指认「这轮说的是哪条」，所以序号只能从这一处出——
    清单和序号一份真相，别的地方不要自己再排一遍。
    """
    rows = [g for g in (_goal_load().get("目的") or [])
            if isinstance(g, dict) and not int(g.get("用掉") or 0)]
    return rows[:limit] if limit else rows


def goal_block(numbered=False):
    """给主动开口的现场用：她现在心里挂着什么。

    状态闸门在 核心/此刻.py 的 life_bundle()：睡眠时整包不注入
    （她半夜读到"今天在旧磨坊…"就当成现在，说过"收拾包袱、天亮赶路"）。
    """
    rows = goal_rows(3)
    if not rows:
        return ""
    if numbered:
        lines = ["%d. %s（%s）" % (i, str(g.get("text")), str(g.get("kind") or "事"))
                 for i, g in enumerate(rows, 1)]
    else:
        lines = ["- %s（%s）" % (str(g.get("text")), str(g.get("kind") or "事"))
                 for g in rows]
    return ("\n\n【你心里挂着的事】这些是你自己想弄明白/想试/想分享的，"
            "开口时可以挑一件说，也可以不挑——但别装作心里什么都没有：\n"
            + "\n".join(lines))


def goal_loop():
    """常驻：定时提炼目的，顺手把今天的事推进一格。"""
    from core.framework.service import 继续运行, 等待
    log("[目的] 挂了事再开口：每 %.0f 分钟看一眼她心里想要什么"
        % float(cfg_get("生活现场.目的提炼分钟")))
    while 继续运行():
        try:
            if not 等待(float(cfg_get("生活现场.目的提炼分钟")) * 60):
                break
            goal_refresh()
            life_seed()
        except Exception as e:                         # noqa: BLE001
            log("[目的] 循环出错: %s" % e)
            if not 等待(300):
                break



#### 状态闸门 ####

def phase():
    """她此刻的状态：sleep / busy / free。判据只认作息卡的 sleep/busy 标记。"""
    try:
        from core.framework.extension_api import 模块 as _扩展模块_574
        situation = getattr(_扩展模块_574('情绪引擎'), 'situation')
        return str(situation().get("phase") or "free")
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 取状态失败: %s" % e)
        return "free"


def is_sleep():
    return phase() == "sleep"


def life_bundle():
    """生活化上下文打包：今天的事 + 心里的目的 + 屏幕所见。

    睡着时整包为空——不是每个来源自己判断，而是这里一次性掐掉。
    """
    if is_sleep():
        return ""
    parts = []
    try:
        parts.append((life_block() or "").strip())
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 生活块失败: %s" % e)
    try:
        
        parts.append((goal_block() or "").strip())
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 目的块失败: %s" % e)
    try:
        
        from core.framework.extension_api import 模块 as _扩展模块_604
        _seen_block = getattr(_扩展模块_604('网络梗库'), 'seen_block')
        parts.append((_seen_block() or "").strip())
    except Exception as e:                             # noqa: BLE001
        log("[此刻] 看过块失败: %s" % e)
    return "".join(p for p in parts if p)


def sleep_note():
    """给提示词的一行状态说明；不是睡着的时候返回空串。"""
    if not is_sleep():
        return ""
    return ("\n\n【你此刻的状态】你正睡着。今天白天的安排一件都还没发生——"
            "他要是问「你在干嘛」，就照实说在睡/刚被吵醒；"
            "**别把白天的行程、明天要办的事说成正在做或刚做完**。")




#### 作息与发生的事（原 日程管理.py，并入生活）####
ASK_DAY = (
    "%s\n"
    "\n"
    "今天是 %s（星期%s），现在 %s。\n"
    "你此刻的心情：%s。\n"
    "\n"
    "按你自己的性子、心情和手头的情况，决定今天这一天怎么过：什么时候睡、什么时候起、几时吃饭、白天是赶路还是接委托还是蹲集市闲逛、哪几段是真的抽不开身。全由你自己拿主意，不用照谁给的清单填。\n"
    "\n"
    "格式要求：\n"
    "1. 从 00:00 排到 24:00，一段接一段，不能有空档，也不能重叠；"
    "起止时间一律写整点 HH:00，不用分钟；分钟只用在具体事件上。\n"
    "2. 真正睡着的那些段必须带 \"sleep\": true，busy 也写 true；躺着看书、打盹但还醒着不算睡。\n"
    "3. title 只写大类，2~6 个字：睡觉、早饭、午饭、晚饭、洗漱、出门办事、闲逛、看书、算账。"
    "不写地点、不写细节、不把两件事并在一句里——地点和细节是事件的事。\n"
    "4. 一天按 8-8-8 分：睡 8 小时、办事 8 小时、自己的时间 8 小时。"
    "三项各家在 7~9 小时之间随机浮动，别每天都一样，也别偏太多。"
    "每一项都可以拆成几段累计，不必连成一整块：办事可以是两个 4 小时，"
    "也可以 3+3+2；自己时间和睡觉同样，怎么拆都行，加够数就行。"
    "busy 标的就是那 8 小时办事：赶路、接委托、跑腿、正经活儿；"
    "吃饭、洗漱、闲逛、看书、发呆算自己的时间，busy 写 false。\n"
    "5. 分段按大类分，一天 5~9 段：睡 / 早饭 / 上午出门 / 午饭 / 下午 / 晚饭 / 夜里 / 睡前收尾。"
    "每段不少于 1 小时，洗漱收尾可以 30 分钟；别切成半小时一小块的细账。"
    "具体做了哪件小事、买了什么、跟谁拌嘴，那是事件，另外记，不写进这里。\n"
    "6. 夜里 23:00 到早上 07:00 你就是睡着，别在这段时间里排看书、算账、赶路这类清醒的事；真有事非熬夜不可再另说。\n"
    "7. 排完对一眼现在的钟点：%s 这一刻你在做什么，得和上面的安排对得上。\n"
    "8. 最后一段（收到 24:00 的那段）必须是你已经躺下睡着，带上 sleep 标记。\n"
    "9. 睡前要留 30~60 分钟收尾（回房、洗漱、收拾包袱、熄灯），这一段 sleep 写 false，也不能标 busy；躺下睡着是收尾之后的事，不许从正经活动直接跳到睡着。\n"
    "10. 三顿饭各占自己的一段，不许塞进赶路、看书那种长段里："
    "早饭落在 06:30~09:30，午饭 11:00~14:00，晚饭 17:00~20:00；"
    "标题就写「早饭」「午饭」「晚饭」，吃了什么算事件。"
    "忙起来可以晚一点，但晚饭不许晚过 20:00。\n"
    "11. 每段顺手定好这一段穿什么：写 \"outfit\"，只能从你自己的衣柜里挑：%s。睡着就是睡裙，在房间里歇着看书就穿便服，出门赶路、接委托、逛集市穿魔女装，去学园上课穿制服——按这一段在做什么来定。\n"
    "\n"
    "只输出 JSON，不要解释、不要代码块：\n"
    "%s"
)

def _hm_minutes(value, default=0):
    # ruamel 默认按 YAML 1.1 解析，没加引号的 "10:30" 会被读成六十进制整数 630。
    # 这里两种都认，免得整张卡的时间全变成一串数字。
    if isinstance(value, int) and 0 <= value < 1440:
        return value
    try:
        h, m = str(value).split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return default

def _min_to_hm(minutes):
    minutes %= 1440
    return "%02d:%02d" % (minutes // 60, minutes % 60)

SCHEDULE_STATE_PATH = _data_path("日程状态.yaml")

# 作息卡的版本号：排程方式一变就加一，旧卡下次读取时自动重排
SCHEDULE_VERSION = 14

# 只给格式示例，具体内容全由模型现写
PLAN_HINT = ('{"blocks": [{"start": "00:00", "end": "07:35", "title": "……", '
             '"busy": true, "sleep": true, "outfit": "睡裙"}, '
             '{"start": "07:35", "end": "08:10", "title": "……", "busy": false, '
             '"sleep": false, "outfit": "便服"}]}')


def _outfit_names():
    """衣柜里有哪几套（换装皮肤.服饰段里的名字），排程时让模型从这里面挑。"""
    items = (CFG.get("换装皮肤") or {}).get("服饰") or []
    return [str(x.get("名称") or "") for x in items if x.get("名称")]


def _min_to_clock(minutes):
    """分钟转 HH:MM；1440 写成 24:00，表示一天收尾。"""
    minutes = int(minutes)
    if minutes >= 1440:
        return "24:00"
    return _min_to_hm(minutes)


def _norm_hm(value):
    """把模型给的时间统一成 HH:MM；不合法返回 None。"""
    m = re.match(r"^\s*(\d{1,2})\s*[:：]\s*(\d{1,2})", str(value or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h == 24 and mi == 0:
        return "24:00"
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return "%02d:%02d" % (h, mi)


def _load_json(text):
    """从模型回包里取 JSON 对象；取不出返回 None，让调用方重排。

    以前只认「整段都是 JSON」：模型习惯包 ```json 围栏、前后带一句说明、
    或尾逗号，json.loads 直接失败，就报「模型给的段太少（0 段）」。
    统一走 宽松JSON.解析JSON对象（围栏/说明/尾逗号/错配括号都能修）。
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        from core.framework.loose_json import 解析JSON对象
        data = 解析JSON对象(raw)
    except Exception:                             # noqa: BLE001
        try:
            data = json.loads(raw)
        except Exception:                         # noqa: BLE001
            data = None
    if not isinstance(data, dict):
        log("[日程] 回包不是 JSON 对象：%s" % raw[:160].replace("\n", " "))
        return None
    return data


def _plan_prompt():
    """把「今天怎么过」的现场摆给模型：人设、日期、此刻的心情。"""
    from core.framework.extension_api import 模块 as _扩展模块_731
    mood_now = getattr(_扩展模块_731('情绪引擎'), 'mood_now')
    now = time.localtime()
    persona = str(CFG.get("人格") or "").strip()
    mood = {"angry": "心里还堵着火，看什么都不顺眼",
            "ignored": "有点发闷，提不起劲",
            "normal": "还行，没什么特别"}.get(mood_now(), "还行，没什么特别")
    clock = time.strftime("%H:%M")     # 卡里「现在几点」出现两次，两次都要填
    return ASK_DAY % (persona, time.strftime("%Y-%m-%d"),
                      "一二三四五六日"[now.tm_wday], clock,
                      mood, clock,
                      "、".join(_outfit_names()) or "魔女装", PLAN_HINT)


def _repair_blocks(raw):
    """把模型给的段收成一张连续的 24 小时卡；结构不成立返回 None 让它重排。"""
    items = []
    for b in (raw if isinstance(raw, list) else []):
        if not isinstance(b, dict):
            continue
        s, e = _norm_hm(b.get("start")), _norm_hm(b.get("end"))
        title = str(b.get("title") or "").strip()
        if not s or not e or not title:
            continue
        s0, e0 = _hm_minutes(s), _hm_minutes(e)
        if e0 <= s0:
            continue
        outfit = str(b.get("outfit") or "").strip()
        if outfit not in _outfit_names():
            outfit = ""
        items.append({"s": s0, "e": e0, "title": title,
                      "busy": bool(b.get("busy")), "sleep": bool(b.get("sleep")),
                      "outfit": outfit})
    if len(items) < 3:
        log("[日程] 模型给的段太少（%d 段），重排" % len(items))
        return None
    items.sort(key=lambda x: x["s"])

    # 跨零点那两段必须接住 00:00 和 24:00
    if items[0]["s"] > 0:
        if not items[0]["sleep"]:
            log("[日程] 作息从 %s 才开始，零点那段缺了，重排"
                % _min_to_clock(items[0]["s"]))
            return None
        items[0]["s"] = 0
    if items[-1]["e"] < 1440:
        if not items[-1]["sleep"]:
            log("[日程] 作息到 %s 就断了，重排" % _min_to_clock(items[-1]["e"]))
            return None
        items[-1]["e"] = 1440

    out = []
    for it in items:
        if it["e"] <= it["s"]:
            continue
        if out and it["s"] != out[-1]["e"]:
            gap = it["s"] - out[-1]["e"]
            if gap > 180:
                log("[日程] 中间空了 %d 分钟，重排" % gap)
                return None
            out[-1]["e"] = it["s"]            # 小缝补上、小重叠裁掉
            if out[-1]["e"] - out[-1]["s"] < 10:
                out.pop()
        out.append(it)

    # 短于 10 分钟的碎段并进前一段
    merged = []
    for it in out:
        if merged and it["e"] - it["s"] < 25:
            merged[-1]["e"] = it["e"]
            continue
        merged.append(it)
    if len(merged) < 3:
        log("[日程] 合并碎段之后只剩 %d 段，重排" % len(merged))
        return None
    merged[0]["s"] = 0
    merged[-1]["e"] = 1440

    if len(merged) > 24:
        log("[日程] %d 段太碎了，重排" % len(merged))
        return None
    sleep_min = sum(b["e"] - b["s"] for b in merged if b["sleep"])
    if not (390 <= sleep_min <= 570):
        log("[日程] 睡了 %d 小时，8-8-8 里睡觉该在 6.5~9.5 小时，重排"
            % round(sleep_min / 60.0, 1))
        return None
    busy_min = sum(b["e"] - b["s"] for b in merged
                   if b["busy"] and not b["sleep"])
    if not (390 <= busy_min <= 570):
        log("[日程] 办事 %d 小时，8-8-8 里该在 6.5~9.5 小时，重排"
            % round(busy_min / 60.0, 1))
        return None
    if not any(b["sleep"] and b["e"] - b["s"] >= 120 for b in merged):
        log("[日程] 排出来没有一整段正经觉，重排")
        return None

    # 睡前得有过渡：晚上入睡那段的上一段至少 30 分钟，而且不是忙活、也不是睡
    for i, b in enumerate(merged):
        if not b["sleep"] or i == 0 or b["s"] < 1200:
            continue
        prev = merged[i - 1]
        gap = b["s"] - prev["s"]
        if gap < 30:
            log("[日程] 睡前只有 %d 分钟，没收尾的时间，重排" % gap)
            return None
        if prev["busy"] or prev["sleep"]:
            log("[日程] 睡前那段还在忙/还在睡，没有过渡，重排")
            return None

    # 标题只准写大类：长了、或者把两件事并在一句里，都是把事件写进日程了
    for b in merged:
        t = str(b["title"])
        if len(t) > 10 or "，" in t or "," in t:
            log("[日程] 标题太长或并了两件事：「%s」，重排" % t)
            return None

    # 校验用餐段：须独立成段且落在合理时间范围内
    for b in merged:
        title = str(b["title"])
        if not MEAL_RE.search(title):
            continue
        if b["e"] - b["s"] > MAX_BLOCK_MIN:
            log("[日程] 「%s」这段 %d 分钟，吃饭挂在长段里没有落点，重排"
                % (title, b["e"] - b["s"]))
            return None
        if re.search(r"晚餐|晚饭", title) and not (16 * 60 <= b["s"] <= 20 * 60 + 30):
            log("[日程] 晚饭落在 %s，太晚了，重排" % _min_to_clock(b["s"]))
            return None

    # 时段边界吸附到整点：日程按整点划分，分钟留给事件
    snapped = []
    for b in merged:
        # 向下取整：边界提前而不是推后，避免把段内刚发生的事件挤到上一段
        s0 = (b["s"] // 60) * 60
        e0 = (b["e"] // 60) * 60
        if snapped:
            s0 = snapped[-1]["e"]                # 前后相接，不留缝不重叠
        if e0 <= s0:
            continue                             # 吸附后长度为零，丢掉
        item = dict(b)
        item["s"], item["e"] = s0, e0
        snapped.append(item)
    if snapped:
        snapped[0]["s"] = 0
        snapped[-1]["e"] = 1440
    merged = snapped or merged

    return [{"start": _min_to_clock(b["s"]), "end": _min_to_clock(b["e"]),
             "title": b["title"], "busy": b["busy"], "sleep": b["sleep"],
             "outfit": b.get("outfit") or ""}
            for b in merged]


def _wake_time(blocks):
    """起床时间：中午之前那截最长的睡眠结束的点。"""
    best = None
    for b in blocks:
        if not b.get("sleep") or _hm_minutes(b["end"]) > 720:
            continue
        dur = _hm_minutes(b["end"]) - _hm_minutes(b["start"])
        if best is None or dur > best[0]:
            best = (dur, b["end"])
    if best:
        return best[1]
    for b in blocks:
        if not b.get("sleep"):
            return b["start"]
    return blocks[0]["end"] if blocks else ""


def _bed_time(blocks):
    """入睡时间：晚上那段睡眠的开始；夜里才睡的，取最长那觉的起点。"""
    late = [b["start"] for b in blocks
            if b.get("sleep") and _hm_minutes(b["start"]) >= 1200]
    if late:
        return late[-1]
    best = None
    for b in blocks:
        if not b.get("sleep"):
            continue
        dur = _hm_minutes(b["end"]) - _hm_minutes(b["start"])
        if best is None or dur > best[0]:
            best = (dur, b["start"])
    return best[1] if best else _wake_time(blocks)


def _ask_plan():
    """问模型要今天的一整天；两次都不成，就返回空（不塞任何预设）。"""
    try:
        from core.framework.brain import llm_quick
    except Exception as e:                        # noqa: BLE001
        log("[日程] 拿不到模型: %s" % e)
        return []
    prompt = _plan_prompt()
    for attempt in (1, 2, 3, 4):
        text = llm_quick(prompt, max_tokens=2000, temperature=0.9)
        if not text:
            log("[日程] 第 %d 次问模型，没回话" % attempt)
            continue
        data = _load_json(text)
        blocks = _repair_blocks(data.get("blocks") if isinstance(data, dict) else None)
        if blocks:
            return blocks
        log("[日程] 第 %d 次排出来的不合规，重来" % attempt)
    return []


def _gen_day_blocks():
    """一天怎么过全交给模型现写；排不出来就空着，不留写死的活动。"""
    blocks = _ask_plan()
    if not blocks:
        log("[日程] 今天的作息没排出来，先空着")
        return []
    busy_min = sum(_hm_minutes(b["end"]) - _hm_minutes(b["start"])
                   for b in blocks if b.get("busy") and not b.get("sleep"))
    log("[日程] 她排好了今天：%d 段，忙 %d 小时，%s 起、%s 睡"
        % (len(blocks), busy_min // 60, _wake_time(blocks), _bed_time(blocks)))
    return blocks

def _归一时刻(value, default=""):
    """把日程里的时间收成 HH:MM。

    YAML 1.1 会把没加引号的 13:00 读成六十进制整数 780（09:00 因为前导零反而保持字符串），
    整张卡就会混着字符串和分钟数；这里两种都认，统一回 HH:MM。
    """
    if isinstance(value, bool):
        return default
    if isinstance(value, int) and 0 <= value <= 1440:
        return _min_to_clock(value)
    s = str(value or "").strip()
    if not s:
        return default
    if s.isdigit() and int(s) <= 1440:
        return _min_to_clock(int(s))
    m = re.match(r"^(\d{1,2})[:：](\d{1,2})$", s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if h == 24 and mi == 0:
            return "24:00"
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return "%02d:%02d" % (h, mi)
    return default or s


def _归一日程(data):
    """读/写前把 blocks 的 start/end 和 events 的 at 统一成 HH:MM。"""
    if not isinstance(data, dict):
        return data
    for b in (data.get("blocks") or []):
        if not isinstance(b, dict):
            continue
        for k in ("start", "end"):
            if k in b:
                b[k] = _归一时刻(b.get(k), str(b.get(k) or ""))
        for e in (b.get("events") or []):
            if isinstance(e, dict) and "at" in e:
                e["at"] = _归一时刻(e.get("at"), str(e.get("at") or ""))
    return data


def load_schedule_state():
    try:
        data = yaml_load(SCHEDULE_STATE_PATH, {})
        return _归一日程(data) if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        log("读取 日程.yaml 失败: %s" % e)
        return {}

def _quote_hm(doc):
    """把 blocks 里的 start/end 收成 HH:MM 并加引号，防止再被读成 780 这种数字。"""
    _归一日程(doc)
    try:
        from ruamel.yaml.scalarstring import SingleQuotedScalarString as SQ
        for b in (doc.get("blocks") or []):
            if not isinstance(b, dict):
                continue
            for k in ("start", "end"):
                if isinstance(b.get(k), str):
                    b[k] = SQ(b[k])
    except Exception:                             # noqa: BLE001
        pass
    return doc


def save_schedule_state(state):
    try:
        yaml_dump(SCHEDULE_STATE_PATH, _quote_hm(state))
    except Exception as e:
        log("写入 日程.yaml 失败: %s" % e)

# 用餐段不参与相邻合并，保证饭点独立成段
MEAL_RE = re.compile(r"早餐|早饭|午餐|午饭|晚餐|晚饭|吃饭|啃|喝汤|汤|面包|饭堂|饭馆")
MAX_BLOCK_MIN = 300            # 单段最长时长，分钟

_GEN_LOCK = threading.Lock()


def _ready(state, today):
    return (state.get("date") == today
            and state.get("blocks")
            and int(state.get("ver") or 0) == SCHEDULE_VERSION)


def _cooldown(state, today):
    return (state.get("date") == today
            and not state.get("blocks")
            and (state.get("retry_at") or 0.0) > time.time())


def today_blocks(force_new=False):
    """今天的作息卡：一天只问模型一次；排不出来就空着，十分钟后再试。"""
    today = time.strftime("%Y-%m-%d")
    state = load_schedule_state()
    if not force_new:
        if _ready(state, today):
            return state["blocks"]
        if _cooldown(state, today):
            return []                      # 刚试过没排出来，别每条消息都去问模型
    with _GEN_LOCK:
        state = load_schedule_state()      # 排队的时候可能已经被别的线程排好了
        if not force_new:
            if _ready(state, today):
                return state["blocks"]
            if _cooldown(state, today):
                return []
        old_evs = []
        for b in (state.get("blocks") or []):
            for e in (b.get("events") or []):
                if isinstance(e, dict) and e.get("what"):
                    old_evs.append(dict(e))
        blocks = _coalesce(_gen_day_blocks())
        if old_evs and blocks:
            for e in old_evs:                  # 大段重排了，小事还在：按时间重新挂
                b = _block_at({"blocks": blocks}, e.get("at"))
                if b is not None:
                    b.setdefault("events", []).append(e)
        doc = {"date": today, "ver": SCHEDULE_VERSION, "blocks": blocks}
        # 同一张卡里的另外两段不能丢：具体的小事、欠着的账
        for keep_key in ("carry", "昨天", "提醒"):
            if state.get(keep_key):
                doc[keep_key] = state[keep_key]
        if state.get("date") and state.get("date") != today:
            # 跨天了：昨天没办完的（带 follow 的）转成今天的欠账
            carry = list(doc.get("carry") or [])
            known = {str(c.get("what") or "") for c in carry}
            for e in old_evs:
                if e.get("follow") and str(e.get("what") or "") not in known:
                    carry.append({"what": str(e.get("what") or ""),
                                  "follow": str(e.get("follow") or ""),
                                  "from": str(state.get("date") or "")})
            doc["carry"] = carry
        if not blocks:
            doc["retry_at"] = time.time() + 600
        save_schedule_state(doc)
        return blocks


#### 今天的小事（挂在作息卡的段下面） ####

# 具体的小事不再单独存一张卡：日程是大类（一天几大段），事件是段下面的事，
# 都写在 作息卡（日程状态.yaml）里——同一段时间本来就该只有一份记录。


def today_events():
    """今天的具体小事（挂在日程各段下面）。"""
    try:
            return all_events()
    except Exception as e:                             # noqa: BLE001
        log("[生活] 取今天的事失败: %s" % e)
        return []


def life_events_passed():
    """今天已经发生的小事（按日程顺序）。

    单独提出来是因为"报备"一次只能说其中一件：整块倒给模型，它就会把
    点零钱、喝汤、看书串成一坨报出来。
    """
    now_hm = time.strftime("%H:%M")
    # done=True 是**全天预设**（写日程卡时整段都标），不是「真的到点了」。
    # 只看 done 会把 07:02 当成 13:50 —— LLM 以为现在是下午，看到「07:00 被吵醒」
    # 就接「说好睡回笼觉」的剧本（2026-12-02 早上就是这么来的）。
    # 一律按 at <= now 过滤，done 只是「标记已发生」，不能拿来猜时间。
    return [e for e in today_events()
            if _时刻(e.get("at")) <= now_hm]


def _life_scene():
    """给她生成事件用的现场：日程大段、昨天做过的、还欠着的。"""
    from core.framework.runtime_state import clock_note
    act = ["%s-%s %s" % (b.get("start"), b.get("end"), b.get("title"))
           for b in (today_blocks() or []) if b.get("title")]
    carry = get_carry()
    last = yesterday_digest()
    lines = ["现在：%s（%s）" % (clock_note(), time.strftime("%Y-%m-%d 星期%w"))]
    if act:
        lines.append("今天的日程（大段）：\n" + "\n".join("- " + x for x in act))
    if last:
        lines.append("昨天做过的事（今天**别再演一遍**，地点和情节换新的）："
                     + "；".join(last))
    if carry:
        lines.append("还没办完、今天得接着办的：" +
                     "；".join("-%s（%s）" % (c.get("what"), c.get("follow"))
                               for c in carry))
    return "\n".join(lines)


def life_seed(force=False):
    """给今天排几件具体的小事，挂到日程各段下面。一天只生成一次，除非 force。"""
    if not cfg_get("生活现场.生活.每天事件数"):
        return []
    if today_events() and not force:
        return today_events()
    if force:                                  # 重排：先清空当天旧事件，不然会叠加
        st = load_schedule_state()
        for b in (st.get("blocks") or []):
            if isinstance(b, dict):
                b.pop("events", None)
        save_schedule_state(st)
    n = int(cfg_get("生活现场.生活.每天事件数") or 4)
    from core.framework.model_judge import _query
    data = _query(
        "你是 %s（一个在外旅行的魔女）。这是你今天的现场：\n%s\n\n"
        "请把今天排成 %d 件具体的小事，让它像一个人真实的一天：\n"
        "- 日程只写大类，细节全放在事件里：买了什么、什么坏了、路上撞见谁、跟谁拌嘴、读到哪一段；\n"
        "- 每个大段都至少有一件，长的时段可以两三件；\n"
        "- 时间写到分钟，落在那一段的起止之间；\n"
        "- place 要写清是在屋里还是在外面（屋里：旅店房间、楼下饭堂、铺子里、床上；"
        "外面：集市摊子、街上、溪谷、公会、酒馆、赶路途中）——她能不能开电脑玩、"
        "她这会儿是在屋里还是在外面，就靠这个地点判断；\n"
        "- 标着 sleep 的时段是睡着的，别往里面排事；\n"
        "- 事件要跟着日程走，前后接得上：写清从哪来、到哪去，换段的时候要有过渡"
        "（收尾、结账、赶路、换装、进门），别上一段的事突然断掉，也别直接跳到下一段。\n"
        "- **最多留一件拖到明天**（follow 写清什么没做完），别每件都办完，也别天天欠着；\n"
        "- **昨天出现过的地方和剧情今天要换掉**：换条街、换个摊子、换个麻烦；\n"
        "- 别写成待办清单，也别写成任务，就是今天发生的事。"
        % (persona_name(), _life_scene(), n),
        '{"events": [{"at": "08:20", "what": "具体做了什么", '
        '"place": "在哪", "follow": "没做完就留一句，办完留空", '
        '"calm": 这件事算不算解闷/消遣（看书、喝酒、闲逛、发呆、晒太阳、逗猫这类写 true，'
        '办事跑腿写 false）}]}',
        max_tokens=1600)
    evs = []
    for x in (data or {}).get("events") or []:
        if not isinstance(x, dict):
            continue
        what = str(x.get("what") or "").strip()
        if not what:
            continue
        ev = {"at": str(x.get("at") or ""), "what": what,
              "place": str(x.get("place") or ""),
              "follow": str(x.get("follow") or ""), "done": False}
        ev["calm"] = bool(x.get("calm")) if isinstance(x.get("calm"), bool) else is_calm(ev)
        evs.append(ev)
    if not evs:
        log("[生活] 今天的事没排出来，下次再说")
        return []
    evs.sort(key=lambda e: e.get("at") or "99:99")
    blocks_now = today_blocks()
    for e in evs:
        if (_block_at({"blocks": blocks_now}, e["at"]) or {}).get("sleep"):
            # 排在睡着时段里的事件直接丢：挪时间会跟内容对不上
            log("[生活] 这条排在睡着的时段，丢掉：%s" % e["what"][:20])
            continue
        if not add_event(e["at"], e["what"], e["place"], e["follow"],
                               e["done"], extra={"calm": bool(e.get("calm"))}):
            log("[生活] 这件没挂上去（日程还没排好）：%s" % e["what"][:20])
    # 今天没办完的（follow）不写进"欠着"：欠账是**跨天**才滚的，
    # 明天重排作息卡时那张卡自己会把它转过去。
    log("[生活] 今天排了 %d 件事：%s"
        % (len(evs), "；".join("%s %s" % (e["at"], e["what"]) for e in evs)))
    try:                                  # 排完就把「到点更新情绪」的钩子挂上
        schedule_event_hooks()
    except Exception as e:                # noqa: BLE001
        log("[事件] 挂钩子失败: %s" % e)
    return evs


def life_event_line(idx):
    """报备只说一件：按 life_events_passed() 的序号取一件事，配成一句话。

    没这一条就返回空——宁可这轮不报备，也别把整块日子倒出去。
    """
    evs = life_events_passed()
    try:
        i = int(idx)
    except Exception:                                  # noqa: BLE001
        return ""
    if not (0 < i <= len(evs)):
        return ""
    e = evs[i - 1]
    # at 不进 prompt：LLM 会把「07:00」说成「七点整」，她说话不该掐表
    place = str(e.get("place") or "").strip()
    return "%s%s" % (e.get("what"),
                     ("（%s）" % place) if place else "")


def life_block(numbered=False):
    """给提示词用：今天已经发生的事、还欠着的事。

    **只给她已经发生过的**：未来只留一句"后面还有安排"，不写细节，
    否则她凌晨一点会说"刚收拾好，正打算去街角面包店"。

    numbered=True 时把每件已发生的事编号——报备要挑其中一件说，
    挑完再用 life_event_line() 只把那一条摆出来。
    """
    evs = today_events()
    if not evs:
        return ""

    def _fmt(e):
        # at 是内部时间标记，不进 prompt —— LLM 看到「07:00」会自己说成「七点整」，
        # 但她说话不该掐表（见 运行状态.ago_text）。只给内容 + 地点。
        place = str(e.get("place") or "").strip()
        return "%s%s" % (e.get("what"),
                         ("（%s）" % place) if place else "")

    passed = life_events_passed()
    ahead = [e for e in evs if e not in passed]
    lines = []
    # 你现在正在干嘛：这一大段里已经发生的那件事比大段标题准——
    # 情绪把安排临时改了的时候（比如闷得跑出去），以这条为准
    cur = current_activity() or {}
    now_hm = time.strftime("%H:%M")
    cur_evs = [e for e in (cur.get("events") or [])
               if isinstance(e, dict) and _时刻(e.get("at")) <= now_hm]
    if cur_evs:
        _e = cur_evs[-1]
        lines.append("你现在：%s%s" % (
            _fmt(_e),
            "（这一段的安排临时改了：心里堵得慌，你半路扔下手里的活跑出去了）"
            if _e.get("out") else ""))
    if passed:
        if numbered:
            lines.append("今天已经发生的（说这些是真的发生过）：\n" +
                         "\n".join("%d. %s" % (n, _fmt(e))
                                   for n, e in enumerate(passed, 1)))
        else:
            lines.append("今天已经发生的（说这些是真的发生过）：" +
                         "；".join(_fmt(e) for e in passed))
    if ahead:
        # 细节一个字都不给：what 里带「西市布摊/集市摊子」这种场景词，
        # 塞进提示词她会顺手编成「刚在集市上碰到个卖切糕的」（2026-12-06 07:58 真发生过）。
        # 报备只从已发生里挑（life_event_line），后面的用不着细节。
        lines.append("今天后面还有 %d 项安排（**还没发生**，别当成现在、别提前演、"
                     "也别掐表报时间，更别说成已经做过/刚碰到）" % len(ahead))
    _calm = [e for e in passed if is_calm(e)][-3:]
    if _calm:
        lines.append("你惯用的解闷法子（闷上来就干这些，不用另找）：" +
                     "；".join(_fmt(e) for e in _calm))
    try:
            carry = get_carry()
    except Exception:                                  # noqa: BLE001
        carry = []
    if carry:
        lines.append("昨天欠着的：" + "；".join(
            "%s（%s）" % (c.get("what"), c.get("follow")) for c in carry))
    if not lines:
        return ""
    return ("\n\n【你今天的日子】这些是你自己过的，不是任务清单；"
            "只有标着「已经发生」的才发生过，别把后面的事说成正在做/刚做完：\n"
            + "\n".join(lines))





def warm_up():
    """启动后先在后台把今天的作息排出来，别等第一条消息才现问模型。"""
    try:
        time.sleep(3)
        blocks = None
        # 启动时其他插件（情绪引擎）可能还没加载完，_plan_prompt 会抛「扩展 情绪引擎 不在线」；
        # 2026-12-24 00:21 重启就因此预热失败、作息空了一整夜。等几秒重试。
        for 试 in range(1, 16):
            try:
                blocks = today_blocks()
                break
            except Exception as e:          # noqa: BLE001
                _信息 = str(e)
                if ("不在线" in _信息 or "未就绪" in _信息) and 试 < 15:
                    time.sleep(4)
                    continue
                raise
        if blocks:
            log("[日程] 启动预热完成，今天共 %d 段" % len(blocks))
            try:
                settle_pending()              # 停机期间做完没结算的，补一次（就几件）
                schedule_event_hooks()        # 剩下的挂到点钩子
            except Exception as e:            # noqa: BLE001
                log("[事件] 挂钩子失败: %s" % e)
        else:
            log("[日程] 启动预热：今天的作息没排出来")
    except Exception as e:                 # noqa: BLE001
        log("[日程] 启动预热失败: %s" % e)

def _coalesce(blocks, limit=9):
    """合并相邻同类时段，最多保留 limit 段。

    仅合并忙闲一致、均非睡眠、均非用餐的相邻段，合并后时长不得超过 MAX_BLOCK_MIN。
    睡眠、忙碌与空闲的边界始终保留，阶段判断与着装依赖该边界；
    用餐段独立保留，避免饭点落点丢失。
    """
    items = [dict(b) for b in (blocks or []) if isinstance(b, dict)]
    while len(items) > limit:
        best = None
        for i in range(len(items) - 1):
            a, b = items[i], items[i + 1]
            if bool(a.get("sleep")) or bool(b.get("sleep")):
                continue
            if bool(a.get("busy")) != bool(b.get("busy")):
                continue
            if MEAL_RE.search(str(a.get("title") or "")) or \
                    MEAL_RE.search(str(b.get("title") or "")):
                continue                       # 用餐段不合并
            span = _hm_minutes(a.get("end"), 0) - _hm_minutes(a.get("start"), 0)
            if (_hm_minutes(b.get("end"), 0) - _hm_minutes(a.get("start"), 0)
                    > MAX_BLOCK_MIN):
                continue                       # 合并后超出单段上限，跳过
            if best is None or span < best[0]:
                best = (span, i)
        if best is None:
            break                       # 没有能并的了，就这样
        i = best[1]
        a, b = items[i], items[i + 1]
        merged = dict(a)
        merged["end"] = b.get("end")
        merged["title"] = str(a.get("title") or "")   # 合并后标题只留大类，不拼接
        merged["events"] = list(a.get("events") or []) + list(b.get("events") or [])
        merged["sleep"] = bool(a.get("sleep"))
        merged["busy"] = bool(a.get("busy"))
        items[i:i + 2] = [merged]
    return items


def _block_at(state, at):
    """at（HH:MM）落在哪一段：按时间找；落在空档里就跟着前一段走。"""
    blocks = state.get("blocks") or []
    if not blocks:
        return None
    cur = _hm_minutes(at, 0)
    for b in blocks:
        s0 = _hm_minutes(b.get("start"), 0)
        e0 = _hm_minutes(b.get("end"), 0)
        if s0 <= cur < e0:
            return b
    return blocks[-1]


def add_event(at, what, place="", follow="", done=False, extra=None):
    """记一件具体的小事：挂到它所在的那一段下面（日程是大类，事件是这一类里的小事）。"""
    state = load_schedule_state()
    if not state.get("blocks"):
        return False
    b = _block_at(state, at)
    if b is None:
        return False
    ev = {"at": str(at or ""), "what": str(what or ""),
          "place": str(place or ""), "follow": str(follow or ""),
          "done": bool(done)}
    if isinstance(extra, dict):
        ev.update(extra)
    evs = b.get("events") if isinstance(b.get("events"), list) else []
    evs.append(ev)
    evs.sort(key=lambda e: _时刻(e.get("at")))
    b["events"] = evs
    save_schedule_state(state)
    return True


# 什么叫「解闷的事」：日程里本来就有不少休闲的事，它们本身就是解法。
# 情绪上来的时候，先用手边这些，不必非得再插一条新的。
CALM_WORDS = ("看书", "翻书", "翻着", "翻阅", "翻", "读书", "读那", "闲逛", "逛街", "逛",
              "发呆", "晒太阳", "听曲", "听人", "喝酒", "喝汤", "喝茶", "泡", "散步",
              "溜达", "喂猫", "摆弄", "睡懒觉", "啃", "吃", "写", "缝", "修", "画",
              "哼", "逗", "靠在", "躺", "坐", "煮", "熬")


def is_calm(e):
    """这件事算不算解闷的法子（书、酒、闲逛、发呆这些都算）。"""
    if not isinstance(e, dict):
        return False
    if isinstance(e.get("calm"), bool):
        return e["calm"]
    t = str(e.get("what") or "") + " " + str(e.get("place") or "")
    return any(w in t for w in CALM_WORDS)


def calm_events(passed_only=True):
    """今天能拿来解闷的那些事（默认只要已经发生的）。"""
    rows = life_events_passed() if passed_only else today_events()
    return [e for e in rows if is_calm(e)]


# 事件反过来也会动情绪：笑了一场就高兴，跑了一整天就累，跟人拌两句嘴心里就堵。
def _settle_rows(rows):
    """把这几件事结算成情绪：一条只算一次，问模型要情绪变化。

    日程是规划，事件是细节——事件发生了不能白发生：她笑过、累过、被呛过，
    心里该留下痕迹。以前事件只用来叙事、情绪只靠聊天涨，两边互不相干。
    """
    todo = [e for e in (rows or []) if isinstance(e, dict) and not e.get("settled")]
    if not todo:
        return 0
    judged = {}
    try:                       # 一次问清这几件事各自让她心里怎么动
        from core.framework.model_judge import _query
        listing = "\n".join("%d. %s（%s）%s" % (
            i + 1, str(e.get("what") or "")[:60], str(e.get("place") or ""),
            "（消遣）" if is_calm(e) else "") for i, e in enumerate(todo))
        # 模板两个 %s：「你是谁」+「刚发生的事」。以前只传 listing，
        # 第一个 %s 永远空着 → TypeError: not enough arguments for format string。
        try:
            from core.framework.runtime_state import persona_name
            谁 = persona_name() or "她"
        except Exception:                         # noqa: BLE001
            谁 = "她"
        data = _query(
            "你是 %s（嘴硬心软的旅行魔女）。刚刚发生了下面这几件事，"
            "看每一件各自让你心里哪根柱子动一点、动多少（0~10，别夸张）：\n%s\n"
            "柱子只有这几根：好奇 开心 累 闷 吃醋。消遣类的事（看书、闲逛、喝酒、发呆）"
            "会让闷下去、开心起来——给负数也算数。没事发生的那件就别给。"
            % (谁, listing),
            '{"events": [{"i": 序号, "feel": {"开心": 6}, "why": "两三个字"}]}',
            max_tokens=300)
        for x in (data or {}).get("events") or []:
            if not isinstance(x, dict):
                continue
            try:
                judged[int(x.get("i")) - 1] = x
            except (TypeError, ValueError):
                continue
    except Exception as e:                            # noqa: BLE001
        log("[事件] 判断情绪失败: %s" % e)

    from core.framework.extension_api import 模块 as _扩展模块_1454
    _feel = getattr(_扩展模块_1454('情绪引擎'), 'feel')
    # 起因：这一轮之前他刚说的那句话（存进事件里，回头能追"为什么那天她闷"）
    cause = ""
    try:
        from core.framework.runtime_state import GLOBAL as _G
        cause = str(_G.get("last_user_line") or "")[:40]
    except Exception:                                 # noqa: BLE001
        pass
    n = 0
    for i, e in enumerate(todo):
        if cause and not e.get("cause"):
            e["cause"] = cause
        res = judged.get(i) or {}
        deltas = res.get("feel") if isinstance(res.get("feel"), dict) else {}
        for k, v in (deltas or {}).items():
            try:
                _feel(k, max(-10.0, min(10.0, float(v))),
                      "今天：%s" % str(e.get("what") or "")[:16])
            except (TypeError, ValueError):
                continue
        e["settled"] = True
        n += 1
    if n:
        log("[事件] 结算 %d 件，情绪跟着动了" % n)
    return n


_EVENT_TIMERS = []
_HOOK_LOCK = threading.RLock()


def _seconds_until(hm):
    """离今天这个钟点还有多少秒（已经过了就返回 0）。"""
    try:
        h, m = str(hm).split(":")
        target = int(h) * 3600 + int(m) * 60
    except Exception:                                 # noqa: BLE001
        return 0.0
    now = time.localtime()
    now_s = now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec
    return 0.0 if target <= now_s else float(target - now_s)


def schedule_event_hooks():
    """给今天还没到点的事各挂一个一次性钩子：到点叫醒一次，不用循环盯着。

    事件是事先排好的，几点发生是定死的——到那一刻触发一次就够了。
    服务重启、日程重排之后重挂一遍（旧的先撤掉，免得同一件事算两次）。
    """
    with _HOOK_LOCK:
        for t in list(_EVENT_TIMERS):
            try:
                t.cancel()
            except Exception:                         # noqa: BLE001
                pass
        _EVENT_TIMERS.clear()
        st = load_schedule_state()
        n = 0
        for b in (st.get("blocks") or []):
            for e in (b.get("events") or []):
                if not isinstance(e, dict) or e.get("settled") or e.get("done"):
                    continue
                at = _时刻(e.get("at"))
                delay = _seconds_until(at)
                if delay <= 0:
                    continue
                t = threading.Timer(delay, _settle_by_at, args=(at,))
                t.daemon = True
                t.start()
                _EVENT_TIMERS.append(t)
                n += 1
        if n:
            log("[事件] 挂上 %d 个到点钩子" % n)
        return n


def settle_pending():
    """补漏：今天已经标成做完、但还没结算情绪的，一次算清。

    只有服务停过（或者刚开机）才会有这种账，一天也就几件，不用设什么时间窗。
    """
    st = load_schedule_state()
    rows = []
    for b in (st.get("blocks") or []):
        for e in (b.get("events") or []):
            if isinstance(e, dict) and e.get("done") and not e.get("settled"):
                rows.append(e)
    n = _settle_rows(rows)
    if n:
        save_schedule_state(st)
    return n


def live_event(reason="心里堵得慌"):
    """临时加一件「这会儿正在做的事」。

    它就是一条普通事件，跟日程里排的那些没有区别——不同只在于：
    日程排的事件是**事先定好**的，这条是**情绪上来说做就做**的。
    加完记进这一段，当场结算一次情绪（跟别的事件一条账）。
    返回这一条；冷却中、或者这会儿正忙正睡，返回 None。
    """
    from core.framework.runtime_state import GLOBAL as _G
    last = float(_G.get("last_live_event") or 0.0)
    if last and (time.time() - last) < 90 * 60:      # 一个半钟头内别反复加
        return None
    at = time.strftime("%H:%M")
    cur = current_activity() or {}
    if not cur or cur.get("sleep") or cur.get("busy"):
        return None
    # 这一段本来就有消遣的事（看书、闲逛、发呆）——那就是现成的，不必再加一条
    cur_calm = [e for e in (cur.get("events") or [])
                if isinstance(e, dict) and is_calm(e)]
    if cur_calm:
        e = cur_calm[-1]
        _G["last_live_event"] = time.time()
        try:
            from core.framework.runtime_state import _global_save
            _global_save()
        except Exception:                             # noqa: BLE001
            pass
        log("[生活] %s → 这一段本来就有消遣的事（%s），就用它"
            % (reason, str(e.get("what") or "")[:24]))
        return {"at": e.get("at"), "what": e.get("what"),
                "place": e.get("place"), "used": True}
    place0 = current_place() or str(cur.get("title") or "")
    what = place = ""
    try:
        from core.framework.model_judge import _query
        data = _query(
            "你是 %s，一个在外旅行的魔女。现在是 %s，你%s，人在「%s」。\n"
            "手里那件事做不下去了，就随手换了一件当下想做的：去哪、干了什么、"
            "回来时心里松快些没有。一句话，别写成清单。" % (persona_name(), at, reason, place0),
            '{"what": "这会儿具体做了什么、看见什么", '
            '"place": "在哪（写清具体地点）"}',
            max_tokens=200)
        what = str((data or {}).get("what") or "").strip()
        place = str((data or {}).get("place") or "").strip()
    except Exception as e:                            # noqa: BLE001
        log("[生活] 写这一件失败: %s" % e)
    if not what:
        what = "坐不住了，把手里的东西一放，随手干点别的，过了好一阵才回来"
    if not place:
        place = place0
    if not add_event(at, what, place, "", False, extra={"calm": True}):
        return None
    _G["last_live_event"] = time.time()
    try:
        from core.framework.runtime_state import _global_save
        _global_save()
    except Exception:                                 # noqa: BLE001
        pass
    log("[生活] %s → 临时加了一件：%s（%s）" % (reason, what[:30], place))
    try:                                  # 刚发生的这一件立刻结算
        st = load_schedule_state()
        row = None
        for b in (st.get("blocks") or []):
            for e in (b.get("events") or []):
                if isinstance(e, dict) and e.get("what") == what and not e.get("settled"):
                    row = e
        if row:
            _settle_rows([row])
            save_schedule_state(st)
    except Exception as e:                # noqa: BLE001
        log("[生活] 立刻结算失败: %s" % e)
    return {"at": at, "what": what, "place": place}


def _时刻(at):
    """把 at 统一成 'HH:MM'（兼容被 YAML 读成分钟数的整数）。"""
    return _归一时刻(at, str(at or "").strip())


def all_events():
    """今天所有具体的小事（带上它属于哪一段）。"""
    out = []
    for b in load_schedule_state().get("blocks") or []:
        for e in (b.get("events") or []):
            if not isinstance(e, dict):
                continue
            item = dict(e)
            item["at"] = _时刻(e.get("at"))        # 统一成 HH:MM，下面的比较才对
            item["block"] = str(b.get("title") or "")
            out.append(item)
    out.sort(key=lambda e: e.get("at") or "99:99")
    return out


def get_carry():
    """昨天没办完、今天还欠着的事。"""
    items = load_schedule_state().get("carry")
    return [c for c in (items or []) if isinstance(c, dict)]


def set_carry(items):
    state = load_schedule_state()
    state["carry"] = [c for c in (items or []) if isinstance(c, dict)]
    save_schedule_state(state)


def yesterday_digest():
    """昨天都干过什么（只留一句话），用来提醒今天别再演一遍。"""
    items = load_schedule_state().get("昨天")
    return [str(x) for x in (items or []) if str(x).strip()]


def set_yesterday_digest(items):
    state = load_schedule_state()
    state["昨天"] = [str(x) for x in (items or []) if str(x).strip()]
    save_schedule_state(state)


def current_activity(ts=None):
    blocks = today_blocks()
    now = time.localtime(ts or time.time())
    if not blocks:
        # 作息卡空着（排程失败/跨天重排中）时不能当成全天 free——
        # 2026-12-24 00:00 模型连排 4 次失败，半夜 00:17 还在回私聊。
        # 至少守住底线：23:00~07:00 按睡着算；白天仍返回 None（不硬编活动）。
        if now.tm_hour >= 23 or now.tm_hour < 7:
            return {"title": "睡觉", "sleep": True, "busy": False,
                    "start": "23:00", "end": "07:00", "outfit": "睡裙"}
        return None
    cur = now.tm_hour * 60 + now.tm_min
    for block in blocks:
        start = _hm_minutes(block.get("start"), 0)
        end = _hm_minutes(block.get("end"), 0)
        inside = (start <= cur < end) if start <= end else (cur >= start or cur < end)
        if inside:
            return block
    return None


# 在屋里还是在外头：先认事件 place，再认规划标题
# 先认屋里，再认外头（屋里的词都是明确名词，不会误伤户外）
INDOOR_WORDS = ("旅店", "房间", "房里", "屋里", "客栈", "家里", "床上", "桌前",
                "饭堂", "书房", "浴室", "被窝", "店内", "铺子里", "楼上", "屋顶下",
                "睡觉", "睡了", "睡着")
OUT_WORDS = ("集市", "市集", "街", "摊", "城外", "路上", "小路", "赶路", "途中",
             "酒馆", "公会", "郊外", "村口", "港口", "森林", "溪谷", "镇上", "广场",
             "码头", "山道", "桥", "田", "塔", "门口", "屋外", "院子", "出门", "外出")


def current_place():
    """她此刻具体在哪：取最近一件已经发生的事件的 place。

    日程是两层：大段（规划）只说到「出门办事」，具体在哪条街、哪间屋，
    细节在事件里。所以判断"屋里还是外头"先看事件的 place，别拿大段标题凑。
    """
    now_hm = time.strftime("%H:%M")
    cur = current_activity() or {}
    # 只认「当前这一大段里」已经发生的那件事：16:20 的夜市摊不能代表
    # 23:30 的位置——她早就回旅店了。
    rows = [e for e in (cur.get("events") or []) if isinstance(e, dict)]
    passed = [e for e in rows
              if str(e.get("at") or "99:99") <= now_hm and str(e.get("place") or "").strip()]
    if passed:
        return " ".join(str(passed[-1].get("place") or "").split())
    return ""


def in_house(block=None):
    """她这会儿是不是在屋里（True/False；说不准返回 None）。

    先看细节（最近那件事的 place），再退回规划（这段的标题）。
    「出去一趟」只有待在屋里才成立：人本来就在集市上，谈不上再出门。
    """
    place = current_place()
    if place:
        if any(w in place for w in INDOOR_WORDS):
            return True
        if any(w in place for w in OUT_WORDS):
            return False
    b = block if isinstance(block, dict) else (current_activity() or {})
    title = str(b.get("title") or "")
    if any(w in title for w in INDOOR_WORDS):
        return True
    if any(w in title for w in OUT_WORDS):
        return False
    return None


def wind_down_now(ts=None):
    """此刻是不是「睡前收尾」那一段：她还没睡，但下一段就要睡了。

    收尾段（洗漱、收拾、钻被窝）既不算忙，也不等于闲着能开电脑玩儿，
    所以单拎出来：能回话，但不该主动去冲浪、发说说、改签名。
    """
    blocks = today_blocks()
    if not blocks:
        return False
    now = time.localtime(ts or time.time())
    cur = now.tm_hour * 60 + now.tm_min
    for i, b in enumerate(blocks):
        start = _hm_minutes(b.get("start"), 0)
        end = _hm_minutes(b.get("end"), 0)
        inside = (start <= cur < end) if start <= end else (cur >= start or cur < end)
        if not inside:
            continue
        if b.get("sleep"):
            return False
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if not (nxt and nxt.get("sleep")):
            return False
        # 只有贴着睡觉的那一小段才算收尾：一段五小时的闲逛后面接睡觉不算，
        # 不然整个傍晚都会被当成"准备睡"，群里一句都不回
        return (end - cur) <= 60
    return False


def schedule_text(force_new=False):
    """当天日程：时间段与当前所处时段。

    只输出日程本身。挂在时段上的事件属于另一层，不在这里列出。
    """
    blocks = today_blocks(force_new=force_new)
    if not blocks:
        return ""
    lines = ["%s-%s %s" % (b.get("start"), b.get("end"), b.get("title"))
             for b in blocks]
    act = current_activity()
    out = "今天的日程：\n" + "\n".join(lines)
    if act:
        out += "\n现在在做：%s" % act.get("title")
    return out


def schedule_prompt():
    blocks = today_blocks()
    if not blocks:
        return ""
    now = time.localtime()
    cur = now.tm_hour * 60 + now.tm_min
    act, nxt = None, None
    for i, block in enumerate(blocks):
        start = _hm_minutes(block.get("start"), 0)
        end = _hm_minutes(block.get("end"), 0)
        inside = (start <= cur < end) if start <= end else (cur >= start or cur < end)
        if inside:
            act = block
            if i + 1 < len(blocks):
                nxt = blocks[i + 1]
            break
    wake = _wake_time(blocks)
    bed = _bed_time(blocks)
    if _hm_minutes(bed, 0) and _hm_minutes(bed, 0) < _hm_minutes(wake, 0):
        bedtime = "今晚要熬到 %s 才睡" % bed
    else:
        bedtime = "%s 左右睡" % bed
    text = ("\n\n【你今天的安排】是你自己的事，不是等对方的消息。"
            "今天 %s 起、%s。聊天时随口带过就行，别每次都复述自己在做什么。"
            % (wake, bedtime))
    if act:
        text += "\n现在这个点，你正在「%s」。" % act.get("title")
        if act.get("busy"):
            text += "手头有正事，语气可以敷衍一点、话更短，但别不回。"
        if nxt:
            text += "接下来是 %s 的「%s」。" % (nxt.get("start"), nxt.get("title"))
    return text

REM_LOCK = threading.Lock()


def load_reminders():
    try:
        data = load_schedule_state().get("提醒")
        return [r for r in (data or []) if isinstance(r, dict) and r.get("when")]
    except Exception as e:
        log("读取作息卡里的提醒失败: %s" % e)
        return []

REMINDERS = load_reminders()

def save_reminders():
    """落盘：一条不丢（提醒是她答应过人的事）。"""
    try:
        with REM_LOCK:
            keep = sorted([r for r in REMINDERS],
                          key=lambda r: r.get("when", 0))
        state = load_schedule_state()
        state["提醒"] = keep
        save_schedule_state(state)
    except Exception as e:
        log("写入 提醒.yaml 失败: %s" % e)

def add_reminder(uid, when_ts, text):
    with REM_LOCK:
        rid = int(time.time() * 1000) % 100000000
        REMINDERS.append({"id": rid, "uid": str(uid), "when": float(when_ts),
                          "text": str(text), "sent": False})
    save_reminders()
    return rid

def parse_when(arg):
    """解析「18:30」「10-30 09:00」「2026-10-30 09:00」「+30m」「2h」。"""
    arg = (arg or "").strip()
    m = re.match(r"^\+?(\d+)\s*(m|min|分钟|h|hour|小时)\s*(?:后|之后|以后)?\s*(.*)$", arg)
    if m:
        seconds = int(m.group(1)) * (3600 if m.group(2) in ("h", "hour", "小时") else 60)
        return time.time() + seconds, m.group(3).strip()
    now = time.localtime()
    for fmt, feed in (("%Y-%m-%d %H:%M", None), ("%m-%d %H:%M", now.tm_year), ("%H:%M", None)):
        try:
            if feed:
                ts = time.mktime(time.strptime("%d-%s" % (feed, arg[:11]), "%Y-%m-%d %H:%M"))
                rest = arg[11:].strip()
            else:
                ts = time.mktime(time.strptime(arg[:len(time.strftime(fmt))], fmt))
                rest = arg[len(time.strftime(fmt)):].strip()
        except Exception:
            continue
        if fmt == "%H:%M":
            lt = time.localtime(ts)
            ts = time.mktime((now.tm_year, now.tm_mon, now.tm_mday,
                              lt.tm_hour, lt.tm_min, 0, 0, 0, -1))
            if ts <= time.time():
                ts += 86400
        return ts, rest
    return 0, arg



# ================================================================
# 能力自注册 —— 把日程能力登记进框架的「能力表」，对话大脑按名取，
# 不再 import 本模块（彻底解耦，日程可插拔/拆仓）。取不到时对话大脑降级。
# ================================================================

def _注册能力():
    try:
        from core.framework.capability import 注册能力
        注册能力("生活.pending_add", pending_add)
        注册能力("生活.pledge_check", pledge_check)
        注册能力("生活.pledge_scan", pledge_scan)
        注册能力("生活.pledge_done", pledge_done)
        注册能力("生活.pledge_block", pledge_block)
        注册能力("生活.sleep_note", sleep_note)
        注册能力("生活.life_bundle", life_bundle)
        注册能力("生活.pressure_check", pressure_check)
        # 权重常量（压力计算用）
        注册能力("生活.WEIGHT_AT", WEIGHT_AT)
        注册能力("生活.WEIGHT_QUOTE", WEIGHT_QUOTE)
        注册能力("生活.WEIGHT_PRIVATE", WEIGHT_PRIVATE)
        注册能力("生活.WEIGHT_BUSY", WEIGHT_BUSY)
        # 作息与发生的事（原 日程管理，日程即生活）
        注册能力("生活.life_block", life_block)
        注册能力("生活.warm_up", warm_up)
        注册能力("生活.current_activity", current_activity)
        注册能力("生活.schedule_text", schedule_text)
        注册能力("生活.schedule_prompt", schedule_prompt)
        注册能力("生活.add_reminder", add_reminder)
        注册能力("生活.parse_when", parse_when)
        注册能力("生活.load_schedule_state", load_schedule_state)
        注册能力("生活.save_schedule_state", save_schedule_state)
        注册能力("生活.today_events", today_events)
        # UI Schema：插件自己定义 UI，框架只负责加载和显示
        注册能力("生活现场.ui_schema", {
            "段": [
                {
                    "标题": "日程与提醒",
                    "类型": "chips",
                    "数据源": "项",
                    "字段": {"名": "名", "状态": "开"}
                },
                {
                    "标题": "今天的安排",
                    "类型": "text",
                    "数据源": "日程",
                    "字段": {"文本": "安排"}
                },
                {
                    "标题": "生活统计",
                    "类型": "kv",
                    "数据源": "统计",
                    "字段": {
                        "今日事件": "今日事件数",
                        "待办提醒": "待办提醒数",
                        "承诺事项": "承诺事项数",
                        "作息状态": "作息状态"
                    }
                }
            ]
        })
    except Exception:            # noqa: BLE001
        pass


_注册能力()


def _注册服务():
    try:
        from core.framework.service import 注册服务
        注册服务("生活.goal", goal_loop, 线程名="purpose")
        注册服务("生活.warm_up", warm_up, 线程名="schedule")
    except Exception:            # noqa: BLE001
        pass


_注册服务()


def _settle_by_at(at):
    """定时结算。"""
    pass
