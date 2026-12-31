# -*- coding: utf-8 -*-
"""回复策略与活人感闸门：出话开关、群插话判断、节奏/打断、忙闲短回、私聊守卫。

依赖 群聊/会话/通道接口/全局状态/人格提示，不依赖 运行状态 与 主动行为。
"""

import random
import re
import time
from collections import deque

from core.framework.config import cfg_get, 模式归一
from core.framework.logger import log
from core.framework.group_chat import (GROUP_SEEN, GROUP_SPOKE, GROUP_SAID,
                                       _群聊快照分段, 群显示名, 群友显示名)
from core.framework.session import get_history
from core.framework.chan_api import _通道接口
from core.framework.global_state import GLOBAL, _global_save, clear_jealous_asked
from core.framework.persona_prompt import rules_prompt


# 读空气的提示词。**静态在前、动态在后**：
#   HEAD —— 说明、规矩（group_tone / unknown_slang），再接「学习经验」块，固定前缀；
#   TAIL —— 群聊（快照+新行）、忙不忙、自己刚说过什么、节奏、重点提醒，每轮会变，全放最后。
# 2026-12-17 用户报「很多无缓」：读空气一小时 172 次、每次 ~4,600 token，
# 旧模板第 2 个 %s 就是群聊、经验又追加在末尾，前缀每次都不一样 → 命中率永远 0%。
# 改序后同样的文字，前缀稳定，中转站的前缀缓存才吃得到。
#   TAIL 的 %s 位：1. ctx（群聊快照） 2. busy_note 3. self_note 4. pace_note 5. focus_note
#   "现场提示：" 挪到 ctx 之前，紧跟经验块，也算进稳定前缀。
ASK_INTERJECT_HEAD = (
    "这是 QQ 群的最近聊天，你在群里，叫伊蕾娜。\n"
    "\n"
    "现在轮到你决定要不要说话。\n"
    "你是那种嘴上不让人、好奇心重、爱钱、爱吐槽的人：有人聊游戏、吃的、钱、旅途见闻，有人吹牛、有人被怼、有人问事、有人说傻话，你会想接一句。\n"
    "但群里是大家聊天，不是你在答话：绝大多数时候你都在听；别人互相聊得正欢，你插一句反而打扰。\n"
    "判断要不要开口**之前先看清楚：这条是谁说的、@ 的是谁、引用的是谁的话**——\n"
    "@ 别人不是在叫你；引用了你的话也不一定是在问你；别人互相聊得好好的，你更不用插。\n"
    "这几种情况你懒得开口：整屏表情包、复读刷屏、你完全看不懂他们在说什么；还有别人在讲自己的私事（家里、感情、身体、钱上的难处）——这种时候插嘴很讨人厌，别接。\n"
    "带「我：」的是你自己刚说的话——同一个话题你已经说过了就别再重复，除非有人明确问你。\n"
    "看不懂的梗、黑话、谐音、表情代称（「福利机」「🐔」「符离集」这种），别硬接也别猜，回「不接」最省事。\n"
    "真想插一句就说得随意点，别端着，也别长篇大论。\n"
    "\n"
    "%s\n"
)
ASK_INTERJECT_TAIL = (
    "\n"
    "现场提示：\n"
    "%s\n"
    "%s"
    "%s"
    "%s"
    "%s\n"
    "想说话就回「接」，不想说就回「不接」。只回两个字。"
)

# 读空气/话题判断用的群聊上下文：冻结一截 + 只往后追加新行。
# 每轮重截「最近 80 行」时，群里来一条消息整段前缀就往前滑一行 → 缓存对不上。
# 跟群近况快照同一思路：攒够 40 行或过了 30 分钟才重截一次，期间前缀一直稳定。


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
    per_hour = int(cfg_get("群聊.interject.max_per_hour"))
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














    # 群近况不单独落盘：它是 对话/群聊全档 按群聚合的视图，开机重建即可











# 她说出去的话分几类，每类一颗开关（2026-11-26 用户：「所有的回复类型都加上这个设置」）。
#   预设 / 模型判断 —— 两选一（2026-12-04 用户：「必回是什么，100% 概率不就是必回吗」，
#   旧的「必回」就是「预设 + 概率 100%」的特例，去掉它，跟插件的 模式 一致）。
#   预设     = 按 出话.gate_chance.<类> 的概率掷（=1.0 就必回，=0.4 就 40%；
#              该类没配回退 出话.chance）
#   模型判断 = 每次问模型
回复类型名 = {"private": "私聊", "group_at": "群里点名", "group_at_soft": "群里认人",
              "group_free": "群里插话",
              "proactive": "主动开口", "poke": "戳一戳"}


