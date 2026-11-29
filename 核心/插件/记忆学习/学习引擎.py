"""学习：把聊天、动态、网页里看到的东西攒成样本，定期总结成「经验」，再反过来影响行为。

链路：
  交互 → record() 落一条样本（YAML 缓冲，不设上限，总结完清空）
       → summarize() 每隔一段时间让模型读样本，写 3~6 条经验（学习.yaml）
       → learning_prompt() 把经验拼进系统提示词，下一轮对话就用上

经验只有一层：全部放进 lessons（每条可带 kind，默认 lesson）。
  kind=lesson   → 经验，进提示词（原来的行为，不变）
  kind=question → 她想弄明白的事：**只在面板里露出**，绝不进提示词当规则
  kind=project  → 她自己接的小项目（带失败条件），同样只进面板/自诊
  这样三类共用一张卡、一套去重与人工删改，但只有 lesson 会改她的行为。
  主人 /教 进来的那条，跟她自己从样本里总结的完全同级，
  下一轮总结觉得不成立就可以改写或删掉，不给谁开特批通道。

只存文本，不训练模型；「改进」体现在提示词与行为参数上，可随时人工查看和删改。
"""

import json
import os
import time

from ruamel.yaml import YAML

from 核心.框架.运行状态 import (CFG, _data_path, _find_card, _machine_path, log,
                           yaml_dump, yaml_load)

# 样本和经验是两码事，落在两个地方：
#   样本（学习卡片.yaml）—— 是这台账号的聊天，换号就换一批；
#   经验（学习经验.yaml）—— 是「她这个人」的习惯，跟账号无关，放 数据/ 外层全账号共用。
LEARN_PATH = _data_path("学习卡片.yaml")
LESSON_PATH = _machine_path("学习经验.yaml")


def _read_lessons():
    d = yaml_load(LESSON_PATH, {})
    if isinstance(d, dict):
        return list(d.get("lessons") or [])
    return list(d or []) if isinstance(d, list) else []


def _write_lessons(rows):
    return yaml_dump(LESSON_PATH, {"lessons": list(rows or [])})


def _load_all():
    doc = yaml_load(LEARN_PATH, {}) or {}
    doc = doc if isinstance(doc, dict) else {}
    rows = _read_lessons()
    if rows:                       # 经验在外层，读的时候贴回来，上层代码不用改
        doc["lessons"] = rows
    return doc


def _save_all(doc):
    doc = doc if isinstance(doc, dict) else {}
    if not _write_lessons(doc.get("lessons") or []):
        log("[学习] 写学习经验失败")
    body = {k: v for k, v in doc.items() if k != "lessons"}
    if not yaml_dump(LEARN_PATH, body):
        log("[学习] 写学习卡片失败")


def _migrate_lessons_out():
    """经验是账号通用的：老卡里压在账号目录下的，搬到 数据/学习经验.yaml。"""
    if os.path.exists(LESSON_PATH):
        return
    doc = yaml_load(LEARN_PATH, {}) or {}
    rows = list(doc.get("lessons") or []) if isinstance(doc, dict) else []
    if not rows:
        return
    if _write_lessons(rows):
        doc.pop("lessons", None)
        yaml_dump(LEARN_PATH, doc)
        log("[学习] %d 条经验已搬到 %s（账号通用）"
            % (len(rows), os.path.basename(LESSON_PATH)))


def _migrate_old_cards():
    """老的 学习样本.yaml / 学习经验.yaml 并进 学习卡片.yaml（只做一次）。"""
    old_s = _find_card("学习样本.yaml")
    old_l = _find_card("学习经验.yaml")
    if not old_s and not old_l:
        return
    doc = _load_all()
    try:
        if old_s and os.path.exists(old_s):
            d = yaml_load(old_s, {}) or {}
            if isinstance(d, dict) and d.get("samples"):
                doc.setdefault("samples", [])
                doc["samples"] = list(doc["samples"]) + [x for x in d["samples"]
                                                        if isinstance(x, dict)]
            os.remove(old_s)
        if old_l and os.path.exists(old_l):
            d = yaml_load(old_l, {}) or {}
            if isinstance(d, dict):
                doc.setdefault("lessons", [])
                doc["lessons"] = list(doc["lessons"]) + [x for x in (d.get("lessons") or [])
                                                         if x]
                if d.get("last_summary"):
                    doc["last_summary"] = d["last_summary"]
            os.remove(old_l)
        _save_all(doc)
        log("[学习] 学习样本/学习经验 已并进 学习卡片.yaml")
    except Exception as e:                            # noqa: BLE001
        log("[学习] 合并学习卡片失败: %s" % e)


