"""网络搜索与抓取：照 DeepSeek 官方 /v1/tools/search、/v1/tools/fetch 的规格自己实现一份。

官方那两个接口在中转站上用不了（404、或者 services 工具被静默忽略），
但规格是公开的，照着做就行：

    search(query, count, need_content, ori_question) -> [{title,url,snippet,summary,content}]
    fetch(url) -> 正文 Markdown

query 里支持 site: / -site: / -词 / "精确短语" / lang:zh,en / after:2025 / before:2026-06-01，
这些写法会原样带给搜索引擎（Bing 认 site: 和引号，lang 我们转成 setlang）。

配了官方 key（数据/密钥配置.yaml 的 search_key）就优先走官方接口，
没配就自建：B 站 suggest（梗/黑话命中率高）+ B 站视频 + Bing，DuckDuckGo 兜底，
正文自己转 Markdown。
"""

import html as html_lib
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request

from 核心.框架.运行状态 import CFG, log

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120 Safari/537.36")
_CACHE = {}
CACHE_TTL = 600


def _has_key():
    return bool(str(CFG.get("search_key") or "").strip())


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


def html2md(page, max_chars=4000):
    """HTML → 够用的 Markdown：标题、列表、段落、链接、代码块，其余拍平。"""
    if not page:
        return ""
    s = str(page)
    s = re.sub(r"(?is)<(script|style|noscript|svg|iframe|nav|footer|header|form)\b[^>]*>.*?</\1>",
               " ", s)
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = re.sub(r"(?is)<pre[^>]*>(.*?)</pre>",
               lambda m: "\n```\n" + _txt(m.group(1)) + "\n```\n", s)
    for n in range(6, 0, -1):
        s = re.sub(r"(?is)<h%d[^>]*>(.*?)</h%d>" % (n, n),
                   lambda m, n=n: "\n" + "#" * n + " " + _txt(m.group(1)) + "\n", s)
    s = re.sub(r"(?is)<li[^>]*>(.*?)</li>", lambda m: "\n- " + _txt(m.group(1)), s)
    s = re.sub(r"(?is)<a[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
               lambda m: "[" + _txt(m.group(2)) + "](" + m.group(1)[:160] + ")", s)
    s = re.sub(r"(?is)<(?:p|div|br|tr|section|article)\b[^>]*>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html_lib.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    return s.strip()[:max_chars]


def _extract(html, max_chars=4000):
    """正文抽取：有 trafilatura 就用它（7k 星，正文识别/去导航比手写的强），没有再回落。"""
    try:
        import trafilatura
        txt = trafilatura.extract(html, include_comments=False, include_tables=True,
                                  favor_recall=True, url=None)
        if txt and len(txt.strip()) > 40:
            return txt.strip()[:max_chars]
    except Exception as e:                            # noqa: BLE001
        log("[抓取] trafilatura 不可用，回落 html2md: %s" % e)
    return html2md(html, max_chars=max_chars)


def fetch(url, timeout=25, max_chars=4000):
    """抓一个网页，返回 Markdown 正文。配了官方 key 就走官方 /v1/tools/fetch。"""
    u = str(url or "").strip()
    if not u.startswith("http"):
        return ""
    key = str(CFG.get("search_key") or "").strip()
    if key:
        try:
            req = urllib.request.Request(
                "https://api.deepseek.com/v1/tools/fetch",
                data=json.dumps({"url": u}).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + key})
            with urllib.request.urlopen(req, timeout=max(timeout, 20)) as r:
                doc = json.loads(r.read().decode("utf-8", "replace"))
            body = str((doc or {}).get("content") or "").strip()
            if body:
                return body[:max_chars]
        except Exception as e:                        # noqa: BLE001
            log("[抓取] 官方接口失败，回落自建：%s" % e)
    return _extract(_get(u, timeout=timeout), max_chars=max_chars)


#### 搜索 ####

