"""表情包插件：自己的本地图库，自己攒、自己挑。

两件事：
  收藏 —— 别人在群里/私聊发来的图，看着像表情包又感兴趣的，存进 素材/表情包库；
         不依赖在线图源，来源就是平时聊天里看见的图。
  发送 —— 从库里挑一张，要不要发由模型决定，问它的时候把刚说的话也带上。

与协议层的唯一耦合是「发送图片」这个动作，所以 onebot_api 延迟导入，
插件本身可以单独测试（只依赖 运行状态 的配置与日志）。
"""

import hashlib
import os
import random
import re
import time

from 核心.框架.运行状态 import  机器根, STICKER_LAST, _data_path, log, yaml_dump, yaml_load, cfg_get

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")
STICKER_STATE_PATH = _data_path("表情状态.yaml")
LIB_PREFIX = "qq-"              # 她收藏的图都用这个前缀，方便和手放进去的图区分


def _cfg(key, default=None):
    return cfg_get("网络梗库.sticker").get(key, default)


def sticker_dir():
    """表情包目录：配置留空时用 <项目>/素材/表情包库，相对路径按项目根解析。"""
    cfg = cfg_get("网络梗库.sticker")
    path = cfg["dir"] or os.path.join("数据", "素材", "表情包库")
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
            from 核心.框架.模型判断 import yes_no
            q = ("别人（%s）发来一张小图当表情用，附图前的文字是「%s」。"
                 "你想把这张图存进自己的表情库吗？觉得有意思、以后用得上才存。"
                 % (sender or "群友", str(context).replace("\n", " ")))
            if not yes_no(q, default=False, tag="存表情"):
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
            from 核心.框架.媒体处理 import describe_image      # 延迟导入，避免循环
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
    from 核心.框架.媒体处理 import describe_image          # 延迟导入，避免循环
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


def maybe_send_sticker(kind, target_id, reply=""):
    """问一次模型要不要配表情；不发时静默返回 False。

    先过三道闸：开关、库里有图、距上次发表情的间隔 —— 都过了才问模型，
    免得每条消息都白花一次判断请求。
    """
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

    from 核心.框架.模型判断 import yes_no
    q = ("你刚在%s里回了对方一句：「%s」。现在考虑再补一张表情包。"
         "合适（情绪到位、想损人、或者话已经说满了）才发，一句话配一张就够，别每次都发。"
         % ("群" if kind == "group" else "私聊", str(reply).replace("\n", " ")))
    if not yes_no(q, default=False, tag="发表情"):
        return False

    path = pick_for(reply, files)          # 按话题挑，挑不出再随机
    mark_used(path)

    from 通道.消息通道 import onebot_api          # 延迟导入，避免循环依赖
    action = "send_private_msg" if kind == "private" else "send_group_msg"
    key = "user_id" if kind == "private" else "group_id"
    resp = onebot_api(action, **{key: target_id,
                                 "message": [{"type": "image",
                                              "data": {"file": "file://" + path}}]})
    ok = bool(resp) and resp.get("status") == "ok"
    log("[表情] %s %s" % (os.path.basename(path), "已发送" if ok else "发送失败"))
    return ok
