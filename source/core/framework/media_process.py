"""媒体：看图、生图、看视频、出声——都是"把外部媒体的内容接进来/送出去"。

原来拆成四个文件（图片描述 / 图片生成 / 视频解析 / 语音合成），其实是一类活：
都要调外部模型或本机命令行处理媒体，都要落 媒体/ 目录，都要发出去。
拆开的结果是四份重复的 _cfg/_key/落盘/发送代码，改一处漏三处。所以合成一个：

  看图   describe_image(s)        —— 图 → 一句人话（不塞 base64 进上下文）
  生图   draw_generate / picture_prompt —— 文字 → 一张图
  视频   describe_video           —— 视频 → 一句人话（ffprobe/ffmpeg）
  出声   maybe_send_voice / tts_say     —— 文字 → 语音

配置：看图/生图在 数据/人格/<人格>/配置/人工维护/网络梗库.yaml（image / image_gen 段），
语音合成是框架自带（不归插件），配置在 行为规则.yaml 的 框架.voice 段；密钥在 数据/config/密钥配置.yaml。
"""

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

from core.framework.config_load import openai_chat_url
from core.framework.runtime_state import CFG, VOICE_LAST, TS_FILE, BEHAVIOR_PATH, cfg_get, log, media_dir


#### 看图 ####

SHOT_CACHE = {}
SHOT_CACHE_MAX = int(cfg_get("框架.上限.图片描述缓存"))      # 0 = 不限（不清理）
SHOT_LOCK = threading.Lock()

ASK_IMAGE = (
    "用中文说清这张图是什么、里面有什么。如果是表情包或梗图，就说它表达什么情绪或梗。别客套，别写「这张图片」，直接说内容。只输出这一句。"
)

ASK_PICTURE = (
    "这句话是你要发的一条动态，需要配一张插画：\n"
    "「%s」\n"
    "\n"
    "先把画面想清楚：谁、在哪、在做什么、手里拿着什么、什么表情、周围有什么东西。\n"
    "要求：\n"
    "1. 只写看得见的东西——抽象的话（比如「比你靠谱」）画不出来，换成具体的表情或动作；\n"
    "2. 主角是你自己时，外貌照这段写：%s\n"
    "2.5 背景/环境必须跟她此刻的处境一致（她说她在哪，画面就在哪；在此刻处境里出现的物件优先）：%s\n"
    "3. 只写画面里真正需要的角色和物件，**别自己加吉祥物、玩偶、挂饰、宠物、动物**（生图模型爱往画面里塞这些，塞了就变成莫名其妙的鱼和玩偶）；\n"
    "4. 只输出画面描述，不要解释、不要引号。"
)

def _desc_prompt():
    """看图那一句提示。"""
    return ASK_IMAGE


def _shot_cfg(key, default=None):
    try:
        img = cfg_get("网络梗库.image")
        value = img.get(key)
        return default if value is None or value == "" else value
    except Exception:                             # noqa: BLE001
        return default


def shot_enabled():
    return bool(_shot_cfg("describe", True))


def _cache_get(digest):
    with SHOT_LOCK:
        item = SHOT_CACHE.get(digest)
        if item:
            return item[1]
    return None


def _cache_put(digest, text):
    with SHOT_LOCK:
        SHOT_CACHE[digest] = (time.time(), text)
        while SHOT_CACHE_MAX and len(SHOT_CACHE) > SHOT_CACHE_MAX:
            SHOT_CACHE.pop(min(SHOT_CACHE, key=lambda k: SHOT_CACHE[k][0]), None)


