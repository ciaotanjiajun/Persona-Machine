"""协议适配：把「我们用的 action」和「对面支持什么」隔开一层。

机器人眼里只有一个 OneBot 端点，**不知道底下装的是谁**（自研的、NapCat、还是别家）。
换端真正的麻烦不是标准接口，而是我们顺手用惯的那些**扩展**：
空间（说说/点赞/评论）、正在输入、戳一戳、好友申请扩展……各家叫法都不一样。

所以这里做三件事：
  1. 启动时探一下端点（get_version 只用来打日志；扩展能力**问接口**，不问名字）；
  2. 扩展 action 统一走别名表（能映射的映射，映射不了的返回 None 让调用方降级）；
  3. 端点上没有的扩展动作，用一次就记住、之后不再试 —— 宁可少一个功能，
     也不要每次调用都报一堆错（只关缺的那一个，不连坐同号别的扩展）。
"""

import time

from 核心.框架.运行状态 import log

# OneBot11 标准动作：换谁都得有
STANDARD = {
    "get_login_info", "get_group_list", "get_friend_list", "get_group_member_list",
    "get_forward_msg", "get_image", "get_file", "send_msg", "send_private_msg",
    "send_group_msg", "set_group_add_request", "set_friend_add_request",
    "delete_msg", "get_msg", "set_group_ban",
}

# 各家自己加的：名字一样不多，功能一样更少
ALIAS = {
    # 戳一戳：有的端分 group_poke / friend_poke，有的统一 send_poke
    "group_poke": "send_poke",
    "friend_poke": "send_poke",
    # 正在输入：有的端叫 set_input_status，有的没有
    "set_input_status": "set_input_status",
}

# 我们额外用到的扩展动作（OneBot 11 标准里没有这些，实测有的端实现了）
扩展动作 = {
    "send_qzone_msg", "delete_qzone_msg", "get_qzone_feeds", "get_qzone_msg_list",
    "like_qzone", "comment_qzone", "get_profile_like",
    "set_doubt_friends_add_request", "get_doubt_friends_add_request",
    "set_self_longnick",
}

PROTO = {"按端": {}, "ts": 0.0}
_warned = set()


def _条(号=""):
    """一个号一段：能力**按端点各记各的**。

    以前是一份全局 PROTO：两个号一起跑时，A 号没有空间接口被判死，
    B 号有也一起被关掉 —— 一个号的短板拖累另一个号。
    """
    from 核心.框架.运行状态 import 当前号, 主号
    名 = str(号 or 当前号() or 主号() or "默认")
    return PROTO["按端"].setdefault(名, {"name": "", "关": set(), "ts": 0.0})


def probe(onebot_api):
    """启动时把端点表里的**每个号**各探一遍：名字只进日志，扩展能力拿只读接口试。

    以前这里是按 app_name 里有没有 "snow"/"qqhook" 判扩展 —— 那是拿厂牌当能力表：
    换个端、或者同一个端改个名字，空间说说/点赞/改签名/戳一戳就整片被关掉。
    现在改成探一个只读的扩展接口（get_profile_like：查自己收到多少赞），
    它答得上来就说明这套扩展在；答不上来先按在跑，等第一次调用失败再关（见 判失败）。
    """
    from 核心.框架.运行状态 import 端点表, 设当前号
    表 = 端点表()
    if not 表:
        log("[协议] 没有端点可探（网络配置.yaml 里既没有 端点: 也没有 onebot_url）")
        return PROTO
    for 段 in 表:
        号 = 段["uin"]
        记 = _条(号)
        # 重探就重来：上次关掉的动作放出来再试一次（换端/修好之后不用重启机器）
        记.update(name="", 关=set(), ts=time.time())
        旧号 = 设当前号(号)
        try:
            ver = onebot_api("get_version", timeout=8) or {}   # 参数一律走关键字
            data = (ver.get("data") if isinstance(ver, dict) else None) or {}
            记["name"] = " ".join(x for x in (str(data.get("app_name") or ""),
                                             str(data.get("app_version") or "")) if x).strip()
        except Exception as e:                                # noqa: BLE001
            log("[协议] %s 问 get_version 没答上来：%s" % (号 or "?", e))
        try:
            # onebot_api(action, timeout=None, **params)：参数必须当关键字传，
            # 传成第二个位置参数会落到 timeout 上（自测时踩过，探测永远判「没有」）
            答 = onebot_api("get_profile_like", timeout=8, count=1)
            好 = isinstance(答, dict) and (答.get("status") == "ok" or 答.get("retcode") == 0)
        except Exception:                                     # noqa: BLE001
            好 = False
        finally:
            设当前号(旧号)
        # 探到了就确认「在」；探不到**不急着关** —— 启动早期自己的 uid 表还没热起来，
        # 这类接口本来就会答不上来（实测：mock 起来时 get_profile_like 就回 1404）。
        # 真没有的话，第一次调用就会失败，那时由 判失败() 按动作关（见 判失败）。
        log("[协议] %s 端点：%s（扩展接口%s）"
            % (号 or "?",
               记["name"] or "未上报",
               "在" if 好 else "没探到，先按在跑，缺哪个动作就在第一次调用时单独关掉"))
    PROTO["ts"] = time.time()
    return PROTO


