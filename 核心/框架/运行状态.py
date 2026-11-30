"""全局运行状态与基础设施：路径、配置、日志、YAML 往返读写、会话与各类共享状态。

其他模块只从这里取「状态」，不在这里写业务逻辑，避免循环依赖。
"""

import json
import os
import random
import re
import shutil
import sys
import threading
import time
from collections import OrderedDict, deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ruamel.yaml import YAML

# 机器人根在哪：启动时自己往上找「机器/」那一层，不靠数 dirname 层数
# 读空气的提示词。6 个 %s 位按「现场 → 自己刚说了什么 → 节奏 → 重点提醒 → 语气/梗规则」排：
#   1. busy_note    —— 忙不忙
#   2. ctx          —— 最近群聊（已带「@某人」标注）
#   3. self_note    —— 她自己刚在群里说过什么（不是 pace，是"上下文里没有我：那段"）
#   4. pace_note    —— 说多不多、刚说完没有
#   5. focus_note   —— 重点提醒（@ 谁、引用了谁、是不是在催她）—— 单列一档
#   6. rules        —— group_tone / unknown_slang 规则
# 以前所有 hint 全堆在最后一位里，语义搅在一起，模型看到"@ 别人"也会被"管理员发来的"
# 这种口吻盖过去。现在分开摆，模型照着现场一条条掂量。
ASK_INTERJECT = (
    "这是 QQ 群的最近聊天，你在群里，叫伊蕾娜。%s\n"
    "\n"
    "%s\n"
    "\n"
    "现在轮到你决定要不要说话。\n"
    "%s"
    "%s"
    "你是那种嘴上不让人、好奇心重、爱钱、爱吐槽的人：有人聊游戏、吃的、钱、旅途见闻，有人吹牛、有人被怼、有人问事、有人说傻话，你会想接一句。\n"
    "但群里是大家聊天，不是你在答话：绝大多数时候你都在听；别人互相聊得正欢，你插一句反而打扰。\n"
    "判断要不要开口**之前先看清楚：这条是谁说的、@ 的是谁、引用的是谁的话**——\n"
    "@ 别人不是在叫你；引用了你的话也不一定是在问你；别人互相聊得好好的，你更不用插。\n"
    "这几种情况你懒得开口：整屏表情包、复读刷屏、你完全看不懂他们在说什么；还有别人在讲自己的私事（家里、感情、身体、钱上的难处）——这种时候插嘴很讨人厌，别接。\n"
    "带「我：」的是你自己刚说的话——同一个话题你已经说过了就别再重复，除非有人明确问你。\n"
    "看不懂的梗、黑话、谐音、表情代称（「福利机」「🐔」「符离集」这种），别硬接也别猜，回「不接」最省事。\n"
    "真想插一句就说得随意点，别端着，也别长篇大论。\n"
    "\n"
    "现场提示：\n"
    "%s"
    "%s\n"
    "想说话就回「接」，不想说就回「不接」。只回两个字。"
)

ASK_JEALOUS = (
    "老主顾在私聊里晾了你%s没回音，你却在群里看到他还在说话（他上次在群里说话是%s）。\n"
    "你自己就在这个群里，群里这些人也都在看着——\n"
    "用一句傲娇、带刺的话当众丢给他，别求他，也别装可怜；别提「私聊」「截图」「分钟」这种字眼，就像随口损他一句。%s\n"
    "（上次这么抓包是%s；你刚抓过的话，掂量一下还要不要再来一次。）%s"
)

ASK_WOKEN = (
    "你正睡着，被消息吵醒，很不耐烦。对方发来的是「%s」。\n"
    "抱怨一句，然后继续睡。说时间就照大概说「大半夜的」「这么晚」，"
    "别说几点几分——真人半夜被吵醒不会报分钟数。"
)

ASK_WOKEN_ANGRY = (
    "你睡到一半被吵醒，气还没消。冷冷地噎回去。"
    "说时间就照大概说「大半夜的」「这么晚」，别说几点几分。"
)

ASK_BUSY = (
    "你手头正忙（正在「%s」）。对方发来「%s」。忙的时候你怎么回？"
)

def _find_src():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "机器":
            return p
        parent = os.path.dirname(p)
        if parent == p:                       # 到顶了，退回常见布局
            return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        p = parent


# 顶层只有两块（2026-11-23）：连接/ 管「怎么连上 QQ」，机器/ 管「机器人自己」。
#   机器/  机器人本体：启动入口.py · 核心/ 通道/ 系统/ · 控制台/ · 数据/ 日志/ 媒体/ 素材/
#   连接/  桥：人格/ QQ/ OneBot/ 面板/  + 连接侧的文档
#   备份/  两边的历史快照，刻意留在顶层（它是「别处」的副本，不属于任何一边）
SRC_DIR = _find_src()                       # <Bot>/机器
机器根 = SRC_DIR                             # 机器人本体（代码 + 数据 + 素材）
仓库根 = os.path.dirname(SRC_DIR)            # <Bot>（它旁边还住着 连接/ 和 备份/）
PROJECT_ROOT = 机器根                         # 老名字，等同 机器根；新代码用 机器根

BASE = SRC_DIR                                              # <Bot>/机器

VENDOR_DIR = os.path.join(仓库根, "vendor")
if VENDOR_DIR not in sys.path:
    sys.path.insert(0, VENDOR_DIR)

# 目录分工（2026-11-23）：**一个人格一个进程**，人格级的东西全跟着人格目录走。
#   机器/数据/                  机器级（几个人格共用）：密钥配置.yaml、参数配置.yaml、
#                          通用规则.yaml、软件清单.yaml、学习经验.yaml
#   机器/数据/<人格>/       一个人格 = 一个「她」：记忆、日记、人设、情绪、日程、对话，
#                          外加**她自己的 网络配置.yaml**（监听口 + 端点表）
#                          一个人格可以有多个号（小号、大号都是她），共用这一份记忆
#   机器/媒体/<号>/         那个号收到的图片/文档/音乐/视频/语音
#   机器/ 代码（核心/ 通道/ 系统/ 启动入口.py）· 控制台/ · 日志/ · 素材/表情包
CONFIG_DIR = os.environ.get("QQBOT_DATA_DIR") or os.path.join(机器根, "数据")
ASSETS_DIR = os.path.join(机器根, "素材")
MEDIA_ROOT = os.path.join(机器根, "媒体")
LOG_DIR = os.path.join(机器根, "日志")


# 机器人这一侧**只认 OneBot**：一组端点、一个自己 QQ 号，全在 网络配置.yaml 里。
# 端点表里一个号一段（谁投递进来就用谁的地址回话）；底下是自研的、NapCat、还是别家
# 什么协议端，一律不知道 —— 它只问「端点回不回话」。
# （以前这里会去找 NapCat/ 和 SnowLuma-*/ 目录、读它们的 release.json、探 node 版本：
#  那是协议端自己的实现细节，机器人一旦知道这些，换一个协议端就得改机器人。）


def _拆地址(地址):
    """'http://127.0.0.1:3000' → ('127.0.0.1', 3000)；拆不出来给 ("", 0)。"""
    from urllib.parse import urlparse as _u
    文 = str(地址 or "").strip()
    if not 文:
        return "", 0
    try:
        u = _u(文 if "//" in 文 else "http://" + 文)
        return (u.hostname or ""), int(u.port or (443 if u.scheme == "https" else 80))
    except Exception:                             # noqa: BLE001
        return "", 0


def endpoint_alive(号=""):
    """这个号的端点在不在听。只探 TCP，不发请求（启动时别拖慢）。"""
    import socket
    条 = 端点(号)
    if not 条:
        return False
    主机, 端口 = _拆地址(条.get("url"))
    if not 主机 or not 端口:
        return False
    try:
        socket.create_connection((主机, 端口), timeout=1.0).close()
        return True
    except Exception:                             # noqa: BLE001
        return False


def endpoint_summary():
    """启动日志用的摘要：**一个号一段**。

    以前多号混成一行，两个号只有一个在跳的时候，看日志的人分不出是谁掉了。
    """
    表 = 端点表()
    if not 表:
        return "没配端点（网络配置.yaml 里既没有 端点: 也没有 onebot_url）"
    片 = []
    for 条 in 表:
        片.append("%s %s" % (
            条["uin"] or "?",
            (条["url"] or "没配地址")
            + ("（在听）" if endpoint_alive(条["uin"]) else "（没在听，等它起来）")))
    return "%d 个端点 | %s" % (len(表), " · ".join(片))


def _网络配置在哪(人=""):
    """这个人格的网络配置在哪：数据/<人格>/网络配置.yaml；没有就看老的 数据/ 那份。

    只回答「在哪」，**不搬迁**（搬迁在 _人格配置路径() 里做一次，别两处都动手）。
    """
    新 = os.path.join(CONFIG_DIR, str(人), "网络配置.yaml") if 人 else ""
    if 新 and os.path.exists(新):
        return 新
    旧 = os.path.join(CONFIG_DIR, "网络配置.yaml")
    return 旧 if os.path.exists(旧) else (新 or 旧)


def _读平铺yaml(路径):
    """只认 `键: 值`（`#` 后面是注释，缩进行与列表项不管）。

    认人格、认端口用，不想为这点事引 yaml；层叠结构（端点:）由 端点表() 用真 yaml 读。
    """
    出 = {}
    try:
        with open(路径, encoding="utf-8") as f:
            for 行 in f:
                行 = 行.split("#")[0].rstrip()
                if not 行.strip() or ":" not in 行 or 行[:1] in (" ", "\t", "-"):
                    continue
                k, _, v = 行.partition(":")
                出[k.strip()] = v.strip().strip("'\"")
    except OSError:
        pass
    return 出


def _detect_人格():
    """这个进程伺候哪个人格 —— **一个人格一个进程**，人格由启动参数定。

    顺序：QQBOT_人格（启动入口 --人格 设的环境）→ 老位置 数据/网络配置.yaml 里写的
    人格 → 数据/ 下第一个「长过数据」的目录（有 记忆/ 或 配置/）。
    以前「现在是谁」是从数据目录里猜的，一台机器只能跑一个她；改成进程级之后，
    几个人格可以各跑各的，各写各的 数据/<人格>/。
    """
    名 = str(os.environ.get("QQBOT_人格") or "").strip()
    if 名:
        return 名
    老 = _读平铺yaml(os.path.join(CONFIG_DIR, "网络配置.yaml"))
    r = str(老.get("人格") or 老.get("role") or "").strip()
    if r:
        return r
    try:
        for name in sorted(os.listdir(CONFIG_DIR)):
            p = os.path.join(CONFIG_DIR, name)
            if not os.path.isdir(p) or name.startswith((".", "_")):
                continue
            if os.path.isdir(os.path.join(p, "记忆")) or os.path.isdir(os.path.join(p, "配置")):
                return name
    except Exception:
        pass
    return "默认"


人格 = _detect_人格()                                 # 人格名 = 数据/ 下的目录名
DATA_DIR = os.path.join(CONFIG_DIR, 人格)             # 这个人格的数据目录


for _d in (CONFIG_DIR, DATA_DIR, ASSETS_DIR, MEDIA_ROOT, LOG_DIR):
    try:
        os.makedirs(_d, exist_ok=True)
    except Exception:
        pass


def _clean_stale_tmp(max_age=60):
    """启动时清掉上次异常退出留下的半成品（*.tmp / *.tmp.<pid>.<tid>）。

    .tmp 只是原子写的中间态，正常写完就被 os.replace 换走了；
    出现在目录里说明那一轮写盘失败了，内容只有表头，没有任何用。
    """
    now = time.time()
    removed = 0
    dirs = [CONFIG_DIR, DATA_DIR]
    # 卡都放在账号目录的子目录里（配置/流水），清理要扫到里面去。
    # 这里写死字面量：本函数在模块导入早期就被调用，那时 SUBDIR_* 还没定义。
    for name in ("配置", os.path.join("配置", "自动维护"),
                 os.path.join("配置", "人工维护"), "流水"):
        dirs.append(os.path.join(DATA_DIR, name))
    for directory in dirs:
        try:
            names = os.listdir(directory)
        except Exception:
            continue
        for name in names:
            if ".tmp" not in name:
                continue
            path = os.path.join(directory, name)
            try:
                if not os.path.isfile(path):
                    continue
                if now - os.path.getmtime(path) < max_age:
                    continue
                os.remove(path)
                removed += 1
            except Exception:
                pass
    return removed


_STALE_TMP = _clean_stale_tmp()      # 启动时顺手清掉上次留下的 .tmp 半成品


# 目录分工（2026-11-23 收口）：**数据/ 里只有「她」**。
#   数据/<人格>/配置/人工维护/   人一条条挑的：人设、行为规则、模型
#   数据/<人格>/配置/自动维护/   程序自己写的状态卡：情绪、日程、目的、学习…
#   数据/<人格>/记忆|对话|流水|缓存/
# 协议端自己的缓存（uid 表、名单快照）**不在这里**：那是连接的事，
# 在 连接/人格/<人格>/<软件>/<uin>/运行时/ 下。机器人连「有几个号」都不该知道。
SUBDIR_YAML = "配置"
SUBDIR_STREAM = "流水"
# 配置目录再分两层：程序自己会改写的是「自动维护」，只由人改的是「人工维护」。
# 判据就是每张卡第一行的头注释（YAML_HEADERS 里写着 自动维护：是 / 否）。
SUBDIR_AUTO = "自动维护"
SUBDIR_MANUAL = "人工维护"

# 目录型的归到自动维护（原稿是程序写的）
AUTO_DIRS = ("日记原稿",)


def account_dir(kind=SUBDIR_YAML, 基=None):
    """人格数据目录下的一级目录；不是 yaml/stream 就返回根，别乱造。"""
    根 = 基 or DATA_DIR
    sub = kind if kind in (SUBDIR_YAML, SUBDIR_STREAM) else ""
    path = os.path.join(根, sub) if sub else 根
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:                             # noqa: BLE001
        pass
    return path


def card_kind(name):
    """这张卡归哪一类：auto（自动维护）/ manual（人工维护）/ 空（不认识）。"""
    name = str(name)
    head = YAML_HEADERS.get(os.path.basename(name)) or ""
    if "自动维护：是" in head:
        return SUBDIR_AUTO
    if "自动维护：否" in head:
        return SUBDIR_MANUAL
    if os.path.basename(name) in AUTO_DIRS:
        return SUBDIR_AUTO
    return ""


def _find_card(name):
    """在 配置/自动维护、配置/人工维护、配置/（老位置）里找这张卡，返回现成的那个。"""
    base = account_dir(SUBDIR_YAML)
    for sub in (SUBDIR_AUTO, SUBDIR_MANUAL, ""):
        p = os.path.join(base, sub, name) if sub else os.path.join(base, name)
        if os.path.exists(p):
            return p
    return ""


# 数据按"是什么"分目录，不按扩展名猜：
#   配置/   人改的卡（人工维护）＋ 程序改写的状态卡（自动维护）
#   记忆/   记忆卡片、日记卡片、日记原稿
#   对话/   上下文（她参与的轮次）、全量记录（每条消息）
#   缓存/   可从上面重建的东西：记忆向量、群近况
#   流水/   只增不改的审计流水（记忆账本）
DIR_BY_NAME = {
    # 记忆：关于人与事的长期东西
    "记忆卡片.yaml": "记忆", "日记卡片.yaml": "记忆", "日记原稿": "记忆",
    # 对话：群聊归群聊、私聊归私聊
    "群聊记录.jsonl": "对话", "私聊记录.jsonl": "对话",     # 她参与的轮次（喂模型用）
    "群聊全档.jsonl": "对话", "私聊全档.jsonl": "对话",     # 每条消息（档案用）
    # 缓存：都能从上面重建
    "记忆向量.json": "缓存",
}
# 老名字 → 新名字（历史遗留，读到旧名自动换成新的）
NEW_NAME = {
    "会话流水.jsonl": "私聊记录.jsonl",     # 老的单文件，迁移时按 k 拆开
    "上下文.jsonl": "私聊记录.jsonl",
    "聊天记录.jsonl": "私聊全档.jsonl",
    "全量记录.jsonl": "私聊全档.jsonl",
    # 摘要类文件已经取消（对话本身就是记忆的 S0 原料，不另存摘要）；
    # 老文件若还在，迁移时直接删。
    "情境摘要.yaml": "__delete__",
    "上下文摘要.yaml": "__delete__",
    "摘要卡片.yaml": "__delete__",
    "对话摘要.yaml": "__delete__",
    "群聊近况.yaml": "群聊全档.jsonl",     # 群近况不再单独存，开机从群聊全档重建
    "群近况.yaml": "群聊全档.jsonl",
}


