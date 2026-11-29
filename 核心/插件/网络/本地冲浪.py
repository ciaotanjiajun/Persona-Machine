"""本地冲浪与社交：逛空间、点赞评论、名片赞、开软件冲浪并分享见闻。

这些动作都由 定时任务 排期触发，本模块只负责「怎么逛、怎么互动」。
所有对外动作都经过 消息通道 / 系统.桌面能力，模块自身不直接碰协议。
"""

import json
import os
import random
import re
import threading
import time

from 系统 import 桌面能力 as gui

from 核心.框架.指令解析 import (find_app, gui_action, gui_help, is_browser_intent,
                          local_client_for)
from 系统.桌面能力 import (app_pids, close_local_app, focus_window_of,
                                open_local_app_ex)
from 通道.消息通道 import (friend_uins, get_self_qq, onebot_api, send_image,
                        send_text, tidy_text)
from 核心.框架.对话大脑 import deepseek_quick
from 核心.插件.记忆学习.记忆卡片 import _tokenize
from 核心.插件.生活.生活现场 import current_activity
from 核心.框架.运行状态 import (APPS, AUTO_LIKE_HIST, CFG, GLOBAL, GROUP_RECENT, HELP_STATE,
                           SESSIONS, SESS_LOCK, _data_path, _find_card, cfg_get,
                           check_can_trigger,
                           log, rules_prompt, set_active_lock, touch_qzone, yaml_dump,
                           yaml_load)


KEEP = 40          # 只看最近 40 条：屏幕上是"刚才看到了什么"，不翻旧账


def _seen_migrate():
    """老的 屏幕所见.yaml 并进 社交状态.yaml 的「屏幕」段（只做一次）。"""
    try:
        old = _find_card("屏幕所见.yaml")
        if not old or not os.path.exists(old):
            return
        d = yaml_load(old, {}) or {}
        rows = [r for r in (d.get("看过") or []) if isinstance(r, dict)]
        if rows and not (_social_doc().get("屏幕") or {}).get("看过"):
            _social_patch("屏幕", lambda _s: {"看过": rows[-KEEP:]})
        os.remove(old)
        log("[看过] 屏幕所见.yaml 已并进 社交状态.yaml 的「屏幕」段")
    except Exception as e:                             # noqa: BLE001
        log("[看过] 合并屏幕所见失败: %s" % e)


def _seen_load():
    _seen_migrate()
    sec = _social_doc().get("屏幕")
    return sec if isinstance(sec, dict) else {}


def seen_record(app, title, text):
    """记一笔"她在屏幕上看到了什么"。内容为空就不记。"""
    title = str(title or "").strip()
    text = " ".join(str(text or "").split())
    if not text and not title:
        return False
    doc = _seen_load()
    rows = list(doc.get("看过") or [])
    # ts 是项目里的时间字段：内存里放 epoch 浮点，落盘自动写成可读时间
    rows.append({"ts": time.time(), "app": str(app or ""),
                 "title": title, "text": text})
    doc["看过"] = rows[-KEEP:]
    try:
        _social_patch("屏幕", lambda _s: doc)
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


def _migrate_social_cards():
    """老的 点赞/空间/冲浪 三张卡并进 社交状态.yaml（只做一次）。"""
    pairs = (("点赞状态.yaml", "点赞"), ("空间状态.yaml", "空间"), ("冲浪状态.yaml", "冲浪"))
    for name, section in pairs:
        old_path = _find_card(name)
        if not old_path or not os.path.exists(old_path):
            continue
        try:
            d = yaml_load(old_path, {}) or {}
            if isinstance(d, dict) and d and not _social_doc().get(section):
                _social_patch(section, lambda _s, _d=d: dict(_d))
            os.remove(old_path)
            log("[状态] %s 已并进 社交状态.yaml 的「%s」" % (name, section))
        except Exception as e:                         # noqa: BLE001
            log("[状态] 合并 %s 失败: %s" % (name, e))