# 「端点没这个动作」的措辞 —— 认字不认 retcode：
# 1404 既盖「没这动作」也盖「缺参数」（2026-12-07 改签名报「缺 long_nick」就是 1404，
# 被当成端点没有，整号扩展全关，发说说跟着「接口没回话」一直到重启）。
_没实现话 = ("没实现", "尚未实现", "未实现", "not implemented",
            "unknown action", "unknown api", "未知动作", "没有这个动作",
            "没有该动作", "不支持的动作", "unsupported action")


def _是没实现(答):
    """端点答「这个动作我没有」才算；缺参数、业务被拒、临时出错都不算。"""
    if not isinstance(答, dict):
        return False
    话 = str((答 or {}).get("message") or (答 or {}).get("wording") or "").lower()
    return any(k in 话 for k in _没实现话)


def 判失败(act, 答=None):
    """扩展动作在端点上**没有实现**：**这个号的这个动作**别再试（只喊一次）。

    两个坑都踩过，判据写死在这儿：
      · 只关「没实现」。缺参数（缺 long_nick）、业务被拒、临时出错都是「动作在、
        这次没成」，连坐全关会误杀 —— 2026-12-07 改签名参数名打错，整号扩展全关，
        发说说一直「接口没回话」到重启才恢复。
      · 只关这一个动作，不连坐同号别的扩展。一个动作缺，不该拖垮整套空间能力。
    """
    名 = str(act or "")
    if 名 not in 扩展动作 and 名 not in ALIAS:
        return
    if not _是没实现(答):
        return
    记 = _条()
    关 = 记.setdefault("关", set())
    if 名 in 关:
        return
    关.add(名)
    log("[协议] %s 上没有 %s → 这个动作先关着（同号别的扩展不受影响）"
        % (_条名(), 名))


def _条名():
    from 核心.框架.运行状态 import 当前号
    return 当前号() or "主号"


def adapt(action, params=None):
    """(真正要调的 action, 参数)；这一端不支持就返回 (None, None)。

    调用方不用改：onebot_api 里拿到 None 就当"这功能这会儿没有"，静默降级。
    """
    act = str(action or "")
    params = params if isinstance(params, dict) else {}
    if act in STANDARD:
        return act, params
    if act in 扩展动作 and act in _条().get("关", ()):
        if act not in _warned:
            _warned.add(act)
            log("[协议] %s 在这个端点上没有，相关功能先关着" % act)
        return None, None
    # 别名：参数名可能也得跟着换（poke 一类）
    if act in ALIAS:
        real = ALIAS[act]
        if real == "send_poke":
            p = dict(params)
            gid = p.pop("group_id", None)
            uid = p.pop("user_id", None) or p.pop("qq", None)
            p["user_id"] = uid
            if gid:
                p["group_id"] = gid
            return real, p
        return real, params
    return act, params


# ---------------------------------------------------------------- 认平台
# 这条事件从哪一家来。以前只认哔哩哔哩一家（判 event["哔哩"] / 平台=="哔哩哔哩"），
# 别的都默认成 QQ —— 抖音接上之后，抖音私信全被当成 QQ：
# 日志页打〔人格｜QQ〕、提示词按 QQ 说、回复还拿 QQ 的地址去发（uid 是抖音的，
# QQ 那边根本没有这个人）。2026-11-26 用户在抖音发「菜单」没反应就是这么来的。
_台别名 = {
    "qq": "QQ",
    "bilibili": "哔哩哔哩", "bili": "哔哩哔哩", "哔哩哔哩": "哔哩哔哩",
    "douyin": "抖音", "douyin_web": "抖音", "抖音": "抖音",
}


