"""群聊状态：群近况、成员名单、显示名、群上下文与回复识别。

数据容器都在这（GROUP_RECENT / GROUP_MEMBERS / ...），运行状态.py 原样 re-export。
只依赖配置/日志/上下文/通道接口/文本等叶子模块。
"""

import re
import threading
import time
from collections import deque

from core.framework.config import CFG, SELF_QQ, cfg_get, 端点表, 我的号
from core.framework.logger import log
from core.framework.context import 平台
from core.framework.chan_api import 通道接口 as _通道接口
from core.framework.text import _平文本


_IRT_CTX = {}                 # gid -> {"snap": [...], "n": 冻结时 GROUP_RECENT 行数, "ts": 冻结时间}

# 小米 MiMo 官方 Prompt Cache 是「连续前缀匹配」：从第一条 system 起逐 token 比对，
# 中间改一个字节就让它及其后整段作废，只有尾部追加不破坏已缓存前缀
# （官方定价 命中 ¥0.025 vs 未命中 ¥3.00 / 百万，差 120 倍；见官方 issue #2882）。
# 旧实现攒够 120 新行就 snap = cur[-80:] 滑动重截：新旧窗口完全不重叠，
# 整段群快照从第一行起全变 → 读空气缓存周期性整片归零。
# 改成「只追加、不重截」：攒够新行并进快照尾部，旧字节一个不动，前缀长期稳定。
_IRT_CTX_REBUILD_LINES = 120  # 攒够这么多新行就往快照尾部追加一次（只增不改），与旧版重建频率一致
_IRT_CTX_SHRINK_LINES = 240   # 快照超过这个行数才整体收缩一次，防无限膨胀（低频冷）
_IRT_CTX_TTL = 7200.0         # 保留兼容导出；追加式快照不再因超时主动作废


def _群聊快照分段(gid, keep=80):
    """给读空气的群聊上下文：返回 (冻结快照, 之后的新行)。

    冻结快照只做尾部追加、绝不滑动重截，前缀才能长期命中 MiMo Prompt Cache；
    只有首尾对不上或超过收缩上限时才重建一次。每轮变化的现场提示仍留动态 user。
    """
    key = str(gid)
    cur = list(GROUP_RECENT.get(key, []))
    st = _IRT_CTX.get(key)
    now = time.time()
    if st and st["snap"] and len(cur) >= st["n"] and cur[st["n"] - 1] == st["snap"][-1]:
        fresh = cur[st["n"]:]
        if len(fresh) < _IRT_CTX_REBUILD_LINES:
            return st["snap"], fresh
        # 尾部追加：把新行并进快照末尾，旧快照字节完全不动 → 已缓存前缀全部保住
        if len(st["snap"]) + len(fresh) <= _IRT_CTX_SHRINK_LINES:
            st["snap"] = st["snap"] + fresh
            st["n"] = len(cur)
            st["ts"] = now
            log("[快照] %s 尾部追加 %d 行 → %d 行" % (
                群显示名(key), len(fresh), len(st["snap"])))
            return st["snap"], []
        _why = "超收缩上限 %d 行" % _IRT_CTX_SHRINK_LINES
    else:
        _why = "对不上(len=%d n=%s)" % (len(cur), st["n"] if st else "无")
    snap = cur[-keep:]
    _IRT_CTX[key] = {"snap": snap, "n": len(cur), "ts": now}
    if st:
        log("[快照] %s 收缩重建：%s" % (群显示名(key), _why))
    return snap, []


def _群聊快照(gid, keep=80):
    """冻结快照 + 之后的新行（一处来源，避免两处各自维护）。"""
    snap, fresh = _群聊快照分段(gid, keep)
    return snap + fresh

LAST_GROUP_REPLY = {}

GROUP_RECENT = {}

GROUP_KEEP = None

LAST_GROUP_SPEAKER = {}

LAST_REPLY_TARGET = {}   # gid -> 上次回复的人

USER_LINES = {}      # uid -> 他最近说的话

跨渠道_LINES = {}    # 统一身份 -> 他最近说的话（跨 QQ/B站/抖音）

INTERJECT_TIMES = {}  # gid -> 最近接话的时间戳

GROUP_SEEN = {}       # gid -> 这个群累计来了多少条（用来数"她说完之后又刷了几条"）

GROUP_SPOKE = {}      # gid -> (她上次在这个群说话的时间, 当时的 GROUP_SEEN)

GROUP_SAID = {}       # gid -> [她说话的时间戳…]，用来算"说太勤了"

GROUP_MEMBERS = {}    # gid -> {uid: 昵称}：只认协议端 get_group_member_list

