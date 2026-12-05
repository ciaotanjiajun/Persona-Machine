"""抖音通道：她上抖音一律走「连接」那边的抖音协议端，不开客户端、不抓网页。

跟 `通道/哔哩哔哩.py` 是一个意思，只是换了一家：
  · 「连接/抖音/协议层」那边已经把登录态、私信轮询、发私信（无头浏览器点前端）、
    刷推荐流、抽帧、评论、点赞、分享卡片全做成了 OneBot 动作；
  · 这个模块只负责：找到那个端点、翻成人话、记账与克制、认人。

⚠ 这里几个动作是**公开**的（评论、点赞、分享卡片），真人看得见：
   全部走每日上限，只在她明确要做的时候才调，不在这里自作主张。

⚠ 分享卡片有个前提：抖音的分享面板**只列最近聊过的会话**。
   给一个从没聊过的人分享，面板里根本没有那一行 —— 所以先发一句话，再分享。
"""

import threading
import time
from contextlib import contextmanager

from 核心.框架.运行状态 import (cfg_get, 设当前号, 设平台, 端点表, log,
                           yaml_dump, yaml_load, _data_path)

状态路径 = _data_path("抖音状态.yaml")
锁 = threading.Lock()

# 每天最多做几次。评论、点赞、分享都是别人看得见的公开动作，宁可少不可多。
默认上限 = {"comment": 3, "like": 10, "share": 5, "frame": 30}


# ---------------------------------------------------------------- 找端点
_号缓存 = {"v": None, "ts": 0.0}


def 抖音号():
    """端点表里哪个号是抖音。认不出来返回空串（那就什么都别做）。

    判据只看端点自己报的 app_name（`qqhook-douyin`）：启动时 协议适配 已经把
    每个号探过一遍，这里读那份缓存；缓存里没有就当场问一次。
    """
    if _号缓存["v"] is not None and time.time() - float(_号缓存["ts"] or 0) < 60:
        return _号缓存["v"]
    表 = 端点表()
    if not 表:
        return ""
    名们 = {}
    try:
        from 通道.协议适配 import PROTO
        名们 = {str(k): str((v or {}).get("name") or "")
                for k, v in (PROTO.get("按端") or {}).items()}
    except Exception:                                  # noqa: BLE001
        pass

    def _是(名):
        return "douyin" in 名.lower() or "dyhook" in 名.lower()

    for 条 in 表:
        if _是(名们.get(条["uin"], "")):
            _号缓存.update(v=条["uin"], ts=time.time())
            return _号缓存["v"]
    from 通道.消息通道 import onebot_api
    for 条 in 表:
        旧 = 设当前号(条["uin"])
        try:
            回 = onebot_api("get_version_info", timeout=3) or {}
            名 = str(((回.get("data") or {}) or {}).get("app_name") or "")
        except Exception:                              # noqa: BLE001
            continue
        finally:
            设当前号(旧)
        if _是(名):
            _号缓存.update(v=条["uin"], ts=time.time())
            log("[抖音] 认出端点：%s（%s）" % (条["uin"], 名))
            return _号缓存["v"]
    _号缓存.update(v="", ts=time.time())
    return ""


def 可用():
    return bool(抖音号())


def _开(子=""):
    """这件本事开着没有：总闸 + 这一件自己的开关（配置 auto.douyin / auto.douyin.<子>）。"""
    try:
        if not bool(cfg_get("生活现场.auto.douyin.enable")):
            return False
        if 子 and not bool(cfg_get("生活现场.auto.douyin.%s.enable" % 子)):
            return False
    except Exception:                                  # noqa: BLE001
        return False
    return True


@contextmanager
def _以号(号):
    """临时把「这条线程替谁干活」切成抖音那个号，出来再换回去。"""
    旧 = 设当前号(号)
    旧平 = 设平台("抖音")
    try:
        yield
    finally:
        设平台(旧平)
        设当前号(旧)


