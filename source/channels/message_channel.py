"""QQ 通道层：OneBot HTTP 收发、消息解析、分条、表情/语音、HTTP 回调入口。"""

import base64
import collections
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.framework.caps import 取 as _平台能力取  # noqa: E402



from core.framework.runtime_state import (cfg_get, check_can_trigger, media_dir, set_active_lock, send_epoch,
                           note_bot_msg, CFG, GROUP_RECENT, POKE_LAST, RECV_STAT, SEEN, SEEN_LOCK, SELF_QQ, 
                           SELF_NICK, SEM, log, remember_sent, sent_by_me, TS_FMT, TS_FILE,
                           记心跳, 心跳们, 主号, 端点, 端点表, 端点当前, 设当前号, 当前号, 我的号,
                           设平台, 平台,
)
# 宿主回调：由启动入口在装配阶段注入，通道层不反向 import 框架或具体插件。
_入站处理 = None
_风控判定 = None
_拆条回调 = None
_模型判否 = None
_活动读取 = None
_情绪生成 = None
_上下文用量 = None
_插件命令处理 = None


def 设宿主回调(入站处理=None, 风控判定=None, 拆条=None, 模型判否=None,
               活动读取=None, 情绪生成=None, 上下文用量=None, 插件命令=None):
    """启动入口注入框架能力；只覆盖传进来的非 None 项。"""
    global _入站处理, _风控判定, _拆条回调, _模型判否
    global _活动读取, _情绪生成, _上下文用量, _插件命令处理
    if 入站处理 is not None:
        _入站处理 = 入站处理
    if 风控判定 is not None:
        _风控判定 = 风控判定
    if 拆条 is not None:
        _拆条回调 = 拆条
    if 模型判否 is not None:
        _模型判否 = 模型判否
    if 活动读取 is not None:
        _活动读取 = 活动读取
    if 情绪生成 is not None:
        _情绪生成 = 情绪生成
    if 上下文用量 is not None:
        _上下文用量 = 上下文用量
    if 插件命令 is not None:
        _插件命令处理 = 插件命令


def current_activity():
    """她当前在做什么（由启动入口注入生活现场的能力；没注入就当空闲）。"""
    if _活动读取 is None:
        return {}
    try:
        return _活动读取() or {}
    except Exception:                              # noqa: BLE001
        return {}


def _问模型(问题, tag=""):
    """模型判断是/否（由启动入口注入）；没注入按否处理，不假装会。"""
    if _模型判否 is None:
        return False
    try:
        return bool(_模型判否(问题, tag=tag))
    except Exception as e:                         # noqa: BLE001
        log("[模型判断] 调用失败（%s）: %s" % (tag, e))
        return False


def _生成情绪(提示, max_tokens=30):
    """向情绪引擎要一句反应（由启动入口注入）；没注入返回空串。"""
    if _情绪生成 is None:
        return ""
    try:
        return _情绪生成(提示, max_tokens=max_tokens) or ""
    except Exception as e:                         # noqa: BLE001
        log("[情绪] 生成失败: %s" % e)
        return ""


_T_API = float(cfg_get("框架.超时.接口请求"))

# 本机直连用的 opener（不经过任何代理）：协议端在自己机器上，走代理只会 502。
from core.framework.direct import 直连 as _直连  # noqa: E402


def 发送对象文(kind, target_id):
    """日志里的发送对象用中文：group→群「群名」(群号)、private→私聊 QQ号。"""
    if kind == "group":
        try:
            from core.framework.runtime_state import 群显示名
            return 群显示名(target_id)
        except Exception:                     # noqa: BLE001
            return "群 %s" % target_id
    if kind == "private":
        try:
            from core.framework.runtime_state import 会话显示名
            return 会话显示名("private:%s" % target_id)
        except Exception:                     # noqa: BLE001
            return "私聊 %s" % target_id
    return "%s %s" % (kind or "对象", target_id)


def 发送动作文(action):
    """日志里的接口动作说人话：send_group_msg→发群消息、send_private_msg→发私聊消息。"""
    return {"send_group_msg": "发群消息", "send_private_msg": "发私聊消息"}.get(
        str(action or ""), str(action or ""))


def _是回环(url):
    try:
        主机 = urllib.parse.urlparse(str(url)).hostname or ""
    except Exception:                             # noqa: BLE001
        return False
    return 主机 in ("127.0.0.1", "localhost", "::1", "0.0.0.0")