_migrate_old_cards()
_migrate_lessons_out()

# 样本不设条数上限：边聊边攒，每轮总结后即清空，攒的量本来就有限。
# 边聊边学：心跳跟「总结间隔」绑死，全项目只认 行为规则.yaml 的 learning.interval_minutes
# 这一个旋钮，不再单独设"多久看一眼"。

_YAML = YAML()
_YAML.preserve_quotes = True
_YAML.allow_unicode = True


def _cfg(key, default=None):
    node = CFG.get("learning")
    return node.get(key, default)


def enabled():
    return bool(_cfg("enable", True))


def _interval_seconds():
    """总结间隔（秒）。心跳和总结共用它——一个旋钮管到底。"""
    return max(60.0, float(_cfg("interval_minutes", 30) or 30) * 60)


def _from_self(text):
    """这条样本是不是她自己发的东西：开头是「自己昵称：」或「自己QQ：」就算。

    样本卡只收别人的内容——她自己说的话、发的说说一律不进，免得自己学自己。
    """
    head = str(text or "").split("：", 1)[0].strip()
    if not head:
        return False
    try:
        from 通道.消息通道 import get_self_qq, get_self_nickname   # 延迟导入，避免循环
        me = str(get_self_qq() or "")
        nick = str(get_self_nickname() or "")
    except Exception:                             # noqa: BLE001
        return False
    return bool((me and head == me) or (nick and head == nick))


# ------------------------------------------------------------------ 样本
def record(kind, text, extra=None):
    """记一条样本。kind: chat / feed / web / action / seed。

    统一的排除规则就放在这里：她自己的东西、空内容，一律不进样本卡。
    所以别再在各个采集点各写一遍过滤。
    """
    if not enabled():
        return
    text = str(text or "").strip()
    if not text:
        return
    if str(kind) == "own":            # 「她自己说的话」这一类，永远不收
        return
    if "：" in text and not text.split("：", 1)[1].strip():   # 只有名字没有内容
        return
    if _from_self(text):
        log("[学习] 样本是她自己的，跳过：%s" % text)
        return
    item = {"ts": round(time.time(), 3), "kind": str(kind), "text": text}
    if extra:
        item["extra"] = str(extra)
    try:
        items = load_samples()
        items.append(item)
        _save_samples(items)
    except Exception as e:                        # noqa: BLE001
        log("[学习] 写样本失败: %s" % e)


def _save_samples(items):
    """只改样本这一段，经验和账目原样留着（同一张卡，别互相覆盖）。"""
    doc = _load_all()
    doc["samples"] = list(items)
    _save_all(doc)


def load_samples(limit=None):
    doc = _load_all()
    items = doc.get("samples") if isinstance(doc, dict) else None
    items = [x for x in (items or []) if isinstance(x, dict)]
    return items[-limit:] if limit else items


def record_expectation(text, extra=None):
    """记一条「她该学成的样子」的样本（示范句，不是别人说的）。返回是否记下。"""
    text = str(text or "").strip()
    if not text:
        return False
    record("seed", text, extra)
    return True


# ------------------------------------------------------------------ 经验
# 只有一层：你教的和她自己总结的都放进 lessons，同级。
# 谁的话都是「经验」，留不留由下一轮总结判断，不给特批通道。


# 一条经验的字段：
#   text  现在的说法            seen 被后续样本印证过几次（学习是靠印证累积的）
#   conf  置信度 0~1            born 什么时候学到的 / last 上次被印证或修正
#   was   上一版是怎么说的      note 这次为什么改（错在哪）
#   kind  lesson/question/project
# 经验不是"每轮重贴一遍的清单"，是**会变强、会被修正、会留下旧账**的信念。

FIELDS = ("text", "kind", "seen", "conf", "born", "last", "was", "note")


