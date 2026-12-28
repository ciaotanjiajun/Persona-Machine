"""定时维护 —— 她睡着的时候、醒着的时候，家里该收拾的都收拾一遍。

「一个目录一个 py」（2026-12-03 用户）：定时任务 + 夜间维护 合并成这一个文件。
原本两个：定时任务.py（问候、说说、点赞、自主冲浪、提醒）+ 夜间维护.py（夜间维护、备份、记忆提炼），
同属「定时」这一类事，拆两份反而要互相 import，合成一份省事。

    上半：定时任务 —— 醒着时的节奏（提醒、问候、说说、冲浪、报备）
    下半：夜间维护 —— 睡着时的活（夜间维护调度、备份、记忆提炼、日志清理）
"""

import os
import random
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


from core.framework.runtime_state import (GLOBAL, LOG_DIR, AUTO_KINDS, check_can_trigger, drain_pending,
                       set_active_lock,
                           CFG, SESSIONS, cfg_get,
                           log, TS_FMT, )
from core.framework.extension_api import 模块 as _扩展模块_25
do_auto_qzone = getattr(_扩展模块_25('网络梗库'), 'do_auto_qzone')
gen_auto_text = getattr(_扩展模块_25('网络梗库'), 'gen_auto_text')
from core.framework.extension_api import 模块 as _扩展模块_26
do_auto_bili = getattr(_扩展模块_26('网络梗库'), 'do_auto_bili')
do_auto_douyin = getattr(_扩展模块_26('网络梗库'), 'do_auto_douyin')
do_auto_play = getattr(_扩展模块_26('网络梗库'), 'do_auto_play')
do_auto_profile_like = getattr(_扩展模块_26('网络梗库'), 'do_auto_profile_like')
do_auto_qzone_browse = getattr(_扩展模块_26('网络梗库'), 'do_auto_qzone_browse')
do_auto_qzone_comment = getattr(_扩展模块_26('网络梗库'), 'do_auto_qzone_comment')
from core.framework.extension_api import 模块 as _扩展模块_28
REMINDERS = getattr(_扩展模块_28('生活现场'), 'REMINDERS')
REM_LOCK = getattr(_扩展模块_28('生活现场'), 'REM_LOCK')
current_activity = getattr(_扩展模块_28('生活现场'), 'current_activity')
save_reminders = getattr(_扩展模块_28('生活现场'), 'save_reminders')
from core.framework.runtime_state import (maybe_reload_config, ago_text, _data_path,
                           yaml_dump, yaml_load)

# 注册能力供框架调用
from core.framework.capability import 注册能力

def _注册能力():
    """注册定时维护插件的能力"""
    try:
        # UI Schema：插件自己定义 UI，框架只负责加载和显示
        注册能力("定时维护.ui_schema", {
            "段": [
                {
                    "标题": "定时任务",
                    "类型": "kv",
                    "数据源": "定时",
                    "字段": {
                        "任务数量": "任务数量",
                        "下次执行": "下次执行",
                        "上次维护": "上次维护"
                    }
                }
            ]
        })
    except Exception as e:
        print(f"[定时维护] 注册能力失败: {e}")

_注册能力()


ASK_REPORT_OK = (
    "report（报备）：说你这边的事——你刚做了什么、现在在忙什么、接下来要去哪、刚看到/吃到什么。目的只是让他知道你在干嘛，不指望他回。"
)

ASK_REPORT_NO = (
    "（你这轮刚跟他报备过，报备这条先不摆上桌。）"
)

ASK_OPEN = (
    "你在 QQ 上，对方是你的老主顾。这是此刻的现场：\n"
    "%s\n"
    "\n"
    "问题：这会儿你要不要主动开口？两种由头，挑一个，或者干脆不开口：\n"
    "%sgreet（找他）：你想问他、逗他、让他陪你说话——带着要他回的意思。\n"
    "- 心情是主角：心里还堵着火，就带刺损他一句；被晾着、有点闷，就冷淡短一句或者干脆不理；心情好，随便说件今天的小事都行；\n"
    "- 报备不要报流水账，只挑一件真有意思或真有情绪的说（读了什么、发了条说说、系统又崩了、窗外下雪了）；没事可报就别报；\n"
    "- 你不知道他现在什么状态：别替他编「刚起」「在忙」「在吃饭」，也别说「你又冒头」这种假设他在线的话。今天他一句话没说，就别拿他的早晨当由头；\n"
    "- 现场写着「他到现在也没回」：那就是他没接你的话，别再一条接一条地发，也别换个花样再损他一遍；\n"
    "- 别像定时播报，别用套话，也别为了开口硬凑一个由头；\n"
    "- 一条消息只说一件事：报备就只报备，问他就只问一件，别把两件不相干的事拼在一句里；\n"
    "- 报备只挑下面【你今天的日子】里**编号的其中一件**已经发生过的事说，"
    "点零钱、喝汤、看书这种别一起倒出去；\n"
    "- 一次说一两句就够，别把三句挤成一大段；\n"
    "- 不想说就闭嘴，没人逼你开口。\n"
    "{\"do\": true 或 false, \"kind\": \"report 或 greet\", \"reason\": \"一句话\", "
    "\"pick\": 报备的那件是【你今天的日子】里第几件已经发生的事（照序号写数字；不报备就写 0）, "
    "\"extra\": \"要说的话\", \"goal\": \"这轮说的是心里挂着的事里的第几件（照上面的序号写数字；没说就写 0）\"}"
)

ASK_ONE_REPORT = (
    "报备：只说下面这一件已经发生过的事，说完就停。"
    "今天别的任何事都不许捎带，也别在末尾再抛一句新话题。"
    "说完就完，别自我延伸、别扯还想睡/回笼觉/补觉这种没说过的状态——"
    "作息卡写的什么就是什么，别自己脑补时间线。"
)

ASK_ONE_GREET = (
    "找他：问一件具体的事（心里挂着的那件，或最近对话里没说完的那件）。"
)

ASK_SAY = (
    "你是 %s。你在 QQ 上，对方是你的老主顾。这是此刻的现场：\n"
    "%s\n"
    "\n"
    "%s\n"
    "按现场把这一件事说出来；不编他没说过的状态。\n"
    "{\"extra\": \"要说的话\", \"goal\": 这轮说的是心里挂着的事里的第几件（照上面的序号写数字；没说就写 0）}"
)

ASK_REMIND = (
    "老主顾之前让你在 %s 提醒他「%s」，现在到点了。提醒他，把要提醒的事说清楚，别像闹钟播报。"
)

ASK_NAG = (
    "你上一条说的是「%s」，他已经%s没回你了，你已经追问过 %s 次。%s\n"
    "要不要再说一句？他可能就是在忙——说就要说得和前面一致，别一边催人上班一边为上班吃醋；追太多次会显得很黏，你自己掂量。"
)

ASK_NAG_LINE = (
    "你已经等了%s没等到回音，你之前说的是「%s」。%s\n"
    "补一句。要保持一致：刚催他去上班，就顺着问下班/路上，别反过来问「上班和我谁重要」；\n"
    "也别重复你刚才说过的；说时间只说个大概（刚才、半天、一两个钟头），别报具体多少分钟；\n"
    "更别编他刚才在做什么、别说「刚不是赶着走吗」这种没根据的话——上面这段对话里没有的事就别提。"
)

ASK_BACKLOG = (
    "%s\n"
    "\n"
    "问题：这些里有没有哪一条你想接一句？\n"
    "- 接不接你自己看：有人明确问你事、话题你真有话说、实在忍不住想吐槽才开口；纯寒暄、刷屏、别人一问一答的就别接。\n"
    "- 要接就把 pick 写成那条编号，reply 写你要说的话（口语；别写「刚看到」「刚忙完」这种解释自己的话）；\n"
    "- 都不想接就把 pick 写 0。"
)

ASK_PLAN = (
    "你是 %s。现在是 %s，你%s，心情 %s，手头在「%s」。\n"
    "上次私聊是%s，他上次在群里说话是%s。\n"
    "最近做过的事：\n"
    "%s\n"
    "今天还没做过的：%s\n"
    "现在可以做：%s\n"
    "（greet=找他搭话，signature=改签名，qzone=发说说，play=自己玩电脑，"
    "bili=上 B 站刷视频（看视频、点赞投币收藏、偶尔评论或发动态），"
    "qzone_comment=给好友评论，qzone_browse=刷好友动态，profile_like=给好友点赞）\n"
    "这会儿你想做什么？没什么想做的就选 none。"
)

ASK_SIGN = (
    "这是你今天过的日子和此刻的状态：\n"
    "%s\n"
    "\n"
    "%s\n"
    "照这些写一句个性签名——要跟今天的事挂得上，别写天气和心情这种废话，也别写空心话；签名是公开的，别写你们私聊在聊什么。\n"
    "只输出签名本身，不要引号和解释"
)

def _ago(ts):
    """时间戳 → 口语的「多久以前」。她说话不该掐表（见 运行状态.ago_text）。"""
    import time as _t
    if not ts:
        return "刚才"
    return ago_text(int((_t.time() - float(ts)) / 60))
from channels.message_channel import (do_random_poke, send_text, set_signature, )
from core.framework.config_load import group_allowed

def reminder_loop():
    from core.framework.service import 继续运行, 等待
    while 继续运行():
        if not 等待(float(cfg_get("定时维护.轮询秒"))):
            break
        now = time.time()
        with REM_LOCK:
            due = [r for r in REMINDERS if not r.get("sent") and float(r.get("when", 0)) <= now]
        for r in due:
            # 发送成功才记账：以前先标 sent 落盘再发，发送失败提醒就永远丢了
            try:
                # 提醒的话也让她自己说：把要提醒的事当内容给她，模型挂了就只发内容本身
                from core.framework.extension_api import 模块 as _扩展模块_175
                compose = getattr(_扩展模块_175('情绪引擎'), 'compose')
                when = time.strftime("%H:%M", time.localtime(float(r.get("when") or now)))
                body = str(r.get("text") or "").strip()
                line = compose(ASK_REMIND % (when, body), max_tokens=40)
                out = (line or "").strip() or body
                if not out:
                    with REM_LOCK:
                        r["sent"] = True          # 空提醒没有可发的，销掉，别每轮重试
                    save_reminders()
                    continue
                if send_text("private", r["uid"], out):
                    log("[提醒] 到点推送 %s：%s" % (r.get("uid"), out))
                    with REM_LOCK:
                        r["sent"] = True
                    save_reminders()
                else:
                    log("[提醒] 推送失败（%s），这条还挂着，下轮重试" % r.get("uid"))
            except Exception as e:
                log("[提醒] 推送失败: %s（这条还挂着，下轮重试）" % e)

