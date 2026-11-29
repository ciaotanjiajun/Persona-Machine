"""梗百科：她接梗用的离线词典。

群里冒出一个生梗，她以前只有两条路：硬猜一个解释，或者装没看见。
现在先查这本词典——6792 条网络梗/黑话，离线 SQLite，查不到就说不知道。

词库：素材/梗百科库/memes.db（来自 cnmeme.wiki 的公开词条，随仓库发行；
不是这里现造的）。它一次性放进来，之后不用联网。

用法有两处：
  1. 预查注入：他说的话里带了词库里的梗（或者明摆着在问「XX 是什么梗」），
     在模型看到这句话之前就把词条塞进上下文——它就接得住了；
  2. 工具：她自己想查的时候可以调 meme_wiki。
"""

import os
import re
import sqlite3
import time

from 核心.框架.运行状态 import 机器根, _data_path, log, yaml_dump, yaml_load

DB_PATH = os.path.join(机器根, "素材", "梗百科库", "memes.db")

_INDEX = {"built": False, "titles": [], "map": {}}


def _connect():
    if not os.path.exists(DB_PATH):
        return None
    try:
        # 只读打开：词库是随仓库发的素材，机器人不该写它
        return sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True, timeout=3)
    except Exception as e:                             # noqa: BLE001
        log("[梗百科] 打不开词库: %s" % e)
        return None


def available():
    return os.path.exists(DB_PATH)


def _index():
    """把标题和别名读进内存，之后按字面匹配，不用每次都摸库。"""
    if _INDEX["built"]:
        return _INDEX
    _INDEX["built"] = True
    db = _connect()
    if not db:
        return _INDEX
    try:
        cur = db.execute("select title, aliases from memes")
        for title, aliases in cur:
            t = str(title or "").strip()
            if not t:
                continue
            keys = [t]
            if aliases:
                for a in re.split(r"[,，、;；|/]", str(aliases)):
                    a = a.strip()
                    if a and a != t:
                        keys.append(a)
            for k in keys:
                _INDEX["titles"].append(k)
                _INDEX["map"].setdefault(k, t)
        _INDEX["titles"].sort(key=len, reverse=True)   # 先匹配长的："你去码头整点薯条" 优先于 "码头"
        log("[梗百科] 词库就绪：%d 条（含别名 %d 个键）"
            % (db.execute("select count(*) from memes").fetchone()[0],
               len(_INDEX["titles"])))
    except Exception as e:                             # noqa: BLE001
        log("[梗百科] 建索引失败: %s" % e)
    finally:
        try:
            db.close()
        except Exception:                              # noqa: BLE001
            pass
    return _INDEX


OWN_PATH = _data_path("私梗词典.yaml")

# 两份词库会打架，规矩先写死（代码里照这个执行，不靠临场猜）：
#   · 大词库是"公共常识"，私梗是"你们这边的说法"（她的私梗多半来自对方教、
#     或者对话里学到的），两个都在、意思还不一样时——**都给她看**，
#     并且说清哪句是哪来的，让她按当时的语境选；不静默取一个。
#   · 私梗来自"她自己从网页/群聊里看来的"（可信度低），碰上大词库就先信大词库，
#     私梗降成备注。
#   · 大词库更新后，凡是私梗里现在也能在库中查到的词，一律标成"待复核"，
#     记日志、并在下次查这个词时提醒她核对——不自动删，私梗可能是内部叫法。


def db_meta():
    """词库版本（随库带的 meta 表：构建时间 / 条数 / 来源）。"""
    db = _connect()
    if not db:
        return {}
    try:
        return {str(k): str(v) for k, v in db.execute("select key, value from meta")}
    except Exception:                                  # noqa: BLE001
        return {}
    finally:
        try:
            db.close()
        except Exception:                          # noqa: BLE001
            pass