def _entries(doc=None):
    """把 lessons 里的条目统一成 dict，兼容老的纯字符串。"""
    doc = doc if isinstance(doc, dict) else _load_all()
    raw = doc.get("lessons") if isinstance(doc, dict) else None
    out = []
    for x in (raw or []):
        if isinstance(x, dict):
            text = str(x.get("text") or "").strip()
        else:
            text = str(x or "").strip()
            x = {}
        if not text:
            continue
        e = {"text": text, "kind": str(x.get("kind") or "lesson"),
             "seen": int(x.get("seen") or 0),
             "conf": float(x.get("conf", 0.5) if x.get("conf") is not None else 0.5),
             "born": str(x.get("born") or ""), "last": str(x.get("last") or ""),
             "was": str(x.get("was") or ""), "note": str(x.get("note") or "")}
        out.append(e)
    return out


def load_lessons(kind="lesson"):
    """进提示词的经验：只取还没被推翻的（conf>0），反复印证过的排前面。"""
    rows = [r for r in _entries() if r["conf"] > 0]
    if kind is None:
        return [r["text"] for r in rows]
    rows = [r for r in rows if r["kind"] == kind]
    rows.sort(key=lambda r: (r["seen"], r["conf"]), reverse=True)
    return [r["text"] for r in rows]


def load_by_kind(kind):
    """按 kind 取结构化条目（面板/自诊用）。"""
    return [r for r in _entries() if r["kind"] == str(kind)]


def open_questions(limit=1):
    """她还没弄明白的事（kind=question），取最近一条。"""
    rows = load_by_kind("question")
    return rows[-1]["text"] if rows else ""


def open_project():
    """她手上正在做的小项目（kind=project），取最近一条。"""
    rows = load_by_kind("project")
    return rows[-1]["text"] if rows else ""


def _dup(a, b, th=0.6):
    """两条经验说的是不是同一件事：互相包含，或者字面高度重合（改了几个字也算）。"""
    a = "".join(str(a).split())
    b = "".join(str(b).split())
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    ga = {a[i:i + 2] for i in range(len(a) - 1)} or {a}
    gb = {b[i:i + 2] for i in range(len(b) - 1)} or {b}
    return 2.0 * len(ga & gb) / (len(ga) + len(gb)) >= th


def add_lesson(text, limit=0, kind="lesson"):
    """加一条：lesson=经验（进提示词）/ question=想问的事 / project=小项目。

    三类存在同一张卡里，各自去重；返回 (该类条数, 是否重复)。
    """
    text = str(text or "").strip(" :：，,")
    if not text:
        return 0, False
    kind = str(kind or "lesson").strip().lower()
    doc = _load_all()
    lessons = list(doc.get("lessons") or [])
    same = [e for e in _entries(doc) if e["kind"] == kind]
    if any(_dup(text, e["text"], th=0.7) for e in same):
        return len(same), True
    lessons.append({"text": text, "kind": kind, "seen": 0, "conf": 0.5,
                    "born": time.strftime("%Y-%m-%d %H:%M")})
    # limit 默认 0 = 不裁剪：经验条数没有上限（跟记忆一样，只靠印证与推翻自然筛选）
    doc["lessons"] = lessons[-limit:] if limit and limit > 0 else lessons
    _save(doc)
    return len(same) + 1, False


def drop_lesson(idx, kind="lesson"):
    """删第 idx 条（1 起、按 kind 过滤后的序号）返回被删内容或 None。

    注意：卡里三类混存，而给用户看的是过滤后的清单，
    所以序号必须按同一套过滤来数，否则 /忘教 2 会删掉别的 kind 的条目。
    """
    doc = _load_all()
    raw = list(doc.get("lessons") or [])
    pos = [i for i, x in enumerate(raw)
           if (str(x.get("kind") or "lesson") if isinstance(x, dict) else "lesson") == kind]
    if not 1 <= idx <= len(pos):
        return None
    item = raw.pop(pos[idx - 1])
    doc["lessons"] = raw
    _save(doc)
    return str(item.get("text")) if isinstance(item, dict) else str(item)


def _save(doc):
    """写整张学习卡片（经验、样本、账目都在里面）。"""
    _save_all(doc)


def _load_state():
    """记账只用学习卡里的一个字段：上次总结时间。往轮经验不再留档。"""
    return {"last_summary": _load_all().get("last_summary") or 0}


def _save_state(state):
    """把「上次总结时间」写回学习卡（跟 lessons 同一个文件）。"""
    doc = _load_all()
    doc["last_summary"] = state.get("last_summary") or 0
    _save(doc)


