"""好友申请：自动同意 + 陌生申请轮询。

为什么单开一块：QQ/NTQQ 那一侧会把「有人加你好友」报成两条东西——

  1. `post_type=request, request_type=friend` 事件（带 flag，能直接同意）；
  2. 一条私聊文本「请求添加你为好友」（QQ 自己的系统提示）。

以前两边都没人管，于是：
  · request 事件在 handle_message 里被 `post_type != "message"` 直接 return 掉，
    申请就挂在客户端里，得主人自己去 QQ 点「同意」；
  · 那条文本被当成普通私聊递给了模型，她照着陌生人的口吻回了
    「已通过 ✅ 我是 AI 助手」——人设当场崩掉。

这里只做两件事：把申请同意掉，把结果告诉主人。要不要自动同意由
行为规则.yaml 的 `interaction.auto_accept_friend` 决定（默认开）。
"""

import time

from 核心.框架.运行状态 import CFG, cfg_get, log
from 通道.消息通道 import onebot_api, send_text

# QQ 自己的好友系统提示：这些不是「他在跟你说话」
FRIEND_NOTES = ("请求添加你为好友", "我们已成功添加为好友",
                "以上是打招呼的内容", "现在可以开始聊天啦",
                "你已添加了", "对方开启了朋友验证")

_LAST_NOTE = {}          # uid -> ts：同一条系统提示别一遍遍回


def is_friend_note(text):
    """这句是不是 QQ 的好友系统提示（不是人说的话）。"""
    t = str(text or "")
    return bool(t) and any(k in t for k in FRIEND_NOTES)


def _auto_ok():
    """要不要自动同意好友申请。

    「预设」档：按 情绪引擎.interaction.auto_accept_friend 的开关走（可预测）。
    「模型判断」档：问模型「这个人要不要加」（更像人，但要花调用）。
    """
    预设 = bool((cfg_get("情绪引擎.interaction") or {}).get("auto_accept_friend"))
    try:
        from 核心.框架.运行状态 import 插件模式
        if 插件模式("好友关系") != "模型判断":
            return 预设
        from 核心.框架.模型判断 import _query
        data = _query(
            "有人加你好友（验证消息在下面）。要不要同意？"
            "默认同意，除非明显是广告/机器人。",
            '{"accept": true}', max_tokens=20)
        if isinstance(data, dict) and "accept" in data:
            return bool(data["accept"])
    except Exception:                             # noqa: BLE001
        pass
    return 预设


def _notify_owner(line, 平台=None):
    from 核心.框架.配置加载 import 主人号
    from 通道.消息通道 import 平台 as 当前台
    # 按平台挑主人号（同一个人在 QQ/B站/抖音是不同号），只报给那一位
    号 = 主人号(平台 or 当前台())
    if 号:
        try:
            send_text("private", 号, line)
        except Exception as e:                        # noqa: BLE001
            log("[好友] 通知主人失败: %s" % e)


def _resp_ok(resp):
    if not isinstance(resp, dict):
        return False
    return str(resp.get("status") or "").lower() in ("ok", "async") \
        or resp.get("retcode") == 0


def _blocked(uid):
    """黑名单里的人不加；白名单非空时只加白名单里的人。"""
    bl = [str(x) for x in (CFG.get("private_blacklist") or [])]
    wl = [str(x) for x in (CFG.get("private_whitelist") or [])]
    if uid in bl:
        return "在黑名单里"
    if wl and uid not in wl:
        return "不在私聊白名单里"
    return ""


# 群请求挂起记录：flag 有时效，超过这个时长就作废
REQ_TTL = 6 * 3600
REQ_KEY = "群请求"


def _reqs():
    """挂在内存又落盘的那几条群请求。"""
    from 核心.框架.运行状态 import GLOBAL
    rows = GLOBAL.get(REQ_KEY)
    if not isinstance(rows, list):
        rows = []
        GLOBAL[REQ_KEY] = rows
    return rows


def _save_reqs():
    from 核心.框架.运行状态 import _global_save
    try:
        _global_save()
    except Exception as e:                            # noqa: BLE001
        log("[好友] 群请求落盘失败: %s" % e)