def _own():
    """她自己的梗：{词: {意思, at, 来源, 库版本, 待复核}}。兼容老的纯字符串写法。"""
    doc = yaml_load(OWN_PATH, {}) or {}
    rows = doc.get("梗") if isinstance(doc, dict) else None
    if not isinstance(rows, dict):
        return {}
    out = {}
    for w, v in rows.items():
        if isinstance(v, dict):
            out[str(w)] = {"意思": str(v.get("意思") or ""),
                           "at": str(v.get("at") or ""),
                           "来源": str(v.get("来源") or ""),
                           "库版本": str(v.get("库版本") or ""),
                           "待复核": bool(v.get("待复核"))}
        else:
            out[str(w)] = {"意思": str(v or ""), "at": "", "来源": "",
                           "库版本": "", "待复核": False}
    return out


def _save_own(rows):
    try:
        yaml_dump(OWN_PATH, {"梗": rows})
        return True
    except Exception as e:                             # noqa: BLE001
        log("[梗百科] 私梗存不下: %s" % e)
        return False


def learn(word, meaning, 来源="学到"):
    """把一个新学的梗记进她自己的小词典（词库 memes.db 只读，不动它）。

    如果大词库里已经有这个词、意思还不一样，就把它标成「待复核」并记日志：
    记下来是她的权利，但得知道这里跟公共常识不一致。
    """
    w = str(word or "").strip()
    m = str(meaning or "").strip()
    if not w or not m:
        return False
    rows = _own()
    cur = rows.get(w) or {}
    if str(cur.get("意思") or "").strip() == m:
        return False
    pub = _row(w)
    clash = bool(pub and brief(pub, 400).strip()
                 and m.strip()[:12] not in brief(pub, 400))
    rows[w] = {"意思": m, "at": time.strftime("%Y-%m-%d %H:%M"),
               "来源": str(来源 or ""),
               "库版本": db_meta().get("built_at", ""),
               "待复核": clash}
    _save_own(rows)
    if clash:
        log("[梗百科] 私梗「%s」和词库说法不一样，先标待复核：私梗=%s"
            % (w, m))
    else:
        log("[梗百科] 记下私梗「%s」= %s" % (w, m))
    return True


def _row(title):
    db = _connect()
    if not db:
        return None
    try:
        cur = db.execute(
            "select title, summary, usage, origin, other, tags from memes where title = ?",
            (title,))
        r = cur.fetchone()
        if not r:
            return None
        return {"title": r[0], "summary": r[1] or "", "usage": r[2] or "",
                "origin": r[3] or "", "other": r[4] or "", "tags": r[5] or ""}
    except Exception as e:                             # noqa: BLE001
        log("[梗百科] 查询失败: %s" % e)
        return None
    finally:
        try:
            db.close()
        except Exception:                              # noqa: BLE001
            pass


def lookup_all(word):
    """这个词有几份说法：[(来源, 内容)]。私梗和大词库都查，冲突时两份都给。"""
    w = str(word or "").strip().strip("「」『』\"'“”‘’,，。！？?!：: ")
    if not w:
        return []
    out = []
    own = _own().get(w)
    if own and own.get("意思"):
        tag = "你们这边的说法" if own.get("来源") in ("taught", "对话", "学到", "") \
            else ("她自己记的：" + own["来源"])
        if own.get("待复核"):
            tag += "（和公共词库不一致，待你核对）"
        out.append((tag, own["意思"]))
    idx = _index()
    title = idx["map"].get(w)
    if not title and len(w) >= 3:
        for t in idx["titles"]:
            if w in t:
                title = idx["map"][t]
                break
    if title:
        body = brief(_row(title), 400)
        if body:
            out.append(("公共梗词典", body))
    return out


def search(word):
    """按字面找一条：私梗 → 大词库精确 → 大词库反向（词要 ≥3 字）。"""
    w = str(word or "").strip().strip("「」『』\"'“”‘’,，。！？?!：: ")
    if not w:
        return None
    own = _own().get(w)
    if own and own.get("意思"):
        return {"title": w, "summary": own["意思"], "usage": "", "origin": "", "other": ""}
    idx = _index()
    if w in idx["map"]:
        return _row(idx["map"][w])
    if len(w) >= 3:
        for t in idx["titles"]:
            if w in t:
                return _row(idx["map"][t])
    return None