def _official_search(q, count, need_content, ori_question, timeout=20):
    key = str(CFG.get("search_key") or "").strip()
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
        log("[搜索] 官方接口失败，回落自建：%s" % e)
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
        from 通道 import 哔哩哔哩 as _bili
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


def _ddgs_search(q, count):
    """多引擎搜索（ddgs：DuckDuckGo/Bing/Brave 等，无需 key）。没装就返回空。"""
    DDGS = None
    for mod in ("ddgs", "duckduckgo_search"):
        try:
            DDGS = __import__(mod, fromlist=["DDGS"]).DDGS
            break
        except Exception:                             # noqa: BLE001
            continue
    if DDGS is None:
        return []
    try:
        # 这个网络到 DDG/Brave/Yahoo 都不通，超时给短一点，失败立刻回落，别拖成十几秒
        with DDGS(timeout=5) as d:
            rows = d.text(q, max_results=max(1, int(count or 5)))
    except Exception as e:                            # noqa: BLE001
        log("[搜索] ddgs 失败，回落手抓：%s" % e)
        return []
    out = []
    for r in (rows or []):
        if not isinstance(r, dict):
            continue
        title = " ".join(str(r.get("title") or "").split())
        url = str(r.get("href") or r.get("url") or "").strip()
        body = " ".join(str(r.get("body") or r.get("snippet") or "").split())
        if title:
            out.append({"title": title, "url": url, "snippet": body,
                        "summary": body, "content": ""})
    return out


def _local_search(q, count, need_content, timeout=12):
    """自建搜索：B 站两个源 + Bing，空了再 DuckDuckGo。"""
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
    if len(rows) >= count:                   # ddgs 够数了就不再手抓 Bing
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

    if not rows:
        page = _get("https://html.duckduckgo.com/html/?q="
                    + urllib.parse.quote_plus(query), timeout=timeout)
        titles = [_txt(x) for x in re.findall(
            r"class=['\"]result__a['\"][^>]*>(.*?)</a>", page, re.S)]
        snips = [_txt(x) for x in re.findall(
            r"class=['\"]result__snippet['\"][^>]*>(.*?)</a>", page, re.S)]
        urls = re.findall(r'class=[\'\"]result__a[\'\"][^>]*href=[\'\"]([^\'\"]+)', page)
        for i, t in enumerate(titles[:count]):
            if not t:
                continue
            rows.append({"title": t, "url": html_lib.unescape(urls[i]) if i < len(urls) else "",
                         "snippet": snips[i] if i < len(snips) else "",
                         "summary": snips[i] if i < len(snips) else "", "content": ""})

    if not rows:
        # 最后才试 ddgs（多引擎）：这台机器到 DDG/Brave 不通，先试就是白等
        try:
            rows.extend(_ddgs_search(query, max(1, count - len(rows))))
        except Exception as e:                    # noqa: BLE001
            log("[搜索] ddgs 出错：%s" % e)

    rows = [r for r in rows if r.get("title")]

    # 按命中查询词排一下：Bing 对中文短词会乱拆（问「安和昴」给你「安」字条目），
    # 标题/摘要里真出现了这个词的往前放，一个都没命中的往后排
    words = [w for w in re.split(r"[\s，,、]+", query) if len(w) >= 2] or [query]

    def _score(r):
        text = (r.get("title") or "") + " " + (r.get("snippet") or "")
        return sum(1 for w in words if w in text)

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
    rows = _official_search(q, count, need_content, ori_question, timeout)
    src = "官方"
    if not rows:
        rows = _local_search(q, count, need_content, timeout)
        src = "自建"
    if rows:
        _CACHE[ck] = (time.time(), rows)
        log("[搜索] %s → %d 条（%s）" % (q, len(rows), src))
    return rows


def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("网络.search", search)
        注册能力("网络.fetch", fetch)
    except Exception:            # noqa: BLE001
        pass


_注册能力()