def _调(动作, 超时=None, **参数):
    号 = 抖音号()
    if not 号:
        raise RuntimeError("没有抖音端点（网络配置.yaml 的 端点 里缺这个号）")
    from 通道.消息通道 import onebot_api
    with _以号(号):
        回 = onebot_api(动作, timeout=超时, **参数)
    # onebot_api 失败（没端点/网络断/超时）返回 None：以前 `or {}` 把它吞成空回包，
    # 状态空串不抛，副作用动作照样记账 return True——假成功就是这么来的
    if not isinstance(回, dict):
        raise RuntimeError("抖音动作 %s 没成：接口没回话（%s）" % (动作, 回))
    状态 = str(回.get("status") or "")
    if 状态 and 状态 != "ok":
        raise RuntimeError("抖音动作 %s 没成：%s"
                           % (动作, 回.get("message") or 回.get("wording") or 回.get("retcode")))
    return 回.get("data")


# ---------------------------------------------------------------- 记账
def _状态():
    文 = yaml_load(状态路径, {}) or {}
    文.setdefault("今日", {})
    文.setdefault("日期", "")
    日 = time.strftime("%Y-%m-%d")
    if 文.get("日期") != 日:
        文["日期"] = 日
        文["今日"] = {}
    return 文


def _存(文):
    try:
        yaml_dump(状态路径, 文)
    except Exception as e:                            # noqa: BLE001
        log("[抖音] 状态写盘失败：%s" % e)


def 上限(类):
    限 = dict(默认上限)
    try:
        配 = cfg_get("生活现场.auto.douyin.上限") or {}
    except Exception:                                  # noqa: BLE001
        配 = {}
    if isinstance(配, dict):
        for k, v in 配.items():
            try:
                if k in 限:
                    限[k] = int(v)
            except (TypeError, ValueError):
                pass
    return int(限.get(类) or 0)


def 还剩(类):
    return max(0, 上限(类) - int((_状态().get("今日") or {}).get(类) or 0))


def _记一笔(类, 说明=""):
    with 锁:
        文 = _状态()
        今日 = 文.setdefault("今日", {})
        今日[类] = int(今日.get(类) or 0) + 1
        记 = 文.setdefault("记录", [])
        记.append({"时间": time.strftime("%Y-%m-%d %H:%M"), "类": 类, "说明": str(说明)[:80]})
        文["记录"] = 记[-200:]
        _存(文)


# ---------------------------------------------------------------- 只读：刷 / 看懂
def 刷(条数=1):
    """推荐流里现在在放的那条，再往下翻 条数-1 条。

    返回 [{作品id, 作者, 文案, 时长, 评论数}]。抖音的推荐流是**一条一条往下播**，
    所以「刷」在这里就是真的翻过去，翻到哪算哪 —— 不假装能搜索。
    """
    条数 = max(1, min(5, int(条数 or 1)))
    现在 = _调("douyin_watch", 超时=120) or {}
    出 = [现在] if 现在.get("作品id") else []
    if 条数 > 1:
        try:
            答 = _调("douyin_watch_next", count=条数 - 1, 超时=120) or {}
            出 += list(答.get("看到的") or [])
        except Exception as e:                         # noqa: BLE001
            log("[抖音] 往下翻没成：%s" % e)
    # 同一条可能出现两回（翻之前那条会再报一次），按作品 id 去重
    见 = set()
    去重 = []
    for 条 in 出:
        k = str((条 or {}).get("作品id") or "")
        if k and k not in 见:
            见.add(k)
            去重.append(条)
    return 去重


def 说明(条):
    """一条作品 → 一句人话（给提示词用）。"""
    if not isinstance(条, dict) or not 条.get("作品id"):
        return ""
    句 = ["【抖音】%s" % (" ".join(str(条.get("文案") or "").split())[:120] or "（没文案）")]
    if 条.get("作者"):
        句.append("作者 %s" % 条["作者"])
    try:
        秒 = int(float(条.get("时长") or 0))
    except (TypeError, ValueError):
        秒 = 0
    if 秒:
        句.append("时长 %d 秒" % 秒)
    if 条.get("评论数"):
        句.append("评论 %s 条" % 条["评论数"])
    return "，".join(句)


def _评论文本(条):
    """评论可能是纯文字，也可能是 {文字, 用户, 赞}：两种都认，认不出给空串。"""
    if isinstance(条, str):
        return " ".join(条.split())
    if isinstance(条, dict):
        return " ".join(str(条.get("文字") or 条.get("text") or 条.get("content") or "").split())
    return ""