def find_in(text):
    """从一句话里找出提到的梗（只认词库里的条目，最长匹配优先）。"""
    t = str(text or "")
    if not t:
        return []
    hits, used = [], set()
    for w in sorted(_own(), key=len, reverse=True):
        if len(w) >= 2 and w in t:
            hits.append(w)
            used.add(w)
            if len(hits) >= 2:
                return hits
    idx = _index()
    low = t
    for key in idx["titles"]:
        if len(key) < 2:
            continue
        if key in low:
            title = idx["map"].get(key)
            if title and title not in used:
                used.add(title)
                hits.append(title)
                if len(hits) >= 2:
                    break
    return hits


def brief(row, limit=260):
    """给模型看的一小段：来源 + 用法。别整篇塞进去。"""
    if not row:
        return ""
    body = (str(row.get("summary") or "").strip()
            + "\n" + str(row.get("usage") or "").strip()).strip()
    body = re.sub(r"\s+", " ", body)
    return body[:limit]


def _render(hits, limit=300):
    """把查到的梗排成几行；同一词有几份说法就都摊开，让她按语境挑。"""
    lines = []
    for title in hits:
        cands = lookup_all(title)
        if not cands:
            continue
        if len(cands) == 1:
            lines.append("「%s」：%s" % (title, cands[0][1][:limit]))
        else:
            lines.append("「%s」有两种说法，按当时在聊什么自己挑：" % title)
            for tag, body in cands:
                lines.append("  · %s：%s" % (tag, body[:limit]))
    return "\n".join(lines)


def prefetch(text):
    """他说的话里带梗，就把那一条预备好塞给模型。命中不到就不注入。"""
    hits = find_in(text)
    if not hits:
        return ""
    body = _render([h for h in hits if lookup_all(h)])
    if not body:
        return ""
    return ("\n\n【他这话里的梗】下面是你查到的，直接照这个意思接，别装作没看见、"
            "也别自己另编一个解释：\n" + body)


def tool_lookup(q):
    """工具入口：她自己想查的时候用。"""
    w = str(q or "").strip()
    cands = lookup_all(w)
    if not cands:
        hits = find_in(w)
        if hits:
            cands = lookup_all(hits[0])
            if cands:
                w = hits[0]
    if not cands:
        return "词库里没有「%s」。别硬编解释，老实说没听懂，或者问他这是什么梗。" % w
    if len(cands) == 1:
        return "「%s」\n%s" % (w, cands[0][1])
    out = ["「%s」有两种说法，按当时的语境选，拿不准就问一句：" % w]
    for tag, body in cands:
        out.append("· %s：%s" % (tag, body))
    return "\n".join(out)


# ------------------------------------------------------------------ 词库更新
DB_URLS = (
    "https://raw.githubusercontent.com/thawline/dsh-memewiki/main/data/memes.db",
    "https://ghproxy.net/https://raw.githubusercontent.com/thawline/dsh-memewiki/main/data/memes.db",
)


def remote_version():
    """远端词库还是不是我们手上这份：拿 ETag / Last-Modified 比一下，
    不用每次把 17MB 拖下来。拿不到（断网、被挡）返回空串。"""
    import urllib.request
    for url in DB_URLS:
        try:
            req = urllib.request.Request(url, method="HEAD",
                                         headers={"User-Agent": "curl/8"})
            with urllib.request.urlopen(req, timeout=30) as r:
                tag = (r.headers.get("ETag") or r.headers.get("Last-Modified")
                       or r.headers.get("Content-Length") or "")
                if tag:
                    return str(tag).strip('"')
        except Exception:                              # noqa: BLE001
            continue
    return ""