def _coalesce_lessons(allrows, th=0.5):
    """把"几乎同一句话"的经验去重：留被印证多、置信高的那条。

    只处理字面高度重合的（同义改写相似度常落在 0.5 上下），语义层面的合并由模型用 merge 做。
    """
    live = [r for r in allrows
            if str(r.get("kind") or "lesson") == "lesson"
            and float(r.get("conf") or 0) > 0]
    live.sort(key=lambda r: (int(r.get("seen") or 0), float(r.get("conf") or 0)),
              reverse=True)
    dropped = 0
    for i, a in enumerate(live):
        if i >= len(live):
            break
        for b in list(live[i + 1:]):
            if b not in live:
                continue
            if not _dup(str(a.get("text") or ""), str(b.get("text") or ""), th=th):
                continue
            # 把 b 的印证次数并给 a，然后删 b
            a["seen"] = int(a.get("seen") or 0) + int(b.get("seen") or 0)
            try:
                allrows.pop(allrows.index(b))
            except ValueError:
                pass
            live.remove(b)
            dropped += 1
    return dropped


def _apply_reflection(doc, rows, data):
    """把这一轮反思落到经验上：印证 → 变强；修正 → 换说法并留下旧账；
    归纳 → 几条并一条；推翻 → 不再当经验用，但记进"推翻过"里；新增 → 低置信起步。

    rows 是提示词里那份带编号的清单（顺序必须一致）。
    返回一句句"做了什么"，用来写日志——她学到什么应该看得见。
    """
    doc = doc if isinstance(doc, dict) else {}
    now = time.strftime("%Y-%m-%d %H:%M")
    cap = int(_cfg("max_lessons", 0) or 0)      # 0 = 不限条数
    # 老卡里是纯字符串，统一成 dict，后面才好往上写字段
    allrows = []
    for x in (doc.get("lessons") or []):
        if isinstance(x, dict):
            allrows.append(dict(x))
        elif str(x).strip():
            allrows.append({"text": str(x).strip(), "kind": "lesson",
                            "seen": 0, "conf": 0.5})
    # 编号 → 那条经验本身（不是下标）。这一轮会边判边删，
    # 下标会跟着错位——上一版就是这样把「编号 6」删到了「编号 8」头上。
    obj_map, pos = {}, 0
    for x in allrows:
        kind = str(x.get("kind") or "lesson")
        conf = float(x.get("conf") if x.get("conf") is not None else 0.5)
        if kind == "lesson" and conf > 0:
            pos += 1
            obj_map[pos] = x
    done = []

    def _row(i):
        return obj_map.get(i)

    def _drop_obj(r):
        for k, y in enumerate(allrows):
            if y is r:
                allrows.pop(k)
                return True
        return False

    for i in (data.get("confirm") or []):
        try:
            r = _row(int(i))
        except Exception:                        # noqa: BLE001
            r = None
        if not r:
            continue
        r["seen"] = int(r.get("seen") or 0) + 1
        r["conf"] = round(min(1.0, float(r.get("conf") or 0.5) + 0.1), 2)
        r["last"] = now
        done.append("印证「%s」第 %d 次" % (str(r.get("text")), r["seen"]))

    for item in (data.get("revise") or []):
        if not isinstance(item, dict):
            continue
        try:
            r = _row(int(item.get("idx")))
        except Exception:                        # noqa: BLE001
            r = None
        text = str(item.get("text") or "").strip()
        if not r or not text:
            continue
        old_text = str(r.get("text") or "")
        if _dup(old_text, text, th=0.9):
            continue                             # 没真改
        r["was"] = old_text                 # 留旧账：她得知道自己原来怎么想的
        r["note"] = str(item.get("why") or "")
        r["text"] = text
        r["last"] = now
        r["seen"] = int(r.get("seen") or 0)
        done.append("修正「%s」→「%s」" % (old_text, text))

    for item in (data.get("merge") or []):
        if not isinstance(item, dict):
            continue
        idxs = item.get("idx") or []
        if not isinstance(idxs, (list, tuple)):
            idxs = [idxs]
        text = str(item.get("text") or "").strip()
        srcs = []
        for i in idxs:
            try:
                r = _row(int(i))
            except Exception:                    # noqa: BLE001
                r = None
            if r:
                srcs.append(r)
        if len(srcs) < 2 or not text:
            continue
        conf = max(float(r.get("conf") or 0.5) for r in srcs)
        seen = sum(int(r.get("seen") or 0) for r in srcs)
        # 并完就把原来那几条删掉：话已经并进新的那条了，留着只是重复污染
        for r in srcs:
            _drop_obj(r)
        allrows.append({"text": text, "kind": "lesson", "seen": seen,
                        "conf": round(min(1.0, conf + 0.05), 2), "born": now,
                        "was": "；".join(str(r.get("text") or "") for r in srcs),
                        "note": str(item.get("why") or "")})
        done.append("归纳 %d 条成「%s」" % (len(srcs), text))

    for item in (data.get("drop") or []):
        if not isinstance(item, dict):
            continue
        try:
            r = _row(int(item.get("idx")))
        except Exception:                        # noqa: BLE001
            r = None
        if not r:
            continue
        why = str(item.get("why") or "")
        # 想清楚了是错的，就删掉。留着"曾经想过、现在作废"的条目，只会
        # 在下一次反思里被重新读一遍、再判一次，越滚越脏。
        text_old = str(r.get("text") or "")
        _drop_obj(r)
        log("[学习] 删掉经验「%s」（%s）" % (text_old, why or "被推翻"))
        done.append("删掉「%s」" % text_old)

    for x in (data.get("add") or []):
        text = str(x).strip()
        if not text:
            continue
        if any(_dup(text, str(r.get("text") or ""), th=0.6)
               for r in allrows if float(r.get("conf") or 0) > 0):
            continue                             # 已经有相近的，走 confirm/revise
        allrows.append({"text": text, "kind": "lesson", "seen": 0, "conf": 0.5,
                        "born": now})
        done.append("新学「%s」" % text)

    # 条数不设上限：经验该不该留，由"有没有被印证、有没有被推翻"决定，
    # 不由一个数字决定。真要收，就让反思去 merge/drop，别定时砍。
    live = [r for r in allrows
            if str(r.get("kind") or "lesson") == "lesson"
            and float(r.get("conf") or 0) > 0]
    if cap and len(live) > cap:
        live.sort(key=lambda r: (int(r.get("seen") or 0), float(r.get("conf") or 0)),
                  reverse=True)
        for r in live[cap:]:
            _drop_obj(r)
        done.append("按上限删掉最弱的 %d 条" % (len(live) - cap))

    # 最后再扫一遍：内容几乎一样的，只留被印证多、置信高的那条。
    # 模型这一轮不一定认得出重复（它只挑自己看出来的几条并），
    # 但"同一件事写四五条"会直接把提示词灌成一锅粥，这里按字面兜一次。
    dupes = _coalesce_lessons(allrows)
    if dupes:
        done.append("顺带并掉 %d 条说法重复的" % dupes)

    doc["lessons"] = allrows
    doc.pop("retired", None)          # 老版本留的"推翻过"清单，已经不用了
    if done:
        _save(doc)
    return done


