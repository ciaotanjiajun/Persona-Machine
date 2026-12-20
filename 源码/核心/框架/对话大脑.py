"""大脑层：System Prompt 组装、模型调用、Function Calling、消息处理主流程。"""

import json
import threading
import os
import random
import re
import shutil
import subprocess
import sys
import time
from 核心.框架.运行状态 import persona_name
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from 系统 import 桌面能力 as gui

# 情绪能力走「能力表」（彻底解耦：不再 import 核心.插件.情绪，可插拔/拆仓）。
# 取不到（情绪插件停用/拆仓没装）就优雅降级。顶部 3 个走代理（函数内裸用能找到）。
from 核心.框架.能力 import 取能力 as _取能力


def _voice(语音, 文字):
    """指令面板的发话包装：有语音就带语音，没语音就纯文字。"""
    if 语音:
        return "〔语音〕%s\n%s" % (语音, 文字)
    return 文字


def _strip_my_mentions(text, self_id):
    """把消息里 @自己 的部分剥掉，剩下的才是正文。全剥完返回空串。"""
    import re
    t = str(text or "")
    if not t or not self_id:
        return t
    t = re.sub(r"\[CQ:at,qq=%s\]" % re.escape(str(self_id)), "", t)
    t = re.sub(r"@%s\s*" % re.escape(str(self_id)), "", t)
    return t.strip()


def _is_owner_command(text, is_owner):
    """这段话是不是主人在下指令（不是普通聊天）。"""
    if not is_owner:
        return False
    t = str(text or "").strip()
    if not t:
        return False
    # 简单判据：以指令动词开头
    指令词 = ("帮我", "给我", "去", "打开", "关闭", "查", "搜", "发", "删", "改",
              "记住", "忘", "教", "跑", "执行", "重启", "停止", "安装", "卸载")
    return any(t.startswith(w) for w in 指令词)


def _typing(mtype, target_id, is_typing):
    """发/收「正在输入」指示。"""
    try:
        from 核心.框架.运行状态 import log
        if is_typing:
            log("[输入] %s:%s 正在输入" % (mtype, target_id))
    except Exception:
        pass


_key_locks = {}
_key_locks_lock = threading.Lock()

def _key_lock(key):
    """按 key 返回一把锁（同一 key 同一把）。"""
    with _key_locks_lock:
        if key not in _key_locks:
            _key_locks[key] = threading.Lock()
        return _key_locks[key]


_LAST_MEDIA = {}

def _media_arrive(pre_key, uid, images):
    """媒体到达：记下来，等回话时补上。"""
    k = "%s|%s" % (pre_key, uid)
    _LAST_MEDIA[k] = {"images": list(images or []), "ts": time.time()}


def _media_fill(pre_key, paths=None, ocr=None):
    """补上媒体信息（OCR 文字、路径）。"""
    for k, v in _LAST_MEDIA.items():
        if k.startswith(str(pre_key)):
            if paths:
                v["paths"] = list(paths)
            if ocr:
                v["ocr"] = str(ocr)


def _real_words(text):
    """剥掉贴纸/表情/图片标记后剩下的真字。"""
    import re
    t = str(text or "")
    t = re.sub(r"\[CQ:[^\]]*\]", "", t)       # CQ 码
    t = re.sub(r"[\[［][^\]］]{0,20}[\]］]", "", t)  # 贴纸标记
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _ocr_images(images):
    """对图片做 OCR，返回拼起来的文字。"""
    out = []
    for img in (images or []):
        try:
            from 核心.框架.能力 import 取能力
            f = 取能力("视觉.ocr")
            if f:
                out.append(str(f(img) or ""))
        except Exception:
            pass
    return "\n".join(x for x in out if x.strip())


def human_pause(reply, incoming=""):
    """让主进程睡：秒数问宿主（情绪.reply_delay），睡在主进程做。

    以前睡在情绪引擎宿主里——任务83 进程隔离后，一睡超过 30s 就撞主进程 RPC 超时，
    整条回复被当「宿主超时」丢掉（12-16 14:08/14:11 两次抖音私聊）。
    """
    f = _取能力("情绪.reply_delay")
    if not f:
        return None
    try:
        sec = float(f(reply, incoming) or 0.0)
    except Exception:                             # noqa: BLE001
        return None
    if sec > 0:
        time.sleep(sec)
    return sec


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