def _shot_mime(raw):
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def describe_image(url):
    """一张图 → 一句描述；看不出来或接口失败返回空串。"""
    if not shot_enabled():
        return ""
    from channels.message_channel import _fetch_bytes, image_real_url   # 延迟导入，避免循环依赖
    real = image_real_url(url)
    raw = _fetch_bytes(real, float(_shot_cfg("desc_max_mb", 8) or 8))
    if not raw:
        # 以前直接 return，日志里一条 [看图] 都没有，图链路断了也没人知道
        log("[看图] 取图失败，跳过描述：%s" % str(real)[:80])
        return ""
    digest = hashlib.sha1(raw).hexdigest()
    cached = _cache_get(digest)
    if cached is not None:
        return cached

    # 看图可以单独配视觉模型/端点/密钥（desc_model / desc_base_url / desc_api_key）；
    # 任一项留空就沿用大脑的。当前大脑端点 zheguang 的 glm-5.3 系列不支持 vision，
    # 配一个支持视觉的端点即可看图，不用改大脑模型。
    key = str(_shot_cfg("desc_api_key", "") or CFG["模型"].get("api_key", "")).strip()
    if not key:
        return ""
    model = str(_shot_cfg("desc_model", "") or CFG["模型"]["model"])
    url_api = openai_chat_url(str(_shot_cfg("desc_base_url", "") or CFG["模型"]["base_url"]))
    effort = str(_shot_cfg("desc_effort", "low") or "")
    timeout = float(_shot_cfg("desc_timeout", 60) or 60)

    def _ask(maxtok):
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": _desc_prompt()},
                {"type": "image_url",
                 "image_url": {"url": "data:%s;base64,%s" % (
                     _shot_mime(raw), base64.b64encode(raw).decode())}}]}],
            "temperature": 0.2,
            "max_tokens": maxtok,   # 带思考的模型要留出推理空间，不然正文是空的
            "stream": False,
        }
        if effort:
            payload["effort"] = effort
        if str(_shot_cfg("desc_thinking", "disabled") or "").lower() == "disabled":
            payload["thinking"] = {"type": "disabled"}
        req = urllib.request.Request(
            url_api, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + key})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    # 带思考的模型（v4.1 这类）常把 token 全用在 reasoning 上，正文为空；
    # 基础预算给足，空了一次再翻倍重试。
    base_tok = int(_shot_cfg("desc_max_tokens", 1600) or 1600)
    try:
        data = _ask(base_tok)
        text = (data["choices"][0]["message"].get("content") or "").strip()
        if not text:
            data = _ask(int(base_tok * 1.6))
            text = (data["choices"][0]["message"].get("content") or "").strip()
        text = " ".join(text.split()).strip("\"'“”「」")[:int(_shot_cfg("desc_chars", 80) or 80)]
        if text:
            _cache_put(digest, text)
            log("[看图] %s → %s" % (model, text))
        else:
            log("[看图] 模型没给出描述（可能全用在思考上了）")
        return text
    except urllib.error.HTTPError as e:
        log("[看图] HTTP %s: %s" % (e.code, e.read().decode("utf-8", "replace")))
    except Exception as e:                        # noqa: BLE001
        log("[看图] 失败: %s" % e)
    return ""


def describe_images(urls, limit=None):
    """一组图 → 一组描述。最多看 limit 张（配置 image.max_per_msg）。"""
    if not urls:
        return []
    cap = int(limit or _shot_cfg("max_per_msg", 3) or 3)
    out = []
    for u in list(urls)[:cap]:
        text = describe_image(u)
        if text:
            out.append(text)
    return out


#### 生图 ####

def _draw_cfg(key, default=None):
    try:
        gen = cfg_get("网络梗库.image_gen")
        value = gen.get(key)
        return default if value is None or value == "" else value
    except Exception:                             # noqa: BLE001
        return default


def draw_enabled():
    return bool(_draw_cfg("enable", True))


def _draw_key():
    # 生图的 key 走密钥钩子（按功能名取，不用管它存哪）；没单独配就退回对话那把。
    from core.framework.secret import 取密钥
    key = 取密钥("生图")
    if not key:
        key = 取密钥("对话")
    return key


def _draw_ext(raw):
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    if raw[:2] == b"\xff\xd8":
        return ".jpg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return ".png"


DRAW_STYLE = ("light novel illustration style, clean lineart, cel shading, "
              "anime key visual, soft colors")


def picture_prompt(text, who=""):
    """把「要配图的那句话」翻成生图模型看得懂的画⾯描述。

    直接把这句抽象的话丢给生图模型，它只能瞎猜——"书摊淘到本破书，比你靠谱"
    画出来一条大肥鱼，就是这么来的。先让会说话的那个模型把画面想清楚：
    谁、在哪、在做什么、手里拿着什么、什么表情、周围有什么，再交给生图。
    """
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    look = str(CFG.get("外貌") or "").strip()
    # 她说自己在哪儿，画面就得在哪儿：不然"在集市淘旧书"画成白底，
    # 人设再细也还是假的（B 站那位做陪伴模型的说得很准：生活痕迹编不出来）
    try:
        from core.framework.runtime_state import scene_now
        scene = scene_now()
    except Exception:                             # noqa: BLE001
        scene = ""
    question = ASK_PICTURE % (text, look or "少女",
                              scene or "（就按这句话里写的地方画）")
    out = ""
    try:
        from core.framework.brain import llm_quick
        out = llm_quick(question, max_tokens=int(CFG["模型"]["max_tokens"]),
                             temperature=0.7)
        out = " ".join(str(out or "").split()).strip(' "「」')
    except Exception as e:                        # noqa: BLE001
        log("[配图] 画面描述没写出来（%s），退回原文" % e)
    if not out:
        return "插画风格，画面要贴这句话的意思：%s, %s" % (text, DRAW_STYLE)
    return "%s, %s" % (out, DRAW_STYLE)