def summarize(force=False):
    """让模型读最近的样本，写成经验。返回新经验条数。"""
    if not enabled():
        return 0
    doc = _load_all()
    state = _load_state()
    last = (state.get("last_summary") or 0.0)
    interval = _interval_seconds()
    if not force and time.time() - last < interval:
        return 0

    samples = load_samples()
    if not force and len(samples) < int(_cfg("min_samples", 2) or 2):
        return 0
    if not samples:
        return 0

    # 样本一律进同一个池子：他给的例子、群里别人的话、网页、她自己的动作，
    # 都只是"发生过的事"。谁也不比谁高一级，最后看的是"哪条经验被印证了"。
    other_lines, seed_lines = [], []
    for item in samples:
        text = str(item.get("text"))
        if item.get("kind") == "seed":
            seed_lines.append("- 例子：%s" % text)       # 只当例子看，不当标准答案
            continue
        tag = {"chat": "聊天", "group": "群聊", "feed": "动态", "web": "网页",
               "action": "动作", "own": "她刚说过的"}.get(item.get("kind"),
                                                         item.get("kind"))
        other_lines.append("[%s] %s" % (tag, text))

    try:
        from 核心.框架.对话大脑 import deepseek_quick
    except Exception:                             # noqa: BLE001
        return 0

    rows = [r for r in _entries(doc)
            if r["kind"] == "lesson" and r["conf"] > 0]
    rows.sort(key=lambda r: (r["seen"], r["conf"]), reverse=True)
    numbered = []
    for i, r in enumerate(rows, 1):
        mark = ("· 印证过 %d 次" % r["seen"]) if r["seen"] else "· 还没被印证过"
        numbered.append("%d. %s %s" % (i, r["text"], mark))
    old_text = ("你现在相信的（编号｜内容｜被印证次数）：\n%s\n"
                % ("\n".join(numbered) or "（还没有）"))
    prompt = (
        "你是伊蕾娜。下面是最近**别人发来的**消息、好友动态和网页内容。\n"
        "这不是写报告，是**学东西**：经验不是每轮重贴一遍的清单，而是——\n"
        "· 被一次次印证的，才越来越可信；\n"
        "· 说错了的要改，而且要记住自己原来错在哪；\n"
        "· 几条零碎的具体观察，可以归纳成一条更狠的规律。\n"
        "**先扫一遍清单：凡是几条其实在说同一件事的，就用 merge 并成一条**"
        "（哪怕这轮样本只印证了其中一条，也要并）——清单越来越长、"
        "同一件事写成四五条，比没有经验更糟。并完再看样本能印证/修正/推翻什么。\n"
        "拿这批样本去核对上面那份清单，逐条判断，只输出你要动的那几条：\n"
        "· confirm：这批样本又一次印证了哪几条（给编号）；\n"
        "· revise：哪条说法不准、该换个更准的说法（给编号 + 新说法 + 一句 why）；\n"
        "· merge：哪几条其实是一回事，可以并成一条更凝练的（给编号数组 + 新说法 + why）；\n"
        "· drop：哪条被这批样本推翻了、证明根本不成立（给编号 + why）——这种会直接删掉；\n"
        "· add：这批样本里冒出来的、清单上没有的新发现；\n"
        "· knowledge：网络梗/黑话/谐音/新词，写成「词=意思」，不要混进经验。\n"
        "上面每一条都一样，没有哪条是别人替你定好的、不许动的：能印证就印证，错了就改。\n"
        "没有要动的就全部留空。范围包括——\n"
        "1. 对方爱聊什么、什么会让他更愿意回、什么话题无聊、什么时候不该说话；\n"
        "2. 你自己该怎么说话：句子多长、一次发几条、标点多密、省略号/波浪号/括号/引号、"
        "空格与换行、是否用 emoji、断句长短、连发几条的习惯、语气词。"
        "观察对方的符号与行文习惯，据此写出一条条经验（模仿或避开），没变化就沿用已有的；\n"
        "3. 带「例子：」的那几条是给你看的例子，看它的句子长短、标点、断句、语气就行；"
        "它不是标准答案，也不比别的样本更有分量——别的样本要是跟它顶着来，以被印证的那个为准；\n"
        "4. **网络梗、黑话、谐音、新词**：看到反复出现又不认识的词、或者有人解释了它什么意思，"
        "就把它写成一条常识，格式「词=意思」，比如「凑企鹅=腾讯的谐音黑称」。"
        "这类不要写进经验，单独放 knowledge 里。\n\n"
        + old_text +                     # 编号清单必须给：不然它没法 confirm/revise/drop
        "\n【别人发来的】\n" + ("\n".join(other_lines[:]) or "（这批没有）") +
        ("\n\n【例子】\n" + "\n".join(seed_lines) if seed_lines else "") +
        "\n\n只输出 JSON："
        '{"confirm": [1, 3], "revise": [{"idx": 2, "text": "更准的说法", "why": "哪里不准"}], '
        '"merge": [{"idx": [4, 5], "text": "并成的新说法", "why": "为什么是一回事"}], '
        '"drop": [{"idx": 6, "why": "被什么推翻"}], '
        '"add": ["新学到的一条"], "knowledge": ["词=意思"]}')

    try:
        # 300 个 token 装不下 revise/merge 的 JSON，会被截断在那里解析失败——
        # 以前就是静默 return 0，样本堆了 200 多条一条经验都没更新。
        raw = deepseek_quick(prompt, max_tokens=2000, temperature=0.6) or ""
    except Exception as e:                        # noqa: BLE001
        log("[学习] 总结失败: %s" % e)
        return 0

    import re
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        log("[学习] 总结输出不是 JSON: %s" % raw[:200])
        return 0
    try:
        data = json.loads(match.group(0))
    except Exception:
        # 解析不了就把原样记下来：以前这里静默 return 0，样本一直堆着没人知道为什么
        try:
            open("/tmp/learn_raw.txt", "w", encoding="utf-8").write(raw)
        except Exception:                     # noqa: BLE001
            pass
        log("[学习] 总结的 JSON 解析失败（原文 %d 字，已存 /tmp/learn_raw.txt）：%s"
            % (len(raw), raw[:120]))
        return 0

    know = []
    for x in (data.get("knowledge") or []):
        x = str(x).strip()
        if 3 <= len(x) <= 60 and ("=" in x or "＝" in x):
            know.append(x)
    if know:
        try:
            from 核心.插件.记忆学习.记忆卡片 import add_permanent_memory
            for x in know:
                add_permanent_memory("self", "【现代常识】" + x)
                # 顺手补进她自己的梗词典：下次再遇到这个词，meme_wiki 直接查得到
                try:
                    from 核心.插件.网络.网络梗库 import learn as _meme_learn
                    word, _, meaning = x.partition("=")
                    if meaning.strip():
                        _meme_learn(word, meaning)
                except Exception as e:            # noqa: BLE001
                    log("[学习] 私梗入库失败: %s" % e)
            log("[学习] 记住 %d 条网络常识：%s" % (len(know), "、".join(know)))
        except Exception as e:                    # noqa: BLE001
            log("[学习] 常识记忆失败: %s" % e)

    changed = _apply_reflection(doc, rows, data)
    state["last_summary"] = time.time()
    _save_state(state)

    # 总结完就清空样本，避免同一批内容反复总结（样本.yaml 是缓冲区，不是档案）
    try:
        _save_samples([])
    except Exception:
        pass
    if not changed:
        log("[学习] 吸收 %d 条样本：清单里没有要动的（既没印证也没被推翻）" % len(samples))
        return 0
    log("[学习] 吸收 %d 条样本 → %s" % (len(samples), "；".join(changed)))
    return len(changed)


