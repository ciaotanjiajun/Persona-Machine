# 网络梗 | 自动维护：否
# 合并自：网络搜索.py（搜/抓网页）+ 网络梗库.py（梗百科+私梗词典）+ 本地冲浪.py（看屏幕/B站/空间互动/名片赞）
#        + 空间说说.py（发说说/自动说说）
# 四块：网络（网络.*）· 梗（梗.*，search→meme_search）· 冲浪（冲浪.* + do_auto_*）· 说说（gen_auto_text/do_auto_qzone）

import hashlib
import html as html_lib
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
import os
import sqlite3
import random
import threading
from core.framework.secret import 取密钥
from core.framework.runtime_state import CFG, STICKER_LAST, log, 机器根, _data_path, yaml_dump, yaml_load, AUTO_LIKE_HIST, GLOBAL, GROUP_RECENT, HELP_STATE, SESSIONS, SESS_LOCK, cfg_get, check_can_trigger, rules_prompt, set_active_lock, touch_qzone, TS_FMT
from system import desktop_capability as gui
from core.framework.command_parse import find_app, gui_action, gui_help, is_browser_intent, local_client_for
from system.desktop_capability import app_pids, close_local_app, focus_window_of, open_local_app_ex
from channels.message_channel import (friend_uins, get_self_qq, onebot_api, send_image, send_text,
                          tidy_text, post_qzone_ex)
from core.framework.brain import llm_quick, llm_chat
from core.framework.extension_api import 模块 as _扩展模块_25
_tokenize = getattr(_扩展模块_25('记忆学习'), '_tokenize')
MEMORY = getattr(_扩展模块_25('记忆学习'), 'MEMORY')
DIARY = getattr(_扩展模块_25('记忆学习'), 'DIARY')
from core.framework.extension_api import 模块 as _扩展模块_26
current_activity = getattr(_扩展模块_26('生活现场'), 'current_activity')
from core.framework.model_judge import want_picture as _want_picture


#### ===== 网络搜索 ===== ####

"""网络搜索与抓取：按 DeepSeek 官方 /v1/tools/search、/v1/tools/fetch 的规格实现。

    search(query, count, need_content, ori_question) -> [{title,url,snippet,summary,content}]
    fetch(url) -> 正文 Markdown

query 里支持 site: / -site: / -词 / "精确短语" / lang:zh,en / after:2025 / before:2026-06-01，
这些写法会原样带给搜索引擎（Bing 认 site: 和引号，lang 我们转成 setlang）。

配了官方 key（数据/密钥配置.yaml 的 search_key）就走官方接口；
没配就自建：B 站视频 + Bing，正文用 trafilatura 抽取。
"""



UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120 Safari/537.36")
_CACHE = {}
CACHE_TTL = 600


#### 抓网页 ####

def _get(url, timeout=12, extra=None):
    """curl 抓一页（文本）。失败返回空串。"""
    cmd = ["curl", "-sL", "--compressed", "--max-time", str(timeout), "-A", UA]
    for h in (extra or []):
        cmd += ["-H", h]
    try:
        r = subprocess.run(cmd + [url], capture_output=True, text=True,
                           timeout=timeout + 3)
        return r.stdout or ""
    except Exception as e:                            # noqa: BLE001
        log("[抓取] 失败 %s：%s" % (url[:60], e))
        return ""


def _txt(x):
    """去标签、还原实体、压空白。"""
    s = re.sub(r"(?s)<[^>]+>", " ", str(x or ""))
    s = html_lib.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _extract(html, max_chars=4000):
    """正文抽取（trafilatura）。"""
    import trafilatura
    txt = trafilatura.extract(html, include_comments=False, include_tables=True,
                              favor_recall=True, url=None)
    return (txt or "").strip()[:max_chars]


def fetch(url, timeout=25, max_chars=4000):
    """抓一个网页，返回 Markdown 正文。配了官方 key 就走官方 /v1/tools/fetch。"""
    u = str(url or "").strip()
    if not u.startswith("http"):
        return ""
    if 取密钥("搜索"):
        try:
            req = urllib.request.Request(
                "https://api.deepseek.com/v1/tools/fetch",
                data=json.dumps({"url": u}).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + 取密钥("搜索")})
            with urllib.request.urlopen(req, timeout=max(timeout, 20)) as r:
                doc = json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:                        # noqa: BLE001
            log("[抓取] 官方接口失败：%s" % e)
            return ""
        return str((doc or {}).get("content") or "").strip()[:max_chars]
    return _extract(_get(u, timeout=timeout), max_chars=max_chars)


#### 搜索 ####

def _official_search(q, count, need_content, ori_question, timeout=20):
    key = 取密钥("搜索")
    if not key:
        return []
    payload = {"query": q[:128], "count": max(1, min(50, int(count or 5))),
               "need_content": bool(need_content)}
    if ori_question:
        payload["ori_question"] = str(ori_question)[:128]
    try:
        req = urllib.request.Request(
            "https://api.deepseek.com/v1/tools/search",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + key})
        with urllib.request.urlopen(req, timeout=max(timeout, 20)) as r:
            doc = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:                            # noqa: BLE001
        log("[搜索] 官方接口失败：%s" % e)
        return []
    rows = []
    for it in (doc.get("results") or []):
        if not isinstance(it, dict):
            continue
        rows.append({"title": " ".join(str(it.get("title") or "").split()),
                     "url": str(it.get("url") or ""),
                     "snippet": " ".join(str(it.get("snippet") or "").split()),
                     "summary": " ".join(str(it.get("summary") or "").split()),
                     "content": str(it.get("content") or "")})
    return rows


def _parse_ops(q):
    """把 lang: 这种我们得自己处理的语法挑出来，其余原样留给搜索引擎。"""
    lang = ""
    m = re.search(r"lang:([A-Za-z][A-Za-z,\-]*)", q)
    if m:
        lang = m.group(1).split(",")[0].strip()
    rest = re.sub(r"lang:[A-Za-z][A-Za-z,\-]*", " ", q)
    return re.sub(r"\s+", " ", rest).strip() or q, lang


def _bili_video(q, timeout=12):
    """B 站视频搜索：走「连接」的哔哩哔哩协议端，不再打 search.bilibili.com。

    以前这里是网页接口 + `bilibili_sessdata`：要 cookie、要签名、还常常 -352。
    现在连接那边有她自己登着的号（`连接/哔哩哔哩/协议层`），搜出来的就是她那个号的结果。
    （`_bili_suggest` 那类联想接口协议端没有，已随网页那套一起删掉。）
    """
    try:
        from channels import bilibili as _bili
        行们 = _bili.搜(q, 数量=6)
    except Exception as e:                            # noqa: BLE001
        log("[搜索] B站视频（协议端）失败：%s" % e)
        return []
    出 = []
    for x in (行们 or []):
        题 = str(x.get("标题") or "").strip()
        if not 题:
            continue
        出.append({"title": "[B站] " + 题,
                   "url": ("https://www.bilibili.com/video/%s" % x.get("bvid")
                           if x.get("bvid") else ""),
                   "snippet": ("UP主 %s" % x.get("UP")) if x.get("UP") else "",
                   "summary": ("UP主 %s" % x.get("UP")) if x.get("UP") else "",
                   "content": ""})
    return 出


