#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试说说配图回执.py —— 发说说必须按服务端真实带图数回话（永久测试，不连网）。

2026-12-19 用户问「为什么发动态都不带图」：机器端画好图、把本地路径塞进 images，
连接端当时**根本不读 images**，图静默丢掉；而日志写的是 `"配图 %d 张" % len(pics)`
—— 拿本地画好的数当结果，图一张没发出去也报「配图 1 张」。

改法：`通道.消息通道.post_qzone_ex` 返回 {ok,tid,message,要求图,带上图}，
「带上图」只认协议端**回读详情数出来**的 `images_in_post`（-1=没核对到，0=图没带上），
网络梗库的日志按它写。本测试锁：

1. 带图成功 → 带上图 = 服务端给的张数；
2. 服务端回 0 张 → **不许重发**（否则空间里会出现两条一样的说说），如实报 0；
3. 图没传上去（协议端明确失败）→ 退回纯文字**一次**，带上图 0；
4. 没图 / 空内容 / PAUSE 门禁 → 各自行为，一次都不许多发；
5. `_配图话` 的几种说法（日志别再说假话）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试说说配图回执.py
（全绿打 PASS；断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

import channels.message_channel as 通道  # noqa: E402
import core.framework.runtime_state as 运行状态  # noqa: E402
import core.plugin.meme_bank.meme_bank as 梗库  # noqa: E402

断言数 = [0]
调用 = []
队列 = []


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 假接口(action, timeout=None, **params):
    调用.append(dict(params, action=action))
    if not 队列:
        return {"status": "failed", "message": "测试没排回包"}
    return 队列.pop(0)


通道.onebot_api = 假接口


def 跑(回包们, images=None, content="今天天气不错"):
    调用.clear()
    队列[:] = list(回包们)
    return 通道.post_qzone_ex(content, routine=True, images=images)


成功 = lambda tid, 带=1, 要=1, 详情=True: {
    "status": "ok", "retcode": 0, "message": "success",
    "data": ({"tid": tid, "images": 要, "images_in_post": 带} if 详情 else {"tid": tid})}


def 测_带图成功():
    果 = 跑([成功("T1", 带=1)], images=["/tmp/a.png"])
    是(果["ok"] and 果["tid"] == "T1", "带图成功要回 ok+tid，实际 %s" % 果)
    是(果["要求图"] == 1, "要求图 = 本地传了几张")
    是(果["带上图"] == 1, "带上图 要认协议端 images_in_post")
    是(len(调用) == 1, "成功就只调一次接口，实际 %d 次" % len(调用))
    是(调用[0]["images"] == ["/tmp/a.png"], "images 要原样传给协议端")
    是(调用[0]["ugc_right"] == 1, "说说权限照旧 ugc_right=1")


def 测_服务端没带图不许重发():
    果 = 跑([成功("T2", 带=0)], images=["/tmp/a.png"])
    是(果["ok"] and 果["tid"] == "T2", "文字发出去了就算 ok（别当整条失败）")
    是(果["带上图"] == 0, "服务端没收图 → 带上图必须是 0，不许按本地数报 1")
    是(len(调用) == 1, "图没带上**不许重发**（重发会在空间里多一条一样的说说）")


def 测_没核对到():
    果 = 跑([成功("T3", 详情=False)], images=["/tmp/a.png"])
    是(果["带上图"] == -1, "协议端没给 images_in_post → -1（没核对），不冒充成功")


def 测_图没传上去退回纯文字():
    失败 = {"status": "failed", "retcode": 1500,
            "message": "配图第 1 张没传上去：上传被拒：ret=-432"}
    果 = 跑([失败, 成功("T4", 详情=False)], images=["/tmp/a.png"])
    是(果["ok"] and 果["tid"] == "T4", "退回纯文字成功 → 整条算发出去")
    是(len(调用) == 2, "失败一次 + 纯文字一次，共 2 次，实际 %d" % len(调用))
    是(调用[1]["images"] == [], "第二次必须 images=[]（纯文字）")
    是(果["带上图"] == 0, "退回纯文字后图确实没带上 → 0（不是 -1）")
    是(果["要求图"] == 1, "要求图 仍记 1 张")


def 测_两次都失败():
    失败 = {"status": "failed", "retcode": 1500, "message": "接口没回话"}
    果 = 跑([失败, 失败], images=["/tmp/a.png"])
    是(not 果["ok"], "两次都失败 → 不算发出去")
    是(果["tid"] == "", "失败不许给 tid")
    是("接口没回话" in 果["message"], "失败原因要原样带出来")
    是(果["带上图"] == 0, "失败时带上图 0")


def 测_没图():
    果 = 跑([成功("T5", 详情=False)], images=[])
    是(果["ok"] and 果["要求图"] == 0, "没图也要正常发")
    是(果["带上图"] == 0, "没图时带上图 0")
    是(len(调用) == 1 and 调用[0]["images"] == [], "没图时只调一次、images=[]")


def 测_空内容不发():
    果 = 跑([成功("T6")], content="   ")
    是(not 果["ok"], "空内容不许发")
    是("内容不能为空" in 果["message"], "要说清是内容为空")
    是(len(调用) == 0, "空内容一次接口都不许调")


def 测_PAUSE门禁():
    旧 = 运行状态.paused
    运行状态.paused = lambda: True
    try:
        果 = 跑([成功("T7")])
    finally:
        运行状态.paused = 旧
    是(not 果["ok"], "PAUSE 在 → 不发")
    是("PAUSE" in 果["message"], "要说清是 PAUSE 拦的")
    是(len(调用) == 0, "PAUSE 时一次接口都不许调")


def 测_两图只带一张():
    果 = 跑([成功("T8", 带=1, 要=2)], images=["/tmp/a.png", "/tmp/b.png"])
    是(果["要求图"] == 2 and 果["带上图"] == 1, "两图只带上 1 张要如实报 1/2")
    是(len(调用) == 1, "这种情况也不重发")


def 测_配图话():
    是(梗库._配图话({}) == "", "没要求图就不写配图话")
    是(梗库._配图话({"要求图": 1, "带上图": 1}) == "，配图 1 张", "全带上照实说")
    是(梗库._配图话({"要求图": 1, "带上图": 0}) == "，图没带上", "一张没带上要说「没带上」")
    是("1/2" in 梗库._配图话({"要求图": 2, "带上图": 1}), "只带上一部分要写 1/2")
    是("没核对上" in 梗库._配图话({"要求图": 1, "带上图": -1}),
       "没核对到不许写成「配图 1 张」")


if __name__ == "__main__":
    测_带图成功()
    测_服务端没带图不许重发()
    测_没核对到()
    测_图没传上去退回纯文字()
    测_两次都失败()
    测_没图()
    测_空内容不发()
    测_PAUSE门禁()
    测_两图只带一张()
    测_配图话()
    print("PASS %d 断言" % 断言数[0])
