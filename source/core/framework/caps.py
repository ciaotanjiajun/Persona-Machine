# -*- coding: utf-8 -*-
"""平台能力登记表：平台适配登记自己的特征，业务层只按能力名查询、不认平台名。

平台差异只写在对应平台模块里（通道/QQ.py、通道/哔哩哔哩.py、通道/抖音.py），
公共框架/通道只通过本表协商能力；未登记的项给通用默认值。
"""

_默认 = {
    "发送超时下限": 0.0,     # 发送类动作的最短等待秒数（有的平台发一条要起浏览器）
    "好友列表补映射": False,  # 私聊 1404 时拉好友列表补 uid 映射
    "分条开关": None,        # 可调用对象；返回 False 时多段合并成一条发
    "发图片": True,          # 私聊能不能发图
    "发语音": True,          # 私聊能不能发语音
    "校验回执ID": False,     # 回执 message_id 为空/0 时记异常日志
    "语音转文字": False,     # 语音能否调协议端转文字
    "群消息准入": None,      # 回调 fn(event)->(event, 不接说明)；None 表示照常收
    "能收": "",              # 提示词里「这边能收什么」
    "不可提": "",            # 提示词里「别许诺什么」
}

_表 = {}
# 平台工具登记：平台模块把自己的工具定义、可用判定、落地函数一起登记进来，
# 公共框架（对话大脑）只按能力表汇总工具、按工具名分发，不认平台名、不写平台分支。
_工具表 = {}


def _规范名(名):
    """平台名归一到规范中文名（douyin→抖音、bilibili→哔哩哔哩、qq→QQ）。

    注册端（channels/douyin.py 用 "douyin"）与查询端（event["平台"]、"网络配置.yaml"
    的 平台 字段用的是「抖音」）用词不一致。以前不归一，导致抖音登记的
    「发送超时下限=90.0」「发图片=False」「能收/不可提」从来没被查到：
    onebot_api 按「抖音」查下限只拿到默认 0，实际仍用 30 秒超时，而抖音发一条要起
    无头浏览器十几到几十秒，于是频繁 timed out。统一归一后两端才能对上。
    """
    try:
        from core.framework.config_load import 认台
        return 认台(名)
    except Exception:                             # noqa: BLE001
        return str(名 or "")


def 注册工具(平台名, 工具清单, 可用, 落地, 日志标签=""):
    """平台模块登记自己的 agent 工具。

    工具清单：OpenAI function 定义列表；
    可用：无参回调，返回 True 时这批工具才交给模型（如端点连上才给）；
    落地：fn(name, args) -> 文本结果；
    日志标签：分发日志里显示的名字（可省略，默认平台名）。
    """
    _工具表[str(平台名)] = {
        "工具清单": list(工具清单 or []),
        "可用": 可用,
        "落地": 落地,
        "日志标签": str(日志标签 or 平台名),
    }


def 工具清单():
    """汇总此刻所有可用平台的工具定义（公共层只认能力，不认平台名）。"""
    出 = []
    for 条 in _工具表.values():
        try:
            if not 条["可用"]():
                continue
        except Exception:                              # noqa: BLE001
            continue
        出.extend(条["工具清单"])
    return 出


def 工具落地(工具名):
    """按工具名找落地回调。返回 (落地, 日志标签)，没登记返回 (None, "")。"""
    for 条 in _工具表.values():
        if any((t.get("function") or {}).get("name") == 工具名 for t in 条["工具清单"]):
            return 条["落地"], 条["日志标签"]
    return None, ""


def 注册(名, **能力):
    _表[_规范名(名)] = dict(能力)


def 取(名, 键, 默认=None):
    条 = _表.get(_规范名(名)) or {}
    if 键 in 条:
        return 条[键]
    if 键 in _默认:
        return _默认[键]
    return 默认


def 可用(名, 键, 默认=False):
    """能力此刻是否可用：值是回调就现问（如权限冷却中），否则按静态值算。"""
    值 = 取(名, 键, 默认)
    return bool(值() if callable(值) else 值)


def 有(名, 键):
    return 键 in (_表.get(_规范名(名)) or {}) or 键 in _默认


def 已登记(名):
    return _规范名(名) in _表


def 清单():
    return {k: dict(v) for k, v in _表.items()}
