"""哔哩哔哩通道：她上 B 站一律走「连接」那边的哔哩哔哩协议端，不开客户端、不抓网页。

为什么不再自己抓网页（2026-11-23 用户定的）：
  · 网页那条路要 `bilibili_sessdata`、要 wbi 签名、动不动 `-352` 风控，
    而且抓来的东西是「一个游客看到的」，不是**她自己的号**看到的；
  · 连接那边（`连接/哔哩哔哩/协议层`）已经把 cookie、签名、私信轮询、动作全做完了，
    端点就摆在 `网络配置.yaml` 的 `端点` 里 —— 走它，点赞/评论/动态/私信
    都记在她自己名下，这才叫「她上 B 站」。

这个模块只做三件事：
  1. **找端点**：端点表里哪个是哔哩哔哩（用 协议适配 探到的 app_name 认，不写死端口）；
  2. **翻人话**：动作回包是字段堆，这里压成她能读的一行/一段；
  3. **记账与克制**：今天赞了几个、投了几个币、评论了几条，写完落在
     `数据/<人格>/配置/自动维护/B站状态.yaml`，超了就不再做（公开动作要有上限）。

⚠ 这里几个动作是**公开**的（评论、发动态、弹幕、私信），会对真人可见。
   所以全部走上限，且只在她明确要做的时候才调 —— 不在这里自作主张。
"""

import time
from contextlib import contextmanager

from core.framework.runtime_state import (cfg_get, 设当前号, 设平台, 端点表, log,
                           _data_path)
from channels.quota_ledger import 每日配额

状态路径 = _data_path("B站状态.yaml")

# 每天最多做几次。**币会花掉、评论和动态别人看得见**，宁可少不可多。
默认上限 = {"like": 30, "coin": 3, "fav": 10, "comment": 5,
            "dynamic": 2, "danmaku": 3, "dm": 3}


# ---------------------------------------------------------------- 找端点
_号缓存 = {"v": None, "ts": 0.0}


def B站号():
    """端点表里哪个号是哔哩哔哩。认不出来返回空串（那就什么都别做）。

    判据只看「这个端点自己报的是什么」：启动时 协议适配 已经把每个号的
    app_name 探过一遍（`qqhook-bili`），这里读那份缓存，读不到就当场问一次。
    """
    # 60 秒内问过一次就用那次的结果；端点要是刚重启过，过一会儿自己会重新认
    if _号缓存["v"] is not None and time.time() - float(_号缓存["ts"] or 0) < 60:
        return _号缓存["v"]
    表 = 端点表()
    if not 表:
        return ""
    名们 = {}
    try:
        from channels.protocol_adapter import PROTO
        名们 = {str(k): str((v or {}).get("name") or "")
                for k, v in (PROTO.get("按端") or {}).items()}
    except Exception:                                  # noqa: BLE001
        pass
    for 条 in 表:
        if "bili" in 名们.get(条["uin"], "").lower():
            _号缓存.update(v=条["uin"], ts=time.time())
            return _号缓存["v"]
    # 缓存里没有：挨个问一遍（本机 HTTP，几十毫秒，只问一次）
    from channels.message_channel import onebot_api
    for 条 in 表:
        旧 = 设当前号(条["uin"])
        try:
            回 = onebot_api("get_version_info", timeout=3) or {}
            名 = str(((回.get("data") or {}) or {}).get("app_name") or "")
        except Exception:                              # noqa: BLE001
            continue
        finally:
            设当前号(旧)
        if "bili" in 名.lower():
            _号缓存.update(v=条["uin"], ts=time.time())
            log("[B站] 认出端点：%s（%s）" % (条["uin"], 名))
            return _号缓存["v"]
    _号缓存.update(v="", ts=time.time())
    return ""


def 可用():
    """现在能不能上 B 站：有端点、而且这个号是真登着的。"""
    return bool(B站号())


@contextmanager
def _以号(号):
    """临时把「这条线程替谁干活」切成 B 站那个号，出来再换回去。

    机器人里所有 onebot_api 都按线程的「当前号」找端点，不切就会拿 QQ 的号去调
    B 站动作（→ 404 / 动作不存在），这也是「同一件事只改一处」的代价。
    """
    旧 = 设当前号(号)
    旧平 = 设平台("哔哩哔哩")      # 这一段里打的流水都算 B 站说的（日志页按这个分维）
    try:
        yield
    finally:
        设平台(旧平)
        设当前号(旧)


