"""YAML / JSONL 往返读写与时间戳双向转换。

磁盘时间是 TS_FMT 可读字符串，内存是 epoch 浮点；转换只发生在这四个边界。
"""


import json
import os
import threading
import time

from ruamel.yaml import YAML

from core.framework.path import DATA_DIR, YAML_HEADERS
from core.framework.logger import log


_YAML = YAML()
_YAML.preserve_quotes = True
_YAML.allow_unicode = True
_YAML.width = 4096
_YAML.indent(mapping=2, sequence=4, offset=2)

TS_FMT = "%Y-%m-%d %H:%M:%S"
TS_FILE = "%Y-%m-%d_%H%M%S"   # 文件名专用（不能有空格和冒号）

# 时间字段：显式名单 + 统一后缀。新加时间字段就按这两条来，别造第三种写法。
TS_KEYS = frozenset({
    "ts", "since", "until", "created", "updated", "seen_user",
    "last_used", "last_send", "last_check", "last_sent", "last_ask",
    "last_private", "last_group", "last_group_mine", "last_qzone",
    "last_active", "last_talk", "last_play", "last_bot", "last_user",
    "last_summary",
    "last_bot_private", "last_outing", "last_live_event", "feel_tick",
    "last_bili_play", "last_douyin_play",
    # 自动维护状态文件里的时间键：以前没登记，写盘侧直接 time.time() 落成裸浮点，
    # 磁盘不可读、也游离在双向转换之外。登记后磁盘统一 TS_FMT，代码 float() 依旧拿到浮点。
    "梗库时间", "上次维护时间", "上次提炼",
    "born", "made", "due", "when",
    "qzone", "qzone_browse", "qzone_comment", "play", "signature", "backlog",
    "backlog_reply", "poke", "profile_like", "bili", "douyin",
})
TS_SUFFIXES = ("_at", "_ts", "_until")

def is_ts_key(key):
    """这个字段是不是时间戳。只看名字：名单命中，或以 _at / _ts / _until 结尾。"""
    k = str(key or "")
    return k in TS_KEYS or k.endswith(TS_SUFFIXES)

def ts_out(value):
    """内存 → 磁盘：浮点秒写成 TS_FMT。0/空保留 0，表示"没有发生过"。"""
    if value is None:
        return 0
    if isinstance(value, bool):
        raise ValueError("时间字段不该是布尔值：%r" % (value,))
    if isinstance(value, str):
        # 已经是 TS_FMT 格式的字符串（yaml_dump 半途崩溃后内存里可能留字符串），原样写回
        text = value.strip()
        if not text:
            return 0
        try:
            time.strptime(text, TS_FMT)
            return text          # 已是正确格式，不用再转
        except ValueError:
            pass
        try:
            v = float(text)      # 数字字符串（如 "1734000000.0"）→ 按 epoch 处理
        except ValueError:
            log("[时间] ts_out 收到非时间值 %r，按 0 处理" % (value,))
            return 0
    else:
        v = float(value)
    if v <= 0:
        return 0
    # 只有 epoch 秒才转成可读时间。同名键在别处可能是计数/概率（如
    # 自动状态.yaml 的 today.counts.qzone: 1），小数字原样写回，别毁成 1970 年。
    if v < 1e9:
        return value
    return time.strftime(TS_FMT, time.localtime(v))

def ts_in(value, key="", src=""):
    """磁盘 → 内存：只认 TS_FMT 一种写法，返回浮点秒。

    空值当"没有"。别的写法记一行日志按 0 处理——不猜，但也不能因为一个字段
    写坏就让整张卡读不出来（全局状态读不出来＝主动消息冷却全丢）。
    """
    where = ("%s%s" % (src + " " if src else "", ("字段 %s" % key) if key else "")).strip()
    if value is None:
        return 0.0
    if isinstance(value, bool):
        raise ValueError("时间字段不该是布尔值：%r" % (value,))
    if isinstance(value, (int, float)):
        if value == 0:
            return 0.0
        # 合法 epoch 秒（2001~2096）：已经是内存里的浮点秒，幂等返回。
        # 并发写盘时 _global_save / yaml_dump 的 out/in 会交叉碰到同一份对象，
        # 这里若报"裸数字"并归零，既刷屏又抹掉真实时间（待回复队列的 ts 被清零）。
        if 1e9 <= float(value) <= 4e9:
            return float(value)
        # 别的小数字（如 today.counts.qzone: 1、group_at: 1.0）是同名计数/概率，
        # 不是时间：原样返回，既不归零也不刷屏。
        return float(value)
    text = str(value).strip()
    if not text:
        return 0.0
    try:
        return time.mktime(time.strptime(text, TS_FMT))
    except ValueError:
        # 一个字段写坏了不该让整张卡读不出来（记忆卡读不出来＝她当场失忆）。
        # 记一行，按"没有发生"处理；需要它的地方（如记忆的 due_at）会自己重算。
        log("[时间] 这个时间写法不对，按空处理：%r（只认 %r）" % (text, TS_FMT))
        return 0.0