def http_json(url, payload=None, token=None, timeout=60):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer %s" % token
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if data is not None else "GET")
    # 回环地址（协议端口 3000/4000）绝不能被塞进系统代理：桌面上 http_proxy 常是
    # 梯子（127.0.0.1:12334），Python 又不认 no_proxy 里的 127.0.0.0/8 —— 结果
    # 连自己的协议端都走代理，代理回 502，一条消息也发不出去。
    if _是回环(url):
        with _直连.open(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
    else:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
    return json.loads(body) if body.strip() else {}

# 上次为私聊 1404 重拉好友列表的时间戳（秒）。60 秒内只拉一次：同一条分片发送/多个
# 坏目标同时打在 1404 上时，不能每片都去拉一遍好友列表。
_好友uid补时 = [0.0]


def 补好友uid(间隔=60.0):
    """QQ 私聊 1404 后拉一次 get_friend_list，让协议端补上 uin→uid 映射。

    协议端 `取uid` 先查内存再查运行目录里的 sqlite uid 表；表被清空（重启/重建
    运行目录）后私聊发不出去。好友列表回包自带 uid，协议端 `取好友列表` 会逐条
    `存uid`，所以拉成功就说明映射表补上了。返回这次是否真拉成（冷却中返回 False）。
    """
    现在 = time.time()
    if 现在 - _好友uid补时[0] < 间隔:
        return False
    _好友uid补时[0] = 现在
    回 = onebot_api("get_friend_list", timeout=15)
    成 = isinstance(回, dict) and 回.get("status") == "ok"
    if 成:
        log("[发送] 私聊缺 uid（1404），已重拉协议端好友列表补映射")
    else:
        log("[发送] 私聊缺 uid（1404），重拉好友列表失败: %s" % (回,))
    return 成

def onebot_api(action, timeout=None, **params):
    # 端点适配：标准动作照发，扩展动作按对面的支持情况映射或者直接降级。
    # 以后换一个端点只改 协议适配 里的表，这里不用动。
    原名 = action
    from channels.adapter import adapt as _adapt
    action, params = _adapt(action, params)
    # 名单里的「号@平台」混进 user_id/group_id 时出口剥成裸号（桥接端只认数字）
    from core.framework.config_load import 剥台 as _剥台
    for _k in ("user_id", "group_id"):
        if _k in params and params[_k] is not None:
            params[_k] = _剥台(params[_k])
    # 用哪个号发：这条线程正在替谁干活就用谁的地址（协议端投递进来时按 self_id 设好）。
    # 以前这里恒用 CFG["onebot_url"] —— 第二个号一接上，回复就会从小号的嘴里出来。
    条 = 端点当前()
    if not 条:
        log("调用 OneBot 接口 %s 没发：没有可用的端点（网络配置.yaml 的 端点 里查一下）"
            % action)
        return None
    url = 条["url"].rstrip("/") + "/" + action
    # 等多久：常规调用 30 秒够了，但**抖音那条私信要起无头浏览器点前端**，
    # 十几秒到三十几秒（长文案更久）。用 30 秒等它，机器人会在它真发出去之前就放手：
    # 2026-11-26 抖音发「菜单」就是这样丢的 —— 机器人 11:49:36 报 timed out，
    # 协议端 11:49:39 才把那条菜单发出去，而回执已经没人接了。
    时限 = float(timeout or _T_API)
    if not timeout and str(action).startswith("send"):
        try:
            from core.framework.caps import 取 as _平台取
            这家 = str(条.get("平台") or 平台() or "")
            下限 = float(_平台取(这家, "发送超时下限", 0) or 0)
            if 下限 > 0:
                时限 = max(时限, 下限)
        except Exception:                     # noqa: BLE001
            pass
    try:
        答 = http_json(url, params, 条["token"] or None,
                       timeout=时限)
    except Exception as e:
        log("调用 OneBot 接口 %s 失败: %s" % (action, e))
        return None
    # QQ 私聊 1404 = 协议端「不知道对方 uid」：uid 表在协议端运行目录的 sqlite 里，
    # 桥接端重启/清运行目录后整张表就空了（2026-12-18 03:27 目录重建，07:20–12:54
    # 连续 68 行 1404，她整个上午没法给主人发私聊）。好友列表回包带 uid，协议端
    # 收到 get_friend_list 会顺手落表 —— 这里拉一次补上再重发同一条，能自愈。
    from core.framework.caps import 取 as _平台取
    if (isinstance(答, dict) and 答.get("status") == "failed"
            and 答.get("retcode") == 1404
            and action == "send_private_msg"
            and params.get("user_id") and not params.get("group_id")
            and _平台取(str(条.get("平台") or ""), "好友列表补映射", False)):
        if 补好友uid():
            try:
                答 = http_json(url, params, 条["token"] or None, timeout=时限)
            except Exception as e:
                log("调用 OneBot 接口 %s 失败: %s" % (action, e))
                return None
    # 扩展动作答不上来 → 告诉适配层：这一端没有，之后别再试
    try:
        if isinstance(答, dict) and 答.get("status") not in ("ok", None) \
                and 答.get("retcode") not in (0, None):
            from channels.adapter import 判失败 as _判失败
            _判失败(原名, 答)
    except Exception:                       # noqa: BLE001
        pass
    return 答

CQ_AT_RE = re.compile(r"\[CQ:at,qq=([^,\]]+)[^\]]*\]")

CQ_REPLY_RE = re.compile(r"\[CQ:reply,id=([^,\]]+)[^\]]*\]")

IMG_CQ_RE = re.compile(r"\[CQ:image,[^\]]*?url=([^,\]]+)[^\]]*\]")


def 可发媒体(种类):
    """当前这条线要发的端点，能不能真发这种媒体？'image' / 'record'。

    问对面的 can_send_image / can_send_record（OneBot 标准能力口），按真实能力判。
    拿不到能力就返回 False，不猜平台。
    """
    动作 = "can_send_image" if 种类 == "image" else "can_send_record"
    回 = onebot_api(动作)
    if not isinstance(回, dict) or not isinstance(回.get("data"), dict):
        log("[媒体] 端点没回 %s 能力" % 动作)
        return False
    data = 回["data"]
    if "yes" not in data:
        log("[媒体] %s 回包缺 yes" % 动作)
        return False
    return bool(data.get("yes"))


def _平台端点(平台名):
    """按事件来源平台找端点（端点表里那块有「平台」字段）。找不到返回 None。"""
    try:
        名 = str(平台名 or "").strip()
        if not 名:
            return None
        from core.framework.runtime_state import 端点表 as _端点表
        for 条 in _端点表():
            if str(条.get("平台") or "") == 名:
                return 条
    except Exception:                     # noqa: BLE001
        pass
    return None


def 平台可发图(平台名):
    """插件宿主跨进程问「这个平台的端点能不能发图」。

    插件在宿主进程里调 设当前号/设平台 是走 RPC 落到主进程的**别的线程**上，
    线程局部带不过去 —— 这里按平台名直接钉住端点、在同一次调用里问完就复原。
    """
    from core.framework.runtime_state import 设当前号, 设平台
    条 = _平台端点(平台名)
    if not 条:
        return False
    旧号 = 设当前号(条["uin"])
    旧平 = 设平台(str(条.get("平台") or ""))
    try:
        return 可发媒体("image")
    finally:
        设平台(旧平)
        设当前号(旧号)


def 发图给平台(平台名, kind, target_id, b64):
    """按平台名钉住端点发一张 base64 图；发不了返回 False。

    同 平台可发图：插件宿主里必须把「认端点→问能力→发」放在同一次主进程调用里，
    否则问能力和真发可能落到不同线程的端点上（抖音会被降级成文字「[图片]」）。
    """
    from core.framework.runtime_state import 设当前号, 设平台
    条 = _平台端点(平台名)
    if not 条:
        log("[媒体] 找不到平台 %s 的端点，图不发" % (平台名 or "?"))
        return False
    旧号 = 设当前号(条["uin"])
    旧平 = 设平台(str(条.get("平台") or ""))
    try:
        if not 可发媒体("image"):
            return False
        action = "send_private_msg" if kind == "private" else "send_group_msg"
        key = "user_id" if kind == "private" else "group_id"
        resp = onebot_api(action, **{key: target_id, "message": [
            {"type": "image", "data": {"file": "base64://" + str(b64)}}]})
        return bool(resp) and resp.get("status") == "ok"
    finally:
        设平台(旧平)
        设当前号(旧号)


def segments_text(raw):
    """OneBot 的 array / CQ 字符串 → 纯文本。"""
    if isinstance(raw, list):
        parts = []
        for seg in raw:
            if not isinstance(seg, dict):
                continue
            stype = seg.get("type")
            data = seg.get("data") or {}
            if stype == "text":
                parts.append(str(data.get("text", "")))
            elif stype == "at":
                qq = str(data.get("qq", ""))
                parts.append("@%s " % qq if qq != "all" else "@全体成员 ")
            elif stype == "image":
                parts.append("[表情包]" if seg_is_sticker(seg) else "[图片]")
            elif stype in ("mface", "marketface"):
                parts.append("[表情包]")
            elif stype == "video":
                parts.append("[视频]")
            elif stype == "record":
                parts.append("[语音]")
            elif stype == "file":
                parts.append("[文件：%s]" % str(data.get("name") or data.get("file") or "未命名"))
            elif stype == "face":
                parts.append("")
        return "".join(parts).strip()
    text = str(raw or "")
    text = re.sub(r"\[CQ:image,[^\]]*\]", "[图片]", text)
    text = re.sub(r"\[CQ:video,[^\]]*\]", "[视频]", text)
    text = re.sub(r"\[CQ:record,[^\]]*\]", "[语音]", text)
    text = re.sub(r"\[CQ:face,[^\]]*\]", "", text)
    text = CQ_AT_RE.sub(lambda m: "@%s " % m.group(1), text)
    text = re.sub(r"\[CQ:reply,id=[^\]]*\]", "", text)
    return text.replace("&#91;", "[").replace("&#93;", "]").strip()

def collect_forwards(raw):
    """合并转发的聊天记录：拿 segment 里的 id，好去接口把内容取回来。"""
    ids = []
    if isinstance(raw, list):
        for seg in raw:
            if not isinstance(seg, dict) or seg.get("type") != "forward":
                continue
            fid = str((seg.get("data") or {}).get("id") or "")
            if fid:
                ids.append(fid)
    else:
        for fid in re.findall(r"\[CQ:forward,id=([^\]]+)\]", str(raw or "")):
            ids.append(fid)
    return ids


def forward_text(raw, limit_msgs=None, limit_chars=None):
    """合并转发 → 一段带发言人的纯文本（"张三：……" 一行一条）。

    取不到就返回空串。超过长度就截断，不把上下文撑爆。
    """
    ids = collect_forwards(raw)
    if not ids:
        return ""
    cap_msgs = int(limit_msgs or cfg_get("转发.max_messages"))
    cap_chars = int(limit_chars or cfg_get("转发.max_chars"))
    out = []
    for fid in ids[:2]:
        resp = onebot_api("get_forward_msg", id=fid)
        data = (resp or {}).get("data") or {}
        msgs = data.get("messages") if isinstance(data, dict) else None
        if not isinstance(msgs, list):
            continue
        for item in msgs:
            if not isinstance(item, dict):
                continue
            sender = item.get("sender") or {}
            who = str(sender.get("card") or sender.get("nickname") or "某人")
            body = segments_text(item.get("message") or item.get("content") or "")
            if not body:
                continue
            out.append("%s：%s" % (who, " ".join(body.split())))
            if len(out) >= cap_msgs:
                break
    if not out:
        return ""
    text = "\n".join(out)
    if len(text) > cap_chars:
        text = text[:cap_chars] + "…（后面还有）"
    return text


def mentioned_me(raw, self_id):
    if not self_id:
        return False
    if isinstance(raw, list):
        for seg in raw:
            if isinstance(seg, dict) and seg.get("type") == "at":
                if str((seg.get("data") or {}).get("qq")) == str(self_id):
                    return True
        return False
    return str(self_id) in CQ_AT_RE.findall(str(raw or ""))

def quoted_me(raw, self_id):
    if isinstance(raw, list):
        ids = [str((seg.get("data") or {}).get("id")) for seg in raw
               if isinstance(seg, dict) and seg.get("type") == "reply"]
    else:
        ids = CQ_REPLY_RE.findall(str(raw or ""))
    return any(sent_by_me(mid) for mid in ids if mid)

# 表情包在 OneBot 里也是 image 段，靠 sub_type/summary 区分（实测：
#   表情包 sub_type=1 summary=[动画表情]；普通图 sub_type=0 summary=[图片]）
# 不区分的话，表情包会被当成"发来的图"去描述、存进 Pictures，她还会说"你发的图…"
STICKER_HINTS = ("动画表情", "商城表情", "[表情]")


def seg_is_sticker(seg):
    """这一段是不是表情包。"""
    if not isinstance(seg, dict):
        return False
    stype = seg.get("type")
    data = seg.get("data") or {}
    if stype in ("mface", "marketface"):
        return True
    if stype != "image":
        return False
    try:
        if int(data.get("sub_type") or 0) == 1:
            return True
    except (TypeError, ValueError):
        pass
    summary = str(data.get("summary") or "")
    return any(w in summary for w in STICKER_HINTS)


def collect_stickers(message):
    """这条消息里的表情包 url。"""
    out = []
    limit = int(cfg_get("网络梗库.image.max_per_msg"))
    if isinstance(message, list):
        for seg in message:
            if seg_is_sticker(seg):
                data = seg.get("data") or {}
                url = (data.get("url") or data.get("file") or "")
                if url:
                    out.append(str(url))
    return out[:limit]


def _is_md5_name(name):
    """判断是不是 QQ 图片缓存的 md5 文件名（32 位 hex）。"""
    基 = os.path.splitext(os.path.basename(str(name or "")))[0].lower()
    return len(基) == 32 and all(c in "0123456789abcdef" for c in 基)


def collect_images(message):
    limit = int(cfg_get("网络梗库.image.max_per_msg"))
    urls = []
    if isinstance(message, list):
        for seg in message:
            if isinstance(seg, dict) and seg.get("type") == "image":
                if seg_is_sticker(seg):        # 表情包另走 collect_stickers
                    continue
                data = seg.get("data") or {}
                file_ = str(data.get("file") or "")
                url_ = str(data.get("url") or "")
                # CDN 直链能拼就用它，别再塞 MD5 兜底（两条都试会重复下 + 刷多余错误日志）
                # CDN 拼不出来才用 MD5 名去 get_image 查本机缓存
                if _is_md5_name(file_):
                    if url_:
                        urls.append(url_)
                    else:
                        urls.append(file_)
                elif url_ or file_:
                    urls.append(url_ or file_)
    elif isinstance(message, str):
        urls.extend(IMG_CQ_RE.findall(message))
        for m in re.findall(r"\[CQ:image,[^\]]*\]", message):
            mm = re.search(r"url=([^,\]]+)", m)
            ff = re.search(r"file=([^,\]]+)", m)
            # CDN 直链能拼就用它，MD5 文件名只在没 CDN 链接时兜底
            if mm:
                urls.append(mm.group(1))
            elif ff and _is_md5_name(ff.group(1)):
                urls.append(ff.group(1))
            elif ff and ff.group(1):
                urls.append(ff.group(1))
    out, seen = [], set()
    for u in urls:
        if u in seen:
            continue
        seen.add(u)
        out.append(u)
    return out[:limit]

def collect_videos(message):
    """从消息里取视频段（url 优先，其次是 file）。返回 [{"url":..., "file":...}]。"""
    items = []
    if isinstance(message, list):
        for seg in message:
            if not isinstance(seg, dict) or seg.get("type") != "video":
                continue
            data = seg.get("data") or {}
            url = str(data.get("url") or "").strip()
            file = str(data.get("file") or "").strip()
            if url or file:
                items.append({"url": url, "file": file})
    elif isinstance(message, str):
        for m in re.findall(r"\[CQ:video,[^\]]*\]", str(message)):
            mm = re.search(r"url=([^,\]]+)", m)
            ff = re.search(r"file=([^,\]]+)", m)
            url = mm.group(1) if mm else ""
            file = ff.group(1) if ff else ""
            if url or file:
                items.append({"url": url, "file": file})
    return items


def 补视频地址(名):
    """裸视频文件名 → QQ 本机缓存里的 file:// 路径。"""
    回 = onebot_api("get_video_file", timeout=8, file=str(名))
    数据 = 回.get("data") if isinstance(回, dict) else None
    if isinstance(回, dict) and 回.get("status") == "ok" and isinstance(数据, dict):
        址 = str(数据.get("url") or "")
        if not 址 and 数据.get("path"):
            址 = "file://" + str(数据["path"])
        return 址
    return ""


def _视频候选地址(item):
    """视频优先尝试 CDN，失败时回退裸文件名让协议端查本机缓存。"""
    url = str((item or {}).get("url") or "").strip()
    file = str((item or {}).get("file") or "").strip()
    out = []
    if url:
        out.append(url)
    if file and file not in out:
        out.append(file)
    return out


def save_incoming_videos(key, items):
    """把收到的视频存到 media/<QQ>/Videos，返回本地路径列表。"""
    out = []
    for i, item in enumerate(items or [], 1):
        raw = None
        real = ""
        for candidate in _视频候选地址(item):
            real = candidate
            if _是裸文件名(candidate):
                real = 补视频地址(candidate)
                if not real:
                    continue
            raw = _fetch_bytes(real, limit_mb=64)
            if raw:
                break
        if not raw:
            log("[媒体] 视频取不到：%s" % str(item or "")[:160])
            continue
        url_ext = _ext_of_url(real) or _ext_of_url(item.get("file") or "")
        ext = url_ext if url_ext in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv",
                                     ".m4v", ".gif") else (_ext_of(item.get("file") or "")
                                                          or ".mp4")
        stamp = time.strftime(TS_FILE)
        path = os.path.join(media_dir("videos"), "qq-%s_%d%s" % (stamp, i, ext))
        try:
            with open(path, "wb") as f:
                f.write(raw)
        except Exception as e:                        # noqa: BLE001
            log("[媒体] 写视频失败: %s" % e)
            continue
        out.append(path)
    if out:
        LAST_VIDEOS[str(key)] = out
        log("[媒体] 视频已存到 %s" % "、".join(out))
    return out


def collect_records(message):
    """从消息里取语音段（url 优先，其次 file）。返回 [{"url":..., "file":...}]。

    我们的协议端会把语音段的 url 写成 `file:///…/nt_data/Ptt/<月>/Ori/<md5>.amr`
    （QQ 收下就落盘，比要直链稳），所以大多数时候这里直接拿到本地路径。
    """
    items = []
    if isinstance(message, list):
        for seg in message:
            if not isinstance(seg, dict) or seg.get("type") != "record":
                continue
            data = seg.get("data") or {}
            url = str(data.get("url") or "").strip()
            file = str(data.get("file") or "").strip()
            if url or file:
                items.append({"url": url, "file": file})
    elif isinstance(message, str):
        for m in re.findall(r"\[CQ:record,[^\]]*\]", str(message)):
            mm = re.search(r"url=([^,\]]+)", m)
            ff = re.search(r"file=([^,\]]+)", m)
            url = mm.group(1) if mm else ""
            file = ff.group(1) if ff else ""
            if url or file:
                items.append({"url": url, "file": file})
    return items


def _是裸文件名(文):
    """不是可直取地址（http/https/file/base64/绝对路径）的，就是裸文件名。"""
    文 = str(文 or "")
    return bool(文) and not 文.startswith(("http://", "https://", "file://", "base64://", "/"))


def 补语音地址(名):
    """裸文件名（<md5>.amr）→ 向协议端要 QQ 本机缓存路径。

    QQ 客户端把语音写进本机缓存比消息事件晚约 1 秒（12-19 01:51:14 事件、
    01:51:15.07 才落盘；12-18 20:32 那次也晚 0.9 秒），收消息那刻协议端
    `_本机缓存地址` 查不到 → CQ 里只有裸文件名。事件当场拿不到，这里回头问
    协议端 get_record_file（它自己短轮询等落盘，最多约 3 秒）。
    """
    回 = onebot_api("get_record_file", timeout=8, file=str(名))
    数据 = 回.get("data") if isinstance(回, dict) else None
    if isinstance(回, dict) and 回.get("status") == "ok" and isinstance(数据, dict):
        址 = str(数据.get("url") or "")
        if not 址 and 数据.get("path"):
            址 = "file://" + str(数据["path"])
        return 址
    return ""