def _调(动作, **参数):
    号 = B站号()
    if not 号:
        raise RuntimeError("没有哔哩哔哩端点（网络配置.yaml 的 端点 里缺这个号）")
    from channels.message_channel import onebot_api
    with _以号(号):
        回 = onebot_api(动作, **参数)
    # onebot_api 失败（没端点/网络断/超时）返回 None：以前 `or {}` 把它吞成空回包，
    # 状态空串不抛，点赞/投币/收藏照样记账 return True——假成功就是这么来的
    if not isinstance(回, dict):
        raise RuntimeError("B 站动作 %s 没成：接口没回话（%s）" % (动作, 回))
    状态 = str(回.get("status") or "")
    if 状态 and 状态 != "ok":
        raise RuntimeError("B 站动作 %s 没成：%s"
                           % (动作, 回.get("message") or 回.get("wording") or 回.get("retcode")))
    return 回.get("data")


# ---------------------------------------------------------------- 记账
# 计数/换天/上限/摘要在 通道/配额账本.py（跟抖音共用一份），这里只留
# B 站自己的明细格式：互动（给谁点的赞/评论了啥）、看过（今天看了什么）。
_账 = 每日配额(
    状态路径=状态路径, 默认上限=默认上限,
    配置路径="生活现场.auto.bili.上限",
    摘要前缀="今天在 B 站：", 标签="B站",
    显示名={"like": "赞", "coin": "币", "fav": "藏", "comment": "评论",
           "dynamic": "动态", "danmaku": "弹幕", "dm": "私信"})

上限 = _账.上限
今日次数 = _账.今日次数
还剩 = _账.还剩
今日摘要 = _账.今日摘要


def _记一笔(类, 东西=""):
    记 = None
    if 东西 and 类 in ("like", "coin", "fav", "comment", "danmaku"):
        记 = {"类": 类, "什么": str(东西)[:80], "ts": time.time()}
    _账.记一笔(类, 明细键="互动" if 记 else None, 明细=记)


def 记看过(条):
    """把「今天看过什么」记一笔 —— 她后面聊天会自己想起来看过。"""
    if not 条:
        return
    with _账.锁:
        文 = _账.读()
        文.setdefault("看过", [])
        观 = [x for x in (文.get("看过") or []) if isinstance(x, dict)]
        观.append({"bvid": str(条.get("bvid") or ""), "标题": str(条.get("标题") or "")[:80],
                   "UP": str(条.get("UP") or ""), "ts": time.time()})
        文["看过"] = 观[-60:]
        _账.存(文)


def 看过(limit=5):
    """最近看过什么：[{标题, UP, 时间}]，新的在前（ts 在盘上是可读时间，读回来是浮点）。"""
    观 = [x for x in (_账.读().get("看过") or []) if isinstance(x, dict)]
    出 = []
    for x in list(reversed(观))[:max(1, int(limit))]:
        条 = dict(x)
        try:
            条["时间"] = time.strftime("%m-%d %H:%M", time.localtime(float(x.get("ts") or 0)))
        except (TypeError, ValueError):
            条["时间"] = ""
        出.append(条)
    return 出


def 看过的标题们(limit=40):
    """只要标题（用来避免反复看同一条）。"""
    return {str(x.get("bvid") or "") for x in (_账.读().get("看过") or [])
            if isinstance(x, dict)}


# ---------------------------------------------------------------- 只读：刷 / 搜 / 看
def 刷(数量=6, 页=1):
    """首页推荐（就是她打开 B 站首页会看到的那一屏）。"""
    return _调("bili_recommend", 数量=int(数量), 页=int(页)) or []


def 热门(数量=10):
    """全站热门榜。"""
    return _调("bili_popular", 数量=int(数量)) or []


def 搜(词, 数量=8):
    """搜视频。"""
    词 = str(词 or "").strip()
    if not 词:
        return []
    return _调("bili_search", 关键词=词, 数量=int(数量)) or []


def 看(对象, 弹幕条数=40):
    """看一条视频：详情 + 一撮弹幕（别人在叫什么，就是她"看到"的内容）。

    为什么带弹幕：B 站字幕覆盖率只有一成左右，光有标题和简介聊不出东西；
    弹幕是**别人看的时候说的话**，正好给她"这视频在讲什么/大家在乐什么"的实感。
    """
    详 = _调("bili_video_info", 视频=str(对象)) or {}
    if not 详.get("标题"):
        return {}
    出 = dict(详)
    try:
        弹 = _调("bili_danmaku", 视频=str(对象), 最多=max(1, int(弹幕条数))) or {}
        行 = [str(x.get("文本") or "") for x in (弹.get("弹幕") or []) if x.get("文本")]
        出["弹幕"] = 行[:max(1, int(弹幕条数))]
        出["弹幕总条数"] = int(弹.get("条数") or 0)
    except Exception as e:                             # noqa: BLE001
        log("[B站] 弹幕没拉到：%s" % e)
        出["弹幕"] = []
    记看过(出)
    return 出


