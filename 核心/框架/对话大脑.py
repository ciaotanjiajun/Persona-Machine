"""大脑层：System Prompt 组装、DeepSeek 调用、Function Calling、消息处理主流程。"""

import json
import threading
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from 系统 import 桌面能力 as gui

# 情绪能力走「能力表」（彻底解耦：不再 import 核心.插件.情绪，可插拔/拆仓）。
# 取不到（情绪插件停用/拆仓没装）就优雅降级。顶部 3 个走代理（函数内裸用能找到）。
from 核心.框架.能力 import 取能力 as _取能力


def human_pause(reply, incoming=""):
    f = _取能力("情绪.human_pause")
    return f(reply, incoming) if f else None


def situation():
    f = _取能力("情绪.situation")
    return f() if f else {}


def 说话系数():
    f = _取能力("情绪.说话系数")
    return f() if f else 1.0
# 记忆/学习能力走「能力表」（彻底解耦：不再 import 核心.插件.记忆学习，可插拔/拆仓）。
# 函数走代理，取不到就优雅降级；数据结构（MEMORY/DIARY 等可变容器）从能力表取引用，
# add_memory 等就地改的还是同一对象，保持同步。（_取能力 已在上面导入）


def _lc(名, 默认=None):
    return _取能力(名, 默认)


def add_lesson(text, limit=0, kind="lesson"):
    f = _lc("学习.add_lesson")
    return f(text, limit=limit, kind=kind) if f else None


def drop_lesson(idx, kind="lesson"):
    f = _lc("学习.drop_lesson")
    return f(idx, kind=kind) if f else None


def learning_prompt(scope=""):
    f = _lc("学习.learning_prompt")
    return f(scope=scope) if f else ""


def load_lessons(kind="lesson"):
    f = _lc("学习.load_lessons")
    return f(kind=kind) if f else []


def record_expectation(text, extra=None):
    f = _lc("学习.record_expectation")
    return f(text, extra=extra) if f else None


def record_sample(kind, text, extra=None):
    f = _lc("学习.record")
    return f(kind, text, extra=extra) if f else None
from 核心.框架.配置加载 import (_事件台, group_allowed, is_admin, member_blocked,
                           private_allowed)

from 核心.框架.运行状态 import look_text as _look_text
from 核心.框架.运行状态 import group_ctx_text as _ctx_text
from 核心.框架.运行状态 import GLOBAL as _GLOBAL
from 核心.框架.运行状态 import (_data_path, APPS, AUTO_MEM_COUNT, bump_epoch, drain_pending, jealous_message,
                           private_guard,
                           radar_text, self_action_text, clock_note, rules_prompt,
                           self_panel_for,
                           send_epoch, touch_group, touch_private, dm as dm_state,
                           BOT_START, CFG, GROUP_RECENT, 
    HELP_STATE, LAST_GROUP_REPLY, LAST_GROUP_SPEAKER, LAST_REPLY_TARGET, 
    LAST_USER_MSG, SEARCH_GATE, SHELL_PENDING, SKIP_STAT, STATS, 
    STATS_LOCK, USER_LINES, _YAML, bump_stats, get_history, is_reply_to_me, looks_reply_to_me, 
    cfg_get, log, maybe_reload_config, note_group_message, push_turn, reset_history,
    should_interject, TS_FMT,
    yaml_write_raw, )
# 记忆卡片：函数走代理，数据结构（可变容器）走模块 __getattr__ 实时取能力表，
# 不在 import 时快照（那时插件可能还没注册）。add_memory 等就地改的是同一对象，保持同步。
class _NoLock:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# 记忆卡片的数据结构（可变容器）实时从能力表取：import 时插件可能还没注册，
# 快照会拿到空。用模块 __getattr__（PEP 562）按需取，MEMORY/DIARY 这些名字
# 访问时才查能力表，add_memory 就地改的是同一对象。
记忆数据结构默认 = {
    "MEMORY": {}, "DIARY": {}, "DIARY_LAST": {},
    "DIARY_LOCK": _NoLock(),
}


def __getattr__(名):
    if 名 in 记忆数据结构默认:
        return _lc("记忆." + 名, 记忆数据结构默认[名])
    raise AttributeError("module %r has no attribute %r" % (__name__, 名))


def add_memory(qq, text, cap=None, tags=None, hits=None):
    f = _lc("记忆.add_memory")
    return f(qq, text, cap=cap, tags=tags, hits=hits) if f else None


def forget_memory(qq, index):
    f = _lc("记忆.forget_memory")
    return f(qq, index) if f else None


def memory_prompt(qq, query=""):
    f = _lc("记忆.memory_prompt")
    return f(qq, query=query) if f else ""


def _diary_sig(ts, text):
    f = _lc("记忆._diary_sig")
    return f(ts, text) if f else ""


def save_diary():
    f = _lc("记忆.save_diary")
    return f() if f else None
# 日程能力走「能力表」（彻底解耦：不再 import 核心.插件.日程，日程可插拔/拆仓）。
# 取不到（日程插件停用/拆仓没装）就优雅降级，不影响对话主流程。


def schedule_text(force_new=False):
    f = _取能力("生活.schedule_text")
    return f(force_new=force_new) if f else ""


def schedule_prompt():
    f = _取能力("生活.schedule_prompt")
    return f() if f else ""


def parse_when(arg):
    f = _取能力("生活.parse_when")
    return f(arg) if f else (0, arg)


def add_reminder(uid, when_ts, text):
    f = _取能力("生活.add_reminder")
    return f(uid, when_ts, text) if f else None
from 核心.框架.指令解析 import (gui_action, handle_shell, run_shell, shell_needs_confirm,
                          take_screenshot, )
# 规矩分两层：通用禁令（在哪都成立，放"外面"一份，永远注入）
# 与场合分寸（群/私聊各自的口径）。场合性的「这种场面该不该接」不进这里，
# 那是经验层的事（数据/学习经验.yaml 的 lessons），她能自己改。
GENERAL_RULE_KEYS = ("never_ai", "say_human", "say_time", "modern_words",
                     "privacy", "low_chat", "task_words", "login_windows",
                     "desktop_exclude")
GROUP_RULE_KEYS = ("unknown_slang", "group_tone")

from 系统.桌面能力 import downloads_dir, open_local_app
from 核心.框架.表情包库 import collect as collect_stickers, maybe_send_sticker
from 核心.框架.媒体处理 import maybe_send_voice
from 通道.消息通道 import (send_notice, LAST_IMAGES, collect_files, collect_images, collect_videos,
                        collect_records, save_incoming_records,
                        collect_stickers as collect_sticker_urls,
                        delete_qzone, handle_poke, http_json,
    maybe_random_poke, mentioned_me, post_qzone, quoted_me,
    forward_text, save_incoming_files, save_incoming_images, save_incoming_videos,
    input_status, segments_text, send_image,
    send_text,
    set_signature, tidy_text, trim_human,
    )
from 通道.消息通道 import 人味一句, 长度预算

def _插件发消息(ctx, 回复):
    """插件 API 的统一发消息出口。`回复` 可以是 str 或 dict。

    dict 支持键：text（文字）/ images（本地图片路径列表）/ voice（语音路径）/
    sticker（表情路径）/ notice（True 走 send_notice 不分片）。从 ctx 认群/私聊。
    """
    ev = getattr(ctx, "事件", None) or {}
    mtype = getattr(ctx, "mtype", None) or ev.get("message_type")
    gid = getattr(ctx, "gid", None) or ev.get("group_id")
    uid = getattr(ctx, "uid", None) or ev.get("user_id")
    target = getattr(ctx, "target_id", None) or gid or uid
    kind = "group" if (gid and mtype != "private") else "private"
    quote = getattr(ctx, "quote_id", None)

    if isinstance(回复, str):
        return send_text(kind, target, 回复, reply_to=quote)
    if not isinstance(回复, dict):
        return None

    文本 = 回复.get("text") or ""
    if 文本:
        if 回复.get("notice"):
            send_notice(kind, target, 文本)
        else:
            send_text(kind, target, 文本, reply_to=quote)
    for 路径 in (回复.get("images") or []):
        try:
            send_image(kind, target, 路径)
        except Exception:                        # noqa: BLE001
            pass
    _声 = 回复.get("voice")
    if _声:
        try:
            from 通道.消息通道 import send_record
            send_record(kind, target, _声)
        except Exception:                        # noqa: BLE001
            pass
    _图 = 回复.get("sticker")
    if _图:
        try:
            send_image(kind, target, _图)
        except Exception:                        # noqa: BLE001
            pass
    return None

def _voice(instruction, data="", max_tokens=40, context=None):
    """让她用自己的话说一句；清单、正文这类内容原样附在后面，不让她改写。

    模型没写出来就只给内容（绝不念稿）；连内容都没有就返回空串，调用方据此不发。
    """
    line = ""
    try:
        from 核心.框架.能力 import 取能力
        compose = 取能力("情绪.compose", lambda *a, **k: '')
        line = compose(instruction, max_tokens=max_tokens, context=context) or ""
    except Exception as e:                        # noqa: BLE001
        log("[生成] 没写出来: %s" % e)
    line, data = str(line).strip(), str(data or "").strip()
    if line and data:
        return line + "\n" + data
    return line or data


def status_text():
    up = int(time.time() - BOT_START)
    h, m = up // 3600, (up % 3600) // 60
    with STATS_LOCK:
        total, today_n = STATS["total"], STATS["today_count"]
    return ("本魔女在岗 %d 小时 %d 分，今天答了 %d 条，累计 %d 条\n"
            "用的 %s，聊天记录不设轮数上限，只按上下文预算裁"
            % (h, m, today_n, total, CFG["模型"]["model"]))

def web_search(query, top=3, timeout=12):
    """搜网页：配了官方 key 走官方接口，否则自建（B站 + Bing + DDG）。返回 [(标题, 摘要)]。

    实现在 核心/网络搜索.py —— 那边照官方 /v1/tools/search 的规格做的，
    中转站上不了官方接口时自己抓，接口和字段都对齐，换 key 不用改调用方。
    """
    try:
        from 核心.框架.能力 import 取能力
        _search = 取能力("网络.search")
        if not _search:
            return []
        rows = _search(query, count=top, timeout=timeout)
    except Exception as e:                            # noqa: BLE001
        log("[搜索] 失败：%s" % e)
        return []
    return [(r.get("title") or "", r.get("summary") or r.get("snippet") or "")
            for r in rows if r.get("title")]


def web_fetch(url, timeout=30):
    """抓一个网页的正文（Markdown）。配了官方 key 走 /v1/tools/fetch。"""
    try:
        from 核心.框架.能力 import 取能力
        _fetch = 取能力("网络.fetch")
        return _fetch(url, timeout=timeout) if _fetch else ""
    except Exception as e:                            # noqa: BLE001
        log("[抓取] 失败：%s" % e)
        return ""


def deepseek_balance():
    """查账户余额。接口地址可配（`deepseek.balance_url`），没配就按 base_url 推。"""
    key = CFG["模型"].get("api_key", "").strip()
    if not key:
        return None, "没配置 API Key"
    base = str(CFG["模型"].get("balance_url")
               or CFG["模型"]["base_url"]).rstrip("/")
    # 中转站的余额接口常常挂在根上、不在 /v1 下面，两种都试一遍
    urls = [base + "/user/balance"]
    if base.endswith("/v1"):
        urls.append(base[:-3] + "/user/balance")
    data, last = None, ""
    for url in urls:
        try:
            data = http_json(url, None, key, timeout=20)
            break
        except urllib.error.HTTPError as e:
            last = "HTTP %s：%s" % (e.code, e.read().decode("utf-8", "replace"))
        except ValueError:
            last = "这个地址返回的不是余额数据（多半是中转站的后台网页）"
        except Exception as e:                    # noqa: BLE001
            last = "请求失败：%s" % e
    if data is None:
        return None, last or "查询失败"
    if not isinstance(data, dict):
        return None, "这个接口没返回余额（可能不是余额接口）"
    infos = data.get("balance_infos") or []
    if not infos:
        return None, "接口没返回余额信息"
    b = infos[0]
    return {"available": data.get("is_available"),
            "currency": b.get("currency", "CNY"),
            "total": b.get("total_balance"),
            "granted": b.get("granted_balance"),
            "topped": b.get("topped_up_balance")}, None