GROUP_MEMBERS_TS = {}  # gid -> 上次拉名单的时间

GROUP_NAMES = {}      # gid -> 群名（事件 group_name / get_group_list），日志显示用

_QQ_GROUPS = {"ids": set(), "ts": 0.0, "失败": 0.0}

def 群显示名(gid):
    """日志里的群标识：QQ群「群名」(群号)，不知道群名时退化 QQ群 群号。"""
    平 = 平台() or "QQ"
    类 = "QQ群" if 平 == "QQ" else ("%s群" % 平)
    key = str(gid or "").strip() or "?"
    name = str(GROUP_NAMES.get(key) or "").strip()
    return ("%s「%s」(%s)" % (类, name, key)) if name else ("%s %s" % (类, key))

def 会话显示名(key):
    """内部会话键 → 日志里的中文对象（group:123 → QQ群「群名」(123)，private:456 → 私聊 QQ456）。"""
    s = str(key or "")
    if s.startswith("group:"):
        return 群显示名(s.split(":", 1)[1])
    if s.startswith("private:"):
        uid = s.split(":", 1)[1]
        号前缀 = "QQ" if (平台() or "QQ") == "QQ" else ""
        return "私聊 %s%s" % (号前缀, uid)
    return s or "session"

def 群友显示名(gid, uid="", nickname=""):
    """日志里的发言人：昵称/群名片(QQ号)；名单里没名字就退回 QQ号，不吞掉身份。"""
    key = str(gid or "")
    uid = str(uid or "").strip()
    name = str(nickname or "").strip()
    if not name and uid:
        name = str((GROUP_MEMBERS.get(key) or {}).get(uid) or "").strip()
    if name == uid:
        name = ""
    号前缀 = "QQ" if (平台() or "QQ") == "QQ" else ""
    if name and uid:
        return "%s(%s%s)" % (name, 号前缀, uid)
    if uid:
        return "%s%s" % (号前缀, uid)
    return name or "群友"

def 群友昵称(gid, uid):
    """从已拉到的群成员名单里查昵称/群名片；查不到回空串。"""
    uid = str(uid or "").strip()
    if not uid:
        return ""
    return str((GROUP_MEMBERS.get(str(gid or "")) or {}).get(uid) or "").strip()

def qq_group_ids():
    """QQ 端当前的群号表（get_group_list，6 小时缓存）。

    群成员名单只有 QQ 端有（B 站粉丝群、抖音群的协议端都没这个接口）；
    群近况（GROUP_RECENT）里混着抖音群的群号，拿去问 QQ 只会每个白等 30 秒超时。
    """
    now = time.time()
    if _QQ_GROUPS["ids"] and now - _QQ_GROUPS["ts"] < 6 * 3600:
        return _QQ_GROUPS["ids"]
    if now - _QQ_GROUPS["失败"] < 300:
        return set()
    api = _通道接口.get("onebot_api")
    if api is None:
        log("[群聊] 通道接口 onebot_api 未注入，拉不了群列表")
        return set()
    try:
        gl = api("get_group_list")
        rows = (gl or {}).get("data")
        ids = {str(g.get("group_id")) for g in (rows or [])
               if isinstance(g, dict) and g.get("group_id")}
        for g in (rows or []):
            if isinstance(g, dict) and g.get("group_id") and g.get("group_name"):
                GROUP_NAMES[str(g.get("group_id"))] = str(g.get("group_name"))
    except Exception as e:                          # noqa: BLE001
        ids = set()
        log("[群聊] 拉 QQ 群列表失败: %s" % e)
    if not ids:
        _QQ_GROUPS["失败"] = now
        log("[群聊] 拿不到 QQ 群列表，群成员名单这轮不刷")
        return set()
    _QQ_GROUPS["ids"] = ids
    _QQ_GROUPS["ts"] = now
    return ids

def note_group_message(gid, nickname, text, uid="", group_name=""):
    """记一句群聊。带上 QQ 号：光有昵称，一整个话题里谁也分不清是谁。"""
    if not text:
        return
    key = str(gid)
    uid = str(uid or "")
    if group_name:
        GROUP_NAMES[key] = str(group_name)
    if uid and not str(nickname or "").strip():
        nickname = 群友昵称(key, uid)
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

