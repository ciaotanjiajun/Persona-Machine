"""全局运行状态与基础设施：路径、配置、日志、YAML 往返读写、会话与各类共享状态。

其他模块只从这里取「状态」，不在这里写业务逻辑，避免循环依赖。
"""

import json
import os
import random
import re
import sys
import threading
import time
from collections import OrderedDict, deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ruamel.yaml import YAML

from core.framework.path import (
    _find_src, SRC_DIR, 机器根, 仓库根, BASE, VENDOR_DIR, 数据根, CONFIG_DIR, 人格根,
    ASSETS_DIR, MEDIA_ROOT, LOG_DIR, _读平铺yaml, _detect_人格, 人格, DATA_DIR,
    _clean_stale_tmp, _STALE_TMP, SUBDIR_YAML, SUBDIR_STREAM, SUBDIR_AUTO, SUBDIR_MANUAL,
    AUTO_DIRS, YAML_HEADERS, account_dir, card_kind, _find_card, DIR_BY_NAME, _data_path,
    _machine_path, _人格配置路径, PERSONA_PATH, SECRETS_PATH, REPLY_PATH, BEHAVIOR_PATH,
    PLATFORM_PATH, OUTFIT_PATH, PLUGINS_PATH, RULES_PATH, PARAMS_PATH, NETWORK_PATH, LOG_PATH,
)
from core.framework.context import _当前, 设当前号, 当前号, 设平台, 平台
from core.framework.logger import _log_lock, _是测试进程, _early_log, log
from core.framework.config_load import NETWORK_KEYS, 网络缺什么, required_missing
from core.framework.config import (
    CFG, SELF_QQ, SELF_NICK, SELF_QQ_DIR, _detect_self_qq, cfg_get, 主号, 端点, 端点表, 端点当前, 我的号,
    插件模式, 模式档, 默认模式, 模式归一, 是预设, 是模型判断, maybe_reload_config, 端口占用者,
)

from core.framework.storage import (
    _YAML, TS_FMT, TS_FILE, TS_KEYS, TS_SUFFIXES, is_ts_key, ts_out, ts_in, _ts_walk,
    _is_state_file, yaml_load, _YAML_LOCK, yaml_dump, _JSONL_LOCK, jsonl_read,
    jsonl_append, yaml_write_raw,
)

from core.framework.chan_api import _通道接口, 绑定通道接口
from core.framework.text import _平文本
from core.framework.session import (
    SESSIONS, LAST_ME_TS, SKIP_STAT, _IRT_COOLDOWN, SENT_IDS, SENT_LOCK,
    remember_sent, sent_by_me, SESS_MAX, SESS_LOCK, SESS_LOCK_KEEP,
    get_history, rebuild_sessions, push_turn, reset_history,
)
from core.framework.group_chat import (
    _IRT_CTX, _IRT_CTX_REBUILD_LINES, _IRT_CTX_SHRINK_LINES, _IRT_CTX_TTL, _群聊快照,
    LAST_GROUP_REPLY, GROUP_RECENT, GROUP_KEEP, LAST_GROUP_SPEAKER, LAST_REPLY_TARGET,
    USER_LINES, 跨渠道_LINES, INTERJECT_TIMES, GROUP_SEEN, GROUP_SPOKE, GROUP_SAID,
    GROUP_MEMBERS, GROUP_MEMBERS_TS, GROUP_NAMES, _QQ_GROUPS, 群显示名, 会话显示名,
    群友显示名, 群友昵称, qq_group_ids, note_group_message, load_group_recent,
    refresh_group_members, load_user_lines, scrub_qq, group_roster, group_ctx_text,
    is_reply_to_me, looks_reply_to_me, _repl,
)