def 评论们(作品, 条数=20):
    """一条作品下的评论（"大家在说什么"）。返回一串纯文字。"""
    if not str(作品 or "").strip():
        return []
    答 = _调("douyin_comments", video_id=str(作品), count=int(条数), 超时=120) or {}
    出 = [_评论文本(x) for x in (答.get("评论们") or [])]
    return [x for x in 出 if x]


def 看懂(作品="", 张=4, 看评论=True):
    """**看懂一条视频**：抽几帧真画面 → 交给看图模型逐帧描述 → 拼成一段话。

    抖音没有字幕接口，所以「看懂」只能靠画面：抽帧是协议端做的（modal 页 seek 到
    8%~92% 均匀取点再截图），描述是这边的看图模型做的。
    返回 {作品id, 作者, 文案, 时长, 帧们, 描述们, 说明}。
    """
    作品 = str(作品 or "").strip()
    if not 作品:
        现在 = _调("douyin_watch", 超时=120) or {}
        作品 = str(现在.get("作品id") or "")
    if not 作品:
        raise RuntimeError("不知道要看哪条作品（推荐流也没报出 id）")
    if not _开("frames"):
        raise RuntimeError("看懂视频这件本事关着（auto.douyin.frames.enable）")
    答 = _调("douyin_frames", video_id=作品, count=max(2, min(8, int(张 or 4))),
             质量=70, dir="/tmp", 超时=180) or {}
    帧们 = list(答.get("帧们") or [])
    描述们 = []
    for 帧 in 帧们[:6]:
        路 = str((帧 or {}).get("路") or "")
        if not 路:
            continue
        try:
            from 核心.框架.媒体处理 import describe_image as _认图
            句 = _认图(路)
        except Exception as e:                         # noqa: BLE001
            log("[抖音] 这一帧没认成：%s" % e)
            句 = ""
        if 句:
            秒 = 帧.get("秒")
            描述们.append(("第 %s 秒：%s" % (秒, 句)) if 秒 is not None else 句)
    出 = {"作品id": 作品, "作者": 答.get("作者") or "",
           "文案": 答.get("文案") or "", "时长": 答.get("时长") or 0,
           "帧们": 帧们, "描述们": 描述们}
    if 看评论 and _开("watch"):
        try:
            出["热评"] = [x for x in 评论们(作品, 条数=15) if x][:8]
        except Exception as e:                         # noqa: BLE001
            log("[抖音] 评论没读到：%s" % e)
    _记一笔("frame", 作品)
    return 出


def 看懂的说明(答):
    """看懂() 的结果 → 一段人话（给提示词用）。"""
    if not isinstance(答, dict) or not 答.get("作品id"):
        return ""
    句 = ["【抖音视频】%s" % (" ".join(str(答.get("文案") or "").split())[:120] or "（没文案）")]
    if 答.get("作者"):
        句.append("作者 %s" % 答["作者"])
    try:
        秒 = int(float(答.get("时长") or 0))
    except (TypeError, ValueError):
        秒 = 0
    if 秒:
        句.append("时长 %d 秒" % 秒)
    文 = "，".join(句)
    描述 = [x for x in (答.get("描述们") or []) if x]
    if 描述:
        文 += "。画面：" + " ／ ".join(描述[:5])
    else:
        文 += "。画面没认出来（抽帧没成或看图没答上来）"
    热 = [x for x in (答.get("热评") or []) if x]
    if 热:
        文 += "。评论里在说：" + " ｜ ".join(热[:6])
    return 文


# ---------------------------------------------------------------- 有副作用的：分享 / 评论 / 赞
def 分享(到, 作品, 话=""):
    """把一条作品**当卡片**分享到抖音私信（走抖音自己的分享面板）。

    `到` 可以是 sec_uid，也可以是唯一昵称（面板里那一行的名字）。
    面板只列最近聊过的会话：陌生人要先发一句话，不然找不到那一行。
    """
    到 = str(到 or "").strip()
    作品 = str(作品 or "").strip()
    if not 到 or not 作品:
        return {}
    if not _开("share"):
        log("[抖音] 分享没开（auto.douyin.share.enable）")
        return {}
    if 还剩("share") <= 0:
        log("[抖音] 今天分享的额度用完了（%d 次）" % 上限("share"))
        return {}
    出 = _调("douyin_share_video", video_id=作品, to=到, 超时=180) or {}
    话 = str(话 or "").strip()
    if 话:
        try:
            私信(到, 话)
        except Exception as e:                         # noqa: BLE001
            log("[抖音] 分享完那句话没发出去：%s" % e)
    _记一笔("share", "%s → %s" % (作品, 到))
    log("[抖音] 分享卡片 → %s（%s）" % (到, 作品))
    return 出