def load_group_recent():
    """开机把群近况重建出来：**只从 对话/群聊全档 这一份存档来**。

    群近况本来是从群消息切出来的视图，不再单独存一份（避免两个真相）。

    2026-12-18：一条回复以前会被记三遍（引用气泡 / 第二个气泡 / 整条），
    群近况里就出现「我：哈？」「我：谁跟你说的…」「我：哈？ 谁跟你说的…」，
    模型读到自己复读三遍，接话也跟着前言不搭后语。这里把同一串
    （她连发、间隔 ≤120s）里被整条包含的分片去掉，只留最长的那条。
    """
    size = GROUP_KEEP
    try:
        from core.framework.chat_archive import all_items as _all
        rows = _all("group")
    except Exception as e:                        # noqa: BLE001
        log("[群聊] 读群聊全档失败: %s" % e)
        return
    if not rows:
        return
    GROUP_RECENT.clear()
    _收 = {}                                      # gid -> [(行, 平文, 时间, 是我说的)]
    _丢 = {}                                      # gid -> 丢掉的分片条数
    for it in rows:
        gid = str(it.get("chat") or "")
        if not gid:
            continue
        uid = str(it.get("uid") or "")
        me = bool(it.get("me"))
        who = "我" if me else (("QQ%s" % uid) if uid else "一位群友")
        _text = str(it.get("text") or "")
        try:
            _ts = float(it.get("ts") or 0)
        except (TypeError, ValueError):
            _ts = 0.0
        _平 = _平文本(_text)
        _列 = _收.setdefault(gid, [])
        if me and _列 and _列[-1][3]:
            # 往回找同一串：她连着发、每两行间隔不超过 120 秒
            j = len(_列)
            while j > 0 and _列[j - 1][3] and abs(_ts - _列[j - 1][2]) <= 120:
                j -= 1
            _串 = _列[j:]
            if _平 and any(_平 and _平 in x[1] for x in _串):
                _丢[gid] = _丢.get(gid, 0) + 1
                continue                          # 分片已经被整条盖过了
            if any(x[1] and x[1] in _平 for x in _串):
                del _列[j:]                       # 整条到了：把那几个分片换掉
                _丢[gid] = _丢.get(gid, 0) + len(_串)
        _列.append(("%s：%s" % (who, _text), _平, _ts, me))
    for gid, 列 in _收.items():
        _行 = [x[0] for x in 列]
        if size:
            _行 = _行[-size:]
        GROUP_RECENT[gid] = deque(_行, maxlen=size)
    log("[群聊] 从群聊全档重建 %d 个群的近况（共 %d 行）"
        % (len(GROUP_RECENT), sum(len(v) for v in GROUP_RECENT.values())))
    _共丢 = sum(_丢.values())
    if _共丢:
        log("[群聊] 自有回复的重复分片去掉 %d 条（一条回复以前记三遍）" % _共丢)
    # 名单以协议端为准（get_group_member_list，含群名片）；全档里的昵称只是垫底。
    # 不能同步拉：协议端超时时每群 30s，12 个群能把启动拖 6 分钟（8080 期间不监听）。
    def _补群成员():
        _待 = list(GROUP_RECENT.keys())
        for _gid in _待:
            try:
                refresh_group_members(_gid)
            except Exception as e:                # noqa: BLE001
                log("[群聊] 刷新 %s 的成员名单失败: %s" % (群显示名(_gid), e))
        # 启动那一下协议端可能还没起来（QQ 端口刚重启/还在连）：没拿到名单的 QQ 群退避重试
        for _轮 in range(1, 41):
            try:
                _qq = qq_group_ids() or set()
            except Exception:                     # noqa: BLE001
                _qq = set()
            _缺 = [g for g in _待
                   if str(g) in _qq and not (GROUP_MEMBERS.get(str(g)) or {})]
            if not _缺:
                return
            time.sleep(min(2 * _轮, 10))
            for _gid in _缺:
                try:
                    refresh_group_members(_gid, force=True)
                except Exception as e:            # noqa: BLE001
                    log("[群聊] 刷新 %s 的成员名单失败: %s" % (群显示名(_gid), e))
    threading.Thread(target=_补群成员, daemon=True, name="群成员名单预热").start()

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
    # 只问 QQ 群：别的平台本来就没 get_group_member_list，问了也是白等超时
    _ids = qq_group_ids()
    if not _ids:
        return None                             # qq_group_ids 已经记过日志
    if key not in _ids:
        log("[群聊] %s 不在 QQ 群列表里（非 QQ 群 / 已不在群里），不拉成员名单" % 群显示名(key))
        return None
    try:
        api = _通道接口.get("onebot_api")
        if api is None:
            log("[群聊] 通道接口 onebot_api 未注入，拉不了成员名单")
            return None
        resp = api("get_group_member_list", group_id=int(gid))
        rows = (resp or {}).get("data")
        if not isinstance(rows, list) or not rows:
            log("[群聊] 协议端没返回 %s 的成员名单" % 群显示名(key))
            return None
        m = {}
        for it in rows:
            if not isinstance(it, dict):
                continue
            uid = str(it.get("user_id") or "")
            if not uid:
                continue
            m[uid] = str(it.get("card") or it.get("nickname") or "")[:16]
        GROUP_MEMBERS[key] = m
        GROUP_MEMBERS_TS[key] = now
        log("[群聊] %s 的成员名单从协议端拉到 %d 人" % (群显示名(key), len(m)))
        return m
    except Exception as e:                        # noqa: BLE001
        log("[群聊] 拉群成员名单失败（%s）" % e)
        return None