def reply_gate(哪类="private"):
    """这一类回复由谁定：预设 / 模型判断。没写或写错都按「预设」（行为可预测）。

    「主动开口」归 网络梗库 插件（2026-12-04 用户：她自己发起的网络动作）；
    其余（私聊/群里/被戳）都是被动响应，归 平台配置.yaml 的 出话.gate。
    """
    # 出话闸门没配/写错按「预设」（行为可预测）；跟插件模式的默认档不同，
    # 但共用同一套两档名与归一规则。
    if 哪类 == "proactive":
        return 模式归一(cfg_get("网络梗库.主动.proactive_gate"), 默认="预设")
    表 = cfg_get("出话.gate")
    档 = (表 or {}).get(哪类) if isinstance(表, dict) else None
    return 模式归一(档, 默认="预设")


def 过闸(哪类):
    """这一类回复该不该发：True=该发，False=不发，None=「模型判断」档。

    两档返回分开，是为了让各处只接管自己多出来的那一步：
      · 预设     → 掷 chance_pass，中了 True、没中 False；
      · 模型判断 → None，调用处走它原来那条判断链（群聊读空气 / 私聊问一句 / …）。
    """
    档 = reply_gate(哪类)
    if 档 == "预设":
        return chance_pass("%s这条" % 回复类型名.get(哪类, ""), 哪类=哪类)
    return None


def 类概率(哪类):
    """预设档这一类用的概率：先看 出话.gate_chance.<类>，没配回退 出话.chance。"""
    表 = cfg_get("出话.gate_chance")
    概 = (表 or {}).get(哪类) if isinstance(表, dict) else None
    if 概 is None:
        概 = cfg_get("出话.chance")
    return 1.0 if 概 is None else max(0.0, min(1.0, float(概)))


def chance_pass(where="", 哪类=""):
    """预设档：按这一类自己的概率掷一次。=1.0 时每次都过（=旧的「必回」）。"""
    概 = 类概率(哪类)
    if 概 < 1.0 and random.random() >= 概:
        log("[节奏] %s没轮到（预设 %d%%），不回" % (where or "", round(概 * 100)))
        return False
    return True


def should_interject(gid, nickname, text, at_follow=False, quote_hint=False,
                     addressed=False, hint="", 过闸落=True, uid="", *, msg_id):
    """不 @ 的时候：交给模型判断要不要接话（提示词里写明「极少主动接」）。

    at_follow：他刚光杆 @ 过她、中间也没别人说话，这条很可能是在接着问她。
    quote_hint：这条引用了她的话（常是顺手引用，不代表在跟她说话）。
    两个都只是现场信息，接不接仍然由她自己判断——不硬要回。

    addressed=False 这条路是「她在插话」——频率闸要硬：今天说过几句、距上次多久、
    刚说完又刷了几条，三道闸都直接 return False，不给模型绕过去（2026-11-27 用户报
    "主动搭话概率高"就是模型看 pace_note 当耳旁风、照接不误）。addressed=True
    （这条是冲她来的）不走闸：该回的还是得回。
    """
    群标识 = 群显示名(gid)
    谁标识 = 群友显示名(gid, uid, nickname)
    cfg = cfg_get("群聊.interject")
    if not cfg["enable"]:
        return False                     # 关掉插话就是真的不插，不再去问模型
    # 这一句要不要接，按「群里插话」那档定（预设 / 模型判断 → 往下读空气）。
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
        log("[读空气] 这条是冲她来的（图/问句） | %s | %s" % (群标识, 谁标识))
        # addressed 时 pace 只作提示，不拦
        _too, _why = group_too_frequent(gid)
        if _too:
            pace_note = ("你在这个群刚说过话（%s），要不要接这句你自己掂量。\n" % _why)
    # ---- 上下文 ----
    # 判「接不接」用不着全群历史；冻结快照放 system 吃缓存，新行放 user
    snap, fresh = _群聊快照分段(gid)
    fresh_note = ("\n".join(fresh) + "\n") if fresh else ""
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
    # 「@ 别人不是在叫你、别人聊得好好的别插」已写在 HEAD 固定前缀里，
    # 以前每轮在 focus_note 末尾再抄一遍，白烧 token 还把动态尾巴拉长。
    # 静态说明/规矩在前，易变的学习经验、快照、现场提示各自靠后：
    # 中转站按前缀缓存，这样每轮只有尾部在变，命中率才上得去
    _static = ASK_INTERJECT_HEAD % rules_prompt("group_tone", "unknown_slang")
    lessons = ""
    try:                                       # 接不接也照她自己攒的经验来
        from core.framework.capability import 取能力
        _wl = 取能力("学习.with_lessons")
        if _wl:
            lessons = _wl("")                  # 只取经验块，不贴在 _static 后面
    except Exception:                          # noqa: BLE001
        pass
    # 当前中转站（zheguang / glm-5.3-flash）的 Prompt Cache 只挂 system 消息、
    # 多条 system 逐条独立缓存。按「越稳定越靠前」拆成三条：
    #   1. _static  固定说明 + 规矩，永不变，长驻缓存；
    #   2. 冻结快照 2 小时 / 120 新行内不变，重建只作废自己；
    #   3. 学习经验 几分钟就可能变，放最后，变了也只作废自己这一条。
    # 以前把经验贴进 _static 同一条 system，每学一次全站读空气缓存就作废重预热
    # （2026-12-31 16:56–17:09 连续 0% 命中即此因）。每轮新行 + 现场提示全留 user。
    system = [
        _static,
        "\n\n【群里最近在聊】\n" + ("\n".join(snap) or "（暂无）"),
    ]
    if lessons:
        system.append(lessons)
    prompt = ASK_INTERJECT_TAIL % (fresh_note, busy_note,
                                   self_note, pace_note, focus_note)
    from core.framework.brain import llm_quick          # 延迟导入，避免循环依赖
    ans = llm_quick(prompt, max_tokens=4, temperature=0.2, system=system)
    if not ans:
        log("[读空气] 模型没回，不接 | %s | %s" % (群标识, 谁标识))
        return False
    decision = ans.strip().startswith("接")
    log("[读空气] %s | %s | %s：「%s」" % (
        "接" if decision else "不接",
        群标识, 谁标识, str(text or "").strip()[:24]))
    return decision

