def _data_path(name):
    """本账号的数据文件，按格式和归属落到对应目录。

    yaml/yml → 归属目录/配置/自动维护/ 或 配置/人工维护/（看头注释）
    jsonl/json → 归属目录/流水/
    归属目录 = 数据/本体/（在 本体名录 里）或 数据/<QQ>/（其余）
    目录（无扩展名）→ 同 yaml 规则
    """
    name = NEW_NAME.get(str(name), str(name))
    基 = DATA_DIR
    if name == "__delete__":
        return os.path.join(DATA_DIR, "__deleted__")
    folder = DIR_BY_NAME.get(name)
    if folder:
        path = os.path.join(基, folder, name)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
        except Exception:                          # noqa: BLE001
            pass
        return path
    if name.endswith((".yaml", ".yml")) or not os.path.splitext(name)[1]:
        found = _find_card(name)
        if found:
            return found                       # 老位置或已归类，就用现成的
        kind = card_kind(name)
        base = account_dir(SUBDIR_YAML, 基)
        if kind:
            path = os.path.join(base, kind, name)
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
            except Exception:                  # noqa: BLE001
                pass
            return path
        return os.path.join(base, name)        # 不认识的还放原处，别乱归
    if name.endswith((".jsonl", ".json")):
        return os.path.join(account_dir(SUBDIR_STREAM, 基), name)
    return os.path.join(account_dir("", 基), name)


def _early_log(msg):
    """在 log() 还没定义的时候也能说话（分类迁移要在配置加载之前跑）。"""
    try:
        log(msg)
    except Exception:                             # noqa: BLE001
        print(msg, flush=True)


def migrate_card_split():
    """把 配置/ 根下的卡按「自动维护 / 人工维护」搬进子目录。只搬一次，幂等。"""
    moved = []
    base = account_dir(SUBDIR_YAML)
    try:
        for name in sorted(os.listdir(base)):
            src = os.path.join(base, name)
            if os.path.isdir(src):
                if name in AUTO_DIRS:
                    dst = os.path.join(base, SUBDIR_AUTO, name)
                    if not os.path.exists(dst):
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        os.replace(src, dst)
                        moved.append(name + "/ → 自动维护/")
                continue
            kind = card_kind(name)
            if not kind:
                continue
            dst = os.path.join(base, kind, name)
            if os.path.exists(dst):
                # 两边都有：老进程可能又在根目录写了一份更新的（换分类那会儿正好在跑），
                # 谁的修改时间新就用谁，另一份删掉，别留双胞胎
                try:
                    if os.path.getmtime(src) > os.path.getmtime(dst):
                        os.replace(src, dst)
                        moved.append("%s → %s/（根目录那份更新，已覆盖）" % (name, kind))
                    else:
                        os.remove(src)
                        moved.append("%s（根目录旧副本已删）" % name)
                except Exception as e:             # noqa: BLE001
                    _early_log("[目录] 处理重复 %s 失败: %s" % (name, e))
                continue
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.replace(src, dst)
                moved.append("%s → %s/" % (name, kind))
            except Exception as e:             # noqa: BLE001
                _early_log("[目录] 搬 %s 失败: %s" % (name, e))
    except Exception as e:                       # noqa: BLE001
        _early_log("[目录] 卡分类失败: %s" % e)
    if moved:
        _early_log("[目录] 配置已按自动/人工维护分类：%s" % "；".join(moved))
    return moved


def _split_jsonl(src, dst_parts, key_fn):
    """把一个 jsonl 按 key_fn 拆成两个（群聊/私聊）。返回搬了多少行。"""
    if not os.path.exists(src):
        return 0
    buckets = {"group": [], "private": []}
    for rec in jsonl_read(src):
        if not isinstance(rec, dict):
            continue
        buckets[key_fn(rec) or "private"].append(rec)
    n = 0
    for kind, rows in buckets.items():
        dst = os.path.join(DATA_DIR, dst_parts[0], dst_parts[1][kind])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "a", encoding="utf-8") as f:
            for rec in rows:
                # jsonl_read 读进来时把 ts 转成了浮点，写回磁盘必须还原成可读时间，
                # 否则这一行下次读不出来（"读到了数字"就是这么来的）
                if isinstance(rec.get("ts"), (int, float)):
                    rec = dict(rec)
                    rec["ts"] = ts_out(rec["ts"])
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n += 1
    try:
        os.remove(src)
    except Exception:                              # noqa: BLE001
        pass
    return n


def migrate_files():
    """把散在各处的文件按用途归位、按群聊/私聊拆开（幂等）。"""
    base = DATA_DIR
    moved = []
    # 2) 老的全量记录 → 对话/群聊全档 + 私聊全档（按 kind 拆）
    for old in (("流水", "聊天记录.jsonl"), ("对话", "全量记录.jsonl")):
        src = os.path.join(base, *old)
        if os.path.exists(src):
            n = _split_jsonl(src, ("对话", {"group": "群聊全档.jsonl",
                                            "private": "私聊全档.jsonl"}),
                             lambda r: "group" if str(r.get("kind", "")) == "group" else "private")
            moved.append("聊天记录 → 对话/群聊全档+私聊全档（%d 行）" % n)
    # 3) 摘要卡 / 记忆卡 / 日记 / 原稿 / 向量：换目录换名字
    pairs = [
        (("配置", SUBDIR_AUTO, "记忆卡片.yaml"), ("记忆", "记忆卡片.yaml")),
        (("配置", SUBDIR_AUTO, "日记卡片.yaml"), ("记忆", "日记卡片.yaml")),
        (("配置", SUBDIR_AUTO, "日记原稿"), ("记忆", "日记原稿")),
        (("流水", "记忆向量.json"), ("缓存", "记忆向量.json")),
        (("配置", "记忆向量.json"), ("缓存", "记忆向量.json")),
    ]
    for src_parts, dst_parts in pairs:
        src = os.path.join(base, *src_parts)
        dst = os.path.join(base, *dst_parts)
        if not os.path.exists(src):
            continue
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst):
                if os.path.isfile(src):
                    os.remove(src)
                continue
            os.replace(src, dst)
            moved.append("%s → %s/" % (src_parts[-1], dst_parts[0]))
        except Exception as e:                     # noqa: BLE001
            _early_log("[目录] 搬 %s 失败: %s" % (src_parts[-1], e))
    # 4) 会话记录已取消（会话历史从全档派生）：老文件直接删
    for old in (("对话", "群聊记录.jsonl"), ("对话", "私聊记录.jsonl"),
                ("流水", "会话流水.jsonl"), ("对话", "上下文.jsonl")):
        src = os.path.join(base, *old)
        if os.path.exists(src):
            try:
                os.remove(src)
                moved.append("%s 已删（会话历史改从全档派生）" % old[-1])
            except Exception:                      # noqa: BLE001
                pass
    # 5) 群近况不再单独存（开机从 群聊全档 重建），老文件删掉
    for old in (("缓存", "群近况.yaml"), ("配置", SUBDIR_AUTO, "群聊近况.yaml"),
                ("配置", "群聊近况.yaml")):
        src = os.path.join(base, *old)
        if os.path.exists(src):
            try:
                os.remove(src)
                moved.append("%s 已并入 对话/群聊全档" % old[-1])
            except Exception:                      # noqa: BLE001
                pass
    # 摘要类老文件：直接删（这套机制已取消）
    for old in (("记忆", "对话摘要.yaml"), ("记忆", "摘要卡片.yaml"),
                ("记忆", "上下文摘要.yaml"), ("配置", SUBDIR_AUTO, "情境摘要.yaml"),
                ("配置", SUBDIR_AUTO, "上下文摘要.yaml"),
                ("配置", SUBDIR_AUTO, "摘要卡片.yaml"), ("对话", "对话摘要.yaml")):
        src = os.path.join(base, *old)
        if os.path.exists(src):
            try:
                os.remove(src)
                moved.append("%s 已删（不再需要摘要）" % old[-1])
            except Exception:                      # noqa: BLE001
                pass
    if moved:
        _early_log("[目录] 数据归位：%s" % "；".join(moved))
    return moved


def 日志清理(days=None):
    """日志只留最近 N 天（默认跟 S0 一样：记忆.一级天数 = 20 天）。

    · events.jsonl 按每行里的 ts 判断；
    · bot.log / protocol.log / memory_health.log 按行首的 "YYYY-MM-DD HH:MM:SS" 判断；
    · 其它文件按修改时间删（滚动出来的 .1 之类）。
    清完返回一句人话，给夜间维护写日志用。
    """
    import time as _t
    try:
        keep_days = float(days if days is not None else cfg_get("记忆学习.记忆.一级天数"))
    except Exception:                                  # noqa: BLE001
        keep_days = 20.0
    cut = _t.time() - keep_days * 86400
    cut_str = _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(cut))
    total_in = total_out = removed = 0
    # 端点那一侧自己的日志归它自己滚（那是它的实现细节，它想留几天由它配），
    # 我们别伸手：两边各清各的只会互相踩。
    _not_ours = ("protocol.log",)
    for name in os.listdir(LOG_DIR):
        path = os.path.join(LOG_DIR, name)
        if not os.path.isfile(path):
            continue
        if name in _not_ours or name.startswith("protocol."):
            continue
        try:
            if name.endswith(".jsonl"):
                rows = []
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        ts = ""
                        try:
                            ts = str(json.loads(line).get("ts") or "")
                        except Exception:              # noqa: BLE001
                            ts = ""
                        if ts and ts < cut_str:
                            total_in += 1
                            continue
                        total_out += 1
                        rows.append(line)
                if total_in:
                    tmp = path + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        f.writelines(rows)
                    os.replace(tmp, path)
            elif name.endswith(".log"):
                rows = []
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        head = line
                        if len(head) == 19 and head[4] == "-" and head[13] == ":" and head < cut_str:
                            total_in += 1
                            continue
                        total_out += 1
                        rows.append(line)
                if total_in:
                    tmp = path + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        f.writelines(rows)
                    os.replace(tmp, path)
            else:
                if os.path.getmtime(path) < cut:
                    os.remove(path)
                    removed += 1
        except Exception as e:                          # noqa: BLE001
            log("[维护] 清 %s 失败: %s" % (name, e))
    if not (total_in or removed):
        return ""
    return "留最近 %d 天，删掉 %d 行旧日志%s" % (
        int(keep_days), total_in, ("、%d 个旧文件" % removed) if removed else "")


def _machine_path(name):
    """机器级配置：数据/name（换机可能要改的那几份，几个人格共用）。"""
    return os.path.join(CONFIG_DIR, name)


def _人格配置路径(name, 人=""):
    """人格级配置：数据/<人格>/name —— 一人格一份，几个人格跑在同一台机器上也不打架。

    **老的摆法（数据/name）见到就搬过来**，不留两份：同一件东西两种位置，
    出问题时要先猜哪一份生效，不值当（2026-11-23 统一到这来的）。
    搬之前不存在、又没有可搬的 → 返回新位置（不存在），由启动校验点名。
    """
    人 = str(人 or 人格 or "").strip()
    新 = os.path.join(CONFIG_DIR, 人, name) if 人 else ""
    旧 = os.path.join(CONFIG_DIR, name)
    if 新 and os.path.exists(新):
        return 新
    if 旧 and os.path.exists(旧) and 人:
        try:
            os.makedirs(os.path.dirname(新), exist_ok=True)
            shutil.move(旧, 新)
            _early_log("[目录] %s 搬到 数据/%s/（人格级：一人格一份，别的她不共用）"
                       % (name, 人))
            return 新
        except Exception as _e:                   # noqa: BLE001
            _early_log("[目录] %s 搬不动（%s），先按老位置读" % (name, _e))
            return 旧
    return 新 or 旧


def _转端点表(路径):
    """老写法（onebot_url / onebot_token / self_qq）→ 主号 + 端点:，**值一个不动**。

    只换摆法，不改内容：一个号的时候这两种写法完全等价，但只有端点表能装下第二个号。
    原文件先备到 备份/网络配置-<时间>.yaml，写坏了还能照着抄回去。
    """
    try:
        with open(路径, encoding="utf-8") as f:
            文 = _YAML.load(f)
    except Exception:                             # noqa: BLE001
        return False
    if not isinstance(文, dict) or "端点" in 文:
        return False
    址 = str(文.get("onebot_url") or "").strip()
    if not 址:
        return False
    号 = str(文.get("self_qq") or "").strip()
    token = str(文.get("onebot_token") or "").strip()
    from ruamel.yaml.scalarstring import SingleQuotedScalarString as _引
    条 = {"uin": _引(号), "url": _引(址), "token": _引(token)}
    try:
        _备 = os.path.join(仓库根, "备份")
        os.makedirs(_备, exist_ok=True)
        shutil.copy2(路径, os.path.join(_备, "网络配置-%s.yaml"
                                        % time.strftime("%Y%m%d_%H%M%S")))
    except Exception:                             # noqa: BLE001
        pass
    for k in ("onebot_url", "onebot_token", "self_qq"):
        if k in 文:
            del 文[k]
    # 人格以前写在这份文件里；现在文件就摆在 数据/<人格>/ 下、进程由 --人格 启动，
    # 再留一行等于两处真相（改了不生效，最坑）
    if "人格" in 文:
        del 文["人格"]
    if "role" in 文:
        del 文["role"]
    文["主号"] = 号
    文["端点"] = [条]
    文.yaml_set_start_comment(YAML_HEADERS["网络配置.yaml"])
    try:
        with _YAML_LOCK:
            with open(路径 + ".tmp", "w", encoding="utf-8") as f:
                _YAML.dump(文, f)
        os.replace(路径 + ".tmp", 路径)
    except Exception as _e:                       # noqa: BLE001
        _early_log("[目录] 网络配置转端点表失败（%s），先按老写法读" % _e)
        return False
    _early_log("[目录] 网络配置.yaml 换成端点表写法（主号 %s + 端点 1 个，值没动）"
               % (号 or "?"))
    return True


# 兼容旧调用：配置也在 数据/ 里，两个名字指向同一个目录
_config_path = _data_path


_YAML = YAML()
_YAML.preserve_quotes = True
_YAML.allow_unicode = True
_YAML.width = 4096
_YAML.indent(mapping=2, sequence=4, offset=2)

# ---------------- 时间戳：磁盘一种写法，内存一种类型 ----------------
# 磁盘：一律 "2026-11-14 10:25:01"（TS_FMT）。人眼能读，手改也不会算错。
# 内存：一律 float（epoch 秒）。代码里比较、相减，都是数字。
# 转换只发生在四个边界：yaml_load、yaml_dump、jsonl_read、jsonl_append。
# "这是不是时间字段"只看键名（TS_KEYS + 后缀规则），**不靠值的大小或长相去猜**——
# 以前既看键名又看数值大小，还兼容四种写法，结果 QQ 号可能被写成日期、
# 时间写错格式却静默变成 0，出了问题只能靠猜。
TS_FMT = "%Y-%m-%d %H:%M:%S"

