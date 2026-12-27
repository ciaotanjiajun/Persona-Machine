"""路径与目录约定：源码根、数据目录、人格目录、卡片归类。

只做「文件该放哪」的判断，不读写业务内容，也不依赖其他框架模块。
运行状态.py 会把这些名字原样 re-export，旧调用方无需改动。
"""


import os
import sys
import time


def _find_src():
    """从本文件的 源码/核心/框架 结构定位项目，不依赖项目目录名。"""
    源码根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    return os.path.dirname(源码根)

SRC_DIR = _find_src()                       # <Bot>/机器
机器根 = SRC_DIR                             # 机器人本体（代码 + 数据 + 素材）
仓库根 = os.path.dirname(SRC_DIR)            # <Bot>（它旁边还住着 连接/ 和 备份/）

BASE = SRC_DIR                                              # <Bot>/机器

VENDOR_DIR = os.path.join(仓库根, "vendor")
if VENDOR_DIR not in sys.path:
    sys.path.insert(0, VENDOR_DIR)

数据根 = os.environ.get("QQBOT_DATA_DIR") or os.path.join(机器根, "数据")
CONFIG_DIR = os.path.join(数据根, "config")        # 机器级配置（几个人格共用）
人格根 = os.path.join(数据根, "人格")           # 一个人格一个目录：数据/人格/<人格>/
ASSETS_DIR = os.path.join(数据根, "素材")
MEDIA_ROOT = os.path.join(数据根, "media")
LOG_DIR = os.path.join(数据根, "日志")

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
    "学习卡片.yaml": "学习卡 | 自动维护：是 | 本账号的聊天样本、上次总结时间，总结完清空（经验不在这里，在同目录 学习经验.yaml）",
    "通用规则.yaml": "通用规则 | 自动维护：否 | 全账号共用的禁令与口径：不许承认是 AI、不许提管理员、别当顾问……",
    "学习经验.yaml": "学习经验 | 自动维护：是 | 她自己攒的经验条，跟人格走、一人格一套",
    "路线状态.yaml": ("路线卡 | 自动维护：是 | 桌面操作的旧路：目标 → 步骤摘要 + 成功/失败计数，"
                     "连续失败两次自动丢掉重探"),
    "承诺状态.yaml": ("承诺卡 | 自动维护：是 | 她答应的事、他答应的事各一本账："
                     "到点没做欠 1 分，再没做翻倍 2→4→8，攒够了才真不高兴"),
    "表情状态.yaml": "表情卡 | 自动维护：是 | 图库最近发过哪些、上次发送时间",
    "网络配置.yaml": ("网络配置 | 自动维护：否 | 监听口 + 端点表（一个号一段：uin/地址/token），"
                     "人格由启动参数定，备份不含本文件"),
    "密钥配置.yaml": "密钥 | 自动维护：否 | Bot脑子、生图、语音模型几把 Key、B 站登录态，别外传",
    # 后面加的卡片在此补头注释，分类靠这一行
    "群近况.yaml": "群近况 | 自动维护：是 | 每个群最近在聊什么、群里出现过谁，可从全量记录重建",
    "目的状态.yaml": "目的状态 | 自动维护：是 | 她心里挂着的事：想弄明白、想玩、想分享、想要",
    "屏幕所见.yaml": "屏幕所见 | 自动维护：是 | 自己逛的时候屏幕上看到的内容",
    "私梗词典.yaml": "私梗词典 | 自动维护：是 | 她自己攒的梗，词=意思",
    "维护状态.yaml": "维护状态 | 自动维护：是 | 夜间维护进度、梗库标记",
}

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
    """这个进程伺候哪个人格 —— 只认启动入口 --人格 设的 QQBOT_人格。"""
    名 = str(os.environ.get("QQBOT_人格") or "").strip()
    if not 名:
        raise RuntimeError("未指定人格：请用 launcher.py --人格 <人格名> 启动")
    return 名

人格 = _detect_人格()                                 # 人格名 = 数据/人格/ 下的目录名
DATA_DIR = os.path.join(人格根, 人格)                 # 这个人格的数据目录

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

SUBDIR_YAML = "配置"
SUBDIR_STREAM = "流水"

SUBDIR_AUTO = "自动维护"
SUBDIR_MANUAL = "人工维护"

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
    """在 配置/自动维护、配置/人工维护 里找这张卡，返回现成的那个。"""
    base = account_dir(SUBDIR_YAML)
    for sub in (SUBDIR_AUTO, SUBDIR_MANUAL):
        p = os.path.join(base, sub, name)
        if os.path.exists(p):
            return p
    return ""

DIR_BY_NAME = {
    # 记忆：关于人与事的长期东西
    "记忆卡片.yaml": "记忆", "日记卡片.yaml": "记忆", "日记原稿": "记忆",
    # 对话：群聊归群聊、私聊归私聊
    "群聊记录.jsonl": "对话", "私聊记录.jsonl": "对话",     # 她参与的轮次（喂模型用）
    "群聊全档.jsonl": "对话", "私聊全档.jsonl": "对话",     # 每条消息（档案用）
    # 缓存：都能从上面重建
    "记忆向量.json": "缓存",
}

def _data_path(name):
    """本账号的数据文件，按格式和归属落到对应目录。

    yaml/yml → 归属目录/配置/自动维护/ 或 配置/人工维护/（看头注释）
    jsonl/json → 归属目录/流水/
    归属目录 = 数据/人格/本体/（在 本体名录 里）或 数据/人格/<QQ>/（其余）
    目录（无扩展名）→ 同 yaml 规则
    """
    name = str(name)
    基 = DATA_DIR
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
            return found                       # 已归类，就用现成的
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

def _machine_path(name):
    """机器级配置：数据/name（换机可能要改的那几份，几个人格共用）。"""
    return os.path.join(CONFIG_DIR, name)

def _人格配置路径(name, 人=""):
    """人格级配置：数据/人格/<人>/name —— 一人格一份，几个人格跑在同一台机器上也不打架。"""
    人 = str(人 or 人格 or "").strip()
    return os.path.join(人格根, 人, name) if 人 else ""

PERSONA_PATH = _data_path("人设卡片.yaml")

SECRETS_PATH = _machine_path("密钥配置.yaml")

REPLY_PATH = _data_path("模型配置.yaml")

BEHAVIOR_PATH = _data_path("行为规则.yaml")

PLATFORM_PATH = _data_path("平台配置.yaml")

OUTFIT_PATH = _data_path("换装皮肤.yaml")

PLUGINS_PATH = [_data_path(f"{名}.yaml") for 名 in
                ("记忆学习", "网络梗库", "动作路线", "生活现场", "情绪引擎",
                 "定时维护", "好友关系")]

RULES_PATH = _machine_path("通用规则.yaml")

PARAMS_PATH = _machine_path("参数配置.yaml")   # 只剩基础节奏（线程节拍/缓存/日志），机器级、账号通用

NETWORK_PATH = _人格配置路径("网络配置.yaml")

LOG_PATH = os.path.join(LOG_DIR, "bot.log")