from core.framework.global_state import (
    GLOBAL_PATH, GLOBAL, _global_load, _global_save, 群请求快照, 存群请求,
    待回复快照, 存待回复, 说过快照, 存说过, clear_jealous_asked,
)
from core.framework.metrics import (
    BOT_START, STATS, STATS_LOCK, bump_stats, WEB_CACHE, META_STAT, 记心跳, 心跳们, RECV_STAT,
)
from core.framework.persona_prompt import (
    HELP_STATE, persona_name, scene_now, _换装能力, outfit_now, current_version, look_text,
    minutes_since, ago_text, PANEL_MAX, self_panel_text, self_panel_for, radar_text,
    rules_prompt, clock_note, self_action_text,
)
from core.framework.reply_policy import (
    ASK_INTERJECT_HEAD, ASK_INTERJECT_TAIL, ASK_JEALOUS, ASK_WOKEN, ASK_WOKEN_ANGRY, ASK_BUSY,
    note_group_spoke, group_at_too_frequent, group_too_frequent, _just_spoke,
    回复类型名, reply_gate, 过闸, chance_pass, should_interject,
    SEND_EPOCH, EPOCH_OWNER, DM_STATE, send_epoch, bump_epoch, 认领, 收工, OWNER_TTL, 谁在回,
    dm, note_user_msg, note_bot_msg, low_content, reply_like_human, busy_line, busy_should_reply,
    private_guard, _ask_reply, _say,
)
from core.framework.proactive import (
    touch_private, touch_group, group_chatting, touch_qzone, ACTION_LABEL, can_do, set_active_lock,
    _pending_add, _pending_clear, _run_pending, drain_pending, check_can_trigger,
    _compose_jealous, jealous_message, paused,
)




# 顶层只有两块（2026-11-23）：连接/ 管「怎么连上 QQ」，机器/ 管「机器人自己」。
#   机器/  机器人本体：launcher.py · src/（代码）· data/（数据）· scripts/ · 控制台在 src/控制台/
#   连接/  桥：人格/ QQ/ OneBot/ 面板/  + 连接侧的文档
#   备份/  两边的历史快照，刻意留在顶层（它是「别处」的副本，不属于任何一边）



# 目录分工（2026-11-23）：**一个人格一个进程**，人格级的东西全跟着人格目录走。
#   机器/数据/配置/            机器级（几个人格共用）：密钥配置.yaml、参数配置.yaml、
#                          通用规则.yaml、学习经验.yaml
#   机器/数据/人格/<人格>/  一个人格 = 一个「她」：记忆、日记、人设、情绪、日程、对话，
#                          外加**她自己的 网络配置.yaml**（监听口 + 端点表）
#                          一个人格可以有多个号（小号、大号都是她），共用这一份记忆
#   机器/数据/媒体/<号>/    那个号收到的图片/文档/音乐/视频/语音
#   机器/ 代码在 src/（核心 通道 系统 控制台）· 日志在 数据/日志 · 素材在 数据/素材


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
        return "没配端点（网络配置.yaml 里缺 端点: 一段）"
    片 = []
    for 条 in 表:
        片.append("%s %s" % (
            条["uin"] or "?",
            (条["url"] or "没配地址")
            + ("（在听）" if endpoint_alive(条["uin"]) else "（没在听，等它起来）")))
    return "%d 个端点 | %s" % (len(表), " · ".join(片))












# 目录分工（2026-11-23 收口）：**数据/人格/ 里只有「她」**。
#   数据/人格/<人格>/配置/人工维护/   人一条条挑的：人设、行为规则、模型
#   数据/人格/<人格>/配置/自动维护/   程序自己写的状态卡：情绪、日程、目的、学习…
#   数据/人格/<人格>/记忆|对话|流水|缓存/
# 协议端自己的缓存（uid 表、名单快照）**不在这里**：那是连接的事，
# 在 连接/人格/<人格>/<软件>/<uin>/运行时/ 下。机器人连「有几个号」都不该知道。
# 配置目录再分两层：程序自己会改写的是「自动维护」，只由人改的是「人工维护」。
# 判据就是每张卡第一行的头注释（YAML_HEADERS 里写着 自动维护：是 / 否）。

# 目录型的归到自动维护（原稿是程序写的）








# 数据按"是什么"分目录，不按扩展名猜：
#   配置/   人改的卡（人工维护）＋ 程序改写的状态卡（自动维护）
#   记忆/   记忆卡片、日记卡片、日记原稿
#   对话/   上下文（她参与的轮次）、全量记录（每条消息）
#   缓存/   可从上面重建的东西：记忆向量、群近况
#   流水/   只增不改的审计流水（记忆账本）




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
    cut_str = _t.strftime(TS_FMT, _t.localtime(cut))    # .jsonl 用（TS_FMT 可读格式）
    cut_log = _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(cut))  # .log 用（同 TS_FMT）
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
                        head = line[:19]
                        if len(head) == 19 and head[4] == "-" and head[13] == ":" and head < cut_log:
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