def save_incoming_records(key, items):
    """语音落盘，返回本地路径列表。

    - `url=file://…` → QQ 已经存在本地了，直接用，不复制（省事又不占空间）
    - http 直链 → 下下来存到 media/<QQ>/Voices
    - 裸文件名（<md5>.amr）→ 向协议端 get_record_file 要本机缓存路径（等落盘），
      真取不到只打一行「语音取不到」，不再刷「取媒体失败」
    """
    out = []
    for i, item in enumerate(items or [], 1):
        real = str(item.get("url") or item.get("file") or "")
        if _是裸文件名(real):
            址 = 补语音地址(real)
            if not 址:
                log("[媒体] 语音取不到：%s（本机缓存里也没有）" % real)
                continue
            real = 址
        if real.startswith("file://"):
            local = real[7:]
            if os.path.exists(local):
                out.append(local)
                continue
        raw = _fetch_bytes(real, limit_mb=16)
        if not raw:
            log("[媒体] 语音取不到：%s" % str(real))
            continue
        ext = _ext_of(item.get("file") or real) or ".amr"
        if ext.lower() not in (".amr", ".silk", ".slk"):
            ext = ".amr"
        stamp = time.strftime(TS_FILE)
        path = os.path.join(media_dir("records"), "qq-%s_%d%s" % (stamp, i, ext))
        try:
            with open(path, "wb") as f:
                f.write(raw)
        except Exception as e:                        # noqa: BLE001
            log("[媒体] 写语音失败: %s" % e)
            continue
        out.append(path)
    if out:
        log("[媒体] 语音已就位：%s" % "、".join(out))
    return out


LAST_IMAGES = {}
LAST_VIDEOS = {}