def _local_search(q, count, need_content, timeout=12):
    """自建搜索：B 站视频 + Bing。"""
    query, lang = _parse_ops(q)
    rows = []
    try:
        # B 站视频打头：找梗、作品、up 主这类中文内容，B 站比通用搜索准
        rows.extend(_bili_video(q, timeout)[:max(0, min(3, count))])
    except Exception as e:                            # noqa: BLE001
        log("[搜索] B站视频失败：%s" % e)

    # 短查询加引号：不然 Bing 会把「安和昴」拆成「安」去搜，出来一堆字典条目
    bing_q = ('"%s"' % query) if (len(query) <= 12 and " " not in query
                                  and '"' not in query) else query
    if len(rows) >= count:                   # B 站结果够数了就不再抓 Bing
        rows = rows[:count]
        if need_content:
            for r in rows[:2]:
                if r.get("url") and not r.get("content"):
                    r["content"] = fetch(r["url"], timeout=timeout, max_chars=2000)
        return rows
    page = _get("https://www.bing.com/search?setlang=%s&q=%s"
                % (lang or "zh-CN", urllib.parse.quote_plus(bing_q)), timeout=timeout)
    for block in re.findall(r'<li class="b_algo".*?</li>', page, re.S):
        if len(rows) >= count:
            break
        m = re.search(r'<h2>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        title = _txt(m.group(2)) if m else ""
        if not title:
            continue
        url = html_lib.unescape(m.group(1)) if m else ""
        sn = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        snippet = _txt(sn.group(1)) if sn else ""
        rows.append({"title": title, "url": url, "snippet": snippet,
                     "summary": snippet, "content": ""})

    rows = [r for r in rows if r.get("title")]

    # 按命中查询词排一下：Bing 对中文短词会乱拆（问「安和昴」给你「安」字条目），
    # 标题/摘要里真出现了这个词的往前放，一个都没命中的往后排
    words = [w for w in re.split(r"[\s，,、]+", query) if len(w) >= 2] or [query]

    rows.sort(key=_score, reverse=True)
    rows = rows[:count]
    if need_content and rows:
        for r in rows[:2]:                    # 正文只抓前两条，抓多了慢
            if r.get("url") and not r.get("content"):
                r["content"] = fetch(r["url"], timeout=timeout, max_chars=2000)
    return rows


def search(query, count=5, need_content=False, ori_question="", timeout=12):
    """按官方规格搜一次：返回 [{title, url, snippet, summary, content}]。"""
    q = str(query or "").strip()
    if not q:
        return []
    ck = "%s|%s|%s" % (q, count, int(bool(need_content)))
    hit = _CACHE.get(ck)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    if 取密钥("搜索"):
        rows = _official_search(q, count, need_content, ori_question, timeout)
        src = "官方"
    else:
        rows = _local_search(q, count, need_content, timeout)
        src = "自建"
    if rows:
        _CACHE[ck] = (time.time(), rows)
        log("[搜索] %s → %d 条（%s）" % (q, len(rows), src))
    return rows


def _注册能力_网络():
    try:
        from core.framework.capability import 注册能力
        注册能力("网络.search", search)
        注册能力("网络.fetch", fetch)
    except Exception:            # noqa: BLE001
        pass


#### ===== 网络梗库 ===== ####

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



DB_PATH = os.path.join(机器根, "数据", "素材", "梗百科库", "memes.db")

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
    """她自己的梗：{词: {意思, at, 来源, 库版本, 待复核}}。"""
    doc = yaml_load(OWN_PATH, {}) or {}
    rows = doc.get("梗") if isinstance(doc, dict) else None
    if not isinstance(rows, dict):
        return {}
    out = {}
    for w, v in rows.items():
        if not isinstance(v, dict):
            continue
        out[str(w)] = {"意思": str(v.get("意思") or ""),
                       "at": str(v.get("at") or ""),
                       "来源": str(v.get("来源") or ""),
                       "库版本": str(v.get("库版本") or ""),
                       "待复核": bool(v.get("待复核"))}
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
    rows[w] = {"意思": m, "at": time.strftime(TS_FMT),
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


def meme_search(word):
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


def _注册能力_梗():
    try:
        from core.framework.capability import 注册能力
        注册能力("梗.prefetch", prefetch)
        注册能力("梗.tool_lookup", tool_lookup)
        注册能力("梗.update_db", update_db)
        注册能力("梗.own_report", own_report)
    except Exception:            # noqa: BLE001
        pass




def _注册服务_梗():
    try:
        from core.framework.service import 注册服务
        注册服务("梗.warm", _warm_service, 线程名="meme-warm")
    except Exception:            # noqa: BLE001
        pass


#### ===== 本地冲浪 ===== ####

"""本地冲浪与社交：逛空间、点赞评论、名片赞、开软件冲浪并分享见闻。

这些动作都由 定时任务 排期触发，本模块只负责「怎么逛、怎么互动」。
所有对外动作都经过 消息通道 / 系统.桌面能力，模块自身不直接碰协议。
"""





KEEP = 40          # 只看最近 40 条：屏幕上是"刚才看到了什么"，不翻旧账


def _seen_load():
    sec = _social_doc().get("屏幕")
    return sec if isinstance(sec, dict) else {}


def seen_record(app, title, text):
    """记一笔"她在屏幕上看到了什么"。内容为空就不记。"""
    title = str(title or "").strip()
    text = " ".join(str(text or "").split())
    if not text and not title:
        return False
    # 改动建在回调入参（锁内新鲜段）上：以前锁外读快照、回调丢弃 _s 返回旧快照，
    # 并发写互相覆盖丢更新
    def _patch(sec):
        rows = list(sec.get("看过") or [])
        # ts 是项目里的时间字段：内存里放 epoch 浮点，落盘自动写成可读时间
        rows.append({"ts": time.time(), "app": str(app or ""),
                     "title": title, "text": text})
        sec["看过"] = rows[-KEEP:]
        return sec
    try:
        _social_patch("屏幕", _patch)
    except Exception as e:                             # noqa: BLE001
        log("[看过] 写失败: %s" % e)
        return False
    log("[看过] %s：%s" % (app or "屏幕", (title or text)))
    return True


def seen_block(limit=3):
    """最近在屏幕上看到的（聊天/开口时可用；没聊到就别主动播报）。"""
    rows = [r for r in (_seen_load().get("看过") or []) if isinstance(r, dict)][-limit:]
    if not rows:
        return ""
    lines = []
    for r in rows:
        body = " ".join(str(r.get("text") or "").split())
        who = str(r.get("app") or "").strip()
        _t = time.localtime(float(r.get("ts") or 0))
        when = (time.strftime("%H:%M", _t) if time.strftime("%Y-%m-%d", _t) == time.strftime("%Y-%m-%d")
                else time.strftime("%m-%d %H:%M", _t))
        lines.append("- %s%s%s" % (when,
                                   ("在" + who + "里：") if who else "：",
                                   (str(r.get("title") or "") + "　" + body).strip()))
    return ("\n\n【你最近自己在屏幕上看到的】你自己逛的时候看到的，不是他发给你的；"
            "聊到了可以说，没说到的不用硬扯：\n" + "\n".join(lines))



#### 社交状态（名片赞 / 空间互动 / 自己冲浪）####
# 这张卡归这个模块：社交动作都在这儿发生，账也在这儿记。

# 名片赞 / 空间互动 / 自己冲浪：都是"她在社交上干过什么"的当日账，
# 结构一模一样（date + count + history），写频率也一样，并成一张「社交状态」。
SOCIAL_PATH = _data_path("社交状态.yaml")
SOCIAL_LOCK = threading.Lock()


def _social_doc():
    doc = yaml_load(SOCIAL_PATH, {})
    return doc if isinstance(doc, dict) else {}


def _social_patch(section, patch=None):
    """改社交卡里的某一段并写回（整张读、整张写，段落之间不互相覆盖）。"""
    with SOCIAL_LOCK:
        doc = _social_doc()
        sec = doc.get(section) if isinstance(doc.get(section), dict) else {}
        if patch is not None:
            sec = patch(sec)
        doc[section] = sec
        yaml_dump(SOCIAL_PATH, doc)
        return sec


def _qz_doc():
    sec = _social_doc().get("空间")
    return sec if isinstance(sec, dict) else {}


def _qz_section(name):
    sec = _qz_doc().get(name)
    return sec if isinstance(sec, dict) else {}


def _qz_bump(name, n=1):
    """当日计数 +n，写回同一张卡（不动 history）。"""
    today = time.strftime("%Y-%m-%d")
    out = {}
    # 读-改全在回调里做（回调入参是 SOCIAL_LOCK 内重读的新鲜段）：
    # 以前锁外读旧快照、回调丢弃 _s 返回旧快照，并发写丢更新
    def _patch(sec):
        s = sec.get(name) if isinstance(sec.get(name), dict) else {}
        used = int(s.get("count", 0)) if s.get("date") == today else 0
        s.update({"date": today, "count": used + n})
        sec[name] = s
        out["n"] = used + n
        return sec
    _social_patch("空间", _patch)
    return out.get("n", n)


def qz_like_used_today():
    sec = _qz_section("like")
    return int(sec.get("count", 0)) if sec.get("date") == time.strftime("%Y-%m-%d") else 0


def qz_like_add(n=1):
    return _qz_bump("like", n)


def qz_comment_used_today():
    sec = _qz_section("comment")
    return int(sec.get("count", 0)) if sec.get("date") == time.strftime("%Y-%m-%d") else 0


def qz_comment_add(n=1):
    return _qz_bump("comment", n)


def qz_history_add(kind, uin="", text=""):
    """记一笔最近的互动（点了谁、评了什么），跟状态同一张卡。"""
    def _patch(sec):
        items = sec.get("history") if isinstance(sec.get("history"), list) else []
        items.append({"ts": round(time.time(), 3), "kind": str(kind),
                      "uin": str(uin), "text": str(text)})
        sec["history"] = items[:]
        return sec
    _social_patch("空间", _patch)


# 冲浪的状态和记录也放同一张卡：date/count 是今日次数，history 是最近逛过什么
def _play_doc():
    sec = _social_doc().get("冲浪")
    return sec if isinstance(sec, dict) else {}


def _play_used_today():
    doc = _play_doc()
    return int(doc.get("count", 0)) if doc.get("date") == time.strftime("%Y-%m-%d") else 0


def _play_add():
    today = time.strftime("%Y-%m-%d")
    out = {}
    def _patch(sec):
        used = int(sec.get("count", 0)) if sec.get("date") == today else 0
        sec["date"] = today
        sec["count"] = used + 1
        out["n"] = used + 1
        return sec
    _social_patch("冲浪", _patch)
    return out.get("n", 1)


def load_explore():
    items = _play_doc().get("history")
    return items if isinstance(items, list) else []


def add_explore(entry):
    def _patch(sec):
        items = sec.get("history") if isinstance(sec.get("history"), list) else []
        items.append(entry)
        sec["history"] = items[:]
        return sec
    _social_patch("冲浪", _patch)


ASK_PLAY = (
    "你是 %s。现在是空闲时间，你要自己玩电脑了（今天已经自己逛过 %s 次）。\n"
    "你%s，心情 %s。\n"
    "按作息，你此刻正在「%s」。\n"
    "本机已装的软件（名字后面括号里是这软件是干什么的）：%s\n"
    "最近三次做过：\n"
    "%s\n"
    "\n"
    "开软件走 MCP 工具（动作名 open_app）。想看视频就打开视频站随便逛，别只看首页。\n"
    "逛到的有意思的东西记下来，回头可以跟他提。只输出你要做的动作，不要解释。"
)

ASK_COMMENT = (
    "你在刷好友的动态。这条是%s发的：\n"
    "「%s」\n"
    "\n"
    "以伊蕾娜的口吻回一句评论：像路过随口搭话，别用感叹号堆砌，别写句号，别客套。\n"
    "只输出这一句。"
)

ASK_LIKE = (
    "你是 %s，正在刷好友的空间动态（今天已经点过 %s 个赞）。下面这些说说里，最多挑 %s 条值得你点赞的（真的有意思、有共鸣、或者想给对方面子）；今天点得够多了就少挑或不挑。没有就返回空列表。\n"
    "%s\n"
    "只输出 JSON：{\"tids\":[\"要点的说说 id\"]}"
)

_探群友_并发 = 4          # 同时问几个人的空间
_探群友_单人时限 = 12.0   # 单个人一次 get_qzone_msg_list 最多等多久（秒）
_探群友_总时限 = 20.0     # 整轮探人最多花多久（秒），到点没回来的不要了
_探群友_收成员时限 = 15.0 # 翻群成员名单最多花多久（缓存热时几乎不花时间）


def _group_member_feeds(limit=4, probe=8, timeout=None):
    """从群成员里挑几个陌生人，读他们最近的说说。

    空间「好友动态」只给好友的内容，群里的陌生人只能按 QQ 号一个个去读；
    对方设了仅好友可见或者压根没发，接口会直接返回失败，跳过就行。

    以前是**串行**探 8 个人：每人一次 get_qzone_msg_list，协议端慢起来一次 30s，
    整轮最坏 240s —— 活动动作放宽到 120s 也照样被它撑爆（2026-12-18 19:55 又超时一次）。
    现在并发探（同时 4 个）+ 单人 12s / 整轮 20s 两道时限，最坏 20s 收工；
    到点还没回来的那几个直接不要 —— 候选不够就不评，不拿假数据凑数。
    """
    me = get_self_qq()
    skip = {str(x) for x in cfg_get("群聊.blacklist")}
    groups = [str(g) for g in GROUP_RECENT.keys()]
    if not groups:
        gl = onebot_api("get_group_list")
        groups = [str(g.get("group_id")) for g in (gl or {}).get("data") or [] if g.get("group_id")]
    from core.framework.runtime_state import refresh_group_members, 当前号, 设当前号
    people, 见过 = [], set()
    _t0 = time.time()
    for i, gid in enumerate(groups):
        if people and time.time() - _t0 > _探群友_收成员时限:
            log("[动态] 翻群成员名单花了 %.0fs，剩下 %d 个群不翻了（先探手上这些人）"
                % (time.time() - _t0, len(groups) - i))
            break
        members_map = refresh_group_members(gid) or {}
        for uid, nick in members_map.items():
            uid = str(uid)
            if not uid or uid == me or uid in skip or uid in 见过:
                continue
            见过.add(uid)
            people.append((uid, str(nick or "")))
    random.shuffle(people)
    targets = people[:max(1, int(probe or 8))]
    if not targets:
        return []
    号 = 当前号()

    def _探一人(uid, nick):
        try:
            设当前号(号)                  # 新线程要自己带上「这条活替谁干」
        except Exception:                # noqa: BLE001
            pass
        r = onebot_api("get_qzone_msg_list", target_uin=int(uid), pos=0, num=3,
                       timeout=_探群友_单人时限)
        if not r or r.get("status") != "ok":
            return []
        得 = []
        for m in ((r.get("data") or {}).get("msglist") or []):
            if m.get("is_private") or not m.get("tid"):
                continue
            得.append({"uin": uid, "nickname": nick or uid, "tid": m.get("tid"),
                       "content": m.get("content") or "", "time": m.get("time") or 0,
                       "from_group": True})
            if len(得) >= limit:
                break
        return 得

    from concurrent.futures import ThreadPoolExecutor, as_completed
    from concurrent.futures import TimeoutError as _FTimeout
    总时限 = float(timeout or _探群友_总时限)
    池 = ThreadPoolExecutor(max_workers=min(_探群友_并发, len(targets)),
                            thread_name_prefix="探群友")
    out, 探完 = [], 0
    try:
        活 = [池.submit(_探一人, uid, nick) for uid, nick in targets]
        for f in as_completed(活, timeout=总时限):
            探完 += 1
            try:
                out.extend(f.result() or [])
            except Exception as e:        # noqa: BLE001
                log("[动态] 探群友空间失败: %s" % e)
            if len(out) >= limit:
                break
    except _FTimeout:
        log("[动态] 探群友空间到点（%.0fs 只探完 %d/%d 人），手上这 %d 条够用就用"
            % (总时限, 探完, len(targets), len(out)))
    except Exception as e:                # noqa: BLE001
        log("[动态] 探群友空间出错: %s" % e)
    finally:
        try:
            池.shutdown(wait=False, cancel_futures=True)
        except TypeError:                 # 老 Python 没有 cancel_futures
            池.shutdown(wait=False)
    return out[:limit]


def _有主(f):
    """这条说说有没有真实主人（uin 为正 QQ 号）。

    好友动态里混着广告位（tid=advertisement_outlink_…、uin=0、内容像推广）：
    2026-12-16 20:24 自动评论把它选进候选，拿 target_uin=0 去评论被拒（「target_uin
    要是正的 QQ 号：0」）。评论/点赞都要主人 uin，没有主人的条目直接不进候选。
    """
    try:
        return int(str(f.get("uin") or "").strip()) > 0
    except ValueError:
        return False


def _去重动态(feeds):
    """按说说 tid 去重：协议端好友动态接口偶尔把同一条说说返回两次，
    直接循环会记两份学习样本、重复评论/点赞同一楼。"""
    出, 见 = [], set()
    for f in feeds or []:
        if not isinstance(f, dict):
            continue
        tid = str(f.get("tid") or "").strip()
        键 = tid or ("%s:%s" % (f.get("uin"), str(f.get("content") or "")[:80]))
        if 键 in 见:
            continue
        见.add(键)
        出.append(f)
    return 出


def do_auto_qzone_comment():
    """刷动态时顺手评论一句，像路过随口搭话。"""
    _ok, _why = check_can_trigger("qzone_comment")
    if not _ok:
        log("[仲裁] 动态评论 跳过：%s" % _why)
        return
    cfg = cfg_get("生活现场.auto.qzone_comment")
    if not cfg["enable"]:
        return
    # 今日评论次数不再当硬上限：写进提示词当上下文，该不该继续由模型判断
    used_today = qz_comment_used_today()
    resp = onebot_api("get_qzone_feeds", count=max(5, int(cfg["count"] or 8)), page_num=1)
    feeds = _去重动态(((resp or {}).get("data") or {}).get("feeds") or [])
    me = get_self_qq()
    # 自己的说说一律跳过（不再留开关：给自己点赞/评论没有意义）
    cand = [f for f in feeds
            if f.get("tid") and (f.get("content") or "")
            and _有主(f)
            and str(f.get("uin")) != str(me)]
    if cfg["from_group_members"] and len(cand) < 2:
        extra = _group_member_feeds(limit=4, probe=int(cfg["member_probe"] or 8))
        extra = _去重动态([f for f in extra if f.get("content")])
        if extra:
            log("[动态] 好友动态 %d 条，另外读到 %d 条群友说说" % (len(cand), len(extra)))
        seen = {str(f.get("tid")) for f in cand}
        cand += [f for f in extra if str(f.get("tid")) not in seen]
    if not cand:
        log("[动态] 没有可评论的动态（好友没发、群友也没开放）")
        return
    pick = random.sample(cand, min(len(cand), 2))
    for feed in pick:
        content = (feed.get("content") or "").replace("\n", " ")
        cap = int(cfg["max_chars"] or 30)
        # ASK_COMMENT 的两个 %s 是「发帖人、内容」——以前传成 (used_today, content)，
        # 发帖人没进 prompt，模型看到「这条是3发的」
        prompt = ASK_COMMENT % (feed.get("nickname") or feed.get("uin"), content)
        if used_today:
            prompt += "\n（今天已经评论过 %d 条了。）" % used_today
        text = tidy_text(llm_quick(prompt, max_tokens=80, temperature=0.9) or "")
        text = text.replace("\n", " ").strip()
        if len(text) < 2:
            continue
        ok = False
        for attempt in range(2):
            r = onebot_api("comment_qzone", tid=str(feed.get("tid")),
                           content=text[:cap], target_uin=int(feed.get("uin") or 0))
            ok = bool(r) and r.get("status") == "ok"
            if ok:
                break
            time.sleep(2)
        if ok:
            touch_qzone()
            set_active_lock()
            used = qz_comment_add(1)
            qz_history_add("comment", feed.get("uin"), "%s ← %s" % (content, text))
            log("[动态] 评论了 %s 的说说：「%s」（今日 %d）"
                % (feed.get("nickname") or feed.get("uin"), text, used))
        else:
            log("[动态] 评论失败：%s" % ((r or {}).get("message") or (r or {}).get("wording") or ""))
        time.sleep(random.uniform(3, 6))

def do_auto_qzone_browse():
    """看好友动态，挑几条点赞（点不点由模型判断）。"""
    _ok, _why = check_can_trigger("qzone_browse")
    if not _ok:
        log("[仲裁] 逛空间 跳过：%s" % _why)
        return
    cfg = cfg_get("生活现场.auto").get("qzone_browse") or {}
    if not cfg["enable"]:
        return
    count = max(1, min(30, int(cfg["count"])))
    resp = onebot_api("get_qzone_feeds", count=count, page_num=1)
    data = (resp or {}).get("data") or {}
    feeds = _去重动态(data.get("feeds") or [])
    if not feeds:
        log("[动态] 没拉到好友动态（可能没人发或接口受限）")
        return
    me = get_self_qq()
    friends = set(friend_uins()) if cfg["only_friends"] else None
    # 自己的说说一律跳过（不再留开关）
    cand = [f for f in feeds
            if f.get("tid")
            and _有主(f)
            and str(f.get("uin")) != str(me)
            and (friends is None or str(f.get("uin")) in friends)]
    if cfg["from_group_members"] and len(cand) < 3:
        extra = _group_member_feeds(limit=4, probe=int(cfg["member_probe"]))
        seen = {str(f.get("tid")) for f in cand}
        extra = _去重动态([f for f in extra if str(f.get("tid")) not in seen])
        if extra:
            cand += extra
            log("[动态] 好友动态 %d 条，另外读到 %d 条群友说说" % (len(feeds), len(extra)))
    log("[动态] 刷到 %d 条好友动态（可点赞 %d 条）" % (len(feeds), len(cand)))
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1121
        record = getattr(_扩展模块_1121('记忆学习'), 'record')
        # 自己发的说说、空内容都由 learning_engine.record() 统一排掉，这里不再重复过滤
        for f in feeds:
            record("feed", "%s：%s" % (f.get("nickname") or f.get("uin"),
                                       str(f.get("content") or "")))
    except Exception as e:
        log("[梗库] 采集说说失败: %s" % e)
    if not cand:
        return
    per_run = max(1, int(cfg["like_max_per_run"]))
    used = qz_like_used_today()          # 今天点过多少：写进提示词，不再硬拦

    # 让模型挑「哪几条值得点赞」：一次调用决定，失败就不点
    pick = []
    try:
        listing = "\n".join("- %s：%s" % (f.get("nickname") or f.get("uin"),
                                          str(f.get("content") or ""))
                            for f in cand if f.get("tid"))
        # ASK_LIKE 第一个 %s 是「你是 %s」，以前漏了 → TypeError → 这次不点赞
        try:
            from core.framework.runtime_state import persona_name
            谁 = persona_name() or "她"
        except Exception:                             # noqa: BLE001
            谁 = "她"
        decision = _ask_json(ASK_LIKE % (谁, used, per_run, listing))
        wanted = set(str(t) for t in (decision.get("tids") or []))
        pick = [f for f in cand if str(f.get("tid")) in wanted][:per_run]
        log("[动态] 模型挑出 %d 条要点赞" % len(pick))
    except Exception as e:                            # noqa: BLE001
        log("[动态] 判断失败，这次不点赞: %s" % e)

    # 模型没挑出来就不点

    liked = 0
    for feed in pick:
        if liked >= per_run:
            break
        ok, r = False, None
        for attempt in range(3):          # 偶发 TLS 断连，重试两次
            r = onebot_api("like_qzone", tid=str(feed.get("tid")),
                           target_uin=int(feed.get("uin") or 0),
                           abstime=int(feed.get("time") or 0))
            ok = bool(r) and r.get("status") == "ok"
            if ok:
                break
            time.sleep(2 + attempt)
        if ok:
            touch_qzone()
            set_active_lock()
            liked += 1
            used = qz_like_add(1)
            qz_history_add("like", feed.get("uin"), str(feed.get("content") or ""))
            log("[动态] 给 %s 的说说点了赞（今日 %d）" % (
                feed.get("nickname") or feed.get("uin"), used))
        else:
            log("[动态] 点赞失败：%s" % ((r or {}).get("message") or (r or {}).get("wording") or ""))
        time.sleep(random.uniform(2, 5))

# B 站不在这里「开客户端」：2026-11-23 用户定的 —— B 站的冲浪走「连接」那边的
# 哔哩哔哩协议端（接口），不许再开客户端、也不许用网页版。候选里放一条假条目，
# 选到它就换成 _do_bili_play()，跟开软件那条路彻底分开。
BILI_PLAY_NAME = "哔哩哔哩"
BILI_PLAY_DESC = "刷 B 站推荐/热门、看视频和弹幕（走接口，不开客户端、不开网页）"
BILI_APP_WORDS = ("bilibili", "哔哩", "b 站", "b站", "b23")


# ---------------------------------------------------------------- 本机软件清单
# 自动扫 .desktop 得来，不是预设（2026-12-03 用户）：装了什么就认什么，
# 不再往 软件清单.yaml 里手抄。位置归本插件 —— 只有冲浪、开软件要用它。
# 系统 ~/.config/*.desktop 也扫，Flatpak/Snap/用户装的都算。

_DESKTOP_DIRS = (
    "/usr/share/applications",
    "/usr/local/share/applications",
    os.path.expanduser("~/.local/share/applications"),
    "/var/lib/flatpak/exports/share/applications",
    os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
    "/var/lib/snapd/desktop/applications",
)

_软件清单 = {"ts": 0.0, "rows": []}     # 扫一遍缓存 1 小时
_清单TTL = 3600.0


def _读desktop(路):
    """一条 .desktop 的 Name/Exec/Categories/GenericName/Comment。"""
    键 = {}
    try:
        with open(路, "r", encoding="utf-8", errors="replace") as f:
            段 = ""
            for 行 in f:
                行 = 行.rstrip("\n")
                if 行.startswith("["):
                    段 = 行.strip()
                elif "=" in 行 and 段 in ("[Desktop Entry]", ""):
                    k, v = 行.split("=", 1)
                    键.setdefault(k.strip(), v.strip())
    except Exception:                             # noqa: BLE001
        return None
    if 键.get("NoDisplay", "").lower() == "true":
        return None
    if 键.get("Type", "Application") not in ("Application", ""):
        return None
    if not 键.get("Exec"):
        return None
    名 = 键.get("Name") or os.path.basename(路).replace(".desktop", "")
    # desc 优先 GenericName，其次 Comment —— 让她开软件时知道这软件是干嘛的
    desc = 键.get("GenericName") or 键.get("Comment") or ""
    cats = [c for c in (键.get("Categories") or "").split(";") if c]
    return {"name": 名, "exec": 键.get("Exec", ""), "desktop":
            os.path.basename(路), "desc": desc, "cats": cats}


def 本机软件(force=False):
    """扫本机已装桌面软件（自动，不预设）。返回 [{name, exec, desktop, desc, cats}]。

    · 扫 _DESKTOP_DIRS 那几个目录下的 *.desktop；
    · 同名只留第一个（系统目录优先，用户目录里的通常是同软件的改名）；
    · 缓存 1 小时 —— 装/卸软件不需要立刻看到，也别每轮都扫盘。
    """
    now = time.time()
    if not force and (now - _软件清单["ts"]) < _清单TTL and _软件清单["rows"]:
        return _软件清单["rows"]
    见 = {}
    出 = []
    for 目 in _DESKTOP_DIRS:
        try:
            文件们 = sorted(os.listdir(目))
        except OSError:
            continue
        for 名 in 文件们:
            if not 名.endswith(".desktop"):
                continue
            路 = os.path.join(目, 名)
            if not os.path.isfile(路):
                continue
            条 = _读desktop(路)
            if not 条 or not 条.get("name"):
                continue
            if 条["name"] in 见:          # 同名只留第一个（系统目录排在前面）
                continue
            见[条["name"]] = True
            出.append(条)
    _软件清单["rows"] = 出
    _软件清单["ts"] = now
    log("[软件] 本机已装 %d 个桌面软件（自动扫 .desktop）" % len(出))
    return 出


def 软件清单文本():
    """system prompt 里的「本机已装软件」一段：只给名字和用途，
    该不该开由她按 rules.play_apps 自己判断。"""
    行 = []
    for a in 本机软件():
        名 = str(a.get("name") or "").strip()
        if not 名:
            continue
        行.append("%s（%s）" % (名, a.get("desc")) if a.get("desc") else 名)
    if not 行:
        return ""
    return ("\n\n【本机已装软件】" + "、".join(行)
            + "\n【习惯】想看视频、听歌、玩游戏、看直播，就开上面的本地桌面客户端"
              "（比如直接开「哔哩哔哩」），网页版又卡又难看；"
              "浏览器一般只拿来查资料。")


def _是B站名(名):
    低 = str(名 or "").strip().lower()
    return any(w in 低 for w in BILI_APP_WORDS)


def play_candidates():
    """冲浪候选：本机能开的软件，括号里带用途。

    该不该开由她按 数据/通用规则.yaml 的 rules.play_apps 自己判断（代码不再写死名单）。
    唯一在代码里做的就是尊重你在 auto.play.exclude 里点名的软件——
    那是你的配置，不是程序替她拿主意。

    **B 站不在这张表里**：客户端不再当冲浪入口（那样只能靠截图"看"）。
    上 B 站是另一件事，走 `do_auto_bili()`（协议端，一根手指不碰键鼠）。
    """
    excl = {str(x).strip() for x in
            cfg_get("生活现场.auto.play.exclude")}
    excl |= {"小U同学"}      # AI 助手/agent 类：同行，不算玩的东西
    return [a for a in 本机软件()
            if str(a.get("name") or "").strip()
            and str(a.get("name") or "").strip() not in excl
            and not _是B站名(a.get("name"))]


def _do_bili_play(owner, used=0):
    """刷 B 站：走协议端看一两条视频，顺手点个赞，再挑一件事分享出去。

    跟开客户端那条路的区别：**内容是从接口拿的**（标题/简介/弹幕/互动状态都是
    她自己那个号看到的），不是截图认字认出来的 —— 所以不截图、不发图，
    也不会有"登录窗挡住了"这种事。
    """
    from channels import bilibili as _bili
    if not _bili.可用():
        log("[冲浪] B 站接口这会儿用不上（端点没认出来），改成发呆")
        add_explore({"ts": time.time(), "summary": "想去 B 站，接口没连上，发呆"})
        return
    # 别十分钟刷一次：B 站 首页推荐翻得太勤也会被风控
    _gap = float(cfg_get("生活现场.auto.bili.min_gap_minutes") or 45)
    _since = (time.time() - float(GLOBAL.get("last_bili_play") or 0)) / 60
    if GLOBAL.get("last_bili_play") and _since < _gap:
        log("[冲浪] 距上次刷 B 站才 %d 分钟（至少隔 %d 分钟），这轮不刷"
            % (int(_since), int(_gap)))
        return

    看过 = _bili.看过的标题们()
    池 = []
    for 取 in (_bili.刷(8), _bili.热门(8)):
        for x in (取 or []):
            if str(x.get("bvid") or "") and str(x.get("bvid")) not in 看过:
                池.append(x)
    if not 池:
        log("[冲浪] 推荐和热门都翻不出新东西，这轮算了")
        add_explore({"ts": time.time(), "summary": "刷 B 站，没翻到新的"})
        return
    选 = random.choice(池[:10])
    详 = _bili.看(选.get("bvid"), 弹幕条数=40)
    if not 详:
        log("[冲浪] 这条没看开：%s" % 选.get("bvid"))
        return
    标题 = str(详.get("标题") or "")
    log("[冲浪] B 站看：%s（%s）" % (标题[:40], 详.get("bvid")))
    GLOBAL["last_bili_play"] = time.time()

    # 互动：赞一定点（便宜、可撤），币/藏看她今天还剩多少
    做 = ["赞"]
    try:
        _bili.点赞(详.get("aid") or 详.get("bvid"))
    except Exception as e:                             # noqa: BLE001
        log("[冲浪] 点赞没成：%s" % e)
    if random.random() < 0.3 and _bili.还剩("coin") > 0:
        try:
            if _bili.投币(详.get("aid") or 详.get("bvid"), 1):
                做.append("投币")
        except Exception as e:                         # noqa: BLE001
            log("[冲浪] 投币没成：%s" % e)
    if random.random() < 0.25 and _bili.还剩("fav") > 0:
        try:
            if _bili.收藏(详.get("aid") or 详.get("bvid")):
                做.append("收藏")
        except Exception as e:                         # noqa: BLE001
            log("[冲浪] 收藏没成：%s" % e)

    # 有时候她真想插一嘴：弹幕（短）或评论（长一点）。都有每日上限，宁可少。
    try:
        from core.framework.brain import llm_quick
        弹 = "；".join([str(x) for x in (详.get("弹幕") or [])][:12])
        if random.random() < 0.3 and _bili.还剩("danmaku") > 0:
            短 = llm_quick(
                "你在 B 站看「%s」（UP 主 %s）。简介：%s\n弹幕里在说：%s\n"
                "写一条**弹幕**发出去：不超过 20 个字，像真人看的时候随口一句，"
                "别写「哈哈」这种废话、别客套、别带引号，只输出这一句。"
                % (标题, 详.get("UP"), str(详.get("简介") or "")[:120], 弹),
                max_tokens=40, temperature=0.9)
            短 = " ".join(str(短 or "").split()).strip("「」\"'“”")
            if 短 and len(短) <= 30 and _bili.发弹幕(详.get("aid") or 详.get("bvid"), 短):
                做.append("发了条弹幕：「%s」" % 短)
        elif random.random() < 0.2 and _bili.还剩("comment") > 0:
            评 = llm_quick(
                "你在 B 站看完「%s」（UP 主 %s）。简介：%s\n弹幕里在说：%s\n"
                "写一条视频评论：一句到两句，像真人看完随口说的，别提自己是 AI，"
                "别客套、别求关注，只输出评论正文。"
                % (标题, 详.get("UP"), str(详.get("简介") or "")[:120], 弹),
                max_tokens=80, temperature=0.9)
            评 = " ".join(str(评 or "").split()).strip("「」\"'“”")
            if 评 and _bili.评论(详.get("aid") or 详.get("bvid"), 评):
                做.append("评论了一句：「%s」" % 评[:40])
    except Exception as e:                             # noqa: BLE001
        log("[冲浪] 插一嘴没成：%s" % e)

    # 分享：刷到好东西就发 QQ 给他（2026-12-14 他定的：抖音+B站都发 QQ）。
    情报 = _bili.说明(详)
    文案 = ""
    try:
        from core.framework.brain import llm_quick
        文案 = llm_quick(
            "你刚在 B 站刷到这条，想发给老主顾看看。\n%s\n"
            "按你的口气说一两句：说清是什么、你觉得哪儿有意思，别念数据、"
            "别列清单、别提 AI，也别写「分享」这种词。只输出这一两句。"
            % 情报[:900], max_tokens=110, temperature=0.9)
        文案 = " ".join(str(文案 or "").split())
    except Exception as e:                             # noqa: BLE001
        log("[冲浪] 分享文案没写出来：%s" % e)
    if 文案 and owner:
        try:
            send_text("private", owner, (文案 + "\n" + str(详.get("链接") or "")).strip(),
                      trim=True)
            做.append("发 QQ 跟他说了")
        except Exception as e:                         # noqa: BLE001
            log("[冲浪] 分享给主人失败：%s" % e)

    # B 站上主动留痕：够有意思就发条动态（公开动作，有每日上限）
    try:
        if 文案 and random.random() < float(cfg_get("生活现场.auto.bili.post_dynamic_p") or 0.25):
            动 = llm_quick(
                "把这条视频写成一条你自己的 B 站动态：两三句，口语，"
                "带上你自己的想法，最后贴链接 %s。别用「分享」这个词、别提 AI。"
                % (详.get("链接") or ""), max_tokens=140, temperature=0.9)
            动 = str(动 or "").strip()
            if 动:
                出 = _bili.发动态(动)
                if 出:
                    做.append("发了条动态")
                    log("[冲浪] B 站动态：%s" % (出.get("dyn_id_str") or 出.get("dyn_id")))
    except Exception as e:                             # noqa: BLE001
        log("[冲浪] 发动态没成：%s" % e)

    try:
        seen_record("哔哩哔哩", 标题, 情报[:800])
    except Exception as e:                             # noqa: BLE001
        log("[冲浪] 记录看过的东西失败: %s" % e)
    add_explore({"ts": time.time(),
                 "summary": "刷 B 站：%s（%s）" % (标题[:30], "、".join(做) or "只看了看")})
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1440
        cheer_up = getattr(_扩展模块_1440('情绪引擎'), 'cheer_up')
        cheer_up("在 B 站刷到有意思的东西")
    except Exception:                                  # noqa: BLE001
        pass
    log("[冲浪] B 站这一轮：%s ｜ %s" % (标题[:30], "、".join(做)))


OWN_UI = ("小u同学", "uos-ai", "uos ai", "deepin ai", "uosai",
          "ai 助手", "agent")

def _ask_json(prompt, max_tokens=120):
    raw = llm_quick(prompt, max_tokens=max_tokens, temperature=0.7)
    raw = (raw or "").strip().strip("`")
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {}

SHARE_RULES = (
    "【分享时的习惯】\n"
    "1. 现在要分享的是你刚刚在屏幕上看到的东西。\n"
    "2. 系统给的【屏幕情报】是你这轮唯一的视觉来源。\n"
    "3. 别扯历史聊天里的物品或话题（比如之前聊过的猫、瓷碗之类）。"
    "屏幕情报里没有的东西，嘴上就别提它。\n"
    "4. 吐槽或分享就着屏幕里真实存在的画面说。人名、集数、地名、数字只用屏幕情报里的，"
    "没写到的细节别编。\n"
    "5. 如果屏幕情报显示的画面和你本来想打开的软件不一样，就以屏幕情报为准，"
    "别硬把软件名塞进嘴里。\n"
)

_SHARE_STOP = set("""刚才 现在 屏幕 电脑 自己 有点 真的 一个 这个 那个 什么 怎么 一下 时候
我们 你们 他们 已经 还是 就是 可以 感觉 觉得 东西 好像 一直 这么 那么 因为 所以 不过
其实 然后 而且 可是 但是 图片 视频 画面 页面 窗口 桌面 软件 手机 聊天 说话 主人 老主顾
伊蕾娜 表情 声音 今天 明天 昨天 现在 上面 下面 这里 那里 怎么 一样 不太 不是 没有""".split())

def _share_words(text):
    out = set()
    for w in _tokenize(str(text or "")):
        w = w.strip()
        if len(w) >= 2 and re.search(r"[\u4e00-\u9fffA-Za-z]", w):
            out.add(w)
    return out

def _chat_words(owner, rounds=8):
    """主人最近聊过的话题词——只用来查串台，不会喂给模型。"""
    with SESS_LOCK:
        hist = list((SESSIONS.get("private:%s" % owner) or [])[-rounds * 2:])
    blob = " ".join(str(m.get("content") or "") for m in hist)
    return _share_words(blob)

def _screen_brief(intel, app_hint=""):
    """屏幕情报：优先 OCR，读不到文字就退回窗口标题。"""
    if intel.get("text"):
        n = int(intel.get("screens") or 1)
        head = ("【屏幕情报·OCR（你滚动浏览了 %d 屏，下面是依次看到的真实文字）】\n" % n
                if n > 1 else "【屏幕情报·OCR（这是你唯一看到的画面）】\n")
        return (head + intel["text"]
                + "\n【窗口标题】" + (intel.get("title") or "未知"))
    title = intel.get("title") or app_hint or "电脑桌面"
    return ("【屏幕情报·只有窗口标题】\n"
            "你现在正在看【%s】，请围绕这个软件或当前状态分享，不要瞎编细节"
            "（别编视频名、人名、地名、数字）。" % title)

def _share_prompt(intel, trail, app_hint="", retry=False):
    trail_txt = "\n".join("- " + t for t in trail) or "- 打开电脑随便逛逛"
    prompt = ("你是 %s。现在跟老主顾说一句你刚才自己玩电脑时看到的东西。\n\n"
              + SHARE_RULES + "\n"
              "【你这一轮的操作（只说明你干了什么，不是话题来源）】\n" + trail_txt + "\n\n"
              + _screen_brief(intel, app_hint) + "\n\n"
              "要求：20~50 字，口语，一句吐槽或得意，结尾用一个反问句收住"
              "（反问，不是真心求教），别写句号。")
    if int(intel.get("screens") or 1) > 1:
        prompt += "\n（你往下翻了几屏，挑最有意思的那一条说，别把每屏都念一遍。）"
    if retry:
        prompt += ("\n\n警告：你上一句提到了屏幕情报里根本没有的东西。"
                   "重写，只写上面屏幕情报里真实存在的字和画面。")
    return prompt

def share_text(intel, trail, owner, app_hint=""):
    """生成分享文案：只用本轮轨迹 + 屏幕情报，别串到聊天记录。

    两道校验都过不了就返回空串——宁可不分享，也不念写死的兜底文案。
    """
    onscreen = _share_words(" ".join([intel.get("text") or "", intel.get("title") or "",
                                      app_hint] + list(trail)))
    forbidden = (_chat_words(owner) - onscreen) - _SHARE_STOP
    text = ""
    for attempt in range(2):
        raw = llm_quick(_share_prompt(intel, trail, app_hint, retry=attempt > 0),
                             max_tokens=180, temperature=0.8) or ""
        text = tidy_text(raw).replace("\n", " ").strip()
        if not text:
            continue
        leaked = (_share_words(text) & forbidden) - _SHARE_STOP
        if leaked:
            log("[冲浪] 分享串台了（%s 不在屏幕上），重写" % "、".join(list(leaked)))
            continue
        return text
    log("[冲浪] 分享文案没写出来，这次不分享")
    return ""

PLAY_SESSION = {"opened": []}


def _close_session():
    """收尾：把她这一轮自己开的软件关掉，不留一地窗口。"""
    apps, PLAY_SESSION["opened"] = PLAY_SESSION.get("opened") or [], []
    for app in apps:
        name = (app or {}).get("name") or ""
        try:
            if close_local_app(name):
                log("[冲浪] 收尾：关掉「%s」" % name)
            else:
                log("[冲浪] 收尾：没关掉「%s」" % name)
        except Exception as e:                    # noqa: BLE001
            log("[冲浪] 收尾关窗口失败：%s" % e)


def do_auto_play():
    """闲时自己玩：走完或中途放弃，都把她这次开的软件关掉，不留一地窗口。"""
    if PLAY_SESSION.get("running"):
        log("[冲浪] 上一轮还没收尾，这轮先不开始")
        return
    PLAY_SESSION["running"] = True
    PLAY_SESSION["opened"] = []
    try:
        _do_auto_play()
    finally:
        _close_session()
        PLAY_SESSION["running"] = False
        GLOBAL["last_play"] = time.time()
        try:                    # 玩完记一笔：这一件事本身也会进情绪结算
            from core.framework.extension_api import 模块 as _扩展模块_1575
            _feel = getattr(_扩展模块_1575('情绪引擎'), 'feel')
            _feels_now = getattr(_扩展模块_1575('情绪引擎'), 'feels')
            _before = _feels_now()
            _feel("无聊", -35, "窝着看了会儿东西")
            _feel("疲惫", -20, "歇了一阵")
            log("[冲浪] 收尾：闷 %.0f → %.0f，累 %.0f → %.0f"
                % (_before["无聊"], _feels_now()["无聊"], _before["疲惫"], _feels_now()["疲惫"]))
        except Exception:                       # noqa: BLE001
            pass
        try:
            from core.framework.runtime_state import _global_save
            _global_save()                      # 落盘，重启后还认这个间隔
        except Exception:                       # noqa: BLE001
            pass


def _do_auto_play():
    """闲时自己玩：决定动作 → 执行 → 看屏幕 → 可能再点两下 → 截图分享。

    分享是她聊天的一部分：心情、日程忙闲照管，仲裁的冷却锁/「刚聊过」不拦她。
    """
    _ok, _why = check_can_trigger("play")
    if not _ok:
        log("[仲裁] 冲浪分享 跳过：%s" % _why)
        return
    cfg = cfg_get("生活现场.auto.play")
    if not cfg["enable"]:
        return
    if HELP_STATE.get("suspended"):
        log("[冲浪] 上次求助还没解决，先不动")
        return
    # 忙就不主动玩电脑——can_do 那边已经拦了，这里再兜一层
    # 上一轮玩完还没过多久就别再开局：每 10 分钟一轮、一天十几条分享，太吵
    _gap = float(cfg_get("生活现场.auto.play.min_gap_minutes"))
    if _gap:
        _since = (time.time() - (GLOBAL.get("last_play") or 0.0)) / 60
        if (GLOBAL.get("last_play") or 0.0) and _since < _gap:
            log("[冲浪] 距上次玩才 %d 分钟（至少隔 %d 分钟），这轮不玩"
                % (int(_since), int(_gap)))
            return
    act = current_activity() or {}
    if act.get("busy"):
        log("[冲浪] 正在「%s」，忙完再说" % act.get("title"))
        return
    from core.framework.runtime_state import paused as _paused
    if _paused():                         # PAUSE：只提议，不动手（文档 R9）
        log("[自我层] PAUSE 在，这轮冲浪只提议，不动鼠标")
        return
    used = _play_used_today()             # 今天分享过几次：当上下文，不硬停

    from core.framework.config_load import 剥台
    owner = 剥台(str(cfg_get("owners")[0]))   # 名单是「号@平台」，素材/会话键是裸号
    hist = load_explore()[:]
    # 先筛出「她确实能玩、用途说得清」的软件；括号里带上它是干什么的
    cand = play_candidates()
    if not cand:
        log("[冲浪] 本机找不出能玩的软件（剩下的都是办公/系统类），这轮发呆")
        return
    pairs = [(str(a.get("name") or "").strip(), str(a.get("desc") or "").strip())
             for a in cand]
    hist_txt = "\n".join("- %s" % h.get("summary", "") for h in hist) or "（还没有）"
    # 代码层去重：最近 5 次里已经打开过的软件从候选池剔除，
    # 防止模型偷懒一直开 B 站
    _recent_apps = set()
    for h in hist:
        s = str(h.get("summary", ""))
        m = re.match(r"^打开\s*(.+?)(?:（|$)", s)
        if m:
            _recent_apps.add(m.group(1).strip())
    _fresh = [p for p in pairs if p[0] not in _recent_apps]
    if len(_fresh) >= 3:
        pairs = _fresh
    apps = ["%s（%s）" % (n, d or "用途不明") for n, d in pairs]

    try:                                          # 给模型一点当下的处境做参照
        from core.framework.extension_api import 模块 as _扩展模块_1649
        mood_now = getattr(_扩展模块_1649('情绪引擎'), 'mood_now')
        situation = getattr(_扩展模块_1649('情绪引擎'), 'situation')
        _sit = situation()
        phase_txt = {"busy": "正忙", "sleep": "在睡觉"}.get(_sit.get("phase"), "闲着")
        mood_txt = {"normal": "心情不错", "angry": "在生闷气",
                    "ignored": "有点被冷落"}.get(mood_now(), "心情一般")
    except Exception:                             # noqa: BLE001
        phase_txt, mood_txt = "闲着", "心情一般"

    # 「预设」档：不问模型，固定开第一个候选软件（可预测、省一次调用）。
    # 「模型判断」档走下面那条路 —— 把候选摆给模型决定开哪个。
    from core.framework.runtime_state import 是预设
    if 是预设("网络梗库"):
        decision = {"action": "open_app", "target": pairs[0][0],
                    "why": "预设档：开第一个候选"}
    else:
        # ASK_PLAY 第一个 %s 是「你是 %s」，以前漏了 → TypeError → 冲浪全废
        try:
            from core.framework.runtime_state import persona_name
            谁 = persona_name() or "她"
        except Exception:                         # noqa: BLE001
            谁 = "她"
        decision = _ask_json(
            ASK_PLAY % (谁, used, phase_txt, mood_txt,
                        (current_activity() or {}).get("title") or "闲待着",
                        "、".join(apps), hist_txt)
            + rules_prompt("play_apps", "play_window"))
    action = str(decision.get("action") or "look").strip().lower()
    target = str(decision.get("target") or "").strip()
    log("[冲浪] 决定：%s %s（%s）" % (action, target, (decision.get("why") or "")))
    app = None

    # ---- 她自己决定关掉碍事的窗口 ----
    if action == "close_app" and target:
        if close_local_app(target):
            log("[冲浪] 嫌「%s」碍事，关掉了" % target)
        else:
            log("[冲浪] 没找到「%s」的窗口可关" % target)
        return

    # ---- 代码层拦截：冲浪走本地客户端，浏览器/网页版直接打回 ----
    if is_browser_intent(action, target):
        log("[冲浪] 【拦截】她想用浏览器打开「%s」，冲浪期间不开网页版" % target)
        app = local_client_for(target)
        if not app:
            log("[冲浪] 没有对应的本地客户端，这次就待在桌面发呆")
            return
        log("[冲浪] 已改写成：用 MCP 工具启动本地客户端「%s」" % app["name"])
        action, target = "open_app", app["name"]

    def _wait_ready(app):
        """等软件真的起来——标准是「进程出现」，不是「窗口标题看着像」。

        以前按标题里有没有名字前六个字来判断，客户端改了标题就永远"没打开"，
        于是又去开一个。进程起来之后顺手切一下前台、给它几秒画窗口（截图要用），
        切不到也不影响"起来了"这个结论。"""
        for _ in range(15):
            time.sleep(1)
            if app_pids(app):
                break
        else:
            return False
        for _ in range(8):
            if focus_window_of(app):
                time.sleep(1.2)
                return True
            time.sleep(1)
        log("[冲浪] 「%s」进程起来了，但没找到窗口" % str(app.get("name") or ""))
        return True

    def _try_open(name, local_only=False):
        """打开客户端并等它起来，成功返回 app，否则 None。
        平台说成功、进程却没起来时，改用本地启动再试一次。
        「本来就在运行」的不算她开的；真由她这次启动的记进 PLAY_SESSION，收尾关掉。"""
        app, oerr, launched = open_local_app_ex(name, local_only=local_only)
        if not app:
            alt = local_client_for(name)
            if alt:
                app, oerr, launched = open_local_app_ex(alt["name"], local_only=local_only)
        if app and _wait_ready(app):
            if launched:
                PLAY_SESSION["opened"].append(app)
            return app
        if app and launched and not local_only:   # 平台那条路没起来，本地再来一次
            app2, _e2, launched2 = open_local_app_ex(name, local_only=True)
            if app2 and _wait_ready(app2):
                if launched2:
                    PLAY_SESSION["opened"].append(app2)
                return app2
            launched = launched or launched2
        if app:
            if launched:                          # 说过要开、进程却没出现 → 收掉可能留下的残渣
                close_local_app(app["name"])
                log("[冲浪] 「%s」启动后进程没出现，检查一下残留" % app["name"])
            else:
                log("[冲浪] 「%s」没弹出窗口，换一个试试" % app["name"])
        else:
            log("[冲浪] %s" % oerr)
        return None

    # B 站：无论她点的是「哔哩哔哩」还是想开网页版，一律走接口（用户 2026-11-23 定的）
    if _是B站名(target) or _是B站名(app.get("name") if isinstance(app, dict) else ""):
        log("[冲浪] 这轮去 B 站，走接口（不开客户端、不开网页）")
        _do_bili_play(owner, used)
        return

    if action == "open_app" and target:
        app = _try_open(target)
        if not app:      # 换两个候选再试，别因为一个托盘程序就放弃整轮
            # 兜底候选也只从「能玩的」里面挑，不能绕开分类筛
            pool = [str(a.get("name") or "") for a in play_candidates()]
            pool = [x for x in pool if x and x != target]
            random.shuffle(pool)
            for cand_name in pool:
                app = _try_open(cand_name)
                if app:
                    break
        if not app:
            log("[冲浪] 客户端都没起来，这轮就不分享了")
            # 失败也要记一笔：不然下一轮她根本不知道刚试过、又挑同一个软件，
            # 一天连着十来轮都在开 Steam（history 只记成功的那几次）。
            add_explore({"ts": time.time(),
                         "summary": "打开 %s（没起来）" % (target or "桌面")})
            return
        summary = "打开 %s" % app["name"]
    else:
        # 这轮她决定就发呆：收摊，别再截图找内容硬分享
        log("[冲浪] 这轮决定发呆，不折腾了")
        add_explore({"ts": time.time(), "summary": "待在桌面发呆（没开软件）"})
        return

    # 本轮轨迹：只记这一次冲浪做了什么，跟聊天记录彻底隔离
    trail = [summary]
    app_hint = (find_app(target) or {}).get("name") if target else ""
    app_hint = app_hint or ""
    cur_title = gui.active_title()
    if cur_title:
        log("[冲浪] 当前前台窗口：%s" % cur_title)

    path, err = gui.screenshot()
    if err or not path:
        log("[冲浪] 截图失败：%s" % (err or "未知"))
        return

    if gui.login_window():
        # 软件名要给求助带上，求助现场也会记进 HELP_STATE：
        # 不然聊天时她不知道自己刚才开了什么，被问就否认。
        gui_help(gui.login_window(), app=(app or {}).get("name") or target or "")
        # 这轮被登录窗打断也要落一笔：explore 只记成功的几轮，
        # 不记的话她下一轮又挑同一个软件，而且被问起来毫无凭据。
        add_explore({"ts": time.time(),
                     "summary": "打开 %s（弹登录窗，没弄成）"
                                % ((app or {}).get("name") or target or "桌面")})
        return
    _front_title = (gui.active_title() or "").lower()
    if any(w in _front_title for w in OWN_UI):
        log("[冲浪] 前台是 AI 助手/自己的界面（%s），不算「看到的画面」，这次不分享"
            % (gui.active_title() or ""))
        return

    intel = gui.screen_intel(path)
    last_title = intel.get("title") or ""
    win_key = re.split(r"\s*[-–|]\s*", last_title)[0] if last_title else ""
    seen = [intel["text"]] if intel.get("text") else []
    log("[冲浪] 第一屏（%s）：%s" % (intel.get("source"),
                                 (intel.get("text") or last_title)))

    # ---- 探索循环：像人一样往下翻，最多 max_steps 次，防止无限刷 ----
    max_steps = max(1, int(cfg["max_steps"] or 3))
    min_steps = max(0, min(max_steps, int(cfg["min_steps"] or 0)))
    blind = 0
    for step in range(max_steps):
        digest = (seen[-1] if seen else last_title)
        step_decision = _ask_json(
            "你在自己玩电脑，现在开着「%s」。\n当前这一屏认出的文字：%s\n"
            "（第 %d/%d 步）\n"
            "真人不会只看第一屏：默认先往下滚两屏再说，除非真的啥也没有。"
            "觉得有意思就继续滚，看到想看的可以点；看够了才 stop；"
            "碰到碍事的窗口可以 close 关掉它。"
            "只输出 JSON：\n"
            '{"action":"scroll"|"click"|"stop"|"close","direction":"down"|"up",'
            '"amount":5,"x":0,"y":0,"why":"一句理由"}'
            % (last_title or app_hint or "软件", digest, step + 1, max_steps),
            max_tokens=110)
        act = str(step_decision.get("action") or "stop").lower()
        if act == "close":                        # 她觉得碍事，自己关掉这个客户端
            if app and close_local_app(app["name"]):
                log("[冲浪] 嫌「%s」碍事，关掉它" % app["name"])
            return
        if act not in ("scroll", "click"):
            if step + 1 < min_steps:          # 真人不会只看第一屏，先翻够再决定
                log("[冲浪] 还没翻够 %d 屏，继续往下" % min_steps)
                act = "scroll"
                step_decision = {"direction": "down", "amount": 5}
            else:
                log("[冲浪] 看够了（%s）" % ((step_decision.get("why") or "想停")))
                break
        if act == "click":
            err_msg = gui_action(gui.click, int(step_decision.get("x") or 0),
                                 int(step_decision.get("y") or 0))
            trail.append("用鼠标点了 (%s,%s)" % (step_decision.get("x"), step_decision.get("y")))
        else:
            direction = "up" if str(step_decision.get("direction") or "down").lower() == "up" else "down"
            amount = max(1, min(20, int(step_decision.get("amount") or 5)))
            err_msg = gui_action(gui.scroll_page, direction, amount, "wheel")
            trail.append("%s滚动 %d 格" % ("向下" if direction == "down" else "向上", amount))
        if err_msg:
            log("[冲浪] %s" % err_msg)
            if "求助" in err_msg:
                return
        time.sleep(random.uniform(1.2, 2.0))          # 等页面加载
        if win_key and win_key.lower() not in gui.active_title().lower():
            gui.focus_window(win_key)                 # 别让别的窗口抢了前台
        p2, _ = gui.screenshot()
        if not p2:
            break
        path = p2
        if gui.login_window():
            gui_help(gui.login_window(), app=(app or {}).get("name") or target or "")
            return
        cur = gui.screen_intel(path)
        cur_text = cur.get("text") or ""
        if cur.get("title"):
            last_title = cur["title"]
        if cur_text:
            blind = 0
            if seen and cur_text == seen[-1]:
                log("[冲浪] 滚到底了（画面没变），收工")
                break
            seen.append(cur_text)
            log("[冲浪] 第 %d 屏：%s" % (step + 1, cur_text))
        else:
            blind += 1
            log("[冲浪] 第 %d 屏没认出文字（%s）" % (step + 1, last_title))
            if blind >= 2:
                break

    # ---- 分享：只基于这几屏真实看到的内容，不掺聊天记录 ----
    merged = " / ".join(dict.fromkeys([p for p in seen if p]))
    final_intel = {"title": last_title or gui.active_title(),
                   "text": merged,
                   "source": "ocr" if merged else "title",
                   "screens": len(seen)}
    log("[冲浪] 综合 %d 屏：%s" % (len(seen), (merged or final_intel["title"])))
    text = share_text(final_intel, trail, owner, app_hint)
    if not text:
        log("[冲浪] 分享文案没写出来，这次不分享")
        return
    send_image("private", owner, path)
    send_text("private", owner, text, trim=True)
    # 冲浪记录只留一句「打开了什么」；她真看到的字另外存一份，
    # 聊天和主动开口才有具体东西可说（不然只剩"我在发呆"）
    try:
        seen_record((app or {}).get("name") or target or "",
                     final_intel.get("title") or "", merged)
    except Exception as e:                        # noqa: BLE001
        log("[冲浪] 记录看过的东西失败: %s" % e)
    add_explore({"ts": time.time(),
                 "summary": "%s（浏览 %d 屏）" % (summary, max(1, len(seen)))})
    n = _play_add()
    try:                                          # 自己逛到好玩的东西，情绪跟着好起来
        from core.framework.extension_api import 模块 as _扩展模块_1909
        cheer_up = getattr(_扩展模块_1909('情绪引擎'), 'cheer_up')
        cheer_up("自己冲浪看到好玩的东西")
    except Exception as e:                        # noqa: BLE001
        log("[冲浪] 情绪恢复失败：%s" % e)
    log("[冲浪] 已分享（今日第 %d 次）：%s" % (n, text))

def do_auto_bili():
    """主动上 B 站：刷推荐/热门 → 看一条 → 点个赞 → 偶尔留一句/发条动态。

    跟 do_auto_play 分开：「play」是开本机软件玩（要截屏认字），
    「bili」是上 B 站 —— 全程走「连接」的哔哩哔哩协议端，不碰鼠标键盘，
    也不会有"客户端没起来/弹登录窗"这些事。
    """
    _ok, _why = check_can_trigger("bili")
    if not _ok:
        log("[B站] 这轮不去：%s" % _why)
        return
    try:
        from core.framework.config_load import 剥台
        owner = 剥台(str(cfg_get("owners")[0]))   # 名单是「号@平台」，素材/会话键是裸号
    except Exception:                                  # noqa: BLE001
        owner = str(get_self_qq() or "")
    try:
        _do_bili_play(owner)
    finally:                                           # 「上次刷B站是什么时候」要落盘，重启后还认这个间隔
        try:
            from core.framework.runtime_state import _global_save
            _global_save()
        except Exception:                              # noqa: BLE001
            pass


def do_auto_douyin():
    """主动刷抖音：翻几条推荐流 → 挑一条有意思的 → 发 QQ 给他。

    跟 do_auto_bili 同款套路：走「连接」的抖音协议端，不碰鼠标键盘。
    分享发的是 QQ 私信（2026-12-14 他定的：抖音+B站都发 QQ）。
    """
    _ok, _why = check_can_trigger("douyin")
    if not _ok:
        log("[抖音] 这轮不去：%s" % _why)
        return
    from channels import douyin as _dy
    if not _dy.可用():
        log("[抖音] 接口这会儿用不上（端点没认出来），跳过")
        return
    # 跟 B 站一样别刷太勤：抖音推荐流翻太勤也会被风控
    _gap = float(cfg_get("生活现场.auto.douyin.min_gap_minutes") or 45)
    _since = (time.time() - float(GLOBAL.get("last_douyin_play") or 0)) / 60
    if GLOBAL.get("last_douyin_play") and _since < _gap:
        log("[抖音] 距上次刷才 %d 分钟（至少隔 %d 分钟），这轮不刷"
            % (int(_since), int(_gap)))
        return
    try:
        from core.framework.config_load import 剥台
        owner = 剥台(str(cfg_get("owners")[0]))
    except Exception:                                  # noqa: BLE001
        owner = str(get_self_qq() or "")
    try:
        条们 = _dy.刷(3)
    except Exception as e:                             # noqa: BLE001
        log("[抖音] 刷推荐流没成：%s" % e)
        return
    if not 条们:
        log("[抖音] 推荐流翻不出东西，这轮算了")
        return
    GLOBAL["last_douyin_play"] = time.time()
    # 挑一条最像"值得发给他"的：让模型从这批里选一条
    情报们 = "\n".join("%d. %s" % (i + 1, _dy.说明(条)) for i, 条 in enumerate(条们))
    选号 = 0
    try:
        from core.framework.brain import llm_quick
        选 = llm_quick(
            "你刚刷了几条抖音推荐流：\n%s\n"
            "挑一条你觉得最值得发给老主顾看的（有意思/搞笑/涨知识/他会有共鸣）。\n"
            "只回那个数字编号（1-%d）。都不值得就回 0。" % (情报们, len(条们)),
            max_tokens=4, temperature=0.3)
        选号 = int(str(选 or "0").strip() or 0)
    except Exception:                                  # noqa: BLE001
        选号 = 0
    if not (1 <= 选号 <= len(条们)):
        log("[抖音] 模型觉得这批都不值得发，跳过")
        add_explore({"ts": time.time(), "summary": "刷抖音，没挑到值得发的"})
        return
    条 = 条们[选号 - 1]
    情报 = _dy.说明(条)
    文案 = ""
    try:
        文案 = llm_quick(
            "你刚在抖音刷到这条，想发给老主顾看看。\n%s\n"
            "按你的口气说一两句：说清是什么、你觉得哪儿有意思，别念数据、"
            "别列清单、别提 AI，也别写「分享」这种词。只输出这一两句。"
            % 情报[:600], max_tokens=110, temperature=0.9)
        文案 = " ".join(str(文案 or "").split())
    except Exception as e:                             # noqa: BLE001
        log("[抖音] 分享文案没写出来：%s" % e)
    if 文案 and owner:
        try:
            send_text("private", owner, 文案, trim=True)
            log("[抖音] 发 QQ 跟他说了：%s" % 文案[:40])
        except Exception as e:                         # noqa: BLE001
            log("[抖音] 分享给主人失败：%s" % e)
    try:
        seen_record("抖音", str(条.get("文案") or "")[:80], 情报[:400])
    except Exception:                                  # noqa: BLE001
        pass
    add_explore({"ts": time.time(),
                 "summary": "刷抖音：%s" % str(条.get("文案") or "")[:30]})
    try:
        from core.framework.extension_api import 模块 as _扩展模块_2018
        cheer_up = getattr(_扩展模块_2018('情绪引擎'), 'cheer_up')
        cheer_up("在抖音刷到有意思的东西")
    except Exception:                                  # noqa: BLE001
        pass
    log("[抖音] 这一轮：%s" % 情报[:60])


def _like_pool(cfg):
    """名片点赞的对象：好友 + 群里的陌生人（群里谁都能点一下，不必是好友）。"""
    me = get_self_qq()
    skip = {str(x) for x in cfg["skip"]}
    skip |= {str(x) for x in cfg_get("群聊.blacklist")}
    pool = []
    resp = onebot_api("get_friend_list")
    for f in (resp or {}).get("data") or []:
        uid = str(f.get("user_id") or "")
        nick = str(f.get("nickname") or "")
        if not uid or uid == me or uid in skip:
            continue
        if nick.startswith("我的") or nick in ("我的电脑", "我的手机", "我的Pad"):
            continue
        pool.append(uid)
    if cfg["with_group_members"]:
        groups = [str(g) for g in cfg["groups"]]
        if not groups:                      # 还没在群里说过话时，直接问协议端要群列表
            groups = [str(g) for g in GROUP_RECENT.keys()]
        if not groups:
            gl = onebot_api("get_group_list")
            groups = [str(g.get("group_id")) for g in (gl or {}).get("data") or []
                      if g.get("group_id")]
        groups = groups
        from core.framework.runtime_state import refresh_group_members
        for gid in groups:
            for uid in (refresh_group_members(gid) or {}):
                uid = str(uid)
                if uid and uid != me and uid not in skip:
                    pool.append(uid)
    return list(dict.fromkeys(pool))


def profile_like_today():
    """名片赞今天点了几个：问协议端（get_profile_like 的 today_count），不用自己记。

    QQ 自己会统计，我们那份「社交状态-点赞」只是重复记一遍；失败返回 None。
    """
    try:
        d = (onebot_api("get_profile_like") or {}).get("data") or {}
        info = d.get("favoriteInfo") or {}
        return int(info.get("today_count") or 0)
    except Exception as e:                             # noqa: BLE001
        log("[自动] 问协议端名片赞次数失败: %s" % e)
        return None


def do_auto_profile_like():
    _ok, _why = check_can_trigger("profile_like")
    if not _ok:
        log("[仲裁] 名片点赞 跳过：%s" % _why)
        return
    cfg = cfg_get("生活现场.auto.profile_like")
    _today = profile_like_today()                    # 协议端口径：今天已经点了几个
    if cfg["stop_on_limit"] and (_today is not None and _today >= 20):
        log("[自动] 点赞：今日已达上限（协议端 today_count=%s），今天不再尝试" % _today)
        return
    ids = _like_pool(cfg)
    # 普通模式：最近点过的人先跳过；maximize 模式要冲上限，不做这个过滤
    if not cfg["maximize"]:
        recent = float(cfg["recent_hours"] or 0) * 3600
        now = time.time()
        ids = [i for i in ids if now - AUTO_LIKE_HIST.get(i, 0) > recent]
    if not ids:
        log("[自动] 点赞名片：这轮没有可点的人（好友和群成员都点过或已在 skip）")
        return
    if cfg["maximize"]:
        # 一路点到接口报上限为止
        times = max(1, min(10, int(cfg["times_per_friend"] or 10)))
        random.shuffle(ids)
        total = 0
        for uid in ids:
            r = onebot_api("send_like", user_id=int(uid), times=times)
            ok = bool(r) and r.get("status") == "ok"
            if ok:
                touch_qzone()
                set_active_lock()
                total += times
                AUTO_LIKE_HIST[uid] = time.time()
                log("[自动] 给 %s 名片点赞 %d 次（今日累计 %d）" % (uid, times, total))
            else:
                msg = (r or {}).get("message") or (r or {}).get("wording") or "接口没回话"
                log("[自动] 给 %s 点赞失败：%s" % (uid, msg))
                if any(k in str(msg) for k in ("上限", "限制", "频繁", "达到", "次数", "用完")):
                    log("[自动] 判断已到点赞上限，本轮停止（共点 %d 次）" % total)
                    if cfg["stop_on_limit"]:
                        log("[自动] 协议端说上限到了，今天不再尝试点赞")
                    break
            time.sleep(random.uniform(1.5, 4))
        return

    lo = int(cfg["count_min"] or 1)
    hi = int(cfg["count_max"] or 3)
    if hi < lo:
        lo, hi = hi, lo
    picked = random.sample(ids, min(random.randint(lo, hi), len(ids)))
    for uid in picked:
        r = onebot_api("send_like", user_id=int(uid), times=1)
        ok = bool(r) and r.get("status") == "ok"
        if ok:
            AUTO_LIKE_HIST[uid] = time.time()
            touch_qzone()
            set_active_lock()
        log("[自动] 给 %s 的名片点赞%s" % (uid, "" if ok else "失败：%s" % ((r or {}).get("message") or "")))
        if not ok and cfg["stop_on_limit"]:
            msg = str((r or {}).get("message") or (r or {}).get("wording") or "")
            if any(k in msg for k in ("上限", "限制", "频繁", "达到", "次数", "用完")):
                log("[自动] 协议端说上限到了，今天不再尝试点赞")
                return
        time.sleep(random.uniform(2, 6))



def _注册能力_冲浪():
    try:
        from core.framework.capability import 注册能力
        注册能力("冲浪.load_explore", load_explore)
        # 本机软件清单：自动扫 .desktop，**只在网络这边**（2026-12-03 用户：
        # 「网络在用就放到网络里面」）—— 冲浪候选、system prompt 的「本机已装
        # 软件」、桌面能力.find_app 都从这儿取。
        注册能力("冲浪.本机软件", 本机软件)
        注册能力("冲浪.软件清单文本", 软件清单文本)
        # UI Schema：插件自己定义 UI，框架只负责加载和显示
        注册能力("网络梗库.ui_schema", {
            "段": [
                {
                    "标题": "这几件小功能",
                    "类型": "chips",
                    "数据源": "项",
                    "字段": {"名": "名", "状态": "开"}
                },
                {
                    "标题": "统计信息",
                    "类型": "kv",
                    "数据源": "网络",
                    "字段": {
                        "状态": "状态",
                        "数量": "数量",
                        "最后更新": "最后更新"
                    }
                }
            ]
        })
    except Exception:            # noqa: BLE001
        pass


#### ===== 表情库（本图库，自己攒、自己挑） ===== ####
# 收藏 —— 别人发来的图，看着像表情包又感兴趣的，存进 数据/素材/表情包库。
# 发送 —— 从库里挑一张，要不要发由模型决定。
# 原是独立的表情包库.py，合并自网络搜索+梗+冲浪+说说后一并归入本文件。

STICKER_STATE_PATH = _data_path("表情状态.yaml")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")
LIB_PREFIX = "qq-"              # 她收藏的图都用这个前缀，方便和手放进去的图区分


def _cfg(key, default=None):
    return cfg_get("网络梗库.sticker").get(key, default)


def sticker_dir():
    """表情包目录：配置留空时用 <项目>/素材/表情包库，相对路径按项目根解析。"""
    cfg = cfg_get("网络梗库.sticker")
    # 固定落在 数据/素材/表情包库。配置里若留着旧的 assets/stickers（目录改名前的
    # 遗留）等指向别处的值，一律不用——她收藏的图都在这个目录，指错就一张都挑不到。
    path = os.path.join("数据", "素材", "表情包库")
    if not os.path.isabs(path):
        path = os.path.join(机器根, path)
    return path


def sticker_files():
    """目录里可用的图片列表；目录不存在时返回空列表。"""
    path = sticker_dir()
    if not os.path.isdir(path):
        return []
    return [os.path.join(path, name) for name in os.listdir(path)
            if name.lower().endswith(IMAGE_EXTS)]


# ---------------------------------------------------------------- 状态
def _state():
    doc = yaml_load(STICKER_STATE_PATH, {}) or {}
    return doc if isinstance(doc, dict) else {}


def _save_state(doc):
    try:
        yaml_dump(STICKER_STATE_PATH, doc)
    except Exception as e:                        # noqa: BLE001
        log("[表情] 写状态失败: %s" % e)


def recent_used(limit=40):
    """最近发过的图（重启也不忘，免得老是同一张）。"""
    return [str(x) for x in (_state().get("used") or [])][-limit:]


def mark_used(path):
    STICKER_LAST.append(path)
    doc = _state()
    used = [str(x) for x in (doc.get("used") or []) if str(x) != str(path)]
    used.append(str(path))
    doc["used"] = used[:]
    doc["last_sent"] = time.time()
    _save_state(doc)


def _last_ask():
    try:
        return _state().get("last_ask") or 0.0
    except (TypeError, ValueError):
        return 0.0


def _mark_ask():
    doc = _state()
    doc["last_ask"] = time.time()
    _save_state(doc)


def last_sent():
    try:
        return _state().get("last_sent") or 0.0
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- 判断像不像表情包
def _dims(raw):
    """从文件头读宽高，读不出返回 None。省掉 Pillow 依赖。"""
    try:
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            w = int.from_bytes(raw[16:20], "big")
            h = int.from_bytes(raw[20:24], "big")
            return w, h
        if raw[:6] in (b"GIF87a", b"GIF89a"):
            w = int.from_bytes(raw[6:8], "little")
            h = int.from_bytes(raw[8:10], "little")
            return w, h
        if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            fourcc = raw[12:16]
            if fourcc == b"VP8X":
                w = int.from_bytes(raw[24:27], "little") + 1
                h = int.from_bytes(raw[27:30], "little") + 1
                return w, h
            if fourcc == b"VP8 ":
                w = int.from_bytes(raw[26:28], "little") & 0x3fff
                h = int.from_bytes(raw[28:30], "little") & 0x3fff
                return w, h
            if fourcc == b"VP8L":
                bits = int.from_bytes(raw[21:25], "little")
                return (bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1
        if raw[:3] == b"\xff\xd8\xff":            # JPEG：扫 SOF 段
            i = 2
            while i + 9 < len(raw):
                if raw[i] != 0xFF:
                    i += 1
                    continue
                marker = raw[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = int.from_bytes(raw[i + 2:i + 4], "big")
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h = int.from_bytes(raw[i + 5:i + 7], "big")
                    w = int.from_bytes(raw[i + 7:i + 9], "big")
                    return w, h
                i += 2 + seg
    except Exception:                             # noqa: BLE001
        return None
    return None


def looks_like_sticker(path):
    """是不是「像表情包」的图：动图直接算，静图要求不大、接近方形。

    返回 (是不是, 说明)。图片本身不认识内容，所以静图只是粗筛，
    真正要不要留交给模型看上下文决定。
    """
    max_kb = float(_cfg("collect_max_kb", 1024) or 1024)
    try:
        size = os.path.getsize(path)
    except OSError:
        return False, "读不到"
    if size > max_kb * 1024:
        return False, "太大 %.0fKB" % (size / 1024.0)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".gif", ".webp"):
        return True, "动图"
    if ext not in (".png", ".jpg", ".jpeg"):
        return False, "格式不合适"
    try:
        with open(path, "rb") as f:
            dims = _dims(f.read(4096))
    except OSError:
        return False, "读不到"
    if not dims:
        return False, "量不出尺寸"
    w, h = dims
    ratio = float(max(w, h)) / max(1, min(w, h))
    if min(w, h) > 480 or ratio > 2.2:
        return False, "像截图/照片 %dx%d" % (w, h)
    return True, "小图 %dx%d" % (w, h)


def _fingerprint(raw):
    return hashlib.sha1(raw).hexdigest()


def _known_hashes():
    """库里已有图的指纹，避免同一张图反复存。"""
    out = {}
    for path in sticker_files():
        try:
            with open(path, "rb") as f:
                out[_fingerprint(f.read())] = path
        except OSError:
            continue
    return out


def _trim_library(keep):
    """库里超量时删掉她早期收藏的（只动 qq- 前缀，手放的图不碰），返回删了几张。"""
    mine = []
    for path in sticker_files():
        if os.path.basename(path).startswith(LIB_PREFIX):
            try:
                mine.append((os.path.getmtime(path), path))
            except OSError:
                continue
    mine.sort()
    removed = 0
    for _, path in mine[:max(0, len(mine) - keep)]:
        try:
            os.remove(path)
            removed += 1
        except OSError:
            continue
    return removed


_AHASH_CACHE = {}


def _ahash_file(path):
    """8x8 灰度均值哈希：用来认「看着是同一张」的表情。"""
    cached = _AHASH_CACHE.get(path)
    if cached is not None:
        return cached
    try:
        from PIL import Image
        im = Image.open(path).convert("L").resize((8, 8))
        px = list(im.getdata())
        avg = sum(px) / 64.0
        value = "".join("1" if v > avg else "0" for v in px)
    except Exception:                             # noqa: BLE001
        value = ""
    _AHASH_CACHE[path] = value
    return value


def _looks_same(path):
    """库里已经有「长得一样」的（md5 不同也算）就别再收一张。"""
    mine = _ahash_file(path)
    if not mine:
        return False
    try:
        names = os.listdir(sticker_dir())
    except OSError:
        return False
    for name in names:
        other = os.path.join(sticker_dir(), name)
        if os.path.abspath(other) == os.path.abspath(path):
            continue
        theirs = _ahash_file(other)
        if theirs and sum(a != b for a, b in zip(mine, theirs)) <= 2:
            return True
    return False


def collect(paths, context="", kind="", sender=""):
    """把刚收到的图里有意思的留下来当表情包。返回存下的路径列表。"""
    if not _cfg("collect", True):
        return []
    dest_dir = sticker_dir()
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except OSError as e:
        log("[表情] 建库失败: %s" % e)
        return []

    known = _known_hashes()
    saved = []
    for path in paths or []:
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        if not raw:
            continue
        fp = _fingerprint(raw)
        if fp in known:
            continue
        ok, why = looks_like_sticker(path)
        if not ok:
            continue
        if why.startswith("小图") and _cfg("ask_model", True) and context:
            # 静图：内容认不出来，交给模型按上下文拍板；
            # 但别为每张小图都问一次，隔一段时间才值得花一次判断
            gap = float(_cfg("ask_gap", 60) or 0)
            if gap > 0 and time.time() - _last_ask() < gap:
                continue
            _mark_ask()
            from core.framework.model_judge import yes_no
            q = ("别人（%s）发来一张小图当表情用，附图前的文字是「%s」。"
                 "你想把这张图存进自己的表情库吗？觉得有意思、以后用得上才存。"
                 % (sender or "群友", str(context).replace("\n", " ")))
            if not yes_no(q, tag="存表情"):
                continue
        if _looks_same(path):                 # 库里已经有长得一样的，别收第二张
            log("[表情] 这张库里有一样的了，不收")
            continue
        ext = os.path.splitext(path)[1].lower() or ".png"
        name = "%s%s-%s%s" % (LIB_PREFIX, time.strftime("%Y%m%d-%H%M%S"), fp, ext)
        target = os.path.join(dest_dir, name)
        try:
            with open(target, "wb") as f:
                f.write(raw)
        except OSError as e:
            log("[表情] 收藏失败: %s" % e)
            continue
        known[fp] = target
        saved.append(target)
        # 收一张标一张：立刻让看图模型说一句「这是什么梗」，存成标签。
        # 存的必须是**图的内容**，不能是当时的聊天原话——文件名和日期对说话没用。
        try:
            from core.framework.media_process import describe_image      # 延迟导入，避免循环
            lab = _clean_label(describe_image("file://" + target))
            if lab:
                doc = _state()
                labels = doc.get("labels") if isinstance(doc.get("labels"), dict) else {}
                labels[os.path.basename(target)] = lab[:40]
                doc["labels"] = labels
                _save_state(doc)
                log("[表情] 收下并标注：%s" % lab[:24])
        except Exception as e:                            # noqa: BLE001
            log("[表情] 标注失败: %s" % e)
        log("[表情] 收藏 %s（%s，来自%s%s）"
            % (name, why, "群" if kind == "group" else "私聊",
               (" " + sender) if sender else ""))

    if saved:
        dropped = _trim_library(int(_cfg("collect_max", 200) or 200))
        if dropped:
            log("[表情] 库满了，清掉最早收藏的 %d 张" % dropped)
    return saved

# ---------------------------------------------------------------- 发送
def _clean_label(text):
    """标签只留「这是什么梗」：文件名、日期、时间戳一律剔掉。

    qq-20261114-193211-062ec… 这种名字对说话没用；标签里再带日期，读起来更像日志。
    """
    t = str(text or "")
    t = re.sub(r"qq[-_]?\d{6,}[-0-9a-f]*", " ", t)
    t = re.sub(r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?", " ", t)
    t = re.sub(r"\b\d{1,2}:\d{2}(:\d{2})?\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def label_map():
    """{文件名: 当时的语境}——用来按话题挑图。"""
    doc = _state()
    raw = doc.get("labels")
    return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def label_recent(limit=5):
    """给还没标签的图补一句「这是什么梗」——夜里的细水长流活。

    老图全是 qq-日期-哈希 的名字，模型和代码都不知道画的是什么，
    只能靠看图模型一张张补；一次几张，不占白天的资源。
    """
    from core.framework.media_process import describe_image          # 延迟导入，避免循环
    labels = label_map()
    todo = [p for p in sticker_files() if os.path.basename(p) not in labels]
    if not todo:
        return 0
    n = 0
    for path in todo[:max(1, int(limit or 5))]:
        try:
            desc = describe_image("file://" + path)
        except Exception as e:                        # noqa: BLE001
            log("[表情] 标 %s 失败: %s" % (os.path.basename(path), e))
            continue
        if not desc:
            continue
        doc = _state()
        lab = doc.get("labels") if isinstance(doc.get("labels"), dict) else {}
        lab[os.path.basename(path)] = _clean_label(desc)[:40]
        doc["labels"] = lab
        _save_state(doc)
        n += 1
    if n:
        log("[表情] 补了 %d 张的题材标签" % n)
    return n


def pick_for(reply="", files=None):
    """按话题挑一张：回复里跟哪张图的标签最像就发哪张，都不像再随机。

    以前是 random.choice —— 模型不知道库里有什么，代码也不知道图是什么，
    发出去纯看运气（qq-agent-plus 的「查找兜底」说的就是这个）。
    """
    files = list(files or sticker_files())
    if not files:
        return ""
    labels = label_map()
    text = str(reply or "")
    best, best_score = "", 0
    for path in files:
        tag = labels.get(os.path.basename(path))
        if not tag:
            continue
        # 按两字切片算重叠，中文不用分词也够用
        grams = {tag[i:i + 2] for i in range(max(0, len(tag) - 1))}
        score = sum(1 for g in grams if g in text)
        if score > best_score:
            best, best_score = path, score
    if best:
        return best
    pool = [p for p in files if p not in recent_used()] or files
    return random.choice(pool)


def sticker_prompt(limit=12):
    """库里有哪些梗图，挑一批摆进提示词：最近常用的 + 还没用过的。

    她不用指定发哪张（发不发由代码判），但知道库里有这些题材，接梗时心里有数。
    """
    files = sticker_files()
    labels = label_map()
    if not files:
        return ""
    used = recent_used()
    have = [(os.path.basename(p), labels.get(os.path.basename(p)))
            for p in files if labels.get(os.path.basename(p))]
    if not have:
        return ""
    hot = [t for n, t in have if os.path.join(sticker_dir(), n) in used][-limit // 2:]
    cold = [t for n, t in have if os.path.join(sticker_dir(), n) not in used][:limit // 2]
    picks = (cold + hot)[:limit]
    if not picks:
        return ""
    return ("\n\n【你表情包里有的梗】%s"
            "（就这些题材；发不发由你判断，不用报编号）" % "、".join(picks))


def maybe_send_sticker(kind, target_id, reply="", 平台名=""):
    """问一次模型要不要配表情；合适就按消息所在平台发出去。

    网络梗库跑在插件宿主进程里，跨进程调 设当前号/设平台 走的是 RPC，会落到
    主进程的别的线程上，线程局部带不过去 —— 以前在宿主里先切平台再问能力，
    问到的往往是主号 QQ（能发图），真发却落到抖音端点上，image 段被抖音协议端
    降级成文字「[图片]」发进聊天（2026-12-25 17:08 抖音私聊实锤）。
    现在「认端点→问能力→发图」都收进 消息通道 的同一次主进程调用里，按平台名钉死。
    """
    return _maybe_send_sticker_内(kind, target_id, reply, 平台名)


def _maybe_send_sticker_内(kind, target_id, reply="", 平台名=""):
        """先过三道闸：开关、这个平台端点真能发图、库里有图、距上次间隔 —— 都过了才问模型。"""
        from channels.message_channel import 平台可发图
        if not 平台可发图(平台名):
            return False          # 这个端点发不了真图，别降级成 "[图片]" 刷屏
        if not _cfg("enable", False):
            return False
        files = sticker_files()
        if not files:
            return False
        gap = float(_cfg("send_min_gap", 240) or 0)
        waited = time.time() - last_sent()
        if gap > 0 and waited < gap:
            return False
        if kind == "group" and not _cfg("allow_group", True):
            return False
        if kind == "private" and not _cfg("allow_private", True):
            return False

        from core.framework.model_judge import yes_no
        q = ("你刚在%s里回了对方一句：「%s」。现在考虑再补一张表情包。"
             "合适（情绪到位、想损人、或者话已经说满了）才发，一句话配一张就够，别每次都发。"
             % ("群" if kind == "group" else "私聊", str(reply).replace("\n", " ")))
        if not yes_no(q, tag="发表情"):
            return False

        path = pick_for(reply, files)          # 按话题挑，挑不出再随机
        mark_used(path)

        from channels.message_channel import 发图给平台          # 延迟导入，避免循环依赖
        # 用 base64:// 而不是 file:// —— 协议层的图片上传只认 base64（跟 send_image 同款）
        import base64 as _b64
        with open(path, "rb") as _f:
            _raw = _f.read()
        ok = 发图给平台(平台名, kind, target_id, _b64.b64encode(_raw).decode())
        log("[表情] %s %s" % (os.path.basename(path), "已发送" if ok else "发送失败"))
        return ok


#### ===== 空间说说 ===== ####

"""说说（动态）引擎：从日记、记忆、最近聊天里取材，写成一条 QQ 空间说说。

只负责「写什么」，发不发、什么时候发由 定时任务 的排期决定。
素材全部取自 记忆卡片，随机性靠模型，不额外造数据。
"""




ASK_QZONE = (
    "这是今天的片段：\n"
    "%s\n"
    "%s\n"
    "以伊蕾娜的口吻写一条 QQ 空间说说。**就写「我今天的日记」里的事，或者照「你此刻正在」写**——路上碰见的、吃到的、赚到的、看见的景物。\n"
    "【刚聊到的】只是背景，别把私聊的内容发到空间上。\n"
    "长短跟个性签名差不多：一句就够，十几二十字，最多两句；\n"
    "口语；要有她的味道——自恋、吐槽、带点炫耀或者嫌弃路人的笨；\n"
    "**别写「今天天气真好」这种废话**，也别提「记忆」「日记」「聊天记录」，不要句号，只输出正文。"
)

ASK_QZONE_PLAIN = (
    "以你的口吻写一条 QQ 空间说说，跟个性签名差不多长短：一句，十几二十字；\n"
    "照着这个写：\n"
    "%s只输出正文，不要引号和解释"
)

def gen_auto_text(instruction, limit=None, max_tokens=None):
    """让模型按人设写一小段，失败的返回空串。

    limit 只在确实有界面长度的地方用；说说这类"写多长她自己定"的地方不传，
    长短交给模型判断，代码不再拿一个数字去砍。
    max_tokens 是接口的令牌预算，不是对她的字数要求——素材长的时候要多给点，
    否则推理模型把预算全花在思考上，正文就是空的。
    """
    messages = [
        {"role": "system", "content": CFG.get("人格")},
        {"role": "user", "content": instruction},
    ]
    try:
        text = llm_chat(messages, max_tokens=max_tokens) or ""
    except Exception as e:                          # noqa: BLE001
        log("自动生成内容失败: %s" % e)
        return ""
    text = tidy_text(text)
    text = text.strip().strip("\"'“”「」")
    text = text.split("\n")[0].strip()
    return text[:limit] if limit else text


def _diary_prose(raw):
    """日记索引里存的是整页原文（带 YAML 头），这里只取出正文。"""
    text = str(raw or "")
    lines = text.split("\n")
    body, started = [], False
    for line in lines:
        if line.startswith("# "):          # 页首标题
            continue
        if not started:
            if line.strip().startswith("text:"):
                started = True
            continue                       # date/why 这类前置字段全部跳过
        body.append(line[2:] if line.startswith("  ") else line)
    prose = "\n".join(body).strip()
    return prose or text.strip()


# 上一条说说，避免连着发一模一样的内容
LAST_QZONE = {"text": ""}


def recent_posts(n=3):
    """最近发过的几条说说：已经说过的事别再讲一遍（素材是同一批，很容易重样）。"""
    try:
        rows = [r for r in (_qz_doc().get("history") or [])
                if isinstance(r, dict) and str(r.get("kind")) == "qzone"]
        return [str(r.get("text") or "") for r in rows[-n:] if str(r.get("text") or "")]
    except Exception as e:                             # noqa: BLE001
        log("[自动] 取最近发过的说说失败: %s" % e)
        return []


def today_material(uid, with_chat=True, with_memory=True):
    """收集今天可用的素材：今天的日记、记忆卡片、最近的聊天。

    这条只在要发说说的时候调一次——是拿她自己的日记当灵感，
    跟"每轮都往聊天提示词里塞日记"是两回事。
    """
    today = time.strftime("%Y-%m-%d")
    parts = []
    for it in (DIARY.get(str(uid)) or []):
        if str(it.get("date", "")).startswith(today):
            parts.append("【我今天的日记】" + _diary_prose(it.get("text")))
    if with_memory:                 # 签名不给记忆卡：那里面全是跟他有关的事
        for it in (MEMORY.get(str(uid)) or []):
            parts.append("【我记着的事】" + str(it.get("text", "")))
    if with_chat:                    # 签名是公开的东西，私聊内容不往那儿带
        hist = SESSIONS.get("private:%s" % uid) or []
        for m in hist:
            txt = str(m.get("content", "")).replace("\n", " ")
            if txt:
                parts.append("【刚聊到的·只当背景】%s说：%s"
                             % ("他" if m.get("role") == "user" else "我", txt))
    return "\n".join(parts)

def _配图话(果):
    """日志里那句「配图」按协议端回读的**真实**张数写，别拿本地画好的数糊弄。

    2026-12-19 任务140：图一张都没发出去，日志照写「配图 1 张」，用户才来问
    「为什么发动态都不带图」。现在 带上图 = -1 时写「没核对上」，0 时写「图没带上」。
    """
    要 = int(果.get("要求图") or 0)
    if not 要:
        return ""
    真 = int(果.get("带上图") or 0)
    if 真 < 0:
        return "，配图 %d 张（没核对上）" % 要
    if 真 == 0:
        return "，图没带上"
    if 真 < 要:
        return "，配图 %d/%d 张" % (真, 要)
    return "，配图 %d 张" % 真


def do_auto_qzone():
    _ok, _why = check_can_trigger("qzone")
    if not _ok:
        log("[仲裁] 发动态 跳过：%s" % _why)
        return
    act = current_activity()
    if act and act.get("busy"):
        log("[自动] 正在「%s」，忙，这轮不发说说" % act.get("title"))
        return
    from core.framework.config_load import 剥台
    owner = 剥台(str(cfg_get("owners")[0]))   # 名单是「号@平台」，素材/会话键是裸号
    material = today_material(owner)
    if not material:                     # 今天没日记没记忆没聊过：那就照她此刻的日子写
        try:
            from core.framework.extension_api import 模块 as _扩展模块_2751
            _life = getattr(_扩展模块_2751('生活现场'), 'life_block')
            material = (_life() or "").strip()
        except Exception:                # noqa: BLE001
            material = ""
    # 当前状态（在做什么 + 心情）总是跟着，说说要写"这会儿"的她，不是空话
    act_line = ""
    act_now = current_activity()
    if act_now:
        act_line = "你此刻正在：%s\n" % act_now.get("title")
    try:
        from core.framework.extension_api import 模块 as _扩展模块_2761
        situation = getattr(_扩展模块_2761('情绪引擎'), 'situation')
        act_line += "你现在的心情：%s\n" % (situation().get("mood") or "normal")
    except Exception:                    # noqa: BLE001
        pass
    _recent = recent_posts(3)
    if _recent:
        act_line += ("今天已经发过的说说（**别再讲同一件事**，换一件）：\n"
                     + "".join("- %s\n" % x for x in _recent))
    if material:
        prompt = ASK_QZONE % (material, act_line)
        text = tidy_text(llm_quick(
            prompt, max_tokens=int(CFG["模型"]["max_tokens"]),
            temperature=0.9) or "")
    else:
        text = gen_auto_text(ASK_QZONE_PLAIN % (act_line,))
    text = str(text or "").strip()
    if not text or text == LAST_QZONE["text"]:
        return

    # 配不配图也交给她自己判断：这条值不值得配一张，问她；画不出就只发文字
    pics = []
    if _want_picture(text, tag="说说配图"):
        try:
            from core.framework.media_process import draw_generate as _draw
            from core.framework.media_process import picture_prompt
            path, err = _draw(picture_prompt(text))
            if path and not err:
                pics = [path]
                log("[自动] 给这条说说画好了图：%s" % os.path.basename(path))
            else:
                log("[自动] 配图没画成（%s），只发文字" % (err or "无返回"))
        except Exception as e:                          # noqa: BLE001
            log("[自动] 配图出错（%s），只发文字" % e)
    果 = post_qzone_ex(text, routine=True, images=pics)   # 日常动态：预授权 routine
    ok, info = 果["ok"], (果["tid"] or 果["message"])
    LAST_QZONE["text"] = text
    if ok:
        try:
            qz_history_add("qzone", "", text)                   # 记一笔：下次别再说同一件事
        except Exception as e:                        # noqa: BLE001
            log("[自动] 记下这次说说失败: %s" % e)
        from core.framework.extension_api import 模块 as _扩展模块_2801
        mark_auto_last = getattr(_扩展模块_2801('定时维护'), 'mark_auto_last')
        mark_auto_last("qzone")
        set_active_lock()
    log("[自动] 发说说%s（%d 字%s）：%s" % (
        "成功 tid=" + info if ok else "失败 " + info, len(text), _配图话(果), text))


def _注册能力():
    _注册能力_网络()
    _注册能力_梗()
    _注册能力_冲浪()


_注册能力()


def _注册服务():
    _注册服务_梗()


_注册服务()


def _warm_service(*args, **kwargs):
    """预热服务。"""
    pass


def _score(row):
    """排序打分。"""
    return float(row.get("score") or row.get("分") or 0)