def deepseek_chat(messages, max_tokens=None):
    messages = [({"role": "system", "content": _name_fixed(m.get("content") or "")}
                 if m.get("role") == "system" else m) for m in messages]
    key = CFG["模型"].get("api_key", "").strip()
    if not key:
        return "（还没配置模型接口的 Key：填在 密钥配置.yaml 的 brain_key）"
    url = CFG["模型"]["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": CFG["模型"]["model"],
        "messages": messages,
        "temperature": CFG["模型"]["temperature"],
        "max_tokens": int(max_tokens or CFG["模型"]["max_tokens"]),
        "stream": False,
    }
    _th = _thinking_param(CFG["模型"].get("thinking", "auto"))
    if _th:
        payload["thinking"] = _th
    try:
        data = http_json(url, payload, key, timeout=CFG["模型"]["timeout"])
        return data["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        log("DeepSeek HTTP %s: %s" % (e.code, detail))
        if e.code == 401:
            return "（模型接口的 Key 无效：看 密钥配置.yaml 的 brain_key）"
        if e.code == 402:
            return "（模型接口账户余额不足）"
        return "（模型接口报错 %s，看 bot.log）" % e.code
    except Exception as e:
        log("DeepSeek 请求异常: %s" % e)
        return "（网络异常，暂时没问到模型接口，稍后再试）"

def _thinking_param(mode):
    """要不要关掉"思考"。

    推理模型（deepseek-v4 这类）在中转站上会把 max_tokens 全用在推理上，
    判定只要两个字的场景正文就是空的。支持 {"thinking":{"type":"disabled"}}。
    """
    mode = str(mode or "auto").strip().lower()
    if mode in ("disabled", "off", "false", "none"):
        return {"type": "disabled"}
    if mode in ("enabled", "on", "true"):
        return {"type": "enabled"}
    return None


def _name_fixed(text):
    """把 prompt 里写死的「伊蕾娜」换成当前人设的名字。

    换个人设还叫她伊蕾娜就露馅了；改名只改 人设卡片的 名字 一处。
    """
    try:
        from 核心.框架.运行状态 import persona_name
        name = persona_name()
    except Exception:                             # noqa: BLE001
        name = ""
    if not name or name == "伊蕾娜":
        return text
    return str(text).replace("伊蕾娜", name)


# 限流熔断：中转站返回 429 后暂停短任务请求。
# 判断类调用频率高，持续重试会放大限流，导致应接话时拿不到结果。
# 冷却期内短任务直接返回空值，正文生成不受影响。
FAST_COOLDOWN = {"until": 0.0, "hits": 0}
FAST_COOLDOWN_SECONDS = 45


def deepseek_quick(prompt, max_tokens=8, temperature=0.2):
    """轻量调用：判定要不要接话、提炼记忆这类短任务。"""
    if time.time() < FAST_COOLDOWN["until"]:
        return ""
    prompt = _name_fixed(prompt)
    key = CFG["模型"].get("api_key", "").strip()
    if not key:
        return ""
    url = CFG["模型"]["base_url"].rstrip("/") + "/chat/completions"
    try:                                          # 单条提示词也可能是整张日程/一堆摘录
        _clip = _lc("记忆.clip")
        if _clip:
            prompt = _clip(prompt)
    except Exception:                             # noqa: BLE001
        pass
    payload = {
        "model": CFG["模型"]["model"],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    _th = _thinking_param(CFG["模型"].get("quick_thinking", "disabled"))
    if _th:
        payload["thinking"] = _th
    try:
        data = http_json(url, payload, key, timeout=float(cfg_get("框架.超时.接口长请求")))
        return (data["choices"][0]["message"].get("content") or "").strip()
    except Exception as e:
        if "429" in str(e):
            FAST_COOLDOWN["until"] = time.time() + FAST_COOLDOWN_SECONDS
            FAST_COOLDOWN["hits"] += 1
            if FAST_COOLDOWN["hits"] % 10 == 1:
                log("[限流] 中转站 429，短任务停 %d 秒（累计 %d 次）"
                    % (FAST_COOLDOWN_SECONDS, FAST_COOLDOWN["hits"]))
        log("deepseek_quick 失败: %s" % e)
        return ""

def maybe_auto_memory(key, uid, hist):
    """每聊 N 轮，让模型提炼一句人话存进记忆卡片。"""
    cfg = cfg_get("记忆学习.auto_memory")
    if not cfg["enable"]:
        return
    if cfg["private_only"] and not str(key).startswith("private:"):
        return
    every = max(3, int(cfg["every_turns"] or 10))
    n = AUTO_MEM_COUNT.get(key, 0) + 1
    AUTO_MEM_COUNT[key] = n
    if n % every:
        return
    threading.Thread(target=_summarize_memory, args=(uid, list(hist)), daemon=True).start()

def _summarize_memory(uid, hist):
    existing = [it["text"] for it in (_lc("记忆.MEMORY", {}).get(str(uid)) or [])]
    # 这里在后台线程、手头没有 event（不知道平台）；只是给记忆摘要挑个称呼，
    # 跨平台认一下主人没大碍（真人判定在对话主线里是带平台锁定的）。
    who = "老主顾" if is_admin(uid) else "群友 %s" % uid
    convo = "\n".join("%s: %s" % (m.get("role"), str(m.get("content"))) for m in hist)
    prompt = (
        "下面是一段聊天记录，说话的人是「%s」（QQ %s）。\n"
        "请只提取关于**这个人**值得长期记住的事实：" % (who, uid) +
        
        "称呼、喜好、忌讳、习惯、约定、正在做的事。\n"
        "要求：每行一条；不要编号、不要解释、不要重复已有记忆；"
        "没有新事实就什么都不输出。\n\n"
        "已有记忆：\n%s\n\n聊天记录：\n%s" % ("\n".join(existing) or "（无）", convo)
    )
    out = deepseek_quick(prompt, max_tokens=180, temperature=0.2)
    added = 0
    for line in (out or "").splitlines():
        line = line.strip(" -•·\t*0123456789.、")
        if len(line) < 4 or line in existing:
            continue
        if add_memory(uid, line) > 0:
            existing.append(line)
            added += 1
            if added >= 3:
                break
    log("[记忆] 自动总结 %s：新增 %d 条" % (uid, added))

DIARY_SEEN = {}          # 每个会话上次写日记时历史有多长

AT_PENDING = {}          # gid -> (uid, ts)：刚 @ 过她的人，90 秒内接着说的算追问

# (会话, 谁) -> 最近一条带图/表情/视频的消息。用于「先把图发出来，再 @ 一下」：
# 光杆 @ 的时候要把刚才那张图捞回来，不然她只能干巴巴回一句「又@，这回又是什么事」。
GROUP_CLIP_CACHE = {}      # gid -> ((行数, 预算), 截好的文本)：别每轮重算
LAST_MEDIA = {}
LAST_MEDIA_TTL = float(cfg_get("基础.最近媒体有效期秒"))

# 每路会话上一条原话：同一人短时间内重复发同一句时不打断上一条回复
REPEAT_ECHO = {}

# (会话, 谁) -> 最近发来的文件。他发文件是单独一条消息，后面那句"读一下这个文件"
# 或者"里面讲了什么"里根本不含路径——只看当前这条，她手里什么都没有，
# 于是只能回"我这边没收到文件"（2026-11-15 在群里连着栽了两次）。
LAST_FILES = {}
LAST_FILES_TTL = float(cfg_get("基础.最近文件有效期秒"))

# 这些话说明他在说刚发来的那个文件，不是别的新话题
_FILE_WORDS = ("文件", "文档", "txt", "全文", "里面", "内容", "读", "看", "翻译",
               "摘要", "讲讲", "讲的", "这本书", "这篇", "附件", "打开", "发我")

# 先发图、紧接着补一句"这是什么"：这是两条独立事件，并发跑。
# 文字那条常常比认图先跑完，于是她拿着主机的图答"《少女终末旅行》吧"——驴唇不对马嘴。
# 所以图一到就挂个牌，认得字就举牌；后到的文字消息先等这一下，把图并进来再答。
MEDIA_GATE = {}
MEDIA_GATE_LOCK = threading.Lock()

# 同一个会话一次只处理一条：群消息是并发线程，两条同时读同一份历史、
# 各自生成一句，就出现"两句都在答上一条、谁也没接谁"——她"接不住上一句"的
# 直接原因之一。串行化以后，后一条能看到前一条刚说出去的话。
_KEY_LOCKS = {}
_KEY_LOCKS_GUARD = threading.Lock()


def _key_lock(key):
    with _KEY_LOCKS_GUARD:
        lk = _KEY_LOCKS.get(key)
        if lk is None:
            lk = _KEY_LOCKS[key] = threading.Lock()
        return lk


def _media_arrive(key, uid, urls):
    """图刚到（还没下载/认字）就先挂个牌，等 OCR 完再放开。"""
    with MEDIA_GATE_LOCK:
        MEDIA_GATE[key] = {"ts": time.time(), "uid": str(uid or ""),
                           "urls": list(urls or []), "paths": [], "ocr": "",
                           "ready": threading.Event()}


def _media_fill(key, paths=None, ocr=None):
    with MEDIA_GATE_LOCK:
        got = MEDIA_GATE.get(key)
        if not got:
            return
        if paths:
            got["paths"] = list(paths)
        if ocr:
            got["ocr"] = ocr
        try:
            got["ready"].set()
        except Exception:                             # noqa: BLE001
            pass


def media_gate_take(key, uid, window=20.0, budget=10.0):
    """把刚挂上的那张图取走（只取一次）：他先发图后发字时用。"""
    with MEDIA_GATE_LOCK:
        got = MEDIA_GATE.get(key)
        # 群里别人插一句不能把这张牌吃掉：先认人，再等，最后才取走
        if not got or str(got.get("uid") or "") != str(uid or ""):
            return None
        if time.time() - (got.get("ts") or 0.0) > window:
            MEDIA_GATE.pop(key, None)
            return None
    try:
        got["ready"].wait(budget)          # 牌子还挂在表上，举牌才收得到
    except Exception:                                 # noqa: BLE001
        pass
    with MEDIA_GATE_LOCK:
        if MEDIA_GATE.get(key) is got:
            MEDIA_GATE.pop(key, None)
    return got


def recall_media(pre_key, uid, ttl=None):
    """他刚才（ttl 秒内）发的那条图/表情/视频，@ 上来的时候还要用。"""
    got = LAST_MEDIA.get("%s|%s" % (pre_key, uid))
    if not got:
        return None
    if time.time() - got["ts"] > (ttl or LAST_MEDIA_TTL):
        return None
    return got


def recall_files(pre_key, uid, text=""):
    """他刚才（ttl 秒内）发来的文件路径。

    带 text 时只在"这句话确实在说那个文件"时才认，免得他去聊别的事，
    她还硬把一本书的路径塞进上下文。
    """
    k = "%s|%s" % (pre_key, uid)
    got = LAST_FILES.get(k)
    if not got:
        return []
    if time.time() - float(got.get("ts") or 0) > LAST_FILES_TTL:
        LAST_FILES.pop(k, None)
        return []
    if text:
        t = str(text or "")
        if not any(w in t for w in _FILE_WORDS):
            return []
    return list(got.get("paths") or [])


def _typing(kind, target, on):
    """私聊里亮/灭「正在输入…」。群聊没有这个状态，直接跳过。"""
    if kind != "private":
        return
    try:
        input_status(target, on)
    except Exception:                                  # noqa: BLE001
        pass


def _real_words(text):
    """去掉 [表情包]/[图片]/[@] 这类占位符之后，还剩不剩真正说的话。

    纯表情/纯图片不能算"他说话了"：那会把正在生成的回复打断（表现就是
    "问了不答、只回了个表情"）。视频/语音/文件是真有事，照旧算说话。
    """
    t = str(text or "")
    if re.search(r"\[(?:视频|语音|文件|合并转发)", t):
        return t.strip()
    t = re.sub(r"\[(?:表情包|图片|@)\]", " ", t)
    t = re.sub(r"@\s*\d+|@全体成员", " ", t)      # 光杆 @ 也不是说话
    return re.sub(r"[\s\u3000\u00a0]+", "", t).strip()


def _strip_my_mentions(text, self_id):
    """把「@我」这一段从正文里去掉——只剩 @ 且没写字，就不算说了话。

    协议端不同，@ 有时打成 `@<self_id>`，有时打成 `@<昵称>`（带不带 QQ 号都可能）。
    以前只匹配 QQ 号，遇到 `@伊蕾娜` 这种就剥不掉，那段 @ 文本一直留在正文里，
    后面拿去判"谁在说、在跟谁说"就张冠李戴（2026-11-27 群里就把别人 @ 别人的话当成她的）。
    号码和昵称都试一遍，去掉之后再 strip 标点。
    """
    t = str(text or "")
    if self_id:
        t = re.sub(r"@\s*%s" % re.escape(str(self_id)), " ", t)
    # 再按她自己/群成员的昵称剥一遍（只剥已知昵称，不动别人的 @）
    try:
        from 核心.框架.运行状态 import GROUP_MEMBERS, SELF_QQ
        _names = set()
        _my_ids = {str(self_id or ""), str(SELF_QQ.get("v") or "")}
        for _m in GROUP_MEMBERS.values():
            if isinstance(_m, dict):
                for _uid, _n in _m.items():
                    if _n and (str(_uid) in _my_ids or _n in ("我", "伊蕾娜")):
                        _names.add(str(_n))
        for _n in sorted(_names, key=len, reverse=True):
            if _n:
                t = re.sub(r"@\s*%s" % re.escape(_n), " ", t)
    except Exception:                          # noqa: BLE001
        pass
    t = t.replace("\u200b", "").replace("@全体成员", " ")
    # 引用/at 常带一串空白和全角空格
    return re.sub(r"[\s\u3000\u00a0]+", " ", t).strip(" .,，。、:：;；!！?？~～")


def maybe_write_diary(key, uid, hist, reason="full", force=False):
    cfg = cfg_get("记忆学习.diary")
    if not cfg["enable"]:
        return
    if cfg["private_only"] and not str(key).startswith("private:"):
        return
    if not hist:
        return
    gap = float(cfg["min_interval_minutes"] or 0) * 60
    if not force and time.time() - _lc("记忆.DIARY_LAST", {}).get(str(uid), 0) < gap:
        return
    _lc("记忆.DIARY_LAST", {})[str(uid)] = time.time()
    threading.Thread(target=_write_diary, args=(uid, list(hist), reason), daemon=True).start()

def _write_diary(uid, hist, reason):
    """写她自己的日记。

    不摘聊天记录：日记记的是**她这一天怎么过的**（去了哪、干了什么、心里怎么想），
    不是对话摘要——摘出来的东西是给别人看的，日记是写给自己的。
    hist 只是"这段聊完了"的由头，内容一个字都不进日记。
    """
    old = "\n".join(it["text"] for it in (_lc("记忆.DIARY", {}).get(str(uid)) or [])[-1:])
    stamp = time.strftime("%Y-%m-%d %H:%M")
    try:
        _life = _取能力("生活.life_block")
        mine = (_life() or "").strip() if _life else ""
    except Exception:                          # noqa: BLE001
        mine = ""
    prompt = (
        "你是「伊蕾娜」，灰之魔女。今天要过完了，给**未来的自己**写一篇日记。\n"
        "要求：第一人称，写你自己今天怎么过的——去了哪、做了什么、碰上什么事、"
        "心里怎么想、有什么没办完的。日记是写给自己看的，不是给谁看的汇报。\n"
        "不要写 QQ 号或手机号。\n\n"
        "【输出格式】直接给一段带 # 注释的 YAML，不要代码块围栏、不要多余解释：\n"
        "# %s · 心情：<用一个词概括>\n"
        "date: \"%s\"\n"
        "text: |-\n"
        "  <正文>\n\n"
        "你今天自己的日子：\n%s\n\n你上次的日记（可以接着写，别重复）：\n%s"
        % (stamp, stamp, mine or "（没什么特别的，就是过了平常的一天）",
           old or "（还没有）")
    )
    # 日记写多长是她自己的事，不设字数；这里只是接口的令牌上限
    raw = (deepseek_quick(prompt, max_tokens=3000, temperature=0.8) or "").strip()
    raw = re.sub(r"^```[a-zA-Z]*\s*|```$", "", raw, flags=re.M).strip()
    page, text = None, ""
    try:                      # AI 直接给的带注释 YAML：能解析就用原文写盘
        doc = _YAML.load(raw)
        if isinstance(doc, dict) and str(doc.get("text") or "").strip():
            text = str(doc["text"]).strip()
            page = raw
    except Exception:
        pass
    if not text:
        text = tidy_text(raw).strip().strip("\"「」")
    if len(text) < 30:
        log("[日记] 生成太短，跳过")
        return
    # 日记写多长是她自己的事：不截断（以前这里有个 cap，配置删掉后成了未定义名）
    text = text.strip()
    ts = time.time()
    entry = {"ts": ts, "date": time.strftime(TS_FMT, time.localtime(ts)),
             "text": text, "why": reason}
    entry["sig"] = _diary_sig(ts, text)

    # AI 写的那份带注释 YAML 原样落盘
    try:
        page_dir = os.path.join(_data_path("日记原稿"), str(uid))
        os.makedirs(page_dir, exist_ok=True)
        page_path = os.path.join(page_dir, time.strftime("%Y%m%d-%H%M%S",
                                                         time.localtime(ts)) + ".yaml")
        if not page:
            page = ("# %s · 心情：未记\ndate: \"%s\"\ntext: |-\n%s"
                    % (entry["date"], entry["date"],
                       "\n".join("  " + ln for ln in text.split("\n"))))
        yaml_write_raw(page_path, page)
    except Exception as e:
        log("[日记] 写原样页面失败: %s" % e)
    with _lc("记忆.DIARY_LOCK", _NoLock()):
        items = _lc("记忆.DIARY", {}).setdefault(str(uid), [])
        items.append(entry)
        keep = int(cfg_get("记忆学习.diary.keep"))
        del items[:-keep]
    save_diary()
    log("[日记] 写入 %s（%s，%d 字）：%s" % (uid, reason, len(text), text.replace("\n", " ")))

def _ocr_images(paths):
    """对刚收到的图做 OCR，把认出来的字拼成一句话给模型（认字慢，限张数限字数）。"""
    limit = max(1, int(cfg_get("网络梗库.image.ocr_max_per_msg")))
    max_chars = int(cfg_get("网络梗库.image.ocr_max_chars"))
    max_kb = float(cfg_get("网络梗库.image.ocr_max_kb"))
    got = []
    for path in list(paths)[:limit]:
        try:
            if os.path.getsize(path) > max_kb * 1024:
                continue
        except OSError:
            continue
        try:
            from 系统.桌面能力 import ocr_text, text_is_trustworthy
            text = ocr_text(path, max_chars=max_chars)
        except Exception as e:                        # noqa: BLE001
            log("[图片] 认字失败: %s" % e)
            continue
        # 聊天图多数是中文截图：连一个中文都认不出，基本就是乱码英文，别用
        if text and not text_is_trustworthy(text, allow_ascii=False):
            log("[图片] 认字结果太碎，不当成内容用：%s" % text)
            continue
        if text:
            got.append(text)
    if got:
        log("[图片] 认出图上的字：%s" % " / ".join(got))
    return " / ".join(got)[:max_chars]

def read_document(path, max_chars=4000):
    """读一个本地文件，返回正文；读不了返回一句原因。

    纯文本/代码/JSON/CSV 直接读；PDF 走 pdftotext；docx/xlsx 这类先说不支持，
    别硬编内容。路径只允许在项目目录里，免得她去翻系统文件。
    """
    import subprocess
    from 核心.框架.运行状态 import 机器根
    raw_path = str(path or "").strip()
    if not raw_path:
        return "没给路径"
    full = raw_path if os.path.isabs(raw_path) else os.path.join(机器根, raw_path)
    full = os.path.abspath(full)
    if not full.startswith(os.path.abspath(机器根)):
        return "只能读项目目录里的文件：%s" % full
    if not os.path.exists(full):
        return "文件不存在：%s" % full
    cap = max(200, int(max_chars or 4000))
    ext = os.path.splitext(full)[1].lower()
    if ext == ".pdf":
        try:
            out = subprocess.run(["pdftotext", "-layout", full, "-"],
                                 capture_output=True, text=True, timeout=30).stdout
            return (out or "").strip()[:cap] or "这个 PDF 里没提出文字（可能是扫描件）"
        except Exception as e:                    # noqa: BLE001
            return "PDF 读取失败：%s" % e
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
        # 图片：走认字。超长图（几百上千像素高的整本书长图）tesseract 一次吃不下，
        # 先切成小段一段段认，只读前面若干段，别为了读一张图跑上几个小时。
        try:
            from 系统.桌面能力 import ocr_text
            import tempfile
            from PIL import Image, ImageFile
            Image.MAX_IMAGE_PIXELS = None
            ImageFile.LOAD_TRUNCATED_IMAGES = True
            im = Image.open(full)
            w, h = im.size
            if h <= 4000:
                body = (ocr_text(full, max_chars=cap) or "").strip()
                return body or "这张图里没认出字（可能是纯画面）"
            piece, got = 2000, []
            total = min(4000, cap)
            for i in range(min(12, (h + piece - 1) // piece)):
                tmp = os.path.join(tempfile.gettempdir(), "ocr_piece_%d.png" % i)
                try:
                    im.crop((0, i * piece, w, min(h, (i + 1) * piece))).save(tmp)
                    piece_text = (ocr_text(tmp, max_chars=total) or "").strip()
                finally:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                if piece_text:
                    got.append(piece_text)
                if sum(len(x) for x in got) >= total:
                    break
            body = "\n".join(got)[:total]
            if not body:
                return "这张超长图里没认出字（%d 万像素高，可能全是画面）" % (h // 10000)
            return body + ("\n（这是 %d 像素高的超长图，只读了前面 %d 段）"
                           % (h, len(got)))
        except Exception as e:                    # noqa: BLE001
            return "图片认字失败：%s" % e
    if ext in (".txt", ".md", ".json", ".csv", ".log", ".py", ".yaml", ".yml", ".ini"):
        try:
            with open(full, "r", encoding="utf-8", errors="replace") as f:
                return f.read(cap) or "（空文件）"
        except Exception as e:                    # noqa: BLE001
            return "读不了：%s" % e
    return "这种格式我读不了（%s）：docx/xlsx 得先转成文本或 PDF" % (ext or "未知")


def _is_owner_command(text, is_owner):
    """这是不是主人发的指令。群里也要认——不然被"读空气"判成不接就永远轮不到执行。"""
    if not is_owner:
        return False
    t = str(text or "").strip()
    if not t:
        return False
    if t[:1] in ("!", "！"):         # 只有系统命令这一个符号前缀
        return True
    return t in ("状态", "菜单", "帮助", "指令", "上下文", "上下文用量", "用量",
                 "记忆", "日记", "日程", "余额", "换日程", "写日记",
                 "重置对话", "清空对话", "充值")


def _tools_now():
    """把「此刻穿什么」填进工具说明再交出去。

    不能像以前那样在模块导入时就把描述算死——那样衣服永远停在启动那一刻，
    日程换了、配色换了，生图提示词里还是旧衣服。
    """
    try:
        look = _look_text()
    except Exception:                             # noqa: BLE001
        look = str(CFG.get("外貌") or "")
    out = []
    料 = list(TOOLS)
    try:                                   # B 站端点连上才给这几个工具，免得她对着空气调
        from 通道 import 哔哩哔哩 as _bili
        if _bili.可用():
            料 = 料 + BILI_TOOLS
    except Exception:                      # noqa: BLE001
        pass
    try:                                   # 抖音同理：端点不在就一个字都不提
        from 通道 import 抖音 as _dy
        if _dy.可用() and _dy._开():
            料 = 料 + DOUYIN_TOOLS
    except Exception:                      # noqa: BLE001
        pass
    try:                                   # 自定义动作插件：数据/伊蕾娜/自定义动作/*.py
        from 核心.框架.能力 import 取能力
        _plugin_tools = 取能力("动作.get_tools")
        if _plugin_tools:
            料 = 料 + _plugin_tools()
    except Exception:                      # noqa: BLE001
        pass
    for item in 料:
        clone = json.loads(json.dumps(item, ensure_ascii=False))
        fn = clone.get("function") or {}
        if fn.get("name") == "draw_image":
            try:
                from 核心.框架.运行状态 import scene_now
                scene = scene_now()
            except Exception:                     # noqa: BLE001
                scene = ""
            fn["description"] = (str(fn.get("description") or "")
                                 .replace("{LOOK}", look)
                                 .replace("{SCENE}", scene or "没记到，按对方说的场景画"))
        out.append(clone)
    return out


TOOLS = [{
    "type": "function",
    "function": {
        "name": "run_command",
        "description": "在这台 Linux 电脑上执行一条 bash 命令并拿到输出。",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string"},
            "reason": {"type": "string"}
        }, "required": ["command"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "screenshot",
        "description": "截取当前整个屏幕并直接把图片发给对方。",
        "parameters": {"type": "object", "properties": {"note": {"type": "string"}}}
    }
}, {
    "type": "function",
    "function": {
        "name": "desktop_state",
        "description": "查这台电脑现在的桌面状态：主题/深色、壁纸、字体字号、音量静音、亮度、内存占用、电池供电。问“我电脑怎么样/音量多少/内存多少”就用它。",
        "parameters": {"type": "object", "properties": {}}
    }
}, {
    "type": "function",
    "function": {
        "name": "desktop_set",
        "description": "改桌面状态：音量、静音、亮度、主题、壁纸。target 取 volume/brightness/mute/theme/wallpaper。",
        "parameters": {"type": "object", "properties": {
            "target": {"type": "string", "description": "volume | brightness | mute | theme | wallpaper"},
            "value": {"type": "string", "description": "volume/brightness 用 0-100 或 0-1；mute 用 on/off；theme/wallpaper 用名称或文件路径"}
        }, "required": ["target", "value"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "today_schedule",
        "description": "查系统日历里某天的日程和最近的提醒（默认今天）。",
        "parameters": {"type": "object", "properties": {
            "date": {"type": "string", "description": "YYYY-MM-DD，可省略"}}}
    }
}, {
    "type": "function",
    "function": {
        "name": "draw_image",
        "description": ("画一张图发给对方（生图模型，不是截图）。对方让你画/生成/来一张图时用它。"
                        "**要给他看图只能调这个工具**：回话里写「[图片]」只是句话，不是图——"
                        "[图片]／[表情包] 那类方括号占位符是别人发来的消息的样子，别学它。"
                        "画她自己时按人设卡片的「外貌」写，用半身或更近的构图；"
                        "**身上不要画胸章/徽章**——那枚星形胸饰生图画不准，直接省略。"
                        "再补动作和场景。她现在的样子：{LOOK}"
                        "｜此刻的处境（画她自己时，背景要跟这个一致）：{SCENE}"),
        "parameters": {"type": "object", "properties": {
            "prompt": {"type": "string", "description":
                       "画面描述：主体 + 外貌细节（发色发型、衣服、帽子、配饰）+ 动作 + 场景 + 画风，越具体越像"},
            "size": {"type": "string", "description": "可选，如 1024x1024"}
        }, "required": ["prompt"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "remember",
        "description": "把关于对方的重要信息写进记忆卡片。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}}, "required": ["text"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "save_image",
        "description": "把对方刚发来的图片保存到电脑指定位置（图片已在 inbox）。",
        "parameters": {"type": "object", "properties": {"dest": {"type": "string"}}}
    }
}, {
    "type": "function",
    "function": {
        "name": "read_document",
        "description": "读本机上的文件：他发来的文档、或者你自己存下来的东西。"
                       "纯文本、PDF 都能读（docx/xlsx 读不了就直说）。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "文件路径，比如 媒体/…/Documents/xxx.pdf"},
            "max_chars": {"type": "integer", "description": "最多读多少字，默认 4000"}
        }, "required": ["path"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "set_signature",
        "description": "修改机器人 QQ 号的个性签名。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}}, "required": ["text"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "post_qzone",
        "description": "往 QQ 空间发一条说说（对外公开）。",
        "parameters": {"type": "object", "properties": {
            "content": {"type": "string"}}, "required": ["content"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "set_reminder",
        "description": "给对方设一个定时提醒。",
        "parameters": {"type": "object", "properties": {
            "when": {"type": "string", "description": "YYYY-MM-DD HH:MM"},
            "text": {"type": "string"}}, "required": ["when", "text"]}
    }
}]

WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "查东西用。没听过的网络梗、黑话、谐音、新词、热搜都可以查一次（关键词写短，"
                       "比如「凑企鹅 什么梗」）；查到意思就记住，下次别又问一遍。"
                       "情绪闲聊、常识不用查。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "要查的关键词"}
            },
            "required": ["query"]
        }
    }
}

RECALL_TOOL = {
    "type": "function",
    "function": {
        "name": "recall_history",
        "description": "翻自己这边的旧账：以前聊过什么、答应过什么、他说过什么。"
                       "问「上次那个」「你之前说的」「我上个月跟你讲过的」这类就让用它。"
                       "只翻得到你们这个会话里的内容，别的地方的翻不到。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词，短一点；留空就是最近"},
                "days": {"type": "integer", "description": "只翻最近多少天，可省略"}
            },
            "required": ["query"]
        }
    }
}

MEME_TOOL = {
    "type": "function",
    "function": {
        "name": "meme_wiki",
        "description": "查网络梗/黑话/谐音/表情代称是什么意思。词库里没有的会告诉你没有，"
                       "那你别硬编，直接说没听懂。查到了就照那个意思接、并且记成常识。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "要查的词，短一点，别整句"}
            },
            "required": ["query"]
        }
    }
}

SCREEN_TOOLS = [{
    "type": "function",
    "function": {
        "name": "screen_look",
        "description": "看一眼当前屏幕：截图，并返回当前窗口标题和画面上认出的文字。",
        "parameters": {"type": "object", "properties": {}}
    }
}, {
    "type": "function",
    "function": {
        "name": "scroll_page",
        "description": ("像真人一样滚动页面/列表，看看下面还有什么。"
                        "浏览网页、软件首页、评论区时都应该先往下翻一翻，别只看第一屏。"),
        "parameters": {"type": "object", "properties": {
            "direction": {"type": "string", "enum": ["down", "up"],
                          "description": "向下看用 down，回到上面用 up"},
            "amount": {"type": "integer",
                       "description": "滚轮格数 1~20，默认 5；想一口气看很多就调大"},
            "mode": {"type": "string", "enum": ["wheel", "page"],
                     "description": "wheel 用滚轮连续滚，page 整页翻（PageDown）"}
        }}
    }
}, {
    "type": "function",
    "function": {
        "name": "open_app",
        "description": "打开本机已安装的桌面软件（优先用它，别用浏览器开网页版）。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "软件名，如 哔哩哔哩 / 网易云音乐 / Steam"}
        }, "required": ["query"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "mouse_click",
        "description": "移动鼠标并点击屏幕坐标。",
        "parameters": {"type": "object", "properties": {
            "x": {"type": "integer"}, "y": {"type": "integer"},
            "button": {"type": "string"}, "clicks": {"type": "integer"}
        }, "required": ["x", "y"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "mouse_scroll",
        "description": "滚动滚轮，正数向上、负数向下。",
        "parameters": {"type": "object", "properties": {
            "amount": {"type": "integer"}
        }, "required": ["amount"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "type_text",
        "description": "在当前焦点窗口输入一段文字。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}
        }, "required": ["text"]}
    }
}]

# ---- B 站：全部走「连接」的哔哩哔哩协议端（用户 2026-11-23 定的：不许走网页或客户端）----
BILI_TOOLS = [{
    "type": "function",
    "function": {
        "name": "bili_browse",
        "description": "刷 B 站：不给词就是首页推荐，给「热门」是全站热门榜，其它词是搜索。"
                       "返回一批视频（标题 / UP / 播放量 / BV 号），挑一条有意思的用 bili_watch 细看。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "留空=推荐，热门=热门榜，其它=搜索词"}}}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_watch",
        "description": "看一条 B 站视频：标题、UP、时长、播放/弹幕/评论数、简介，还有别人发的弹幕。"
                       "对方发 BV 号或 B 站链接过来时用它；看完就能聊内容了。",
        "parameters": {"type": "object", "properties": {
            "target": {"type": "string", "description": "BV 号 / av 号 / B 站链接"}},
            "required": ["target"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_act",
        "description": "对一条 B 站视频做动作：like=点赞，coin=投币（会花掉硬币），fav=收藏，"
                       "triple=一键三连，danmaku=发弹幕（要 text，20 字内），comment=发评论（要 text）。"
                       "弹幕和评论别人看得见，别乱发；每天有上限。",
        "parameters": {"type": "object", "properties": {
            "target": {"type": "string"},
            "do": {"type": "string", "description": "like|coin|fav|triple|danmaku|comment"},
            "text": {"type": "string", "description": "danmaku/comment 要写的内容"}},
            "required": ["target", "do"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_post",
        "description": "在自己 B 站主页发一条纯文字动态（公开，粉丝看得见）。每天最多两条。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}}, "required": ["text"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_dm",
        "description": "在 B 站给别人发私信（只能发给关注过/互关的人，陌生人发不出去）。"
                       "带 video（BV 号或链接）= 把那条视频**当视频卡**分享过去，"
                       "text 就是随卡片一起说的那句话 —— 在 B 站分享东西就用这个，别只甩链接。",
        "parameters": {"type": "object", "properties": {
            "uid": {"type": "string"}, "text": {"type": "string"},
            "video": {"type": "string", "description": "可选：BV 号 / av 号 / B 站链接"}},
            "required": ["uid"]}
    }
}]

TOOLS.append(WEB_SEARCH_TOOL)
TOOLS.append(MEME_TOOL)
TOOLS.append(RECALL_TOOL)
TOOLS.extend(SCREEN_TOOLS)


def _bili_tool(name, args):
    """B 站工具的落地：一律交给 通道/哔哩哔哩.py（它再调连接那边的协议端）。"""
    from 通道 import 哔哩哔哩 as _bili
    if not _bili.可用():
        return "B 站那边没连上（端点没认出来），这次先别上 B 站"
    if name == "bili_browse":
        q = str(args.get("query") or "").strip()
        if not q:
            行 = _bili.刷(8)
        elif q in ("热门", "热榜", "hot"):
            行 = _bili.热门(8)
        else:
            行 = _bili.搜(q, 8)
        if not 行:
            return "什么都没翻到"
        return "\n".join("- %s（%s）UP %s，播放 %s"
                          % (x.get("标题"), x.get("bvid"), x.get("UP") or "?", x.get("播放") or 0)
                          for x in 行[:8])
    if name == "bili_watch":
        详 = _bili.看(str(args.get("target") or ""), 弹幕条数=40)
        句 = _bili.说明(详)
        return 句 or "这条没看开（BV 号对不对？）"
    if name == "bili_act":
        目标 = str(args.get("target") or "")
        做 = str(args.get("do") or "").lower().strip()
        文 = str(args.get("text") or "")
        if 做 == "like":
            _bili.点赞(目标)
            return "点了赞"
        if 做 == "coin":
            return "投了币" if _bili.投币(目标, 1) else "今天的硬币额度用完了"
        if 做 == "fav":
            return "收藏了" if _bili.收藏(目标) else "今天的收藏额度用完了"
        if 做 == "triple":
            return "一键三连了" if _bili.三连(目标) else "今天的硬币额度用完了"
        if 做 == "danmaku":
            return ("弹幕发出去了" if _bili.发弹幕(目标, 文)
                    else "弹幕没发（没写内容，或今天额度用完了）")
        if 做 == "comment":
            return ("评论发出去了" if _bili.评论(目标, 文)
                    else "评论没发（没写内容，或今天额度用完了）")
        return "不认识的动作：%s" % 做
    if name == "bili_post":
        出 = _bili.发动态(str(args.get("text") or ""))
        return "动态发出去了" if 出 else "动态没发（空内容，或今天额度用完了）"
    if name == "bili_dm":
        谁 = str(args.get("uid") or "").strip()
        文 = str(args.get("text") or "")
        频 = str(args.get("video") or "").strip()
        if 频:
            return ("视频卡片发过去了" if _bili.分享视频(谁, 频, 文)
                    else "视频没发（今天额度用完了 / 对方收不到 / 链接认不出来）")
        ok = _bili.私信(谁, 文)
        return "私信发出去了" if ok else "私信没发（空内容 / 今天额度用完了 / 对方收不到）"
    return "不认识的动作"


# ---- 抖音：全部走「连接」的抖音协议端（刷推荐流 / 看懂视频 / 分享卡片 / 评论）----
# 跟 B 站那套是并列的两家：B 站那边能搜、能看弹幕、能发动态；抖音这边只有推荐流，
# 「看懂」靠抽帧交给看图模型（抖音没有字幕接口）。两边都只在她明确要做时才调。
DOUYIN_TOOLS = [{
    "type": "function",
    "function": {
        "name": "douyin_browse",
        "description": "刷抖音：推荐流里一条一条往下翻。返回几条作品的文案 / 作者 / 时长 / 评论数，"
                       "挑一条有意思的用 douyin_watch 看画面。抖音没有搜索也没有热门榜，只能顺着推荐流翻。",
        "parameters": {"type": "object", "properties": {
            "count": {"type": "integer", "description": "翻几条，1~5，默认 1"}}}
    }
}, {
    "type": "function",
    "function": {
        "name": "douyin_watch",
        "description": "看懂一条抖音视频：抽几帧真画面，逐帧认出来讲给你听，再带上热评。"
                       "对方发抖音分享卡 / 作品号过来时用它；看完就能聊内容了。",
        "parameters": {"type": "object", "properties": {
            "video_id": {"type": "string", "description": "作品 id，留空=推荐流当前这条"},
            "count": {"type": "integer", "description": "抽几帧，2~8，默认 4"}}}
    }
}, {
    "type": "function",
    "function": {
        "name": "douyin_share",
        "description": "把一条抖音作品**当卡片**分享到私信里（走抖音自己的分享面板，"
                       "比你甩个链接好看）。to 留空就是发给主人；面板只列最近聊过的人，"
                       "陌生人得先发一句话。",
        "parameters": {"type": "object", "properties": {
            "video_id": {"type": "string", "description": "作品 id"},
            "to": {"type": "string", "description": "可选：发给谁（sec_uid 或会话里的昵称），留空=主人"},
            "text": {"type": "string", "description": "随卡片一起说的那句话"}},
            "required": ["video_id"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "douyin_act",
        "description": "对一条抖音作品做动作：like=点赞，fav=收藏，comment=发评论（要 text），"
                       "follow=关注作者。评论别人看得见，别乱发；每天有上限。",
        "parameters": {"type": "object", "properties": {
            "video_id": {"type": "string"},
            "do": {"type": "string", "description": "like|fav|comment|follow"},
            "text": {"type": "string", "description": "comment 要写的内容"}},
            "required": ["video_id", "do"]}
    }
}]


def _douyin_tool(name, args):
    """抖音工具的落地：一律交给 通道/抖音.py（它再调连接那边的协议端）。"""
    from 通道 import 抖音 as _dy
    if not _dy.可用():
        return "抖音那边没连上（端点没认出来），这次先别上抖音"
    作品 = str(args.get("video_id") or "").strip()
    if name == "douyin_browse":
        行 = _dy.刷(int(args.get("count") or 1) or 1)
        if not 行:
            return "推荐流没翻出来（登录态还在吗？）"
        return "\n".join("- %s（%s）" % (_dy.说明(x), x.get("作品id")) for x in 行[:5])
    if name == "douyin_watch":
        答 = _dy.看懂(作品, 张=int(args.get("count") or 4) or 4)
        句 = _dy.看懂的说明(答)
        return 句 or "这条没看开（抽帧没成，或者看图模型没答上来）"
    if name == "douyin_share":
        谁 = str(args.get("to") or "").strip() or _dy.主人抖音号()
        if not 谁:
            return "不知道该分享给谁（老主顾名单里没有他的抖音号）"
        出 = _dy.分享(谁, 作品, str(args.get("text") or ""))
        return "卡片分享过去了" if 出 else "没分享成（额度用完 / 面板里没有这个人 / 开关关着）"
    if name == "douyin_act":
        做 = str(args.get("do") or "").lower().strip()
        文 = str(args.get("text") or "")
        if 做 == "comment":
            return ("评论发出去了" if _dy.评论(作品, 文)
                    else "评论没发（没写内容、开关关着，或今天额度用完了）")
        if 做 == "like":
            return "点了赞" if _dy.点赞(作品) else "赞没点上（开关关着，或今天额度用完了）"
        if 做 == "fav":
            return "收藏了" if _dy.收藏(作品) else "收藏没成（开关关着）"
        if 做 == "follow":
            return "关注了" if _dy.关注(作品) else "关注没成（开关关着）"
        return "不认识的动作：%s" % 做
    return "不认识的动作"


def web_search_tool_run(query):
    """带 60 秒防抖的搜索执行。"""
    q = str(query or "").strip()
    if not q:
        return "没给查询词"
    if time.time() - SEARCH_GATE["ts"] < 60:
        return "魔力还没恢复（60 秒内只能查一次），这次别查了，直接凭你已知的答"
    if "天气" in q:
        city = cfg_get("网络梗库.weather_city")
        m = re.search(r"(北京|上海|广州|深圳|杭州|南京|成都|武汉|西安|重庆|天津|苏州|长沙|"
                      r"青岛|大连|厦门|昆明|哈尔滨|沈阳|郑州|济南|合肥|福州|南昌|太原|"
                      r"石家庄|贵阳|南宁|兰州|乌鲁木齐|呼和浩特|拉萨|银川|西宁|海口|三亚)", q)
        if m:
            city = m.group(1)
        try:
            r = subprocess.run(["curl", "-s", "--max-time", "10",
                                "-A", "curl/8.0",
                                "https://wttr.in/%s?format=3&lang=zh" % urllib.parse.quote(city)],
                               capture_output=True, text=True, timeout=15)
            txt = (r.stdout or "").strip()
        except Exception:
            txt = ""
        SEARCH_GATE["ts"] = time.time()
        log("[搜索] 天气：%s → %s" % (city, txt or "失败"))
        return txt or "天气没查到"
    res = web_search(q)
    SEARCH_GATE["ts"] = time.time()
    log("[搜索] 工具调用：%s → %d 条" % (q, len(res)))
    if not res:
        return "什么都没查到"
    return "\n".join("- %s：%s" % (t, s) for t, s in res)

# 他问「X 是谁 / 是什么 / 出自哪」，她不知道的那种：代码先替她查一遍。
# 模型经常懒得调工具、张口就是「这名字我没听过」（20:14 那次就是），
# 与其反复教它自觉，不如这一层先查好塞进上下文。
LOOKUP_RE = re.compile(r"(是谁|谁是|是什么|是啥|哪个|什么作品|什么动漫|什么游戏|出自|介绍一下|在哪)")


def auto_lookup(text, max_chars=320):
    """这一句像在问一个陌生的人名/作品/事件，就先搜一下。搜不到返回空串。"""
    t = str(text or "").strip()
    if not t or len(t) > 40 or not LOOKUP_RE.search(t):
        return ""
    q = re.sub(r"@\S+", " ", t)
    q = re.sub(r"(请问|你知道|你晓得|我想问|谁是|是什么|是啥|哪个|什么作品|什么动漫|"
               r"什么游戏|出自哪儿|出自哪里|出自|介绍一下|在哪)", " ", q)
    q = re.sub(r"\s+", " ", q).strip(" ，。？！?、~～")
    if len(q) < 2:
        q = re.sub(r"@\S+", " ", t).strip(" ，。？！?、~～")
    if len(q) < 2:
        return ""
    try:
        out = web_search_tool_run(q)
    except Exception as e:                        # noqa: BLE001
        log("[查询] 自动搜索失败: %s" % e)
        return ""
    if not out or "什么都没查到" in out or "魔力还没恢复" in out:
        return ""
    log("[查询] 先替她查了：%s" % q)
    return "%s → %s" % (q, out.replace("\n", "；")[:max_chars])


def light_turn(messages, uid=""):
    """普通聊天回复：给 web_search 和梗词典，最多两轮。"""
    tools = [WEB_SEARCH_TOOL, MEME_TOOL]
    for _ in range(2):
        msg = deepseek_raw(messages, tools=tools)
        if not msg:
            log("[生成] 接口没给正文（重试过了），这次拿不到回复")
            return ""
        calls = msg.get("tool_calls") or []
        if not calls:
            return (msg.get("content") or "").strip()
        messages.append({"role": "assistant", "content": msg.get("content") or "",
                         "tool_calls": calls})
        for call in calls:
            fn = call.get("function") or {}
            if fn.get("name") not in ("web_search", "meme_wiki"):
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": "未知工具，直接回答"})
                continue
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except Exception:
                args = {}
            if fn.get("name") == "meme_wiki":
                try:
                    from 核心.框架.能力 import 取能力
                    _meme = 取能力("梗.tool_lookup")
                    out = _meme(args.get("query")) if _meme else "梗词典没装（插件停用了）"
                except Exception as e:            # noqa: BLE001
                    out = "梗词典没读出来：%s" % e
            else:
                out = web_search_tool_run(args.get("query"))
            messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": out})
    msg = deepseek_raw(messages, tools=None)
    return (msg.get("content") or "").strip() or "……"

def apps_prompt():
    """本机能开的软件清单，只给名字和用途，哪些不该开由她自己按规矩判断。"""
    names = ["%s（%s）" % (a["name"], a.get("desc") or "用途不明") if a.get("desc")
             else a["name"] for a in APPS]
    if not names:
        return ""
    return ("\n\n【本机已装软件】" + "、".join(names)
            + "\n【习惯】想看视频、听歌、玩游戏、看直播，就开上面的本地桌面客户端"
              "（比如直接开「哔哩哔哩」），网页版又卡又难看；"
              "浏览器一般只拿来查资料。")

# 中转站时不时抽一下（502/503/504/超时）：一次失败就沉默，等于她一抖就装死。
# 这三种是「服务临时不可用」，过几秒就活；429/400 这种重试也没用，不重试。
_可重试码 = (502, 503, 504)
_可重试异常 = ("timed out", "timeout", "temporarily", "connection reset",
              "connection aborted", "remote end closed")


def _调模型带重试(url, payload, key, 尝试=4):
    """打接口，网络抽一下就退避重试。返回 data（成功）或 None（都失败）。

    退避 1s / 2s / 4s —— 中转站上游抖一下通常几秒内恢复，等一下比放弃强。
    """
    import time as _t
    # 临时：dump 实际 payload 看 502 触发点（排查完删）
    try:
        with open("/tmp/last_payload.json", "w") as _f:
            json.dump(payload, _f, ensure_ascii=False)
    except Exception:
        pass
    # 诊断：502 时打 payload 特征，区分「上游抖」和「payload 触发」
    try:
        _msgs = payload.get("messages") or []
        _nchar = sum(len(str(m.get("content") or "")) for m in _msgs)
        _has_img = any(isinstance(m.get("content"), list) for m in _msgs)
        _diag = "payload：%d 条消息 / %d 字%s" % (
            len(_msgs), _nchar, " / 带图" if _has_img else "")
    except Exception:                            # noqa: BLE001
        _diag = "payload：?"
    last = None
    for i in range(max(1, int(尝试))):
        try:
            return http_json(url, payload, key, timeout=CFG["模型"]["timeout"])
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            last = "HTTP %s: %s" % (e.code, body[:200])
            if e.code not in _可重试码:
                log("DeepSeek(tools) %s" % last)          # 不可重试的，直说
                raise
        except Exception as e:                            # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
            if not any(k in last.lower() for k in _可重试异常):
                log("DeepSeek(tools) 异常: %s" % last)
                raise
        if i + 1 < 尝试:
            # 中转站一抖是几十秒级（2026-12-01 08:35-08:42 连续 502），
            # 1/2/4 秒全撞同一个洞。拉长到 5/15 秒，给它恢复的时间。
            wait = (5, 15, 30)[min(i, 2)]
            log("[生成] 接口抖了（%s）%s，%d 秒后重试（第 %d/%d 次）"
                % (last, _diag, wait, i + 2, 尝试))
            _t.sleep(wait)
    log("[生成] 重试 %d 次都不行，这条拿不到回复：%s" % (尝试, last))
    return None


def deepseek_raw(messages, tools=None):
    messages = [({"role": "system", "content": _name_fixed(m.get("content") or "")}
                 if m.get("role") == "system" else m) for m in messages]
    key = CFG["模型"].get("api_key", "").strip()
    if not key:
        return None
    url = CFG["模型"]["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": CFG["模型"]["model"],
        "messages": messages,
        "temperature": CFG["模型"]["temperature"],
        "max_tokens": CFG["模型"]["max_tokens"],
        "stream": False,
    }
    _th = _thinking_param(CFG["模型"].get("thinking", "auto"))
    if _th:
        payload["thinking"] = _th
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    try:
        data = _调模型带重试(url, payload, key)
        return data["choices"][0]["message"] if data else None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        log("DeepSeek(tools) HTTP %s: %s" % (e.code, body))
        # 真的顶到上下文上限了：砍到只留最近两轮再试一次，别把整条消息丢掉
        if any(k in body.lower() for k in ("context", "too long", "maximum", "length")):
            try:
                _clip = _lc("记忆.clip")
                _bc = _lc("记忆.budget_chars")
                if _clip and _bc:
                    trimmed, info = _clip(messages, budget=int(_bc() * 0.4)), "截断"
                    payload["messages"] = trimmed
                log("[上下文] 接口说超长，压到 %s 后重试" % (info or "更短"))
                data = http_json(url, payload, key, timeout=CFG["模型"]["timeout"])
                return data["choices"][0]["message"]
            except Exception as e2:               # noqa: BLE001
                log("[上下文] 压缩后仍然失败: %s" % e2)
    except Exception as e:
        log("DeepSeek(tools) 异常: %s" % e)
    return None

_SAID_CACHE = {"ts": 0.0, "rows": []}


def her_said_block(uid, mtype, target_id="", limit=5):
    """她自己最近对他说过的话（不限当前会话）。

    为什么：私聊和群聊是两条独立历史，她换了个地方就不记得自己刚在别处说过什么，
    "跨群/私聊不连续"就是这么来的。这里只取**她自己说的**（不是他说的），
    而且群里只取群里说过的——私聊的内容不许搬到群里。
    """
    uid = str(uid or "")
    target_id_for_block = str(target_id or "")
    if not uid:
        return ""
    now = time.time()
    if now - _SAID_CACHE["ts"] > 60:                  # 60 秒缓存，别每条都翻档案
        try:
            from 核心.框架.聊天档案 import all_items as _all
            _SAID_CACHE["rows"] = [it for it in _all() if it.get("me")]
            _SAID_CACHE["ts"] = now
        except Exception as e:                        # noqa: BLE001
            log("[跨频道] 读她自己说过的话失败: %s" % e)
            return ""
    # 群里那批档案的 uid 存的是群号（她自己发的），私聊才是对方 QQ 号。
    # 群里也带**她自己**在私聊/别的群说过的话：那是她自己的口径，跨频道要一致；
    # 但只是让她知道自己刚说过什么，私聊的内容一个字都不许在群里说出去。
    if mtype == "group":
        rows = [it for it in _SAID_CACHE["rows"]
                if str(it.get("kind") or "") in ("group", "private")
                and (str(it.get("kind")) == "private"
                     or str(it.get("chat") or "") == str(target_id_for_block))
                and (str(it.get("kind")) == "group" and str(it.get("uid") or "") == str(target_id_for_block)
                     or str(it.get("uid") or "") == uid or str(it.get("kind")) == "private"
                     and str(it.get("chat") or "") == uid)]
    else:
        rows = [it for it in _SAID_CACHE["rows"]
                if str(it.get("kind") or "") in ("private", "group")
                and (str(it.get("uid") or "") == uid)]
    if not rows:
        return ""
    lines = []
    for it in rows[-limit:]:
        when = time.strftime("%m-%d %H:%M", time.localtime(float(it.get("ts") or 0)))
        where = "群里" if str(it.get("kind") or "") == "group" else "私聊·群里别提"
        lines.append("- %s（%s）：%s" % (when, where, str(it.get("text") or "")))
    tip = ("\n\n【你最近跟他说过的话】不是这次会话里的，是你在别处说过的——"
           "这是你自己的口径，别自相矛盾，也别当成他说的。")
    if mtype == "group":
        tip += "标着「私聊里」的那几句只在私聊说过：**群里一个字都不许提**，只用来对齐你自己。"
    return tip + "\n" + "\n".join(lines)


def recall_search(query, days=0, mtype="private", target_id="", uid=""):
    """翻旧账：只翻她这个会话里看得到的（群里只有那个群，私聊只有两个人）。

    记忆账本只存指纹不存正文，能查的是 聊天记录（每条消息）+ 记忆卡。
    日记不在这儿翻：日记是她写给自己看的，对话里该用的是记忆。
    """
    q = str(query or "").strip()
    span = float(days) * 86400 if days else 0.0
    cut = time.time() - span if span else 0.0
    chat = str(target_id or "")
    out = []
    # 1) 聊天记录
    try:
        from 核心.框架.聊天档案 import all_items as _all
        rows = [it for it in _all()
                if str(it.get("kind") or "") == ("group" if mtype == "group" else "private")
                and str(it.get("chat") or "") == chat
                and float(it.get("ts") or 0) >= cut]
        if q:
            rows = [it for it in rows if q in str(it.get("text") or "")]
        for it in rows:
            when = time.strftime("%m-%d %H:%M", time.localtime(float(it.get("ts") or 0)))
            who = "我" if it.get("me") else (str(it.get("who") or "") or "他")
            out.append("[%s] %s：%s" % (when, who, str(it.get("text") or "")))
    except Exception as e:                        # noqa: BLE001
        log("[旧账] 聊天记录读失败: %s" % e)
    # 2) 记忆卡（她记着他的事）
    try:
        _MEM = _lc("记忆.MEMORY", {})
        for it in (_MEM.get(str(uid)) or []):
            txt = str((it or {}).get("text") or "")
            if txt and (not q or q in txt):
                out.append("（记得）" + txt)
    except Exception as e:                        # noqa: BLE001
        log("[旧账] 记忆读失败: %s" % e)
    if not out:
        return ("翻不到「%s」相关的东西。别编，就说不记得了，或者问他是不是在别的群里说的。"
                % (q or "最近的事"))
    return "翻到的（按时间）：\n" + "\n".join(out)


def _short_args(args):
    """工具参数压成一句人话，进路线摘要用。"""
    if not isinstance(args, dict):
        return ""
    for k in ("app", "query", "cmd", "text", "url", "path", "direction", "target"):
        v = args.get(k)
        if v:
            return str(v).replace("\n", " ")[:60]
    for v in args.values():
        if isinstance(v, str) and v.strip():
            return v.replace("\n", " ")[:60]
    return ""


def _route_result(goal, used, content):
    """这一轮动过电脑：成了就把步骤记成路线，没成就给旧路记一次失败。"""
    if not goal or not used:
        return
    try:
        from 核心.框架.能力 import 取能力
        _rec = 取能力("路线.record")
        _fail = 取能力("路线.fail")
        if _rec and _fail:
            if str(content or "").strip():
                _rec(goal, used)
            else:
                _fail(goal, "这轮没给出结果")
    except Exception as e:                        # noqa: BLE001
        log("[路线] 记录失败: %s" % e)


def agent_turn(messages, key, mtype, target_id, uid="", goal=""):
    cfg = cfg_get("动作路线.agent")
    rounds = int(cfg["max_rounds"] or 3)
    used = []                       # 这一轮走过哪几步：成功就记成路线
    for _ in range(rounds + 1):
        msg = deepseek_raw(messages, tools=_tools_now())
        if not msg:
            log("[生成] 接口没给正文（重试过了），这次拿不到回复")
            _route_result(goal, used, "")
            return "", False
        calls = msg.get("tool_calls") or []
        if not calls:
            content = (msg.get("content") or "").strip()
            _route_result(goal, used, content)      # 走通了就记住这条路
            return content, False
        messages.append({"role": "assistant", "content": msg.get("content") or "",
                         "tool_calls": calls})
        for call in calls:
            fn = call.get("function") or {}
            name = fn.get("name")
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except Exception:
                args = {}

            used.append(("%s %s" % (name, _short_args(args))).strip())
            if name == "screenshot":
                path, err = take_screenshot()
                if err:
                    content = "截图失败: %s" % err
                else:
                    发出, 原因 = send_image(mtype, target_id, path)
                    content = ("已截图并发送给对方，文件在 %s" % path) if 发出 \
                        else ("截了图但没发出去（%s）—— 别跟他说发好了" % 原因)
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name == "desktop_state":
                try:
                    from 系统.桌面能力 import summary as _dde_sum
                    data, err = _dde_sum(), ""
                except Exception as e:            # noqa: BLE001
                    data, err = {}, str(e)
                content = ("桌面状态：%s" % json.dumps(data, ensure_ascii=False)) if not err \
                    else "读桌面状态失败：%s" % err
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "desktop_set":
                target = (args.get("target") or "").strip().lower()
                value = str(args.get("value") or "").strip()
                got, err = "", "不认识的 target：%s" % target
                try:
                    from 系统.桌面能力 import (set_volume, set_mute, set_brightness,
                                         set_appearance)
                    if target in ("volume", "音量"):
                        got, err = set_volume(value)
                    elif target in ("brightness", "亮度"):
                        got, err = set_brightness(value)
                    elif target in ("mute", "静音"):
                        got, err = set_mute(value.lower() not in ("off", "0", "false", "取消"))
                    elif target in ("theme", "主题"):
                        got, err = set_appearance("globaltheme", value)
                    elif target in ("wallpaper", "壁纸"):
                        got, err = set_appearance("background", value)
                except Exception as e:            # noqa: BLE001
                    err = str(e)
                content = ("改好了：%s" % got) if not err else "没改成：%s" % err
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "today_schedule":
                try:
                    from 系统.桌面能力 import schedules as _sch, reminders as _rem
                    items, err = _sch(args.get("date") or None)
                    rems, _e2 = _rem(5)
                except Exception as e:            # noqa: BLE001
                    items, rems, err = [], [], str(e)
                if err:
                    content = "读日历失败：%s" % err
                else:
                    content = "日程：%s；提醒：%s" % (
                        json.dumps(items, ensure_ascii=False),
                        json.dumps(rems, ensure_ascii=False))
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "read_document":
                content = read_document(args.get("path"), args.get("max_chars") or 4000)
                # 这段是给她自己看的原料，不是要她转述的报告：
                # 别带"截断""字数"这类词，不然她开口就是"文件共 X 字，可能被截断"。
                content = ("（他发来的那份文件，你翻开看了几页。下面是内容，"
                           "看完用你自己的话跟他说，别提工具、别提截断、别报字数）\n"
                           + str(content))
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "draw_image":
                prompt = (args.get("prompt") or "").strip()
                if not prompt:
                    content = "没说要画什么"
                else:
                    from 核心.框架.媒体处理 import draw_generate as _draw
                    path, err = _draw(prompt, size=args.get("size") or None)
                    if err or not path:
                        content = "画不出来：%s" % (err or "没拿到图")
                    else:
                        发出, 原因 = send_image(mtype, target_id, path)
                        if 发出:
                            content = "画好了，已经发出去（路径别跟他说，就说画完了）"
                        else:
                            content = ("图是画出来了，但**没发出去**（%s）。"
                                       "别跟他说画好了，就说图传不上来/一会儿再试" % 原因)
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "remember":
                fact = (args.get("text") or "").strip()
                if not fact:
                    content = "没写内容 没记"
                else:
                    n = add_memory(uid, fact)
                    content = ("记下了（第 %d 条）：%s" % (n, fact)) if n > 0 else (
                        "这条已经记过了" if n == -1 else "没记住")
                    log("[记忆] %s -> %s" % (uid, fact))
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name == "save_image":
                paths = LAST_IMAGES.get(str(key)) or []
                if not paths:
                    content = "这条消息里没有图片"
                else:
                    dest = (args.get("dest") or "").strip() or os.path.join(
                        os.path.expanduser("~"), "Downloads", "图片")
                    if os.path.isdir(dest) or not os.path.splitext(dest)[1]:
                        os.makedirs(dest, exist_ok=True)
                        target = os.path.join(dest, os.path.basename(paths[0]))
                    else:
                        parent = os.path.dirname(dest)
                        if parent:
                            os.makedirs(parent, exist_ok=True)
                        target = dest
                    try:
                        shutil.copy2(paths[0], target)
                        content = "已保存到 %s" % target
                        log("[图片] 另存到 %s" % target)
                    except Exception as e:
                        content = "保存失败：%s" % e
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name in ("set_signature", "post_qzone"):
                if name == "set_signature":
                    ok, info = set_signature(args.get("text") or "")
                    content = ("签名已改成「%s」" % info) if ok else ("改签名失败 %s" % info)
                else:
                    ok, info = post_qzone(args.get("content") or "")
                    content = ("说说发出去了 tid=%s" % info) if ok else ("发说说失败 %s" % info)
                log("[工具调用] %s -> %s" % (name, content))
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name == "set_reminder":
                when, rest = parse_when(args.get("when") or "")
                text_r = (args.get("text") or "").strip()
                if when and text_r:
                    add_reminder(uid, when, text_r)
                    content = "设好了：%s 提醒你「%s」" % (
                        time.strftime("%m-%d %H:%M", time.localtime(when)), text_r)
                else:
                    content = "时间没看懂 让对方说清楚点"
                log("[工具调用] set_reminder -> %s" % content)
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name == "recall_history":
                content = recall_search(args.get("query"), args.get("days") or 0,
                                        mtype, target_id, uid)
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "meme_wiki":
                try:
                    from 核心.框架.能力 import 取能力
                    _meme = 取能力("梗.tool_lookup")
                    content = _meme(args.get("query")) if _meme else "梗词典没装（插件停用了）"
                except Exception as e:            # noqa: BLE001
                    content = "梗词典没读出来：%s" % e
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "web_search":
                content = web_search_tool_run(args.get("query"))
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name in ("bili_browse", "bili_watch", "bili_act", "bili_post", "bili_dm"):
                try:
                    content = _bili_tool(name, args)
                except Exception as e:            # noqa: BLE001
                    content = "B 站那边出错了：%s" % e
                log("[B站] 工具 %s %s -> %s" % (name, _short_args(args), content[:80]))
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name in ("douyin_browse", "douyin_watch", "douyin_share", "douyin_act"):
                try:
                    content = _douyin_tool(name, args)
                except Exception as e:            # noqa: BLE001
                    content = "抖音那边出错了：%s" % e
                log("[抖音] 工具 %s %s -> %s" % (name, _short_args(args), content[:80]))
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": content})
                continue

            if name == "screen_look":
                path, err = gui.screenshot()
                titles = gui.window_titles()
                图发出 = True
                if path:
                    图发出, _为什么 = send_image(mtype, target_id, path)
                seen = gui.ocr_text(path, max_chars=400, box=gui.active_geometry()) if path else ""
                if err:
                    content = "截图失败：%s" % err
                elif not 图发出:
                    content = ("截图没发出去，只说看到了什么。当前窗口：%s\n屏幕上认出的文字：%s"
                               % ("；".join(titles), seen))
                else:
                    content = ("截图已发给对方。当前窗口：%s（没认出画面文字，别编细节）"
                               % "；".join(titles))
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name == "open_app":
                app, oerr = open_local_app(args.get("query") or "")
                if not app:
                    content = oerr + "，换一个或者问对方"
                else:
                    time.sleep(random.uniform(2.5, 4))
                    path, err = gui.screenshot()
                    if path:
                        send_image(mtype, target_id, path)
                    seen = gui.ocr_text(path, max_chars=300, box=gui.active_geometry()) if path else ""
                    content = "已启动「%s」（%s），截图已发" % (app["name"], app["exec"])
                    content += ("\n屏幕上的文字：%s" % seen) if seen else "\n还没认出画面文字"
                    log("[桌面] 启动 %s" % app["name"])
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name in ("mouse_click", "mouse_scroll", "type_text", "scroll_page"):
                if name == "mouse_click":
                    err_msg = gui_action(gui.click, args.get("x"), args.get("y"),
                                         button=args.get("button") or "left",
                                         clicks=int(args.get("clicks") or 1))
                elif name == "mouse_scroll":
                    err_msg = gui_action(gui.scroll, int(args.get("amount") or 0))
                elif name == "scroll_page":
                    err_msg = gui_action(gui.scroll_page, args.get("direction") or "down",
                                         int(args.get("amount") or 5),
                                         args.get("mode") or "wheel")
                else:
                    err_msg = gui_action(gui.type_text, args.get("text") or "")
                time.sleep(random.uniform(1.0, 2.0) if name == "scroll_page" else 0.8)
                path, _ = gui.screenshot()
                图发出 = True
                if path:
                    图发出, _为什么 = send_image(mtype, target_id, path)
                content = err_msg or ("执行了 %s，截图已发" % name)
                if name == "scroll_page" and path:
                    seen = gui.ocr_text(path, max_chars=400, box=gui.active_geometry())
                    if seen:
                        content += "\n滚动后屏幕上的文字：%s" % seen
                log("[GUI] %s -> %s" % (name, content))
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
                continue

            if name != "run_command":
                # 自定义动作插件：数据/伊蕾娜/自定义动作/*.py 注册的
                try:
                    from 核心.框架.能力 import 取能力
                    _plugin_run = 取能力("动作.run_action")
                    _can_run = 取能力("动作.can_run")
                    from 核心.框架.配置加载 import is_admin as _is_admin
                    _is_own = bool(uid) and _is_admin(uid)
                    if not (_plugin_run and _can_run and _can_run(name, is_owner=_is_own, is_member=True)):
                        messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                         "content": "这个动作不够权限"})
                        continue
                    _ok, _res = _plugin_run(name, args, is_owner=_is_own)
                    if _ok or _res != f"没有叫 {name} 的自定义动作":
                        messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                         "content": _res})
                        continue
                except Exception:  # noqa: BLE001
                    pass
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": "未知工具"})
                continue
            cmd = (args.get("command") or "").strip()
            if not cmd:
                # 每个 tool_call 都要有对应的 tool 回复，否则下一轮请求会被接口拒
                messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                 "content": "命令是空的，没执行"})
                continue
            try:
                from 核心.框架.配置加载 import is_admin as _is_admin
                from 核心.框架.能力 import 取能力
                _can_run = 取能力("动作.can_run")
                _is_own2 = bool(uid) and _is_admin(uid)
                if not (_can_run and _can_run("run_command", is_owner=_is_own2, is_member=True)):
                    messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                     "content": "不够权限跑命令"})
                    continue
            except Exception:  # noqa: BLE001
                pass
            log("[工具调用] %s | 理由: %s" % (cmd, (args.get("reason") or "")))
            if shell_needs_confirm(cmd):
                SHELL_PENDING[key] = {"cmd": cmd, "ts": time.time()}
                return ("这条有点狠 「%s」\n回 y 确认 九十秒内有效" % cmd), True
            out = run_shell(cmd)
            low = cmd.lower()
            if any(x in low for x in ("xdg-open", "gtk-launch", ".desktop",
                                      "elevator.sh", "/bin/bilibili", "dingtalk")):
                path, err = take_screenshot()
                if not err:
                    send_image(mtype, target_id, path)
                    out += "\n（已自动截图发给对方确认）"
            messages.append({"role": "tool", "tool_call_id": call.get("id"),
                             "content": out})
    return "试了几轮没搞定 你自己看看日志吧", False

# 「哪些词算她不懂的现代词」「对方这条像不像在解释」不再由词表判断——
# 规矩在 数据/通用规则.yaml 的 rules.modern_words，她自己看、自己反问、用 remember 记。


def handle_recall(event):
    """撤回：他把说过的话收回去，或者他把**她**刚发的那条撤了。

    上下文里那条必须跟着消失。不然她会顺着自己已经被撤回的话继续往下说——
    2026-11-16 凌晨就是这样：半夜被吵醒说了句"正打算去面包店"（其实是白天的行程），
    他撤了那条，她下一句还在"刚说过了，准备去买面包"。
    """
    gid = event.get("group_id")
    recalled = str(event.get("user_id") or "")
    self_id = str(event.get("self_id") or "")
    mine = recalled == self_id
    key = ("group:%s" % gid) if gid else ("private:%s" % recalled)
    dropped = ""
    # 1) 群近况里那一行
    if gid:
        try:
            from 核心.框架.运行状态 import GROUP_RECENT
            d = GROUP_RECENT.get(str(gid))
            if d:
                prefix = "我：" if mine else ("QQ%s：" % recalled)
                for i in range(len(d) - 1, -1, -1):
                    if str(d[i]).startswith(prefix):
                        dropped = str(d[i])
                        del d[i]                       # deque 不支持 pop(i)
                        break
        except Exception as e:                        # noqa: BLE001
            log("[撤回] 清群近况失败: %s" % e)
    # 2) 会话历史：她自己的那条（从末尾往前找第一条 assistant）
    if mine:
        try:
            from 核心.框架.运行状态 import SESSIONS
            hist = SESSIONS.get(key) or []
            for i in range(len(hist) - 1, -1, -1):
                if hist[i].get("role") == "assistant":
                    dropped = dropped or str(hist[i].get("content") or "")
                    hist.pop(i)
                    break
        except Exception as e:                        # noqa: BLE001
            log("[撤回] 清会话历史失败: %s" % e)
    # 3) 档案是流水，只追加一笔"已撤回"，不改历史
    try:
        from 核心.框架.聊天档案 import record as _archive
        _archive("group" if gid else "private",
                 "我" if mine else "他", "[撤回了一条消息]",
                 me=mine, chat=str(gid or recalled), uid=recalled)
    except Exception:                                 # noqa: BLE001
        pass
    log("[撤回] %s 撤回了一条%s，上下文里那条也删了（%s）"
        % ("她自己" if mine else "QQ%s" % recalled,
           "自己的发言" if mine else "发言", (dropped or "无匹配")))


def handle_message(event, sem):
    try:
        maybe_reload_config()
        if event.get("post_type") == "notice":
            log("[事件] notice %s/%s user=%s target=%s group=%s" % (
                event.get("notice_type"), event.get("sub_type"),
                event.get("user_id"), event.get("target_id"), event.get("group_id")))
            if event.get("sub_type") == "poke":
                handle_poke(event)
                return
            if event.get("notice_type") in ("group_recall", "friend_recall"):
                handle_recall(event)
                return
        if event.get("post_type") == "request":
            # 好友申请 / 群邀请：以前这里直接 return，申请就躺在客户端里没人管
            try:
                from 核心.框架.能力 import 取能力
                _hr = 取能力("好友.handle_request")
                if _hr:
                    _hr(event)
            except Exception as e:                    # noqa: BLE001
                log("[好友] 处理申请出错: %s" % e)
            return
        # 她自己发的消息（协议端开了 reportSelfMessage 会上报成 message_sent）：
        # 只落档，不当成"他在说话"，也不回。
        if event.get("post_type") == "message_sent":
            try:
                from 通道.消息通道 import 自己发过的 as _已记过
                from 核心.框架.聊天档案 import record as _record
                _t = segments_text(event.get("message"))
                _is_group = event.get("message_type") == "group"
                _chat = event.get("group_id") or event.get("target_id")
                # 发送那一路已经记过档了（同一句、同一去处、一分钟内）：端点又报一遍就不记第二遍
                if _t and _chat and not _已记过("group" if _is_group else "private",
                                                _chat, _t):
                    _record("group" if _is_group else "private", "我", _t, me=True,
                            chat=str(_chat), uid=str(_chat))
            except Exception as e:                    # noqa: BLE001
                log("[档案] 她自己说的话入档失败: %s" % e)
            return
        if event.get("post_type") != "message":
            return
        if str(event.get("user_id")) == str(event.get("self_id")):
            # 协议端开着 reportSelfMessage：她自己发的话由协议端上报回来，
            # 落档就靠这里（发送那边不再自己记一遍，同一句只留一个出处）。
            try:
                from 通道.消息通道 import 自己发过的 as _已记过
                from 核心.框架.聊天档案 import record as _record
                _t = segments_text(event.get("message"))
                if _t:
                    _is_group = event.get("message_type") == "group"
                    _chat = event.get("group_id") if _is_group else event.get("target_id")
                    if _chat and not _已记过("group" if _is_group else "private", _chat, _t):
                        _record("group" if _is_group else "private", "我", _t, me=True,
                                chat=str(_chat),
                                uid=str(event.get("group_id") or event.get("user_id") or ""))
            except Exception as e:                    # noqa: BLE001
                log("[档案] 她自己说的话入档失败: %s" % e)
            return
        mtype = event.get("message_type")
        LAST_USER_MSG[str(event.get("user_id") or "")] = time.time()
        self_id = event.get("self_id")
        quote_id = event.get("message_id")
        raw = event.get("message")
        text = segments_text(raw)
        # QQ 自己的好友系统提示（「请求添加你为好友」「我们已成功添加为好友」）不是他在说话：
        # 递给模型它就照陌生人客服的口吻答，甚至自称「AI 助手」。这里当场拦掉。
        try:
            from 核心.框架.能力 import 取能力
            _ifn = 取能力("好友.is_friend_note")
            if mtype == "private" and _ifn and _ifn(text):
                log("[好友] 这是加好友的系统提示，不当聊天内容：%s" % text)
                if "请求添加你为好友" in text:
                    from 核心.框架.运行状态 import reply_like_human as _rlh0
                    _rlh0("private", str(event.get("user_id")),
                          "加就加，别拿验证消息当开场白。", text)
                return
        except Exception as e:                        # noqa: BLE001
            log("[好友] 系统提示判定失败: %s" % e)
        nickname = ((event.get("sender") or {}).get("card")
                    or (event.get("sender") or {}).get("nickname") or "")
        at_blank = False          # 群聊里"只@不说话"，后面要单独提示她
        _prev_ask = ""            # 他"先问问题再@人"时，被问的那句
        _media_ask = False        # 他"先发图/表情，再@人"：要答的是那张图
        fwd_text = ""
        try:
            if cfg_get("转发.enable"):
                fwd_text = forward_text(raw)
                if fwd_text:
                    log("[转发] 收到合并转发的聊天记录 %d 行" % len(fwd_text.splitlines()))
        except Exception as e:                    # noqa: BLE001
            log("[转发] 读取失败: %s" % e)
        images = collect_images(raw) if cfg_get("网络梗库.image.enable") else []
        # 表情包单独一路：不当"发来的图"描述、不做 OCR，只可能被收进表情库
        sticker_urls = (collect_sticker_urls(raw)
                        if cfg_get("网络梗库.image.enable") else [])
        videos = collect_videos(raw)
        pre_key = "%s:%s" % (mtype, event.get("group_id") if mtype == "group"
                             else event.get("user_id"))
        if images:
            _media_arrive(pre_key, event.get("user_id"), images)
        # 收发的消息都留一份档：她闲着会自己翻（chat_archive）。
        # 无权看的群（关掉的、黑名单群）和不看的人，不入档——她没看见，就不该翻得到
        try:
            _arch_ok = True
            if mtype == "group":
                _arch_ok = (cfg_get("群聊.enable")
                            and group_allowed(event.get("group_id"))
                            and not member_blocked(event.get("user_id")))
            if _arch_ok:
                from 核心.框架.聊天档案 import record as _archive
                _arch_text = text or ("[图片×%d]" % len(images) if images
                                      else ("[视频]" if videos else ""))
                # 她正忙/正睡的时候进来的消息，先记成「没看手机」
                try:
                    from 核心.框架.能力 import 取能力
                    _sit_fn = 取能力("情绪.situation", lambda: {})
                    _away = _sit_fn().get("phase") in ("busy", "sleep")
                except Exception:                 # noqa: BLE001
                    _away = False
                # 指令（"上下文""菜单"这类）和纯系统提示不算"他说的话"：
                # 照旧进档留证，但打上 sys，派生会话历史时跳过——
                # 不然她下一轮会以为"上下文"是他发来的一句话（真发生过）。
                _sys = bool(_is_owner_command(_strip_my_mentions(_arch_text, self_id),
                                              is_admin(event.get("user_id"), _事件台(event))))
                _archive(mtype, nickname or str(event.get("user_id")), _arch_text,
                         me=False, sys=_sys,
                         chat=str(event.get("group_id") if mtype == "group"
                                  else event.get("user_id")),
                         uid=str(event.get("user_id") or ""), away=_away)
        except Exception as e:                    # noqa: BLE001
            log("[档案] 记录失败: %s" % e)

        if fwd_text:
            # 合并转发的内容当正文用：她能读到"谁说了什么"
            text = (text + "\n" if text else "") + "（合并转发的聊天记录）" + fwd_text
        # 新消息 = 物理打断：旧的分片队列作废、还在路上的旧回复也作废。
        # 但纯表情包/纯图片不算"又说话了"——群里刷个表情就把她刚想好的回复丢掉，
        # 表现就是"问了不答、只回了个表情"。
        # 注意：表情/图片在 text 里是占位符（"[表情包]"），strip 之后非空，
        # 所以不能只看"有没有字"，得看"除了占位符还剩不剩字"。
        _has_words = bool(_real_words(text))
        _ep_key = str(event.get("group_id") if mtype == "group" else event.get("user_id"))
        # 同一人短时间内把同一句又发一遍，多半是在催上一条：
        # 以前每来一条就 bump，连问三遍等于把三条回复全打断，屏幕上一条都没有。
        _sig = (str(event.get("user_id") or ""),
                " ".join(str(text or "").split()))
        _prev_sig, _prev_ts = REPEAT_ECHO.get(_ep_key, (None, 0.0))
        if (_has_words and _sig == _prev_sig
                and (time.time() - _prev_ts) < 20):
            REPEAT_ECHO[_ep_key] = (_sig, time.time())
            log("[重复] %s 又发了一遍同一句，这条不重新回，上一条照发" % _ep_key)
            return
        REPEAT_ECHO[_ep_key] = (_sig, time.time())
        # 群里换个人说话，不该把她正在给上一个人的回复作废——
        # 一群人聊天时每来一句都 bump，她永远被打断（日志里 22:05:57 就是这样：
        # 回复都写好了「这问题太大，一句两句说不清…」，被别人的下一句顶掉了）。
        _uid_now = str(event.get("user_id") or "")
        from 核心.框架.运行状态 import 谁在回 as _谁在回
        _owner = _谁在回(_ep_key)
        if _has_words:
            if mtype != "group" or not _owner or _owner == _uid_now:
                my_epoch = bump_epoch(_ep_key, _uid_now)   # 认领：这条回复正替谁说
            else:
                my_epoch = send_epoch(_ep_key)
                log("[打断] 别人（%s）说话，不打断她正在回 %s" % (_uid_now, _owner))
        else:
            # 表情/图片不算「又说话了」，也不认领 —— 不该把 owner 卡在上一个人身上
            my_epoch = send_epoch(_ep_key)

        # ---- 跨频道感知：先记账，再做任何"要不要回"的判断 ----
        if is_admin(event.get("user_id"), _事件台(event)):
            if mtype == "private":
                touch_private()
            elif mtype == "group":
                touch_group(event.get("group_id"))   # 记下他在群里活跃（哪个群也要记）
                jealous = jealous_message()
                if jealous:
                    # 抓包就该当众抓：他就坐在这群里说话，私聊骂他等于没抓到。
                    # 群不允许/没开，才退回私聊，别把这句话弄丢。
                    _gid_j = str(event.get("group_id")
                                 or _GLOBAL.get("last_group_gid") or "")
                    _ok_group = (_gid_j and cfg_get("群聊.enable")
                                 and group_allowed(_gid_j))
                    if _ok_group:
                        log("[仲裁] 私聊不回、群里活跃 → 群里当众抓包")
                        from 核心.框架.运行状态 import reply_like_human as _rlh1
                        if _rlh1("group", _gid_j, jealous, text,
                                 at_qq=event.get("user_id")):
                            note_group_message(_gid_j, "我", jealous)
                            LAST_GROUP_REPLY[_gid_j] = time.time()
                            LAST_REPLY_TARGET[_gid_j] = str(event.get("user_id"))
                    else:
                        log("[仲裁] 群开不了口（没记到群号/群没开），改私聊")
                        _rlh1("private", str(event.get("user_id")), jealous, text)
        _files = collect_files(event.get("message"))
        saved_files = save_incoming_files(pre_key, _files) if _files else []
        # 文件一落盘就记住路径：这一条哪怕被读空气判成不接，后面那句
        # "读一下这个文件" 也还能把路径捞回来。群聊里尤其如此——
        # 群消息是两条独立事件，被打断/被跳过一次，路径就再也没人提了。
        if saved_files:
            LAST_FILES["%s|%s" % (pre_key, event.get("user_id"))] = {
                "ts": time.time(), "paths": list(saved_files)}
        saved_images = save_incoming_images(pre_key, images) if images else []
        saved_stickers = (save_incoming_images(pre_key, sticker_urls)
                          if sticker_urls else [])
        image_text = ""
        if saved_images and cfg_get("网络梗库.image.ocr"):
            image_text = _ocr_images(saved_images)
        if images:
            _media_fill(pre_key, paths=saved_images, ocr=image_text)
        saved_videos = save_incoming_videos(pre_key, videos) if videos else []
        video_note = ""
        if saved_videos:
            try:
                from 核心.框架.媒体处理 import describe_video
                video_note = describe_video(saved_videos[0])
            except Exception as e:                    # noqa: BLE001
                video_note = "收到一个视频，已存到本机：%s" % saved_videos[0]
                log("[视频] 解析失败: %s" % e)
        # 语音：QQ 存的是 SILK（文件名骗人，写的是 .amr），转码和"说人话"都在
        # 媒体处理.describe_voice 里；这里只负责把段捞出来、落盘、拿一句话
        voice_note = ""
        saved_records = []
        try:
            saved_records = save_incoming_records(pre_key, collect_records(event.get("message")))
            if saved_records:
                from 核心.框架.媒体处理 import describe_voice
                voice_note = describe_voice(saved_records)
        except Exception as e:                        # noqa: BLE001
            log("[语音] 处理失败: %s" % e)
        # 记住"他刚发了条带图的"：很多人是先发图、再 @ 一下问她这是什么。
        # 光杆 @ 的时候要把这条捞回来（见下面 at_blank），否则她只能干巴巴回一句
        # "又@，这回又是什么事"。
        if images or sticker_urls or videos:
            LAST_MEDIA["%s|%s" % (pre_key, event.get("user_id"))] = {
                "ts": time.time(),
                "urls": list(images), "paths": list(saved_images),
                "ocr": image_text, "stickers": list(saved_stickers),
                "videos": list(saved_videos), "video_note": video_note,
            }
        # 他只发了个字（"这是什么"），图刚刚才到、还在认——先把那张图等回来并进这条。
        if not images:
            _late = media_gate_take(pre_key, event.get("user_id"))
            if _late and _late.get("urls"):
                images = list(_late["urls"])
                saved_images = list(_late.get("paths") or [])
                image_text = _late.get("ocr") or ""
                log("[并图] 他刚发的图还在认，这条按含图处理：%s"
                    % (image_text or "（图上没字）"))
                # 他只是 @ 了一下、字都还没打：别把"@100000001"当正文递给模型
                if not _strip_my_mentions(text, self_id):
                    text = "（他先发来这张图，然后只 @ 了一下，没再写字）"
                    _media_ask = True
        # 别人发来的图里，像表情包又感兴趣的，她自己收进库（群内黑名单/未授权群不收）
        # 只有表情包才可能进表情库；普通照片/截图不再被"顺手收藏"
        if saved_stickers and (mtype == "private"
                               or (group_allowed(event.get("group_id"))
                                   and not member_blocked(event.get("user_id")))):
            collect_stickers(saved_stickers, context=text, kind=mtype, sender=nickname)
        interject = False
        quote_me = False
        if mtype == "group":
            if not cfg_get("群聊.enable"):
                SKIP_STAT["n"] += 1
                if SKIP_STAT["n"] % 50 == 0:
                    log("群聊已关闭，已忽略 %d 条群消息" % SKIP_STAT["n"])
                return
            if member_blocked(event.get("user_id")):
                SKIP_STAT["n"] += 1
                if SKIP_STAT["n"] % 20 == 0:
                    log("群内黑名单用户发言，已忽略（累计 %d 条）" % SKIP_STAT["n"])
                return
            gid = event.get("group_id")
            if not group_allowed(gid):
                return
            # 自己拼的句子（"（他先发来这张图…）"）别写进群聊记录和学习样本：
            # 那不是他说的话，写进去下一轮又会被当成"他刚才说的"读到，越滚越乱。
            _rec = "" if str(text or "").startswith("（他") else text
            if not _rec and not _strip_my_mentions(text, self_id):
                _rec = ("[图片]" if images else ("[视频]" if videos else
                        ("[表情包]" if sticker_urls else "[@]")))
            note_group_message(gid, nickname, _rec, event.get("user_id"))
            _prev_speaker = LAST_GROUP_SPEAKER.get(str(gid))     # 上一条是谁说的
            LAST_GROUP_SPEAKER[str(gid)] = str(event.get("user_id"))
            if text and text[:1] not in ("/", "#", "／", "!", "！"):
                record_sample("group", "%s：%s" % (nickname or event.get("user_id"),
                                                  text))
            if text:
                uid_g = str(event.get("user_id"))
                lines = USER_LINES.setdefault(
                    uid_g, deque(maxlen=(int(cfg_get("框架.上限.跨会话发言条数")) or None)))
                lines.append(text)
                # 群聊也长记忆：按账号算，每 10 条提炼一次
                if cfg_get("群聊.memory") and len(lines) % 10 == 0:
                    maybe_auto_memory("group-any:%s" % uid_g, uid_g,
                                      [{"role": "user", "content": x} for x in list(lines)])
            at_me = mentioned_me(raw, self_id)
            quote_me = (not at_me) and quoted_me(raw, self_id)
            # 只有真被 @ 才算"必回"。被引用常是别人顺手引一下，强度不够，
            # 走读空气那条路（同样受频率闸/日程约束），只是把这条信息告诉它。
            to_me = at_me
            at_blank = False
            # ---- 阶段优先：睡着或正忙的时候，@ 和不 @ 一样处理，都不读空气 ----
            from 核心.框架.能力 import 取能力
            _sit_fn = 取能力("情绪.situation", lambda: {})
            _st = _sit_fn()
            _ph = _st.get("phase")
            _is_cmd = _is_owner_command(_strip_my_mentions(text, self_id),
                                        is_admin(event.get("user_id"), _事件台(event)))
            # 忙、睡、收尾的时候，读空气照走（跟闲时同一个判据），
            # 只是判成"该接"的先记下来，等她闲了再回。
            _busy_now = bool(not _is_cmd
                             and (_ph in ("sleep", "busy") or _st.get("wind_down")))

            at_follow = False
            # 「先 @ 一下、紧跟着再打字发问」这种连发两条才需要跟进，而且：
            #   ① 只有"光杆 @（没写字）"才记一笔——有内容的 @ 已经回过了，不用追；
            #   ② 中间有别人插话就不算接着问她；
            #   ③ 窗口从 90 秒收到 30 秒。
            # 原来只要 90 秒内被 @ 过，这人后面说的每句都算"接着问我、必回"，
            # 于是她连着插进别人正聊的别的事——群里看着就是乱回。
            try:
                _gid = str(gid)
                _win = float(cfg_get("群聊.interject.at_follow_seconds"))
                if (at_me and not _strip_my_mentions(text, self_id)
                        and not images and not videos and not sticker_urls):
                    AT_PENDING[_gid] = (str(event.get("user_id")), time.time())
                elif not to_me:
                    _p = AT_PENDING.get(_gid)
                    if _p:
                        _gap = time.time() - float(_p[1])
                        if (_p[0] == str(event.get("user_id")) and _gap <= _win
                                and str(_prev_speaker or "") in ("", "None", _p[0])):
                            at_follow = True
                            log("[跟进] %s 刚光杆 @ 过我、中间没人插话，这条大概率是接着问我"
                                % _p[0])
                        elif _gap > _win:
                            AT_PENDING.pop(_gid, None)
            except Exception:                     # noqa: BLE001
                pass
            if not to_me and text:
                since = time.time() - LAST_GROUP_REPLY.get(str(gid), 0)
                # 她在睡/在忙/正在收尾时，这里就别判了：判成"接我的话"就等于绕过日程
                from 核心.框架.能力 import 取能力
                _sit_g = 取能力("情绪.situation", lambda: {})
                _sg = _sit_g()
                _quiet = _sg.get("phase") in ("sleep", "busy") or _sg.get("wind_down")
                # 先用本地正则粗筛，通过才调 AI 判断——避免每条群消息都烧 token
                # 判之前把「这条 @ 的是谁、引用了谁」塞给模型，让它看见就别瞎猜。
                # 同样三种写法都认（@ 符号 / CQ:at 码 / OneBot 12 段里的 at 类型）：
                # 真机协议端推 CQ 码，只有 `"@" in raw` 是检测不到的（2026-11-27 用户报）。
                def _raw_有艾特_1(r):
                    s = str(r or "")
                    if "@" in s or "CQ:at" in s:
                        return True
                    if isinstance(r, list):
                        return any(isinstance(x, dict) and x.get("type") == "at"
                                   for x in r)
                    return False
                _irt_hint = ""
                if _raw_有艾特_1(raw) and not at_me:
                    _irt_hint = "这条 @ 的是别人，不是叫你。"
                if quote_me:
                    _irt_hint += "这条引用了你刚说的一句话（顺手引一下而已，不一定在问你）。"
                if at_follow:
                    _irt_hint += "他刚光杆 @ 过你，这条很可能是接着在问你。"
                if (not _quiet and 0 < since < 180 and looks_reply_to_me(text)
                        and is_reply_to_me(gid, nickname, text, hint=_irt_hint)):
                    to_me = True
                    log("上下文判断：这条在接我的话题，直接回")
            if to_me:
                # 「群里点名」这一档分两种：真被 @（at_me）和"判的/引用的"。
                # 真被 @：必回（to_me_hard）；引用她的话 / 判出来在接她话题：模型判断（to_me_soft）。
                # 这样"任何人说的话都当成在说她"的误判不会再触发必回（2026-11-27 用户报的）。
                if at_me:
                    _点名类 = "group_at"        # 真被 @ 自己，必回
                else:
                    _点名类 = "group_at_soft"   # 引用/判的，读空气兜一下
                from 核心.框架.运行状态 import 过闸 as _过闸_点名
                _闸_点名 = _过闸_点名(_点名类)
                if _闸_点名 is False:
                    log("[节奏] 群里点名这档是「预设概率」，这条没轮到，不回")
                    return
                if _闸_点名 is None and not _is_cmd:
                    from 核心.框架.运行状态 import should_interject as _si_点名
                    _hint_点名 = ""
                    if quote_me:
                        _hint_点名 = ("这条引用了你刚说的一句话（顺手引一下而已，"
                                     "不一定是在问你）。他要是在聊自己的事，就不用接。\n")
                    if not at_me:
                        _hint_点名 += ("这条不是 @ 你、也不是引用你的话——"
                                      "是判出来说像在接你的话题。再看一眼：真在问你吗？\n")
                    if not _si_点名(gid, nickname, text, at_follow=at_follow,
                                    quote_hint=quote_me, addressed=True,
                                    hint=_hint_点名, 过闸落=False):
                        log("[节奏] 群里点名这档是「模型判断」，读空气说这条不接")
                        return
                # 被 @ 这条路原来根本不看阶段：睡着了一样当场回。
                # 睡着就是睡着——记一笔等她醒，别在半夜冒话。
                if _ph == "sleep" and not _is_cmd:
                    try:
                        from 核心.框架.能力 import 取能力
                        _pend_at = 取能力("生活.pending_add", lambda *a, **k: None)
                        _pend_at(gid, nickname, text, event.get("message_id"),
                                 event.get("user_id"), why="睡觉")
                        log("[待回复] 睡着时被点名，记一笔，醒了再回：%s"
                            % (text or "")[:24])
                    except Exception as e:            # noqa: BLE001
                        log("[待回复] 记账失败: %s" % e)
                    return
                # 刚说完就别一句一句追着答：但只针对"光杆 @"——那是"先@一下、话还没打出来"，
                # 等他打完一并回（AT_PENDING 会接住后面那句）。
                # 带着字或者带着图的 @ 是完整的问话，该回就回，别让他对着空气等。
                _bare_at = (not _strip_my_mentions(text, self_id)
                            and not images and not videos and not sticker_urls)
                if _bare_at:
                    from 核心.框架.运行状态 import group_at_too_frequent as _at_gap
                    _too, _sec = _at_gap(gid)
                    if _too:
                        log("[@] 刚在群里说过话（%d 秒前），这条先不回，等他@完一起说" % _sec)
                        return
                # 注意：@ 会先被 segments_text 渲染成「@数字」，所以不能光看 text 空不空，
                # 得把我自己的那一截 @ 剥掉再看——不然"光杆 @"永远判不出来。
                if (not _strip_my_mentions(text, self_id)
                        and not images and not videos and not sticker_urls):
                    text = "只 @ 了一下 没写字"
                    at_blank = True
                    # 很多人是"先把问题发出来，再 @ 一下叫人"：
                    # 发的是字就翻出那句来答；发的是图就把那张图捞回来，别只当是在打招呼
                    if at_me:
                        _uid_now = str(event.get("user_id"))
                        _prev = ""
                        _mine = list(GROUP_RECENT.get(str(gid), []))
                        # 这条 @ 自己刚被 note_group_message 记过一笔，别拿它当"他刚才说的"
                        if _mine and _mine[-1].startswith("QQ%s：" % _uid_now):
                            _tail = _mine[-1].split("：", 1)[1].strip()
                            if _tail == _strip_my_mentions(text, self_id) or \
                                    not _strip_my_mentions(_tail, self_id):
                                _mine = _mine[:-1]
                        for _line in reversed(_mine):
                            if _line.startswith("QQ%s：" % _uid_now):
                                _prev = _line.split("：", 1)[1].strip()
                                break
                        _pm = recall_media(pre_key, _uid_now)
                        # 他刚发过图/表情/视频，又 @ 上来：把那条一起给她，
                        # 至于他问的是不是图、要不要答，由模型看内容自己判断。
                        if _prev.startswith("（他"):
                            _prev = ""            # 这是她自己上一轮拼的句子，不是他说的
                        if _pm:                       # 有他刚发的就一并带上
                            images = list(_pm.get("urls") or [])
                            saved_images = list(_pm.get("paths") or [])
                            image_text = _pm.get("ocr") or image_text
                            saved_stickers = list(_pm.get("stickers") or [])
                            saved_videos = list(_pm.get("videos") or [])
                            video_note = _pm.get("video_note") or video_note
                            _what = ("张图" if images else
                                     ("个视频" if saved_videos else "个表情包"))
                            if _prev and _prev not in ("[图片]", "[表情包]", "[视频]"):
                                text = ("（他先发了一%s，嘴边说的是「%s」，然后又只 @ 了一下）"
                                        % (_what, _prev))
                            else:
                                text = ("（他先发了一%s，紧接着只 @ 了一下，没再写字）"
                                        % _what)
                            at_blank = False
                            _prev_ask = ""
                            _media_ask = True
                            _tail_note = ("＋那句「%s」" % _prev
                                          if _prev and _prev not in ("[图片]", "[表情包]", "[视频]")
                                          else "")
                            log("[@] 他只@了一下，接的是他刚发的东西（图/表情/视频）" + _tail_note)
                        elif _prev:
                            text = "（他刚才说：%s）然后只 @ 了一下，没再说别的" % _prev
                            at_blank = False
                            _prev_ask = _prev
                            log("[@] 他只@了一下，接的是他刚才那句：%s" % _prev)
                log("被 @ 了（群 %s）" % gid)
            elif cfg_get("群聊.at_only"):
                # 就算开了「只有 @ 才回」，主人的指令也照做
                if not _is_owner_command(_strip_my_mentions(text, self_id),
                                         is_admin(event.get("user_id"), _事件台(event))):
                    return
            else:
                if not text and not images and not videos and not sticker_urls:
                    return
                if not (text or "").strip():
                    return          # 纯图片/纯表情刷屏，别每条都去问模型要不要接
                # 不再按秒数/每小时次数硬拦：接不接交给读空气判断，
                # 日程是唯一的一票否决（睡、忙不接）
                if _is_cmd:
                    log("[指令] 主人发的指令，跳过读空气")
                    # **真的跳过**，不是只打一行日志。
                    # 以前这里光记一笔，然后照旧把指令丢给读空气判断要不要接，
                    # 于是「菜单」这种明确指令也会被模型用"这会儿不该插话"挡掉，
                    # 机器人在群里一声不响（2026-11-20 群里发菜单没反应就是这个）。
                    _cmd_now = (_strip_my_mentions(text, self_id).strip()
                                if mtype == "group" else str(text or "").strip())
                    if _cmd_now in ("帮助", "菜单", "指令"):
                        _tid = (event.get("group_id") if mtype == "group"
                                else event.get("user_id"))
                        try:
                            from 核心.框架.指令解析 import menu_text
                            if is_admin(event.get("user_id"), _事件台(event)):
                                send_notice(mtype, _tid, menu_text())
                            else:
                                send_notice(mtype, _tid, "🎀 我只听主人的，指令表不外借。")
                        except Exception as e:            # noqa: BLE001
                            log("[指令] 菜单渲染失败: %s" % e)
                        return
                if quote_me:
                    log("[引用] 有人引用了她的话，交给读空气判断")
                # 主人说的话一律交给读空气判断要不要接，不用代码猜"这算不算问事"。
                addressed = bool(is_admin(event.get("user_id"), _事件台(event)))
                _hint = ""
                _words = re.sub(r"\[(图片|表情包|视频|语音|@)\]", "",
                                _strip_my_mentions(text, self_id)).strip()
                if addressed and images and not _words:
                    _hint = ("\n又及：这张图是管理员本人单独发来的，没说别的——"
                             "她就是在拿图跟你搭话，这种一般要接一句。\n")
                # 主人说的话也不再"必接"：谁说的只是现场信息，接不接她自己判断。
                # （以前管理员一开口就直接接，结果他在群里每说一句她都冒出来。）
                if addressed:
                    _hint += ("\n又及：这条是老主顾本人说的。是不是在跟你说话、"
                              "这会儿要不要应，你自己掂量。\n")
                if re.search(r"(死了|不理我|在吗|怎么不说话|为什么不接|说话啊|还活着|装死)",
                             str(text or "")):
                    _hint += ("\n又及：这句是在催你回话（等你应一声），别装死——"
                              "回一句短的就行，不用解释。\n")
                # 「@ 别人」检测：真机协议端推的是 CQ 码 `[CQ:at,qq=…]`，**没有 @ 字符**；
                # 以前只用 `"@" in raw` 检测，于是这段 hint 在真机里永远不生成
                # （2026-11-27 用户报"把任何人说的话都当成在说她"的根因）。
                # 现在三种写法都认：@ 符号 / CQ:at 码 / OneBot 12 段里的 at 类型。
                def _raw_有艾特(r):
                    s = str(r or "")
                    if "@" in s:
                        return True
                    if "CQ:at" in s:
                        return True
                    if isinstance(r, list):
                        return any(isinstance(x, dict) and x.get("type") == "at"
                                   for x in r)
                    return False
                log("[调试] @ 检测: at_me=%s quote_me=%s raw_has_@=%s"
                    % (at_me, quote_me, _raw_有艾特(raw)))
                if not at_me and not quote_me and _raw_有艾特(raw):
                    _hint += ("\n又及：这条 @ 的是别人，不是叫你——别当成在跟你说话；"
                              "真想插一句也行，但那不是回他。\n")
                log("[调试] _hint 最终 = %r" % _hint[:300])
                _want = _is_cmd
                if not _want:
                    _want = should_interject(
                        gid, nickname, text, at_follow=at_follow,
                        quote_hint=quote_me, addressed=False, hint=_hint)
                if not _want:
                    SKIP_STAT["n"] += 1
                    if SKIP_STAT["n"] % 20 == 0:
                        log("读空气判定不接，已跳过 %d 条群消息" % SKIP_STAT["n"])
                    return
                if _busy_now:
                    # 只有点名才涨紧急度：闲聊再热闹也不是冲她来的，
                    # 被 @、被引用才叫"被吵醒"，攒得越多越值得当场看
                    from 核心.框架.能力 import 取能力
                    WEIGHT_AT = 取能力("生活.WEIGHT_AT", 3.0)
                    WEIGHT_QUOTE = 取能力("生活.WEIGHT_QUOTE", 2.0)
                    _pend_add = 取能力("生活.pending_add", lambda *a, **k: None)
                    _pressure = 取能力("生活.pressure_check", lambda *a, **k: True)
                    _urgent = WEIGHT_AT if at_me else (WEIGHT_QUOTE if quote_me else 0)
                    _why = ("睡觉" if _ph == "sleep"
                            else ("忙着" if _ph == "busy" else "洗漱准备睡"))
                    # 睡着了：读空气说了该接，也先记下来睡醒再回——半夜不冒话。
                    # （以前这里直接 interject=True，判成该接就当场回了。）
                    if _ph == "sleep":
                        _pend_add(gid, nickname, text, event.get("message_id"),
                                  event.get("user_id"), why=_why)
                        log("[待回复] 读空气判了该接，先记下，睡醒再回：%s"
                            % (text or "")[:24])
                        return
                    # 只有点名（@ / 引用）才走紧急度和待回复：那是冲她来的，
                    # 她没看见得记账，回头还得交代一句自己那会儿在干什么。
                    # 普通闲聊按普通读空气来，判成该接就正常接，不记账。
                    if _urgent:
                        if not _pressure(_urgent):
                            _pend_add(gid, nickname, text, event.get("message_id"),
                                      event.get("user_id"), why=_why)
                            log("[待回复] 被点名，她在%s，等闲了再回" % _why)
                            return
                        log("[紧急] 点名攒够了，现在就接")
                interject = True
        elif mtype == "private":
            uid = event.get("user_id")
            try:                     # 他来找她了：开心一点，心里那点闷消掉大半
                from 核心.框架.能力 import 取能力
                _feel = 取能力("情绪.feel", lambda *a, **k: None)
                _feel("开心", 6, "他来了")
                _feel("闷", -40, "他来了")
            except Exception:        # noqa: BLE001
                pass
            if is_admin(uid, _事件台(event)) and HELP_STATE.get("suspended"):
                HELP_STATE.update(suspended=False, ts=time.time())
                log("[求助] 主人回话了，解除挂起，继续")
            # 私聊：黑名单优先，再看白名单
            if not private_allowed(uid):
                log("私聊不在允许名单，忽略 %s" % uid)
                return
            # 睡着了：私信跟群一样，睡觉判断对**全部对话生效**，不冒话。
            # 先记一笔（kind=private，醒来补到私信里），醒了再回。
            # 主人指令不算（睡着也执行）——跟群里 _is_cmd 跳过同一个口径。
            _ph_priv = ""
            try:
                from 核心.框架.能力 import 取能力
                _sit_p = 取能力("情绪.situation", lambda: {})
                _ph_priv = str(_sit_p().get("phase") or "")
            except Exception:        # noqa: BLE001
                _ph_priv = ""
            _is_cmd_priv = _is_owner_command(str(text or ""), is_admin(uid, _事件台(event)))
            if _ph_priv == "sleep" and not _is_cmd_priv:
                try:
                    from 核心.框架.能力 import 取能力
                    _pend_pv = 取能力("生活.pending_add", lambda *a, **k: None)
                    _pend_pv(str(uid), nickname or str(uid), text,
                             event.get("message_id"), str(uid or ""),
                             why="睡觉", kind="private")
                    log("[待回复] 睡着时来私信，记一笔，醒了再回：%s"
                        % (text or "")[:24])
                except Exception as e:   # noqa: BLE001
                    log("[待回复] 记账失败: %s" % e)
                return
            # 他回私聊了：吃醋那笔账结掉，别等他回了还挂在那儿
            try:
                from 核心.框架.运行状态 import clear_jealous_asked as _clear_ja
                _clear_ja()
            except Exception:                         # noqa: BLE001
                pass
            if text and text[:1] not in ("/", "#", "／", "!", "！"):
                record_sample("chat", "对方：%s" % text)
        else:
            return

        prefix = CFG.get("trigger_prefix")
        if prefix and text.startswith(prefix):
            text = text[len(prefix):].strip()
        elif prefix:
            return
        if not text and not images and not videos and not sticker_urls:
            return

        key = "%s:%s" % (mtype, event.get("group_id") if mtype == "group" else event.get("user_id"))
        nickname = (event.get("sender") or {}).get("card") or (event.get("sender") or {}).get("nickname") or ""
        is_owner = is_admin(event.get("user_id"), _事件台(event))


        # 群里 @ 她的时候，正文前面会挂着「@机器人QQ」；指令要按剥掉它的文本认，
        # 否则「@100000001 菜单」既不是 "菜单" 也不以 / # 开头，永远匹配不上。
        cmd = _strip_my_mentions(text, self_id).strip() if mtype == "group" else str(text or "").strip()

        # 指令类消息只有主人能触发，其他人直接忽略
        if cmd[:1] in ("!", "！") and not is_owner:
            log("[权限] 非主人 %s 发了指令 %r，已忽略" % (event.get("user_id"), cmd))
            return
        target_id = event.get("group_id") if mtype == "group" else event.get("user_id")
        bump_stats()
        if text:
            _GLOBAL["last_user_line"] = str(text)[:80]     # 事件结算时当「起因」用
        # 承诺账本：到点没做的先结账（欠分翻倍，攒够了才影响情绪），
        # 再看他这句里有没有答应什么——「说了没做都算数」。
        try:
            from 核心.框架.能力 import 取能力
            _pchk = 取能力("生活.pledge_check", lambda: None)
            _pscan = 取能力("生活.pledge_scan", lambda *a, **k: None)
            _pchk()
            if text:
                _pscan(text, "his")
                from 核心.框架.能力 import 取能力
                _pdone = 取能力("生活.pledge_done", lambda *a, **k: None)
                if any(w in text for w in ("好了", "弄完了", "做好了", "给你了",
                                           "办了", "发了", "搞定了")):
                    if _pdone("his", text):     # 他答应的事真做了：信任回一点
                        from 核心.框架.能力 import 取能力
                        _tc = 取能力("情绪.trust_change", lambda *a, **k: None)
                        _tc(6, "他答应了的事做到了")
        except Exception as e:                    # noqa: BLE001
            log("[承诺] 结算失败: %s" % e)

        if is_owner and mtype == "private":
            # 主人回「同意」「拒绝」：先兑现挂着的那条群请求，别当普通聊天
            try:
                from 核心.框架.能力 import 取能力
                _answer_req = 取能力("好友.answer_group_request")
                if _answer_req and _answer_req(cmd, target_id):
                    return
            except Exception as e:                    # noqa: BLE001
                log("[好友] 处理群请求确认失败: %s" % e)

        if is_owner:
            handled, out = handle_shell(cmd, key, mtype, target_id)
            if handled:
                # 指令回执/命令输出是内容，不是口气：整条原样发，不拆条也不截
                send_text(mtype, target_id, out, reply_to=quote_id, split=False)
                return

        try:
            from 核心.框架.指令解析 import title as _title
        except Exception:                             # noqa: BLE001
            def _title(e, n, x=""):
                return ("%s %s%s" % (e, n, (" · " + x) if x else "")) + "\n" + "─" * 20

        if cmd in ("更新梗库", "更新梗词典"):
            if not is_owner:
                send_notice(mtype, target_id, "🔒 这个只有主人能开。")
                return
            send_notice(mtype, target_id, "📚 去拉新词库了，十几兆，稍等。")

            def _upd():
                try:
                    from 核心.框架.能力 import 取能力
                    _udb = 取能力("梗.update_db")
                    if not _udb:
                        send_text("private", str((CFG.get("owners") or [""])[0]),
                                  "📚 梗词典插件没装。")
                        return
                    ok, msg = _udb()
                    send_text("private", str((CFG.get("owners") or [""])[0]),
                              ("📚 " if ok else "📚 没成：") + msg)
                except Exception as e:            # noqa: BLE001
                    log("[梗百科] 更新失败: %s" % e)
                    send_text("private", str((CFG.get("owners") or [""])[0]),
                              "📚 更新出错了：%s" % e)

            threading.Thread(target=_upd, daemon=True, name="meme-update").start()
            return

        if cmd in ("她的私梗", "私梗"):
            try:
                from 核心.框架.能力 import 取能力
                _or = 取能力("梗.own_report")
                send_notice(mtype, target_id, _or() if _or else "私梗插件没装。")
            except Exception as e:                # noqa: BLE001
                log("[梗百科] 私梗清单失败: %s" % e)
                send_notice(mtype, target_id, "📚 私梗读不出来：%s" % e)
            return

        if cmd in ("帮助", "菜单", "指令"):
            try:
                from 核心.框架.指令解析 import menu_text
                if is_owner:
                    send_notice(mtype, target_id, menu_text())
                else:
                    send_notice(mtype, target_id, "🎀 我只听主人的，指令表不外借。")
            except Exception as e:                        # noqa: BLE001
                log("[指令] 菜单渲染失败: %s" % e)
            return

        if cmd in ("状态",):
            # 状态类指令：只有主人能看到输出，其他人不回
            if is_owner:
                send_notice(mtype, target_id,
                          _voice("主人想看你的运行状态，数字附在后面。"
                                 "用一句话起个头。",
                                 _title("📊", "状态",
                                        time.strftime("%m-%d %H:%M")) + "\n" + status_text()))
            else:
                log("[权限] 非主人 %s 发了状态指令，已忽略" % event.get("user_id"))
            return

        if is_owner:
            for prefix in ("改签名", "签名"):
                if cmd.startswith(prefix):
                    value = cmd[len(prefix):].strip(" :：")
                    if not value:
                        send_notice(mtype, target_id,
                                  _voice("主人让你改签名，但没说要改成什么。"
                                         "用一句话让他说清楚。"))
                        return
                    ok, info = set_signature(value)
                    if ok:
                        out = _voice("主人让你把签名改成「%s」，你改好了。"
                                     "用一句话应一声。" % info)
                    else:
                        out = _voice("主人让你改签名，但没改成，原因是「%s」。"
                                     "用一句话告诉他。" % info)
                    send_notice(mtype, target_id, out)
                    return

            for prefix in ("发说说", "说说"):
                if cmd.startswith(prefix):
                    value = cmd[len(prefix):].strip(" :：")
                    if not value:
                        send_notice(mtype, target_id,
                                  _voice("主人让你发说说，但没说要写什么。"
                                         "用一句话让他说清楚。"))
                        return
                    ok, info = post_qzone(value, routine=True)  # 老主顾当场让发的
                    if ok:
                        out = _voice("主人让你发一条说说，已经发出去了。"
                                     "用一句话应一声，别提编号。",
                                     "tid=%s" % info)
                    else:
                        out = _voice("主人让你发说说，但没发成，原因是「%s」。"
                                     "用一句话告诉他。" % info)
                    send_notice(mtype, target_id, out)
                    return

            for prefix in ("删说说",):
                if cmd.startswith(prefix):
                    tid = text[len(prefix):].strip(" :：")
                    ok, info = delete_qzone(tid)
                    if ok:
                        out = _voice("主人让你删一条说说，删掉了。"
                                     "用一句话应一声，别提编号。",
                                     "tid=%s" % info)
                    else:
                        out = _voice("主人让你删说说，但没删成，原因是「%s」。"
                                     "用一句话告诉他。" % info)
                    send_notice(mtype, target_id, out)
                    return

        if cmd in ("上下文", "上下文用量", "用量"):
            if is_owner:
                try:
                    _cu = _lc("记忆.context_usage")
                    u = _cu() if _cu else {}
                    window = u.get("模型上限") or 0
                    used = u.get("总字数") or 0
                    warn = u.get("压缩阈值", 0.8)
                    pct = ("%.2f" % (used * 100.0 / window)).rstrip("0").rstrip(".") if window else "0"
                    send_notice(mtype, target_id,
                              _title("📈", "上下文用量") + "\n"
                              + "已用 %s 字 ≈ %s token，占上限 %s 的 %s%%\n"
                              "到 %s 也就是八成时开始自动压缩"
                              % ("{:,}".format(used), "{:,}".format(used),
                                 "{:,}".format(window), pct,
                                 "{:,}".format(int(window * warn))))
                except Exception as e:                        # noqa: BLE001
                    log("[上下文] 查询失败: %s" % e)
            return
        if cmd in ("重置对话", "清空对话"):
            maybe_write_diary(key, event.get("user_id"),
                              list(get_history(key)), "reset", force=True)
            reset_history(key)
            if is_owner:
                instr = ("主人让你把这段对话的记忆清空，你照做了，还有点嫌他费你脑子。"
                         "用一句话傲娇地应一声，让他重新说。")
            else:
                instr = "老主顾让你把这段对话的记忆清空，你照做了。用一句话说句重新开始。"
            send_notice(mtype, target_id, _voice(instr))
            return

        uid = str(event.get("user_id") or "")
        for prefix in ("教 ", "教："):
            if cmd.startswith(prefix):
                body = text[len(prefix):].strip(" :：，,")
                n, dup = add_lesson(body)
                if dup:
                    instr = ("老主顾又教了你一条你早就会的经验。用一句话应一声，"
                             "别显得不耐烦也别啰嗦。")
                elif n:
                    instr = ("你把这条收进了自己的经验里，现在攒着第 %d 条；"
                             "它跟别的经验一样，以后能不能站住，看它被印证还是被推翻。"
                             "用一句话应一声。" % n)
                else:
                    instr = "老主顾想塞给你一条经验，但没塞成（太空或没内容）。用一句话说清没成。"
                send_notice(mtype, target_id, _voice(instr))
                return

        for prefix in ("示范 ", "示范："):
            if cmd.startswith(prefix):
                body = text[len(prefix):].strip(" :：，,")
                ok = record_expectation(body, "来自 %s" % uid)
                instr = ("你收下了一个例子，攒进样本里，下次总结时跟别人的话一起看，"
                         "不是什么标准答案。用一句话应一声。" if ok else
                         "老主顾发了 /示范 但没说清要示范什么。用一句话让他说明白。")
                send_notice(mtype, target_id, _voice(instr))
                return

        if text.strip() in ("/示范", "#示范", "／示范"):
            send_notice(mtype, target_id,
                      _voice("老主顾只敲了 /示范 三个字、没带内容，你不知道他要示范什么。"
                             "用一句话告诉他后面要跟一句话。"))
            return

        if text.strip() in ("/教", "#教", "／教"):
            lessons = load_lessons()
            if not lessons:
                send_notice(mtype, target_id,
                          _voice("老主顾想看你还学了什么，可你现在一条经验都没有。"
                                 "用一句话应一声。"))
                return
            lines = ["%d. %s" % (i + 1, x) for i, x in enumerate(lessons)]
            # 经验不再设条数上限，清单会很长：分条发，别截断也别撑爆一条消息
            head = _voice("老主顾想看你现在攒下的经验，一共 %d 条，清单附在后面。"
                          "用一句话起个头。" % len(lessons))
            send_notice(mtype, target_id, head)
            _buf = ""
            for ln in lines:
                if len(_buf) + len(ln) + 1 > 1200:
                    send_notice(mtype, target_id, _buf)
                    _buf = ""
                _buf += ln + "\n"
            if _buf.strip():
                send_notice(mtype, target_id, _buf)
            return

        for prefix in ("忘教 ", "忘教："):
            if cmd.startswith(prefix):
                arg = text[len(prefix):].strip()
                if not arg.isdigit():
                    send_notice(mtype, target_id,
                              _voice("老主顾想删一条经验，但没给序号。"
                                     "用一句话让他报个数。"))
                    return
                item = drop_lesson(int(arg))
                if item:
                    instr = ("你按老主顾给的序号删掉了一条经验，删掉的是「%s」。"
                             "用一句话应一声。" % item)
                else:
                    instr = ("老主顾想删的经验没有第 %s 条。用一句话告诉他。"
                             % arg)
                send_notice(mtype, target_id, _voice(instr))
                return

        for prefix in ("记住",):
            if cmd.startswith(prefix):
                fact = text[len(prefix):].strip(" :：，,")
                if not fact:
                    send_notice(mtype, target_id,
                              _voice("老主顾让你记一件事，但没说要记什么。"
                                     "用一句话让他说明白。"))
                    return
                n = add_memory(uid, fact)
                if n > 0:
                    log("[记忆] %s -> %s" % (uid, fact))
                    instr = ("你把老主顾说的事记下来了，这是他这边第 %d 条。"
                             "用一句话应一声。" % n)
                elif n == -1:
                    instr = "老主顾让你记的这条你已经记过了。用一句话告诉他重复了。"
                else:
                    instr = "老主顾让你记的事没记成。用一句话应一声。"
                send_notice(mtype, target_id, _voice(instr))
                return

        if cmd in ("记忆",):
            items = _lc("记忆.MEMORY", {}).get(uid) or []
            if not items:
                send_notice(mtype, target_id,
                          _voice("老主顾想看你对他的记忆，可你一条都没记。"
                                 "用一句话应一声。"))
                return
            cap = int(cfg_get("记忆学习.memory_max_per_user"))
            recent = sorted(items, key=lambda x: float(x.get("last_used") or 0))[:]
            cap_text = ("上限 %d" % cap) if cap else "不限条数"
            lines = ["共 %d 条，%s，这里列最近提过的 %d 条："
                     % (len(items), cap_text, len(recent))]
            for i, it in enumerate(recent, 1):
                age = (time.time() - float(it.get("last_used") or 0)) / 86400
                lines.append("%d. %s（%.0f 天前提过）" % (i, it["text"], age))
            send_notice(mtype, target_id,
                      _voice("老主顾要看你对他的记忆，一共 %d 条，清单附在后面。"
                             "用一句话起个头。" % len(items),
                             _title("🧠", "记忆", "%d 条" % len(items))
                             + "\n" + "\n".join(lines)))
            return

        if cmd in ("日记",):
            items = _lc("记忆.DIARY", {}).get(uid) or []
            if not items:
                send_notice(mtype, target_id,
                          _voice("老主顾想看你的日记，可你还没给自己写过。"
                                 "用一句话应一声。"))
                return
            body = "\n\n".join("%s\n%s" % (it.get("date", ""), it["text"]) for it in items)
            send_notice(mtype, target_id,
                      _voice("老主顾想看你的日记，一共 %d 篇，正文全附在后面。"
                             "用一句话起个头。" % len(items),
                             _title("📖", "日记", "%d 篇" % len(items))
                             + "\n" + body))
            return

        if cmd in ("写日记",):
            maybe_write_diary(key, uid, list(get_history(key)), "manual", force=True)
            send_notice(mtype, target_id,
                      _voice("老主顾让你现在写一篇日记，你已经写下去了。"
                             "用一句话应一声。"))
            return

        if cmd in ("换日程",):
            send_notice(mtype, target_id,
                     _voice("老主顾让你重排一份今天的日程，新日程附在后面。"
                            "用一句话起个头。", schedule_text(force_new=True)))
            return

        if cmd in ("余额",):
            info, err = deepseek_balance()
            if err:
                send_notice(mtype, target_id,
                         _voice("主人想查 DeepSeek 账户余额，但查询失败了，原因是「%s」。"
                                "用一句话说一声。" % err))
            else:
                send_notice(mtype, target_id,
                         _voice("主人想查 DeepSeek 账户余额，数字附在后面。"
                                "用一句话起个头。",
                                "余额 %s %s\n其中充值 %s，赠送 %s\n账户可用：%s"
                                % (info["total"], info["currency"], info["topped"],
                                   info["granted"],
                                   "是" if info["available"] else "否（已欠费）")))
            return

        if cmd in ("充值",):
            if is_owner:
                err = ""
                try:
                    subprocess.Popen(["xdg-open", "https://platform.deepseek.com/"],
                                     env=dict(os.environ, DISPLAY=os.environ.get("DISPLAY", ":0")),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as e:            # noqa: BLE001
                    err = str(e)
                if err:
                    instr = ("你想在主人电脑上打开 DeepSeek 充值页，但没打开成功，"
                             "原因是「%s」。用一句话告诉他，"
                             "并把网址 platform.deepseek.com 提一下。" % err)
                else:
                    instr = ("你刚在主人电脑上打开了 DeepSeek 充值页"
                             "（platform.deepseek.com，左侧「充值」）。"
                             "用一句话叫他去充值，充完说一声你给他查余额。")
                send_notice(mtype, target_id, _voice(instr, max_tokens=60))
            return

        if cmd in ("日程",):
            data = schedule_text()
            if data:
                send_notice(mtype, target_id,
                         _voice("老主顾想看今天的日程，日程附在后面。"
                                "用一句话起个头。",
                                _title("📅", "今日日程", time.strftime("%m-%d"))
                                + "\n" + data))
            else:
                send_notice(mtype, target_id,
                         _voice("老主顾想看今天的日程，你今天没排什么安排。"
                                "用一句话应一声。"))
            return

        for prefix in ("提醒",):
            if cmd.startswith(prefix):
                arg = cmd[len(prefix):].strip(" :：")
                when, rest = parse_when(arg)
                if not when or not rest:
                    send_notice(mtype, target_id,
                              _voice("老主顾想设个提醒，但格式没写对。用一句话"
                                     "告诉他可以这样写：/提醒 18:30 吃饭、"
                                     "/提醒 +30m 喝水、/提醒 2026-10-30 09:00 开会。"))
                    return
                add_reminder(uid, when, rest)
                send_notice(mtype, target_id,
                          _voice("老主顾让你在 %s 提醒他「%s」，你记下了。"
                                 "用一句话应一声。"
                                 % (time.strftime("%m-%d %H:%M", time.localtime(when)), rest)))
                return

        forget = re.match(r"^[/#／]忘记\s*(\d+)$", text)
        if forget:
            idx = int(forget.group(1)) - 1
            item = forget_memory(uid, idx)
            if item:
                instr = ("你按老主顾给的序号删掉了一条关于他的记忆，内容是「%s」。"
                         "用一句话应一声。" % item)
            else:
                instr = ("老主顾想删关于他的第 %d 条记忆，但没有这条。"
                         "用一句话告诉他。" % (idx + 1))
            send_notice(mtype, target_id, _voice(instr))
            return

        # ---- 活人感：静默期 / 刷屏收尾 / 忙闲敷衍 / 睡觉装死 ----
        if mtype == "private":
            drain_pending()          # 主人来了，优先把攒着的事办了
            verdict = private_guard(pre_key, text, mtype, target_id, quote_id,
                                    is_owner=is_admin(event.get("user_id"), _事件台(event)))
            if verdict in ("drop", "replied"):
                return

        _conv_lock = _key_lock("%s:%s" % (mtype, target_id))
        if not _conv_lock.acquire(timeout=90):
            log("[并发] %s 上一条还没处理完，这条先丢（等超时）" % key)
            return

        def _conv_done():
            try:
                if _conv_lock.locked():
                    _conv_lock.release()
            except Exception:                     # noqa: BLE001
                pass
        sem.acquire()
        try:
            _now = time.localtime()
            # 他发来 B 站链接就自己先看一遍：标题、UP 主、简介，有字幕连字幕一起读。
            # bili_hint 早就写好了却一直没接进来，所以她收到链接只会说"我看不了视频"；
            # 接进来之后也不能只塞进用户消息——她会以为那是"待办"，跑去开浏览器截图，
            # 折腾几轮回一句"没搞定"。所以放进 system 里当"已经看过的事实"。
            _bili_note, _bili_link = "", False
            if text:
                try:
                    from 核心.框架.媒体处理 import BILI_RE as _bre, bili_hint as _bh
                    if _bre.search(text):
                        _bili_link = True
                        _bili_note = _bh(text, timeout=6)
                        if _bili_note:
                            log("[B站] 先看了一遍：%s" % _bili_note.split("。")[0][:80])
                        else:
                            log("[B站] 链接没抓到内容（风控/网络/没登录态）")
                except Exception as e:            # noqa: BLE001
                    log("[B站] 解析链接失败: %s" % e)
            system_prompt = CFG.get("persona") + (
                "\n\n现在是%s，星期%s（%s）。"
                "涉及时间的问题就按这行说，别自己推算或编造；"
                "也别把钟点说错档：0 点以前的深夜不算凌晨。"
                "**没事别主动报几点几分**——真人不会每句话都带时间，他问钟点才说。"
                % (clock_note(_now), "一二三四五六日"[_now.tm_wday],
                   time.strftime("%Y-%m-%d", _now)))
            # 通用禁令放一处：不分场合都成立的那些，永远都注入。
            # 场合性的分寸不写死在这——那是经验层的事（数据/学习经验.yaml 的 lessons），
            # 只在某种场面成立的判断，让她自己从样本里攒、自己改。
            _rule_keys = list(GENERAL_RULE_KEYS)
            if mtype == "group":
                _rule_keys += list(GROUP_RULE_KEYS)
            system_prompt += rules_prompt(*_rule_keys)
            # 他这句话里带梗就先把词条查好塞进来：让它接得住，而不是硬猜
            if text:
                try:
                    from 核心.框架.能力 import 取能力
                    _meme_prefetch = 取能力("梗.prefetch")
                    if _meme_prefetch:
                        system_prompt += _meme_prefetch(text)
                except Exception as e:            # noqa: BLE001
                    log("[梗百科] 预查失败: %s" % e)
            system_prompt += (
                "\n\n【接着聊，别当新对话】下面是你和他的聊天记录（有私聊也有群里的话）。"
                "这是同一个人的同一段关系：他前面提过的事、你们之间的梗和旧账，该接就接，"
                "别假装第一次见、也别要求他把话说第二遍。真记不清细节就用记忆和日记去对，别硬编。")
            system_prompt += "\n\n【怎么发消息】你是在 QQ 上打字。"
            # 长度与表达方式的硬性约束：出口另有 trim_human 兜底
            system_prompt += (
                "\n按打字算，不按写信算：他说一句你就还一句，他讲一大段你才多说几句；"
                "该短就短——「嗯」「不」「干嘛」也是一句回答，别每次都铺两三句一样长"
                "（这条最多 %d 字）。\n"
                "只答他这一句问的事：不补充、不延伸、不举例、不列步骤、不给方案、"
                "不替他总结。\n"
                "别用「顺便说一句」「另外」「其实」「总的来说」这种转场，"
                "也别用括号补注、别解释你为什么这么说。\n"
                "先给你这个人的反应（嫌、笑、损、好奇、懒得理），再顺手带一句事；"
                "别一开口就讲道理——你是跟他搭话的，不是来解决问题的。\n"
                "他让你给东西（提示词、方案、步骤、名单、模板、教程）也一样用人话："
                "不编号、不列表、不给模板、不分类，别写「下面这段是你的原文」这种空位；"
                "挑最要紧的一两句说，剩下的他要就再问。\n"
                "QQ 没有加粗和标题：别打 **、##、- 这些符号——屏幕上只会出现一堆星号。\n"
                "别先复述他问什么（「你要提示词是吧」「关于这个问题」），开口就说事。"
                % int(cfg_get("出话.hard_chars") or 120))
            _sit = situation()
            # 日程优先：先说她在干什么、忙不忙，情绪是叠加在这之上的
            if _sit["phase"] == "busy":
                system_prompt += ("\n\n【你此刻的状态】手头正忙（%s）。"
                                  % (_sit["activity"] or "有事"))
            elif _sit["phase"] == "sleep":
                system_prompt += ("\n\n【你此刻的状态】你正睡着（%s 是睡觉的时间），"
                                  "被吵到只会不耐烦，一句话打发，别接话茬。"
                                  "现在是%s。"
                                  % (_sit["activity"] or "睡着", clock_note(_now)))
                try:                               # 统一状态说明（此刻.py 一处维护）
                    from 核心.框架.能力 import 取能力
                    _sleep_note = 取能力("生活.sleep_note", lambda *a, **k: '')
                    system_prompt += _sleep_note()
                except Exception:                  # noqa: BLE001
                    pass
            elif _sit.get("wind_down"):
                system_prompt += ("\n\n【你此刻的状态】你正准备睡（%s），过一会儿就躺下了。"
                                  "困了、想睡了，话自然短；他要没什么要紧事就说句「困了」「先睡了」"
                                  "这类收尾的话，别硬撑着聊。"
                                  % (_sit.get("activity") or "睡前收尾"))
            # 多维情绪摆给她自己看：不是面板数字，是"今天这股劲"
            try:
                from 核心.框架.能力 import 取能力
                _feels_now = 取能力("情绪.feels", lambda: {})
                _f_now = _feels_now()
                _hot = [(k, int(v)) for k, v in _f_now.items()
                        if k not in ("闷", "累") and v >= 25]
                if _hot:
                    system_prompt += (
                        "\n\n【你此刻的情绪】%s。让它影响你说话的样子——劲大的那根决定语气和长短；"
                        "但别报数字，也别说「我现在很累」「我有点闷」这种说明书话，直接那样说话就行。"
                        % "、".join("%s %d" % (k, v) for k, v in _hot))
                try:                       # 组合情绪只给走向，不许点名字（开源那套的红线）
                    from 核心.框架.能力 import 取能力
                    _ct = 取能力("情绪.combo_tone", lambda: '')
                    _tone = _ct()
                    if _tone:
                        system_prompt += (
                            "\n（这会儿说话往这个方向走：%s。"
                            "但「嫉妒」「委屈」「撒娇」这类词一个都不许说出口——"
                            "说出来就成了台词，人不会这么讲话。）" % _tone)
                except Exception:          # noqa: BLE001
                    pass
            except Exception:                      # noqa: BLE001
                pass
            if _sit["mood"] == "angry":
                system_prompt += ("\n\n【你此刻的心情】还在生气。语气带刺、话短，"
                                  "别一下软下来，也别装作没事；他哄你了才慢慢缓和。")
            elif _sit["mood"] == "ignored":
                system_prompt += ("\n\n【你此刻的心情】被晾着了，有点闷，回得敷衍点，"
                                  "别主动热络。也别当面跟他算账、别提你等了多久——"
                                  "心里不痛快，话自然淡一点就够了。")
            if mtype != "group" and text:
                # 私聊说的也记进 USER_LINES：群聊那边才看得见他刚在私聊里说过什么
                # 〔私聊〕这个标是给群聊那边看的：认人用，内容不许搬进群
                _ul = USER_LINES.setdefault(
                    str(event.get("user_id")), deque(maxlen=(int(cfg_get("框架.上限.跨会话发言条数")) or None)))
                _line = "〔私聊〕" + str(text)
                if not _ul or list(_ul)[-1] != _line:
                    _ul.append(_line)
            mem = memory_prompt(event.get("user_id"), text)
            if mem:
                system_prompt += mem
            if mtype == "group":
                prev = list(USER_LINES.get(str(event.get("user_id")), []))
                prev = [x for x in prev if str(x).strip()]
                # 私聊里说的话不打进群聊上下文：他私聊里让你读文件、跟你算账、
                # 说家里的事，群里一个字都不该出现（2026-11-15 就这么把私聊
                # 测试读文件的事聊到群里去了）。人还是认得出来的——群近况里
                # 有他刚说的话，记忆里也有人。
                _priv = [x for x in prev if str(x).startswith("〔私聊〕")]
                prev = [x for x in prev if not str(x).startswith("〔私聊〕")]
                if len(prev) > 1:
                    system_prompt += ("\n\n【他之前在别的群跟你说过】\n"
                                      + "\n".join("- " + x for x in prev[:-1]))
                if _priv:
                    system_prompt += ("\n\n【私事别外传】他在私聊里跟你说的话、"
                                      "你们私聊里在做什么，都属于你们俩的私事："
                                      "群里一个字都不许提，也别接着那边的话头往下说——"
                                      "群里按大家在聊的说。")
                ctx = _ctx_text(event.get("group_id"))
                if ctx:
                    # 群近况没有自己的配额：它和历史、和系统提示词**共用** 1M 的 80%。
                    # 把已经占掉的（历史 + 当前提示词）扣掉，剩下多少全给群近况——
                    # 不再有"最多占两成"这种额外上限。
                    try:
                        _clip = _lc("记忆.clip_lines")
                        _bc = _lc("记忆.budget_chars")
                        _wr = _lc("记忆.warn_ratio")
                        if not (_clip and _bc and _wr):
                            raise RuntimeError("记忆裁剪能力没装")
                        _cap = int(_bc() * _wr())
                        _hist_chars = sum(len(str(m.get("content") or ""))
                                          for m in get_history(key))
                        _room = max(20000, _cap - _hist_chars - len(system_prompt))
                        _lines = ctx.splitlines()
                        _ck = (str(event.get("group_id")), len(_lines), _room)
                        _cache = GROUP_CLIP_CACHE.get(str(event.get("group_id")))
                        if _cache and _cache[0] == _ck:
                            ctx = _cache[1]                  # 同一批行数，直接复用
                        else:
                            ctx = _clip(_lines, _room)
                            GROUP_CLIP_CACHE[str(event.get("group_id"))] = (_ck, ctx)
                    except Exception as e:            # noqa: BLE001
                        log("[上下文] 群近况按剩余额度截断失败，直接给全量: %s" % e)
                    system_prompt += ("\n\n【群里最近在聊】先看懂这些再说话，别答非所问，也别重复别人说过的：\n"
                                      + ctx)
            else:
                # 私聊也带着他在群里说过的话：同一个人，不该一进私聊就断片
                _pl = []
                for _x in list(USER_LINES.get(str(event.get("user_id")), [])):
                    _x = str(_x)
                    if not _x.strip():
                        continue
                    # 〔私聊〕这个标只给群聊那边看，私聊里不用摆出来
                    _txt = _x.replace("〔私聊〕", "", 1)
                    if _txt == str(text):
                        continue          # 这条就是他现在说的
                    _pl.append(_txt)
                if _pl:
                    system_prompt += ("\n\n【他最近在群里／别处说过的话】"
                                      "同一个人，不一定是跟你说的：\n"
                                      + "\n".join("- " + x for x in _pl))
                _mine_in_groups = []
                for _g, _lines in GROUP_RECENT.items():
                    for _ln in list(_lines):
                        if str(_ln).startswith("我："):
                            _mine_in_groups.append(str(_ln))
                if _mine_in_groups:
                    system_prompt += ("\n\n【你最近在群里说过】\n"
                                      + "\n".join("- " + x[2:] for x in _mine_in_groups))
                # 群聊里的分寸不写死：归学习层的 lessons 管（她从那边的样本里学）
                if at_blank:
                    system_prompt += (
                        "\n\n【他只@了你，什么都没说】他要找你的话还没打出来。"
                        "直接问他找你干嘛，就一句短话；"
                        "别自己猜题目、别编他问了什么、也别阴阳怪气。")
                elif _media_ask:
                    system_prompt += (
                        "\n\n【他先发了东西，再把你@过来】他多半是在问刚才那张图/"
                        "那个表情包是什么意思、或者要你接着看图说话。"
                        "先看图上的字和画面内容再答；看得见什么就说什么，"
                        "别只回一句「叫我干嘛」，也别编图里没有的东西。")
                elif _prev_ask:
                    system_prompt += (
                        "\n\n【他问的是这句】「%s」——他是发完这句才 @ 你的，"
                        "所以你要回答这个，别只回一句「叫我干嘛」；"
                        "不知道就直说不知道。" % _prev_ask)
                _cur = nickname or "群友"
                system_prompt += (
                    "\n\n【这两条在说谁】上面那条消息是 %s 说的；你回的话就是回给他。\n"
                    "群里有好几个人。聊天记录前面那个名字就是说话的人。\n"
                    "**任何时候都别把 QQ 号念出来**——连你自己的号也别念，也别写成「QQ1xxxx」这种；"
                    "要说谁就说名字或「你」。\n" % _cur)
                from 核心.框架.运行状态 import group_roster as _roster
                _rl = _roster(event.get("group_id"))
                if _rl:
                    system_prompt += "\n\n【群里的人】%s" % _rl
                system_prompt += (
                    "\n\n【场合】这是群聊，不是私聊，好几个人同时在说话。\n"
                    "群友之间开玩笑、黑话、互骂是常态，别照字面当真"
                    "（「他死了」多半是说游戏掉线，「傻逼」可能是互相闹着玩）；\n"
                    "没看懂就先问一句「啥意思」，或者干脆不接，别硬接、别自己圆；\n"
                    "别编他们没说过的话，也别猜谁是谁；拿不准的事就说不知道，"
                    "你只是群里一个嘴碎的旅人，不是什么都知道。")
            # 走过一次就记住：以前办过类似的事，把旧路摆出来（走不通让它自己重探）
            try:
                from 核心.框架.能力 import 取能力
                _rp = 取能力("路线.route_prompt")
                _route = _rp(text) if (_rp and is_owner and text) else ""
                if _route:
                    system_prompt += _route
            except Exception as e:                # noqa: BLE001
                log("[路线] 注入失败: %s" % e)
            # 她库里有哪些梗图（只列题材，不列编号）：接梗时心里有数
            try:
                from 核心.框架.表情包库 import sticker_prompt as _stk
                system_prompt += _stk()
            except Exception as e:                # noqa: BLE001
                log("[表情] 清单注入失败: %s" % e)
            system_prompt += learning_prompt(mtype)
            system_prompt += apps_prompt()
            if _bili_note:
                system_prompt += (
                    "\n\n【他刚发来的视频，你已经看过了】\n%s\n"
                    "这就是你看到的全部。**别去开浏览器、别截图、别跑命令「打开」它**——"
                    "内容已经在你手里了，直接跟他聊；他问细节，你能答多少答多少，"
                    "没看到的地方就说没注意，不许说「我打不开」「我试了几轮没搞定」。"
                    "（「字幕原文」是视频里一句句说的话，你照着这个理解内容；"
                    "简介和热评是别人写的、热评是别人看完说的——顺着聊就行，"
                    "别当成你自己写的，也别大段念出来）"
                    % _bili_note)
            elif _bili_link:
                system_prompt += (
                    "\n\n【他刚发来的视频链接】你这会儿没打开（抓不到内容）。"
                    "就直说打不开、让他把标题或内容说一句，别编、也别提什么工具。")
            system_prompt += ("\n\n【屏幕】你能看到当前屏幕（截图），也能动鼠标键盘。"
                              "screen_look 会附上屏幕上认出的文字（OCR），那就是你能看见的全部内容；"
                              "就描述这些文字和窗口标题里有的东西，没认出来的细节别编。"
                              "你拥有鼠标和键盘的完全控制权：浏览网页或软件时不要只看第一屏，"
                              "像人一样用 scroll_page 向下滚动、翻页或按方向键，去看看下面藏着什么；"
                              "看到有趣的视频或帖子，就用鼠标点开它。"
                              "如果画面里已经打开了目标页面/软件，别重新搜索或重复打开，直接用鼠标操作它。"
                              "一旦截图里出现登录、验证码、扫码、授权之类的窗口，"
                              "立刻停手，截图发给我并傲娇求助（就一句，你自己组织，别客气）。")
            # 说话的地方：QQ 之外还有哔哩哔哩私信（协议端投递时打了「平台」标）。
            # 同一个人格的记忆只有一份，换平台不是换人 —— 别问「你是谁」，也别拒。
            _平台 = str(event.get("平台") or "QQ").strip()
            if _平台 and _平台 != "QQ":
                能收 = ("这边只能收文字" if _平台 == "抖音" else "这边只能收文字和图")
                不可提 = ("别许诺发语音、发图、发文件，"
                          if _平台 == "抖音" else "别许诺发语音、发文件，")
                system_prompt += (
                    "\n\n【在哪儿说话】这条是从%s私信发来的，不是 QQ。\n"
                    "你记着的人和事照旧算数：要是同一个人换了地方来找你，"
                    "认得出就认，别装不认识、别问「你是谁」、也别说「我加不了你」。\n"
                    "%s，所以%s"
                    "也别提 QQ 上的功能（空间、说说、戳一戳）——"
                    "那些在这儿没有。" % (_平台, 能收, 不可提))
            sp = schedule_prompt()
            if sp:
                system_prompt += sp
            if interject:
                system_prompt += ("\n\n【插话】没人叫你，是你自己听见了凑上去搭一句。"
                                  "只回一句，短，别总结别追问太多，也别长篇大论。")
            elif quote_me:
                system_prompt += ("\n\n【对话背景】对方引用了你刚说的一句话，顺着那句话接下去，别当没看见。")
            elif is_owner:
                system_prompt += ("\n\n【看图规矩】只谈这条消息里带的图，"
                                  "别拿以前发过的图顶替（他发了新图，就别再说上一张）。"
                                  "图上的字认得清就照字说，认不清就说认不准，别编。")
                system_prompt += ("\n\n【图片】对方发来的图会自动存到本机，消息里会告诉你路径。"
                                  "视频也一样：会自动存进 Videos 并附上时长、分辨率有没有声音；"
                                  "别人发 B 站链接过来，你会自己点开看标题、UP 主、简介和字幕，"
                                  "消息里会把看到的东西给你。"
                                  "看不到画面内容就别硬编，就按收到的这个视频说人话；"
                                  "**永远不许说「我没有看视频的功能」「我只能一屏一屏看截图」"
                                  "「你看不了视频」这类话——那是拆自己的台**，看得见多少说多少就行。"
                                  "要另存/移动就用 save_image 工具，"
                                  "别去 .cache/thumbnails 或系统里用 ls/find 猜哪张是对方的图。")
                system_prompt += ("\n\n【对话对象】对方是你的老主顾、也是熟人，能给你结账的那种。"
                                  "对他可以给折扣、可以损得更狠，也可以讨赏；他让你白干你就抱怨两句再照做。")
                if cfg_get("动作路线.agent.enable"):
                    system_prompt += ("\n\n【能操作这台电脑】你能直接在这台 Linux 机器上跑命令。"
                                      "对方让你开程序、搜东西、查状态、改设置、看文件时，"
                                      "先调 run_command 真的去做，拿到结果再说一句人话。"
                                      "别只说“好的我去看看”这种空话，也别凭猜测回答电脑上的事。"
                                      "做不到就说做不到，不要编。"
                                      "开网页/搜索统一用 xdg-open，例如 xdg-open \"https://www.bilibili.com\"、"
                                      "xdg-open \"https://www.bing.com/search?q=关键词\"（关键词 URL 编码）。"
                                      "打开本机客户端直接跑它的可执行文件，例如哔哩哔哩："
                                      "/opt/apps/io.github.msojocs.bilibili/files/bin/bin/bilibili、"
                                      "钉钉：/opt/apps/com.alibabainc.dingtalk/files/Elevator.sh（末尾加 & 后台运行）。"
                                      "**不要用 bilibili:// 这类自定义协议**，本机没注册，必然失败。"
                                      "命令失败就换一种方式再试，最多试两种，别反复瞎试。\n"
                      "**上 B 站一律用 bili_ 开头的工具**（bili_browse 刷、bili_watch 看、"
                      "bili_act 点赞投币收藏/弹幕/评论、bili_post 发动态、bili_dm 私信）："
                      "走的是她自己那个 B 站号，看到的就是她看到的。"
                      "**想给别人看一条视频，就用 bili_dm 带上 video** —— 那是视频卡，"
                      "别只甩一条链接；B 站上就干这个（分享视频），闲聊留给 QQ。"
                      "**别开哔哩哔哩客户端、也别用 xdg-open 打开 B 站网页**再截图认字 —— "
                      "那条路又慢又认不准，她自己的号也登录不上。\n"
                                      "开完程序后顺手截图发给对方确认（用 screenshot 工具），别只说“打开了”。"
                                      "对方追问「开了吗 / 成功了吗 / 刚才那个怎么样了」时，"
                                      "**不要搜索**：先用 run_command 查进程（pgrep）或截图确认，再回答。"
                                      "对方的文件一般放在 %s ，找文件先看这里，存文件也存这里。" % downloads_dir())
                    # 抖音那边是另一家：B 站能搜，抖音只有推荐流；「看懂」靠抽帧
                    try:
                        from 通道 import 抖音 as _dy2
                        _有抖音 = _dy2.可用() and _dy2._开()
                    except Exception:                 # noqa: BLE001
                        _有抖音 = False
                    if _有抖音:
                        system_prompt += (
                            "\n\n【抖音】她还有个抖音号，那边用 douyin_ 开头的工具："
                            "douyin_browse 刷推荐流（只能一条条往下翻，没有搜索也没有热榜）、"
                            "douyin_watch 看懂一条作品（抽几帧真画面认出来，抖音没字幕可读）、"
                            "douyin_share 把作品当卡片分享到私信、douyin_act 点赞收藏关注/评论。"
                            "**有人发抖音分享链接或作品号过来，就直接 douyin_watch 看**，"
                            "别用浏览器去开抖音网页（登录不上，也看不见画面）。"
                            "想给他看一条好视频，用 douyin_share 发卡片，别甩链接。")
            elif CFG.get("owners"):
                system_prompt += ("\n\n【对话对象】对方是普通客人，报酬要算清楚，别轻易让价。")
            if mtype == "private":
                _rhythm = dm_state(key).pop("rhythm_hint", None)
                if _rhythm:
                    system_prompt += ("\n\n【此刻的情况】%s。"
                                      "要不要照平时那样接话、还是敷衍一句、干脆不回，你自己拿捏；"
                                      "真要收场就好好收，别装作没事。" % _rhythm)
            if mtype == "private" and dm_state(key).pop("busy_hint", None):
                _ca = _取能力("生活.current_activity")
                _act = _ca() if _ca else ""
                system_prompt += ("\n\n【隐藏提示】你此刻正在「%s」，很忙。"
                                  "想让他等就直说。"
                                  % ((_act or {}).get("title") or "忙"))

            # 「他只回几个字=敷衍」这种按字数判的规矩已经删了：
            # 「接」这种一两个字的回复往往正是在回答她上一句问的问题，
            # 硬塞「他太敷衍」会让她反过来追问「接什么」，等于自己打自己脸。
            # 短回复怎么理解，交给模型看上下文，规矩进经验。
            # 自我层面板（文档 A 的 P2）：只读、默认关、一个会话只注一次
            try:
                system_prompt += self_panel_for(key)
            except Exception:                  # noqa: BLE001
                pass
            # 生活化的上下文（今天的事 + 心里的目的 + 屏幕所见）只从这一处拿：
            # 睡眠时整包为空，不再靠每个模块自己判断"该不该注入"
            try:
                from 核心.框架.能力 import 取能力
                _life_bundle = 取能力("生活.life_bundle", lambda: '')
                system_prompt += _life_bundle()
            except Exception as e:                # noqa: BLE001
                log("[此刻] 注入失败: %s" % e)
            # 承诺账本 + 信任：两本账都摆出来，她说话才接得住
            try:
                from 核心.框架.能力 import 取能力
                _pb = 取能力("生活.pledge_block", lambda *a, **k: '')
                _hb = _pb("his")
                if _hb:
                    system_prompt += ("\n\n" + _hb +
                                      "\n（他回来的时候可以把这笔账念一句，别一次全倒出来；"
                                      "他真做完了就算了。别报「欠 2 分」这种数字，那是你心里的事）")
                _mb = _pb("mine")
                if _mb:
                    system_prompt += ("\n\n" + _mb +
                                      "\n（这是你自己欠他的：心里有点压力，可以主动提一句，"
                                      "别说成正式道歉，也别一次全还）")
            except Exception as e:                # noqa: BLE001
                log("[承诺] 注入失败: %s" % e)
            try:
                from 核心.框架.能力 import 取能力
                _tl = 取能力("情绪.trust_level", lambda: 0)
                _lv = _tl()
                if _lv not in ("信任", "基本信"):
                    system_prompt += ("\n\n【你对他】%s。不用说分数：疑心就说疑心的口气——"
                                      "他说什么你先掂量一下真假，可以追问「真的？」「你少来」，"
                                      "但别像审讯，也别把「信任」「怀疑」这些词说出口。"
                                      % _lv)
            except Exception as e:                # noqa: BLE001
                log("[信任] 注入失败: %s" % e)
            system_prompt += radar_text()
            # 她自己刚动过电脑的记录（冲浪日志 + 求助现场）：不给她这段，
            # 被问「你用迅雷干嘛」时她只能嘴硬否认
            system_prompt += self_action_text()

            # 记忆自己管容量：没到上限就用全量，到 1M 的 80% 会强制压一遍
            # （记忆卡片.enforce_cap：最老的对话转记忆 + 记忆卡强制降一档）
            _hist = get_history(key)
            try:
                _enforce = _lc("记忆.enforce_cap")
                if _enforce:
                    _hist, _cap_note = _enforce(_hist, event.get("user_id"))
                if _cap_note:
                    system_prompt += _cap_note
            except Exception as e:                # noqa: BLE001
                log("[记忆] 容量兜底失败，这次发全量: %s" % e)
                _hist = get_history(key)
            try:                       # 她自己在别处（别的群/私聊）刚说过什么
                system_prompt += her_said_block(event.get("user_id"), mtype, target_id)
            except Exception as e:                # noqa: BLE001
                log("[跨频道] 注入失败: %s" % e)
            messages = [{"role": "system", "content": system_prompt}]
            messages += _hist
            user_content = text
            if mtype == "group" and nickname:
                # 身份只认 QQ 号：昵称会重名、会改、也可能取不到，号码是唯一的
                _who = nickname or "群友"
                try:
                    _qq = str(event.get("user_id") or "")
                    if _qq:
                        _who = "QQ%s" % _qq
                except Exception:                 # noqa: BLE001
                    pass
                user_content = ("%s说：%s" % (_who, text) if text
                                else "%s发了个视频" % _who if videos
                                else "%s发了张图" % _who)
            elif not text:
                if videos:
                    user_content = "发了个视频 没说话"
                elif images:
                    user_content = "发了张图 没说话"
                elif sticker_urls:
                    user_content = "只发了个表情包 没说话"
                else:
                    user_content = "发了条空消息"
            # 图不再整张塞进上下文（base64 一张两万多字）：先让看图模型说一句人话，
            # 只把这句话带进来，省几十倍上下文，也不用压缩原图
            descs = []
            if images:
                try:
                    from 核心.框架.媒体处理 import describe_images
                    descs = describe_images(images)
                except Exception as e:                # noqa: BLE001
                    log("[看图] 描述失败: %s" % e)
            if descs:
                user_content += "（发来的图：%s）" % "；".join(descs)
            if saved_stickers:
                user_content += ("（发来 %d 个表情包；表情包不是照片，"
                                 "按它的情绪或梗回应就行，别当成图片去描述内容）"
                                 % len(saved_stickers))
            if saved_files:
                # 路径和工具名只给她自己看：她上一版把这句里的"路径"照搬进台词，
                # 开口就是"这条路径里的内容跟刚才那份是同一本"，一股机房味。
                user_content += ("（他发来文件，就存在 %s。想看内容你就用 read_document 打开它。"
                                 "「路径」「工具」「字数」这些词一个字都不许说出口，"
                                 "只说内容本身，用聊天的口气）"
                                 % "、".join(saved_files))
            elif _files:
                user_content += ("（他发来 %d 个文件，但我这边没下下来，让他重发一次）"
                                 % len(_files))
            else:
                # 他 @ 你、或者私聊直接跟你说话 = 在指使你做事，那就别管他说的是
                # 哪个词：刚发来的文件直接把路径给上（2026-11-15 群里 @ 一句
                # "读一下这个文件"，她手里没路径，只能回"没收到文件"）。
                # 只有没 @ 的闲聊才按"这句是不是在说文件"筛一下。
                _at_her = (mtype != "group") or bool(mentioned_me(raw, self_id))
                _lf = recall_files(pre_key, event.get("user_id"),
                                   "" if _at_her else text)
                if _lf:
                    # 他说的是刚才那个文件，不是新话题：路径直接给他，别再去翻目录
                    if _at_her:
                        user_content += ("（他让你弄的就是刚才发来的那个文件，就在本机 %s；"
                                         "直接 read_document 打开，别回“没收到文件”。"
                                         "「路径」「工具」这些词不能出现在你的话里）"
                                         % "、".join(_lf))
                    else:
                        user_content += ("（他刚才发来文件 %s，还在本机；"
                                         "要看内容就 read_document 打开。"
                                         "别把「路径」「工具」这类词说出来）"
                                         % "、".join(_lf))
                    log("[文件] 这句问的是刚才那个文件，把路径一起带上")
            if saved_images:
                user_content += "（看到了这张图）"
            if image_text:
                user_content += "（图上的字：%s）" % image_text
            if video_note:
                user_content += "（%s）" % video_note
            if voice_note:
                user_content += "（%s）" % voice_note
            if _bili_note:
                user_content += "（他发来的是 B 站视频链接，内容你已经看过了，见上面那一段）"
            elif _bili_link:
                user_content += "（他发来的是一个 B 站视频链接，你这会儿没点开）"
            # 普通网页链接：照官方 deepseek_read_url 的做法，先把正文抓下来再让她说话
            if text and not _bili_link:
                _u = re.search(r"https?://\S+", text)
                if _u:
                    try:
                        _page = web_fetch(_u.group(0), timeout=15)[:1200]
                    except Exception:             # noqa: BLE001
                        _page = ""
                    if _page:
                        user_content += ("（他发来的链接，你点开看过了，正文摘要：%s）"
                                         % _page.replace("\n", " "))
                        log("[抓取] 链接正文 %d 字已读入" % len(_page))
            # 问的是陌生的人名/作品/事件：先查好再让她开口，别张口就说没听过
            _look = ""
            if text and not images and (mtype == "private" or at_me):
                try:
                    _look = auto_lookup(text)
                except Exception as e:            # noqa: BLE001
                    log("[查询] 失败: %s" % e)
            if _look:
                user_content += ("（你刚查了一下：%s。就用这些说，别说「我没听过」；"
                                 "查到的跟问的对不上就当没用）" % _look)
            if images and not descs and not image_text:
                if saved_images:              # 图下载成功了，只是没认出内容
                    user_content += "（图看到了但说不上来是什么，别硬编）"
                else:
                    user_content += "（图没加载出来 让对方重发一张）"
            messages.append({"role": "user", "content": user_content})
            log("收到 %s %s: %s%s" % (key, nickname, text,
                                     (" [看完 %d 张图]" % len(descs)) if descs else ""))
            # 只有明确要办事/带图时才走工具轮；纯闲聊走轻量轮
            # 不再靠关键词表决定"要不要给它工具"：工具一直给，调不调它自己判断
            try:
                _rp = _lc("记忆.record_prompt")
                if _rp:
                    _rp(key, system_prompt, messages)
            except Exception:                     # noqa: BLE001
                pass
            # 日程说她在忙：群里也一句打发，跟私聊同一处口径
            # （以前忙只作用在"要不要接"这一步，一旦被点名就整段发挥，跟闲时一样）
            if (mtype == "group" and not interject
                    and (_sit or {}).get("phase") == "busy"):
                from 核心.框架.运行状态 import busy_line as _busy
                from 核心.框架.运行状态 import busy_should_reply as _busy_ask
                if not _busy_ask("group", _sit, text):
                    _conv_done()
                    return                   # 忙着，这条先不理
                line = _busy(_sit, text, key)
                if line:
                    push_turn(key, user_content, line)
                    # 跟正常回复一样：只有冲她来的才 @ 人，顺手插一句不 @
                    _at = event.get("user_id") if to_me else None
                    from 核心.框架.运行状态 import reply_like_human as _rlh
                    if _rlh(mtype, target_id, line, text, reply_to=quote_id, at_qq=_at):
                        note_group_message(event.get("group_id"), "我", line)
                        LAST_GROUP_REPLY[_gid] = time.time()
                        LAST_REPLY_TARGET[_gid] = str(event.get("user_id"))
                        log("[节奏] 日程说她正忙，群里一句打发：%s" % line)
                    _conv_done()
                    return
            # 先亮「正在输入…」再生：真人是打着字出来的，凭空弹一整段太像机器。
            # 私聊才有这个状态；群聊接口不收群号。
            _typing(mtype, target_id, True)
            use_agent = is_owner and cfg_get("动作路线.agent.enable")
            # 这轮要是只甩了个链接过来，内容已经在手里了：不给她工具，
            # 免得她再去 which/xdg-open/截图，折腾半天回一句「没搞定」。
            if _bili_note and not re.sub(r"https?://\S+", "",
                                          str(text or "")).strip(" ，。！？、~～.\n"):
                use_agent = False
            reply, need_confirm = (agent_turn(messages, key, mtype, target_id,
                                              event.get("user_id"), goal=text) if use_agent
                                   else (light_turn(messages, event.get("user_id")), False))
            if not str(reply or "").strip():
                # 空回复先别放弃：要一次极短的（思考模型偶尔把 token 全花在推理上）
                log("[生成] 模型没给出内容，再要一次短的")
                try:
                    from 核心.框架.能力 import 取能力
                    _compose = 取能力("情绪.compose", lambda *a, **k: '')
                    reply = _compose("刚才那句说空了。用一句话回他，short，"
                                     "别提任何过程，直接说。", max_tokens=60,
                                     context=messages[1:])
                except Exception as e:               # noqa: BLE001
                    log("[生成] 补一句失败: %s" % e)
                    reply = ""
            if not str(reply or "").strip():
                # 还是空的：**也得说一句**。静默不回 = 他以为她压根不理人。
                # 这句是硬编的、不走模型 —— 接口挂了也得有回应。
                log("[生成] 两次都没拿到正文，发一句软话收场（不静默）")
                reply = "唔……我刚卡了一下，你说的我记着呢。"
            if not need_confirm:
                try:                 # 她有时候把「[图片]」当话写：那不是话，也发不出图
                    from 通道.消息通道 import strip_placeholders as _sp
                    _clean, _ph = _sp(reply)
                    if _ph and not _clean.strip():
                        log("[生成] 她只写了占位符（%s），重生成一次" % "、".join(_ph))
                        messages.append({"role": "system", "content":
                                         "（你刚才那条只写了「%s」这种占位符——那不是话，也发不出图。"
                                         "要发图只能调 draw_image；不发图就用嘴说一句话。）"
                                         % "、".join(_ph)})
                        _re, _ = (agent_turn(messages, key, mtype, target_id,
                                             event.get("user_id")) if use_agent
                                  else (light_turn(messages, event.get("user_id")), False))
                        if str(_re or "").strip() and _sp(_re)[0].strip():
                            reply = _re
                except Exception as e:            # noqa: BLE001
                    log("[生成] 占位符检查跳过: %s" % e)
                reply = tidy_text(reply)
                # 长度收口：句数与总字数上限见 通道.消息通道.trim_human。
                # 提示词约束不稳定，出口另行保证。
                # 长度按他这条说了多少来定档（不是死数），再乘上此刻的情绪：
                # 累、闷的时候话自然短，开心、好奇的时候愿意多说两句
                # 结束前自检：跟最近三句自己说过的撞车就重要一次（别当复读机）
                try:
                    _mine = [str(x) for x in (_GLOBAL.get("said_recent") or [])][-3:]
                    if _mine and reply:
                        import difflib as _dl
                        _worst = max(_dl.SequenceMatcher(None, reply, m).ratio() for m in _mine)
                        if _worst >= 0.75:
                            log("[自检] 跟上一次说的太像（%.2f），重要一句" % _worst)
                            _again, _ = (agent_turn(messages, key, mtype, target_id,
                                                    event.get("user_id")) if use_agent
                                         else (light_turn(messages, event.get("user_id")), False))
                            if str(_again or "").strip():
                                reply = _again
                except Exception as e:            # noqa: BLE001
                    log("[自检] 跳过: %s" % e)
                reply = trim_human(reply, budget=长度预算(text, k=说话系数()))
                # 补一点人的毛刺（只加字不删字、一条最多一处，见 通道.消息通道.人味一句）
                reply = 人味一句(reply)
                try:
                    from 核心.框架.运行状态 import scrub_qq as _scrub
                    reply = _scrub(reply)          # 发出去的话里不留 QQ 号
                except Exception:                 # noqa: BLE001
                    pass
                push_turn(key, user_content, reply)
                try:              # 「花一句答应，说了没做都算数」：她自己松口的话也记账
                    from 核心.框架.能力 import 取能力
                    _pscan2 = 取能力("生活.pledge_scan", lambda *a, **k: None)
                    _pscan2(reply, "mine")
                except Exception:                 # noqa: BLE001
                    pass
                # 上下文不再"把丢掉的对话转成记忆"：记忆本来就由记忆卡在管
                # （日常 add_memory + 记忆卡片按期老化），上下文只是这一次能发多少。
                hist_now = get_history(key)
                # 历史不再有轮数上限，所以按「又攒了多少条」来触发写日记
                every = max(10, int(cfg_get("记忆学习.diary.every_messages")))
                seen = DIARY_SEEN.get(key, 0)
                if len(hist_now) - seen >= every:
                    DIARY_SEEN[key] = len(hist_now)
                    maybe_write_diary(key, event.get("user_id"), hist_now, "full")
        finally:
            sem.release()

        # 对方在等回复时又发了新消息 → 这条旧回复直接丢掉
        if send_epoch(str(event.get("group_id") if mtype == "group"
                          else event.get("user_id"))) != my_epoch:
            log("[打断] %s 又说话了，丢掉这条旧回复：%s" % (key, reply.replace("\n", " ")))
            _typing(mtype, target_id, False)
            _conv_done()
            return

        # 别秒回：先“打字”一会儿再发；放在释放并发槽之后，免得占着名额
        human_pause(reply, text)
        # 语音、表情都由模型判断；没换成语音就发文字
        sent_voice = False
        if not need_confirm:
            sent_voice = maybe_send_voice(mtype, target_id, reply)
        if not sent_voice:
            at_qq = None
            # 只有「这条确实是冲她来的」（@ 她 / 引用她 / 接她的话）才 @ 回对方。
            # 顺着群里的话题插一句的时候不 @：18:20 那次就是这样——她接的是两分钟前
            # 另一个人的话，却 @ 了刚 @ 别人的那位，群里看着就是「认错人」。
            if mtype == "group" and to_me:
                at_qq = event.get("user_id")
            if send_text(mtype, target_id, reply, reply_to=quote_id, at_qq=at_qq) and mtype == "group":
                gid_done = str(event.get("group_id"))
                note_group_message(event.get("group_id"), "我", reply)
                LAST_GROUP_REPLY[gid_done] = time.time()
                LAST_REPLY_TARGET[gid_done] = str(event.get("user_id"))
            if not need_confirm:
                time.sleep(random.uniform(0.4, 1.0))
                maybe_send_sticker(mtype, target_id, reply)
        if cfg_get("记忆学习.learning.record_own") and not need_confirm:
            record_sample("own", reply)          # 默认关：自己学自己容易越走越偏
        if mtype == "group":
            LAST_GROUP_REPLY[str(event.get("group_id"))] = time.time()
            if not need_confirm:
                maybe_random_poke(event.get("group_id"), event.get("user_id"))
        _typing(mtype, target_id, False)      # 说完了，别再亮着"正在输入"
        _conv_done()                          # 这一条彻底说完，才放开这个会话
        log("回复 %s: %s" % (key, reply.replace("\n", " ")))
    except Exception as e:                            # noqa: BLE001
        # 多打一行紧凑的摘要：出错时一眼能 grep 到原因，不用翻整段 traceback
        log("[错误] 这条消息没处理成：%s: %s" % (type(e).__name__, e))
        log("处理消息出错:\n" + traceback.format_exc())
        try:                       # 出错也得把"正在输入"熄掉，别让她永远显示在打字
            _typing(mtype, target_id, False)
        except Exception:                          # noqa: BLE001
            pass
        try:
            _conv_done()
        except Exception:                          # noqa: BLE001
            pass