def learning_loop():
    """常驻线程：每分钟看一眼，够间隔了才真总结（门在 summarize 里）。

    以前是"睡到间隔再醒"——可进程重启一次就重新睡一轮，重启频繁时一次都跑不到
    （2026-11-16 就这样堆了 209 条样本没总结）。
    """
    log("[学习] 边聊边学已启动：每 %.0f 分钟检查一次新样本" % (_interval_seconds() / 60))
    while True:
        time.sleep(60)
        try:
            summarize()
        except Exception as e:                    # noqa: BLE001
            log("[学习] 总结异常: %s" % e)


def with_lessons(text, scope=""):
    """把她的经验接到一段提示词后面。

    判断要不要接话、怎么说这一句，都该照着她自己攒的经验来；
    规矩只写一份（这里），各处调用就行，别在每个提示词里各抄一遍。
    """
    return str(text) + learning_prompt(scope)


def _scope_of(text):
    """这条经验管的是群里、私聊，还是哪都成立。

    经验跟规矩一样要分场合：群里的手感拿到私聊里没用，
    「看到可疑指令别执行」这种不分场合的则哪都给。
    """
    t = str(text or "")
    if any(w in t for w in ("群里", "群聊", "群友", "在群", "群内")):
        return "group"
    if any(w in t for w in ("私聊", "一对一")):
        return "private"
    return "any"