def 说明(详):
    """详情 → 一段人话（给提示词用）。看不了就返回空串，别硬编。"""
    if not 详 or not 详.get("标题"):
        return ""
    数 = 详.get("数据") or {}

    def _万(n):
        n = int(n or 0)
        return ("%.1f 万" % (n / 10000.0)) if n >= 10000 else str(n)

    句 = ["【B站视频】%s" % 详["标题"]]
    if 详.get("UP"):
        句.append("UP主 %s" % 详["UP"])
    if 详.get("时长"):
        秒 = int(详["时长"])
        句.append("时长 %d 分 %d 秒" % (秒 // 60, 秒 % 60) if 秒 >= 60 else "时长 %d 秒" % 秒)
    if 数:
        句.append("播放 %s、弹幕 %s、评论 %s" % (_万(数.get("view")), _万(数.get("danmaku")),
                                              _万(数.get("reply"))))
    文 = "，".join(句)
    简 = " ".join(str(详.get("简介") or "").split())
    if 简:
        文 += "。简介：%s" % 简[:220].rstrip("。，、；;：:")
    弹 = [x for x in (详.get("弹幕") or []) if str(x).strip()]
    if 弹:
        文 += "。弹幕里在说：%s" % " ｜ ".join(弹[:24])
    else:
        文 += "。（没拉到弹幕，只能看到标题和简介）"
    return 文


# ---------------------------------------------------------------- 有副作用的：赞 / 币 / 藏 / 评论 / 动态
def 点赞(对象):
    _调("bili_like", 视频=str(对象), 开=True)
    _记一笔("like", 对象)
    return True


def 投币(对象, 枚数=1):
    if 还剩("coin") <= 0:
        return False
    枚 = max(1, min(int(枚数 or 1), 2, 还剩("coin")))
    _调("bili_coin", 视频=str(对象), 枚数=枚)
    _记一笔("coin", 对象)
    return True


def 收藏(对象):
    if 还剩("fav") <= 0:
        return False
    _调("bili_fav", 视频=str(对象))
    _记一笔("fav", 对象)
    return True


def 三连(对象):
    if 还剩("coin") <= 0:
        return False
    _调("bili_triple", 视频=str(对象))
    _记一笔("like", 对象)
    _记一笔("coin", 对象)
    _记一笔("fav", 对象)
    return True


def 分享(对象):
    _调("bili_share", 视频=str(对象))
    return True


def 评论(对象, 文本):
    """在视频下写一条评论。**别人看得见**，所以有每日上限，且空话不发。"""
    文 = " ".join(str(文本 or "").split())
    if not 文:
        return False
    if 还剩("comment") <= 0:
        log("[B站] 今天的评论配额用完了（%d 条），不发" % 上限("comment"))
        return False
    _调("bili_comment", 视频=str(对象), 文本=文[:400])
    _记一笔("comment", "%s：%s" % (对象, 文[:40]))
    return True


def 发弹幕(对象, 文本, 秒=1.0):
    文 = " ".join(str(文本 or "").split())
    if not 文:
        return False
    if 还剩("danmaku") <= 0:
        return False
    _调("bili_send_danmaku", 视频=str(对象), 文本=文[:100], 秒=float(秒 or 1.0))
    _记一笔("danmaku", "%s：%s" % (对象, 文[:40]))
    return True


def 发动态(文本, 标题=""):
    """发一条纯文字动态（公开，粉丝在 t.bilibili.com 看得见）。"""
    文 = str(文本 or "").strip()
    if not 文:
        return {}
    if 还剩("dynamic") <= 0:
        log("[B站] 今天的动态配额用完了（%d 条），不发" % 上限("dynamic"))
        return {}
    出 = _调("bili_send_dynamic", 文本=文, 标题=标题 or "") or {}
    _记一笔("dynamic", 文[:40])
    return 出


def 私信(uid, 文本):
    """给某个 B 站 uid 发私信（只能给关注/互关的人发，陌生人 1 条上限）。"""
    文 = str(文本 or "").strip()
    if not 文 or not str(uid or "").strip():
        return False
    if 还剩("dm") <= 0:
        return False
    号 = B站号()
    _调("send_private_msg", user_id=str(uid), message=[{"type": "text",
                                                       "data": {"text": 文}}])
    _记一笔("dm", "%s：%s" % (uid, 文[:40]))
    log("[B站] 私信 → %s（自己 %s）" % (uid, 号))
    return True


def 互关():
    """她关注的人/互关的人（挑私信对象用）。"""
    try:
        return _调("bili_mutual_followings") or []
    except Exception as e:                             # noqa: BLE001
        log("[B站] 取互关列表失败：%s" % e)
        return []


_主缓存 = {"v": None, "ts": 0.0}


def 主人B站号():
    """老主顾名单里，哪一个是他在 B 站的号。

    owners 里两个平台的号混着放（QQ 号 + B 站 uid），光看数字分不出谁是谁。
    所以认人只认一条：**owners 里的某个 uid 出现在她的互关列表里** —— 那就是 B 站的他。
    认不出来就返回空串：宁可这条不发，也别把私信甩到陌生人身上。
    """
    if _主缓存["v"] is not None and time.time() - float(_主缓存["ts"] or 0) < 600:
        return _主缓存["v"]
    try:
        from core.framework.config_load import 名单条目
        # owners 是「号@平台」（2026-12-01 起）：只认 B 站那条（或没标平台的），
        # 拿整串跟互关里的裸 uid 比，永远撞不上 —— B 站私信分享就是这么断的。
        名单 = {号 for 号, 台 in 名单条目(cfg_get("owners"))
                if 号 and (not 台 or 台 == "哔哩哔哩")}
    except Exception:                                  # noqa: BLE001
        名单 = set()
    出 = ""
    if 名单:
        for 人 in (互关() or []):
            uid = str((人 or {}).get("user_id") or "").strip()
            if uid and uid in 名单:
                出 = uid
                break
    # 认出来了才缓存：认不出来多半是那一下网络抽了（SSL 断、超时），
    # 把「空」也缓存十分钟，等于这十分钟里她都当他是陌生人。下次再问就是了。
    if 出:
        _主缓存.update(v=出, ts=time.time())
    return 出


def 分享视频(uid, 对象, 话=""):
    """把一条视频**当视频卡**分享到某个 uid 的私信里（B 站偏视频分享，光甩链接没意思）。

    只发真卡片（App 通道 msg_type=7，要当时的号有 access_token）；发不出去就抛错，
    不改发封面图。卡片上没有她的口气，所以发完再补一句人话。
    """
    if not str(uid or "").strip() or not str(对象 or "").strip():
        return {}
    if 还剩("dm") <= 0:
        log("[B站] 今天私信额度用完了，这条视频不分享")
        return {}
    出 = _调("bili_send_video", user_id=str(uid), 视频=str(对象)) or {}
    话 = str(话 or "").strip()
    if 话:
        try:
            _调("send_private_msg", user_id=str(uid),
                message=[{"type": "text", "data": {"text": 话}}])
        except Exception as e:                             # noqa: BLE001
            log("[B站] 分享完那句话没发出去：%s" % e)
    _记一笔("dm", "%s：视频 %s" % (uid, 对象))
    log("[B站] 分享视频 → %s（%s，%s）" % (uid, 对象, 出.get("方式") or "?"))
    return 出


def 未读():
    try:
        return _调("get_unread_count") or {}
    except Exception:                                  # noqa: BLE001
        return {}


# 平台能力登记（业务层只按能力名查，不认平台名）
from core.framework.platform_capability import 注册 as _注册平台能力  # noqa: E402

_注册平台能力(
    "bilibili",
    能收="这边只能收文字和图",
    不可提="别许诺发语音、发文件，",
)


# ---- agent 工具（本平台业务动作；登记到平台能力表，公共层只按名分发）----
# ---- B 站：全部走「连接」的哔哩哔哩协议端（用户 2026-11-23 定的：不许走网页或客户端）----
BILI_TOOLS = [{
    "type": "function",
    "function": {
        "name": "bili_browse",
        "description": "刷 B 站：不给词就是首页推荐，给「热门」是全站热门榜，其它词是搜索。"
                       "返回一批视频（标题 / UP / 播放量 / BV 号），挑一条有意思的用 bili_watch 细看。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "留空=推荐，热门=热门榜，其它=搜索词"}}}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_watch",
        "description": "看一条 B 站视频：标题、UP、时长、播放/弹幕/评论数、简介，还有别人发的弹幕。"
                       "对方发 BV 号或 B 站链接过来时用它；看完就能聊内容了。",
        "parameters": {"type": "object", "properties": {
            "target": {"type": "string", "description": "BV 号 / av 号 / B 站链接"}},
            "required": ["target"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_act",
        "description": "对一条 B 站视频做动作：like=点赞，coin=投币（会花掉硬币），fav=收藏，"
                       "triple=一键三连，danmaku=发弹幕（要 text，20 字内），comment=发评论（要 text）。"
                       "弹幕和评论别人看得见，别乱发；每天有上限。",
        "parameters": {"type": "object", "properties": {
            "target": {"type": "string"},
            "do": {"type": "string", "description": "like|coin|fav|triple|danmaku|comment"},
            "text": {"type": "string", "description": "danmaku/comment 要写的内容"}},
            "required": ["target", "do"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_post",
        "description": "在自己 B 站主页发一条纯文字动态（公开，粉丝看得见）。每天最多两条。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}}, "required": ["text"]}
    }
}, {
    "type": "function",
    "function": {
        "name": "bili_dm",
        "description": "在 B 站给别人发私信（只能发给关注过/互关的人，陌生人发不出去）。"
                       "带 video（BV 号或链接）= 把那条视频**当视频卡**分享过去，"
                       "text 就是随卡片一起说的那句话 —— 在 B 站分享东西就用这个，别只甩链接。",
        "parameters": {"type": "object", "properties": {
            "uid": {"type": "string"}, "text": {"type": "string"},
            "video": {"type": "string", "description": "可选：BV 号 / av 号 / B 站链接"}},
            "required": ["uid"]}
    }
}]


def _bili_tool(name, args):
    """B 站工具的落地：调本模块的协议端封装。"""
    import sys
    _bili = sys.modules[__name__]
    if not _bili.可用():
        return "B 站那边没连上（端点没认出来），这次先别上 B 站"
    if name == "bili_browse":
        q = str(args.get("query") or "").strip()
        if not q:
            行 = _bili.刷(8)
        elif q in ("热门", "热榜", "hot"):
            行 = _bili.热门(8)
        else:
            行 = _bili.搜(q, 8)
        if not 行:
            return "什么都没翻到"
        return "\n".join("- %s（%s）UP %s，播放 %s"
                          % (x.get("标题"), x.get("bvid"), x.get("UP") or "?", x.get("播放") or 0)
                          for x in 行[:8])
    if name == "bili_watch":
        详 = _bili.看(str(args.get("target") or ""), 弹幕条数=40)
        句 = _bili.说明(详)
        return 句 or "这条没看开（BV 号对不对？）"
    if name == "bili_act":
        目标 = str(args.get("target") or "")
        做 = str(args.get("do") or "").lower().strip()
        文 = str(args.get("text") or "")
        if 做 == "like":
            _bili.点赞(目标)
            return "点了赞"
        if 做 == "coin":
            return "投了币" if _bili.投币(目标, 1) else "今天的硬币额度用完了"
        if 做 == "fav":
            return "收藏了" if _bili.收藏(目标) else "今天的收藏额度用完了"
        if 做 == "triple":
            return "一键三连了" if _bili.三连(目标) else "今天的硬币额度用完了"
        if 做 == "danmaku":
            return ("弹幕发出去了" if _bili.发弹幕(目标, 文)
                    else "弹幕没发（没写内容，或今天额度用完了）")
        if 做 == "comment":
            return ("评论发出去了" if _bili.评论(目标, 文)
                    else "评论没发（没写内容，或今天额度用完了）")
        return "不认识的动作：%s" % 做
    if name == "bili_post":
        出 = _bili.发动态(str(args.get("text") or ""))
        return "动态发出去了" if 出 else "动态没发（空内容，或今天额度用完了）"
    if name == "bili_dm":
        谁 = str(args.get("uid") or "").strip()
        文 = str(args.get("text") or "")
        频 = str(args.get("video") or "").strip()
        if 频:
            return ("视频卡片发过去了" if _bili.分享视频(谁, 频, 文)
                    else "视频没发（今天额度用完了 / 对方收不到 / 链接认不出来）")
        ok = _bili.私信(谁, 文)
        return "私信发出去了" if ok else "私信没发（空内容 / 今天额度用完了 / 对方收不到）"
    return "不认识的动作"

from core.framework.platform_capability import 注册工具 as _注册工具  # noqa: E402

_注册工具("bilibili", BILI_TOOLS, 可用, _bili_tool, "B站")