def _fetch_bytes(url, limit_mb=8):
    """取地址字节。只接受 http(s) / file:// / 绝对路径 / base64://，裸文件名不猜。"""
    文 = str(url or "")
    if not 文:
        return None
    try:
        if 文.startswith("base64://"):
            return base64.b64decode(文[len("base64://"):])
        if 文.startswith("file://") or 文.startswith("/"):
            path = 文[7:] if 文.startswith("file://") else 文
            with open(path, "rb") as f:
                return f.read(int(limit_mb * 1024 * 1024) + 1)
        if not 文.startswith(("http://", "https://")):
            log("取媒体失败(%s): 不是有效地址" % 文[:80])
            return None
        req = urllib.request.Request(文, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read(int(limit_mb * 1024 * 1024) + 1)
    except Exception as e:
        log("取媒体失败(%s): %s" % (文, e))
    return None

def _ext_of(raw):
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"

def _ext_of_url(url):
    """从网址路径里取扩展名（去掉查询串）。"""
    try:
        path = urllib.parse.urlparse(str(url)).path
    except Exception:
        return ""
    ext = os.path.splitext(path)[1].lower()
    return ext if 1 < len(ext) <= 6 else ""


INCOMING_DIR = os.path.join(tempfile.gettempdir(), "qqbot-incoming")
_MEDIA_INDEX = {"map": {}, "built": False}


def _sweep_incoming():
    """临时目录里的旧图顺手清掉（一天以前）。"""
    try:
        cut = time.time() - 86400
        for name in os.listdir(INCOMING_DIR):
            path = os.path.join(INCOMING_DIR, name)
            if os.path.isfile(path) and os.path.getmtime(path) < cut:
                os.remove(path)
    except Exception:                             # noqa: BLE001
        pass


def collect_files(message):
    """收消息里的文件段：[(文件名, 下载地址)]。"""
    out = []
    if isinstance(message, list):
        for seg in message:
            if not isinstance(seg, dict) or seg.get("type") != "file":
                continue
            data = seg.get("data") or {}
            name = str(data.get("name") or data.get("file") or "").strip()
            url = str(data.get("url") or data.get("file") or "").strip()
            if name or url:
                out.append((name or "未命名", url))
    return out


def save_incoming_files(key, files):
    """把收到的群文件存进 媒体/<QQ>/Documents，返回本地路径（她要用 read_document 读）。"""
    out = []
    for name, url in (files or []):
        if not url:
            continue
        raw = _fetch_bytes(url)
        if not raw:
            log("[媒体] 文件没下下来：%s" % name)
            continue
        safe = re.sub(r'[\\/:*?"<>|]', "_", str(name)) or "file"
        stamp = time.strftime(TS_FILE)
        path = os.path.join(media_dir("docs"), "qq-%s-%s" % (stamp, safe))
        try:
            with open(path, "wb") as f:
                f.write(raw)
        except Exception as e:                    # noqa: BLE001
            log("写文件失败: %s" % e)
            continue
        out.append(path)
    if out:
        log("[媒体] 收到文件 %d 个：%s" % (
            len(out), "、".join(os.path.basename(x) for x in out)))
    return out


def image_real_url(addr):
    """图片地址 → 能直接取的地址（http/file/绝对路径/base64），失败返回空串。

    协议端 get_image 会去 QQ 本机缓存里按 md5 找原图，回的是
    {file: 名, path: 真实路径, url: file://真实路径}。
    只接受完整地址或 md5 文件名；解析不出路径就报错返回空串，不把原名丢给下载器兜底。
    """
    文 = str(addr or "")
    if not 文:
        return ""
    if 文.startswith(("http://", "https://", "base64://", "file://", "/")):
        return 文
    名 = os.path.splitext(os.path.basename(文))[0].lower()
    if len(名) != 32 or any(c not in "0123456789abcdef" for c in 名):
        log("取图片失败(%s): 不是有效地址" % 文[:80])
        return ""
    try:
        info = onebot_api("get_image", file=文)
    except Exception as e:                        # noqa: BLE001
        log("取图片失败(%s): %s" % (文, e))
        return ""
    if not info or info.get("status") != "ok":
        log("取图片失败(%s): %s" % (文, (info or {}).get("message") or "协议端没给路径"))
        return ""
    数据 = info.get("data") or {}
    return str(数据.get("url") or 数据.get("path") or "")


def save_incoming_images(key, urls):
    if not urls:
        return []
    out = []
    for i, url in enumerate(urls, 1):
        real = image_real_url(url)
        if not real:
            continue
        raw = _fetch_bytes(real)
        if not raw:
            continue
        url_ext = _ext_of_url(real) or _ext_of_url(url)
        ext = url_ext or _ext_of(raw)
        stamp = time.strftime(TS_FILE)
        # 收到的图只落临时目录：她要看的（OCR/描述）用完就算，
        # 真喜欢、要留的会自己收进 素材/表情包库，媒体库不再堆别人的图。
        try:
            os.makedirs(INCOMING_DIR, exist_ok=True)
        except Exception:                         # noqa: BLE001
            pass
        path = os.path.join(INCOMING_DIR, "qq-%s_%d%s" % (stamp, i, ext))
        try:
            with open(path, "wb") as f:
                f.write(raw)
        except Exception as e:
            log("写图片失败: %s" % e)
            continue
        out.append(path)
    if out:
        _sweep_incoming()
        LAST_IMAGES[str(key)] = out
        log("[媒体] 收到 %d 张图（临时目录，不进媒体库）" % len(out))
    return out

_ACT_PAREN = re.compile(r"[（(][^（）()：:]{1,16}[）)]")


def strip_actions(text):
    """剥掉句首/句尾的括号动作和星号动作：「（翻了个白眼）行行行」→「行行行」。"""
    t = (text or "").strip()
    while True:
        m = _ACT_PAREN.match(t)
        if not m:
            break
        t = t[m.end():].strip()
    while True:
        m = _ACT_PAREN.search(t)
        if not m or m.end() != len(t):
            break
        t = t[:m.start()].strip()
    t = re.sub(r"\*[^*\n]{1,12}\*", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    return t or (text or "").strip()


def tidy_text(text):
    """只做最小清理：去掉行尾空白和空行，再把括号动作剥掉。
    逗号/句号在 send_text 出口统一去掉（2026-12-30 用户要求），其余标点原样发。"""
    if not text:
        return text
    lines = [strip_actions(line).rstrip() for line in str(text).split("\n")]
    return "\n".join(line for line in lines if line).strip()


# 2026-12-30 用户：「不要出现逗号，句号」——针对句尾挂着悬空逗号/句号的毛病
# （「弯谁大本猪呢，」「最多是午饭吃多了点而已。」）。句中停顿的逗号要保留
# （「哦，C109啊，怪不得…」删了就黏成一团）。所以只清每条末尾的逗号/句号，
# 句中一律不动，小数点（3.14）与网址里的点也不受影响。
_句尾逗号句号_RE = re.compile(r"(?:[，,。]|(?<![0-9])\.)+$")


def 去逗号句号(text):
    """去掉每条聊天文本末尾挂着的逗号/句号，句中停顿保留。"""
    if not text:
        return ""
    lines = [_句尾逗号句号_RE.sub("", line.rstrip()) for line in str(text).split("\n")]
    return "\n".join(line for line in lines if line).strip()


# 单条回复的句数上限与长度上限。
# 内容由模型生成，长度在出口统一收口，避免整段输出。
TRIM_MAX_SENTENCES = 3
TRIM_SENT_RE = re.compile(r"(?<=[。！？!?])")
TRIM_TAIL = "，,、；;：:— 　"
# 编号、项目符号、引用符、圈号：模型模仿提示词产生的列表格式，出站统一剥除。
BULLET_RE = re.compile(
    r"(?m)^\s*(?:[-*•·]\s*|\d+\s*[.、)]\s*|[①②③④⑤⑥⑦⑧⑨⑩]\s*|>\s*)")
# 模板占位符：如 [贴原文]、[你的文本]，属于格式残留，出站剔除
TEMPLATE_RE = re.compile(
    r"[\[［](?:贴|你的|待|此处|这里|以下)?(?:原文|文本|内容|论文|示例|链接|简历|段落)[^\]］]{0,6}[\]］]")


def clean_markup(text):
    """清除 markdown 残留。

    QQ 不支持 markdown，加粗、标题、引用符、代码符一律移除；
    仅剩符号的行整行丢弃。
    """
    out = str(text or "")
    # 她自己打的「@」：QQ 里那只是字符，@ 不到人；真叫人由代码的 at 段负责。
    # 留着就成了「@某人@某句话」两个 @ 连在一起。
    out = re.sub(r"(?m)^\s*@[\s\u3000]*", "", out)
    out = re.sub(r"(?<=\s)@[\s\u3000]+", "", out)
    out = re.sub(r"(?m)^\s*>\s?", "", out)              # 引用符 >
    out = out.replace("**", "").replace("＊", "")
    out = re.sub(r"(?m)^#{1,6}\s*", "", out)            # 小标题
    out = out.replace("`", "")
    # 模板占位符剔除，避免残留成正文
    out = TEMPLATE_RE.sub("", out)
    lines = []
    for line in out.split("\n"):
        # 仅含符号或空白的行整行丢弃
        if not re.search(r"[\w\u4e00-\u9fff]", line):
            continue
        lines.append(line.rstrip())
    return "\n".join(lines).strip()


def humanize(text):
    """把列表格式的回复转成连续叙述。

    逐行剥除编号与项目符号后接续成句子，条目不删除，仅改变呈现形式。
    """
    lines = []
    for line in str(text or "").split("\n"):
        line = BULLET_RE.sub("", line).strip()
        if not line or not re.search(r"[\w\u4e00-\u9fff]", line):
            continue
        lines.append(line.rstrip("。；;，,、 "))
    if not lines:
        return ""
    out = lines[0]
    for line in lines[1:]:
        # 上一行以冒号或逗号收尾时直接接续，不补句号
        out += ("" if out.endswith(("：", ":", "，", ",", "、")) else "。") + line
    if not out.endswith(("。", "！", "？", "…", "：", ":")):
        out += "。"
    return out


def 长度预算(incoming="", k=1.0):
    """这一轮该说多少：跟着他说的话走，再加一档抖动。

    以前是死数（三句 / 120 字），结果每条回复都差不多长，一眼模板。
    现在按他说了多长来定档，档内再随机：短的就「嗯」一声，长的、
    要他办事的才多说几句——说话的长度本来就该跟着对方走。
    """
    base = int(cfg_get("出话.hard_chars") or 120)
    n = len(re.sub(r"\s", "", str(incoming or "")))
    if n <= 4:
        chars, sents = base * 0.25, 1          # 「嗯」「好」「？」这种，一句打发
    elif n <= 12:
        chars, sents = base * 0.45, 2
    elif n <= 40:
        chars, sents = base * 0.75, 3
    else:
        chars, sents = base * 1.3, 4
    chars *= random.uniform(0.85, 1.35) * float(k or 1.0)
    sents = max(1, min(6, sents + random.choice((-1, 0, 0, 1))))
    return sents, max(24, int(chars))


def trim_human(text, budget=None):
    """把回复收敛到聊天长度：清除列表格式，超长按句末截断。

    保留前几句（默认 TRIM_MAX_SENTENCES 句、budget 给了就按 budget）、
    总长不超过 reply_hard_chars 字（同理由 budget 覆盖），
    超出部分按整句丢弃，不截断句中内容，不留无后续内容的引导句。
    输入已符合要求时原样返回，重复调用结果一致。
    """
    raw = str(text or "").strip()
    if not raw:
        return raw
    body = clean_markup(raw)
    if not body:
        return raw
    if budget:
        max_sent, hard = int(budget[0]), int(budget[1])
    else:
        max_sent, hard = TRIM_MAX_SENTENCES, int(cfg_get("出话.hard_chars") or 200)
    keep, total, cut_here = [], 0, False
    for block in re.split(r"\n+", body):
        block = block.strip()
        if not block:
            continue
        for sent in TRIM_SENT_RE.split(block):
            sent = sent.strip()
            # 只要标点的片段（单独的「。」「…」）不算一句话
            if not sent or not re.search(r"[\w\u4e00-\u9fff]", sent):
                continue
            if len(keep) >= max_sent:
                cut_here = True
                break
            if total + len(sent) > hard:
                room = hard - total
                if room >= 8:
                    # 在自然停顿点切，不在句中硬切——「反差感也拉满了，冷」这种半句就是
                    # 字符硬切的产物。找 room 以内最后一个停顿点（逗号/顿号/分号/冒号），
                    # 没有就整句丢弃，不留残句。
                    tail = sent[:room]
                    cut = max(tail.rfind(c) for c in "，,、；;：:")
                    if cut >= 1:
                        tail = tail[:cut + 1]
                    else:
                        tail = ""
                    tail = tail.rstrip(TRIM_TAIL).strip()
                    if tail:
                        keep.append(tail)
                cut_here = True
                break
            keep.append(sent)
            total += len(sent)
        if cut_here:
            break
    # 截断后若末句是引导语（以冒号或"如下"结尾），一并去掉，避免半句话
    while cut_here and keep and keep[-1].rstrip().endswith(("：", ":", "如下")):
        keep.pop()
    out = "\n".join(keep).strip()
    return out or body


# 出站要剥掉的占位符：这些是「别人发来的消息」在她上下文里的写法
# （[图片] / [表情包] / [视频] / [语音] / [文件：x] / [@] / [撤回了一条消息]），
# 不是她能说出口的话。19:22 那次她张嘴要画图，却只发了一个文字「[图片]」——
# 因为占位符在上下文里长得像图，她以为写上就是发图了。真发图只能调 draw_image。
PLACEHOLDER_RE = re.compile(
    r"\[(?:CQ:[^\]]*|图片(?:×\d+)?|表情包|视频|语音|文件[:：][^\]]*|@[^\]]*|撤回了一条消息)\]")


def strip_placeholders(text):
    """把占位符从她要发的话里剔掉，返回 (干净的话, 剔掉了哪些)。"""
    found = PLACEHOLDER_RE.findall(str(text or ""))
    clean = PLACEHOLDER_RE.sub("", str(text or ""))
    return clean, found


def 去旁白分片(items, check=True):
    """拆条后逐片再判一次沉默旁白/接口风控原文，丢掉不是她说的话的分片。

    13:06 群里那条「版本太老被嫌弃了呗 / 让那人升级去 /（我这扫帚也天天嫌我
    版本旧，一样一样的）」：整条混着正常台词，生成侧与发送出口的整条判定都放行，
    拆成 3 片后第三片才是纯旁白，于是漏发进群。出口按片再挡一次即可根治，
    不影响前两句正常台词。check=False 用于系统回执（scrub=False），不检查。
    """
    if not check:
        return items
    out = []
    for it in items:
        _话 = str(it.get("text") or "").strip()
        if not _话:
            continue
        try:
            from core.framework.brain import 是内心旁白 as _片旁白
            if _片旁白(_话):
                log("[发送] 分片是沉默旁白不是台词，丢掉：%s" % _话[:80])
                continue
        except Exception as e:                # noqa: BLE001
            log("[发送] 分片旁白检查跳过: %s" % e)
        if _风控判定 is not None:
            try:
                if _风控判定(_话):
                    log("[发送] 分片是接口风控原文，丢掉：%s" % _话[:80])
                    continue
            except Exception as e:            # noqa: BLE001
                log("[发送] 分片风控检查跳过: %s" % e)
        out.append(it)
    return out


def _是结果码(resp, 码):
    """这条失败回执是不是 QQ 服务端业务码 <码>（SendMessageResponse #1）。

    协议端把服务端码挂在 data.result（任务136 才加上）；老版本协议端只有
    message 里那句「发送失败 result=120 」，所以两条路都认。
    """
    if not isinstance(resp, dict) or resp.get("status") == "ok":
        return False
    data = resp.get("data")
    if isinstance(data, dict) and data.get("result") is not None:
        try:
            return int(data.get("result")) == int(码)
        except (TypeError, ValueError):
            return False
    return ("发送失败 result=%s " % 码) in str(resp.get("message") or "")


def _want_quote(kind, reply_to):
    """要不要引用对方那条消息：群里引用能指明回谁；私聊默认不引用，免得每条都挂着。"""
    if not reply_to:
        return False
    if isinstance(reply_to, dict) and not (str(reply_to.get("seq") or "").strip()
                                          or str(reply_to.get("id") or "").strip()):
        return False
    return bool(cfg_get("出话.quote_%s" % kind))


def _引用段(reply_to):
    """引用段：reply_to 可以是消息 id 字符串，也可以是 {"id","seq","uid"} 字典。

    协议端 reply(Elem45) 的 #1 要**群序号 seq**（小号），message_id 只能进 PbReserve
    的 sourceMsgId —— 只给 id 时引用块会显示成「自己 · 1970/01/01 08:00」。
    """
    if isinstance(reply_to, dict):
        数 = {"id": str(reply_to.get("id") or "")}
        if reply_to.get("seq"):
            数["seq"] = str(reply_to["seq"])
        if reply_to.get("uid"):
            数["uid"] = str(reply_to["uid"])
        return {"type": "reply", "data": 数}
    return {"type": "reply", "data": {"id": str(reply_to or "")}}


def _成员名(gid, qq):
    """群 <gid> 里 QQ<qq> 的显示名（群名片优先）。取不到回 ""，调用方改走引用。"""
    try:
        from core.framework.runtime_state import GROUP_MEMBERS
        return str((GROUP_MEMBERS.get(str(gid)) or {}).get(str(qq)) or "").strip()
    except Exception:                        # noqa: BLE001
        return ""


# 群聊里「同一段对话只在第一句引用/@」：记每个群上次带引用发出消息的时间
GROUP_QUOTE_LAST = {}


def _quote_streak(kind, target_id):
    """这条还要不要再挂引用/@：刚在同一个群里引用过，就干净发。"""
    if kind != "group":
        return False
    streak = float(cfg_get("出话.quote_streak_seconds"))
    last = float(GROUP_QUOTE_LAST.get(str(target_id)) or 0)
    return bool(last) and (time.time() - last) < streak


def _mark_quote(kind, target_id):
    if kind == "group":
        GROUP_QUOTE_LAST[str(target_id)] = time.time()


# 她自己刚发出去的话：(去处类型, 去处, 文本, 号, 时间)。
# 为什么要有这个：协议端开不开 reportSelfMessage 是**它自己的配置**，各家还不一样
# （我们以前去读它那份 onebot_*.json，等于机器人得知道底下装的是谁）。现在不用知道了：
#   发送的时候自己记一份档（这是唯一确定的一手）；
#   端点要是也把她的话上报回来，同一句话、同一个去处、一分钟内，认出来就不再记第二遍。
_我发过 = collections.deque(maxlen=200)

_CQ_RE = re.compile(r"\[CQ:[^\]]*\]")


def _剥CQ(s):
    """归一成「只留字」：去 CQ 码、空白、标点 —— 比「是不是同一句话」时别被
    引用段、换行、逗号绊住（分片和整条常常只差标点）。"""
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", _CQ_RE.sub("", str(s or "")))


def 自己发过的(kind, chat, text):
    """这句话是不是刚由「发送」那一路记过档了（端点重复上报时用来去重）。

    **按号认**：两个号在同一个群里说同一句话，不能算「我已经记过了」。

    2026-12-18：还要认「**分片**」。`_archive_mine` 记的是整条（「哈？ 谁跟你说的…」），
    端点按气泡上报的是「哈？」「谁跟你说的…」两块 —— 以前逐字比对认不出来，
    一条回复就进档三次，派生出的历史是「她说同一句话说了三遍」，
    群近况里也全是这种复读，模型照着学，接话就前言不搭后语。
    现在：气泡是整条的一部分（去 CQ、去空白后包含）也算记过了。
    """
    文 = _剥CQ(text)
    if not 文:
        return False
    号 = 我的号()
    现在 = time.time()
    while _我发过 and 现在 - _我发过[0][4] > 120:
        _我发过.popleft()
    for 项 in _我发过:
        if 项[0] != kind or 项[1] != str(chat) or 项[3] != 号:
            continue
        if 文 == 项[2] or 文 in 项[2]:
            return True
    return False


def _archive_mine(kind, target_id, text):
    """她自己发出去的话留一份档（整条记一次，不按分片记）。

    这里**总是**记：发送是唯一确定的一手。端点要是也上报一遍，
    那边会拿 自己发过的() 认出来（同一句、同一去处、两分钟内），不记第二遍。
    """
    try:
        from core.framework.chat_archive import record as _record
        _record(kind, "我", str(text), me=True, chat=str(target_id),
                uid=str(target_id))
        _我发过.append((kind, str(target_id), _剥CQ(text), 我的号(), time.time()))
    except Exception:                             # noqa: BLE001
        pass


def send_notice(kind, target_id, text):
    """发一条「提示类」消息（指令回复、菜单、状态这类）。

    跟聊天回复不一样：
      - 整条发出去，不按换行拆（菜单十几行，拆开就成刷屏了）；
      - 不挂引用、不加表情包；
      - **不记进聊天记录、也不进对话上下文**——指令是操作，不是聊天。
    """
    action = "send_private_msg" if kind == "private" else "send_group_msg"
    key = "user_id" if kind == "private" else "group_id"
    body = str(text or "").strip()
    if not body:
        return False
    # 指令回复也要洗 QQ 号：记忆/日记/状态里都可能带号码
    try:
        from core.framework.runtime_state import scrub_qq as _scrub_qq
        body = _scrub_qq(body)
    except Exception:                    # noqa: BLE001
        pass
    resp = onebot_api(action, **{key: target_id,
                                 "message": [{"type": "text", "data": {"text": body}}]})
    if not (resp and resp.get("status") == "ok"):
        log("[发送] %s %s 非 ok: %s" % (发送动作文(action), target_id, resp))
        return False
    return True


def input_status(user_id, on):
    """给私聊对方亮一下「正在输入…」。

    NTQQ 的 SetInputStatus：event_type 0 = 开始输入，1 = 停止。
    群里没有这个状态（接口只收 user_id），所以只在私聊用。
    真人是先亮"正在输入"再出字的，她要是凭空弹出一整段，一眼就是机器。
    """
    try:
        from core.framework.config_load import 剥台 as _剥台
        return onebot_api("set_input_status", user_id=int(_剥台(user_id)),
                          event_type=0 if on else 1)
    except Exception as e:                        # noqa: BLE001
        log("[输入] 状态设置失败: %s" % e)
        return None


def send_text(kind, target_id, text, reply_to=None, at_qq=None, split=True,
              trim=False, force_ref=False, at_name=None, scrub=True):
    # trim 仅用于聊天回复：主对话、忙时与睡时代回、主动开口、分享文案。
    # 菜单、指令回执、命令输出、维护报告原样发送，不做长度处理。
    # 目标号可能是名单里的「号@平台」：出口统一剥成裸号，
    # 不剥的话桥接端 int('2135498758@qq') 当场炸（2026-12-01 名单改格式后冲浪分享全哑）。
    try:
        from core.framework.config_load import 剥台 as _剥台
        target_id = _剥台(target_id)
    except Exception:                    # noqa: BLE001
        pass
    if trim:
        text = trim_human(text)
    # 出口统一兜一次「不念 QQ 号」：以前只有正常回复那条路清洗过，
    # 忙时快捷回复、待回复补发这两条漏了——18:57 那条「100000001 华为上身？」
    # 就是忙时快捷回复照抄群友整活句漏出去的。
    # scrub=False 只给「给主人的系统回执」用（比如入群邀请要带发起人 QQ 号），
    # 聊天回复一律照旧抹号。
    if scrub:
        try:
            from core.framework.runtime_state import scrub_qq as _scrub_qq
            text = _scrub_qq(text)
        except Exception:                    # noqa: BLE001
            pass
    # 出口最后一道：接口风控原文 / 接口报错句不是她的话，宁可这条不发
    # （2026-12-16 17:40 群里冒出一条 "The request was rejected because it was considered high risk"）
    if _风控判定 is not None:
        try:
            if _风控判定(text):
                log("[发送] 这是接口风控/报错原文，不当她的话发：%s" % str(text)[:80])
                return False
        except Exception as e:            # noqa: BLE001
            log("[发送] 风控原文检查跳过: %s" % e)
    # 出口兜底：模型把「决定不回的理由」写成括号旁白（（没点我，刷过去就行。）不是台词，
    # 挡死，免得其它发声路径（忙时/待回复/主动开口等）漏出去还带着引用/@ 指到别人。
    try:
        from core.framework.brain import 是内心旁白 as _是内心旁白
        if _是内心旁白(text):
            log("[发送] 这是沉默旁白不是台词，不发：%s" % str(text)[:80])
            return False
    except Exception as e:                # noqa: BLE001
        log("[发送] 旁白检查跳过: %s" % e)
    action = "send_private_msg" if kind == "private" else "send_group_msg"
    key = "user_id" if kind == "private" else "group_id"
    all_ok = True
    if split:
        # 模型拆条：连「怎么断」和「隔多久」一起判（纯标点断句判不出「好家伙，」该不该连）。
        # 模型挂了就整条发，不会卡住不回。
        try:
            if _拆条回调 is not None:
                items = _拆条回调(text)
            else:
                items = [{"text": str(text).strip(), "gap": 0.0}]
        except Exception:                    # noqa: BLE001
            items = [{"text": str(text).strip(), "gap": 0.0}]
        # items: [{'text': 这条, 'gap': 到下一条隔几秒}]
    else:
        items = [{"text": str(text).strip(), "gap": 0.0}]
    items = [it for it in items if str(it.get("text", "")).strip()]
    # 占位符不是话：模型有时候把「[图片]/[表情包]/[视频]」当字写进正文发出来。
    # 以前只在「整条全是占位符」时才拦，正文里混一个就漏（17:11 群里那条「[图片]」
    # 就是这么发出去的，对方看到的是一条文字叫「[图片]」）。出口一律剥，剥空那条不发。
    _净 = []
    for it in items:
        _话, _占 = strip_placeholders(it.get("text"))
        if _占:
            log("[发送] 剥掉占位符：%s" % "、".join(_占))
        _话 = str(_话).strip()
        # 拆条偶尔把同一句吐两遍，相邻重复的直接丢（群里连发两条一样的话像抽风）
        if _话 and _净 and _话 == _净[-1]["text"]:
            log("[发送] 相邻重复分片抹掉：%s" % _话[:30])
            continue
        if _话:
            _净.append({"text": _话, "gap": float(it.get("gap", 0.0) or 0.0)})
    items = 去旁白分片(_净, check=scrub)
    chunks = [str(it["text"]).strip() for it in items]
    gaps = [float(it.get("gap", 0.0)) for it in items]
    if scrub:
        # 聊天文本出站去逗号/句号（放在拆条之后，不影响断句判断与风控/旁白判定）；
        # scrub=False 是给主人的系统回执，标点保持原样。
        _pairs = [(去逗号句号(c).strip(), g) for c, g in zip(chunks, gaps)]
        _pairs = [(c, g) for c, g in _pairs if c]
        chunks = [c for c, _ in _pairs]
        gaps = [g for _, g in _pairs]
    if not chunks:
        log("[发送] %s: 空消息，不发" % 发送对象文(kind, target_id))
        return False
    _分条开关 = _平台能力取(_平台现在(), "分条开关")
    if split and len(chunks) > 1 and callable(_分条开关) and not _分条开关():
        # 有的平台发一条要起一次无头浏览器点前端（实测一条 20~35 秒）：
        # 分四段发就是两分钟，对方那边看到的是一句话隔半分钟冒出来 —— 不像人，像卡了。
        # 这类平台在能力表里登记「分条开关」，默认开，嫌慢可关 —— 关了就一次发完。
        chunks = ["\n".join(c for c in chunks if str(c).strip())]
        gaps = [0.0]
        log("[发送] %s不分条（平台分条开关关着）：合成 1 条发" % (_平台现在() or "该平台"))
    epoch = send_epoch(target_id)          # 这一批分片属于哪一次对话
    if len(chunks) > 1:
        log("[发送] %s: %d 条 | %s" % (发送对象文(kind, target_id), len(chunks),
                                          " / ".join(chunks)))
    else:
        log("[发送] %s: %s" % (发送对象文(kind, target_id), str(chunks[0])))
    # 「她刚在这个群说过话」以前在**发之前**就记上了：08:57 那次两条全被
    # result=120 拒掉，20 秒后模型还被告知「刚说完一句」而不许插话——
    # 没发出去的话不该算说过。改成发成功再记（见循环里的 _spoke_ok）。
    _spoke_ok = False
    for index, chunk in enumerate(chunks):
        if send_epoch(target_id) != epoch:
            log("[打断] 对方又说话了，丢掉剩下 %d 条旧分片" % (len(chunks) - index))
            break
        message = chunk
        # 群聊里同一段对话只在第一句挂引用/@，后面干净发
        # force_ref：补回旧消息时必须挂上 @ 或引用，不然对方不知道在回哪句
        first_in_streak = index == 0 and (force_ref
                                          or not _quote_streak(kind, target_id))
        if first_in_streak and at_qq:
            # @ 得带上显示名：协议端不认「@1234567」这种，只会当普通文字发出去
            # （2026-12-16 群里就是这么把人家 QQ 号报出来的）。名字取不到就不 @，
            # 改走引用——引用同样能指明回的是谁。
            _名 = str(at_name or "").strip() or _成员名(target_id, at_qq)
            if _名:
                message = [{"type": "at", "data": {"qq": str(at_qq), "name": _名}},
                           {"type": "text", "data": {"text": chunk}}]
                _mark_quote(kind, target_id)
            elif _want_quote(kind, reply_to):
                message = [_引用段(reply_to),
                           {"type": "text", "data": {"text": chunk}}]
                _mark_quote(kind, target_id)
        elif first_in_streak and _want_quote(kind, reply_to):
            message = [_引用段(reply_to),
                       {"type": "text", "data": {"text": chunk}}]
            _mark_quote(kind, target_id)
        resp = onebot_api(action, **{key: target_id, "message": message})
        _有修饰 = (isinstance(message, list)
                   and any(x.get("type") in ("reply", "at") for x in message))
        if (not (resp and resp.get("status") == "ok")
                and _有修饰 and _是结果码(resp, 120)):
            # result=120：QQ 服务端拒收整条，errMsg 是空的，码义本机查不到。
            # 任务136 实测（测试群 7 组对比）：引用带/不带 uid、引用旧消息（跨群）、
            # 一次挂两段引用、at+引用，全部发送成功 → 120 与引用段构造和引用目标
            # 都无关，是服务端对该条的临时拒收（两次都发生在「刚说完一句」的瞬间）。
            # 处理：去掉引用/@ 重发同一句——文字是她的本意，宁可按纯文字发出去，
            # 也不要整条丢掉。只对 120 做，其它码（110 已被移出群、1404 缺 uid 等）
            # 重发也没意义，照旧失败。
            log("[发送] %s %s result=120，去掉引用/@ 重发一次" % (发送动作文(action), target_id))
            # 引用窗口也得跟着撤：这条最后是纯文字发出去的，不能算「刚引用过」，
            # 否则后面几句会以为红了引用窗口而一直不挂引用。
            if first_in_streak and kind == "group":
                GROUP_QUOTE_LAST.pop(str(target_id), None)
            resp = onebot_api(action, **{key: target_id,
                                         "message": [{"type": "text",
                                                      "data": {"text": chunk}}]})
        if not (resp and resp.get("status") == "ok"):
            log("[发送] %s %s 非 ok: %s" % (发送动作文(action), target_id, resp))
            all_ok = False
            if (kind == "private" and isinstance(resp, dict)
                    and resp.get("retcode") == 1404):
                # 重拉好友列表后还是缺 uid（多半不是好友）：后面分片也发不出去，
                # 别把同一句的每片都再打一遍 1404（以前 4 片 × 各 2 行日志）。
                log("[发送] 私聊 %s 仍不知道对方 uid，剩余 %d 片不发了"
                    % (target_id, len(chunks) - index - 1))
                break
        mid = ((resp or {}).get("data") or {}).get("message_id")
        if _平台能力取(_平台现在(), "校验回执ID", False) and (not mid or str(mid) == "0"):
            log("[发送] %s 回执 message_id 异常: %s" % (_平台现在() or "该平台", resp))
        if mid:
            remember_sent(mid)
        if (resp or {}).get("status") == "ok":
            _spoke_ok = True
        if index < len(chunks) - 1:
            # 间隔由模型拆条时一起定（gaps[index]），不在这儿再判一次
            wait = gaps[index] if index < len(gaps) else 0.0
            if wait > 0:
                time.sleep(wait)
    if _spoke_ok and kind != "private":
        try:
            from core.framework.runtime_state import note_group_spoke
            note_group_spoke(target_id)        # 记下"她刚在这个群说过话"（发成功才算）
        except Exception:                      # noqa: BLE001
            pass
    if all_ok and kind == "private":
        note_bot_msg("private:%s" % target_id, text)   # 记下她最后说的一句话
    if kind == "private":
        input_status(target_id, False)                # 话发出去了，「正在输入」就该灭
    if all_ok:
        _archive_mine(kind, target_id, text)          # 自己说的话也留档
    return all_ok

def _平台现在():
    """这条线程现在说哪家的话：先看线程标记，再看端点表里配的平台。

    抖音那边**只能发文字**（网页端连图片都发不了，协议端会把 image 段写成「[图片]」
    四个字真发出去），所以发图/发语音前要问一句这是哪家。
    """
    try:
        if 平台():
            return 平台()
    except Exception:                     # noqa: BLE001
        pass
    try:
        条 = 端点当前() or {}
        return str(条.get("平台") or "")
    except Exception:                     # noqa: BLE001
        return ""


def send_image(kind, target_id, path):
    """发一张图给对方（截图、生图都走这里）。

    原图发，不压：压过的图看不清细节，那是替她省钱省到了画质上。
    """
    _发图平台 = _平台现在()
    if not _平台能力取(_发图平台, "发图片", True):
        # 有的平台私信发不了图：协议端只会把 image 段写成文字真发过去，
        # 对方看到的是一行字。不如如实说发不了，让她改口说人话。
        _标 = "%s发图" % (_发图平台 or "该平台")
        if _标 not in _未接平台:
            _未接平台.add(_标)
            log("[发送] %s私信发不了图（只能发文字），要说的改成一句话" % (_发图平台 or "该平台"))
        return False, "%s私信只能发文字，图发不出去" % (_发图平台 or "该平台")
    action = "send_private_msg" if kind == "private" else "send_group_msg"
    key = "user_id" if kind == "private" else "group_id"
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except Exception as e:
        log("读图失败: %s" % e)
        return False, "读不到图：%s" % e
    b64 = base64.b64encode(raw).decode()
    resp = onebot_api(action, **{key: target_id, "message": [
        {"type": "image", "data": {"file": "base64://" + b64}}]})
    ok = bool(resp and resp.get("status") == "ok")
    log("发送图片 -> %s" % ("成功" if ok else resp))
    # **要回话**：图没发出去，调用方就不能跟对方说"画好了"。
    # 以前这里只写日志，于是她照样说发好了，对方那边一片空白。
    if ok:
        return True, ""
    原因 = (resp or {}).get("message") or (resp or {}).get("wording") or "接口没回话"
    return False, str(原因)[:120]

def send_record(kind, target_id, path):
    """发一条语音（silk 或 wav 都行，协议端那边会转成 silk 再传）。

    和 send_image 一个路子：本地文件 → base64 → 协议端组 PTT 元素。
    语音的时长、silk 编码、highway 上传都在协议端做，这里只管把文件递过去。
    """
    _语音平台 = _平台现在()
    if not _平台能力取(_语音平台, "发语音", True):
        _标 = "%s语音" % (_语音平台 or "该平台")
        if _标 not in _未接平台:
            _未接平台.add(_标)
            log("[发送] %s私信发不了语音（只能发文字）" % (_语音平台 or "该平台"))
        return False
    action = "send_private_msg" if kind == "private" else "send_group_msg"
    key = "user_id" if kind == "private" else "group_id"
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except Exception as e:
        log("读语音失败: %s" % e)
        return False
    b64 = base64.b64encode(raw).decode()
    resp = onebot_api(action, **{key: target_id, "message": [
        {"type": "record", "data": {"file": "base64://" + b64}}]})
    ok = (resp or {}).get("status") == "ok"
    log("发送语音 -> %s" % ("成功" if ok else resp))
    return ok


def set_signature(text):
    text = (text or "").strip()
    if not text:
        return False, "签名不能为空"
    # 参数名是 long_nick（协议端 接口/账号.py 只认 long_nick/longnick/content）。
    # 以前写成驼峰 longNick，对面一个都对不上，回「缺 long_nick」还连累整号扩展被关。
    resp = onebot_api("set_self_longnick", long_nick=text[:80])
    if resp and resp.get("status") == "ok":
        return True, text
    return False, (resp or {}).get("message") or (resp or {}).get("wording") or "接口没回话"

def post_qzone_ex(content, routine=None, images=None):
    """发说说（带「图到底带上没有」回执的版本）。返回 dict：

    {"ok": 有没有发出去, "tid": 说说 id, "message": 失败原因,
     "要求图": 本地要求带几张, "带上图": 服务端真带上几张}

    `带上图` 只认协议端**回读详情数出来**的 `images_in_post`：
      >=0 → 真带上的张数（0 就是图没带上）；
      -1  → 协议端没核对到（详情没读到），只报「没核对」，不冒充成功。

    2026-12-19 任务140 的教训：以前拿**本地画好的图数**当「配图 N 张」写日志，
    协议端压根没读 images —— 图一张没发出去，日志照样写「配图 1 张」。
    """
    content = (content or "").strip()
    果 = {"ok": False, "tid": "", "message": "", "要求图": 0, "带上图": 0}
    if not content:
        果["message"] = "内容不能为空"
        return 果
    # 公共门禁（文档 A P5a）：PAUSE 在 → 只提议；新主题 → 默认要老主顾点头
    from core.framework.runtime_state import paused as _paused
    if _paused():
        log("[门禁] 这条说说没发：PAUSE 在，只提议不动手")
        果["message"] = "公共门禁拦下：PAUSE 在"
        return 果
    if not routine and bool(cfg_get("框架.self.public_require_confirm")):
        log("[门禁] 这条说说没发：新主题要先问老主顾")
        果["message"] = "公共门禁拦下：新主题需确认"
        return 果
    pics = [str(p) for p in (images or []) if p]
    果["要求图"] = len(pics)
    try:
        from core.framework.runtime_state import scrub_qq as _scrub_qq
        content = _scrub_qq(content)
    except Exception:                    # noqa: BLE001
        pass
    resp = onebot_api("send_qzone_msg", content=content,
                      images=pics, ugc_right=1, target_uins=[])
    退回 = False
    if pics and not (resp and resp.get("status") == "ok"):
        # 图根本没传上去（协议端明确失败）→ 退回纯文字，别因为一张图把整条说说丢了。
        # 注意：只有「没发出去」才重发；发出去但图没带上的情况在下面单独说明，**不重发**
        # （否则空间里会出现两条一样的说说）。
        log("[说说] 带图没发出去（%s），退回纯文字" % (
            (resp or {}).get("message") or (resp or {}).get("wording") or "接口没回话"))
        退回 = True
        resp = onebot_api("send_qzone_msg", content=content,
                          images=[], ugc_right=1, target_uins=[])
    data = (resp or {}).get("data") or {}
    if not (resp and resp.get("status") == "ok"):
        果["message"] = ((resp or {}).get("message")
                        or (resp or {}).get("wording") or "接口没回话")
        return 果
    果["ok"] = True
    果["tid"] = str(data.get("tid") or "")
    if pics and 果["tid"]:
        try:
            真 = 0 if 退回 else int(data.get("images_in_post", -1))
        except (TypeError, ValueError):
            真 = -1
        果["带上图"] = 真
        if 真 < 0:
            log("[说说] 配图 %d 张：协议端没给带图数（详情没读到），这条按「没核对」记"
                % len(pics))
        elif 真 < len(pics):
            log("[说说] 配图只带上 %d/%d 张（tid=%s）" % (真, len(pics), 果["tid"]))
    return 果


def post_qzone(content, routine=None, images=None):
    """发说说（老接口，返回 (ok, tid|错误)）。要「图带没带上」用 post_qzone_ex。"""
    果 = post_qzone_ex(content, routine=routine, images=images)
    return 果["ok"], (果["tid"] or 果["message"])

def delete_qzone(tid):
    tid = (tid or "").strip()
    if not tid:
        return False, "要给 tid"
    resp = onebot_api("delete_qzone_msg", tid=tid)
    if resp and resp.get("status") == "ok":
        return True, tid
    return False, (resp or {}).get("message") or (resp or {}).get("wording") or "接口没回话"

def send_poke(group_id, user_id):
    """群里有 group_id 就群戳，否则私聊戳。"""
    try:
        if group_id:
            return onebot_api("group_poke", group_id=int(group_id), user_id=int(user_id))
        return onebot_api("friend_poke", user_id=int(user_id))
    except Exception as e:
        log("[戳一戳] 调用失败: %s" % e)
        return None

def handle_poke(event):
    """有人戳机器人：让模型决定要不要戳回去。"""
    cfg = cfg_get("戳一戳")
    if not cfg["enable"]:
        return
    self_id = str(event.get("self_id") or "")
    target = str(event.get("target_id") or "")
    if not self_id or target != self_id:
        return
    uid = str(event.get("user_id") or "")
    gid = event.get("group_id")
    now = time.time()
    if now - POKE_LAST.get(uid, 0) < float(cfg["back_cooldown_seconds"] or 0):
        return
    POKE_LAST[uid] = now
    log("[戳一戳] %s 在%s戳了我" % (uid, "群 %s" % gid if gid else "私聊"))
    act = current_activity() or {}
    # 睡着了就是睡着：半夜被戳也不回戳、不说话
    if act.get("sleep"):
        log("[戳一戳] 她正睡着，不回戳")
        return
    # 「戳一戳」这一档：预设 / 模型判断（下面让模型定）
    from core.framework.runtime_state import 过闸 as _过闸_戳
    _闸_戳 = _过闸_戳("poke")
    if _闸_戳 is False:
        log("[戳一戳] 这档是「预设」，这次没轮到，不回戳")
        return
    if _闸_戳 is None:
        # 模型判断档：回不回戳问她。忙不忙只写进判断依据，不一票否决
        busy = "（手头正在「%s」，有点忙）" % act.get("title") if act.get("busy") else ""
        if not _问模型("有人戳了你一下%s。你要回戳吗？看心情和对方是谁。" % busy,
                       tag="回戳"):
            return
    # 预设档 / 判完要回：都走到这儿（回答不答「说句话」那一问，跟老逻辑一样）
    send_poke(gid, uid)
    set_active_lock()
    log("[戳一戳] 已回戳 %s" % uid)
    if _问模型("刚回戳了对方一下。要说句话吗？一句就够，也可以不说。",
               tag="戳后回话"):
        line = _生成情绪("有人戳了你一下，回一句话的反应，可以傲娇或者嫌烦",
                          max_tokens=30)
        if line:
            send_text("group" if gid else "private", gid or uid, line, trim=True)

def friend_uins():
    resp = onebot_api("get_friend_list")
    data = (resp or {}).get("data")
    if not isinstance(data, list):
        return []
    me = str(get_self_qq())
    out = []
    for f in data:
        uid = str(f.get("user_id") or "")
        name = str(f.get("nickname") or "")
        if not uid or uid == me:
            continue
        if name.startswith("我的") or name in ("我的电脑", "我的手机", "我的Pad"):
            continue
        out.append(uid)
    return out

def do_random_poke():
    """挑一个群、挑一个人戳一下（由规划器决定做不做）。"""
    _ok, _why = check_can_trigger("poke")
    if not _ok:
        log("[仲裁] 戳一戳跳过：%s" % _why)
        return
    cfg = cfg_get("戳一戳")
    if cfg["only_friends"]:
        pool = friend_uins()
        if not pool:
            log("[戳一戳] 没有可戳的好友，跳过")
            return
        uid = random.choice(pool)
        send_poke(None, uid)
        set_active_lock()
        log("[戳一戳] 私聊戳了好友 %s" % uid)
        return
    # 主动戳人的群池归 网络梗库 插件（2026-12-04 用户：「戳一戳是网络」）。
    try:
        _池 = (cfg_get("网络梗库.主动.poke") or {}).get("groups") or []
    except Exception:                             # noqa: BLE001
        _池 = []
    groups = [str(g) for g in _池 if str(g)]
    if not groups:
        groups = list(GROUP_RECENT.keys())
    if not groups:
        log("[戳一戳] 随机戳：还没有活跃的群")
        return
    gid = random.choice(groups)
    # 走 6 小时缓存的名单，别每次戳都打一发 get_group_member_list（协议端慢时会顶住发包）
    from core.framework.runtime_state import refresh_group_members
    members_map = refresh_group_members(gid)
    if not members_map:
        log("[戳一戳] 随机戳：拿不到群 %s 的成员列表" % gid)
        return
    me = get_self_qq()
    skip = {str(x) for x in cfg_get("群聊.blacklist")}
    pool = [str(uid) for uid in members_map
            if str(uid) != me and str(uid) not in skip]
    if not pool:
        return
    uid = random.choice(pool)
    send_poke(gid, uid)
    set_active_lock()
    log("[戳一戳] 随机戳了群 %s 的 %s" % (gid, uid))

def maybe_random_poke(gid, uid):
    """群里说完话，偶尔反手戳一下说话的人。"""
    cfg = cfg_get("戳一戳")
    if not cfg["enable"] or not gid or not uid:
        return
    if not _问模型("你刚在群里说完话。想不想顺手戳一下刚才跟你说话的人？"
                    "无聊的客套就别戳了。", tag="主动戳"):
        return
    key = "g:%s" % gid
    now = time.time()
    # 主动戳人的冷却归 网络梗库 插件（她自己发起的网络动作，2026-12-04 用户：
    # 「戳一戳是网络」）；被戳怎么回的 那部分（enable/back_cooldown/only_friends）
    # 留在 平台配置.yaml（被动响应归机器人参数）。
    try:
        _冷 = float((cfg_get("网络梗库.主动.poke") or {}).get("random_cooldown_minutes") or 0)
    except Exception:                             # noqa: BLE001
        _冷 = 0.0
    if now - POKE_LAST.get(key, 0) < _冷 * 60:
        return
    POKE_LAST[key] = now
    send_poke(gid, uid)
    set_active_lock()

from core.framework.runtime_state import LOG_DIR
EVENTS_PATH = os.path.join(LOG_DIR, "events.jsonl")
EVENT_LOG = {"lock": threading.Lock(), "n": 0}
EVENT_MAX_BYTES = int(cfg_get("基础.事件日志MB")) * 1024 * 1024


def record_event(raw_body, event):
    """把每一条入站事件原样落一行（截断 4000 字）。

    起因：2026-11-09 用户说"她没接我那句"，查遍日志和存储都找不到那句话——
    因为原来只在第 1~5 条和每 20 条打一次原文。判断"丢在协议端还是丢在我们这"，
    必须有一条完整的入站流水，否则只能猜。
    """
    try:
        os.makedirs(os.path.dirname(EVENTS_PATH), exist_ok=True)
        row = {
            "ts": time.strftime(TS_FMT),
            "type": "%s/%s" % (event.get("post_type"), event.get("message_type")
                               or event.get("meta_event_type") or event.get("notice_type")),
            "mid": event.get("message_id"),
            "uid": event.get("user_id"),
            "gid": event.get("group_id"),
            "body": raw_body.decode("utf-8", "replace") if isinstance(raw_body, bytes)
                    else str(raw_body),
        }
        with EVENT_LOG["lock"]:
            if (EVENT_MAX_BYTES and os.path.exists(EVENTS_PATH)
                    and os.path.getsize(EVENTS_PATH) > EVENT_MAX_BYTES):
                old = EVENTS_PATH + ".1"
                if os.path.exists(old):
                    os.remove(old)
                os.replace(EVENTS_PATH, old)
            with open(EVENTS_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            EVENT_LOG["n"] += 1
    except Exception as e:                                    # noqa: BLE001
        log("[入站] 事件落盘失败：%s" % e)


def already_seen(mid):
    if mid in (None, ""):
        return False
    with SEEN_LOCK:
        if mid in SEEN:
            return True
        SEEN[mid] = time.time()
        while len(SEEN) > 2000:
            SEEN.popitem(last=False)
    return False

def 事件中文名(event):
    """日志里的事件类型用中文：group→群消息、private→私聊消息、heartbeat→心跳……不露原始枚举。"""
    p = str(event.get("post_type") or "").strip()
    mt = str(event.get("message_type") or "").strip()
    if p == "message":
        return {"group": "群消息", "private": "私聊消息", "guild": "频道消息"}.get(mt, "message")
    if p == "message_sent":
        return {"group": "自己发出的群消息", "private": "自己发出的私聊消息"}.get(mt, "自己发出的消息")
    if p == "meta_event":
        k = str(event.get("meta_event_type") or "").strip()
        return {"heartbeat": "心跳", "lifecycle": "连接状态"}.get(k, "元事件")
    if p == "notice":
        return "通知"
    if p == "request":
        return "请求"
    return p or "事件"


def 心跳状态文(status):
    """心跳 status 给成人话：在线/离线/未知；有 good 再补接收通道状态。"""
    if not isinstance(status, dict) or not status:
        return "在线状态未知"
    online = status.get("online")
    if online is True:
        文 = "在线"
    elif online is False:
        文 = "离线"
    else:
        文 = "在线状态未知"
    if "good" in status:
        文 += "，接收通道" + ("正常" if status.get("good") else "异常")
    return 文


def note_meta(event):
    """记录心跳/生命周期事件，用来确认与端点的通道是通的。

    **按号记**：一个她想有几个号就有几个号，心跳混成一份的话，
    一个号掉线、另一个还在跳，看门狗就永远看不出是谁掉了。
    """
    kind = event.get("meta_event_type")
    号 = str(event.get("self_id") or "")
    if kind == "lifecycle":
        子 = str(event.get("sub_type") or "connect")
        说明 = {"connect": "已连接", "enable": "已启用", "disable": "已停用"}.get(子, 子)
        log("协议端通道已连接（%s，号 %s）" % (说明, 号 or "?"))
        return
    if kind == "heartbeat":
        status = event.get("status") or {}
        条, 首 = 记心跳(号, status)
        if 首:
            log("收到 %s 的首个心跳，事件通道正常" % (号 or "?"))
        elif 条["心跳"] % 20 == 0:
            log("%s 心跳正常，累计 %d 次，%s" % (
                号 or "?", 条["心跳"], 心跳状态文(status)))
        check_recv_stale(status, 号)

# 心跳里 good=false = 协议端的 QQ 接收通道"哑了"：心跳还在发，但收不到任何消息。
# 2026-11-08 就是这么静音了一整天（hook receive path stale 从 11-07 21:43 起），
# 所以这里加个看门狗：连续多次 good=false 就自己重启 QQ，把 hook 重新注入。
STALE_STAT = {"按号": {}}


def check_recv_stale(status, 号=""):
    """good 连续为 false 就告警，撑过阈值喊人。**按号各算各的**。

    两个号一起跑的时候，一个号的接收通道哑了、另一个还在正常收 ——
    混成一份计数的话，哑掉的那个永远等不到「连续」两次，日志里也看不出是谁。
    """
    号 = str(号 or "").strip() or "?"
    记 = STALE_STAT["按号"].setdefault(号, {"since": 0.0, "last_fix": 0.0, "warned": 0})
    good = status.get("good")
    online = status.get("online")
    now = time.time()
    if good is not False:
        if 记["since"]:
            log("[看门狗] %s 的接收通道恢复了（哑了 %d 分钟）"
                % (号, int((now - 记["since"]) / 60)))
        记["since"] = 0.0
        记["warned"] = 0
        return
    if not 记["since"]:
        记["since"] = now
        log("[看门狗] %s 心跳 good=false（online=%s）：这个号收不到 QQ 消息了"
            % (号, online))
        return
    silent_min = (now - 记["since"]) / 60
    if 记["warned"] < 3:
        记["warned"] += 1
        log("[看门狗] %s 接收通道已哑 %.0f 分钟（心跳还在，消息进不来）" % (号, silent_min))
    limit = float(cfg_get("框架.watchdog.quiet_minutes"))
    if not limit or silent_min < limit:
        return
    if now - 记["last_fix"] < 1800:              # 半小时内只修一次，别打成死循环
        return
    记["last_fix"] = now
    记["since"] = now
    记["warned"] = 0
    # 2026-11-20：**不再自己重启 QQ**。
    # QQ 现在由人自己打开、自己登录，载荷靠桌面「QQ 控制台」按一下才挂上。
    # 机器人一重启 QQ，等于把人踢下线、还弹一个登录窗口出来——这正是之前
    # "老是后台弹窗口喊我登录"的来源。现在只喊人，不动手。
    log("[看门狗] %s 接收通道哑了 %.0f 分钟：请在桌面打开「QQ 控制台」看一眼是不是要重新注入"
        % (号, silent_min))
    _proto_alert("%s 接收通道哑了 %.0f 分钟" % (号, silent_min))


PROTO_WATCH = {"fail": 0, "last_fix": 0.0, "ticks": 0, "alerted": 0.0}


def _desktop_alert(title, body):
    """在桌面上弹一条通知（她就在这台机器前面，这是最快的通道）。

    Linux 走 notify-send；Windows/macOS 没有对应后端时安静降级到日志，
    不因缺外部命令刷异常。
    """
    try:
        from system.factory import 当前后端
        通知 = 当前后端().外部命令("notify-send")
        if not 通知:
            log("[看门狗] 桌面通知：当前平台无 notify-send，仅记日志 | %s %s" % (title, body))
            return
        环境 = dict(os.environ)
        if 当前后端().名称 == "linux":
            环境["DISPLAY"] = os.environ.get("DISPLAY") or ":0"
        subprocess.run([通知, "-u", "critical", "-t", "0", title, body],
                       env=环境, timeout=10)
    except Exception as e:                            # noqa: BLE001
        log("[看门狗] 桌面通知没发出去：%s" % e)


def _proto_alert(reason, restart_tried=False, 号=""):
    """协议端失联要人管：**每个号**30 分钟最多喊一次，别刷屏。

    以前是一份全局节流：两个号一起挂，第二个的桌面通知会被第一个吃掉。
    """
    now = time.time()
    记 = PROTO_WATCH.setdefault("按号", {})
    号 = str(号 or "").strip() or "?"
    if now - float(记.get(号) or 0) < 1800:
        return
    记[号] = now
    PROTO_WATCH["alerted"] = now
    # 心跳没了只有两种可能：QQ 掉登录了，或者端点那边挂了。
    # 这两种的处置在「连接」那一侧（客户端的登录态、协议端的死活都在那儿看），
    # 机器人不猜、也不去翻 QQ 的登录标记 —— 它只报「我这边多久没收到心跳」。
    log("[看门狗] 端点失联（%s）%s" % (reason, "，已经重启过一次" if restart_tried else ""))
    _desktop_alert("机器人掉线了：端点没心跳",
                   "已经 %s 没收到心跳了。可能是账号掉登录，也可能是端点挂了 —— "
                   "到「连接控制台」（127.0.0.1:8000）看账号状态。" % reason)


def _客户端去哪(号=""):
    """这个号掉了，人该去哪儿救它 —— 按平台说话，别一律喊「QQ 控制台」。

    以前 B 站/抖音号心跳断了也提示「桌面 QQ 控制台 → 注入」，照着做当然没用（用户被误导过）。
    判据：先看端点表里的平台名，再看端点自报的 app_name。
    """
    名 = ""
    try:
        from channels.adapter import PROTO
        名 = str(((PROTO.get("按端") or {}).get(str(号)) or {}).get("name") or "").lower()
    except Exception:  # noqa: BLE001
        名 = ""
    平台 = ""
    try:
        for x in 端点表():
            if str(x.get("uin")) == str(号):
                平台 = str(x.get("平台") or "")
                break
    except Exception:  # noqa: BLE001
        平台 = ""
    合 = (平台 + " " + 名).lower()
    if "哔" in 平台 or "bili" in 合:
        return ("B 站那边的协议端没在跑（或没登录）—— 到「连接控制台」127.0.0.1:8000"
                " 看 %s 这个号" % 号)
    if "抖" in 平台 or "douyin" in 合 or "dy" == 名:
        return ("抖音那边的协议端没在跑（或没登录）—— 到「连接控制台」127.0.0.1:8000"
                " 看 %s 这个号" % 号)
    return "多半是 QQ 没开或没注入（桌面「QQ 控制台」→ 选中 %s → 注入）" % 号


def heart_age_loop(interval=None):
    """协议端看门狗：只看"心跳还来不来"，不再主动问 get_status。

    协议端自己每 30 秒推一次 heartbeat（status.good / online），
    心跳断了就是它死了或者推送断了——本地看时间就够，不用再打 HTTP。

    **按号各判各的**：一个人格可能挂好几个号，混成一条时间线的话，
    A 号断了 B 号还在跳，这里就永远看不出 A 掉了。

    2026-11-23 补第二条判据（载荷健康）：心跳是**协议端自己发的**，
    它脚下那条「连到 QQ 里载荷的管道」断了，它照样跳。那天就是这样：
    从 07:1x 起 QQ 彻底发不出话，看门狗一条都没喊，一直到用户发现「菜单不回」。
    现在心跳里带 status.载荷（QQ 协议端才有），坏满 2 分钟就喊一次。
    """
    limit = float(cfg_get("框架.watchdog.quiet_minutes") or 10)
    喊过 = {}
    while True:
        time.sleep(60)
        表 = 心跳们()
        if not 表:
            continue                       # 还没收到过心跳（刚启动），别急着喊
        现在 = time.time()
        该填 = [x["uin"] for x in 端点表() if x["uin"]] or list(表)
        for 号 in 该填:
            记 = 表.get(号) or {}
            最后 = float(记.get("最后") or 0.0)
            if not 最后:
                continue                   # 这个号一个心跳都没来过：多半还没注入，喊也没用
            静 = (现在 - 最后) / 60
            if 静 >= limit:
                if 现在 - float(喊过.get(号) or 0) < 1800:
                    continue                   # 同一个号半小时只处理一次，别打成死循环
                喊过[号] = 现在
                log("[看门狗] %s 已经 %.0f 分钟没收到协议端心跳（阈值 %.0f 分钟）"
                    % (号, 静, limit))
                # 同上：不重启 QQ。心跳断了最常见的原因就是"QQ 没开 / 没注入"，
                # 那是人该按一下「QQ 控制台」的事，不是机器该替他重启客户端。
                log("[看门狗] %s %s" % (号, _客户端去哪(号)))
                _proto_alert("%s 的心跳断了 %.0f 分钟" % (号, 静), 号=号)
                continue
            喊过.pop(号, None)                 # 心跳回来了，把"喊过"这件事清掉
            # ---- 载荷健康：心跳在跳，但协议端连不上 QQ 里的载荷 ----
            坏起 = float(记.get("载荷坏起") or 0.0)
            if not 坏起 or 现在 - 坏起 < 120:
                continue
            记2 = 喊过.get(号 + "|载荷")
            if 现在 - float(记2 or 0) < 1800:
                continue
            喊过[号 + "|载荷"] = 现在
            分钟 = (现在 - 坏起) / 60
            log("[看门狗] %s 心跳还在，但载荷已经 %.0f 分钟没收发了 —— "
                "协议端够不着 QQ 里的载荷（发出去的东西全失败）" % (号, 分钟))
            log("[看门狗] 这个只能人来救：重启 QQ 客户端 → 再注入一次（面板/注入.py）；"
                "协议端和机器人都重启没用，载荷死了也重注入不进去")
            _desktop_alert("机器人只能收不能说：%s 的载荷断了" % 号,
                           "协议端还在跳，但它和 QQ 里的载荷之间断了 %.0f 分钟。"
                           "重启 QQ → 重新注入，就能恢复。" % 分钟)


_未登记号 = set()          # 投递进来但不在端点表里的号，只喊一次
_未接平台 = set()          # 「这家平台这类消息没法回」的说明，只喊一次


def _起处理器(event):
    """起一条处理线程，并把「这个号」带进去。

    onebot_api 靠线程本地的 当前号() 决定从哪个号发话 ——
    一条线程只替一个号干活，所以不用给 44 个调用点各加一个参数。
    """
    号 = str(event.get("self_id") or "").strip()
    平 = str(event.get("平台") or "").strip()

    def 跑():
        设当前号(号)
        旧平 = 设平台(平)
        try:
            if _入站处理 is None:
                log("[入站] 入站处理器未注入（装配缺失），丢弃这条事件（号 %s）" % (号 or "?"))
                return
            _入站处理(event, SEM)
        except Exception as e:                             # noqa: BLE001
            log("[入站] 处理事件出错（号 %s）：%s" % (号 or "?", e))
        finally:
            设平台(旧平)
            设当前号("")

    threading.Thread(target=跑, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _read_body(self):
        """读取请求体，兼容 Content-Length 与 chunked 两种方式。"""
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            out = b""
            while True:
                line = self.rfile.readline(64)
                if not line:
                    break
                try:
                    size = int(line.strip().split(b";")[0], 16)
                except ValueError:
                    break
                if size == 0:
                    self.rfile.readline(64)
                    break
                out += self.rfile.read(size)
                self.rfile.read(2)
            return out.decode("utf-8", "replace")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return ""
        return self.rfile.read(length).decode("utf-8", "replace")

    def _reply(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/health"):
            body = {"ok": True, "model": CFG["模型"]["model"],
                    "key_ready": bool(CFG["模型"].get("api_key"))}
            try:
                if _上下文用量 is not None:
                    body["context"] = _上下文用量()
            except Exception:                     # noqa: BLE001
                pass
            return self._reply(200, body)
        self._reply(404, {"error": "not found"})

    def _插件内部命令(self):
        """控制台（另一个进程）发来的插件管理内部命令：卸下/重载必须在**本进程**做。

        只认本机。POST /内部/插件 {"动作": "卸下|重载|重载全部", "名": "..."}
        """
        ip = self.client_address[0] if self.client_address else ""
        if ip not in ("127.0.0.1", "::1"):
            return self._reply(403, {"error": "forbidden"})
        try:
            体 = json.loads(self._read_body() or "{}")
        except Exception as e:                        # noqa: BLE001
            return self._reply(400, {"ok": False, "message": "bad json: %s" % e})
        动作 = str(体.get("动作") or "")
        名 = str(体.get("名") or "")
        try:
            if _插件命令处理 is None:
                return self._reply(500, {"ok": False, "message": "插件命令处理器未注入"})
            结果 = _插件命令处理(动作, 名)
            if isinstance(结果, tuple) and len(结果) == 2:
                return self._reply(int(结果[0]), 结果[1] or {})
            return self._reply(200, 结果 if isinstance(结果, dict)
                               else {"ok": bool(结果), "输出": "已处理"})
        except Exception as e:                        # noqa: BLE001
            return self._reply(500, {"ok": False, "message": "%s: %s" % (type(e).__name__, e)})

    def do_POST(self):
        if urllib.parse.unquote(self.path) == "/内部/plugin" or self.path == "/internal/plugins":
            return self._插件内部命令()
        if not self.path.startswith(CFG.get("listen_path")):
            return self._reply(404, {"error": "not found"})
        # token 按端点表认：每个号自己的 token 都能进
        令牌们 = {x["token"] for x in 端点表() if x["token"]}
        令牌们.discard("")
        if 令牌们:
            auth = self.headers.get("Authorization", "")
            query_token = ""
            if "?" in self.path:
                for pair in self.path.split("?", 1)[1].split("&"):
                    if pair.startswith("access_token="):
                        query_token = pair.split("=", 1)[1]
            client_ip = self.client_address[0] if self.client_address else ""
            试 = set()
            for t in 令牌们:
                试 |= {"Bearer " + t, "Token " + t, t}
            ok_auth = auth in 试 or query_token in 令牌们
            if not ok_auth and client_ip not in ("127.0.0.1", "::1"):
                log("回调鉴权失败 ip=%s path=%r" % (client_ip, self.path))
                return self._reply(403, {"error": "forbidden"})
        try:
            raw_body = self._read_body()
            event = json.loads(raw_body or "{}")
        except Exception as e:
            return self._reply(400, {"error": "bad json: %s" % e})
        # 立刻返回，避免协议端等待
        self._reply(200, {"ok": True})
        RECV_STAT["total"] += 1
        # 这事件是哪个号投来的。**表里没有的号不接**：接了也只能拿主号的地址回，
        # 等于用小号的身份在大号那儿说话（多号没适配时就是这么错的）。
        号 = str(event.get("self_id") or "").strip()
        if 号 and 端点(号) is None:
            if 号 not in _未登记号:
                _未登记号.add(号)
                log("[入站] %s 投进来一条事件，但 网络配置.yaml 的 端点 里没有这个号 → 丢弃"
                    "（在这个人格的网络配置里补一段 端点，不然回了也是用别人的号发）" % 号)
            return
        # 这条事件是哪个平台投来的。**问事件自己**（平台字段 / 平台段落 / 端点表），
        # 不在这里写「不是哔哩哔哩就算 QQ」—— 那种判法把抖音私信整片算成 QQ：
        # 日志页标〔QQ〕、提示词按 QQ 说、回复还走 QQ 的地址（抖音的 uid 在 QQ 那边
        # 根本不是人，2026-11-26 抖音发「菜单」没反应就是这么来的）。
        # **同一个「她」、同一份记忆**，只是说话的地方不同：
        # 平台只用来决定「怎么说、能干什么」，不改记忆归属。
        from channels.adapter import 事件平台 as _事件平台
        平, 凭 = _事件平台(event)
        if not 平:
            log("[入站] 认不出平台（%s），丢弃这条事件" % 凭)
            return
        event["平台"] = 平
        # 这条线程接下来打的每一行都带平台（ThreadingHTTPServer 一个请求一条线程，
        # 不会串到别人身上）：日志页靠行尾的〔人格｜平台〕分维
        设平台(event["平台"])
        # 群消息准入：由平台适配登记自己的规则（有的平台群发不可靠、要先点开关，
        # 有的要把「@昵称」改写成 at 段）。公共层只认能力、不认平台名。
        _群准入 = _平台能力取(event["平台"], "群消息准入", None)
        if str(event.get("message_type") or "") == "group" and callable(_群准入):
            try:
                event, 不接说明 = _群准入(event)
            except Exception as e:                     # noqa: BLE001
                log("[入站] 群消息准入回调异常: %s" % e)
                event, 不接说明 = event, None
            if 不接说明:
                _标 = "%s群" % event["平台"]
                if _标 not in _未接平台:
                    _未接平台.add(_标)
                    log("[入站] %s" % 不接说明)
                return
        if RECV_STAT["total"] <= 5 or RECV_STAT["total"] % 20 == 0:
            # 群消息把「哪个 QQ 群、哪个 QQ 号说的」拎到前面：原文 JSON 里虽然有
            # group_id/user_id，但日志页一行看不出来，之前只看到投递事件的机器人号。
            摘要 = ""
            if event.get("post_type") in ("message", "message_sent"):
                _mt = str(event.get("message_type") or "")
                _snd = event.get("sender") or {}
                _suid = str(event.get("user_id") or _snd.get("user_id") or "")
                _sname = str(_snd.get("card") or _snd.get("nickname") or "").strip()
                _内容 = segments_text(event.get("message") or event.get("raw_message") or "")
                if _mt == "group":
                    _gid = str(event.get("group_id") or "")
                    _gname = str(event.get("group_name") or "").strip()
                    if not _sname and _suid:
                        try:
                            from core.framework.runtime_state import GROUP_MEMBERS
                            _sname = str((GROUP_MEMBERS.get(_gid) or {}).get(_suid) or "").strip()
                        except Exception:           # noqa: BLE001
                            pass
                    _类 = "QQ群" if 平 == "QQ" else ("%s群" % 平)
                    _群文 = ("%s「%s」(%s)" % (_类, _gname, _gid)) if _gname else ("%s %s" % (_类, _gid))
                    _号前 = "QQ" if 平 == "QQ" else ""
                    _谁文 = (("%s(%s%s)" % (_sname, _号前, _suid)) if (_sname and _suid)
                             else (("%s%s" % (_号前, _suid)) if _suid else (_sname or "群友")))
                    摘要 = " | %s | 发言：%s | 内容：%s" % (
                        _群文, _谁文, (_内容 or "[非文本消息]").replace("\n", " ")[:120])
                elif _mt == "private":
                    _号前 = "QQ" if 平 == "QQ" else ""
                    _谁文 = (("%s(%s%s)" % (_sname, _号前, _suid)) if (_sname and _suid)
                             else (("%s%s" % (_号前, _suid)) if _suid else (_sname or "对方")))
                    摘要 = " | 私聊 | 发言：%s | 内容：%s" % (
                        _谁文, (_内容 or "[非文本消息]").replace("\n", " ")[:120])
            log("收到事件 #%d: %s | 号 %s | 平台 %s（认自 %s）%s | 原文: %s" % (
                RECV_STAT["total"], 事件中文名(event),
                号 or "?", event.get("平台"), 凭, 摘要, raw_body.replace("\n", " ")))
        if event.get("post_type") == "meta_event":
            note_meta(event)
        if event.get("post_type") in ("message", "message_sent"):
            # message_sent = 她自己发出去的消息（协议端 reportSelfMessage 上报的）：
            # 一样要进档，但不当成"对方在说话"。去重仍按 message_id 走。
            record_event(raw_body, event)
            if already_seen(event.get("message_id")):
                log("[入站] 重复消息已忽略（去重命中，不是丢消息）")
                return
            _起处理器(event)
        elif event.get("post_type") in ("notice", "request"):
            # 戳一戳、入群申请这类事件以前被丢掉了，现在交给同一个处理器
            _起处理器(event)

    def log_message(self, fmt, *args):
        pass

_昵称 = {}
_昵称失败 = {}      # 号 → 上次 get_login_info 失败时刻；5 分钟内不重试


def get_self_qq():
    """眼下这个动作该以哪个号出面：当前线程的号 → 主号 → 问接口。

    以前是一份全局缓存：两个号一起跑时，第二个号的空间/学习会拿着第一个号的号去查。
    """
    号 = 当前号() or 主号()
    if 号:
        return 号
    if SELF_QQ["v"]:
        return SELF_QQ["v"]
    _查自己("get_self_qq")
    return SELF_QQ["v"]


def get_self_nickname():
    """她自己的昵称（按号各一份）。用来把「自己发的东西」从样本里排掉，认不出就空串。"""
    号 = 我的号()
    if 号 and _昵称.get(号):
        return _昵称[号]
    if not 号 and SELF_NICK["v"]:
        return SELF_NICK["v"]
    _查自己("get_self_nickname")
    return _昵称.get(号) or SELF_NICK["v"]


def _查自己(来路):
    """get_login_info 拿自己的号和昵称。带失败缓存：超时后 5 分钟内不再重试。

    抖音那条 get_login_info 要起无头浏览器查登录态，十几秒起步。
    以前不带失败缓存，每次拿昵称都穿透一次，超时了昵称又缓存不上，下回还查。
    """
    号 = 我的号()
    上回 = _昵称失败.get(号 or "unknown", 0.0)
    if time.time() - 上回 < 300:
        return                              # 刚失败过，别再撞了
    try:
        resp = onebot_api("get_login_info", timeout=10)
    except Exception:                       # noqa: BLE001
        resp = None
    data = (resp or {}).get("data")
    if not isinstance(data, dict) or not data.get("user_id"):
        _昵称失败[号 or "unknown"] = time.time()
        log("[%s] get_login_info 没拿到自己的信息（5 分钟内不重试）" % 来路)
        return
    _昵称失败.pop(号 or "unknown", None)
    SELF_QQ["v"] = str(data.get("user_id"))
    nick = data.get("nickname")
    if nick:
        SELF_NICK["v"] = str(nick)
        _昵称[str(data["user_id"])] = str(nick)