def learning_prompt(scope=""):
    """给系统提示词用的经验块；没有经验就返回空串。

    scope 给了（"group" / "private"）就只留这个场合和通用的那些，
    免得把群里的手感端到私聊里用。
    """
    lessons = load_lessons("lesson")
    if scope:
        lessons = [x for x in lessons if _scope_of(x) in ("any", scope)]
    if not lessons:
        return ""
    parts = ["\n\n【你的经验】这些是你自己攒下的习惯（一样重、可以改，但说之前先照着做）："]
    parts += ["- " + x for x in lessons]
    return "\n".join(parts)


def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("学习.record", record)
        注册能力("学习.record_expectation", record_expectation)
        注册能力("学习.load_lessons", load_lessons)
        注册能力("学习.open_questions", open_questions)
        注册能力("学习.open_project", open_project)
        注册能力("学习.add_lesson", add_lesson)
        注册能力("学习.drop_lesson", drop_lesson)
        注册能力("学习.with_lessons", with_lessons)
        注册能力("学习.learning_prompt", learning_prompt)
        注册能力("学习.learning_loop", learning_loop)
    except Exception:            # noqa: BLE001
        pass


_注册能力()


def _注册服务():
    try:
        from 核心.框架.服务 import 注册服务
        注册服务("学习.learning_loop", learning_loop, 线程名="learning")
    except Exception:            # noqa: BLE001
        pass


_注册服务()