_migrate_social_cards()

# 名片赞今天点了几个，一律问协议端（get_profile_like 的 today_count）。
# 以前自己在「社交状态-点赞」段另记一份，跟 QQ 的统计对着干，已删。

# 动态（空间说说）的状态和记录放同一张卡：like/comment 是当日计数，history 是最近互动
def _qz_doc():
    sec = _social_doc().get("空间")
    return sec if isinstance(sec, dict) else {}


def _qz_section(name):
    sec = _qz_doc().get(name)
    return sec if isinstance(sec, dict) else {}


def _qz_bump(name, n=1):
    """当日计数 +n，写回同一张卡（不动 history）。"""
    doc = _qz_doc()
    today = time.strftime("%Y-%m-%d")
    sec = doc.get(name) if isinstance(doc.get(name), dict) else {}
    used = int(sec.get("count", 0)) if sec.get("date") == today else 0
    sec.update({"date": today, "count": used + n})
    doc[name] = sec
    _social_patch("空间", lambda _s: doc)
    return used + n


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
    doc = _qz_doc()
    items = doc.get("history") if isinstance(doc.get("history"), list) else []
    items.append({"ts": round(time.time(), 3), "kind": str(kind),
                  "uin": str(uin), "text": str(text)})
    doc["history"] = items[:]
    _social_patch("空间", lambda _s: doc)


# 冲浪的状态和记录也放同一张卡：date/count 是今日次数，history 是最近逛过什么
def _play_doc():
    sec = _social_doc().get("冲浪")
    return sec if isinstance(sec, dict) else {}


def _play_used_today():
    doc = _play_doc()
    return int(doc.get("count", 0)) if doc.get("date") == time.strftime("%Y-%m-%d") else 0


def _play_add():
    doc = _play_doc()
    n = _play_used_today() + 1
    doc["date"] = time.strftime("%Y-%m-%d")
    doc["count"] = n
    _social_patch("冲浪", lambda _s: doc)
    return n


def load_explore():
    items = _play_doc().get("history")
    return items if isinstance(items, list) else []


def add_explore(entry):
    doc = _play_doc()
    items = doc.get("history") if isinstance(doc.get("history"), list) else []
    items.append(entry)
    doc["history"] = items[:]
    _social_patch("冲浪", lambda _s: doc)


ASK_PLAY = (
    "你是伊蕾娜。现在是空闲时间，你要自己玩电脑了（今天已经自己逛过 %s 次）。\n"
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
    "你是伊蕾娜，正在刷好友的空间动态（今天已经点过 %s 个赞）。下面这些说说里，最多挑 %s 条值得你点赞的（真的有意思、有共鸣、或者想给对方面子）；今天点得够多了就少挑或不挑。没有就返回空列表。\n"
    "%s\n"
    "只输出 JSON：{\"tids\":[\"要点的说说 id\"]}"
)

def _group_member_feeds(limit=4, probe=8):
    """从群成员里挑几个陌生人，读他们最近的说说。

    空间「好友动态」只给好友的内容，群里的陌生人只能按 QQ 号一个个去读；
    对方设了仅好友可见或者压根没发，接口会直接返回失败，跳过就行。
    """
    me = get_self_qq()
    skip = {str(x) for x in CFG.get("group_blacklist")}
    groups = [str(g) for g in GROUP_RECENT.keys()]
    if not groups:
        gl = onebot_api("get_group_list")
        groups = [str(g.get("group_id")) for g in (gl or {}).get("data") or [] if g.get("group_id")]
    people = []
    for gid in groups:
        r = onebot_api("get_group_member_list", group_id=int(gid))
        for m in (r or {}).get("data") or []:
            uid = str(m.get("user_id") or "")
            if not uid or uid == me or uid in skip:
                continue
            people.append((uid, str(m.get("card") or m.get("nickname") or "")))
    random.shuffle(people)
    out = []
    for uid, nick in people[:max(1, probe)]:
        r = onebot_api("get_qzone_msg_list", target_uin=int(uid), pos=0, num=3)
        if not r or r.get("status") != "ok":
            continue
        for m in ((r.get("data") or {}).get("msglist") or []):
            if m.get("is_private") or not m.get("tid"):
                continue
            out.append({"uin": uid, "nickname": nick or uid, "tid": m.get("tid"),
                        "content": m.get("content") or "", "time": m.get("time") or 0,
                        "from_group": True})
            if len(out) >= limit:
                return out
    return out