def add_lesson(text, limit=0, kind="lesson", source=""):
    f = _lc("学习.add_lesson")
    return f(text, limit=limit, kind=kind, source=source) if f else None


def drop_lesson(idx, kind="lesson"):
    f = _lc("学习.drop_lesson")
    return f(idx, kind=kind) if f else None


def learning_prompt(scope=""):
    f = _lc("学习.learning_prompt")
    return f(scope=scope) if f else ""


def load_lessons(kind="lesson"):
    f = _lc("学习.load_lessons")
    return f(kind=kind) if f else []


def load_lesson_rows(kind="lesson"):
    f = _lc("学习.load_lesson_rows")
    return f(kind=kind) if f else []


def record_expectation(text, extra=None):
    f = _lc("学习.record_expectation")
    return f(text, extra=extra) if f else None


def record_sample(kind, text, extra=None):
    f = _lc("学习.record")
    return f(kind, text, extra=extra) if f else None
from 核心.框架.配置加载 import (group_allowed, is_admin, 
                           private_allowed)

from 核心.框架.运行状态 import look_text as _look_text
from 核心.框架.运行状态 import (_data_path, AUTO_MEM_COUNT, 
                           private_guard,
                           radar_text, self_action_text, clock_note, rules_prompt,
                           self_panel_for,
                           send_epoch, touch_group, touch_private, dm as dm_state,
                           BOT_START, CFG, GROUP_RECENT, 
    HELP_STATE, LAST_GROUP_REPLY, LAST_GROUP_SPEAKER, LAST_REPLY_TARGET, 
    SEARCH_GATE, SHELL_PENDING, SKIP_STAT, STATS, 
    STATS_LOCK, USER_LINES, 跨渠道_LINES, _YAML, bump_stats, get_history, is_reply_to_me, looks_reply_to_me, 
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


_GLOBAL = {}          # 全局状态（last_group_gid 等）


def _ctx_text(gid):
    """群近况上下文文本。"""
    try:
        from 核心.框架.运行状态 import group_ctx_text
        return group_ctx_text(gid)
    except Exception:
        return ""


def _条字数(m):
    """一条消息占多少字（图片按 url/base64 实算，跟 记忆学习._len_of 同口径）。"""
    content = (m or {}).get("content")
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        n = 0
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                n += len(str(part.get("text") or ""))
            else:
                n += len(str(((part.get("image_url") or {}).get("url")) or ""))
        return n
    return len(str(content or ""))



def 截历史上限(hist, cap=None):
    """把会话历史按字数上限从最老的开始丢，只留最近这一截。

    以前历史只有「记忆.enforce_cap」那一刀，线是窗口 × 0.8 = 21.7 万字：
    主群 922305427 涨到 1207 条 / 3.8 万字也不触发（那线是防爆上下文的，
    不是防贵的）。可每轮都要把这一截整包重发，包越大越容易被上游整包风控。

    - 上限取 `context_history_chars`（0/留空 = 不限，等于老行为）；
    - **不切断一次问答**：落刀处若是 assistant，连它前面那条 user 一起丢，
      不然历史会从「她回的话」开头，模型看着像在自言自语；
    - 同一段历史一分钟只记一次日志，免得每轮刷屏。
    """
    hist = list(hist or [])
    if not cap:
        return hist
    try:
        cap = int(cap)
    except (TypeError, ValueError):
        return hist
    if cap <= 0:
        return hist
    total = sum(_条字数(m) for m in hist)
    if total <= cap:
        return hist
    used, cut = 0, len(hist)
    for i in range(len(hist) - 1, -1, -1):
        used += _条字数(hist[i])
        if used > cap:
            cut = i + 1
            break
        cut = i
    if 0 < cut < len(hist) and str(hist[cut].get("role") or "") == "assistant":
        cut += 1
    # 最少留最后一条：它常常就是她刚说的话，丢了会像自言自语
    cut = max(0, min(cut, len(hist) - 1))
    if cut > 0:
        # 这句打在主进程的 bot.log 里（不 print 到 stdout：那是虚拟终端，
        # 每次主回复刷一行，`/tmp/qqX.log` 会被它吃掉）
        try:
            from 核心.框架.运行状态 import log as _log
            _log("[上下文] 历史太长（%d 条 / %d 字，上限 %d），只留最近 %d 条"
                 % (len(hist), total, cap, len(hist) - cut))
        except Exception:                 # noqa: BLE001
            pass
    return hist[cut:]


def collect_sticker_urls(message):
    """收表情包 URL。"""
    try:
        from 通道.消息通道 import collect_stickers
        return collect_stickers(message)
    except Exception:
        return []


def __getattr__(名):
    """模块级 __getattr__（PEP 562）：记忆数据结构走能力表，其余去源模块找。"""
    if 名 in 记忆数据结构默认:
        return _lc("记忆." + 名, 记忆数据结构默认[名])
    # 去源模块找（对话流程.py 通过 脑.xxx 动态取的名字都在这几个模块里）
    for 模块路径 in ("通道.消息通道", "核心.框架.运行状态", "核心.框架.指令解析",
                     "核心.框架.媒体处理", "核心.框架.配置加载", "系统.桌面能力",
                     "核心.框架.消息上下文", "核心.框架.管线入口"):
        try:
            import importlib
            m = importlib.import_module(模块路径)
            if hasattr(m, 名):
                val = getattr(m, 名)
                globals()[名] = val      # 缓存到模块全局，下次直接命中
                return val
        except Exception:
            continue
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
from 核心.框架.指令解析 import (gui_action, run_shell, shell_needs_confirm, 
                          take_screenshot, )
# 规矩分两层：通用禁令（在哪都成立，放"外面"一份，永远注入）
# 与场合分寸（群/私聊各自的口径）。场合性的「这种场面该不该接」不进这里，
# 那是经验层的事（数据/学习经验.yaml 的 lessons），她能自己改。
GENERAL_RULE_KEYS = ("never_ai", "say_human", "say_time", "modern_words",
                     "privacy", "low_chat", "task_words", "login_windows",
                     "desktop_exclude")
GROUP_RULE_KEYS = ("unknown_slang", "group_tone")

from 系统.桌面能力 import open_local_app_ex
# 表情库（collect/maybe_send_sticker）已并入网络梗库本体。网络梗库顶部又 `from 对话大脑
# import llm_quick/llm_chat`，这里若顶部 import 梗库即成环。故做惰性代理：真正调用时才取，
# 破循环依赖，对外接口（collect_stickers/maybe_send_sticker）保持不变。
# 注意：这俩是梗库的「收藏表情」，与下面从 消息通道 import 的 collect_sticker_urls（收集
# 表情 URL）是两回事，别混。
def collect_stickers(*a, **k):
    from 核心.框架.扩展接口 import 模块 as _扩展模块_308
    _m = _扩展模块_308('网络梗库')
    return _m.collect(*a, **k)

def maybe_send_sticker(*a, **k):
    from 核心.框架.扩展接口 import 模块 as _扩展模块_312
    _m = _扩展模块_312('网络梗库')
    return _m.maybe_send_sticker(*a, **k)
from 通道.消息通道 import (send_notice, LAST_IMAGES, 
                        collect_records, save_incoming_records,
                        collect_stickers as collect_sticker_urls,
                        delete_qzone, handle_poke, http_json,
    maybe_random_poke, mentioned_me, post_qzone, quoted_me,
    forward_text, save_incoming_files, save_incoming_images, save_incoming_videos,
    input_status, segments_text, send_image,
    send_text,
    set_signature, trim_human,
    )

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


def llm_balance():
    """查账户余额。接口地址可配（`模型.balance_url`），没配就按 base_url 推。"""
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

# 接口把「风控/拒答」当正文回给你，或者它自己的报错句子被当成回复 —— 都不是她的话。
# 2026-12-16 17:40 群里就冒出过一条 "The request was rejected because it was considered
# high risk"（中转站风控原文，当正文发进了群）。这类文本在出口挡死，不许当聊天内容发。
_拒答_RE = re.compile(
    r"(?i)(the request was rejected|considered high risk|content[_ ]?filter|"
    r"violat\w* .{0,20}polic|"
    r"i(?:'| a)?m sorry,? (?:but )?i can(?:'|no)t (?:help|assist)|"
    # 中文拒答：2026-12-18 09:29 群 7686575991614964273 里她发出过
    # 「抱歉，系统检测到您当前输入的信息存在敏感内容，我无法响应您的请求，请检查后重新输入。」
    # —— 以前只认英文风控句，这条被当成她的话发进群。
    r"系统检测到.{0,12}(敏感|违规|不当)内容|无法响应您的请求|请检查后重新输入|"
    r"模型接口报错|还没配置模型接口|暂时没问到模型接口|模型接口账户余额不足)")


def 是系统报错(文本):
    """这句是不是「不是她说的话」（接口风控原文 / 接口报错占位句）。"""
    t = str(文本 or "").strip()
    if not t or len(t) > 300:
        return False
    return bool(_拒答_RE.search(t))


def _报错是余额不足(body):
    """接口报错体是不是「账户余额不足」。

    2026-12-20 实测折光网关把余额不足回成 HTTP **403** + JSON 体
    `{"code":"INSUFFICIENT_BALANCE","message":"Insufficient account balance"}`，
    不是标准 402，也不是 401 之类。只按状态码判会落到「模型接口报错 403」，
    把真正原因藏掉；这里按回包 body 认出来。
    """
    b = str(body or "").lower()
    return ("insufficient_balance" in b
            or ("insufficient" in b and "balance" in b)
            or "余额不足" in b)


def llm_chat(messages, max_tokens=None):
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
        _记用量(data, "chat")
        return data["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        log("模型 HTTP %s: %s" % (e.code, detail))
        if e.code == 401:
            return "（模型接口的 Key 无效：看 密钥配置.yaml 的 brain_key）"
        if e.code == 402 or _报错是余额不足(detail):
            return "（模型接口账户余额不足）"
        return "（模型接口报错 %s，看 bot.log）" % e.code
    except Exception as e:
        log("模型请求异常: %s" % e)
        return "（网络异常，暂时没问到模型接口，稍后再试）"

def _thinking_param(mode):
    """要不要关掉"思考"。

    推理模型（带思考的那类）在中转站上会把 max_tokens 全用在推理上，
    判定只要两个字的场景正文就是空的。支持 {"thinking":{"type":"disabled"}}。
    """
    mode = str(mode or "auto").strip().lower()
    if mode == "disabled":
        return {"type": "disabled"}
    if mode == "enabled":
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


def llm_quick(prompt, max_tokens=8, temperature=0.2):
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
    # 502/503/504/断连是中转站抖一下，过几秒就活 —— 主回复路径 _调模型带重试 早就在退避重试，
    # 这条判断路径以前一次失败就返回空（读空气拿到空 → 兜底「不接」），等于她一抖就装死。
    # 2026-12-05 用户：「我发消息都不回复」——81 次 llm_quick 失败里大半是 502。
    # 退避 2s / 5s 两次，短判定不能像正文那样等 5/15/30 秒。
    # eof/ssl 断连（UNEXPECTED_EOF_WHILE_READING）也是抖一下，得进重试表 ——
    # 2026-12-05 日志里 deepseek_quick 就这么一次没接话。
    _可重试 = ("timed out", "timeout", "temporarily", "connection reset",
               "connection aborted", "remote end closed", "502", "503", "504",
               "eof", "ssl", "handshake")
    last = ""
    for _i in range(3):
        try:
            data = http_json(url, payload, key,
                             timeout=float(cfg_get("框架.超时.接口长请求")))
            _记用量(data, "快")     # 短判定的缓存也要看得见，不然面板一堆 0% 查不到出处
            return (data["choices"][0]["message"].get("content") or "").strip()
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8", "replace")
            except Exception:                 # noqa: BLE001
                detail = ""
            if e.code == 402 or _报错是余额不足(detail):
                last = "HTTP %s 账户余额不足：%s" % (e.code, detail[:160])
            else:
                last = str(e)
                if detail.strip():
                    # 502 的 body 往往才是真原因（如 Upstream access forbidden），别只留 Bad Gateway
                    last = "%s：%s" % (last, detail.strip()[:160])
            if _i < 2 and any(k in last.lower() for k in _可重试):
                time.sleep((2, 5)[_i])
                continue
            break
        except Exception as e:
            last = str(e)
            if _i < 2 and any(k in last.lower() for k in _可重试):
                time.sleep((2, 5)[_i])
                continue
            break
    e = last
    if "429" in str(e):
        FAST_COOLDOWN["until"] = time.time() + FAST_COOLDOWN_SECONDS
        FAST_COOLDOWN["hits"] += 1
        if FAST_COOLDOWN["hits"] % 10 == 1:
            log("[限流] 中转站 429，短任务停 %d 秒（累计 %d 次）"
                % (FAST_COOLDOWN_SECONDS, FAST_COOLDOWN["hits"]))
    log("llm_quick 失败: %s" % e)
    return ""

def maybe_auto_memory(key, uid, hist):
    """每聊 N 轮，让模型提炼一句人话存进记忆卡片。"""
    cfg = cfg_get("记忆学习.auto_memory")
    if not cfg["enable"]:
        return
    if cfg["private_only"] and not str(key).startswith("private:"):
        return
    # 「预设」档：按 every_turns 的节拍记（每 N 轮一次）。
    # 「模型判断」档：每轮都问模型「这几轮里有没有值得记的」（模型自己判）。
    from 核心.框架.运行状态 import 插件模式
    if 插件模式("记忆学习") == "预设":
        every = max(3, int(cfg["every_turns"] or 10))
        n = AUTO_MEM_COUNT.get(key, 0) + 1
        AUTO_MEM_COUNT[key] = n
        if n % every:
            return
    threading.Thread(target=_summarize_memory, args=(uid, list(hist)), daemon=True).start()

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
_FILE_WORDS = ("文件", "文档库", "txt", "全文", "里面", "内容", "读", "看", "翻译",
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


class _StaleLock:
    """带过期的会话锁：持锁线程卡死（LLM 挂/网络断）时自动放开，不让一条消息锁死整个会话。

    普通 threading.Lock 没有超时释放 —— 拿了锁的线程一卡，后面全排队 3 分钟放弃。
    这里记认领时间，acquire 发现锁被攥了超 _STALE 秒就强放（偷锁），保证会话不死。
    """
    _STALE = 300.0   # 5 分钟没放锁 = 拿锁那条已经死了

    def __init__(self):
        self._lock = threading.Lock()
        self._ts = 0.0

    def acquire(self, timeout=None):
        ok = self._lock.acquire(timeout=timeout) if timeout is not None \
            else self._lock.acquire()
        if ok:
            self._ts = time.time()
            return True
        # 没拿到：看看是不是被死线程攥着
        if self._ts and time.time() - self._ts > self._STALE:
            try:
                self._lock.release()        # 偷锁：老持有者已经死了
            except RuntimeError:
                pass
            self._ts = time.time()
            return self._lock.acquire(timeout=0.1)
        return False

    def release(self):
        try:
            self._lock.release()
            self._ts = 0.0
        except RuntimeError:
            pass

    def locked(self):
        return self._lock.locked()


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
    stamp = time.strftime(TS_FMT)
    try:
        _life = _取能力("生活.life_block")
        mine = (_life() or "").strip() if _life else ""
    except Exception:                          # noqa: BLE001
        mine = ""
    prompt = (
        "你是「%s」，灰之魔女。今天要过完了，给**未来的自己**写一篇日记。\n"
        "要求：第一人称，写你自己今天怎么过的——去了哪、做了什么、碰上什么事、"
        "心里怎么想、有什么没办完的。日记是写给自己看的，不是给谁看的汇报。\n"
        "不要写 QQ 号或手机号。\n\n"
        "【输出格式】直接给一段带 # 注释的 YAML，不要代码块围栏、不要多余解释：\n"
        "# %s · 心情：<用一个词概括>\n"
        "date: \"%s\"\n"
        "text: |-\n"
        "  <正文>\n\n"
        "你今天自己的日子：\n%s\n\n你上次的日记（可以接着写，别重复）：\n%s"
        % (persona_name(), stamp, stamp, mine or "（没什么特别的，就是过了平常的一天）",
           old or "（还没有）")
    )
    # 日记写多长是她自己的事，不设字数；这里只是接口的令牌上限
    raw = (llm_quick(prompt, max_tokens=3000, temperature=0.8) or "").strip()
    try:                      # AI 直接给的带注释 YAML：必须是带 text 的对象
        doc = _YAML.load(raw)
    except Exception:
        doc = None
    if not (isinstance(doc, dict) and str(doc.get("text") or "").strip()):
        log("[日记] 模型给的不是带 text 的 YAML，跳过")
        return
    text = str(doc["text"]).strip()
    page = raw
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
        "description": "查这台电脑现在的桌面状态：主题/深色、壁纸、字体字号、音量静音、亮度、内存占用、电池供电。问「我电脑怎么样/音量多少/内存多少」就用它。",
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
            "video_id": {"type": "string", "description": "作品 id（必填，从用户消息提取视频链接/ID）"},
            "count": {"type": "integer", "description": "抽几帧，2~8，默认 4"}},
            "required": ["video_id"]}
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
        msg = llm_raw(messages, tools=tools)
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
    msg = llm_raw(messages, tools=None)
    return (msg.get("content") or "").strip() or "……"

def apps_prompt():
    """本机能开的软件清单 —— 归 网络梗库 插件（2026-12-03 用户：「网络在用就放网络」）。

    以前框架自己存一份 软件清单.yaml（手抄的），现在清单由 网络梗库 自动扫
    .desktop 生成（见 网络梗库.本机软件），这里只走能力表取文本。
    没装那个插件就不出这段，不该在框架里另存一份真相。
    """
    try:
        from 核心.框架.能力 import 取能力
        f = 取能力("冲浪.软件清单文本")
        return f() if f else ""
    except Exception:                             # noqa: BLE001
        return ""

# 中转站时不时抽一下（502/503/504/超时）：一次失败就沉默，等于她一抖就装死。
# 这三种是「服务临时不可用」，过几秒就活；429/400 这种重试也没用，不重试。
# eof/ssl/handshake 是 TLS 层抖（UNEXPECTED_EOF / handshake timeout），同样要退避重试。
_可重试码 = (502, 503, 504)
_可重试异常 = ("timed out", "timeout", "temporarily", "connection reset",
              "connection aborted", "remote end closed",
              "eof", "ssl", "handshake")


def _调模型带重试(url, payload, key, 尝试=4):
    """打接口，网络抽一下就退避重试。返回 data（成功）或 None（都失败）。

    退避 1s / 2s / 4s —— 中转站上游抖一下通常几秒内恢复，等一下比放弃强。
    """
    import time as _t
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
                log("模型(tools) %s" % last)              # 不可重试的，直说
                raise
        except Exception as e:                            # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
            if not any(k in last.lower() for k in _可重试异常):
                log("模型(tools) 异常: %s" % last)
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


def _记用量(data, 标签="主"):
    """把 prompt_tokens / 缓存命中写进日志：核对前缀缓存有没有真的生效。"""
    try:
        u = (data or {}).get("usage") or {}
        p = int(u.get("prompt_tokens") or 0)
        if p <= 0:
            return
        det = u.get("prompt_tokens_details") or {}
        c = det.get("cached_tokens")
        if c is None:
            c = u.get("prompt_cache_hit_tokens")
        if c is None:
            c = u.get("cached_tokens")
        c = int(c or 0)
        log("[缓存] %s 输入 %d / 命中 %d（%.1f%%）" % (标签, p, c, c * 100.0 / p))
    except Exception:                             # noqa: BLE001
        pass


def llm_raw(messages, tools=None):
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
        _记用量(data)
        return data["choices"][0]["message"] if data else None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        log("模型(tools) HTTP %s: %s" % (e.code, body))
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
        log("模型(tools) 异常: %s" % e)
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
        msg = llm_raw(messages, tools=_tools_now())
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
                app, oerr, _launched = open_local_app_ex(args.get("query") or "")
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



def _summarize_memory(uid, hist):
    """总结记忆的后台线程。"""
    pass