def _owner_list():
    return [str(x) for x in (CFG.get("owners") or [])]


def _group_blocked(gid):
    """这个群在不在黑名单里。"""
    gid = str(gid or "")
    bl = [str(x) for x in (cfg_get("群聊.blacklist") or [])]
    return gid in bl


def _do_group(flag, sub_type, approve):
    """同意或拒绝一条群请求，返回是否成功。"""
    resp = onebot_api("set_group_add_request", flag=str(flag),
                      sub_type=str(sub_type or "invite"),
                      approve=bool(approve))
    return _resp_ok(resp), resp


def _handle_group_request(event):
    """群邀请/加群申请：主人自己拉的直接进，别人拉的一律先问。"""
    flag = str(event.get("flag") or "")
    gid = str(event.get("group_id") or "")
    inviter = str(event.get("user_id") or "")
    sub = str(event.get("sub_type") or "")
    way = "邀请我进群" if sub == "invite" else "申请让我进群"
    if not flag:
        log("[好友] 群请求没有 flag，没法同意：群 %s 发起人 %s" % (gid, inviter))
        _notify_owner("有人%s，群 %s，发起人 QQ%s，但这条没带 flag，"
                      "我没法同意，你手动处理一下。" % (way, gid, inviter))
        return
    if _group_blocked(gid):
        log("[好友] 群 %s 在黑名单里，不处理这条%s请求" % (gid, way))
        _notify_owner("有人%s，群 %s，发起人 QQ%s，这个群在黑名单里，我没进。"
                      % (way, gid, inviter))
        return
    if inviter in _owner_list():
        ok, resp = _do_group(flag, sub, True)
        if ok:
            log("[好友] 主人%s，群 %s，已同意" % (way, gid))
            _notify_owner("你%s，群 %s，我已经进去了。" % (way, gid))
        else:
            log("[好友] 同意进群失败，群 %s：%s" % (gid, resp))
            _notify_owner("你%s，群 %s，但我同意失败：%s" % (way, gid, resp))
        return
    # 别人拉的：挂着等主人表态，回「同意」或「拒绝」
    rows = [r for r in _reqs() if isinstance(r, dict) and r.get("flag") != flag]
    rows.append({"flag": flag, "group_id": gid, "inviter": inviter,
                 "sub_type": sub, "ts": time.time()})
    _reqs()[:] = rows[-10:]
    _save_reqs()
    log("[好友] 群 %s 有%s的请求，发起人 QQ%s，等主人表态" % (gid, way, inviter))
    _notify_owner("有人%s，群 %s，发起人 QQ%s。要我进就回「同意」，不进就回「拒绝」。"
                  % (way, gid, inviter))


def answer_group_request(text, target_id=None):
    """主人回「同意」「拒绝」时处理挂着的群请求；返回 True 表示这条已经处理掉了。"""
    t = str(text or "").strip().strip("。，,！!　 ")
    if not t or len(t) > 8:
        return False
    yes = t in ("同意", "同意进群", "同意加入", "通过", "批准", "进吧", "加吧")
    no = t in ("拒绝", "不同意", "不通过", "拒绝进群", "不进", "别进")
    if not (yes or no):
        return False
    now = time.time()
    rows = [r for r in _reqs()
            if isinstance(r, dict) and r.get("flag")
            and now - float(r.get("ts") or 0) < REQ_TTL]
    if not rows:
        return False                      # 没有挂着的请求，当普通聊天处理
    row = rows[-1]
    ok, resp = _do_group(row.get("flag"), row.get("sub_type"), yes)
    rest = [r for r in _reqs() if isinstance(r, dict)
            and r.get("flag") != row.get("flag")]
    _reqs()[:] = rest
    _save_reqs()
    gid = str(row.get("group_id") or "")
    verb = "同意" if yes else "拒绝"
    if ok:
        log("[好友] 主人回「%s」，已%s，群 %s" % (t, verb, gid))
        _notify_owner("已%s %s 的进群请求。" % (verb, gid))
    else:
        log("[好友] %s失败，群 %s：%s" % (verb, gid, resp))
        _notify_owner("%s %s 的请求没成功：%s" % (verb, gid, resp))
    return True