# 时间字段：显式名单 + 统一后缀。新加时间字段就按这两条来，别造第三种写法。
TS_KEYS = frozenset({
    "ts", "since", "until", "created", "updated", "seen_user",
    "last_used", "last_send", "last_check", "last_sent", "last_ask",
    "last_private", "last_group", "last_group_mine", "last_qzone",
    "last_active", "last_talk", "last_play", "last_bot", "last_user",
    "last_summary",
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
    v = float(value)
    if v <= 0:
        return 0
    return time.strftime(TS_FMT, time.localtime(v))


def ts_in(value):
    """磁盘 → 内存：只认 TS_FMT 一种写法，返回浮点秒。

    空值当"没有"。别的写法一律当场报错——不兼容、不猜、不静默归零：
    磁盘上的时间只有一种样子，出现别的说明写错了地方，越早炸越容易查。
    """
    if value is None:
        return 0.0
    if isinstance(value, bool):
        raise ValueError("时间字段不该是布尔值：%r" % (value,))
    if isinstance(value, (int, float)):
        if value == 0:
            return 0.0
        raise ValueError("磁盘上的时间只写 %r 形式，读到了数字 %r" % (TS_FMT, value))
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


def _ts_walk(node, mode, key=""):
    """把一棵 YAML/JSON 树里的时间字段双向转换（就地改）。

    mode="in" ：TS_FMT 字符串 → 浮点；mode="out"：浮点 → TS_FMT。
    只有名字像时间的字段才动，其它值（计数、QQ 号、文件大小）原样不动。
    """
    if isinstance(node, dict):
        for k in list(node.keys()):
            node[k] = _ts_walk(node[k], mode, str(k))
        return node
    if isinstance(node, list):
        return [_ts_walk(x, mode, key) for x in node]
    if not is_ts_key(key):
        return node
    return ts_in(node) if mode == "in" else ts_out(node)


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
                data = _ts_walk(data, "in")       # TS_FMT → epoch 浮点
            except ValueError as e:
                raise ValueError("%s：%s（从旧备份恢复的文件，需要先把时间"
                                 "改成这种写法）" % (os.path.basename(path), e)) from None
        return data
    except FileNotFoundError:
        return default
    except Exception as e:
        log("读取 %s 失败: %s" % (os.path.basename(path), e))
        return default

# 每个数据文件的头注释：程序覆写时自动补回，保证注释不丢。
# 规范：一行 `# <标签>（自动维护：是/否）：<一句话>`。
#   是 = 程序写、你别手改；否 = 你写、程序只读。
# 下面「否」的几个是配置卡，「是」的都是程序维护的状态文件。
YAML_HEADERS = {
    "人设卡片.yaml": "人设卡 | 自动维护：否 | 她是谁：出身、外貌、经历、性格、偏好、弱点",
    "模型配置.yaml": "模型配置 | 自动维护：否 | 接口地址、模型、采样参数、上下文上限",
    "行为规则.yaml": "行为卡 | 自动维护：否 | 权限、群聊私聊、自动任务、仲裁、多媒体、学习的开关",
    "记忆卡片.yaml": ("记忆卡 | 自动维护：是 | 按 QQ 号长期记事，档位 S0 原文 → S1 摘要"
                     " → S2 几句 → S3 主题 → 删除，keep 与 permanent 标签不老化"),
    "日记卡片.yaml": "日记卡 | 自动维护：是 | 按 QQ 号索引，原稿在 原稿/<QQ>/ 下",
    "情绪状态.yaml": "情绪卡 | 自动维护：是 | 当前心情、原因、起止时间，手改会被覆盖",
    "日程状态.yaml": ("作息卡 | 自动维护：是 | 当天作息分段、待发提醒、时段内事件、"
                     "跨天欠账、昨日摘要"),
    "自动状态.yaml": "自主状态 | 自动维护：是 | 各动作上次时间与今日次数、主动开口记录",
    "社交状态.yaml": "社交状态 | 自动维护：是 | 空间互动、自己冲浪、屏幕所见的当日计数与最近记录",
    "全局状态.yaml": "全局状态 | 自动维护：是 | 跨频道活跃时间与主动消息冷却锁",
    "学习卡片.yaml": "学习卡 | 自动维护：是 | 本账号的聊天样本、上次总结时间，总结完清空（经验不在这里，在 数据/学习经验.yaml）",
    "通用规则.yaml": "通用规则 | 自动维护：否 | 全账号共用的禁令与口径：不许承认是 AI、不许提管理员、别当顾问……",
    "学习经验.yaml": "学习经验 | 自动维护：是 | 她自己攒的经验条，跟账号无关、全账号共用一套",
    "路线状态.yaml": ("路线卡 | 自动维护：是 | 桌面操作的旧路：目标 → 步骤摘要 + 成功/失败计数，"
                     "连续失败两次自动丢掉重探"),
    "承诺状态.yaml": ("承诺卡 | 自动维护：是 | 她答应的事、他答应的事各一本账："
                     "到点没做欠 1 分，再没做翻倍 2→4→8，攒够了才真不高兴"),
    "表情状态.yaml": "表情卡 | 自动维护：是 | 图库最近发过哪些、上次发送时间",
    "网络配置.yaml": ("网络配置 | 自动维护：否 | 监听口 + 端点表（一个号一段：uin/地址/token），"
                     "人格由启动参数定，备份不含本文件"),
    "密钥配置.yaml": "密钥 | 自动维护：否 | Bot脑子与 Bot生图两把 Key、B 站登录态，别外传",
    "软件清单.yaml": "软件清单 | 自动维护：否 | 本机已装桌面软件：中文名、启动命令、desktop 文件",
    # 后面加的卡片在此补头注释，分类靠这一行
    "群近况.yaml": "群近况 | 自动维护：是 | 每个群最近在聊什么、群里出现过谁，可从全量记录重建",
    "目的状态.yaml": "目的状态 | 自动维护：是 | 她心里挂着的事：想弄明白、想玩、想分享、想要",
    "屏幕所见.yaml": "屏幕所见 | 自动维护：是 | 自己逛的时候屏幕上看到的内容",
    "私梗词典.yaml": "私梗词典 | 自动维护：是 | 她自己攒的梗，词=意思",
    "维护状态.yaml": "维护状态 | 自动维护：是 | 夜间维护进度、梗库标记",
}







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
            _ts_walk(data, "in")                  # 内存里立刻还原成浮点

# ---------------- 流水（.jsonl）：一行一条，只增不改 ----------------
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
                _ts_walk(rec, "in")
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

# 配置三分天下：
#   人设.yaml —— 人设/温度/延迟/概率等逻辑参数
#   密钥配置.yaml —— 只放 API Key：brain_key 给对话，image_key 给生图
#   网络配置.yaml —— 监听端口、OneBot 地址与 token
# 先把 配置/ 根下的卡按「自动维护 / 人工维护」分进子目录（只搬一次）。
# 必须在下面这些 _data_path(...) 常量之前：否则路径会定在搬走前的老位置，
# 之后热加载、日记原稿、记忆账本就全找不到文件了。
try:
    migrate_card_split()
    migrate_files()
except Exception as _e:                          # noqa: BLE001
    _early_log("[目录] 迁移出错: %s" % _e)

PERSONA_PATH = _data_path("人设卡片.yaml")
SECRETS_PATH = _machine_path("密钥配置.yaml")
REPLY_PATH = _data_path("模型配置.yaml")
BEHAVIOR_PATH = _data_path("行为规则.yaml")
# 出话规矩 + 平台对接（2026-11-30 用户：照 AstrBot 的 platform_settings 重组）：
# 出话是所有插件共用的出口（字数/分条/引用/回不回），不属于任何插件也不属于机器参数
PLATFORM_PATH = _data_path("平台配置.yaml")
# 换装皮肤（2026-11-30 用户：「说了换装是插件了，怎么还在人设里面有服饰」）：
# 配色 + 服饰 是「她穿什么」（可换、可插件），不该在 人设卡片.yaml 里
OUTFIT_PATH = _data_path("换装皮肤.yaml")
# 通用禁令一个人格就一套，跟账号无关：放 数据/ 外层，所有账号共用同一份。
RULES_PATH = _machine_path("通用规则.yaml")
PARAMS_PATH = _machine_path("参数配置.yaml")   # 只剩基础节奏（线程节拍/缓存/日志），机器级、账号通用
# 功能自己的数（记忆 / 日程 / 超时 / 间隔…）跟那件本事一起写在 行为规则.yaml，一个数只有一处
# 网络配置**按人格分**（2026-11-23）：一个进程只伺候一个人格，端口/token/投递都是它自己的。
# 老位置 数据/网络配置.yaml 由 _人格配置路径() 搬过来，顺便把老写法换成端点表。
NETWORK_PATH = _人格配置路径("网络配置.yaml")
_转端点表(NETWORK_PATH)
LEGACY_CONFIG_PATH = _data_path("config.yaml")
LOG_PATH = os.path.join(LOG_DIR, "bot.log")

from 核心.框架.配置加载 import (NETWORK_KEYS, 网络缺什么, Watcher, load as _load_cfg,
                          required_missing)

CFG = _load_cfg([PERSONA_PATH, REPLY_PATH, RULES_PATH, PLATFORM_PATH, OUTFIT_PATH,
                 BEHAVIOR_PATH, PARAMS_PATH],
                secrets_path=SECRETS_PATH, network_path=NETWORK_PATH,
                legacy_path=LEGACY_CONFIG_PATH)


# ---------------------------------------------------------------- 端点表
# 一个号一段：谁投递进来（event.self_id）就用谁的地址和 token 回话。
# 以前是全局一个 onebot_url —— 第二个号一接上，她就会拿小号的身份在大号群里说话。
# 老写法（onebot_url/onebot_token/self_qq）在这里合成一条，行为跟以前一模一样。
def 端点表():
    """[{uin, url, token}] —— 网络配置.yaml 的 端点: 一段；没有就按老写法合成一条。"""
    出 = []
    原 = CFG.get("端点")
    if isinstance(原, (list, tuple)):
        for 条 in 原:
            if not isinstance(条, dict):
                continue
            址 = str(条.get("url") or "").strip()
            if not 址:
                continue
            出.append({"uin": str(条.get("uin") or "").strip(),
                       "url": 址,
                       "token": str(条.get("token") or "").strip().strip("'\""),
                       # 平台写在配置里，不靠事件猜：查「这个号是谁」时不用先去翻日志
                       "平台": str(条.get("平台") or "").strip()})
    if 出:
        return 出
    址 = str(CFG.get("onebot_url") or "").strip()
    if 址:
        return [{"uin": str(CFG.get("self_qq") or "").strip(), "url": 址,
                 "token": str(CFG.get("onebot_token") or "").strip().strip("'\"")}]
    return []


def 主号():
    """默认替谁干活：后台主动行为（定时问候、空间、学习）都走这个号。

    2026-11-23 起**这个值不再是"要人配的东西"**（用户：「不要分什么主号了」）。
    它只是「没人点名时用谁」的默认答案，按顺序自动定：
      1. 端点表里的第一个 —— 表的第一段就是后加的那个号会跑到最后，
         所以顺序稳定，不会因为重启就换人出面；
      2. 表里的 `主号:` 那行还认（老文件、手写的都还能用），只是页面上不再让人挑。
    """
    表 = 端点表()
    号 = str(CFG.get("主号") or CFG.get("self_qq") or "").strip()
    if 号 and 号 in [x["uin"] for x in 表]:
        return 号
    return 表[0]["uin"] if 表 else ""


def 端点(号=""):
    """按 self_id 找这一段的端点；没给号就找主号；找不到返回 None（**不拿别的号替**）。"""
    表 = 端点表()
    if not 表:
        return None
    要找 = str(号 or "").strip()
    if not 要找:
        return 表[0]
    for 条 in 表:
        if 条["uin"] == 要找:
            return 条
    return None


# 当前线程正在替哪个号干活：协议端投递进来时按 event.self_id 设，
# 这一条线程里所有 onebot_api 调用都用那个号的地址 —— 44 处调用不用各带一个参数。
_当前 = threading.local()


def 设当前号(号):
    旧 = getattr(_当前, "v", "")
    _当前.v = str(号 or "")
    return 旧


def 当前号():
    return str(getattr(_当前, "v", "") or "")


def 端点当前():
    """这一条线程该用哪一段端点：当前号 → 主号；当前号不在表里就**不回话**，
    免得拿别人的号去说（宁可不说，也别用错身份）。"""
    号 = 当前号()
    if 号:
        条 = 端点(号)
        if 条:
            return 条
        log("[端点] %s 不在端点表里，这条线程不发话（网络配置.yaml 缺这个号）" % 号)
        return None
    return 端点()


def 我的号():
    """眼下这个动作该以谁的号出面：当前线程的号 → 主号（再不行就没问到）。"""
    return 当前号() or 主号() or str(SELF_QQ.get("v") or "")


def _detect_self_qq():
    """机器人自己的号 = 端点表的主号（老写法是 self_qq）。"""
    号 = str(CFG.get("主号") or CFG.get("self_qq") or "").strip()
    if 号:
        return 号
    表 = 端点表()
    return 表[0]["uin"] if 表 else ""


def 端口占用者(端口, 排除=""):
    """数据/<人格>/网络配置.yaml 里，listen_port 撞上这个端口的**别人**叫什么。

    几个人格各跑一个进程，端口撞了第二个进程根本绑不上 —— 启动时直接说清是谁占了，
    不要让人对着「Address already in use」猜。
    """
    try:
        口 = int(端口)
    except (TypeError, ValueError):
        return ""
    try:
        名们 = sorted(os.listdir(CONFIG_DIR))
    except OSError:
        return ""
    for 名 in 名们:
        目 = os.path.join(CONFIG_DIR, 名)
        if not os.path.isdir(目) or 名.startswith((".", "_")) or 名 == str(排除):
            continue
        值 = _读平铺yaml(os.path.join(目, "网络配置.yaml"))
        if not 值:
            continue
        try:
            别的口 = int(str(值.get("listen_port") or 0))
        except ValueError:
            continue
        if 别的口 == 口:
            return 名
    return ""


SELF_QQ_DIR = _detect_self_qq()                       # 机器人 QQ 号（端点表 主号）


def cfg_get(path):
    """按 'a.b.c' 取值。取不到就当场报出这个键，不返回代码里写死的默认值。

    配置是唯一真相：默认值写在代码里的后果是改配置不生效、过一阵还会跟配置对不上，
    所以缺项交给启动校验拦（见下面的 REQUIRED 检查），运行期再缺就是真出错。
    """
    node = CFG
    for key in str(path).split("."):
        if not isinstance(node, dict):
            raise KeyError(path)
        try:
            node = node[key]
        except KeyError:
            raise KeyError(path) from None
    return node


_CFG_WATCHER = Watcher(PERSONA_PATH, REPLY_PATH, RULES_PATH, PLATFORM_PATH, OUTFIT_PATH,
                       BEHAVIOR_PATH, PARAMS_PATH, SECRETS_PATH, NETWORK_PATH,
                       LEGACY_CONFIG_PATH)


def maybe_reload_config():
    """三份配置任一变更就热加载（端口/监听地址/token 除外）。"""
    changed = _CFG_WATCHER.changed()
    if not changed:
        return
    new = _load_cfg([PERSONA_PATH, REPLY_PATH, RULES_PATH, PLATFORM_PATH, OUTFIT_PATH,
                     BEHAVIOR_PATH, PARAMS_PATH],
                    secrets_path=SECRETS_PATH, network_path=NETWORK_PATH,
                    legacy_path=LEGACY_CONFIG_PATH)
    miss = required_missing(new)
    if miss:
        log("热加载没生效：%s 缺 %s（补回来再存一次）"
            % ("、".join("%s" % w for _p, w in miss),
               "、".join(p for p, _w in miss)))
        return
    keep = {k: CFG.get(k) for k in NETWORK_KEYS}
    CFG.update(new)
    CFG.update(keep)        # 网络配置要重启才生效
    log("检测到 %s 变更，已热加载（端口/token 需重启）" % "、".join(changed))


_log_lock = threading.Lock()


def 设平台(名):
    """这一条线程现在说的是哪个平台的话（QQ / 哔哩哔哩）。

    跟「当前号」一个道理：一个进程伺候一个人格、好几个号、好几个平台，
    而 log() 是没有参数的 —— 44 处调用点不该各带一个「我是哪个平台」。
    由入口（协议端投递 / B 站动作）在进来时设一次，出去复原。
    """
    旧 = getattr(_当前, "p", "")
    _当前.p = str(名 or "")
    return 旧


def 平台():
    return str(getattr(_当前, "p", "") or "")


def log(msg):
    """流水一行。行尾补一句〔人格｜平台〕—— 控制台的日志页靠它在同一个 bot.log 里
    分出「谁、在哪个平台」说的话。

    为什么放**行尾**而不是时间戳后面：今日统计和日志清理都是按
    `^YYYY-MM-DD HH:MM:SS [标签]` 认行的，时间戳后插字段会把它们的正则弄断。
    """
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    _尾 = "〔%s%s〕" % (人格, ("｜" + 平台()) if 平台() else "")
    with _log_lock:
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + _尾 + "\n")
        except Exception:
            pass
        print(line + _尾, flush=True)

# 配置缺项就地停住：宁可开不起来，也不要带着代码里的旧默认值悄悄跑。
_missing_cfg = required_missing(CFG) + 网络缺什么(CFG)
if _missing_cfg:
    log("配置不全，不能启动：共缺 %d 项（原来写在哪个文件，就补回哪个文件）"
        % len(_missing_cfg))
    for _path, _where in _missing_cfg:
        log("  %s 缺少：%s" % (_where, _path))
    log("补完再启一次。这些项以前由代码里的默认值兜着，现在只认配置文件。")
    sys.exit(1)

BOT_START = time.time()

STATS = {"total": 0, "today": time.strftime("%Y-%m-%d"), "today_count": 0}

STATS_LOCK = threading.Lock()

def bump_stats():
    with STATS_LOCK:
        d = time.strftime("%Y-%m-%d")
        if d != STATS["today"]:
            STATS["today"], STATS["today_count"] = d, 0
        STATS["total"] += 1
        STATS["today_count"] += 1

WEB_CACHE = {}

SESSIONS = OrderedDict()

# 派生会话时记"她上一条说的是什么时候"，用来把连着发的几个气泡并回一条
LAST_ME_TS = {}

LAST_GROUP_REPLY = {}

GROUP_RECENT = {}
# 群近况不设上限：一条不丢（内存和 缓存/群近况.yaml 都留着），
# 注入多少不在这里管——由组装处按 1M 的 80% 那条线截
GROUP_KEEP = None

LAST_GROUP_SPEAKER = {}

LAST_REPLY_TARGET = {}   # gid -> 上次回复的人

USER_LINES = {}      # uid -> 他最近说的话

APPS = []

try:
    _apps_doc = yaml_load(_machine_path("软件清单.yaml"), {}) or {}
    APPS = _apps_doc.get("apps") if isinstance(_apps_doc, dict) else _apps_doc
    APPS = APPS or []
except Exception:
    try:
        _fallback = yaml_load(os.path.join(os.path.dirname(BASE), "config",
                                           "软件清单.yaml"), {}) or {}
        APPS = _fallback.get("apps") if isinstance(_fallback, dict) else _fallback
    except Exception:
        APPS = []

# 求助现场：reason/app/seen 三个字段是给聊天脑留的凭据——她截图求助时自己被登录窗挡住，
# 如果不把「哪个软件、屏幕上写的什么」记下来，回到聊天里被问「你用迅雷干嘛」时
# 她手里一条凭据都没有，只能凭人设嘴硬否认（2026-11-06 就这么尬过一次）。
HELP_STATE = {"suspended": False, "ts": 0.0, "last_msg": 0.0,
              "reason": "", "app": "", "seen": ""}

INTERJECT_TIMES = {}  # gid -> 最近接话的时间戳

GROUP_SEEN = {}       # gid -> 这个群累计来了多少条（用来数"她说完之后又刷了几条"）
GROUP_SPOKE = {}      # gid -> (她上次在这个群说话的时间, 当时的 GROUP_SEEN)
GROUP_SAID = {}       # gid -> [她说话的时间戳…]，用来算"说太勤了"

def note_group_spoke(gid):
    """她在群里说完一句：记下来，好让下一句别紧接着又插。

    同时落盘一份到 GLOBAL：这个状态以前只在内存里，重启就丢——
    于是每次重启后她立刻"忘了"自己刚在群里说过话，转头就私聊追问/吃醋。
    """
    key = str(gid)
    now = time.time()
    GROUP_SPOKE[key] = (now, int(GROUP_SEEN.get(key, 0)))
    GROUP_SAID.setdefault(key, deque(maxlen=60)).append(now)
    GLOBAL["last_group_mine"] = now
    _global_save()



def group_at_too_frequent(gid):
    """被 @ 时也有个最短间隔：刚说完就没必要每句都跟。

    群里连着 @ 好几句，真人也是等他 @ 完一并回，不是一条条追着答。
    默认 45 秒；配成 0 就关掉这道闸。
    """
    gap = float(cfg_get("群聊.interject").get(
        "at_min_interval_seconds", 45) or 0)
    said = list(GROUP_SAID.get(str(gid)) or [])
    if gap and said and (time.time() - said[-1]) < gap:
        return True, int(time.time() - said[-1])
    return False, 0


def group_too_frequent(gid):
    """她在这个群说了多少、刚才是不是刚说完——只算个数，不拦。

    "接不接"和"这会儿该不该再说一句"都交给读空气（现场里会把这几句摆给她看），
    这里只负责把事实算准。返回 (是不是说得多?, 一句说明)。
    """
    cfg = cfg_get("群聊.interject")
    key = str(gid)
    now = time.time()
    said = list(GROUP_SAID.get(key) or [])
    gap = float(cfg["min_interval_seconds"] or 0)
    if gap and said and (now - said[-1]) < gap:
        return True, "距上次在群里说话才 %d 秒（要求至少 %d 秒）" % (
            int(now - said[-1]), int(gap))
    per_hour = int(cfg_get("好友关系.group_interject.max_per_hour"))
    recent = [t for t in said if now - t < 3600]
    if per_hour and len(recent) >= per_hour:
        return True, "这一小时已经在群里说了 %d 句（上限 %d）" % (len(recent), per_hour)
    return False, ""


def _just_spoke(gid):
    """刚说完还没过劲儿：群里又刷的条数和时间都太少 → 先听着。"""
    key = str(gid)
    last = GROUP_SPOKE.get(key)
    if not last:
        return False
    cfg = cfg_get("群聊.interject")
    since_msgs = int(GROUP_SEEN.get(key, 0)) - int(last[1])
    since_secs = time.time() - float(last[0])
    msgs = int(cfg["quiet_messages"] or 0)
    secs = float(cfg["quiet_minutes"] or 0) * 60
    return since_msgs < msgs and since_secs < secs


GROUP_MEMBERS = {}    # gid -> {uid: 昵称}：只认协议端 get_group_member_list
GROUP_MEMBERS_TS = {}  # gid -> 上次拉名单的时间


def note_group_message(gid, nickname, text, uid=""):
    """记一句群聊。带上 QQ 号：光有昵称，一整个话题里谁也分不清是谁。"""
    if not text:
        return
    key = str(gid)
    uid = str(uid or "")
    if uid and nickname and nickname != "我":
        m = GROUP_MEMBERS.setdefault(key, {})
        m[uid] = str(nickname)
    GROUP_SEEN[key] = int(GROUP_SEEN.get(key, 0)) + 1
    size = GROUP_KEEP
    d = GROUP_RECENT.get(key)
    if d is None or d.maxlen != size:
        d = GROUP_RECENT[key] = deque(list(d or []), maxlen=size)
    # 身份一律用 QQ 号：昵称会重名、会改、也会取不到，号码不会
    who = ("QQ%s" % uid) if (uid and nickname != "我") else nickname
    d.append("%s：%s" % (who, text))
    GROUP_DUMP["n"] += 1
    if GROUP_DUMP["n"] >= 5:                      # 攒够 5 条落一次盘，别每条都写
        GROUP_DUMP["n"] = 0
        save_group_recent()


# 群近况不再有独立文件（它是 对话/群聊全档 的视图），这两个常量只为兼容旧引用
GROUP_RECENT_PATH = _data_path("群聊全档.jsonl")
GROUP_RECENT_OLD = ""
GROUP_DUMP = {"n": 0}


def save_group_recent():
    """群近况不再单独落盘：它就是 对话/群聊全档 按群聚合出来的视图，
    开机从 群聊全档 重建即可（存档只有一份，不产生第二个真相）。"""
    return


def load_group_recent():
    """开机把群近况重建出来：**只从 对话/群聊全档 这一份存档来**。

    群近况本来是从群消息切出来的视图，不再单独存一份（避免两个真相）。
    """
    size = GROUP_KEEP
    try:
        from 核心.框架.聊天档案 import all_items as _all
        rows = _all("group")
    except Exception as e:                        # noqa: BLE001
        log("[群聊] 读群聊全档失败: %s" % e)
        return
    if not rows:
        return
    GROUP_RECENT.clear()
    for it in rows:
        gid = str(it.get("chat") or "")
        if not gid:
            continue
        uid = str(it.get("uid") or "")
        who = "我" if it.get("me") else (("QQ%s" % uid) if uid else "一位群友")
        d = GROUP_RECENT.get(gid)
        if d is None or d.maxlen != size:
            d = GROUP_RECENT[gid] = deque(list(d or []), maxlen=size)
        d.append("%s：%s" % (who, str(it.get("text") or "")))
    # 名单以协议端为准（get_group_member_list，含群名片）；全档里的昵称只是垫底
    for _gid in list(GROUP_RECENT.keys()):
        try:
            refresh_group_members(_gid)
        except Exception as e:                    # noqa: BLE001
            log("[群聊] 刷新 %s 的成员名单失败: %s" % (_gid, e))
    log("[群聊] 从群聊全档重建 %d 个群的近况（共 %d 行）"
        % (len(GROUP_RECENT), sum(len(v) for v in GROUP_RECENT.values())))


def refresh_group_members(gid, force=False):
    """群成员昵称表：直接问协议端要（get_group_member_list），不从全档猜。

    以前是从 群聊全档 里把"出现过的人"一个个攒出来——只在全档出现过的人才算，
    新人、没开过口的人永远缺；协议端本来就有完整名单（含群名片）。
    """
    key = str(gid)
    now = time.time()
    stamp = GROUP_MEMBERS_TS.get(key) or 0.0
    if not force and now - stamp < 6 * 3600 and GROUP_MEMBERS.get(key):
        return GROUP_MEMBERS.get(key) or {}       # 六小时刷一次就够
    try:
        from 通道.消息通道 import onebot_api
        resp = onebot_api("get_group_member_list", group_id=int(gid))
        rows = (resp or {}).get("data") or []
        if not isinstance(rows, list) or not rows:
            return GROUP_MEMBERS.get(key) or {}
        m = {}
        for it in rows:
            if not isinstance(it, dict):
                continue
            uid = str(it.get("user_id") or "")
            if not uid:
                continue
            m[uid] = str(it.get("card") or it.get("nickname") or "")[:16]
        if m:
            GROUP_MEMBERS[key] = m
            GROUP_MEMBERS_TS[key] = now
            log("[群聊] 群 %s 的成员名单从协议端拉到 %d 人" % (key, len(m)))
        return GROUP_MEMBERS.get(key) or {}
    except Exception as e:                        # noqa: BLE001
        log("[群聊] 拉群成员名单失败（%s），先用旧的" % e)
        return GROUP_MEMBERS.get(key) or {}


def load_user_lines():
    """把每人说过的话从聊天档案回填进 USER_LINES（跨会话共用的那份发言池）。

    私聊的发言打〔私聊〕标：群聊那边要认人，但私聊内容不能搬进群。
    """
    try:
        from 核心.框架.聊天档案 import all_items as _all
        rows = _all()
    except Exception as e:                             # noqa: BLE001
        log("回填跨会话发言失败: %s" % e)
        return
    cap = int(cfg_get("框架.上限.跨会话发言条数")) or None       # 0 = 不限
    for it in rows:
        uid = str(it.get("uid") or "")
        text = str(it.get("text") or "").strip()
        if not uid or not text or it.get("me"):
            continue
        d = USER_LINES.get(uid)
        if d is None or d.maxlen != cap:
            d = USER_LINES[uid] = deque(list(d or []), maxlen=cap)
        d.append(("〔私聊〕" if str(it.get("kind") or "") == "private" else "") + text)
    if USER_LINES:
        log("[群聊] 回填了 %d 个人的发言（跨会话共用）" % len(USER_LINES))


# 注意：load_group_recent() 不在这里调。它要读 聊天档案，而 聊天档案 反过来
# import 本模块——模块导入期调用会撞上"部分初始化"的循环导入。
# 由 启动入口 在全部模块加载完之后显式调用一次。


def scrub_qq(text):
    """她发出去的话里别出现 QQ 号——连自己的号也别念。

    只在**输出**这一层兜：上下文里该有号码还得有（认人、群友记忆都按号码记），
    但落到聊天里一串「100000001」很难看，也容易被人拿去查。
    只屏蔽已知号码（自己、主人、群里出现过的人），不碰价格、时间这类普通数字。
    两种格式都要兜：
      · 纯号码：「100000001 在吗」→ 只剩「在吗」；
      · 「QQ<号>」前缀（note_group_message 的记录格式）：整段连前缀一起删，
        免得剩下「QQ」孤字（以前就是这么把"她的话是：「」"拼成空的）。
    """
    out = str(text or "")
    if not out:
        return out
    # 她的每一个号都不念（多号时两个号都得遮，不然换个号照样漏出去）
    nums = {str(x.get("uin") or "") for x in 端点表()}
    nums.add(str(SELF_QQ.get("v") or ""))
    nums |= {str(x) for x in (CFG.get("owners") or [])}
    for members in GROUP_MEMBERS.values():
        nums |= {str(k) for k in members}
    for num in sorted((n for n in nums if n and len(n) >= 5), key=len, reverse=True):
        if num not in out:
            continue
        out = re.sub(r"(?:QQ|qq)\s*%s" % re.escape(num), " ", out)
        out = out.replace(num, " ")
    return re.sub(r"[ \t\u3000]{2,}", " ", out).strip()


def group_roster(gid, limit=12):
    """这个群里出现过的人：QQ 号 + 群名片一起给。

    以前只给「QQ<号>」——模型手里只有一串数字，分不清谁是谁，于是谁 @ 一下它
    都以为是"老主顾在叫她"。号是唯一凭据，但配上名字看得才清楚。
    """
    members = GROUP_MEMBERS.get(str(gid)) or {}
    out = []
    for uid in list(members)[:limit]:
        name = members.get(uid) or ""
        out.append("QQ%s(%s)" % (uid, name) if name else "QQ%s" % uid)
    return "、".join(out)


def group_ctx_text(gid):
    """群近况给模型看：**QQ 号当 ID，但叫人用昵称**。

    以前只给「QQ<号>：文本」——模型手里只有一串数字，她就拿数字当称呼叫人，
    于是在群里说话会蹦出「QQ123456789 你什么时候交报告」这种像系统消息的句子
    （2026-11-27 用户报「说话会说 QQ 号，而不是 @ 人」）。
    现在每行前面加一份「群名片/昵称」当显示名，号码留着当 ID（认人、关联记忆靠号码），
    但模型开口叫人时自然会用名字。scrub_qq() 在她发出去的那句话上兜底，真念出号码也会被抹掉。

    「@某人」这段不裁剪、整段留着——只有让模型看见这条 @ 的是谁，
    它才分得清"@小明 你啥时候来"是在叫小明不是在叫她（2026-11-27 张冠李戴的根因）。
    """
    me = 我的号()                    # 这条线程正在替哪个号说话（多号时各是各的）
    members = GROUP_MEMBERS.get(str(gid)) or {}
    out = []
    for line in list(GROUP_RECENT.get(str(gid), [])):
        text = str(line)
        # 她自己说过的话不再放进"群里最近在聊"：那些已经在对话历史里了，
        # 两边都塞等于同一句话说两遍，白烧 token 还容易让她以为有人在重复。
        if text.startswith("我："):
            continue
        # 把行首的「QQ<uid>：」换成「<昵称>（QQ<uid>）：」
        def _repl(m):
            uid = m.group(1)
            name = members.get(uid) or ""
            return ("%s（QQ%s）：" % (name, uid)) if name else m.group(0)
        text = re.sub(r"QQ(\d+)：", _repl, text)
        # 把「@她自己」换成「@你」，别的 @ 一律留原样
        out.append(text.replace("@%s" % me, "@你") if me else text)
    return "\n".join(out)

def is_reply_to_me(gid, nickname, text, hint=""):
    """结合上下文判断：这条消息是不是在接我的话 / 延续我在聊的话题。

    加一个 hint 参数（调用方塞 @ 谁、引用了谁的现场）——以前模型只看到
    「昵称：文本」，谁 @ 谁都看不见，只能瞎猜"是不是冲我来的"，于是张冠李戴。
    """
    ctx = "\n".join(list(GROUP_RECENT.get(str(gid), []))[:])
    prompt = (
        "这是 QQ 群的最近聊天。带「我：」的是你自己（伊蕾娜）刚刚说的话。\n"
        "带「@某人」的是 @ 那个人——不是 @ 你的话就不是在叫你。\n\n%s\n\n"
        "新消息：%s：%s\n%s\n"
        "判断：这条新消息是不是在接**你**的话、或者顺着**你**在聊的话题往下说？\n"
        "（比如回答你、反问你、吐槽你刚才说的、接着你开的头往下说；"
        "如果是 @ 别人、和别人聊、自顾自开新话题，就都不算）\n"
        "只回答一个字：接 或者 不接。别解释。"
        % (ctx or "（暂无）", nickname or "群友", (text or ""),
           (("\n现场：%s" % hint.strip()) if hint else ""))
    )
    try:                                       # 接不接也照她自己攒的经验来
        from 核心.框架.能力 import 取能力
        _wl = 取能力("学习.with_lessons")
        if _wl:
            prompt = _wl(prompt)
    except Exception:                          # noqa: BLE001
        pass
    from 核心.框架.对话大脑 import deepseek_quick          # 延迟导入，避免循环依赖
    ans = deepseek_quick(prompt, max_tokens=4, temperature=0.2)
    if not ans:
        return False
    yes = ans.strip().startswith("接")
    log("[话题] %s 的判断：%s" % ((text or ""), "接" if yes else "不接"))
    return yes

def looks_reply_to_me(text):
    """粗判：像不像在接着我的话往下说。

    只做**门卫**，不是判"这条就是冲我来的"——以前还加一条 `len(t) <= 12` 就判 True，
    结果群里任何短消息（"哈哈哈哈""今天好热""嗯""嗯嗯""？"）都判成"在接我的话"，
    转头又喂给 is_reply_to_me 问模型"是不是在接我的话"，模型见短消息就倾向"接"，
    于是她张冠李戴把别人说给别人的当成说给她（2026-11-27 用户报的"不认人、回错人"）。
    现在只认两类强信号：
      · 真问句（？结尾）；
      · 对着「你/妳」称呼、且明显是在叫她（"你说呢""你咋看""你为什么这样"——
        以「你」开头或中段带问号才算了，光"你"字在里不算）；
      · 「那/这」+动词或问句，是接着上文说（"那怎么办""这我就不懂了"）。
    """
    t = (text or "").strip()
    if not t or len(t) > 40:
        return False
    if t.endswith(("?", "？")):
        return True
    # 「你/妳」开头且后面有实际内容（不是光"你好""你们"）才算在叫她
    if re.match(r"^[你妳](?![好们俩])", t) and len(t) >= 2:
        return True
    # 句中带问号又带"你"——"你是不是傻？"这种
    if re.search(r"[？?]", t) and re.search(r"[你妳]", t):
        return True
    # 「那/这」+动词或问句，是接着上文说（"那怎么办""这我就不懂了"）
    if re.match(r"^[那这][^，。？！,.!?]", t):
        return True
    return False

# 她说出去的话分几类，每类一颗开关（2026-11-26 用户：「所有的回复类型都加上这个设置」）。
#   必回 / 模型判断 / 预设概率 —— 三选一，写在 行为规则.yaml 的 reply_gate:<类>。
回复类型名 = {"private": "私聊", "group_at": "群里点名", "group_at_soft": "群里认人",
              "group_free": "群里插话",
              "proactive": "主动开口", "poke": "戳一戳"}


def reply_gate(哪类="private"):
    """这一类回复由谁定：必回 / 模型判断 / 预设概率。没写或写错都按必回。"""
    表 = cfg_get("出话.gate")
    档 = str((表 or {}).get(哪类) or "").strip() if isinstance(表, dict) else ""
    return 档 if 档 in ("必回", "模型判断", "预设概率") else "必回"


def 过闸(哪类):
    """这一类回复该不该发：True=该发，False=不发，None=「模型判断」档。

    三种返回分开，是为了让各处只接管自己多出来的那一步：
      · 必回     → True，调用处不必再判；
      · 预设概率 → 掷 chance_pass，没中就 False；
      · 模型判断 → None，调用处走它原来那条判断链（群聊读空气 / 私聊问一句 / …）。
    """
    档 = reply_gate(哪类)
    if 档 == "必回":
        return True
    if 档 == "预设概率":
        return chance_pass("%s这条" % 回复类型名.get(哪类, ""))
    return None


def chance_pass(where=""):
    """预设概率档：掷一次。reply_chance = 1.0 时每次都过。"""
    概 = cfg_get("出话.chance")
    概 = 1.0 if 概 is None else max(0.0, min(1.0, float(概)))
    if 概 < 1.0 and random.random() >= 概:
        log("[节奏] %s没轮到（预设概率 %d%%），不回" % (where or "", round(概 * 100)))
        return False
    return True


def should_interject(gid, nickname, text, at_follow=False, quote_hint=False,
                     addressed=False, hint="", 过闸落=True):
    """不 @ 的时候：交给模型判断要不要接话（提示词里写明“极少主动接”）。

    at_follow：他刚光杆 @ 过她、中间也没别人说话，这条很可能是在接着问她。
    quote_hint：这条引用了她的话（常是顺手引用，不代表在跟她说话）。
    两个都只是现场信息，接不接仍然由她自己判断——不设"必回"。

    addressed=False 这条路是「她在插话」——频率闸要硬：今天说过几句、距上次多久、
    刚说完又刷了几条，三道闸都直接 return False，不给模型绕过去（2026-11-27 用户报
    "主动搭话概率高"就是模型看 pace_note 当耳旁风、照接不误）。addressed=True
    （这条是冲她来的）不走闸：该回的还是得回。
    """
    cfg = cfg_get("群聊.interject")
    if not cfg["enable"]:
        return False                     # 关掉插话就是真的不插，不再去问模型
    # 这一句要不要接，按「群里插话」那档定（必回 / 模型判断 → 往下读空气 / 预设概率）。
    # 过闸落=False：调用方已经替它判过了（比如群里点名那条），别抽两次。
    if 过闸落:
        _闸 = 过闸("group_free")
        if _闸 is True:
            return True
        if _闸 is False:
            return False
    # ---- 硬闸：插话频率 ----
    # addressed=False 走闸；addressed=True（@ 她 / 引用她 / 点名）不走闸——
    # 她被叫了就该回，频率只该管"自己想插话"。
    pace_note = ""
    if not addressed:
        _too, _why = group_too_frequent(gid)
        if _too:
            log("[节奏] 这条不该插：%s" % _why)
            return False                    # 以前只是 pace_note 摆给模型看，模型照接不误
        if _just_spoke(gid):
            last = GROUP_SPOKE.get(str(gid)) or (0, 0)
            _刷了 = int(GROUP_SEEN.get(str(gid), 0)) - int(last[1])
            log("[节奏] 这条不该插：刚说完一句，群里才刷了 %d 条" % _刷了)
            return False
    else:
        log("[读空气] 这条是冲她来的（图/问句）")
        # addressed 时 pace 只作提示，不拦
        _too, _why = group_too_frequent(gid)
        if _too:
            pace_note = ("你在这个群刚说过话（%s），要不要接这句你自己掂量。\n" % _why)
    # ---- 上下文 ----
    ctx = "\n".join(GROUP_RECENT.get(str(gid), []))
    busy_note = ""          # 忙的时候根本走不到这儿（上面已经一刀切拦了）
    # 她自己刚说了什么（提示词第 3 位）：避免"同一句你刚说过"还反复说
    self_note = ""
    _spoke_ts = GROUP_SPOKE.get(str(gid))
    if _spoke_ts:
        self_note = ("你在这个群刚说过话（%d 秒前），同一个话题别再重复一遍。\n"
                     % int(time.time() - _spoke_ts[0]))
    # 重点提醒（提示词第 5 位）：@ 谁 / 引用了谁 / 在催 / 他刚才光杆 @
    focus_note = ""
    if at_follow:
        focus_note += ("他刚才只 @ 了一下、没说别的，中间也没别人插话，这条很可能是在接着问你；"
                       "要真是在问你，就接；他要是自顾自跟别人聊别的，你听着就行。\n")
    if quote_hint:
        focus_note += ("这条引用了你刚才的话——顺手引一下而已，不代表在问你；"
                       "他要是接着聊自己的事，你就不用接。\n")
    if hint:
        focus_note += str(hint).strip() + "\n"
    focus_note += ("再强调一遍：先看清这条是谁说的、@ 的是谁、引用的是谁——"
                   "@ 别人不是在叫你；别人互相聊得好好的你更别插。\n")
    prompt = ASK_INTERJECT % (busy_note, ctx or "（暂无）", self_note,
                              pace_note, focus_note,
                              rules_prompt("group_tone", "unknown_slang"))
    try:                                       # 接不接也照她自己攒的经验来
        from 核心.框架.能力 import 取能力
        _wl = 取能力("学习.with_lessons")
        if _wl:
            prompt = _wl(prompt)
    except Exception:                          # noqa: BLE001
        pass
    from 核心.框架.对话大脑 import deepseek_quick          # 延迟导入，避免循环依赖
    ans = deepseek_quick(prompt, max_tokens=4, temperature=0.2)
    if not ans:
        from 核心.框架.模型判断 import yes_no
        fallback = yes_no("刚才没接上，这条你要接吗？", default=False, tag="群接话(兜底)")
        log("[读空气] 模型没回，再问一次：%s" % ("接" if fallback else "不接"))
        return fallback
    decision = ans.strip().startswith("接")
    log("[读空气] %s（群友最后一句：%s）" % ("接" if decision else "不接",
                                             (ctx.splitlines()[-1] if ctx else "")))
    return decision

SKIP_STAT = {"n": 0}

SENT_IDS = OrderedDict()

SENT_LOCK = threading.Lock()

def remember_sent(mid):
    with SENT_LOCK:
        SENT_IDS[str(mid)] = time.time()
        while len(SENT_IDS) > 3000:
            SENT_IDS.popitem(last=False)

def sent_by_me(mid):
    with SENT_LOCK:
        return str(mid) in SENT_IDS

SESS_MAX = int(cfg_get("基础.会话缓存条数"))

SESS_LOCK = threading.Lock()

def get_history(key, 工具=False):
    with SESS_LOCK:
        hist = SESSIONS.get(key)
        if hist is None:
            hist = []
            SESSIONS[key] = hist
            while SESS_MAX and len(SESSIONS) > SESS_MAX:   # 0 = 不限会话数
                SESSIONS.popitem(last=False)
        else:
            SESSIONS.move_to_end(key)
        return hist

SESS_LOCK_KEEP = True          # 会话历史不再单独存，直接从 对话/全聊全档 派生


def rebuild_sessions():
    """开机把会话历史**从聊天全档派生**出来，不再单独存一份。

    为什么能这样：全档里每条消息都带 `me` 标记——
      她发的（me=True）= assistant；
      紧挨着它前面的那条（他/群友发的）= 触发她的 user。
    所以"她参与的对话轮次"本身就是全档的一个视图，没必要再写第二个文件。
    重置对话会在全档里追加一条 reset 记录，重建时以它为界。
    """
    try:
        from 核心.框架.聊天档案 import all_items
        rows = all_items()
    except Exception as e:                             # noqa: BLE001
        log("[会话] 读聊天全档失败: %s" % e)
        return
    SESSIONS.clear()
    pend = {}          # (kind, chat) -> [(uid, 文本, 昵称, 时间)] 这一串还没被她回的话
    cut = {}           # (kind, chat) -> 重置时间
    LAST_ME_TS.clear()  # 上一条"她说的"时间：连着发的几个气泡并成一条
    for it in rows:
        kind = str(it.get("kind") or "")
        chat = str(it.get("chat") or "")
        if not chat:
            continue
        k = (kind, chat)
        key = "%s:%s" % (kind, chat)
        ts = float(it.get("ts") or 0)
        if it.get("reset"):
            SESSIONS.pop(key, None)
            pend.pop(k, None)
            cut[k] = ts
            continue
        if ts < cut.get(k, 0) or it.get("sys"):
            continue                              # 指令/系统提示不进对话
        text = str(it.get("text") or "")
        if not text:
            continue
        if it.get("me"):
            hist = SESSIONS.setdefault(key, [])
            waiting = pend.pop(k, [])
            # 她主动开口（报备/问候）没有"他在说"的前一句：隔太久的不配对，
            # 否则会把十分钟前的一句话当成她这句在回答的内容。
            waiting = [x for x in waiting if (ts - x[3]) <= 600]
            if waiting:
                if kind == "group":
                    # 群里中间夹着别人的话，接她的就是最后那一句；说话人以**那条消息自己**的
                    # uid 为准（她自己那档 uid 存的是群号），老档案没号码的退回昵称
                    _uid, prev, _who, _ = waiting[-1]
                    _who = ("QQ%s" % _uid) if _uid else (_who or "一位群友")
                    merged = "%s说：%s" % (_who, prev)
                else:
                    # 私聊里他一口气连发三五条（"这句话分两句发" + 三行示范 + "给我学"）
                    # 本来就是一件事：只留最后一条，她看到"给我学"根本不知道要学什么。
                    merged = "\n".join(x[1] for x in waiting)
                hist.append({"role": "user", "content": merged})
            # 一条回复被拆成好几个气泡发出去时，全档里就是连着几条 me=True。
            # 它们是同一句话，得并回一条 assistant，否则派生出来的历史是
            # "她一口气说了四句互不相干的话"，她照着这个上下文接话自然接歪。
            last_ts = LAST_ME_TS.get(key) or 0.0
            if (hist and hist[-1].get("role") == "assistant"
                    and last_ts and (ts - last_ts) <= 120):
                hist[-1]["content"] = str(hist[-1].get("content") or "") + "\n" + text
            else:
                hist.append({"role": "assistant", "content": text})
            LAST_ME_TS[key] = ts
        else:
            entry = (str(it.get("uid") or ""), text, str(it.get("who") or ""), ts)
            if kind == "group":
                pend[k] = [entry]        # 群里只要最后那句，别把别人的话掺进她的历史
            else:
                pend.setdefault(k, []).append(entry)     # 私聊连发的一串全留着
    if SESSIONS:
        log("[会话] 从聊天全档派生 %d 个会话、共 %d 条历史"
            % (len(SESSIONS), sum(len(v) for v in SESSIONS.values())))


def push_turn(key, user_text, reply_text):
    """只更新内存里的对话；落盘由聊天全档负责（它已经记了她这句）。"""
    key = str(key)
    with SESS_LOCK:
        hist = SESSIONS.setdefault(key, [])
        hist.append({"role": "user", "content": user_text})
        hist.append({"role": "assistant", "content": reply_text})


def reset_history(key):
    """重置对话：内存清掉，并在聊天全档里记一条 reset，重建时以此为界。"""
    key = str(key)
    with SESS_LOCK:
        SESSIONS.pop(key, None)
    try:
        kind, _, chat = key.partition(":")
        from 核心.框架.聊天档案 import mark_reset
        mark_reset(kind or "private", chat)
    except Exception as e:                             # noqa: BLE001
        log("[会话] 记重置标记失败: %s" % e)

AUTO_MEM_COUNT = {}

STICKER_LAST = deque(maxlen=8)

VOICE_LAST = deque(maxlen=10)

SHELL_PENDING = {}

SHELL_ALIASES = {
    "截图": "__screenshot__", "截屏": "__screenshot__", "看看屏幕": "__screenshot__",
    "关机": "shutdown -h now", "重启": "reboot",
}

SEARCH_GATE = {"ts": 0.0}

POKE_LAST = {}

SEEN = OrderedDict()

SEEN_LOCK = threading.Lock()

SEM = threading.Semaphore(max(1, int(cfg_get("框架.concurrency"))))

META_STAT = {"heart": 0, "first": True, "last": 0.0,
             # 按号记：一个号一段。多号混成一份的话，一个掉线另一个还在跳，
             # 看门狗就永远看不出是谁掉了（2026-11-23 改）。
             "按号": {}}


def 记心跳(号, status=None):
    """哪个号推来的心跳记在哪个号上；返回 (这一号的记录, 是不是它第一次跳)。"""
    号 = str(号 or "").strip() or "?"
    条 = META_STAT["按号"].setdefault(
        号, {"心跳": 0, "最后": 0.0, "首": True, "在线": None, "健康": None})
    条["心跳"] += 1
    条["最后"] = time.time()
    首 = bool(条["首"])
    条["首"] = False
    if isinstance(status, dict):
        条["在线"] = status.get("online")
        条["健康"] = status.get("good")
        # 载荷健康：只有 QQ 那个协议端会报（B 站没有载荷这层，key 不出现就当没这回事）。
        # 从"开始坏"起记一个时间戳 —— 看门狗要判"坏了两分钟以上"才喊，
        # 免得 QQ 一次重启就让面板闪一条红。
        if "载荷" in status:
            条["载荷"] = bool(status.get("载荷"))
            if 条["载荷"]:
                条.pop("载荷坏起", None)
            else:
                条.setdefault("载荷坏起", time.time())
    META_STAT["heart"] = sum(x["心跳"] for x in META_STAT["按号"].values())
    META_STAT["last"] = max([x["最后"] for x in META_STAT["按号"].values()] or [0.0])
    return 条, 首


def 心跳们():
    """每个号最后一次心跳：{号: 记录}（看门狗按号判，别互相冒充）。"""
    return META_STAT.get("按号") or {}   # last = 最后一个心跳的时间

RECV_STAT = {"total": 0}

# 主动行为清单。bili 是 2026-11-23 加的：上 B 站（走连接那边的哔哩哔哩协议端），
# 跟 play（开本机软件玩）分开 —— 一个碰键鼠、一个只走接口。
AUTO_KINDS = ("signature", "qzone", "profile_like", "greet", "poke",
              "qzone_browse", "qzone_comment", "play", "bili")

LAST_USER_MSG = {}

SELF_QQ = {"v": SELF_QQ_DIR if SELF_QQ_DIR.isdigit() else ""}
SELF_NICK = {"v": ""}      # 她自己的 QQ 昵称，用到时再问接口，认不出就是空串


# 媒体类别 → 目录名，跟系统自带的用户目录同名（~/Pictures、~/Documents …）
MEDIA_KINDS = {
    "images": "Pictures",
    "docs": "Documents",
    "music": "Music",
    "videos": "Videos",
    "downloads": "Downloads",
    "records": "Voices",      # 收到的语音（SILK→wav 之后也放这儿）
}


def media_dir(kind="images"):
    """媒体目录：media/<机器人QQ>/<Pictures|Documents|Music|Videos|Downloads>/。

    每个账号一份，目录名与文件管理器里的分类一一对应（图片/文档/音乐/视频/下载）。
    """
    qq = 我的号() or "default"       # 媒体按号分目录：媒体/<号>/Pictures 这类
    path = os.path.join(MEDIA_ROOT, qq, MEDIA_KINDS.get(kind, kind))
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path

AUTO_LIKE_HIST = {}


# ---------------- 活人感：物理打断 / 防粘人 / 忙闲短回 / 主动收场 ----------------

SEND_EPOCH = {}       # key -> int：每来一条新消息 +1，旧的排队分片自动作废
EPOCH_OWNER = {}      # key -> 上一个真正打断她的人（群里换个人说话不该把她的话作废）
DM_STATE = {}         # key -> {last_bot, last_user, silent_until, msgs, rounds}


def send_epoch(key):
    return SEND_EPOCH.get(key, 0)


def bump_epoch(key):
    """新消息进来就打断旧话题：旧回复/旧分片全部作废。"""
    SEND_EPOCH[key] = SEND_EPOCH.get(key, 0) + 1
    if len(SEND_EPOCH) > 2000:
        for k in list(SEND_EPOCH)[:1000]:
            SEND_EPOCH.pop(k, None)
    return SEND_EPOCH[key]


def dm(key):
    st = DM_STATE.get(key)
    if st is None:
        st = {"last_bot": 0.0, "last_user": 0.0, "silent_until": 0.0,
              "msgs": deque(maxlen=400), "rounds": 0}
        DM_STATE[key] = st
    return st


def note_user_msg(key, text):
    st = dm(key)
    now = time.time()
    cfg = cfg_get("情绪引擎.interaction")
    # 隔了这么久没来往，就是新的一段对话：陪聊轮数清零
    fresh = float(cfg["nag_window_minutes"] or 30) * 60
    if st.get("last_bot") and now - float(st["last_bot"]) > fresh:
        st["rounds"] = 0
    st["last_user"] = now
    st["msgs"].append((now, str(text or "")))
    while st["msgs"] and now - st["msgs"][0][0] > 7200:
        st["msgs"].popleft()


def note_bot_msg(key, text=""):
    st = dm(key)
    now = time.time()
    # 陪聊轮数：她回一句算一轮。同一次发送里的重复记账用时间戳去重
    if now - (st.get("last_bot") or 0.0) > 60:
        st["rounds"] = int(st.get("rounds") or 0) + 1
    st["last_bot"] = now
    if text:
        st["last_text"] = str(text)
    if str(key).startswith("private:"):          # 落一份盘：重启后还知道她刚在私聊说过话
        GLOBAL["last_bot_private"] = now
        _global_save()


_LOWCHAT = {"哈", "哈哈", "哈哈哈", "呵", "呵呵", "嘿", "嗯", "哦", "啊", "呃",
            "草", "6", "666", "？", "?", "…", "。。。", "好", "好的"}


def low_content(text, recent):
    """最新一条是不是没营养（连续哈哈哈 / 复读 / 表情 / 极短）。"""
    t = re.sub(r"\[CQ:[^\]]+\]", "", str(text or "")).strip()
    if not t:
        return True
    if len(t) <= 2:
        return True
    if t in _LOWCHAT:
        return True
    core = re.sub(r"[哈呵嘿啊呀哦嗯哈\s！!~～。.,，?？]", "", t)
    if len(core) <= 1:
        return True
    if len(recent) >= 3 and recent[-2] and recent[-2][:4] == t[:4]:
        return True
    return False


def clear_jealous_asked():
    """他一回私聊，吃醋这笔账就结了：下次冷场才允许再抓一次。"""
    if GLOBAL.get("jealous_asked"):
        GLOBAL["jealous_asked"] = False
        _global_save()
        log("[仲裁] 他回私聊了，吃醋这笔账结了")


def reply_like_human(kind, target_id, text, incoming="", reply_to=None,
                     at_qq=None, force_ref=False):
    """像真人一样回一句：先亮"正在输入"，再"打"一会儿，然后才发出去。

    主聊天走的本来就是这套；忙时、睡时的快捷回复以前直接 send_text，
    对方刚发完她就秒回——秒回比说错话更像机器。现在所有代回的路径都走这里。
    """
    from 通道.消息通道 import input_status, send_text     # 延迟导入，避免循环
    if kind == "private":
        try:
            input_status(target_id, True)
        except Exception:                                  # noqa: BLE001
            pass
    try:
        from 核心.框架.能力 import 取能力
        human_pause = 取能力("情绪.human_pause", lambda *a, **k: None)
        human_pause(text, incoming)
    except Exception as e:                                 # noqa: BLE001
        log("[节奏] 打字停顿时长算不出来: %s" % e)
    return send_text(kind, target_id, text, reply_to=reply_to, at_qq=at_qq,
                     trim=True, force_ref=force_ref)


def busy_line(sit, text, key=None):
    """日程说她在忙：这条就一句话打发。私聊、群聊都走这里，口径只一份。

    只给状态（正在忙什么）和她自己的经验，具体说多短、要不要撂一句收尾，
    照她自己攒的经验来——不在这里写死字数。
    """
    from 核心.框架.能力 import 取能力
    compose = 取能力("情绪.compose", lambda *a, **k: '')
    said = re.sub(r"\[CQ:[^\]]+\]", "", str(text or "")).strip()
    try:
        ctx = get_history(key) if key else None
    except Exception:                          # noqa: BLE001
        ctx = None
    return compose(ASK_BUSY % (sit.get("activity") or "有事", said or "一条空消息"),
                   max_tokens=800, context=ctx)


def busy_should_reply(kind, sit, text):
    """忙着的时候这条要不要回：交给她自己判断（多半不回，回也就一句）。

    以前忙时是"必回一句"——只要不是睡着就一定有答复，那跟闲时没区别。
    忙的人对消息的第一反应是"先不理"，真要紧才敷衍一句。
    """
    decided, why = _ask_reply(kind, sit, text)
    log("[节奏] 日程说她正忙，%s这条%s（%s）"
        % ("群" if kind == "group" else "私聊",
           "还是回了" if decided else "先不理", why or "无理由"))
    return bool(decided)


def private_guard(key, text, mtype, target_id, quote_id):
    """私聊的活人感闸门。返回 'drop'（不回）/ 'replied'（已经代回）/ None（交给大模型）。"""
    now = time.time()
    st = dm(key)
    note_user_msg(key, text)
    clear_jealous_asked()

    icfg = cfg_get("情绪引擎.interaction")
    hints = []        # 现场情况，写进提示词交给模型判断，不再由代码一票否决

    # 1) 她自己收过场、本想安静一阵：把"还剩多久"告诉她，回不回由她自己定
    if now < st.get("silent_until", 0):
        hints.append("你刚才自己收了个尾，本想安静到 %s（还剩 %d 分钟）"
                     % (time.strftime("%H:%M", time.localtime(st["silent_until"])),
                        int((st["silent_until"] - now) / 60)))
        log("[节奏] 本来在安静期（还剩 %.0f 分钟），回不回交给模型"
            % ((st["silent_until"] - now) / 60))

    # 2) 他一小时发了一堆没营养的：懒得答这件事同样交给她自己决定
    win = float(icfg["burst_window_minutes"] or 60) * 60
    recent = [(ts, t) for ts, t in st["msgs"] if now - ts <= win]
    limit = int(icfg["burst_limit"] or 20)
    if len(recent) > limit and low_content(text, [t for _ts, t in recent]):
        hints.append("他一小时内发了 %d 条，多半没什么内容，你有点懒得答"
                     % len(recent))
        log("[节奏] 一小时内 %d 条且没内容，懒得答这件事交给模型" % len(recent))

    # 3) 睡 / 忙：睡觉装死，忙只写进提示词交给模型
    from 核心.框架.能力 import 取能力
    situation = 取能力("情绪.situation", lambda: {})      # 延迟导入，避免循环
    sit = situation()
    mood = sit["phase"]
    if mood == "sleep":
        # 睡着时被私聊砸：私聊分量最重，攒够了就醒，醒不来这条不回
        from 核心.框架.能力 import 取能力
        WEIGHT_PRIVATE = 取能力("生活.WEIGHT_PRIVATE", 3.0)
        pressure_check = 取能力("生活.pressure_check", lambda *a, **k: True)
        if not pressure_check(WEIGHT_PRIVATE):
            log("[节奏] 她在睡觉，这条还没被吵醒，不回")
            return "drop"
        decided, why = _ask_reply("private", sit, text)
        if decided is None:                       # 模型不可用：睡觉时不回（确定性）
            decided, why = False, "模型不可用，按睡眠策略不回"
        if not decided:
            log("[节奏] 她在睡觉，这条不回（%s）" % why)
            return "drop"
        # 睡醒被吵 + 还在生气：带刺回一句，不是"睡了明天说"这么温和
        if sit["mood"] == "angry":
            line = _say(ASK_WOKEN_ANGRY,
                        max_tokens=800, context=get_history(key))
            st["silent_until"] = now + float(icfg["mute_minutes"] or 30) * 60
            if line:
                reply_like_human(mtype, target_id, line, text, reply_to=quote_id)
                note_bot_msg(key)
            log("[节奏] 睡觉+生气，带刺回一句后装死")
            return "replied"
        said = re.sub(r"\[CQ:[^\]]+\]", "", str(text or "")).strip()
        sleepy = _say(ASK_WOKEN % (said or "一条空消息",),
                      max_tokens=800, context=get_history(key))
        st["silent_until"] = now + float(icfg["mute_minutes"] or 30) * 60
        if sleepy:
            reply_like_human(mtype, target_id, sleepy, text, reply_to=quote_id)
            note_bot_msg(key)
        log("[节奏] 睡觉被吵醒，敷衍一句后装死")
        return "replied"

    # 3.5) 忙：日程说她在忙，那这条就只准是一句话。
    #      「他托我办事就得办」这条不再用关键词表判断，规矩写在 rules.task_words 里，
    #      由模型自己分清「闲聊」和「正经事」。
    if mood == "busy":
        # 忙跟睡走**同一套紧张度**（2026-11-26 用户：「忙还回的那么频繁，不是说了和睡觉
        # 一样有紧张度吗」）。以前这里只问模型「这条要不要回」，模型几乎总说"回"，
        # 于是她一天 8 小时的"忙"时段照样每条都答一句，忙成了摆设。
        # 现在：先攒紧张度（压力条见 核心/生活现场.py 的 pressure_check），
        # 没攒够就**先记进待回复**，等她闲下来自己补一句、顺带交代那会儿在干什么。
        from 核心.框架.能力 import 取能力
        WEIGHT_BUSY = 取能力("生活.WEIGHT_BUSY", 2.0)
        pressure_check = 取能力("生活.pressure_check", lambda *a, **k: True)
        pending_add = 取能力("生活.pending_add", lambda *a, **k: None)
        if not pressure_check(WEIGHT_BUSY, 保持清醒秒=0,
                              基准=0.05, 斜率=0.06, 封顶=0.60):
            try:
                pending_add(target_id, "", text, "", target_id,
                            why=("忙着" + ("（%s）" % sit["activity"] if sit.get("activity") else "")),
                            kind="private")
            except Exception as e:                       # noqa: BLE001
                log("[节奏] 待回复记不下（%s）" % e)
            log("[节奏] 日程说她正忙，这条先攒着（紧张度不够），等闲了再补")
            return "drop"
        if not busy_should_reply("private", sit, text):
            return "drop"                     # 攒够了问一句，她说先不理就不理
        line = busy_line(sit, text, key)
        if line:
            reply_like_human(mtype, target_id, line, text, reply_to=quote_id)
            note_bot_msg(key)
            log("[节奏] 日程说她正忙，回了一句")
            return "replied"
        log("[节奏] 忙、决定要回，但话没写出来，这条不发")
        return "drop"

    # 4) 陪聊够久了：把"已经来回多少轮"告诉她，收不收场由她定
    wd = int(icfg["wind_down_rounds"] or 12)
    if st.get("rounds", 0) >= wd:
        hints.append("你们已经来回 %d 轮了，你手头还有自己的事" % st.get("rounds", 0))
        log("[节奏] 陪聊 %d 轮，收不收场交给模型" % st.get("rounds", 0))

    if mood == "busy":
        # 忙不忙只写进提示词，由模型自己拿捏：话短、别展开，真聊不动就找台阶下。
        st["busy_hint"] = "忙"
        log("[节奏] 手头正忙，交给模型短回")

    if hints:
        st["rhythm_hint"] = "；".join(hints)

    # 5) 回不回按「私聊」那档定：必回 / 模型判断 / 预设概率。
    #    指令不归这儿管：日程 / 提醒 / 忘记这些在 private_guard 之前就 return 了。
    _闸 = 过闸("private")
    if _闸 is False:
        return "drop"
    if _闸 is None:
        决, 由 = _ask_reply("private", sit, text)
        if 决 is False:
            log("[节奏] 闲着，模型判断这条不回（%s）" % (由 or "无理由"))
            return "drop"
        if 决 is None:
            log("[节奏] 判断层不可用，这条按必回处理")
    return None



# 测试闸门已删除（2026-11-27）：用户要求完全回滚，恢复原始行为。


# ---------------- 跨频道统一事件仲裁器 ----------------

GLOBAL_PATH = _data_path("全局状态.yaml")

GLOBAL = {
    "memory_maint_day": "",   # 记忆维护今天跑过没有（日期串，重启不重复）
    "last_private": 0.0,      # 最后一次私聊交流
    "last_group": 0.0,        # 老主顾最后一次在群里说话
    "last_group_mine": 0.0,   # 她最后一次在群里说话（落盘，重启也记得）
    "last_qzone": 0.0,        # 最后一次空间互动
    "lock_until": 0.0,        # 主动消息冷却锁
    "jealous_at": 0.0,        # 上次「抓包」时间
    "jealous_last_line": "",   # 上次说过的那句
    "jealous_recent": [],      # 最近三句，避免连着重复
    "pending": [],            # 被拦下的主动动作，等条件满足再补发
    "last_active": 0.0,       # 最后一次主动发消息的时间
    "last_play": 0.0,         # 最后一次自己玩电脑（冲浪）的收尾时间
    "pause": False,           # 自我层 PAUSE：在的时候自主动作只提议，不动手
    "panel_injected": "",     # 面板注入记录 "日期:会话"，保证一个会话只注一次
}


def _global_load():
    try:
        d = yaml_load(GLOBAL_PATH, {}) or {}
        if isinstance(d, dict):
            # 文件里有的键都载入：只认识 GLOBAL 里预置的那几个，
            # 新增的状态键（比如 memory_maint_day）重启就会丢。
            for k, v in d.items():
                if isinstance(k, str):
                    GLOBAL[k] = v
        if not isinstance(GLOBAL.get("pending"), list):
            GLOBAL["pending"] = []
    except Exception:
        pass


_OUTFIT_PICK = {"day": "", "idx": 0}     # 配色：一天只问一次模型


def _pick_by_model(question, count, default, tag):
    """让模型挑一个下标；判断层不可用就用 default（不抛）。"""
    try:
        from 核心.框架.模型判断 import pick_index
        return pick_index(question, count, default=default, tag=tag)
    except Exception as e:                        # noqa: BLE001
        log("[换装] 判断层不可用（%s），沿用第 %d 套" % (e, default + 1))
        return default


def current_version():
    """魔女装的配色（棕黑粉 / 黑紫）穿哪一套——交给模型判断。

    问一次管一天：把「上次换装是几天前、现在这套穿了多久」告诉它，
    让它决定继续穿还是换另一套（所以可能一天一换，也可能好几天才换）。
    当天问过就沿用结论，不会几分钟里来回换。
    """
    vers = CFG.get("配色") or []
    if not vers:
        return {}
    today = time.strftime("%Y-%m-%d")
    if _OUTFIT_PICK["day"] == today:
        return vers[_OUTFIT_PICK["idx"] % len(vers)]

    st = GLOBAL.setdefault("换装", {})
    last = st.get("版本")
    since = float(st.get("since") or 0)
    worn = (time.time() - since) / 86400 if since else 0.0
    names = "、".join("%d=%s" % (i + 1, v.get("名称") or "另一套")
                     for i, v in enumerate(vers))
    question = ("你的衣柜里有几套魔女装配色：%s。你上次换装是 %s，现在这套已经穿了 %.1f 天。"
                "衣服该换了就换另一套，没必要每天都换——你觉得今天该穿哪套？"
                % (names, time.strftime("%m-%d", time.localtime(since)) if since else "从没记过",
                   worn))
    default = int(last) if last is not None else 0
    idx = _pick_by_model(question, len(vers), default, tag="换装配色")
    if last is not None and idx == int(last) and vers:
        idx = default                              # 模型没打算换，就继续穿这套
    st["版本"] = idx
    if int(last if last is not None else -1) != idx:
        st["since"] = time.time()
        try:
            _global_save()
        except Exception:                         # noqa: BLE001
            pass
        log("[换装] 换成「%s」这套" % (vers[idx].get("名称") or "另一套"))
    _OUTFIT_PICK["day"] = today
    _OUTFIT_PICK["idx"] = idx
    return vers[idx]


def outfit_now():
    """此刻穿哪一套服饰——日程排的时候就定好了，这里直接读那一段。

    排程时模型已经按「这一段在做什么」挑了 outfit（睡裙/便服/魔女装/学园制服），
    所以运行期不再额外问模型。只有老日程（那时候还没这个字段）读不到，
    才补问一次并把结论写回那一段，下次直接用。
    """
    items = CFG.get("服饰") or []
    if not items:
        return {}
    try:
        from 核心.框架.能力 import 取能力
        _cur = 取能力("生活.current_activity")
        _load = 取能力("生活.load_schedule_state")
        _save = 取能力("生活.save_schedule_state")
        act = _cur() if _cur else {}
    except Exception:                             # noqa: BLE001
        return items[0]

    name = str(act.get("outfit") or "")
    for it in items:
        if name and str(it.get("名称") or "") == name:
            return it

    # 老日程没带服饰：问一次模型，写回这一段
    title = str(act.get("title") or "")
    if act and title:
        names = "、".join("%d=%s" % (i + 1, it.get("名称") or "一件") for i, it in enumerate(items))
        idx = _pick_by_model(
            "你现在在做：%s。从自己的衣柜里挑一套最合适当下穿的：%s。"
            % (title, names), len(items), 0, tag="今天穿什么")
        pick = str(items[idx].get("名称") or "")
        try:
            state = _load() or {}
            for blk in (state.get("blocks") or []):
                if isinstance(blk, dict) and str(blk.get("start")) == str(act.get("start")) \
                        and str(blk.get("title")) == title:
                    blk["outfit"] = pick
                    break
            _save(state)
            log("[换装] 老日程补上服饰：%s（%s）" % (pick, title))
        except Exception:                         # noqa: BLE001
            pass
        return items[idx]

    return items[0]


def persona_name():
    """她叫什么。人设卡片里的「名字」，代码里不许再写死人名。"""
    return str(CFG.get("名字") or "").strip()


def scene_now():
    """她此刻在哪儿、在做什么——一句话。

    为什么要有：她的照片/插画以前只对得上衣服，对不上地方。日程说她"在集市淘旧书"，
    画出来却是空无一物的白底；她说"我在旧磨坊"，背景还是家里。人设能编，
    生活痕迹编不出来——这一句就是把"痕迹"喂给生图和自述。
    """
    bits = []
    try:
        from 核心.框架.能力 import 取能力
        current_activity = 取能力("生活.current_activity", lambda: {})
        act = current_activity() or {}
        title = str(act.get("title") or "").strip()
        place = str(act.get("place") or "").strip()
        if title:
            bits.append(title)
        if place:
            bits.append(place)
    except Exception:                             # noqa: BLE001
        pass
    try:
        from 核心.框架.能力 import 取能力
        today_events = 取能力("生活.today_events", lambda: [])
        evs = [e for e in (today_events() or [])
               if isinstance(e, dict) and str(e.get("at") or "") <= time.strftime("%H:%M")]
        if evs:
            last = evs[-1]
            if last.get("place"):
                bits.append("那边是%s" % str(last.get("place")))
            if last.get("what"):
                bits.append("刚在%s" % str(last.get("what")))
    except Exception:                             # noqa: BLE001
        pass
    try:
        from 核心.框架.运行状态 import clock_note        # 自己模块，直接调
        bits.append(clock_note())
    except Exception:                             # noqa: BLE001
        pass
    out = "；".join([b for b in bits if b])
    return out


def look_text():
    """她现在的样子：人设外貌模板 + 这套衣服 + 这套配色，填好占位。"""
    text = str(CFG.get("外貌") or "")
    dress = outfit_now() or {}
    ver = current_version() or {}
    text = text.replace("{服饰英文}", str(dress.get("描述英文") or ""))
    text = text.replace("{服饰}", str(dress.get("描述") or ""))
    for key in ("斗篷英文", "斗篷", "领结英文", "领结", "帽子英文", "帽子",
                "裙英文", "裙"):
        text = text.replace("{%s}" % key, str(ver.get(key) or ""))
    return text


def _global_save():
    try:
        doc = yaml_load(GLOBAL_PATH, {})
        if not isinstance(doc, dict):
            doc = {}
        for k, v in GLOBAL.items():
            doc[k] = v
        yaml_dump(GLOBAL_PATH, doc)
    except Exception:
        pass


_global_load()


def touch_private():
    GLOBAL["last_private"] = time.time()
    from 核心.框架.能力 import 取能力
    cheer_up = 取能力("情绪.cheer_up", lambda *a, **k: None)        # 延迟导入，避免循环
    if cheer_up("老主顾私聊来了"):
        log("[仲裁] 老主顾私聊来了，情绪恢复正常")
        # 哄好了就把攒着的吃醋消息清掉，别再补发
        try:
            _pending_clear("jealous")
        except Exception:
            pass
    _global_save()


def touch_group(gid=None):
    GLOBAL["last_group"] = time.time()
    if gid:
        # 记下他在哪个群说话：抓包要当众抓，得知道往哪个群发
        GLOBAL["last_group_gid"] = str(gid)
    _global_save()


def group_chatting(minutes=None):
    """他们正在群里聊：老主顾最近在群里说话，她最近也在群里接过话。

    这种情况不能再私聊吃醋/追问——明明在群里跟他说得好好的，
    私聊再来一句「你冷落我」就成自相矛盾了。
    """
    cfg = cfg_get("情绪引擎.interaction")
    win = float(minutes if minutes is not None
                else cfg["group_chat_window_minutes"] or 15) * 60
    now = time.time()
    if now - (GLOBAL.get("last_group") or 0.0) > win:
        return False
    mine = [(GLOBAL.get("last_group_mine") or 0.0)]
    mine += [float(ts or 0) for ts in (LAST_GROUP_REPLY or {}).values()]
    return any(now - ts <= win for ts in mine if ts)


def touch_qzone():
    GLOBAL["last_qzone"] = time.time()
    _global_save()


ACTION_LABEL = {"greet": "主动搭话", "jealous": "吃醋", "poke": "戳一戳", "qzone": "发说说",
                "signature": "改签名", "profile_like": "名片点赞", "play": "冲浪分享",
                "comment": "动态评论", "browse": "逛空间", "interject": "群里插嘴",
                "reply": "私聊回复"}


def can_do(action, sit=None):
    """唯一出口：这个动作现在能不能做。返回 (bool, 原因)。"""
    from 核心.框架.能力 import 取能力
    situation = 取能力("情绪.situation", lambda: {})      # 延迟导入，避免循环
    s = sit or situation()

    # 回复永远放行，睡觉也交给 private_guard 的极简分支去处理
    if action == "reply":
        return True, "ok"

    # 睡着了就不主动：不搭话、不发说说、不戳人、不吃醋、不自己开软件逛。
    # 被吵醒要不要回，另走 private_guard 的睡眠分支，不归这里管。
    if s.get("phase") == "sleep":
        return False, "她在睡觉"
    # 忙的时候不主动看手机玩电脑：真人忙着就不会顺手开软件刷动态点赞，
    # 这些一律排到闲下来再做（只有 reply 例外，已经在上面放行了）
    if s.get("phase") == "busy":
        return False, "她手头正忙"

    # 睡前收尾（洗漱、收拾、钻被窝）：人已经准备睡了，不会再去开电脑玩。
    # 回话仍然可以——只是短，档位由 situation 的 reply_mode 管。
    if s.get("wind_down"):
        return False, "她准备睡了"

    # 到这里只剩一件事：日程说她在闲，剩下的交给模型判断。
    # 心情、刚聊过、上次做过没有，都写进提示词当上下文，不再一票否决。
    if action == "jealous":
        if not s["private_cold_enough"]:
            return False, "私聊还没冷场"
        if not s["group_active"]:
            return False, "群里也不活跃"

    return True, "ok"


def set_active_lock(minutes=None):
    """主动消息发出后只记一笔「最近活跃」，不再上冷却锁。"""
    GLOBAL["last_active"] = time.time()
    _global_save()


def _pending_add(kind, payload=None):
    pend = GLOBAL.setdefault("pending", [])
    pend = [x for x in pend if x.get("kind") != kind]      # 同类只留最新一条
    pend.append({"kind": kind, "since": time.time(), "payload": payload or {}})
    GLOBAL["pending"] = pend[:]
    _global_save()
    return len(GLOBAL["pending"])


def _pending_clear(kind):
    """某个动作已经真发过了，就把队列里的同类清掉，别重复补发。"""
    pend = [x for x in (GLOBAL.get("pending") or []) if x.get("kind") != kind]
    if len(pend) != len(GLOBAL.get("pending") or []):
        GLOBAL["pending"] = pend
        _global_save()


def _run_pending(item):
    """真正执行一条攒下来的动作。"""
    from 核心 import 定时任务
    kind = item.get("kind")
    if kind == "jealous":
        # 到点重新判一次：冷却过了没有、这会儿忙不忙、他是不是还在群里说
        line = jealous_message()
        if not line:
            log("[仲裁] pending 吃醋到点重判，这次不吃")
            return
        owner = str(cfg_get("owners")[0])
        reply_like_human("private", owner, line)
        set_active_lock()
        return
    table = {"greet": "do_auto_greet", "play": "do_auto_play", "qzone": "do_auto_qzone",
             "signature": "do_auto_signature", "profile_like": "do_auto_profile_like",
             "comment": "do_auto_qzone_comment", "browse": "do_auto_qzone_browse"}
    if kind == "poke":
        from 通道 import 消息通道
        消息通道.do_random_poke()
        return
    fn = getattr(定时任务, table.get(kind, ""), None)
    if fn:
        fn()


def drain_pending():
    """把攒着的主动动作补发出去。返回补发条数。"""
    pend = list(GLOBAL.get("pending") or [])
    if not pend:
        return 0
    if time.time() - (GLOBAL.get("last_active") or 0.0) < 60:
        log("[仲裁] 60 秒内刚发过消息，pending 稍后再补")
        return 0
    # 她自己在睡、或者手头正忙的时候，攒着的那几条主动话就作废：
    # 忙完再翻旧账更奇怪，直接清掉
    from 核心.框架.能力 import 取能力
    situation = 取能力("情绪.situation", lambda: {})
    phase = situation().get("phase")
    if phase in ("sleep", "busy"):
        log("[仲裁] 她正在%s，攒着的 %d 条主动动作作废"
            % ("睡觉" if phase == "sleep" else "忙", len(pend)))
        GLOBAL["pending"] = []
        _global_save()
        return 0

    now = time.time()
    keep, done = [], 0
    for item in pend:
        kind = item.get("kind")
        if now - (item.get("since") or now) > 7200:
            log("[仲裁] pending 过期丢弃：%s" % ACTION_LABEL.get(kind, kind))
            continue
        ok, why = can_do(kind)
        if not ok:
            keep.append(item)
            continue
        try:
            _run_pending(item)
            done += 1
            log("[仲裁] pending 补发：%s" % ACTION_LABEL.get(kind, kind))
        except Exception as e:
            log("[仲裁] pending 执行失败 %s: %s" % (kind, e))
            keep.append(item)
    GLOBAL["pending"] = keep[:]
    _global_save()
    return done


def minutes_since(ts):
    if not ts:
        return None
    return int((time.time() - float(ts)) / 60)


def ago_text(minutes):
    """「多久以前」给她看的说法：只给口语档位，不给精确分钟。

    为什么：现场里写「47 分钟前」，她张嘴就是「你都 47 分钟没回我了」——
    人不会掐表说话，那是一台仪表盘在撒娇。所以一律换成模糊档：
    刚才 / 没多大会儿 / 一刻钟前 / 小半个钟头前 / 半个多钟头前 /
    一两个钟头前 / 三四个钟头前 / 大半天前 / 昨天 / 好些天前。
    """
    if minutes is None:
        return "还没"
    m = int(minutes)
    if m <= 1:
        return "刚才"
    if m <= 5:
        return "没多大会儿前"
    if m <= 15:
        return "一刻钟前"
    if m <= 35:
        return "小半个钟头前"
    if m <= 75:
        return "半个多钟头前"
    if m <= 150:
        return "一两个钟头前"
    if m <= 300:
        return "三四个钟头前"
    if m <= 720:
        return "大半天前"
    if m <= 1800:
        return "昨天"
    return "好些天前"


def check_can_trigger(kind):
    """薄壳：统一走 can_do。"""
    return can_do(kind)


def _ask_reply(kind, sit, text):
    """问模型这条消息回不回；模型不可用返回 (None, 原因)。"""
    try:
        from 核心.框架.模型判断 import should_reply
        return should_reply(kind, sit, text)
    except Exception as e:                        # noqa: BLE001
        log("[判断] 回复判断失败: %s" % e)
        return None, "判断层异常"


def _say(instruction, max_tokens=40, context=None):
    """让模型现写一句；写成这样是为了满足「所有输出都要经过思考」。

    写不出来返回空串，调用方据此干脆不说——绝不念稿。
    context 传最近的对话，避免她刚说完「快去上班」又吃醋「上班和我谁重要」。
    """
    from 核心.框架.能力 import 取能力
    compose = 取能力("情绪.compose", lambda *a, **k: '')        # 延迟导入，避免循环
    return compose(instruction, max_tokens=max_tokens, context=context)


def _compose_jealous(sit):
    """现场写一句吃醋的话，最近说过的三句明确要求别再重复。

    写不出来返回空串：宁可不吃醋，也不念写死的台词。
    """
    recent = [str(x) for x in (GLOBAL.get("jealous_recent") or [])]
    avoid = ("\n下面这几句说过，别再重复：\n- " + "\n- ".join(recent)) if recent else ""
    cold = sit.get("private_cold")
    hot = sit.get("group_hot")
    instruction = ASK_JEALOUS % (
        (("%d 来分钟" % cold) if (cold is not None and cold <= 120) else "好一阵"),
        ago_text(hot) if hot is not None else "刚才",
        avoid,
        (ago_text(minutes_since(GLOBAL.get("jealous_at")))
         if GLOBAL.get("jealous_at") else "还没抓过"),
        # 刚在私聊开过口这件事，只当现场说给她听：要不要跑群里阴阳，她自己定
        ("\n你%s刚在私聊里开口，还在等他的回音——这会儿跑群里说一句，"
         "他可能觉得你在追着他念。"
         % ago_text((time.time() - float(GLOBAL.get("last_bot_private") or 0)) / 60)
         if GLOBAL.get("last_bot_private") else ""))
    line = _say(instruction, max_tokens=40)
    if not line:
        log("[仲裁] 吃醋的话没写出来，这次不抓包")
        return ""
    recent.append(line)
    GLOBAL["jealous_recent"] = recent[:]
    GLOBAL["jealous_last_line"] = line
    _global_save()
    return line


def jealous_message():
    """私聊冷场、他却在群里聊得正欢 → 吃醋抓包。返回要发的话或 None。"""
    from 核心.框架.能力 import 取能力
    situation = 取能力("情绪.situation", lambda: {})      # 延迟导入，避免循环
    sit = situation()

    # 日程优先：她自己睡着、或者手头正忙的时候，根本没空盯他在群里说过什么
    if sit.get("phase") in ("sleep", "busy"):
        return None

    # 你们正在同一个群里聊着：这不是冷落，是人家在群里跟你说话呢
    if group_chatting():
        return None

    now = time.time()

    # 她刚在私聊里开口（报备/追问）还在等回音这件事，不再拦她——只写进台词提示里
    # 让她自己掂量（07:50 那次报备完一分钟就在群里说"私聊就装失忆"，太怪）。

    acfg = cfg_get("情绪引擎.arbiter")
    # 同一个"他到底理不理我"只问一遍：她上次抓包之后，只要他还没回私聊，
    # 就不能接着抓——他在群里说十句，她就连着私聊问十遍，那不叫吃醋，那叫刷屏。
    if GLOBAL.get("jealous_asked"):
        log("[仲裁] 上次抓包他还没回私聊，不追第二遍")
        return None
    # 冷却：抓过包之后这段时间内不再抓（他回话会立刻解开这条）
    cool = float(acfg["jealous_cooldown_minutes"] or 0) * 60
    if cool and now - (GLOBAL.get("jealous_at") or 0.0) < cool:
        return None
    ok, why = can_do("jealous", sit)
    if not ok:
        _pending_add("jealous", {"reason": why})   # 只记一笔，台词到点再写
        log("[仲裁] 吃醋被拦（%s），先记着，条件满足再补" % why)
        return None

    if not bool(acfg.get("jealous_burst")):
        # 默认不跑去群里当众抓包：真人被晾着，顶多是心里堵、回话冷淡，
        # 不会掐着他正活跃的时候跳出来点名算账（那样一眼是剧本）。
        GLOBAL["jealous_at"] = now
        GLOBAL["jealous_asked"] = True
        from 核心.框架.能力 import 取能力
        _set_mood = 取能力("情绪.set_mood", lambda *a, **k: None)      # 延迟导入
        from 核心.框架.能力 import 取能力
        _feel = 取能力("情绪.feel", lambda *a, **k: None)
        _set_mood("ignored")
        _feel("吃醋", 35, "私聊被晾着，他在群里说得正欢")
        log("[仲裁] 私聊被晾着，心里记一笔，回话自然冷下来（不主动抓包）")
        return None

    text = _compose_jealous(sit)
    if not text:
        return None                       # 写不出来就不抓这个包
    GLOBAL["jealous_at"] = now
    GLOBAL["jealous_asked"] = True         # 这笔账挂着，等他回私聊才消
    from 核心.框架.能力 import 取能力
    set_mood = 取能力("情绪.set_mood", lambda *a, **k: None)
    _feel2 = 取能力("情绪.feel", lambda *a, **k: None)   # 延迟导入，避免循环
    set_mood("angry", acfg["angry_minutes"])
    _feel2("吃醋", 50, "当众抓包了他")
    _pending_clear("jealous")          # 已经发了，队列里那条别留着重复补
    _global_save()
    log("[仲裁] 抓包：私聊冷了 %s 分钟，群里 %s 分钟前还在说 → 吃醋（发群里 %s）"
        % (sit["private_cold"], sit["group_hot"], GLOBAL.get("last_group_gid") or "无"))
    return text


def paused():
    """PAUSE 在 = 只提议不动手（文档 A R9）。写在 全局.yaml，重启也认。"""
    return bool(GLOBAL.get("pause"))


PANEL_MAX = int(cfg_get("框架.self.panel_max_chars")) or 10 ** 9   # 0 = 不限


def self_panel_text():
    """她自己的「我·此刻」面板：只读现有状态，≤300 字符。

    和 radar_text 一样是提示词的一块，不再单独存一份文件——
    文档 A 要的是"旁边的自我层"，不是第二个状态库。
    """
    from 核心.框架.能力 import 取能力
    mood_now = 取能力("情绪.mood_now", lambda: 'normal')
    current_activity = 取能力("生活.current_activity", lambda: {})
    _ls = 取能力("记忆.latest_self_line")
    latest_self_line = _ls if _ls else (lambda: "")
    _op = 取能力("学习.open_project")
    _oq = 取能力("学习.open_questions")
    open_project = _op if _op else (lambda: None)
    open_questions = _oq if _oq else (lambda limit=1: [])

    mood = {"normal": "心情还行", "angry": "生着闷气", "ignored": "有点被冷落"}.get(
        mood_now(), "心情还行")
    act = current_activity() or {}
    where = act.get("title") or "闲着"
    state = "睡着" if act.get("sleep") else ("忙" if act.get("busy") else "空闲")
    lines = ["【我·此刻】我是伊蕾娜。嘴硬心软、护短、先怼再给台阶。",
             "此刻：%s｜%s（%s）" % (mood, where, state)]
    proj = open_project()
    if proj:
        lines.append("我在做：%s" % proj)
    q = open_questions()
    if q:
        lines.append("我最近想知道：%s" % q)
    last = latest_self_line()
    if last:
        lines.append("昨天我给自己记的是：%s" % last)
    lines.append("我可以说不，也可以说不知道。")
    text = "\n".join(lines)
    return text[:PANEL_MAX].rstrip() + ("…" if len(text) > PANEL_MAX else "")


def self_panel_for(key):
    """要不要把面板拼进提示词：开关开 + 这个会话今天还没注过。

    默认关（文档 P2）。开关在 行为规则.yaml 的 self.panel_inject。
    """
    if not bool(cfg_get("框架.self.panel_inject")):
        return ""
    stamp = "%s:%s" % (time.strftime("%Y-%m-%d"), key)
    if str(GLOBAL.get("panel_injected") or "") == stamp:
        return ""
    try:
        text = self_panel_text()
    except Exception as e:                                    # noqa: BLE001
        log("[自我层] 面板生成失败，跳过注入：%s" % e)
        return ""
    if not text:
        return ""
    GLOBAL["panel_injected"] = stamp
    _global_save()
    log("[自我层] 面板注入一次（%d 字）" % len(text))
    return "\n\n" + text


def radar_text():
    """给大模型的跨频道雷达。"""
    lp = minutes_since(GLOBAL.get("last_private"))
    lg = minutes_since(GLOBAL.get("last_group"))
    lq = minutes_since(GLOBAL.get("last_qzone"))
    from 核心.框架.能力 import 取能力
    _mood_now = 取能力("情绪.mood_now", lambda: 'normal')   # 延迟导入
    fmt = lambda m: "还没聊过" if m is None else ago_text(m)
    return ("\n\n【跨频道雷达】这是真实数据，别瞎猜：\n"
            "- 老主顾最后一次找你私聊是 %s。\n"
            "- 老主顾最后一次在群里说话是 %s。\n"
            "- 你最后一次在空间互动是 %s。\n"
            "- 你当前的心情是 %s。\n"
            "请根据这些真实情况，决定你现在该温柔、吃醋、生气还是高冷。"
            % (fmt(lp), fmt(lg), fmt(lq), _mood_now()))


def rules_prompt(*keys):
    """把 数据/通用规则.yaml 里 rules 的规矩拼进提示词（一个人格一套，账号通用）。

    这些原本是 py 里写死的清单（哪些软件能开、哪些词该反问、有人打探管理员怎么应付…），
    都是「怎么判断」的事。判断交给模型照规矩做，代码只留接口和节流。
    keys 为空就把整段规矩都给。
    """
    rules = CFG.get("rules")
    if not isinstance(rules, dict):
        return ""
    picked = [(k, rules.get(k)) for k in keys] if keys else list(rules.items())
    lines = []
    for _name, val in picked:
        if isinstance(val, (list, tuple)):
            val = "\n".join("- %s" % str(v).strip() for v in val if str(v).strip())
        val = str(val or "").strip()
        if val:
            lines.append(val)
    if not lines:
        return ""
    return ("\n\n【你自己的行事规矩】这些是你自己定的，按它判断，别等人重复：\n"
            + "\n".join(lines))


def clock_note(now=None, 精确=False):
    """时间口径：给所有「要说出几点」的提示词用。

    0 点以后到今天天亮前才算凌晨；23 点刚过还是今晚的深夜。
    不给这口径，模型看到「现在 23:02」+「你正睡着」，就会顺口说她凌晨被吵醒。

    **默认不报精确分钟**（精确=False）：模型看到精确分钟就照抄进回复，
    跟 say_time 规则「不许报精确的分钟数」直接矛盾。只说大概时段。
    真要报钟点（被问「几点了」、设提醒）才用 精确=True。
    """
    now = now or time.localtime()
    hhmm = time.strftime("%H:%M", now)
    hour = now.tm_hour
    if hour < 6:
        段 = "凌晨，天还没亮"
    elif hour < 9:
        段 = "早上"
    elif hour < 12:
        段 = "上午"
    elif hour < 14:
        段 = "中午"
    elif hour < 18:
        段 = "下午"
    elif hour < 23:
        段 = "今晚，还没到 0 点，别说成凌晨"
    else:
        段 = "今晚的深夜，还没到 0 点，不算凌晨；别说成凌晨、半夜起夜或天快亮"
    if 精确:
        return "%s（%s）" % (hhmm, 段)
    return 段


def self_action_text(window_min=45):
    """她自己动过电脑的记录，给聊天提示词用（冲浪日志 + 求助现场）。

    为什么要这段：冲浪（自己玩电脑）和聊天是两条隔离的流程，冲浪的动作
    只喂给「下次冲浪开什么」，从来进不了聊天上下文。于是她 40 秒前刚开过迅雷，
    被人问「你用迅雷干嘛」时手里一条凭据都没有，只能凭人设嘴硬说「我没用迅雷」。
    这里把最近几笔自己的动作 + 还在时效内的求助现场交给大模型，让她认账。
    """
    lines = []
    now = time.time()
    try:
        from 核心.框架.能力 import 取能力
        _le = 取能力("冲浪.load_explore")
        hist = _le()[:] if _le else []
    except Exception:                             # noqa: BLE001
        hist = []
    for item in hist:
        if not isinstance(item, dict):
            continue
        summary = str(item.get("summary") or "").strip()
        ts = (item.get("ts") or 0.0)
        if not summary or ts <= 0:
            continue
        if now - ts > 180 * 60:                    # 太久远的不算「刚做过」
            continue
        gap = int((now - ts) // 60)
        when = ago_text(gap)
        lines.append("- %s：%s" % (when, summary))
    reason = str(HELP_STATE.get("reason") or "").strip()
    if reason and now - (HELP_STATE.get("ts") or 0.0) <= window_min * 60:
        app = str(HELP_STATE.get("app") or "").strip()
        seen = str(HELP_STATE.get("seen") or "").strip()
        line = "- 刚才：你自己开了%s，被「%s」挡住没法继续，" \
               "截图发给老主顾让他帮你登录/验证" % ("「%s」" % app if app else "个软件", reason)
        if seen:
            line += "（屏幕上写着：%s）" % seen
        lines.append(line)
    if not lines:
        return ""
    return ("\n\n【你自己刚动过电脑】下面这些是你自己干的，不是对方编的；"
            "他问起来就照实认、说清楚你在干什么，别装没这回事、也别否认：\n"
            + "\n".join(lines))