# ---------------- 活人感：物理打断 / 防粘人 / 忙闲短回 / 主动收场 ----------------

SEND_EPOCH = {}       # key -> int：每来一条新消息 +1，旧的排队分片自动作废
EPOCH_OWNER = {}      # key -> 上一个真正打断她的人（群里换个人说话不该把她的话作废）
DM_STATE = {}         # key -> {last_bot, last_user, silent_until, msgs, rounds}


def send_epoch(key):
    return SEND_EPOCH.get(key, 0)


def bump_epoch(key, 谁=""):
    """新消息进来就打断旧话题：旧回复/旧分片全部作废。

    顺带认领「她正在回谁」（EPOCH_OWNER）：谁 bump 的，这条回复就是替谁说的。
    回复不管成没成（502 / 空 / 异常 / 正常发）都得 收工() 把它清掉 ——
    不清就会留下一个永远不会结束的「正在回」，把后面的消息全锁死
    （日志里 00:02 那串「不打断她正在回 X」、X 又「正在回 Y」互相指认就是这么来的）。

    owner 带认领时间，超 60 秒自动过期（谁在回() 判）—— 卡死的回复不该把全平台压死。
    """
    SEND_EPOCH[key] = SEND_EPOCH.get(key, 0) + 1
    if len(SEND_EPOCH) > 2000:
        for k in list(SEND_EPOCH)[:1000]:
            SEND_EPOCH.pop(k, None)
    if 谁:
        EPOCH_OWNER[key] = (str(谁), time.time())
    return SEND_EPOCH[key]


def 认领(key, 谁):
    """这条回复正替谁说：记下来，好让别人说话时不把它作废。"""
    if key and 谁:
        EPOCH_OWNER[key] = (str(谁), time.time())


def 收工(key, 谁=""):
    """这条回复说完了（不管成没成），放开「正在回」。

    只清自己认领的那条：回复慢、别人已经抢了认领时，不许把人家的清掉。
    """
    if not key:
        return
    if not 谁:
        EPOCH_OWNER.pop(key, None)
        return
    _cur = EPOCH_OWNER.get(key)
    _cur_谁 = _cur[0] if isinstance(_cur, tuple) else _cur
    if _cur_谁 == str(谁):
        EPOCH_OWNER.pop(key, None)


# owner 超时：认领后这么久没收工，就当这条回复卡死了，自动放开
OWNER_TTL = 60.0


def 谁在回(key):
    """此刻这条会话的「正在回」是谁（空串 = 没人在回）。

    认领超 60 秒（OWNER_TTL）没收工，自动过期 —— 卡死的回复（502 循环/异常）
    不该永远占着「正在回」把全平台的消息压死（13:30-13:33 抖音全群被锁就是这么来的）。
    """
    _cur = EPOCH_OWNER.get(key)
    if not _cur:
        return ""
    if isinstance(_cur, tuple):
        _谁, _ts = _cur
        if time.time() - _ts > OWNER_TTL:
            EPOCH_OWNER.pop(key, None)   # 过期：这条回复卡死了，放开
            return ""
        return str(_谁)
    return str(_cur)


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