def do_auto_qzone_comment():
    """刷动态时顺手评论一句，像路过随口搭话。"""
    _ok, _why = check_can_trigger("qzone_comment")
    if not _ok:
        log("[仲裁] 动态评论 跳过：%s" % _why)
        return
    cfg = cfg_get("auto.qzone_comment")
    if not cfg["enable"]:
        return
    # 今日评论次数不再当硬上限：写进提示词当上下文，该不该继续由模型判断
    used_today = qz_comment_used_today()
    resp = onebot_api("get_qzone_feeds", count=max(5, int(cfg["count"] or 8)), page_num=1)
    feeds = ((resp or {}).get("data") or {}).get("feeds") or []
    me = get_self_qq()
    # 自己的说说一律跳过（不再留开关：给自己点赞/评论没有意义）
    cand = [f for f in feeds
            if f.get("tid") and (f.get("content") or "")
            and str(f.get("uin")) != str(me)]
    if cfg["from_group_members"] and len(cand) < 2:
        extra = _group_member_feeds(limit=4, probe=int(cfg["member_probe"] or 8))
        extra = [f for f in extra if f.get("content")]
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
        prompt = ASK_COMMENT % (used_today, content)
        text = tidy_text(deepseek_quick(prompt, max_tokens=80, temperature=0.9) or "")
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
    cfg = CFG.get("auto").get("qzone_browse") or {}
    if not cfg["enable"]:
        return
    count = max(1, min(30, int(cfg["count"])))
    resp = onebot_api("get_qzone_feeds", count=count, page_num=1)
    data = (resp or {}).get("data") or {}
    feeds = data.get("feeds") or []
    if not feeds:
        log("[动态] 没拉到好友动态（可能没人发或接口受限）")
        return
    me = get_self_qq()
    friends = set(friend_uins()) if cfg["only_friends"] else None
    # 自己的说说一律跳过（不再留开关）
    cand = [f for f in feeds
            if f.get("tid")
            and str(f.get("uin")) != str(me)
            and (friends is None or str(f.get("uin")) in friends)]
    if cfg["from_group_members"] and len(cand) < 3:
        extra = _group_member_feeds(limit=4, probe=int(cfg["member_probe"]))
        seen = {str(f.get("tid")) for f in cand}
        extra = [f for f in extra if str(f.get("tid")) not in seen]
        if extra:
            cand += extra
            log("[动态] 好友动态 %d 条，另外读到 %d 条群友说说" % (len(feeds), len(extra)))
    log("[动态] 刷到 %d 条好友动态（可点赞 %d 条）" % (len(feeds), len(cand)))
    try:
        from 核心.插件.记忆学习.学习引擎 import record
        # 自己发的说说、空内容都由 learning_engine.record() 统一排掉，这里不再重复过滤
        for f in feeds:
            record("feed", "%s：%s" % (f.get("nickname") or f.get("uin"),
                                       str(f.get("content") or "")))
    except Exception:
        pass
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
        decision = _ask_json(ASK_LIKE % (used, per_run, listing))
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
            cfg_get("auto.play.exclude")}
    excl |= {"小U同学"}      # AI 助手/agent 类：同行，不算玩的东西
    return [a for a in APPS
            if str(a.get("name") or "").strip()
            and str(a.get("name") or "").strip() not in excl
            and not _是B站名(a.get("name"))]