# ---------------- 时间戳：磁盘一种写法，内存一种类型 ----------------
# 磁盘：一律 "2026-11-14 10:25:01"（TS_FMT = %Y-%m-%d %H:%M:%S）。可读格式。
# 内存：一律 float（epoch 秒）。代码里比较、相减，都是数字。
# 转换只发生在四个边界：yaml_load、yaml_dump、jsonl_read、jsonl_append。
# "这是不是时间字段"只看键名（TS_KEYS + 后缀规则），**不靠值的大小或长相去猜**——
# 以前既看键名又看数值大小，还兼容四种写法，结果 QQ 号可能被写成日期、
# 时间写错格式却静默变成 0，出了问题只能靠猜。













# 每个数据文件的头注释：程序覆写时自动补回，保证注释不丢。
# 规范：一行 `# <标签>（自动维护：是/否）：<一句话>`。
#   是 = 程序写、你别手改；否 = 你写、程序只读。
# 下面「否」的几个是配置卡，「是」的都是程序维护的状态文件。










# ---------------- 流水（.jsonl）：一行一条，只增不改 ----------------







# 配置三分天下：
#   人设.yaml —— 人设/温度/延迟/概率等逻辑参数
#   密钥配置.yaml —— 只放 API Key：brain_key 给对话，image_key 给生图
#   网络配置.yaml —— 监听端口、OneBot 地址与 token
# 各张卡在 配置/自动维护、配置/人工维护 里；下面这些路径常量必须在这儿先定好。
# 永久测试（`python3 核心/框架/测试*.py`）在同一个进程里直接调插件函数，插件里的
# log() 会把测试故意造的假故障（「读素材上限失败」「读群近况上限失败」「探群友空间失败」…）
# 写进生产 bot.log，看日志的人会当成线上出错。测试进程只打印、不落盘；
# 线上进程（启动入口 / 插件宿主 / 控制台后端）argv[0] 不是测试脚本，照写不变。


# 通道接口由启动入口装配时注入（依赖倒置：运行状态不 import 通道）。




# ---------------------------------------------------------------- 端点表
# 一个号一段：谁投递进来（event.self_id）就用谁的地址和 token 回话。
# 以前是全局一个地址 —— 第二个号一接上，她就会拿小号的身份在大号群里说话。


# 当前线程正在替哪个号干活：协议端投递进来时按 event.self_id 设，
# 这一条线程里所有 onebot_api 调用都用那个号的地址 —— 44 处调用不用各带一个参数。














# 每个插件的行为模式（2026-12-04 用户：「给所有的插件都添加几个设置：
# 1.预设 2.模型判断」）。两档含义：
#   预设      —— 按配置写死的规则走，不问模型（省 token、可预测）
#   模型判断  —— 每次让模型决定（更像人，但要花调用）
# 写在各插件配置卡的 <插件名>.模式，没写/写错按「模型判断」（更像人的那个）。











# 配置缺项就地停住：宁可开不起来，也不要带着代码里的旧默认值悄悄跑。
_missing_cfg = required_missing(CFG) + 网络缺什么(CFG)
if _missing_cfg:
    log("配置不全，不能启动：共缺 %d 项（原来写在哪个文件，就补回哪个文件）"
        % len(_missing_cfg))
    for _path, _where in _missing_cfg:
        log("  %s 缺少：%s" % (_where, _path))
    log("补完再启一次。这些项以前由代码里的默认值兜着，现在只认配置文件。")
    sys.exit(1)



# 派生会话时记"她上一条说的是什么时候"，用来把连着发的几个气泡并回一条


# 群近况不设上限：一条不丢（内存和 缓存/群近况.yaml 都留着），
# 注入多少不在这里管——由组装处按 1M 的 80% 那条线截




# 软件清单归 网络梗库 插件（2026-12-03 用户「网络在用就放网络」），自动扫 .desktop。
# 这儿不再存一份：清单只有一份真相，别再挂个 APPS 让人抄回来。





# 注意：load_group_recent() 不在这里调。它要读 聊天档案，而 聊天档案 反过来
# import 本模块——模块导入期调用会撞上"部分初始化"的循环导入。
# 由 启动入口 在全部模块加载完之后显式调用一次。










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


# 主动行为清单。bili 是 2026-11-23 加的：上 B 站（走连接那边的哔哩哔哩协议端），
# 跟 play（开本机软件玩）分开 —— 一个碰键鼠、一个只走接口。
AUTO_KINDS = ("signature", "qzone", "profile_like", "greet", "poke",
              "qzone_browse", "qzone_comment", "play", "bili", "douyin")

LAST_USER_MSG = {}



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


# ---------------- 跨频道统一事件仲裁器 ----------------