def 事件平台(事件, 退回="QQ"):
    """(平台名, 这个平台从哪认出来的)。

    三条线索按可靠程度排：
      1. `self.platform`：OneBot 12 的规范字段，协议端自己报的（douyin / bilibili / qq）；
      2. 协议端顺手捎的自家标记（抖音那一段 `抖音`、B 站那一段 `哔哩`）；
      3. 都没带就问端点表：`网络配置.yaml` 里这个号写的是什么平台。
    三条都认不出来才算退回（默认 QQ）—— 认不出就猜，只会把一个人格的记忆和语气串到别人身上。
    """
    if isinstance(事件, dict):
        自己 = 事件.get("self")
        if isinstance(自己, dict):
            名 = str(自己.get("platform") or "").strip().lower()
            if 名 in _台别名:
                return _台别名[名], "self.platform"
        if 事件.get("平台"):
            return str(事件["平台"]), "事件自带"
        for 键 in ("抖音", "哔哩"):
            if isinstance(事件.get(键), dict):
                return "抖音" if 键 == "抖音" else "哔哩哔哩", "事件段落"
        号 = str(事件.get("self_id") or "").strip()
        if 号:
            try:
                from 核心.框架.运行状态 import 端点
                段 = 端点(号) or {}
                名 = str(段.get("平台") or "").strip()
                if 名 in _台别名.values():
                    return 名, "端点表"
            except Exception:                     # noqa: BLE001
                pass
    return 退回, "退回"


def info():
    """给面板/自检看的一行：每个号一段。"""
    段们 = PROTO.get("按端") or {}
    if not 段们:
        return "未探测"
    return " · ".join("%s %s（扩展%s）" % (号, 记.get("name") or "未探测",
                                          "开" if 记.get("ext") else "关")
                      for 号, 记 in 段们.items())


# ---------------------------------------------------------------- 事件归一
# 机器人内部一直按 OneBot 11 的形状写：post_type / message_type / raw_message 是
# CQ 串。协议端写 协议版本: 12 时推上来的是段数组，字段名也换了一代。
# 与其让下面几百行都判两代，不如在**入口**就翻回 11 形状：一处翻译，全局无感。

# 12 的段名和 11 的 CQ 码不是一一对应的（at→mention、reply 拿 message_id），
# 所以回填的时候按 11 的写法造，跟 包成事件 出来的串长得一样。
def _段回串(段们):
    """12 的段数组 → 11 的 CQ 串。认不出的段丢掉，不猜。"""
    部 = []
    for 段 in 段们 or []:
        if not isinstance(段, dict):
            continue
        类 = 段.get("type")
        数 = 段.get("data") or {}
        if 类 == "text":
            部.append(str(数.get("text") or ""))
        elif 类 == "mention":
            部.append("[CQ:at,qq=%s]" % (数.get("user_id") or ""))
        elif 类 == "face":
            部.append("[CQ:face,id=%s]" % (数.get("id") or ""))
        elif 类 == "reply":
            部.append("[CQ:reply,seq=%s]" % (数.get("message_id") or ""))
        elif 类 == "image":
            部.append("[CQ:image,file=%s,url=%s]"
                      % (数.get("file_id") or 数.get("file") or "", 数.get("url") or ""))
        elif 类 == "record":
            部.append("[CQ:record,file=%s,url=%s]"
                      % (数.get("file_id") or 数.get("file") or "", 数.get("url") or ""))
        elif 类 == "file":
            部.append("[CQ:file,file=%s,file_id=%s]"
                      % (数.get("file_name") or "", 数.get("file_id") or ""))
    return "".join(部)


def 归一事件(事件):
    """OneBot 12 的事件 → 内部一直用的 11 形状。已经是 11 的原样返回。

    判据只看一个：有没有 self 对象、又没有 post_type。不靠端口号也不靠配置 ——
    同一个进程可能同时收两个号、两代的推送，事件自己带够信息就不必问别人。
    """
    if not isinstance(事件, dict) or 事件.get("post_type"):
        return 事件
    类 = str(事件.get("type") or "")
    if not 类:
        return 事件
    出 = dict(事件)
    出["post_type"] = 类
    自己的 = 事件.get("self") or {}
    出["self_id"] = 自己的.get("user_id") or 事件.get("self_id") or 0
    细 = str(事件.get("detail_type") or "")
    if 类 == "message":
        出["message_type"] = 细 or "private"
        # 协议端给自报消息打了 sub_type=message_sent：还原成 11 的 message_sent，
        # 下面「她自己的话只落档、不回」那条路就还认得出来。
        if str(事件.get("sub_type") or "") == "message_sent":
            出["post_type"] = "message_sent"
        段们 = 事件.get("message")
        串 = 事件.get("alt_message")
        if not isinstance(串, str) or not 串:
            串 = _段回串(段们 if isinstance(段们, list) else [])
        出["raw_message"] = 串
        出["message"] = 串
    elif 类 == "notice":
        出["notice_type"] = 细
    elif 类 == "request":
        出["request_type"] = 细
    elif 类 == "meta_event":
        出["meta_event_type"] = 细
    # 12 的 ID 全是字符串，11 那边全是整数：内部索引按整数建的，这里换回来。
    for 键 in ("user_id", "group_id", "message_id", "self_id", "target_id", "operator_id"):
        值 = 出.get(键)
        if isinstance(值, str) and 值.isdigit():
            出[键] = int(值)
    return 出