def 私信(到, 文字):
    """发一条抖音私信（跟她在私信里回话走同一条路：无头浏览器点前端 + 回读）。"""
    文字 = str(文字 or "").strip()
    if not 文字 or not str(到 or "").strip():
        return False
    from 通道.消息通道 import onebot_api
    with _以号(抖音号()):
        回 = onebot_api("send_private_msg", user_id=str(到),
                        message=[{"type": "text", "data": {"text": 文字}}])
    # 失败回包也是非空 dict，以前 return bool(回) 恒真——发送失败被当成功上报
    if not isinstance(回, dict):
        return False
    状态 = str(回.get("status") or "")
    return (not 状态) or 状态 == "ok"


def 评论(作品, 文字):
    """在作品下写一条评论。**别人看得见**，所以有每日上限，空话不发。"""
    文 = " ".join(str(文字 or "").split())
    if not 文:
        return False
    if not _开("comment"):
        log("[抖音] 评论没开（auto.douyin.comment.enable）")
        return False
    if 还剩("comment") <= 0:
        log("[抖音] 今天的评论配额用完了（%d 条）" % 上限("comment"))
        return False
    答 = _调("douyin_comment", video_id=str(作品 or ""), text=文[:120], 超时=180) or {}
    _记一笔("comment", "%s：%s" % (作品, 文[:40]))
    return 答


def 点赞(作品):
    if not _开("watch"):
        return False
    if 还剩("like") <= 0:
        return False
    答 = _调("douyin_like", video_id=str(作品 or ""), 超时=120) or {}
    _记一笔("like", 作品)
    return 答


def 收藏(作品):
    if not _开("watch"):
        return False
    return _调("douyin_favorite", video_id=str(作品 or ""), 超时=120) or {}


def 关注(作品="", 用户=""):
    if not _开("watch"):
        return {}
    return _调("douyin_follow", video_id=str(作品 or ""), 用户=str(用户 or ""),
               超时=120) or {}


_主缓存 = {"v": "", "ts": 0.0}


def 主人抖音号():
    """老主顾名单里哪一个是他在抖音的号。

    抖音 uid 是长数字串（7607058137280283697 这种），跟 QQ 号一眼能分开，
    所以认人只认一条：owners 里那个**在抖音会话里见过的 uid**。
    认不出来返回空串：宁可这条不发，也别把卡片甩到陌生人身上。
    """
    if _主缓存["v"] and time.time() - float(_主缓存["ts"] or 0) < 600:
        return _主缓存["v"]
    try:
        from 核心.框架.配置加载 import 名单条目
        # owners 是「号@平台」（2026-12-01 起）：只认抖音那条（或没标平台的），
        # 拿整串跟会话里的裸 uid 比，永远撞不上（跟 主人B站号 同一个断法）。
        名单 = {号 for 号, 台 in 名单条目(cfg_get("owners"))
                if 号 and (not 台 or 台 == "抖音")}
    except Exception:                                  # noqa: BLE001
        名单 = set()
    出 = ""
    if 名单:
        try:
            for 人 in (_调("get_friend_list", 超时=60) or []):
                uid = str((人 or {}).get("user_id") or "").strip()
                if uid and uid in 名单:
                    出 = uid
                    break
        except Exception as e:                         # noqa: BLE001
            log("[抖音] 会话列表读不到：%s" % e)
    if 出:
        _主缓存.update(v=出, ts=time.time())
    return 出


def 今日摘要():
    """一行「今天在抖音做了什么」，给提示词/心境用。"""
    今日 = (_状态().get("今日") or {})
    if not 今日:
        return ""
    名 = {"comment": "评论", "like": "赞", "share": "分享", "frame": "看懂"}
    段 = ["%s %d" % (名.get(k, k), v) for k, v in 今日.items() if int(v or 0)]
    return "今天在抖音：" + "、".join(段) if 段 else ""