def _do_bili_play(owner, used=0):
    """刷 B 站：走协议端看一两条视频，顺手点个赞，再挑一件事分享出去。

    跟开客户端那条路的区别：**内容是从接口拿的**（标题/简介/弹幕/互动状态都是
    她自己那个号看到的），不是截图认字认出来的 —— 所以不截图、不发图，
    也不会有"登录窗挡住了"这种事。
    """
    from 通道 import 哔哩哔哩 as _bili
    if not _bili.可用():
        log("[冲浪] B 站接口这会儿用不上（端点没认出来），改成发呆")
        add_explore({"ts": time.time(), "summary": "想去 B 站，接口没连上，发呆"})
        return
    # 别十分钟刷一次：B 站 首页推荐翻得太勤也会被风控
    _gap = float(cfg_get("auto.bili.min_gap_minutes") or 45)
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
        from 核心.框架.对话大脑 import deepseek_quick
        弹 = "；".join([str(x) for x in (详.get("弹幕") or [])][:12])
        if random.random() < 0.3 and _bili.还剩("danmaku") > 0:
            短 = deepseek_quick(
                "你在 B 站看「%s」（UP 主 %s）。简介：%s\n弹幕里在说：%s\n"
                "写一条**弹幕**发出去：不超过 20 个字，像真人看的时候随口一句，"
                "别写「哈哈」这种废话、别客套、别带引号，只输出这一句。"
                % (标题, 详.get("UP"), str(详.get("简介") or "")[:120], 弹),
                max_tokens=40, temperature=0.9)
            短 = " ".join(str(短 or "").split()).strip("「」\"'“”")
            if 短 and len(短) <= 30 and _bili.发弹幕(详.get("aid") or 详.get("bvid"), 短):
                做.append("发了条弹幕：「%s」" % 短)
        elif random.random() < 0.2 and _bili.还剩("comment") > 0:
            评 = deepseek_quick(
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

    # 分享：B 站上刷到的东西就在 B 站上说 —— 发的是**视频卡**，他点开就能看。
    # 分工是他定的：**B 站偏视频分享，QQ 偏聊天**，所以这条先走 B 站私信，
    # 只有 B 站这边认不出他（没互关 / 端点没连上）才退回 QQ 私聊。
    情报 = _bili.说明(详)
    文案 = ""
    try:
        from 核心.框架.对话大脑 import deepseek_quick
        文案 = deepseek_quick(
            "你刚在 B 站刷到这条，想私信发给老主顾（他也在 B 站）。\n%s\n"
            "按你的口气说一两句：说清是什么、你觉得哪儿有意思，别念数据、"
            "别列清单、别提 AI，也别写「分享」这种词。只输出这一两句。"
            % 情报[:900], max_tokens=110, temperature=0.9)
        文案 = " ".join(str(文案 or "").split())
    except Exception as e:                             # noqa: BLE001
        log("[冲浪] 分享文案没写出来：%s" % e)
    if 文案:
        主 = ""
        try:
            主 = _bili.主人B站号()
        except Exception as e:                         # noqa: BLE001
            log("[冲浪] 认不出他的 B 站号：%s" % e)
        if 主:
            try:
                if _bili.分享视频(主, 详.get("bvid") or 详.get("aid"), 文案):
                    做.append("B 站私信把视频发给他了")
            except Exception as e:                     # noqa: BLE001
                log("[冲浪] B 站分享视频没发成：%s" % e)
        elif owner:
            try:
                send_text("private", owner, (文案 + "\n" + str(详.get("链接") or "")).strip(),
                          trim=True)
                做.append("QQ 上跟他说了")
            except Exception as e:                     # noqa: BLE001
                log("[冲浪] 分享给主人失败：%s" % e)

    # B 站上主动留痕：够有意思就发条动态（公开动作，有每日上限）
    try:
        if 文案 and random.random() < float(cfg_get("auto.bili.post_dynamic_p") or 0.25):
            动 = deepseek_quick(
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
        from 核心.插件.情绪.情绪引擎 import cheer_up
        cheer_up("在 B 站刷到有意思的东西")
    except Exception:                                  # noqa: BLE001
        pass
    log("[冲浪] B 站这一轮：%s ｜ %s" % (标题[:30], "、".join(做)))


OWN_UI = ("小u同学", "uos-ai", "uos ai", "deepin ai", "uosai",
          "ai 助手", "agent")

def _ask_json(prompt, max_tokens=120):
    raw = deepseek_quick(prompt, max_tokens=max_tokens, temperature=0.7)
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
    prompt = ("你是伊蕾娜。现在跟老主顾说一句你刚才自己玩电脑时看到的东西。\n\n"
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
        raw = deepseek_quick(_share_prompt(intel, trail, app_hint, retry=attempt > 0),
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
            from 核心.插件.情绪.情绪引擎 import feel as _feel, feels as _feels_now
            _before = _feels_now()
            _feel("闷", -35, "窝着看了会儿东西")
            _feel("累", -20, "歇了一阵")
            log("[冲浪] 收尾：闷 %.0f → %.0f，累 %.0f → %.0f"
                % (_before["闷"], _feels_now()["闷"], _before["累"], _feels_now()["累"]))
        except Exception:                       # noqa: BLE001
            pass
        try:
            from 核心.框架.运行状态 import _global_save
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
    cfg = cfg_get("auto.play")
    if not cfg["enable"]:
        return
    if HELP_STATE.get("suspended"):
        log("[冲浪] 上次求助还没解决，先不动")
        return
    # 忙就不主动玩电脑——can_do 那边已经拦了，这里再兜一层
    # 上一轮玩完还没过多久就别再开局：每 10 分钟一轮、一天十几条分享，太吵
    _gap = float(cfg_get("auto.play.min_gap_minutes"))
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
    from 核心.框架.运行状态 import paused as _paused
    if _paused():                         # PAUSE：只提议，不动手（文档 R9）
        log("[自我层] PAUSE 在，这轮冲浪只提议，不动鼠标")
        return
    used = _play_used_today()             # 今天分享过几次：当上下文，不硬停

    owner = str(cfg_get("owners")[0])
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
        from 核心.插件.情绪.情绪引擎 import mood_now, situation
        _sit = situation()
        phase_txt = {"busy": "正忙", "sleep": "在睡觉"}.get(_sit.get("phase"), "闲着")
        mood_txt = {"normal": "心情不错", "angry": "在生闷气",
                    "ignored": "有点被冷落"}.get(mood_now(), "心情一般")
    except Exception:                             # noqa: BLE001
        phase_txt, mood_txt = "闲着", "心情一般"

    decision = _ask_json(
        ASK_PLAY % (used, phase_txt, mood_txt,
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
        from 核心.插件.情绪.情绪引擎 import cheer_up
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
        owner = str(cfg_get("owners")[0])
    except Exception:                                  # noqa: BLE001
        owner = str(get_self_qq() or "")
    try:
        _do_bili_play(owner)
    finally:                                           # 「上次刷B站是什么时候」要落盘，重启后还认这个间隔
        try:
            from 核心.框架.运行状态 import _global_save
            _global_save()
        except Exception:                              # noqa: BLE001
            pass


def _like_pool(cfg):
    """名片点赞的对象：好友 + 群里的陌生人（群里谁都能点一下，不必是好友）。"""
    me = get_self_qq()
    skip = {str(x) for x in cfg["skip"]}
    skip |= {str(x) for x in CFG.get("group_blacklist")}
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
        for gid in groups:
            r = onebot_api("get_group_member_list", group_id=int(gid))
            for m in (r or {}).get("data") or []:
                uid = str(m.get("user_id") or "")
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
    cfg = cfg_get("auto.profile_like")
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



def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("冲浪.load_explore", load_explore)
    except Exception:            # noqa: BLE001
        pass


_注册能力()