def _ts_walk(node, mode, key="", src=""):
    """把一棵 YAML/JSON 树里的时间字段双向转换（就地改）。

    mode="in" ：TS_FMT 字符串 → 浮点；mode="out"：浮点 → TS_FMT。
    只有名字像时间的字段才动，其它值（计数、QQ 号、文件大小）原样不动。
    """
    if isinstance(node, dict):
        for k in list(node.keys()):
            node[k] = _ts_walk(node[k], mode, str(k), src)
        return node
    if isinstance(node, list):
        return [_ts_walk(x, mode, key, src) for x in node]
    if not is_ts_key(key):
        return node
    # 小数字是计数/概率/0（如 today.counts.qzone: 1、gate_chance.group_at: 1.0），
    # 不是 epoch 秒：原样返回，保持 int/float 原类型，既不转换也不报警。
    if isinstance(node, (int, float)) and not isinstance(node, bool) and abs(node) < 1e9:
        return node
    return ts_in(node, key, src) if mode == "in" else ts_out(node)

def _is_state_file(path):
    """要不要做时间戳双向转换。

    判据是"在不在账号目录里"：账号目录下的 YAML/流水都是程序维护的，
    里面的时间戳一律按可读时间存、按浮点读。机器级的 数据/*.yaml 是人手写的，不碰。
    """
    full = os.path.abspath(str(path))
    try:
        return full.startswith(DATA_DIR + os.sep)
    except Exception:                             # noqa: BLE001
        return False

def yaml_load(path, default=None):
    """读 YAML；文件不存在或损坏时返回 default。"""
    try:
        with _YAML_LOCK, open(path, "r", encoding="utf-8") as f:
            data = _YAML.load(f)
        if data is None:
            return default
        if _is_state_file(path):
            try:
                data = _ts_walk(data, "in", src=os.path.basename(path))       # TS_FMT → epoch 浮点
            except ValueError as e:
                raise ValueError("%s：%s（从旧备份恢复的文件，需要先把时间"
                                 "改成这种写法）" % (os.path.basename(path), e)) from None
        return data
    except FileNotFoundError:
        return default
    except Exception as e:
        log("读取 %s 失败: %s" % (os.path.basename(path), e))
        return default

_YAML_LOCK = threading.RLock()      # ruamel 的 YAML 实例不是线程安全的，_YAML 是共享的

def yaml_dump(path, data):
    """原子写 YAML。data 若是 yaml_load 出来的对象，原有注释会一起写回。

    需要串行：多个后台线程（问候/自动任务/消息处理）会同时写不同文件，
    共用一个 YAML 实例时，ruamel 内部状态会互相踩，报「I/O operation on closed file」，
    结果就是这次写盘失败、状态没落盘（比如饭点问候每 30 秒重发一次）。
    """
    tmp = "%s.tmp.%d.%d" % (path, os.getpid(), threading.get_ident())
    flipped = False
    try:
        if _is_state_file(path):
            # 只把"写出去的样子"改成可读时间。_ts_walk 是就地改的，
            # 不还原就等于把内存里的浮点也换成了字符串——下一个 float() 当场崩。
            data = _ts_walk(data, "out")          # epoch 浮点 → 可读时间
            flipped = True
        with _YAML_LOCK:
            with open(tmp, "w", encoding="utf-8") as f:
                head = YAML_HEADERS.get(os.path.basename(path))
                if head and hasattr(data, "yaml_set_start_comment"):
                    data.yaml_set_start_comment(head)      # 覆盖式写入，不会重复
                elif head:
                    for ln in head.split("\n"):
                        f.write("# " + ln + "\n")
                _YAML.dump(data, f)
        os.replace(tmp, path)
        return True
    except Exception as e:
        log("写入 %s 失败: %s" % (os.path.basename(path), e))
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
    finally:
        if flipped:
            # 还原内存里的时间字段为浮点，否则下次 yaml_dump 再 _ts_walk("out") 就拿字符串崩
            try:
                _ts_walk(data, "in", src=os.path.basename(path))
            except Exception:                          # noqa: BLE001
                pass

_JSONL_LOCK = threading.Lock()

def jsonl_read(path):
    """读流水，时间字段解析成浮点。坏行跳过。

    流水是追加写的，进程被杀可能留下半行；半行不该毁掉整份，
    但也不能像以前那样各自用 json.loads 拼——时间怎么转就看谁写的了。
    """
    out = []
    if not os.path.exists(path):
        return out
    with _JSONL_LOCK:
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = f.readlines()
        except Exception as e:                    # noqa: BLE001
            log("读取 %s 失败: %s" % (os.path.basename(path), e))
            return out
    for n, line in enumerate(raw, 1):
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
            if isinstance(rec, dict):
                _ts_walk(rec, "in", src=os.path.basename(path))
        except Exception as e:                    # noqa: BLE001
            log("[流水] %s 第 %d 行读不了，跳过（%s）" % (
                os.path.basename(path), n, str(e)))
            continue
        out.append(rec)
    return out

def jsonl_append(path, rec):
    """追加一条流水：时间字段写成 TS_FMT，中文不转义。"""
    item = _ts_walk(dict(rec), "out")
    line = json.dumps(item, ensure_ascii=False)
    with _JSONL_LOCK:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return True

def yaml_write_raw(path, text):
    """AI 直接产出的带注释 YAML：原样落盘，不经过 yaml.dump。"""
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        os.replace(tmp, path)
        return True
    except Exception as e:
        log("写入 %s 失败: %s" % (os.path.basename(path), e))
        return False