#### 自主动作的账（自动状态.yaml，含问候段）####
# 谁的动作谁记账：这一整张卡归调度它的这个模块。

AUTO_LAST_PATH = _data_path("自动状态.yaml")


def _load_auto_doc():
    """自动.yaml：顶层是各动作「上次做过的时间」，today 记今天的次数。"""
    try:
        doc = yaml_load(AUTO_LAST_PATH, {})
        return doc if isinstance(doc, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        log("读取 自动.yaml 失败: %s" % e)
        return {}


_AUTO_DOC = _load_auto_doc()

# 上次成功时间：给「最小间隔」判断用
AUTO_LAST = {k: v for k, v in _AUTO_DOC.items()
             if k != "today" and isinstance(v, (int, float))}

# 今天每个动作做过几次：让规划器知道「今天冲浪一次都没做」，别老挑同一件
_today = _AUTO_DOC.get("today") if isinstance(_AUTO_DOC.get("today"), dict) else {}
AUTO_TODAY = {"date": str(_today.get("date") or ""),
              "counts": {str(k): int(v) for k, v in (_today.get("counts") or {}).items()}}


# 主动开口的账（今天开口几次、上次几点、追了几轮、这轮用掉哪个目的）：
# 跟"各动作上次什么时候做的"是同一类账，都存在这张卡里，不再单开一个文件。
DG = dict(_AUTO_DOC.get("问候") or {}) if isinstance(_AUTO_DOC.get("问候"), dict) else {}


def _auto_doc_now():
    doc = dict(AUTO_LAST)
    doc["today"] = {"date": AUTO_TODAY["date"], "counts": dict(AUTO_TODAY["counts"])}
    if DG:
        doc["问候"] = dict(DG)
    return doc


def _save_auto_doc():
    yaml_dump(AUTO_LAST_PATH, _auto_doc_now())


def bump_action_today(name):
    """某个动作这轮跑过了，记一次；跨天自动清零。"""
    today = time.strftime("%Y-%m-%d")
    if AUTO_TODAY["date"] != today:
        AUTO_TODAY["date"] = today
        AUTO_TODAY["counts"] = {}
    AUTO_TODAY["counts"][name] = int(AUTO_TODAY["counts"].get(name, 0)) + 1
    _save_auto_doc()


def action_counts_today():
    if AUTO_TODAY["date"] != time.strftime("%Y-%m-%d"):
        return {}
    return dict(AUTO_TODAY["counts"])


def mark_auto_last(name):
    """记一次成功，并让排期一起落盘。"""
    AUTO_LAST[name] = time.time()
    try:
        _save_auto_doc()
    except Exception as e:
        log("写入 自动.yaml 失败: %s" % e)


def load_dg_state():
    """主动开口的账：现在存在 自动状态.yaml 的「问候」下面，和别的自主动作同一张卡。"""
    return dict(DG)


def save_dg_state(d):
    DG.clear()
    DG.update(d if isinstance(d, dict) else {})
    try:
        _save_auto_doc()
    except Exception as e:                             # noqa: BLE001
        log("写入 自动状态.yaml 的问候段失败: %s" % e)


AUTO_LAST_TEXT = {"signature": "", "qzone": ""}


def do_auto_signature():
    _ok, _why = check_can_trigger("signature")
    if not _ok:
        log("[仲裁] 改签名 跳过：%s" % _why)
        return
    act = current_activity()
    if act and act.get("busy"):
        log("[自动] 正在「%s」，忙，这轮不改签名" % act.get("title"))
        return
    # 签名不是凭空编一句漂亮话：照着她今天过的日子和此刻的状态写
    from core.framework.extension_api import 模块 as _扩展模块_294
    _mat = getattr(_扩展模块_294('网络梗库'), 'today_material')
    from core.framework.config_load import 剥台 as _剥台
    own = _剥台(str((CFG.get("owners") or [""])[0]))   # 名单是「号@平台」，素材键是裸号
    material = ""
    try:
        material = (_mat(own, with_chat=False, with_memory=False) or "").strip()
    except Exception as e:                          # noqa: BLE001
        log("[自动] 签名取素材失败: %s" % e)
    if not material:
        try:
            from core.framework.extension_api import 模块 as _扩展模块_304
            _life = getattr(_扩展模块_304('生活现场'), 'life_block')
            material = (_life() or "").strip()
        except Exception:                            # noqa: BLE001
            material = ""
    tone = "以伊蕾娜的口吻写一句 QQ 个性签名，一句，十几二十字，别太长"
    if act:
        tone += "（你现在正在%s，可以带一点）" % act.get("title")
    text = gen_auto_text(
        ASK_SIGN % (material or "（没什么特别的，就是过了平常的一天）", tone),
        max_tokens=800)
    if not text or text == AUTO_LAST_TEXT["signature"]:
        return
    ok, info = set_signature(text)
    AUTO_LAST_TEXT["signature"] = text
    if ok:
        mark_auto_last("signature")
        set_active_lock()
    log("[自动] 改签名%s：%s" % ("成功" if ok else "失败", info))


def do_auto_greet():
    """主动搭话：跟 daily_greet 是同一件事，交给它现场判断。

    以前这里还有一套自己的排期和间隔（读 auto.greet 段，那段早就不存在了），
    等于从来没跑过；留着只会让人以为是两个功能。
    """
    return check_daily_greet()


def _greet_recent(uid, keep=6):
    """最近几轮对话：给她判断「现在开口合不合适」用。"""
    hist = (SESSIONS.get("private:%s" % uid) or [])[-keep:]
    out = []
    for m in hist:
        body = str(m.get("content") or "").strip().replace("\n", " ")
        if body:
            out.append("- %s：%s" % ("他" if m.get("role") == "user" else "你", body))
    return "\n".join(out)


def _greet_scene(uid, st, kind=None, pick=0):
    """把「现在该不该开口」要用的现场攒成一段话：时间、手头、心情、最近聊了什么。

    kind=None     决定用：三路料都给，让它自己挑由头；
    kind="report" 只说自己的事：绝不给"心里挂着的事"，免得一半报备一半提问；
                  而且只摆 pick 指的那**一件**已经发生的事，别把一天倒成一坨；
    kind="greet"  只问他：只给心里挂着的那件，不给今天干过什么——一次只推进一件事。
    """
    own, want = [], []
    now = time.time()
    from core.framework.runtime_state import clock_note
    period = clock_note()          # 口径只有一份：0 点以前不算凌晨
    act = current_activity() or {}
    from core.framework.extension_api import 模块 as _扩展模块_357
    situation = getattr(_扩展模块_357('情绪引擎'), 'situation')
    sit = situation()
    from core.framework.runtime_state import GLOBAL
    last_talk = (GLOBAL.get("last_private") or 0.0)
    idle = ("你们上次说话是%s" % _ago(last_talk)
            if last_talk else "今天你们还没说上话")
    try:                                   # 情绪当推力：想开口的劲有多足，摆给她自己看
        from core.framework.extension_api import 模块 as _扩展模块_364
        _want2 = getattr(_扩展模块_364('情绪引擎'), '想说')
        _feels2 = getattr(_扩展模块_364('情绪引擎'), 'feels')
        _f = _feels2()
        _hot = [k for k, v in _f.items() if v >= 30]
        try:                               # 他在不在电脑前：只看键鼠空闲 + 前台窗口，不截图
            from system.desktop_capability import idle_seconds as _idle, active_title as _at
            _idle_s = _idle()
            if _idle_s is not None:
                if _idle_s >= 900:
                    idle += "\n他的键鼠已经 %.0f 分钟没动了（多半不在电脑前）" % (_idle_s / 60)
                else:
                    _t = ""
                    try:
                        _t = str(_at() or "")[:40]
                    except Exception:      # noqa: BLE001
                        pass
                    idle += ("\n他刚还在动键鼠（%.0f 分钟前），人应该在电脑前%s"
                             % (_idle_s / 60, ("，前台是「%s」" % _t) if _t else ""))
        except Exception:                  # noqa: BLE001
            pass
        idle += ("\n你此刻想说话的劲：%.0f/100%s"
                 % (_want2() * 100,
                    ("（心里%s）" % "、".join(_hot)) if _hot else "（没什么特别起伏）"))
    except Exception:                      # noqa: BLE001
        pass
    # 他今天说过话没有、你上一条他回了没有——这两件事是她唯一能确认的事实，
    # 不摆出来的话，模型就会自己替他编一个状态（"大清早又冒头""你倒是起得早"）
    today_str = time.strftime("%Y-%m-%d")
    lu = lb = 0.0
    try:
        from core.framework.runtime_state import dm as _dm
        dst = _dm("private:%s" % uid)
        lu = (dst.get("last_user") or 0.0)
        lb = (dst.get("last_bot") or 0.0)
    except Exception:                       # noqa: BLE001
        pass
    # dm 状态只在内存里，重启就归零——那会让现场写成"他今天一句话都没跟你说过"，
    # 她照着这句就能冤枉人。用落盘的 last_private 兜个底。
    if not lu:
        lu = float(GLOBAL.get("last_private") or 0.0)
    if not lb:
        lb = float(GLOBAL.get("last_bot_private") or 0.0)
    midnight = time.mktime(time.strptime(today_str, "%Y-%m-%d"))
    # 作息大段的标题是一串"回旅店点零钱，接着吃晚饭喝汤，接着翻书"。
    # 摆给"决定要不要开口"那一趟没问题（她得知道这一块都干了什么），
    # 但报备只说自己此刻在做的那一件，就把最后一段留下——不然她会照着
    # 这一串把四件事一次报出来。
    _doing = str(act.get("title") or "没在忙什么")
    if kind == "report" and "接着" in _doing:
        _doing = _doing.rsplit("接着", 1)[-1].strip("， ,。")
    lines = ["现在 %s（%s）" % (time.strftime("%H:%M"), period),
             "你手头：%s（%s）" % (_doing,
                                  "正忙" if act.get("busy") else "闲着"),
             "心情：%s" % (sit.get("mood") or "normal"),
             idle]
    if lu < midnight:
        lines.append("今天到现在他一句话都没跟你说过——你不知道他醒没醒、在不在、在做什么")
    if lb and lb > lu:
        lines.append("你%s发的那条，他到现在也没回" % _ago(lb))
    last_send = (st.get("last_send") or 0.0)
    lines.append("你今天主动开过 %d 次口，上次是%s"
                 % (int(st.get("count") or 0),
                    "还没开过" if not last_send
                    else _ago(last_send)))
    # ---- 你今天自己过的一天（报备要用的料）----
    # 以前"主动开口"只知道自己现在在忙什么，说来说去都是"你在干嘛"式的问候；
    # 真人会随手报备：刚看完什么、在街上撞见什么、接下来要去哪。
    # 这些事本来就在库里（日程、冲浪记录），只是从没进过开口的现场。
    day = time.strftime("%Y-%m-%d")
    try:
        from core.framework.extension_api import 模块 as _扩展模块_433
        load_explore = getattr(_扩展模块_433('网络梗库'), 'load_explore')
        did = []
        for it in load_explore():
            if not isinstance(it, dict):
                continue
            ts = float(it.get("ts") or 0)
            summ = str(it.get("summary") or "").strip()
            if not summ or not ts:
                continue
            if time.strftime("%Y-%m-%d", time.localtime(ts)) != day:
                continue                    # 只看今天的
            did.append("%s %s" % (time.strftime("%H:%M", time.localtime(ts)), summ))
        if did and kind is None:
            # 只有"决定开口"这一趟才把今天干过的事全部列出来给她挑；
            # 真正动嘴那一趟（report/greet）只摆一件，不然她会把几段糅成一句
            own.append("你今天动手做过的事：" + "；".join(did[:]))
    except Exception:                       # noqa: BLE001
        pass
    # 报备是要克制的：太勤就成了播报
    gap_min = float(cfg_get("生活现场.auto.daily_greet.report_min_gap_minutes") or 0)
    last_report = float(st.get("last_report") or 0.0)
    if gap_min and last_report and (now - last_report) < gap_min * 60:
        own.append("你%s刚跟他报备过自己在干嘛，这会儿别再报备了"
                   % _ago(last_report))
        st["_report_ok"] = False
    else:
        st["_report_ok"] = True
        if last_report:
            own.append("你上次跟他报备自己在干嘛是%s" % _ago(last_report))
    recent = _greet_recent(uid)
    if recent:
        lines.append("最近这段对话：\n" + recent)
    # 上面几轮要是全是她自己说的、他一句没接，就把话说透：
    # 她已经连着自说自话了几条，别再换个说法把同一件事（同一本游记、同一件小事）讲第二遍。
    try:
        _hist = (SESSIONS.get("private:%s" % uid) or [])
        _tail = 0
        for _m in reversed(_hist):
            if _m.get("role") == "assistant":
                _tail += 1
            else:
                break
        if _tail >= 2:
            lines.append("上面你自己说的那 %d 条他一句都没接：别换个说法把同一件事再讲一遍"
                         "（同一本书、同一句玩笑都算），要么问他点别的，要么这轮干脆别开口。"
                         % _tail)
    except Exception:                       # noqa: BLE001
        pass
    # 她自己的日子（今天发生了什么、屏幕上看到什么）两路都给；
    # "心里挂着的事"只给"找他"这一路——以前整包一起塞，一条消息里就一半报备一半提问。
    try:
        from core.framework.extension_api import 模块 as _扩展模块_484
        _life = getattr(_扩展模块_484('生活现场'), 'life_block')
        _evt = getattr(_扩展模块_484('生活现场'), 'life_event_line')
        from core.framework.extension_api import 模块 as _扩展模块_485
        _seen = getattr(_扩展模块_485('网络梗库'), 'seen_block')
        from core.framework.extension_api import 模块 as _扩展模块_486
        _goal = getattr(_扩展模块_486('生活现场'), 'goal_block')
        _pick = getattr(_扩展模块_486('生活现场'), 'goal_pick')
        if kind == "report":
            # 报备只说一件：她挑了第几件，就只把那一条摆上桌。
            # 以前整块【你今天的日子】+ 屏幕所见一起塞，她就会点半钟零钱、喝完汤、
            # 再看书，一次报四件事——那是播报，不是说话。
            _one = _evt(pick)
            if _one:
                lines.append("【你今天的日子】这轮只说这一件已经发生的事：\n- " + _one)
        else:
            for _blk in (_life(numbered=(kind is None)), _seen()):
                if (_blk or "").strip():
                    lines.append(_blk.strip().replace("\n\n【", "【"))
        if kind in (None, "greet"):
            # 只有"找他"这一趟带序号：她要指认这轮说的是第几件
            _gb = (_goal(numbered=(kind == "greet")) or "").strip()
            if _gb:
                want.append(_gb)
        st["_goal"] = (_pick() or {}).get("id")      # 这轮要是用了，发完标记一下
    except Exception as e:                          # noqa: BLE001
        log("[开口] 生活现场取失败: %s" % e)
    if kind in (None, "report"):
        lines += own
    if kind in (None, "greet"):
        lines += want
    return "\n".join(lines)


_DG_SKIP_LOGGED = {}


def _open_mouth(uid, st):
    """攒现场让模型判断「现在想不想开口、开口说什么」——心情是主角之一。

    生气时可能带刺、被晾着时可能冷淡、心情好才随口说件小事；不想说就闭嘴。
    返回 (要说的话, 理由)；不开口或没写出来时话为空，理由里写着为什么。
    """
    # 「预设」档：不问模型，按 问候检查分钟 的节拍固定开口（一句话打招呼）。
    # 「模型判断」档走下面那条路 —— 攒现场让模型决定想不想说、说什么。
    from core.framework.runtime_state import 是预设
    if 是预设("定时维护"):
        return "在吗", "预设档：按节拍打招呼", "greet"
    from core.framework.model_judge import _query
    from channels.message_channel import tidy_text
    scene = _greet_scene(uid, st)
    report_ok = bool(st.get("_report_ok"))
    report_line = (ASK_REPORT_OK + "\n") if report_ok else (ASK_REPORT_NO + "\n")
    ask = ASK_OPEN % (scene, report_line)
    try:
        from core.framework.extension_api import 模块 as _扩展模块_534
        _lp = getattr(_扩展模块_534('记忆学习'), 'learning_prompt')
        ask += _lp()          # 她攒的经验（含「句短、一次一两句、回车断句」），主动开口也照着说
    except Exception:                             # noqa: BLE001
        pass
    data = _query(ask, None, max_tokens=240)
    if data is None or "do" not in data:
        return "", "模型没给出结论", ""
    reason = str(data.get("reason") or "")
    kind = str(data.get("kind") or "").strip().lower()
    if not data.get("do"):
        return "", reason or "没由头", ""
    if kind not in ("report", "greet"):
        kind = "greet"
    if kind == "report" and not report_ok:
        return "", "刚报备过，这轮不报", ""
    # 第二趟：只拿这一路边由头的料，把**那一件事**说清楚。
    # 一次开口只推进一件事——报备就只报备，问他就只问一件，
    # 别把"你信不信渡鸦"和"被店主赶出来"粘成一句。
    try:
        pick = int(str(data.get("pick") or 0).strip() or 0)
    except Exception:                             # noqa: BLE001
        pick = 0
    if kind == "report":
        # 报备必须落在一件具体的事上：挑不出事就别报，别硬凑
        from core.framework.extension_api import 模块 as _扩展模块_558
        _evl = getattr(_扩展模块_558('生活现场'), 'life_event_line')
        if not _evl(pick):
            return "", "今天没有能报的具体事", ""
    only = _greet_scene(uid, st, kind, pick)
    one_rule = ASK_ONE_REPORT if kind == "report" else ASK_ONE_GREET
    # ASK_SAY 三个 %s：「你是谁」+「现场」+「这一条规矩」。以前只填后两个，
    # 第一个永远空着 → TypeError: not enough arguments for format string →
    # 整轮问候/报备全废（日志只打「日常问候出错:」第一行，堆栈在下一行没人看）。
    try:
        from core.framework.runtime_state import persona_name
        谁 = persona_name() or "她"
    except Exception:                             # noqa: BLE001
        谁 = "她"
    ask2 = ASK_SAY % (谁, only, one_rule)
    try:
        from core.framework.extension_api import 模块 as _扩展模块_573
        _lp2 = getattr(_扩展模块_573('记忆学习'), 'learning_prompt')
        ask2 += _lp2()    # 真正动嘴的是这一趟，经验得喂到这里（上一趟只是决定开不开口）
    except Exception:                             # noqa: BLE001
        pass
    data2 = _query(ask2, None, max_tokens=200)
    # 第二趟没答出来，这轮就不开口：第一趟那句是"三路料各取半句"的产物，
    # 拿它当兜底等于把要修的东西又发出去一遍。
    if not isinstance(data2, dict) or not str(data2.get("extra") or "").strip():
        return "", "这一句没写出来，这轮算了", ""
    # 别只留第一行：她想分两条说，换行得留着（一条一句是她的行文，由经验管）
    text = tidy_text(str(data2.get("extra") or "")).strip().strip("\"'“”「」").strip()
    # 这轮说的到底是哪件事：她报的是序号，序号只从 goal_rows() 这一处出，
    # 免得开口前随手挑的那条被记成"用过了"，真正说过的那条一直挂着。
    try:
        idx = int(str(data2.get("goal") or 0).strip() or 0)
    except Exception:                        # noqa: BLE001
        idx = 0
    if idx:
        from core.framework.extension_api import 模块 as _扩展模块_591
        _rows = getattr(_扩展模块_591('生活现场'), 'goal_rows')
        rows = _rows(0)
        if 0 < idx <= len(rows):
            st["_goal"] = str(rows[idx - 1].get("id") or "")
    return text, reason, kind


def _greet_picture(targets, text):
    """主动开口说的是"今天的事"：要不要配一张插画一起发，交给她判断。

    文字先发出去（她的话先到），图生成好再补一条；画不出来就当没这回事，
    别因为配图把整句话废掉。生图要三十多秒，扔线程里，别把问候的节拍卡住。
    """
    threading.Thread(target=_work, daemon=True, name="greet-picture").start()


def check_daily_greet():
    """主动开口：不按固定节拍念固定的话。

    每隔 check_minutes 看一次：把此刻的时间、手头的事、心情、最近聊了什么、
    他多久没来说话攒成现场，交给模型判断现在想不想开口、开口说什么。
    日程优先：睡、忙的时候不打扰；心情不好时可以干脆不开口。
    """
    cfg = cfg_get("生活现场.auto.daily_greet")
    if not cfg["enable"]:
        return
    from core.framework.config_load import 主人号 as _主号, 剥台 as _剥台
    from channels.message_channel import 平台 as _当前台
    # 名单条目是「号@平台」，dm/会话历史的键是裸号（private:2135498758），
    # 不剥台就永远查不到状态、写不进历史（2026-12-01 名单改格式后的回归）
    _默认 = _主号(_当前台()) or _剥台(str((CFG.get("owners") or [""])[0]))
    targets = [_剥台(str(x)) for x in (cfg["targets"] or [_默认])]
    if not targets:
        return
    now = time.time()
    st = load_dg_state()
    today = time.strftime("%Y-%m-%d")
    if st.get("date") != today:
        st = {"date": today, "count": 0, "last_send": 0.0, "last_check": 0.0}
        save_dg_state(st)

    # 评估节拍：到点才看一次，省得每 30 秒问一遍模型
    if now - (st.get("last_check") or 0.0) < float(cfg_get("定时维护.问候检查分钟")) * 60:
        return
    st["last_check"] = now
    save_dg_state(st)

    # 日程优先：睡着、忙着都不主动开口
    from core.framework.extension_api import 模块 as _扩展模块_639
    situation = getattr(_扩展模块_639('情绪引擎'), 'situation')
    phase = situation().get("phase")
    if phase in ("sleep", "busy"):
        log("[问候] 日程说她正%s，这轮不开口" % ("睡" if phase == "sleep" else "忙"))
        return

    ok, why = check_can_trigger("daily_greet")
    if not ok:
        log("[问候] 这轮跳过：%s" % why)
        return

    # 「主动开口」这一档：模型判断 = 就是下面原本的做法（攒现场问想不想说）；
    # 预设 = 这轮先掷一次，没中就整轮不开口。
    from core.framework.runtime_state import 过闸 as _过闸_问候
    if _过闸_问候("proactive") is False:
        log("[问候] 主动开口这档是「预设」，这轮没轮到，不开口")
        return

    # 情绪上来了就随手加一件当下想做的事——跟日程里别的事一样是事件，
    # 只是它由情绪触发、不是事先排的。加完当场结算一次情绪，跟别的事件同一条账。
    try:
        from core.framework.extension_api import 模块 as _扩展模块_660
        _feels_x = getattr(_扩展模块_660('情绪引擎'), 'feels')
        _f = _feels_x()
        _why = ""
        if _f["无聊"] >= 85:
            _why = "闷到 %.0f 了" % _f["无聊"]
        elif _f["疲惫"] >= 75:
            _why = "累到 %.0f 了" % _f["疲惫"]
        elif _f["开心"] <= 20 and _f["无聊"] >= 45:
            _why = "提不起劲、心里堵"
        if _why:
            from core.framework.extension_api import 模块 as _扩展模块_670
            _live = getattr(_扩展模块_670('生活现场'), 'live_event')
            _live(_why)
    except Exception as e:                    # noqa: BLE001
        log("[生活] 加临时事件失败: %s" % e)

    # 情绪是推力，不是闹钟：这会儿心里不太想说话，就别硬叫她开口。
    # （他要是已经很久没动静，还是得由她主动——那是另一条路，走时不看这个。）
    from core.framework.extension_api import 模块 as _扩展模块_677
    _want = getattr(_扩展模块_677('情绪引擎'), '想说')
    want = _want()
    from core.framework.runtime_state import dm as _dm0
    _ds0 = _dm0("private:%s" % targets[0]) or {}
    _last_seen = (_ds0.get("last_user") or _ds0.get("last_bot")
                  or GLOBAL.get("last_private") or 0.0)
    _silent_hours = (now - _last_seen) / 3600.0 if _last_seen else 99.0
    try:                        # 承诺账本到点结一次：欠分翻倍，攒够了才真不高兴
        from core.framework.extension_api import 模块 as _扩展模块_685
        _pcheck = getattr(_扩展模块_685('生活现场'), 'pledge_check')
        _n = _pcheck()
        if _n:
            log("[承诺] 这轮结了 %d 笔到期没做的" % _n)
    except Exception as e:      # noqa: BLE001
        log("[承诺] 结算失败: %s" % e)
    # 情绪的自然来源，按「过了多少小时」成比例加：忙久了累、深夜累、
    # 闷在家里闷、他久不吭声也闷。以前是每次检查固定 +6/+8，
    # 结果一天下来能刷到 80 多，直接把「想不想说话」压成 0（今天就是这么一整天没开口）。
    try:
        from core.framework.extension_api import 模块 as _扩展模块_695
        _feel0 = getattr(_扩展模块_695('情绪引擎'), 'feel')
        _prev_t = float(GLOBAL.get("feel_tick") or 0.0)
        _dt_h = min(1.0, (now - _prev_t) / 3600.0) if _prev_t else 0.0
        if _dt_h > 0:
            GLOBAL["feel_tick"] = now
            if phase == "busy":
                _feel0("疲惫", 4 * _dt_h, "手头正忙着")
            _hh = int(time.strftime("%H"))
            if _hh >= 22 or _hh < 6:
                _feel0("疲惫", 3 * _dt_h, "这么晚还醒着")
            _last_play = float(GLOBAL.get("last_play") or 0.0)
            if _last_play and (now - _last_play) > 4 * 3600 and phase == "free":
                _feel0("无聊", 3 * _dt_h, "闷在家里好几小时没出门")
            if _silent_hours >= 2:
                _feel0("无聊", 6 * _dt_h, "他没动静 %.0f 小时了" % _silent_hours)
            if _silent_hours >= 1:
                # 闲着没人理，好奇心自己慢慢涨（开源那套：好奇没有基线，待机会往上走）
                _feel0("好奇", 8 * _dt_h, "闲着没事，有点想找点事看")
    except Exception:                    # noqa: BLE001
        pass
    if want < 0.15 and _silent_hours < 6:
        log("[问候] 这会儿不太想开口（想说 %.2f，才隔了 %.0f 小时），这轮算了"
            % (want, _silent_hours))
        return

    # 主动开口按心情给额度：心情好一天能多说几条，心情差就躲着。
    # 不是死上限——额度是当前心情算出来的（参考 CC-emotion-plugin 的「心情好多说、心情差躲着」）。
    try:
        from core.framework.extension_api import 模块 as _扩展模块_723
        _want_cap = getattr(_扩展模块_723('情绪引擎'), '想说')
        _cap = int(2 + round(_want_cap() * 4))          # 2~6 条
        if int(st.get("count") or 0) >= _cap:
            log("[问候] 今天已主动说过 %d 条，这会儿心情只给到 %d 条，歇着"
                % (int(st.get("count") or 0), _cap))
            return
    except Exception:                        # noqa: BLE001
        pass

    # 不是按时间节流，是按「对方接没接」：她连着几条主动开口都没人回，
    # 真人这时候也不会继续对着空气说话。他一发消息，计数就归零。
    uid = targets[0]
    from core.framework.runtime_state import dm as _dm2
    dst = _dm2("private:%s" % uid)
    lu = (dst.get("last_user") or 0.0)
    # 她最后一句他还没接：这会儿不该再自己开新口。
    # 19:07 那次就是这样——他让她画图，她 19:06:41 回完，19:07:23 又自己讲了
    # 一段"点零钱、喝汤、看书"的流水账当新话题：他正等着看图纸，她在旁边抢话。
    lb = (dst.get("last_bot") or 0.0) or float(GLOBAL.get("last_bot_private") or 0.0)
    # 只在「她刚说完」的时候不抢话；几小时前那句早凉了，不该一直拦着——
    # 之前没有时间窗，昨天最后一句能把她今天一整天都堵死。
    if lb and lb > lu and (now - lb) < 4 * 3600:
        log("[问候] 她%s刚说完话，他还没接，这轮不开口（不抢话、不催）" % _ago(lb))
        return
    if lb and lb > lu:
        log("[问候] 她上次说话是 %s，他不接也凉了，可以重新开口" % _ago(lb))
    if lu > (st.get("seen_user") or 0.0):
        st["seen_user"] = lu
        st["unanswered"] = 0
        save_dg_state(st)
    stopped = int(cfg["max_unanswered"] or 3)
    if int(st.get("unanswered") or 0) >= stopped:
        log("[问候] 她已经连着 %d 条没等到他回话，这轮不开口，等他有动静"
            % int(st.get("unanswered") or 0))
        return

    # 不再按次数/间隔硬拦：今天开过几次、上次几点、你们多久没说话，
    # 都写在现场里，让她自己掂量这会儿该不该开口。
    text, reason, kind = _open_mouth(uid, st)
    if not text:
        log("[问候] 这轮不开口：%s" % (reason or "没由头"))
        return
    sent = False
    sent_to = []
    for u in targets:
        if send_text("private", u, text, trim=True):
            sent = True
            sent_to.append(u)
            set_active_lock()
            log("[问候] 自己开口·%s（%s）→ %s：%s"
                % ("报备" if kind == "report" else "找他",
                   reason or "没写理由", u, text))
            # 主动开口（报备/找他）也要进会话历史：不然下次他问「你不是修好了吗」，
            # LLM 根本不知道她说过「去磨坊修风车」（2026-12-02 13:03 就是这么丢的）。
            # push_turn 需要 user+reply 成对，这里单独 append 一条 assistant（她主动说）。
            # 记在循环里逐个目标写：以前这句在循环外用残留的 u，多目标时只记最后一个。
            try:
                from core.framework.runtime_state import SESSIONS, SESS_LOCK
                key = "private:%s" % u
                with SESS_LOCK:
                    SESSIONS.setdefault(key, []).append(
                        {"role": "assistant", "content": str(text)})
            except Exception as e:                # noqa: BLE001
                log("[问候] 写入会话历史失败: %s" % e)
        else:
            log("[问候] 发送失败（原因见上一条发送日志），下轮再说")
    if sent_to:
        _greet_picture(sent_to, text)          # 说的是今天的事，值不值得配一张，她定
    if sent:
        st["count"] = int(st.get("count") or 0) + 1
        st["last_send"] = now
        st["unanswered"] = int(st.get("unanswered") or 0) + 1
        if kind == "report":
            st["last_report"] = now          # 报备记一笔：下次再报要隔够时间
        _goal = str(st.get("_goal") or "")
        if _goal:
            try:
                from core.framework.extension_api import 模块 as _扩展模块_800
                _mu = getattr(_扩展模块_800('生活现场'), 'goal_mark_used')
                _mu(_goal)
            except Exception as e:                  # noqa: BLE001
                log("[目的] 标记已用失败: %s" % e)
            st["_goal"] = ""
        save_dg_state(st)


def daily_greet_loop():
    from core.framework.service import 继续运行, 等待
    while 继续运行():
        if not 等待(30):
            break
        try:
            check_daily_greet()
        except Exception:
            log("日常问候出错:\n" + traceback.format_exc())

def check_followup():
    """她问完话、对方长时间没回 → 让 AI 决定要不要再追一句（最多两次）。"""
    from core.framework.config_load import 剥台 as _剥台
    owners = [_剥台(str(x)) for x in CFG.get("owners")]   # 名单是「号@平台」，dm 键是裸号
    if not owners:
        return
    uid = owners[0]
    key = "private:%s" % uid
    from core.framework.runtime_state import dm
    st = dm(key)
    now = time.time()
    last_bot = (st.get("last_bot") or 0.0)
    last_user = (st.get("last_user") or 0.0)
    if not last_bot or last_user >= last_bot:
        return                                   # 她手上没有等回复的话
    # 不再按「至少等 45 分钟」硬掐：等了多久如实写进问题里，由她判断该不该催。

    # 你们正在群里聊得热乎：这时候私聊来一句"你怎么还不回我"就自相矛盾了
    from core.framework.runtime_state import group_chatting
    if group_chatting():
        log("[追问] 刚在群里跟他说过话，私聊不追")
        return

    from core.framework.extension_api import 模块 as _扩展模块_839
    situation = getattr(_扩展模块_839('情绪引擎'), 'situation')
    _phase = situation().get("phase")
    if _phase in ("sleep", "busy"):
        log("[追问] 她正在%s，没空等回音，这轮不催" % ("睡觉" if _phase == "sleep" else "忙"))
        return

    # 情绪是推力：这会儿心里不堵、也没特别想说话，就别硬追——追问是最容易被当成"定时器"的动作
    try:
        from core.framework.extension_api import 模块 as _扩展模块_847
        _want3 = getattr(_扩展模块_847('情绪引擎'), '想说')
        _feels3 = getattr(_扩展模块_847('情绪引擎'), 'feels')
        _f3 = _feels3()
        if _want3() < 0.3 and _f3.get("吃醋", 0) < 20 and _f3.get("无聊", 0) < 20:
            log("[追问] 这会儿没什么情绪推着，不追（想说 %.2f）" % _want3())
            return
    except Exception:                     # noqa: BLE001
        pass

    # 计数锚在「对方最后一条消息」上：追问不会刷新这个锚点，
    # 所以同一条消息最多被追两次；用 last_bot 当锚点会每次追问都重新计数。
    marks = st.setdefault("followups", {})
    stamp = str(int(last_user))
    done = int(marks.get(stamp) or 0)
    # 不再限制"最多追两次"：追过几次写进问题，让她自己判断要不要再催

    from core.framework.model_judge import yes_no
    from core.framework.extension_api import 模块 as _扩展模块_863
    compose = getattr(_扩展模块_863('情绪引擎'), 'compose')
    from channels.message_channel import send_text, note_bot_msg

    last_said = str(st.get("last_text") or "")
    # 把最近这一段对话（双方都算）带上：他是去上班/出门/忙，还是单纯没理人，差别很大；
    # 同一个话题聊得久，只看最后几句会断章取义
    from core.framework.runtime_state import get_history
    hist = get_history(key)
    keep = max(4, int(cfg_get("context_messages")))
    recent = []
    for msg in hist[-keep:]:
        body = str(msg.get("content") or "").strip().replace("\n", " ")
        if body:
            recent.append("%s：%s" % ("他" if msg.get("role") == "user" else "你", body))
    ctx = ("刚才的对话：\n" + "\n".join("- " + x for x in recent)) if recent else ""

    if not yes_no(ASK_NAG % (last_said or "（一句问话）", _ago(last_bot), done,
                             ("\n" + ctx) if ctx else ""),
                  tag="要不要追问"):
        marks[stamp] = done + 1                  # 问过这一回，下次把次数摆给她看
        return

    line = compose(ASK_NAG_LINE % (_ago(last_bot), last_said or "那句话",
                                   ("\n" + ctx) if ctx else ""),
                   max_tokens=40,
                   context=get_history(key))
    if not line:
        return
    if send_text("private", uid, line, trim=True):
        from core.framework.runtime_state import set_active_lock
        set_active_lock()            # 刚追过就别让规划器马上再补一句
        note_bot_msg(key, line)      # 记下追的这句，下次追问才不会重复
        marks[stamp] = done + 1      # 发送成功才记账：失败不标，下轮重试
        if len(marks) > 50:          # 只留最近的锚点，别让内存里的字典无限长
            for old in sorted(marks, key=lambda x: int(x))[:-20]:
                marks.pop(old, None)
        log("[追问] %d 分钟没回音，追了一句：%s" % ((now - last_bot) / 60, line))
    else:
        log("[追问] 发送失败（%s），不记账，下轮再试" % uid)


def check_backlog():
    """忙完拿起手机，补看忙的时候没看的那几条。

    范围只有「上一轮忙/睡时进来的」消息，不翻旧账；看过就记一笔，
    同一条不会再翻出来。要不要接、接哪条、说什么由模型挑，
    接不接只由读空气决定（跟平时群里接话同一个判断），另外两件都交给 AI，
    代码这边只留日程一票否决。
    """
    cfg = cfg_get("生活现场.auto.backlog")
    if not cfg["enable"]:
        return
    ok, _why = check_can_trigger("backlog")
    if not ok:
        return                    # 还在忙/还在睡，手机没拿起来
    now = time.time()
    # 不设"多久才能再看一次"：有没有没读的看水位线就知道，看完水位线就推走，
    # 同一条不会被翻第二遍，也不用靠冷却压着。
    from core.framework.runtime_state import GLOBAL
    since = (GLOBAL.get("backlog_read_until") or 0.0)
    from core.framework.chat_archive import fmt_list, unseen
    # 不设条数上限：忙时进来的全看。真要塞不下，按字数预算从最新往回取
    items = unseen(since, limit=int(cfg["max_items"] or 0))
    if items:
        cap = 12000
        picked, used = [], 0
        for it in reversed(items):
            used += len(str(it.get("text") or "")) + 30
            if used > cap:
                break
            picked.append(it)
        items = list(reversed(picked))
    if not items:
        return
    mark_auto_last("backlog")

    from core.framework.model_judge import _query
    from channels.message_channel import tidy_text
    from core.framework.extension_api import 模块 as _扩展模块_941
    situation = getattr(_扩展模块_941('情绪引擎'), 'situation')
    sit = situation()
    act = current_activity() or {}
    scene = (
        "你刚忙完，手机一直没看。现在拿起来，看到堆了 %d 条没读的：\n%s\n\n"
        "（%s，心情 %s，手头在「%s」）"
        % (len(items), "\n".join(fmt_list(items, int(cfg["text_len"] or 60))),
           time.strftime("%H:%M"), sit.get("mood") or "normal",
           act.get("title") or "刚忙完"))
    data = _query(ASK_BACKLOG % (scene,),
                  '{"pick": 编号数字, "reply": "要回的话", "reason": "一句话"}',
                  max_tokens=260)
    GLOBAL["backlog_read_until"] = now        # 看过了，同一条不再翻出来
    from core.framework.runtime_state import _global_save
    _global_save()

    if not isinstance(data, dict):
        log("[补看] 忙完看到 %d 条，没翻出什么" % len(items))
        return
    try:
        pick = int(data.get("pick") or 0)
    except Exception:                          # noqa: BLE001
        pick = 0
    if pick <= 0 or pick > len(items):
        log("[补看] 忙完看到 %d 条，没想接的：%s"
            % (len(items), str(data.get("reason") or "看过去了")))
        return
    target = items[pick - 1]
    text = (tidy_text(str(data.get("reply") or "")).strip()
            .strip("\"'“”「」").split("\n")[0].strip())
    if not text:
        return

    kind = "group" if str(target.get("kind")) == "group" else "private"
    chat = str(target.get("chat") or "")
    if not chat:
        return
    if kind == "group":
        if not cfg_get("群聊.enable") or not group_allowed(chat):
            log("[补看] 群 %s 现在不该说话，这条算了" % chat)
            return
        # 接不接只看读空气（跟平时群里接话同一个判断），不再有秒数/次数硬拦
        from core.framework.runtime_state import should_interject
        if not should_interject(chat, target.get("who") or "", str(target.get("text") or ""),
                                uid=str(target.get("uid") or ""),
                                msg_id=str(target.get("message_id") or target.get("mid") or "")):
            log("[补看] 读空气：这条不接")
            return

    at = (str(target.get("uid") or "") or None) if kind == "group" else None
    from core.framework.runtime_state import reply_like_human as _rlh
    sent = _rlh(kind, chat, text, str(target.get("text") or ""), at_qq=at)
    log("[补看] 忙完翻了 %d 条，接了 %s 那条「%s」→ %s"
        % (len(items),
           time.strftime("%m-%d %H:%M", time.localtime(target.get("ts") or 0.0)),
           str(target.get("text") or ""), text))
    if sent:
        mark_auto_last("backlog_reply")
        bump_action_today("backlog_reply")
        set_active_lock()
        if kind == "private":
            from core.framework.runtime_state import GLOBAL as _G
            _G["last_private"] = time.time()


def _plan_action():
    """让模型挑这一轮做什么（或什么都不做）。返回动作名或空串。

    「预设」档：不问模型，固定选第一个可用动作（可预测、省一次调用）。
    「模型判断」档走下面那条路 —— 把现场摆给模型决定。
    """
    from core.framework.runtime_state import 是预设
    auto = cfg_get("生活现场.auto")
    enabled = [k for k in AUTO_KINDS if (auto.get(k) or {}).get("enable")]
    if not enabled:
        return ""
    if 是预设("定时维护"):
        return enabled[0]
    from core.framework.model_judge import _query
    from core.framework.extension_api import 模块 as _扩展模块_1019
    situation = getattr(_扩展模块_1019('情绪引擎'), 'situation')

    # 不再按「最小间隔」把动作从候选里剔除：该不该重复做交给模型，
    # 我们只把「刚做过多久、今天几次」如实摆进提示词。
    available = list(enabled)
    counts = action_counts_today()
    day_start = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
    recent, never = [], []
    for name in enabled:
        last = float(AUTO_LAST.get(name, 0) or 0)
        done = int(counts.get(name, 0) or 0)
        # 昨天做过的算「今天还没做过」：不然会显示成「1440 分钟前刚做过」，
        # 模型就永远不去碰它（冲浪、名片赞之前就是这么被饿死的）
        if last < day_start:
            last = 0
        if last and done:
            recent.append("- %s：%s刚做过，今天共 %d 次"
                          % (name, _ago(last), done))
        elif last:
            recent.append("- %s：%s刚做过" % (name, _ago(last)))
        else:
            never.append(name)

    sit = situation()
    if sit.get("phase") in ("sleep", "busy"):
        log("[规划] 这轮不做（她正在%s）" % ("睡觉" if sit.get("phase") == "sleep" else "忙"))
        return ""
    if sit.get("wind_down"):
        log("[规划] 这轮不做（收尾，准备睡了）")
        return ""
    # ASK_PLAN 第一个 %s 是「你是 %s」，以前漏了 → TypeError → 规划全废
    try:
        from core.framework.runtime_state import persona_name
        谁 = persona_name() or "她"
    except Exception:                             # noqa: BLE001
        谁 = "她"
    data = _query(
        ASK_PLAN % (谁,
                    time.strftime("%H:%M"),
                    {"busy": "正忙", "sleep": "在睡觉"}.get(sit.get("phase"), "闲着"),
                    sit.get("mood"), sit.get("activity") or "发呆",
                    ago_text(sit.get("private_cold"))
                    if sit.get("private_cold") is not None else "还没",
                    ago_text(sit.get("group_hot"))
                    if sit.get("group_hot") is not None else "还没",
                    "\n".join(recent) or "（还没有）",
                    "、".join(never) or "（都做过了）",
                    "、".join(available)),
        '{"action": "动作名或 none", "reason": "一句话"}',
        max_tokens=120)

    if not isinstance(data, dict):
        return ""
    action = str(data.get("action") or "").strip().lower()
    why = str(data.get("reason") or "")
    if action in ("", "none", "no", "null") or action not in available:
        log("[规划] 这轮不做（%s）" % (why or "没兴致"))
        return ""
    log("[规划] 这轮做：%s（%s）" % (action, why or "无理由"))
    return action


def _run_action(name):
    # PAUSE 在：自主动作降级为「只提议」，一律不做（文档 A R9）
    from core.framework.runtime_state import paused as _paused
    if _paused():
        log("[自我层] PAUSE 在，这轮 %s 只提议，不做" % name)
        return
    # 先过闸：日程说睡着/忙着，这轮就别做，也算不上「做过」
    _ok, _why = check_can_trigger(name)
    if not _ok:
        log("[规划] %s 这轮不做：%s" % (name, _why))
        return
    fn = {"signature": do_auto_signature,
          "qzone": do_auto_qzone,
          "profile_like": do_auto_profile_like,
          "poke": do_random_poke,
          "qzone_browse": do_auto_qzone_browse,
          "qzone_comment": do_auto_qzone_comment,
          "play": do_auto_play,
          "bili": do_auto_bili,
          "douyin": do_auto_douyin,
          "greet": do_auto_greet}.get(name)
    if not fn:
        return
    fn()
    # 不管成没成，这轮算试过了：记下来，规划器才不会十分钟一次反复挑同一件事
    try:
        mark_auto_last(name)
        bump_action_today(name)
    except Exception as e:                        # noqa: BLE001
        log("[规划] 记录 %s 失败: %s" % (name, e))


def _pending_reply(item):
    """把当时该接没接的那句补上，并交代一句自己那会儿在干什么。"""
    from core.framework.extension_api import 模块 as _扩展模块_1115
    compose = getattr(_扩展模块_1115('情绪引擎'), 'compose')
    from core.framework.runtime_state import reply_like_human as _rlh
    who = str(item.get("who") or "群友")
    said = str(item.get("text") or "")
    why = str(item.get("why") or "腾不出手")
    私聊 = str(item.get("kind") or "group") != "group"
    line = compose(
        ("他刚才发了一句「%s」。那会儿你%s，这条你没看见，到现在才回过来。"
         "现在接一句：让他知道你为什么这么晚才应，再顺着他说的话往下接。"
         "用你自己的口气，别套话，别道歉，也别提消息记录这类东西。"
         % (said, why))
        if 私聊 else
        ("群里 %s 刚才说了一句「%s」。那会儿你%s，这条你没看见，"
         "到现在才回过来。现在接一句：让他知道你为什么这么晚才应，"
         "再顺着他说的话往下接。用你自己的口气，别套话，"
         "别道歉，也别提消息记录这类东西。"
         % (who, said, why)), max_tokens=220)
    if not line:
        return False
    # 引用要带群序号/发送者 uid（协议端 reply 段 #1 是 seq，不是 message_id）
    _引用 = {"id": str(item.get("msg_id") or ""),
             "seq": str(item.get("msg_seq") or ""),
             # item["uid"] 是 QQ 号（@ 用），原消息发送者的 uid 串是 sender_uid
             "uid": str(item.get("sender_uid") or "")}
    if not (_引用["id"] or _引用["seq"]):
        _引用 = None
    if 私聊:
        # 私聊没有 @ 这回事，直接回过去
        return bool(_rlh("private", str(item.get("gid") or ""), line, said,
                         reply_to=_引用))
    # 群里补回旧消息必须带 @ 或引用，不然人家不知道她在回哪句；私聊才不用
    return bool(_rlh("group", str(item.get("gid") or ""), line, said,
                     reply_to=_引用,
                     at_qq=(item.get("uid") or None), force_ref=True))


def reply_pending():
    """刚闲下来：把读空气判成「该接」而当时没空回的话，一条条补回去。

    这些已经判过要不要接了，这里不再反复判断，也不再限量。
    """
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1150
        pending_all = getattr(_扩展模块_1150('生活现场'), 'pending_all')
        pending_clear = getattr(_扩展模块_1150('生活现场'), 'pending_clear')
        rows = pending_all()
        if not rows:
            return 0
        # 只补最近三条：人睡醒不会把半夜的群聊逐条回完，那叫刷屏
        rows = sorted(rows, key=lambda r: float(r.get("ts") or 0))[-3:]
        said = 0
        for item in rows:
            if _pending_reply(item):
                said += 1
                time.sleep(random.uniform(3, 8))
        pending_clear()
        log("[待回复] 补回 %d 条当时该接的话" % said)
        return said
    except Exception as e:                            # noqa: BLE001
        log("[待回复] 补话出错: %s" % e)
        return 0


def auto_loop():
    """不再按固定间隔排期：每隔几分钟问模型一次「现在想做什么」。"""
    from core.framework.service import 等待
    auto = cfg_get("生活现场.auto")
    if not auto["enable"]:
        log("自动任务未开启")
        return
    minutes = float(auto["plan_minutes"] or 10)
    log("自主安排已启动：每 %g 分钟让模型决定一次做什么" % minutes)

    while True:
        if not 等待(minutes * 60):
            break
        for step, func in (("drain_pending", drain_pending),
                           ("check_followup", check_followup),
                           ("check_backlog", check_backlog),
                           ("maybe_reload_config", maybe_reload_config)):
            try:
                func()
            except Exception as e:                 # noqa: BLE001
                log("[周期] %s 异常: %s" % (step, e))
        # 学习总结已经交给 learning_engine 自己的线程（每 2 分钟看一次新样本）

        try:
            action = _plan_action()
            if action:
                _run_action(action)
        except Exception:
            log("[规划] 执行出错:\n%s" % traceback.format_exc())


def do_memory_nightly(force=False):
    """记忆维护：账本对账 → 健康行 → 晚间三行兜底。

    以前按 00:20 定点跑；现在改成**她睡着的时候**由夜间维护调（见 核心/夜间维护.py），
    同一个理由：重活别在有人说话的时候干。顺序纪律：**先 sync 再 verify**。
    """
    import os as _os
    import time as _time

    today = _time.strftime("%Y-%m-%d")
    if not force and str(GLOBAL.get("memory_maint_day") or "") == today:
        return ""
    log_path = _os.path.join(LOG_DIR, "memory_health.log")
    lines = ["---- %s 记忆维护" % _time.strftime(TS_FMT)]
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1213
        _paths = getattr(_扩展模块_1213('记忆学习'), '_paths')
        cmd_sync = getattr(_扩展模块_1213('记忆学习'), 'cmd_sync')
        cmd_verify = getattr(_扩展模块_1213('记忆学习'), 'cmd_verify')
        mem_path, led_path = _paths()
        cmd_sync(mem_path, led_path)
        cmd_verify(mem_path, led_path)
        lines.append("账本对账完成")
    except Exception as e:                                # noqa: BLE001
        lines.append("账本对账失败：%s" % e)
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1221
        _three = getattr(_扩展模块_1221('记忆学习'), 'nightly_three')
        got = _three() or ""
        if got:
            lines.append("三行：" + got.replace("\n", " / "))
    except Exception as e:                                # noqa: BLE001
        lines.append("三行失败：%s" % e)
    GLOBAL["memory_maint_day"] = today
    try:
        from core.framework.runtime_state import _global_save as _save
        _save()
    except Exception:                                     # noqa: BLE001
        pass
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:                                     # noqa: BLE001
        pass
    log("\n".join(lines))
    return "；".join(x for x in lines[1:])


def _注册服务():
    try:
        from core.framework.service import 注册服务
        注册服务("定时任务.auto", auto_loop, 线程名="auto-tasks")
        注册服务("定时任务.reminder", reminder_loop, 线程名="reminders")
        注册服务("定时任务.daily_greet", daily_greet_loop, 线程名="daily-greet")
    except Exception:            # noqa: BLE001
        pass


_注册服务()


# ================================================================
# 下面是 原 夜间维护.py（合并进这一个文件）：她睡着时的活
#   · 梗库换新（默认 7 天一次）· 给今天排一天的事 · 重新看她心里挂着什么
#   · 备份整个仓库（每夜一份）· 把今天的对话压成记忆条目 · 清旧日志
# 规矩：只在她睡着时干（情绪引擎.situation() 的 phase == "sleep"）；
# 每夜只干一遍，干完记在 维护状态.yaml；醒了不补做，等下一个夜里。
# ================================================================

import datetime
import glob
import shutil
import subprocess

from core.framework.runtime_state import 机器根, 仓库根

STATE_PATH = _data_path("维护状态.yaml")


def _load():
    doc = yaml_load(STATE_PATH, {}) or {}
    return doc if isinstance(doc, dict) else {}


def _save(doc):
    try:
        yaml_dump(STATE_PATH, doc)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 写状态失败: %s" % e)


def sleeping():
    """她现在睡着没有——状态判断只有一处：核心/此刻.py。"""
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1294
        is_sleep = getattr(_扩展模块_1294('生活现场'), 'is_sleep')
        return is_sleep()
    except Exception as e:                             # noqa: BLE001
        log("[维护] 判断睡没睡失败: %s" % e)
        return False


def _night_key():
    """这一夜算哪一夜——按**她正在睡的这一段**算，不按钟点算。

    她的作息是"22:30 睡到 24:00，接着 00:00 睡到 07:10"，跨了零点还是同一夜。
    以前按"凌晨 4 点前算前一天"，于是 00:10 干一遍、04:10 又干一遍（备份、梗库、
    向量全来两次）；后来段键带 " 22:30" 后缀，22:30 段和 00:00 段还是对不上，
    一夜照样跑两遍。现在统一成「夜的归属日」：中午 12 点前算昨天那夜，
    之后算今天这夜——22:30 段和 00:00 段拿到同一个键，一夜只干一遍。
    """
    from core.framework.extension_api import 模块 as _扩展模块_1311
    current_activity = getattr(_扩展模块_1311('生活现场'), 'current_activity')
    act = current_activity() or {}
    if act.get("sleep"):
        start = str(act.get("start") or "")
        _hour = int(start.split(":")[0])
        if _hour < 12:
            return time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    return time.strftime("%Y-%m-%d")


def run_once(force=False):
    """把这一夜的维护做掉。返回做过哪些事（给日志/测试看）。"""
    if not force and not sleeping():
        return []
    st = _load()
    night = _night_key()
    if not force and str(st.get("最后维护") or "") == night:
        return []
    done = []
    # 0) 表情图题材：老图没标签，夜里补几张（白天不占资源）
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1338
        label_recent = getattr(_扩展模块_1338('网络梗库'), 'label_recent')
        _n = label_recent(6)
        if _n:
            done.append("表情标签：补了 %d 张" % _n)
    except Exception as e:                            # noqa: BLE001
        _log("表情标签失败: %s" % e)
    # 1) 梗库：**每夜都看一眼有没有新版**，变了才下（不再按天数算）
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1346
        update_db = getattr(_扩展模块_1346('网络梗库'), 'update_db')
        db_meta = getattr(_扩展模块_1346('网络梗库'), 'db_meta')
        remote_version = getattr(_扩展模块_1346('网络梗库'), 'remote_version')
        available = getattr(_扩展模块_1346('网络梗库'), 'available')
        tag = remote_version() if available() else ""
        if not available() or (tag and tag != str(st.get("梗库标记") or "")):
            ok, msg = update_db()
            done.append("梗库：" + ("换好了（%s 条）" % db_meta().get("count") if ok else msg))
            if ok:
                st["梗库标记"] = tag or ""
                st["梗库时间"] = time.time()
                st["梗库失败次数"] = 0
            else:
                st["梗库失败次数"] = int(st.get("梗库失败次数") or 0) + 1
                if int(st["梗库失败次数"]) >= 3:
                    _tell_owner("📚 连着几夜没换上新梗库：%s" % msg)
                    st["梗库失败次数"] = 0
        else:
            done.append("梗库：还是最新的%s" % ("（没拿到远端标记）" if not tag else ""))
    except Exception as e:                             # noqa: BLE001
        log("[维护] 梗库更新出错: %s" % e)
        done.append("梗库：出错（%s）" % e)
    # 2) 今天的事先排好（醒来就有日子过）
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1367
        _seed = getattr(_扩展模块_1367('生活现场'), 'life_seed')
        today_events = getattr(_扩展模块_1367('生活现场'), 'today_events')
        if not today_events():
            evs = _seed()
            done.append("生活：排了 %d 件" % len(evs or []))
    except Exception as e:                             # noqa: BLE001
        log("[维护] 今天的小事预排失败: %s" % e)
    # 3) 记忆维护：账本对账 + 每晚三行（原来定点 00:20 跑，现在跟着睡眠走）
    try:
        do_memory_nightly = globals().get('do_memory_nightly')   # 合并后同文件，直接用
        got = do_memory_nightly()
        if got:
            done.append("记忆：" + got)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 记忆维护失败: %s" % e)
        done.append("记忆：出错（%s）" % e)
    # 4) 备份：只在她睡着的时候备（白天备会把磁盘和 IO 全占了）
    try:
        path, missing = create_backup()
        if path:
            done.append("备份：%s（%s）" % (os.path.basename(path), backup_size(path)))
            if missing:
                log("[维护] 备份缺这些：%s" % "、".join(missing))
        else:
            done.append("备份：没成")
    except Exception as e:                             # noqa: BLE001
        log("[维护] 备份失败: %s" % e)
        done.append("备份：出错（%s）" % e)
    # 5) 顺手清一下收到的图（临时目录里一天前的）
    try:
        from channels.message_channel import _sweep_incoming
        _sweep_incoming()
    except Exception as e:                             # noqa: BLE001
        log("[维护] 临时目录清理失败: %s" % e)
    # 5.5) 日志：和 S0 一样，留最近「一级天数」（默认 20 天），更早的清掉
    try:
        from core.framework.runtime_state import 日志清理
        gone = 日志清理()
        if gone:
            done.append("日志：" + gone)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 日志清理失败: %s" % e)
        done.append("日志：出错（%s）" % e)
    # 5.6) 聊天档案：按「聊天保留天数」清理（抄 NRM 的 MESSAGE_RETAIN_DAYS）
    try:
        from core.framework.chat_archive import auto_purge
        n = auto_purge()
        if n:
            done.append("聊天档案：清掉 %d 条旧的" % n)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 聊天档案清理失败: %s" % e)
        done.append("聊天档案：出错（%s）" % e)
    # 6) 记忆向量：趁夜里把还没算过的条目先算好，聊天时不用现算（现算要几秒）
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1420
        _embed = getattr(_扩展模块_1420('记忆学习'), '_embed')
        from core.framework.extension_api import 模块 as _扩展模块_1421
        MEMORY = getattr(_扩展模块_1421('记忆学习'), 'MEMORY')
        texts = []
        for _uid, items in list(MEMORY.items()):
            for it in (items or []):
                t = str((it or {}).get("text") or "").strip()
                if t:
                    texts.append(t)
        got = 0
        for i in range(0, len(texts), 32):
            got += sum(1 for v in _embed(texts[i:i + 32]) if v)
        if texts:
            done.append("向量：%d/%d 条算好了" % (got, len(texts)))
    except Exception as e:                             # noqa: BLE001
        log("[维护] 预建向量失败: %s" % e)
    # 7) 目的：夜里重新看一眼，醒来能带着事开口
    try:
        from core.framework.extension_api import 模块 as _扩展模块_1437
        _refresh = getattr(_扩展模块_1437('生活现场'), 'goal_refresh')
        n = _refresh(force=True)
        done.append("目的：新挂 %d 件" % n)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 目的提炼失败: %s" % e)
    # 协议端的事一概不在这里：QQ 升到哪个版本、锚点还找不找得到、要不要重编原生层，
    # 那是「连接」那一侧自己的活（连接/QQ/宿主层/巡检.py），机器人不该知道。
    # 她这一侧只认一个 onebot_url，端点不答话就看门狗喊人。

    st["最后维护"] = night
    st["上次维护时间"] = time.time()
    _save(st)
    if done:
        log("[维护] 这一夜收拾完了（%s）：%s" % (night, "；".join(done)))
    return done


def _tell_owner(text):
    try:
        from core.framework.config_load import 主人号
        from channels.message_channel import send_text, 平台 as 当前台
        # 按当前平台挑主人号：同一个人在 QQ/B站/抖音是不同号，发错平台就发给别人了
        号 = 主人号(当前台())
        if 号:
            send_text("private", 号, text)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 通知主人失败: %s" % e)


def loop():
    """常驻：睡着的时候干活，隔一阵看一次。"""
    from core.framework.service import 继续运行, 等待
    log("[维护] 夜间维护已启动：她睡着的时候换梗库、排今天的事、提炼目的")
    while 继续运行():
        try:
            if not 等待(float(cfg_get("定时维护.维护检查分钟")) * 60):
                break
            run_once()
        except Exception as e:                         # noqa: BLE001
            log("[维护] 循环出错: %s" % e)
            if not 等待(300):
                break


# ---------------------------------------------------------------- 备份
# 备份本来就只在睡觉时跑（见上面 run_once 的第 4 步），所以并进来，
# 不再单独一个"备份管理"模块来回 import。

BACKUP_ROOT = os.path.join(仓库根, "backup")
BACKUP_README = os.path.join(仓库根, "HANDOFF.md")

def newest_backup_age():
    """最近一份备份是多少秒之前做的；一份都没有返回 None。

    启动时用它决定要不要补备份：一小时内备过就别再备，
    否则反复重启会把几天前的历史快照全挤出保留份数（真丢过东西才发现）。
    """
    if not os.path.isdir(BACKUP_ROOT):
        return None
    stamps = []
    for name in os.listdir(BACKUP_ROOT):
        path = os.path.join(BACKUP_ROOT, name)
        if not os.path.isdir(path):
            continue
        try:
            stamps.append(os.path.getmtime(path))
        except OSError:
            continue
    if not stamps:
        return None
    return max(0.0, time.time() - max(stamps))


INTERVAL = 12 * 3600      # 兜底节流（手动跑 backup_loop 时用）；自动备份由夜间维护调度
KEEP = int(cfg_get("框架.backup.keep") or 10)      # 保留几份：全项目只此一处（行为规则.yaml 的 backup）

# 代码项：机器/ 下的这几项才进快照。数据/ 日志/ 媒体/ 素材/ 控制台/ 各自有各自的副本，
# 系统/ 也不备 —— 那层是跟本机绑定的适配（D-Bus、截图、进程、MCP），换机器要按那台机器重写。
# 备份只带机器人本体（核心/ 通道/ launcher.py）。
_IGNORE_CODE = ["__pycache__/", "*.pyc", "*.pyo", "*.tmp", ".git/"]
_代码项 = ("source",)
_IGNORE_DATA = ["__pycache__/", "*.pyc", "*.pyo", "*.tmp", "*.log", "thumbs.db", ".DS_Store",
                # 这两份跟机器环境走，换机器要现场重建，备了反而会被照抄。
                # 不带前导斜杠：网络配置**按人格分**了（数据/<人格>/网络配置.yaml），
                # 锚在根上只排掉一份，别的她的端口/token 就跟着备份走了。
                "网络配置.yaml", "软件清单.yaml"]
_IGNORE_MEDIA = ["*.tmp", "thumbs.db", ".DS_Store", ".cache/"]


_LOCK = threading.Lock()


def _log(msg):
    print("[备份] %s %s" % (time.strftime(TS_FMT), msg), flush=True)


def _cfg(path, default):
    """带默认值取配置。cfg_get 只收一个参数且缺项抛 KeyError（配置是唯一真相），
    以前这里写成 cfg_get(path, default) 直接 TypeError 被下面吞掉，永远返回 default。"""
    try:
        from core.framework.runtime_state import cfg_get
        val = cfg_get(path)
        return default if val is None else val
    except Exception:                             # noqa: BLE001
        return default


def _list_backups():
    if not os.path.isdir(BACKUP_ROOT):
        return []
    out = []
    for name in os.listdir(BACKUP_ROOT):
        path = os.path.join(BACKUP_ROOT, name)
        if os.path.isdir(path) and len(name) == 15 and name[8] == "_":
            out.append((name, path))
    out.sort()
    return out


def cleanup(keep=KEEP):
    """只保留最近 keep 份，返回删掉的目录名。"""
    removed = []
    items = _list_backups()
    for name, path in items[:-keep] if keep > 0 else items:
        try:
            shutil.rmtree(path, ignore_errors=True)
            removed.append(name)
        except Exception as e:                    # noqa: BLE001
            _log("清理失败 %s: %s" % (name, e))
    return removed


def _copy_tree(src, dst, prev=None, ignore=()):
    """复制目录到 dst；prev 是上一份快照的同名目录，内容没变就做硬链接（省空间）。

    rsync 不在的话退回普通复制——慢一点，但不会备份失败。
    """
    if not os.path.isdir(src):
        return False
    os.makedirs(dst, exist_ok=True)
    if shutil.which("rsync"):
        args = ["rsync", "-a", "--delete"]
        for pat in ignore:
            args += ["--exclude", pat]
        if prev and os.path.isdir(prev):
            args += ["--link-dest", os.path.abspath(prev)]
        args += [src.rstrip("/") + "/", dst.rstrip("/") + "/"]
        try:
            subprocess.run(args, check=True, capture_output=True, text=True, timeout=3600)
            return True
        except Exception as e:                    # noqa: BLE001
            _log("rsync 失败（%s），改用普通复制" % str(e))
    shutil.copytree(src, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(*[p.strip("*/") for p in ignore]))
    return True


def _copy_file(src, dst):
    if not os.path.isfile(src):
        return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return True


def create_backup():
    """立刻做一次完整备份，返回 (备份目录, 缺失清单)；失败返回 (None, 缺失清单)。"""
    with _LOCK:
        if not os.path.isdir(os.path.join(机器根, "source", "core")):
            _log("找不到 机器/core/，跳过")
            return None, []
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        dest = os.path.join(BACKUP_ROOT, stamp)
        prev = _list_backups()[-1][1] if _list_backups() else None
        include_media = bool(_cfg("框架.backup.include_media", True))
        keep = KEEP
        missing = []
        try:
            os.makedirs(dest, exist_ok=True)
            # 1. 代码：机器/ 下 source/（快照里仍叫 源码副本，老备份不断档）
            for _项 in _代码项:
                源 = os.path.join(机器根, _项)
                落 = os.path.join(dest, "源码副本", _项)
                if os.path.isfile(源):
                    _copy_file(源, 落)
                else:
                    _copy_tree(源, 落,
                               prev=os.path.join(prev, "源码副本", _项) if prev else None,
                               ignore=_IGNORE_CODE)
            # 2. 账号数据（顺手把跟机器环境走的 network / installed_apps 剔掉）
            _copy_tree(os.path.join(机器根, "数据", "config"), os.path.join(dest, "配置副本"),
                       prev=os.path.join(prev, "配置副本") if prev else None,
                       ignore=_IGNORE_DATA)
            for rel in ("网络配置.yaml", "软件清单.yaml"):
                for 落 in (os.path.join(dest, "数据副本", rel),
                           *glob.glob(os.path.join(dest, "数据副本", "*", rel))):
                    if os.path.exists(落):
                        os.remove(落)
            # 3. 媒体（硬链接去重）
            if include_media:
                _copy_tree(os.path.join(机器根, "数据", "media"), os.path.join(dest, "媒体副本"),
                           prev=os.path.join(prev, "媒体副本") if prev else None,
                           ignore=_IGNORE_MEDIA)
            # 交接文档：Bot 根那一份，原样带进快照
            _copy_file(BACKUP_README, os.path.join(dest, "部署手册.md"))
        except Exception as e:                    # noqa: BLE001
            _log("备份失败: %s" % e)
            shutil.rmtree(dest, ignore_errors=True)
            return None, missing
        removed = cleanup(keep)
        _log("完成 → %s（清理 %d 份旧备份）" % (dest, len(removed)))
        if missing:
            _log("这些没找到、没备进这一份：%s" % "、".join(missing))
        return dest, missing


def backup_size(path):
    """这份快照实占多少（硬链接只算一次）。

    Linux 有 du；Windows/macOS 没有就用 os.walk 按 (st_dev, st_ino) 去重累加，
    跨平台都给出人类可读大小，不依赖外部命令。
    """
    du = shutil.which("du")
    if du:
        try:
            out = subprocess.run([du, "-sh", path], capture_output=True,
                                 text=True, timeout=600).stdout
            return out.split()[0]
        except Exception:                         # noqa: BLE001
            pass
    try:
        见 = set()
        总 = 0
        for 根, _目录们, 文件们 in os.walk(path):
            for 名 in 文件们:
                try:
                    st = os.stat(os.path.join(根, 名))
                except OSError:
                    continue
                键 = (st.st_dev, st.st_ino)
                if 键 in 见:
                    continue
                见.add(键)
                总 += st.st_size
        for 单位 in ("B", "K", "M", "G", "T"):
            if 总 < 1024 or 单位 == "T":
                return "%.1f%s" % (总, 单位)
            总 /= 1024.0
    except Exception:                             # noqa: BLE001
        pass
    return "?"




def _注册服务():
    try:
        from core.framework.service import 注册服务
        注册服务("夜间维护.loop", loop, 线程名="night-work")
    except Exception:            # noqa: BLE001
        pass


_注册服务()


def _work():
    """问候图片的后台线程。"""
    import time
    try:
        time.sleep(1)
    except Exception:
        pass
