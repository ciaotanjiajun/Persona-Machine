#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试私聊uid.py —— QQ 私聊 1404（协议端 uid 表里没对方）自愈（永久测试，不连网）。

2026-12-18 03:27 桥接端运行目录重建 → 运行目录里协议端 sqlite 的 uid 表清空；
07:20–12:54 她给主人发早安/午安连续 68 行 1404「私聊发消息要先知道对方 uid
（先让 TA 发条消息）」，整个上午私聊一条都发不出去。协议端 `取好友列表` 回包带
uid 并逐条 `存uid`，所以机器端 `onebot_api` 遇私聊 1404 时拉一次好友列表补映射
再重发；`send_text` 重试后仍 1404 就停发后面的分片（别每片再打两行 1404）。
连接端 `_记消息` 同时把入站消息自带的 sender.uid 落 uid 表。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试私聊uid.py
"""

import os
import sys
import time

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from channels import message_channel as M  # noqa: E402
import channels.QQ  # noqa: E402,F401  # 登记 QQ 平台能力（启动时由 启动入口 统一 import）

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _装(http脚本, 平台="QQ"):
    """替换端点/HTTP/日志，返回 (调用记录, 日志记录, 还原函数)。"""
    调用 = []
    日志 = []
    原 = (M.端点当前, M.http_json, M.log, list(M._好友uid补时))
    M.端点当前 = lambda: {"url": "http://127.0.0.1:3000", "token": "t", "平台": 平台}
    M.log = lambda s: 日志.append(str(s))
    M._好友uid补时[0] = 0.0

    def 假http(url, payload=None, token=None, timeout=60):
        动作 = str(url).rsplit("/", 1)[-1]
        调用.append((动作, dict(payload or {})))
        return http脚本(动作, payload or {})

    M.http_json = 假http

    def 还原():
        M.端点当前, M.http_json, M.log = 原[0], 原[1], 原[2]
        M._好友uid补时[0] = 原[3][0]

    return 调用, 日志, 还原


def 测_1404拉好友补uid后重发成功():
    发次数 = [0]

    def 脚本(动作, 参数):
        if 动作 == "get_friend_list":
            return {"status": "ok", "retcode": 0,
                    "data": [{"user_id": 2135498758,
                              "uid": "u_JSwOwMdDr5FlveaA6-d3wA"}]}
        if 动作 == "send_private_msg":
            发次数[0] += 1
            if 发次数[0] == 1:
                return {"status": "failed", "retcode": 1404,
                        "message": "私聊发消息要先知道对方 uid（先让 TA 发条消息）",
                        "data": None}
            return {"status": "ok", "retcode": 0, "data": {"message_id": "123"}}
        return {"status": "failed", "retcode": 1400, "message": "意外动作"}

    调用, 日志, 还原 = _装(脚本)
    try:
        回 = M.onebot_api("send_private_msg", user_id="2135498758",
                          message=[{"type": "text", "data": {"text": "早安"}}])
        是(回 and 回.get("status") == "ok", "补完 uid 重发应成功")
        是([x[0] for x in 调用] == ["send_private_msg", "get_friend_list",
                                   "send_private_msg"],
           "调用顺序应是 发送(1404) → 拉好友列表 → 重发")
        是(调用[1][1] == {}, "get_friend_list 不带参数")
        是(any("已重拉协议端好友列表补映射" in x for x in 日志),
           "要留一条补 uid 日志")
    finally:
        还原()


def 测_冷却期内不重复拉好友():
    调用, 日志, 还原 = _装(lambda 动作, 参数: {
        "status": "failed", "retcode": 1404, "message": "缺 uid", "data": None})
    try:
        M._好友uid补时[0] = time.time()          # 刚拉过 → 冷却期内
        M.onebot_api("send_private_msg", user_id="2135498758", message="a")
        是([x[0] for x in 调用] == ["send_private_msg"],
           "冷却中（刚拉过）不该再拉好友列表")

        M._好友uid补时[0] = time.time() - 61.0   # 冷却过了
        M.onebot_api("send_private_msg", user_id="2135498758", message="a")
        是([x[0] for x in 调用] == ["send_private_msg", "send_private_msg",
                                   "get_friend_list"],
           "冷却过了应拉好友列表；但它失败，不该盲目重发")
        是(any("重拉好友列表失败" in x for x in 日志), "拉好友列表失败要记日志")
        是(M._好友uid补时[0] > time.time() - 5, "拉失败也记冷却时间，别每次重试都拉")
    finally:
        还原()


def 测_拉好友失败后只重发一次():
    发次数 = [0]

    def 脚本(动作, 参数):
        if 动作 == "get_friend_list":
            return {"status": "failed", "retcode": 1500, "message": "炸了", "data": None}
        发次数[0] += 1
        return {"status": "failed", "retcode": 1404, "message": "缺 uid", "data": None}

    调用, 日志, 还原 = _装(脚本)
    try:
        回 = M.onebot_api("send_private_msg", user_id="2135498758", message="x")
        是(回 and 回.get("retcode") == 1404, "重拉失败时保留原 1404 回包")
        是(发次数[0] == 1, "拉好友失败不该再发一遍")
        是([x[0] for x in 调用] == ["send_private_msg", "get_friend_list"],
           "只应发一次 + 拉一次")
    finally:
        还原()


def 测_只对QQ私聊触发():
    调用, 日志, 还原 = _装(lambda 动作, 参数: {
        "status": "failed", "retcode": 1404, "message": "缺 uid", "data": None},
        平台="抖音")
    try:
        M.onebot_api("send_private_msg", user_id="123", message="x")
        是([x[0] for x in 调用] == ["send_private_msg"],
           "非 QQ 端点的 1404 不该去拉 QQ 好友列表")
    finally:
        还原()

    调用, 日志, 还原 = _装(lambda 动作, 参数: {
        "status": "failed", "retcode": 1404, "message": "缺 uid", "data": None})
    try:
        M.onebot_api("send_group_msg", group_id="1047671116", message="x")
        是([x[0] for x in 调用] == ["send_group_msg"], "群消息不触发")
        M.onebot_api("send_private_msg", user_id="123", message="x")
        是([x[0] for x in 调用].count("get_friend_list") == 1,
           "群 1404 不占冷却，私聊 1404 仍该补一次")
    finally:
        还原()


def 测_其他错误码不触发():
    调用, 日志, 还原 = _装(lambda 动作, 参数: {
        "status": "failed", "retcode": 1500, "message": "发送失败", "data": None})
    try:
        M.onebot_api("send_private_msg", user_id="2135498758", message="x")
        是([x[0] for x in 调用] == ["send_private_msg"], "1500 不该拉好友列表")
    finally:
        还原()


def 测_发送分片遇1404停发():
    拆条 = [{"text": "第一句", "gap": 0.0}, {"text": "第二句", "gap": 0.0},
            {"text": "第三句", "gap": 0.0}]
    原拆 = None
    try:
        from core.framework import model_judge as 模型判断
        原拆 = 模型判断.拆条
        模型判断.拆条 = lambda text, cap=6.0: 拆条
        from core.framework import runtime_state as S
        原平台, 原输入 = M._平台现在, M.input_status
        原拆回调 = M._拆条回调
        M.设宿主回调(拆条=模型判断.拆条)
        M._平台现在 = lambda: "QQ"
        M.input_status = lambda *a, **k: None
        调用, 日志, 还原 = _装(lambda 动作, 参数: {
            "status": "failed", "retcode": 1404, "message": "缺 uid", "data": None})
        try:
            好 = M.send_text("private", "2135498758", "第一句第二句第三句", split=True)
            是(好 is False, "缺 uid 发送应返回 False")
            是([x[0] for x in 调用].count("send_private_msg") == 1,
               "第一片仍 1404 后应停发剩余两片（不该发 3 次）")
            是([x[0] for x in 调用] == ["send_private_msg", "get_friend_list"],
               "唯一一次发送先触发补拉好友列表，随后停发")
            是(any("剩余 2 片不发了" in x for x in 日志),
               "要记清停了几片")
        finally:
            还原()
            M._拆条回调 = 原拆回调
            M._平台现在, M.input_status = 原平台, 原输入
    finally:
        if 原拆 is not None:
            from core.framework import model_judge as 模型判断
            模型判断.拆条 = 原拆


if __name__ == "__main__":
    测_1404拉好友补uid后重发成功()
    测_冷却期内不重复拉好友()
    测_拉好友失败后只重发一次()
    测_只对QQ私聊触发()
    测_其他错误码不触发()
    测_发送分片遇1404停发()
    print("PASS —— 测试私聊uid 全绿，共 %d 断言" % 断言数[0])