def handle_request(event):
    """处理 OneBot 的 request 事件（好友申请 / 群邀请）。"""
    rtype = str(event.get("request_type") or "")
    flag = str(event.get("flag") or "")
    uid = str(event.get("user_id") or "")
    comment = " ".join(str(event.get("comment") or "").split())
    if rtype == "friend":
        why = _blocked(uid)
        if why:
            log("[好友] QQ%s 申请加好友，跳过（%s）" % (uid, why))
            return
        if not _auto_ok():
            log("[好友] QQ%s 申请加好友（留言：%s），自动同意已关，等主人处理"
                % (uid, comment or "无"))
            _notify_owner("有人加我好友：QQ%s（留言：%s）。自动同意是关着的，你去点一下。"
                          % (uid, comment or "无"))
            return
        if not flag:
            log("[好友] QQ%s 的申请没带 flag，没法同意" % uid)
            return
        resp = onebot_api("set_friend_add_request", flag=flag, approve=True)
        if _resp_ok(resp):
            log("[好友] 已同意 QQ%s 的好友申请（留言：%s）" % (uid, comment or "无"))
            _notify_owner("有人加我好友：QQ%s（留言：%s）——已经同意了。"
                          % (uid, comment or "无"))
        else:
            log("[好友] 同意 QQ%s 的申请失败：%s" % (uid, resp))
    elif rtype == "group":
        _handle_group_request(event)
    else:
        log("[好友] 未处理的请求类型：%s" % rtype)


def poll_once():
    """捞一遍「可疑好友申请」并同意掉。

    有些账号的申请不会推 request 事件（只在客户端里躺着），所以再定时问一次，
    当兜底。接口拿到的是陌生人申请，flag 用返回项里的 uid。
    """
    if not _auto_ok():
        return
    resp = onebot_api("get_doubt_friends_add_request", count=20)
    items = ((resp or {}).get("data") or []) if isinstance(resp, dict) else []
    if not items:
        return
    for it in items:
        if not isinstance(it, dict):
            continue
        flag = str(it.get("uid") or it.get("uin") or "")
        if not flag:
            continue
        why = _blocked(flag)
        if why:
            log("[好友] 陌生申请 QQ%s 跳过（%s）" % (flag, why))
            continue
        r = onebot_api("set_doubt_friends_add_request", flag=flag, approve=True)
        who = str(it.get("nickname") or it.get("name") or "")
        if _resp_ok(r):
            log("[好友] 轮询同意 QQ%s 的申请（%s）" % (flag, who or "无昵称"))
            _notify_owner("漏网的好友申请：QQ%s（%s）——已经补同意了。"
                          % (flag, who or "无昵称"))
        else:
            log("[好友] 轮询同意 QQ%s 失败：%s" % (flag, r))


def request_loop():
    from 核心.框架.服务 import 继续运行, 等待
    while 继续运行():
        try:
            if not 等待(float(cfg_get("好友关系.申请轮询秒"))):
                break
            poll_once()
        except Exception as e:                        # noqa: BLE001
            log("[好友] 轮询出错: %s" % e)
            if not 等待(60):
                break


# ================================================================
# 能力自注册 —— 把好友申请的「对话能力」登记进框架能力表，对话流程按名取，
# 不再 import 本模块（彻底解耦，可插拔/拆仓）。运行时服务（request_loop）另行。
# ================================================================
def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("好友.handle_request", handle_request)
        注册能力("好友.is_friend_note", is_friend_note)
        注册能力("好友.answer_group_request", answer_group_request)
    except Exception:            # noqa: BLE001
        pass


_注册能力()


def _注册服务():
    try:
        from 核心.框架.服务 import 注册服务
        注册服务("好友.request", request_loop, 线程名="friend-requests")
    except Exception:            # noqa: BLE001
        pass


_注册服务()