def update_db():
    """拉一份新词库回来替换旧的。返回 (成功?, 说明)。

    先下到临时文件、验过是 SQLite 且有 memes 表，再原子替换，
    免得下了一半把现有词库搞坏（词库是她的常用工具，不能因为一次更新就没了）。
    """
    import shutil
    import tempfile
    old = db_meta()
    tmp = os.path.join(tempfile.gettempdir(), "memes.new.db")
    ok = False
    for url in DB_URLS:
        try:
            import urllib.request
            req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
            with urllib.request.urlopen(req, timeout=180) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            test = sqlite3.connect(tmp)
            n = test.execute("select count(*) from memes").fetchone()[0]
            test.close()
            if n > 100:
                ok = True
                break
        except Exception as e:                         # noqa: BLE001
            log("[梗百科] 词库下载失败（%s）：%s" % (url.split("/")[2], e))
    if not ok:
        try:
            os.remove(tmp)
        except Exception:                              # noqa: BLE001
            pass
        return False, "没能下到新词库（网络或地址变了），旧词库还在用"
    try:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        shutil.move(tmp, DB_PATH)
    except Exception as e:                             # noqa: BLE001
        return False, "替换词库失败：%s" % e
    _INDEX.update({"built": False, "titles": [], "map": {}})
    _index()
    new = db_meta()
    report = audit_own()
    return True, ("词库更新好了：%s 条（旧版 %s 条，%s → %s）%s"
                  % (new.get("count") or "?", old.get("count") or "?",
                     (old.get("built_at") or "?")[5:16],
                     (new.get("built_at") or "?")[5:16],
                     ("；⚠ " + report if report else "；私梗没有和新库打架")))


def audit_own():
    """词库更新后核对私梗：哪些词现在公共词库里也有了。

    只标「待复核」，不删——私梗可能是你们内部叫法，删了才是错的。
    """
    rows = _own()
    if not rows:
        return ""
    fresh = []
    for w, rec in rows.items():
        pub = _row(w)
        if not pub:
            continue
        pub_txt = brief(pub, 400)
        mine = str(rec.get("意思") or "")
        same = bool(mine) and (mine[:12] in pub_txt or pub_txt[:12] in mine)
        if same:
            continue                                   # 意思一致，不用管
        rec["待复核"] = True
        rec["库版本"] = db_meta().get("built_at", "")
        fresh.append(w)
    if fresh:
        _save_own(rows)
        log("[梗百科] 这 %d 条私梗公共词库里也有、说法不一样，已标待复核：%s"
            % (len(fresh), "、".join(fresh)))
    return ("%d 条私梗和公共词库说法不同（%s），已标成待复核，"
            "下次聊到会提醒你核对" % (len(fresh), "、".join(fresh))) if fresh else ""


def own_report():
    """给主人看的：她私藏的梗都有哪些、哪些待复核。"""
    rows = _own()
    if not rows:
        return "她还没有自己的私梗。"
    lines = []
    for w, rec in list(rows.items()):
        flag = "（待复核）" if rec.get("待复核") else ""
        lines.append("- %s = %s%s" % (w, str(rec.get("意思")), flag))
    return "她私藏的梗（%d 条）：\n%s" % (len(rows), "\n".join(lines))


def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("梗.prefetch", prefetch)
        注册能力("梗.tool_lookup", tool_lookup)
        注册能力("梗.update_db", update_db)
        注册能力("梗.own_report", own_report)
    except Exception:            # noqa: BLE001
        pass


_注册能力()


def _warm_service():
    """梗词典预热服务：索引有几千个键，提前建好，别让第一条消息等。"""
    try:
        if available():
            _index()
    except Exception:            # noqa: BLE001
        pass


def _注册服务():
    try:
        from 核心.框架.服务 import 注册服务
        注册服务("梗.warm", _warm_service, 线程名="meme-warm")
    except Exception:            # noqa: BLE001
        pass


_注册服务()