def draw_generate(prompt, size=None, timeout=None):
    """画一张图。返回 (本地路径, 错误说明)，成功时错误为空串。"""
    prompt = " ".join(str(prompt or "").split())
    if not prompt:
        return "", "没给画什么"
    if not draw_enabled():
        return "", "生图没开（行为规则.yaml → image_gen.enable）"
    key = _draw_key()
    if not key:
        return "", "没配生图 key（数据/密钥配置.yaml 的 Bot生图 那段）"

    url = str(_draw_cfg("base_url", "https://sub.xkzil.cn/v1")).rstrip("/") + "/images/generations"
    payload = {
        "model": str(_draw_cfg("model", "gpt-image-2.6-flare")),
        "prompt": prompt,
        "n": 1,
        "size": size or str(_draw_cfg("size", "1024x1024")),
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(
                req, timeout=float(timeout or cfg_get("框架.超时.生图"))) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        log("[生图] HTTP %s: %s" % (e.code, body))
        return "", "生图接口返回 %s：%s" % (e.code, body)
    except Exception as e:                        # noqa: BLE001
        log("[生图] 失败: %s" % e)
        return "", "生图失败：%s" % e

    items = (data or {}).get("data") or []
    if not items:
        return "", "生图接口没返回图：%s" % json.dumps(data, ensure_ascii=False)
    item = items[0]

    raw = b""
    if item.get("b64_json"):
        try:
            raw = base64.b64decode(item["b64_json"])
        except Exception:                         # noqa: BLE001
            return "", "生图返回的 base64 解不开"
    elif item.get("url"):
        try:
            with urllib.request.urlopen(item["url"],
                                        timeout=float(cfg_get("框架.超时.接口长请求"))) as r:
                raw = r.read()
        except Exception as e:                    # noqa: BLE001
            return "", "图下载失败：%s" % e
    if not raw:
        return "", "生图没拿到图片数据"

    out_dir = media_dir("images")          # media/<机器人QQ>/Pictures
    path = os.path.join(out_dir, "ai-%s%s" % (
        time.strftime(TS_FILE), _draw_ext(raw)))
    with open(path, "wb") as f:
        f.write(raw)
    log("[生图] %s → %s（%d KB，%s）" % (
        prompt, os.path.basename(path), len(raw) // 1024,
        payload["model"]))
    return path, ""


#### 视频 ####

FFPROBE = "ffprobe"
FFMPEG = "ffmpeg"
TIMEOUT = int(cfg_get("框架.超时.视频解析"))


def _run(cmd):
    # ffmpeg/ffprobe 是外部可选命令（Win 上是 .exe、MAC 上可能在 /opt/homebrew/bin）：
    # 动态查 PATH，找不到就 None，由 available() 优雅降级
    if cmd and not shutil.which(cmd[0]):
        return None
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except FileNotFoundError:
        return None
    except Exception as e:                        # noqa: BLE001
        log("[视频] 命令失败: %s" % e)
        return None


def available():
    return _run([FFPROBE, "-version"]) is not None


def probe(path):
    """读视频头：时长/分辨率/有没有音轨。return None 表示读不出来。"""
    r = _run([FFPROBE, "-v", "quiet", "-print_format", "json",
              "-show_format", "-show_streams", path])
    if not r or r.returncode != 0 or not (r.stdout or "").strip():
        return None
    try:
        info = json.loads(r.stdout)
    except Exception:                             # noqa: BLE001
        return None
    fmt = info.get("format") or {}
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = any(s.get("codec_type") == "audio" for s in streams)
    try:
        duration = float(fmt.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return {
        "duration": duration,
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "codec": str(video.get("codec_name") or ""),
        "has_audio": audio,
        "size_mb": round(float(fmt.get("size") or 0) / 1048576.0, 2),
    }


def grab_frames(path, count=2):
    """抽关键画面存成图片，返回图片路径列表（抽不出来返回空表）。"""
    if not os.path.isfile(path):
        return []
    info = probe(path) or {}
    total = float(info.get("duration") or 0)
    # 有长度就在 20% / 60% 处取，短视频直接取开头
    points = [max(0.0, total * r) for r in (0.2, 0.6)] if total >= 3 else [0.0, 1.0]
    out_dir = media_dir("images")
    out = []
    for i, at in enumerate(points[:count], 1):
        target = os.path.join(out_dir, "vframe-%s-%d.jpg"
                              % (time.strftime(TS_FILE), i))
        r = _run([FFMPEG, "-y", "-ss", "%.2f" % at, "-i", path, "-frames:v", "1",
                  "-q:v", "4", target])
        if r and os.path.isfile(target) and os.path.getsize(target) > 0:
            out.append(target)
        elif os.path.isfile(target):
            try:
                os.remove(target)
            except OSError:
                pass
    return out


def describe_video(path, want_ocr=True, max_chars=160):
    """一句话说清这个视频是什么，供提示词用。读不出来也要说清「有个视频」。"""
    if not path:
        return ""
    head = "收到一个视频，已存到本机：%s" % path
    try:
        size_mb = round(os.path.getsize(path) / 1048576.0, 2)
    except OSError:
        size_mb = 0
    if not available():
        return "%s（%sMB，本机没装解析工具，看不到里面）" % (head, size_mb)

    info = probe(path) or {}
    bits = []
    if info.get("duration"):
        d = info["duration"]
        bits.append("时长 %.1f 秒" % d if d < 60 else "时长 %.0f 分 %.0f 秒" % (d // 60, d % 60))
    if info.get("width"):
        bits.append("%dx%d" % (info["width"], info["height"]))
    if info:
        bits.append("有声音" if info.get("has_audio") else "没声音")
    if not bits:
        bits.append("%sMB" % size_mb)

    text = ""
    if want_ocr:
        frames = grab_frames(path, count=2)
        if frames:
            try:
                from system.desktop import ocr_text
                got = [ocr_text(f, max_chars=200) for f in frames]
                text = " ".join(x for x in got if x)[:max_chars]
            except Exception as e:                # noqa: BLE001
                log("[视频] 抽帧认字失败: %s" % e)
        if frames:
            bits.append("抽了 %d 帧画面在 %s" % (len(frames), os.path.dirname(frames[0])))
    if text:
        bits.append("画面上的字：%s" % text)
    return "%s（%s）" % (head, "，".join(bits))


#### 语音（收到的） ####

def _silk毫秒(path):
    """SILK 帧数 → 毫秒（每帧 20ms）。不是 SILK / 读不了回 0。

    QQ 收到的语音其实是 SILK（后缀 .amr 是骗人的，头是 0x02 + "#!SILK_V3"）。
    这边不去引 pilk 的编译物，按同样的帧长表自己数一遍。
    """
    try:
        with open(path, "rb") as f:
            data = f.read(10)
            带标 = data.startswith(b"\x02")          # QQ 的 SILK 头前多一个 0x02
            魔 = data[1:] if 带标 else data
            if not 魔.startswith(b"#!SILK"):
                return 0
            f.seek(10 if 带标 else 9)
            帧 = 0
            while True:
                长 = f.read(2)
                if len(长) != 2:
                    break
                帧 += 1
                f.seek(f.tell() + 长[0] + 长[1] * 256)
            return 帧 * 20
    except OSError:
        return 0


def _语音转写反馈(平台, 说明):
    """把一次转写结果回传给平台适配（由平台自己决定要不要冷却），返回是否刚进冷却。"""
    try:
        from core.framework.caps import 取 as _平台取
        fn = _平台取(平台, "语音转写反馈")
        return bool(fn(说明)) if callable(fn) else False
    except Exception:                             # noqa: BLE001
        return False


def _语音转文字(message_id, 超时=20, 平台=""):
    """让协议端把这条语音转成字（pttTrans）。拿不到就回空串，不猜内容。

    转写是服务端异步推回来的（0x210/61），协议端 fetch_ptt_text 里在等，
    这边给足超时（默认 20 秒，客户端那头等 8 秒）；失败/没这动作都当没听到。
    成败都回传给平台适配：某平台权限被拒时由它自己冷却，公共层只按能力表办事。
    """
    if not message_id:
        return ""
    try:
        from channels.message_channel import onebot_api
        回 = onebot_api("fetch_ptt_text", timeout=int(超时), message_id=int(message_id))
    except Exception as e:                        # noqa: BLE001
        log("[语音] 转文字失败: %s" % e)
        说明 = str(e)
    else:
        if isinstance(回, dict) and 回.get("status") == "ok":
            文本 = str((回.get("data") or {}).get("text") or "").strip()
            if 文本:
                _语音转写反馈(平台, "")
                return 文本
            说明 = "转写结果没推回来（服务端没给文字）"
        else:
            说明 = ((回 or {}).get("message") if isinstance(回, dict) else "") or "协议端没给文字"
    if _语音转写反馈(平台, 说明):
        log("[语音] 转写暂时不可用，已暂停尝试，稍后自动恢复")
    else:
        log("[语音] 转文字没成: %s" % 说明)
    return ""


def describe_voice(paths, message_id=None, 平台=""):
    """收到的语音 → 一句话人话（时长 + 存哪了 + 说了什么），供提示词用。

    以前 对话流程 一直在 import 这个函数，但 媒体处理 里从来没写过 —— 真收到
    record 段也是 ImportError 被 except 吞掉。后来补了时长；现在（2026-12-17）
    语音转文字接通了：拿得到文字就原话给她看，拿不到就直说听不出内容，绝不瞎猜。
    """
    文本 = _语音转文字(message_id, 平台=平台) if message_id else ""
    句们 = []
    for 路 in (paths or []):
        毫秒 = _silk毫秒(路)
        if 毫秒:
            句们.append("收到一条 %.0f 秒的语音，已存到本机：%s" % (毫秒 / 1000.0, 路))
        else:
            句们.append("收到一条语音（读不出时长），已存到本机：%s" % 路)
    if not 句们:
        return ""
    尾 = ("；说的内容：%s" % 文本) if 文本 else "（转不成文字，听不出说的什么）"
    return "；".join(句们) + 尾


#### 看 B 站链接（走「连接」的哔哩哔哩协议端） ####

# 只留「认出这是不是 B 站链接」这一件事，取内容一律交给 通道/哔哩哔哩.py。
# 为什么不再自己抓：网页那套要 sessdata + wbi 签名，还动不动 -352；
# 而协议端拿的是**她自己那个号**看到的东西（详情、弹幕、互动状态），
# 用户 2026-11-23 明确要求：B 站的东西走连接，不要走网页或客户端。
BILI_RE = re.compile(
    r"(?:https?://)?(?:b23\.tv/[A-Za-z0-9]+"
    r"|(?:www\.|m\.)?bilibili\.com/video/(?:BV[A-Za-z0-9]{8,}|av\d+))")


# 同一个链接别一晚上解析八遍：她可能反复问"你看了吗"，每次重抓一遍是白等
BILI_CACHE = {}
BILI_CACHE_TTL = 6 * 3600


def _展开短链(link, timeout=6):
    """b23.tv 短链 → 真地址。只做一次跳转解析，不抓任何内容。"""
    if "b23.tv" not in link:
        return link
    try:
        req = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0 Chrome/120.0"},
                                     method="HEAD")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.geturl() or link
    except Exception as e:                        # noqa: BLE001
        log("[B站] 短链解析失败: %s" % e)
        return link


def bili_hint(text, max_chars=3000, timeout=8):
    """收到 B 站链接就"自己看一遍"：详情 + 一撮弹幕，压成一段人话。

    数据一律走 `通道/哔哩哔哩.py`（→ 连接那边的哔哩哔哩协议端）。
    拿不到就返回空串 —— 不告诉她"没看成"，免得又变成一句环境声明。
    """
    m = BILI_RE.search(str(text or ""))
    if not m:
        return ""
    link = m.group(0)
    if not link.lower().startswith("http"):
        link = "https://" + link
    hit = BILI_CACHE.get(link)
    if hit and time.time() - hit[1] < BILI_CACHE_TTL:
        return hit[0]
    url = _展开短链(link)
    mb = re.search(r"(BV[A-Za-z0-9]{8,})", url)
    ma = re.search(r"/video/av(\d+)", url)
    if mb:
        bv = mb.group(1)
    elif ma:
        bv = "av" + ma.group(1)
    else:
        return ""
    try:
        from channels import bilibili as _bili
        详 = _bili.看(bv, 弹幕条数=40)
        句 = _bili.说明(详)
    except Exception as e:                        # noqa: BLE001
        log("[B站] 走协议端看视频失败: %s" % e)
        return ""
    if not 句:
        return ""
    句 = 句[:max_chars]
    BILI_CACHE[link] = (句, time.time())
    return 句

#### 出声 ####

VOICE_DAY = {"date": "", "count": 0}


def _音频时长秒(path):
    """读 WAV 时长（秒）；不是标准 WAV 或读不了就返回 None（不拦）。"""
    try:
        with wave.open(path, "rb") as w:
            rate = w.getframerate()
            return (w.getnframes() / rate) if rate else None
    except Exception:                          # noqa: BLE001
        return None


def _语音时长上限(text):
    """按朗读字数估一个宽松的时长上限：正常中文约 0.2~0.3 秒/字，留到 0.45 秒/字。

    音色复刻（voiceclone）偶发采样跑飞：把一句话反复念成十几秒、甚至夹带哼哼怪声，
    时长会远超这个上限。用它当闸门，超了就丢弃重试，宁可少发也不发怪声。
    """
    return max(3.0, len((text or "").strip()) * 0.45)


def _tts_model(text, cfg):
    """调用 OpenAI 兼容的模型 TTS，返回本地音频路径；失败返回 None。

    统一约定：POST {base_url}/chat/completions，目标文本放 assistant，
    回包从 choices[0].message.audio.data 读取 base64 音频。不同厂商只要遵守
    这套请求/回包格式，就只需替换地址、模型、音色和风格配置。
    """
    from core.framework.secret import 取密钥
    key = 取密钥("语音")
    if not key:
        log("[语音] 没配语音模型 Key（数据/config/密钥配置.yaml 的 voice_key）")
        return None

    base = str(cfg.get("base_url") or "").strip().rstrip("/")
    model = str(cfg.get("model") or "").strip()
    voice = str(cfg.get("voice") or "").strip()
    style = str(cfg.get("style") or "").strip()
    ref = str(cfg.get("参考音频") or "").strip()
    audio_format = str(cfg.get("format") or "wav").strip().lower()
    if not base or not model:
        log("[语音] 模型 TTS 缺 base_url 或 model")
        return None
    if audio_format not in ("wav", "mp3", "ogg", "flac", "amr", "pcm16"):
        log("[语音] 模型 TTS 不支持音频格式：%s" % audio_format)
        return None
    # 音色复刻：参考音频是本地 wav/mp3 文件路径，读出来转 data URI 填进 audio.voice；
    # 相对路径按 行为规则.yaml 所在目录解析，绝对路径直接用。base64 后不得超 10MB。
    if ref:
        path = ref if os.path.isabs(ref) else os.path.join(os.path.dirname(BEHAVIOR_PATH), ref)
        if not os.path.isfile(path):
            log("[语音] 参考音频文件不存在：%s" % path)
            return None
        ext = os.path.splitext(path)[1].lower()
        mime = {".wav": "audio/wav", ".mp3": "audio/mpeg"}.get(ext)
        if not mime:
            log("[语音] 参考音频仅支持 wav/mp3：%s" % path)
            return None
        with open(path, "rb") as f:
            raw = f.read()
        if len(raw) > 7 * 1024 * 1024:
            log("[语音] 参考音频太大（base64 后超 10MB）：%s" % path)
            return None
        voice = "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii"))

    messages = []
    if style:
        messages.append({"role": "user", "content": style})
    messages.append({"role": "assistant", "content": text})
    audio = {"format": audio_format}
    if voice:
        audio["voice"] = voice
    payload = {"model": model, "messages": messages, "audio": audio, "stream": False}
    ext = ".pcm" if audio_format == "pcm16" else "." + audio_format
    上限秒 = _语音时长上限(text)
    for 次 in range(3):
        req = urllib.request.Request(
            openai_chat_url(base),
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + key,
                     "api-key": key})
        try:
            with urllib.request.urlopen(
                    req, timeout=float(cfg_get("框架.超时.语音合成"))) as r:
                data = json.loads(r.read().decode("utf-8", "replace") or "{}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            log("[语音] 模型 TTS HTTP %s: %s" % (e.code, detail[:400]))
            return None
        except Exception as e:                      # noqa: BLE001
            log("[语音] 模型 TTS 调用失败: %s" % e)
            return None

        try:
            b64 = ((((data.get("choices") or [{}])[0] or {}).get("message") or {})
                   .get("audio") or {}).get("data") or ""
        except Exception:                           # noqa: BLE001
            b64 = ""
        if not b64:
            log("[语音] 模型 TTS 没回音频: %s" % json.dumps(data, ensure_ascii=False)[:300])
            return None
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception as e:
            log("[语音] 模型 TTS 音频解不开: %s" % e)
            return None
        if not raw:
            log("[语音] 模型 TTS 回了空音频")
            return None

        out = os.path.join(media_dir("music"),
                           "qq-voice-%d-%d%s" % (int(time.time() * 1000), 次, ext))
        try:
            with open(out, "wb") as f:
                f.write(raw)
        except OSError as e:
            log("[语音] 写音频失败: %s" % e)
            return None
        秒 = _音频时长秒(out) if audio_format == "wav" else None
        if 秒 is not None and 秒 > 上限秒:
            # 复刻采样跑飞：一句话被反复念成十几秒、夹带哼哼怪声。
            # 时长明显超范围就删掉重来，最多 3 次，绝不把怪声发出去。
            try:
                os.remove(out)
            except OSError:
                pass
            log("[语音] 合成跑飞 %.1fs（上限 %.1fs），重来第 %d 次"
                % (秒, 上限秒, 次 + 1))
            continue
        return out
    log("[语音] 连续 3 次跑飞，本条不发语音")
    return None


def tts_say(text):
    """统一调用 OpenAI 兼容模型 TTS，返回音频路径；失败返回 None。"""
    cfg = cfg_get("框架.voice")
    out = _tts_model(text, cfg)
    if not out:
        return None
    VOICE_DAY["count"] = int(VOICE_DAY.get("count") or 0) + 1
    VOICE_LAST.append(out)
    while len(VOICE_LAST) > 10:
        old = VOICE_LAST.popleft()
        try:
            os.remove(old)
        except OSError:
            pass
    return out


def maybe_send_voice(kind, target_id, text):
    """要不要发语音由模型判断；群里默认不发（语音带不了 @）。

    语音是 record 段，只有真能发语音的端点才发。抖音/B站发不了语音——record
    段会被协议端丢掉（抖音 段们转纯文本 只认 text/image/face），发出去等于没发还报成功。
    按 can_send_record 真实能力判（B 站/抖音都是 False），拿不到能力就不发。
    """
    from channels.message_channel import 可发媒体
    if not 可发媒体("record"):
        return False          # 这个端点发不了语音，别发个空的还当成功
    cfg = cfg_get("框架.voice")
    if not cfg["enable"]:
        return False
    if kind == "group" and not cfg["allow_group"]:
        return False

    text = (text or "").strip()
    if not text or len(text) > int(cfg["max_chars"] or 40):
        return False

    # 每天最多发几条语音（确定性上限，不靠概率）
    today = time.strftime("%Y-%m-%d")
    if VOICE_DAY.get("date") != today:
        VOICE_DAY.update(date=today, count=0)
    if VOICE_DAY["count"] >= int(cfg["max_per_day"] or 3):
        return False

    from core.framework.model_judge import yes_no
    if not yes_no(
            "你刚要说的这句话：「%s」\n"
            "你平时几乎不发语音，打字才是常态；只有情绪特别浓、句子短、"
            "而且说出口明显比打字更有味道时才发。\n"
            "这次要发语音吗？多数时候答案应该是不要。" % text,
            tag="发语音"):
        return False

    audio = tts_say(text)
    if not audio:
        return False

    from channels.message_channel import onebot_api          # 延迟导入，避免循环依赖
    action = "send_private_msg" if kind == "private" else "send_group_msg"
    key = "user_id" if kind == "private" else "group_id"
    resp = onebot_api(action, **{key: target_id,
                                 "message": [{"type": "record",
                                              "data": {"file": "file://" + audio}}]})
    ok = bool(resp) and resp.get("status") == "ok"
    log("[语音] %s：%s" % ("已发送" if ok else "发送失败", text))
    return ok