def load_user_lines():
    """把每人说过的话从聊天档案回填进 USER_LINES（跨会话共用的那份发言池）。

    私聊的发言打〔私聊〕标：群聊那边要认人，但私聊内容不能搬进群。
    """
    try:
        from core.framework.chat_archive import all_items as _all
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
    # owners 是「号@平台」：裸号也进表，不然主人的号在话里漏出去没人洗
    try:
        from core.framework.config_load import 剥台 as _剥台
        nums |= {str(_剥台(x)) for x in (CFG.get("owners") or [])}
    except Exception:                                   # noqa: BLE001
        nums |= {str(x) for x in (CFG.get("owners") or [])}
    for members in GROUP_MEMBERS.values():
        nums |= {str(k) for k in members}
    # 私聊联系人也进表（USER_LINES 的 key 就是 user_id）
    try:
        nums |= {str(k) for k in USER_LINES.keys()}
    except Exception:
        pass
    for num in sorted((n for n in nums if n and len(n) >= 5), key=len, reverse=True):
        if num not in out:
            continue
        out = re.sub(r"(?:QQ|qq)\s*%s" % re.escape(num), " ", out)
        out = out.replace(num, " ")
    # 「QQ<数字>」格式无条件剥（不管号码认不认识）
    out = re.sub(r"(?:QQ|qq)\s*\d{5,}", " ", out)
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
        text = re.sub(r"QQ(\d+)：", _repl, text)
        # 把「@她自己」换成「@你」，别的 @ 一律留原样
        out.append(text.replace("@%s" % me, "@你") if me else text)
    return "\n".join(out)

def is_reply_to_me(gid, nickname, text, hint=""):
    """结合上下文判断：这条消息是不是在接我的话 / 延续我在聊的话题。

    加一个 hint 参数（调用方塞 @ 谁、引用了谁的现场）——以前模型只看到
    「昵称：文本」，谁 @ 谁都看不见，只能瞎猜"是不是冲我来的"，于是张冠李戴。
    """
    # 冻结快照放 system、新行放 user：同一份快照 2 小时内字节不变，缓存才吃得到
    snap, fresh = _群聊快照分段(gid)
    fresh_note = ("\n".join(fresh) + "\n") if fresh else ""
    # 静态说明在前、动态在后 —— 跟读空气同一个道理
    _head = (
        "这是 QQ 群的最近聊天。带「我：」的是你自己（伊蕾娜）刚刚说的话。\n"
        "带「@某人」的是 @ 那个人——不是 @ 你的话就不是在叫你。\n"
        "判断：这条新消息是不是在接**你**的话、或者顺着**你**在聊的话题往下说？\n"
        "（比如回答你、反问你、吐槽你刚才说的、接着你开的头往下说；"
        "如果是 @ 别人、和别人聊、自顾自开新话题，就都不算）\n"
        "只回答一个字：接 或者 不接。别解释。\n"
    )
    lessons = ""
    try:                                       # 接不接也照她自己攒的经验来
        from core.framework.capability import 取能力
        _wl = 取能力("学习.with_lessons")
        if _wl:
            lessons = _wl("")                  # 只取经验块，不贴在 _head 后面
    except Exception:                          # noqa: BLE001
        pass
    # 同读空气：群快照逐群不同，放 system 会把前缀切碎、多群交替反复冷启动；
    # system 只留全站统一的 _head + 冻结经验，群快照挪到 user，换群不再冷启动。
    system = [_head]
    if lessons:
        system.append(lessons)
    snap_block = (("\n".join(snap) + "\n") if snap else "")
    prompt = ("\n%s%s新消息：%s：%s\n%s\n"
              % (snap_block, fresh_note, nickname or "群友", (text or ""),
                 (("\n现场：%s" % hint.strip()) if hint else "")))
    from core.framework.brain import llm_quick          # 延迟导入，避免循环依赖
    ans = llm_quick(prompt, max_tokens=4, temperature=0.2, system=system)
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

def _repl(m):
    """QQ 号替换回调。"""
    return "QQ" + m.group(1) + "："