def reply_like_human(kind, target_id, text, incoming="", reply_to=None,
                     at_qq=None, force_ref=False, at_name=None):
    """像真人一样回一句：先亮"正在输入"，再"打"一会儿，然后才发出去。

    主聊天走的本来就是这套；忙时、睡时的快捷回复以前直接 send_text，
    对方刚发完她就秒回——秒回比说错话更像机器。现在所有代回的路径都走这里。
    """
    input_status = _通道接口.get("input_status")
    send_text = _通道接口.get("send_text")
    if send_text is None:
        log("[发送] 通道接口 send_text 未注入，发不出去")
        return False
    if kind == "private" and input_status is not None:
        try:
            input_status(target_id, True)
        except Exception:                                  # noqa: BLE001
            pass
    try:
        from core.framework.brain import human_pause as _human_pause
        _human_pause(text, incoming)
    except Exception as e:                                 # noqa: BLE001
        log("[节奏] 打字停顿时长算不出来: %s" % e)
    return send_text(kind, target_id, text, reply_to=reply_to, at_qq=at_qq,
                     trim=True, force_ref=force_ref, at_name=at_name)


def busy_line(sit, text, key=None):
    """日程说她在忙：这条就一句话打发。私聊、群聊都走这里，口径只一份。

    只给状态（正在忙什么）和她自己的经验，具体说多短、要不要撂一句收尾，
    照她自己攒的经验来——不在这里写死字数。
    """
    from core.framework.capability import 取能力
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




def private_guard(key, text, mtype, target_id, quote_id, is_owner=False):
    """私聊的活人感闸门。返回 'drop'（不回）/ 'replied'（已经代回）/ None（交给大模型）。

    is_owner：这条是不是主人发的。主人私聊**不走「忙」判定** —— 主人找她有事，
    忙也得应一声（2026-12-01 用户：「我发了早上好还是没有回复」——
    日程说她忙、紧张度不够，主人的消息被 drop 掉，攒进待回复等她闲了才补）。
    """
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
    from core.framework.capability import 取能力
    situation = 取能力("情绪.situation", lambda: {})      # 延迟导入，避免循环
    sit = situation()
    mood = sit.get("phase") or "free"
    if mood == "sleep":
        # 睡着时被私聊砸：私聊分量最重，攒够了就醒，醒不来这条不回
        from core.framework.capability import 取能力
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
    #      主人私聊不进这段：主人找她有事，忙也得应一声（见 is_owner）。
    if mood == "busy" and not is_owner:
        # 忙跟睡走**同一套紧张度**（2026-11-26 用户：「忙还回的那么频繁，不是说了和睡觉
        # 一样有紧张度吗」）。以前这里只问模型「这条要不要回」，模型几乎总说"回"，
        # 于是她一天 8 小时的"忙"时段照样每条都答一句，忙成了摆设。
        # 现在：先攒紧张度（压力条见 核心/生活现场.py 的 pressure_check），
        # 没攒够就**先记进待回复**，等她闲下来自己补一句、顺带交代那会儿在干什么。
        from core.framework.capability import 取能力
        WEIGHT_BUSY = 取能力("生活.WEIGHT_BUSY", 2.0)
        pressure_check = 取能力("生活.pressure_check", lambda *a, **k: True)
        pending_add = 取能力("生活.pending_add", lambda *a, **k: None)
        if not pressure_check(WEIGHT_BUSY, 保持清醒秒=0,
                              基准=0.05, 斜率=0.06, 封顶=0.60):
            try:
                pending_add(target_id, "", text, "", target_id,
                            why=("忙着" + ("（%s）" % sit.get("activity") if sit.get("activity") else "")),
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
    #    主人不过概率闸 —— chance=0.4 时 60% 的消息被掷骰子静默丢掉，
    #    2026-12-05 用户：「我发消息都不回复」（跟 12-01「忙」那个坑同一个病根）。
    #    主人找她有事，跟「忙也得应一声」同一条规矩：不掷骰子、不问模型，直接交给大模型。
    if is_owner:
        return None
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




def _ask_reply(kind, sit, text):
    """问模型这条消息回不回；模型不可用返回 (None, 原因)。"""
    try:
        from core.framework.model_judge import should_reply
        return should_reply(kind, sit, text)
    except Exception as e:                        # noqa: BLE001
        log("[判断] 回复判断失败: %s" % e)
        return None, "判断层异常"


def _say(instruction, max_tokens=40, context=None):
    """让模型现写一句；写成这样是为了满足「所有输出都要经过思考」。

    写不出来返回空串，调用方据此干脆不说——绝不念稿。
    context 传最近的对话，避免她刚说完「快去上班」又吃醋「上班和我谁重要」。
    """
    from core.framework.capability import 取能力
    compose = 取能力("情绪.compose", lambda *a, **k: '')        # 延迟导入，避免循环
    return compose(instruction, max_tokens=max_tokens, context=context)
