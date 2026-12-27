#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试结果码重发.py —— QQ 服务端 result=120 时去掉引用/@ 重发一次（永久测试，不连网）。

2026-12-19 三次实锤（12-18 18:53:21/23、12-19 07:38:39、08:57:46/49）：
群消息 `send_group_msg` 回 `retcode 1500 / result=120`，errMsg 是空的。
任务136 在测试群做了 7 组受控对比（引用带/不带 uid、跨群引用旧消息、
一次挂两段引用、at+引用）—— **全部发送成功**，说明 120 与引用段构造、
引用目标都无关，是服务端对该条的临时拒收。原文因此整条丢掉。

改法：
  1. 协议端把服务端业务码挂进失败回执 `data.result`（以前只有 message 里那句字），
     调用方按码补救，不靠字符串猜；
  2. `send_text` 首片遇 120 且这条带引用/@ → 去掉引用/@ 重发同一句（只对 120）；
  3. 「她刚在这个群说过话」改成发成功才记 —— 被拒的话不该算说过
     （08:57 两条全被拒，20 秒后模型仍被告知「刚说完一句」不许插话）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试结果码重发.py（全绿打 PASS，断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

import channels.message_channel as 通道  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


失败120 = {"status": "failed", "retcode": 1500,
           "message": "发送失败 result=120 ", "data": {"result": 120}}
失败110 = {"status": "failed", "retcode": 1500,
           "message": "发送失败 result=110 发送失败，你已被移出该群，请重新加群。",
           "data": {"result": 110}}
成功 = {"status": "ok", "retcode": 0, "message": "success",
        "data": {"message_id": "269260", "time": 1797645000}}


def 测_认结果码():
    """_是结果码：data.result 优先，老协议端只有文字也要认。"""
    是(通道._是结果码(失败120, 120), "data.result=120 要认成 120")
    是(not 通道._是结果码(失败120, 110), "120 不能认成 110")
    是(通道._是结果码(失败110, 110), "data.result=110 要认成 110")
    是(not 通道._是结果码(失败110, 120), "110 不能认成 120")
    是(通道._是结果码({"status": "failed", "retcode": 1500,
                      "message": "发送失败 result=120 ", "data": None}, 120),
       "没有 data.result 时按 message 里的码认（老协议端）")
    是(not 通道._是结果码({"status": "failed", "retcode": 1404,
                          "message": "私聊发消息要先知道对方 uid"}, 120),
       "1404 不算 120")
    是(not 通道._是结果码(成功, 120), "成功不算任何失败码")
    是(not 通道._是结果码(None, 120), "None 不算")
    是(not 通道._是结果码({"status": "failed", "data": {"result": "abc"}}, 120),
       "result 不是数字时不认，也不抛")


class 假通道:
    """替掉 onebot_api / 引用窗口 / 说话记账，把每片发了什么记下来。"""

    def __init__(self, 剧本):
        self.剧本 = list(剧本)      # 每次调用按顺序回一个；用光了就一直回最后一个
        self.调用 = []
        self.说过话 = []
        self.引用时间 = {}

    def onebot_api(self, action, **kw):
        self.调用.append((action, kw.get("group_id"), kw.get("user_id"), kw.get("message")))
        回 = self.剧本[min(len(self.调用) - 1, len(self.剧本) - 1)]
        return 回


def 跑(剧本, 段, kind="group", target="323652497"):
    假 = 假通道(剧本)
    old = (通道.onebot_api, 通道.note_group_spoke if hasattr(通道, "note_group_spoke") else None)
    通道.onebot_api = 假.onebot_api
    通道.GROUP_QUOTE_LAST.clear()
    try:
        from core.framework import runtime_state as 状态
        old_spoke = 状态.note_group_spoke
        状态.note_group_spoke = lambda gid: 假.说过话.append(gid)
        try:
            结果 = 通道.send_text(kind, target, 段, reply_to={"id": "1001677313",
                                                          "seq": "269248",
                                                          "uid": "u_EfZnj913nPI4AW9MNGJNEg"},
                                  split=False)
        finally:
            状态.note_group_spoke = old_spoke
    finally:
        通道.onebot_api = old[0]
    return 结果, 假


def 测_120去掉引用重发():
    段 = "这位……写得倒挺文艺"
    结果, 假 = 跑([失败120, 成功], 段)
    是(结果 is True, "120 后重发成功，send_text 要回 True")
    是(len(假.调用) == 2, "120 要触发一次重发，实际发了 %d 次" % len(假.调用))
    首段 = 假.调用[0][3]
    是(isinstance(首段, list) and 首段[0].get("type") == "reply", "第一次应带引用")
    重发段 = 假.调用[1][3]
    是(isinstance(重发段, list) and all(x.get("type") == "text" for x in 重发段),
       "重发必须是纯文字（去掉引用/@）")
    是(重发段[0]["data"]["text"] == 段, "重发的文字要与原句一致")
    是(假.说过话 == ["323652497"], "重发成功后要记「刚说过话」一次")
    是(通道.GROUP_QUOTE_LAST.get("323652497") is None,
       "120 后改纯文字发出，引用窗口不能留痕")


def 测_非120不重发():
    for 码, 回 in (("110", 失败110), ("1404", {"status": "failed", "retcode": 1404,
                                             "message": "私聊发消息要先知道对方 uid",
                                             "data": None})):
        结果, 假 = 跑([回], "一句普通的话")
        是(结果 is False, "result=%s 要如实回 False" % 码)
        是(len(假.调用) == 1, "result=%s 不许重发，实际发了 %d 次" % (码, len(假.调用)))
        是(假.说过话 == [], "result=%s 没发出去，不许记「刚说过话」" % 码)


def 测_纯文字120不重复发():
    """没挂引用/@ 的片遇 120：没有可去掉的东西，不许重复发同一句。"""
    假 = 假通道([失败120])
    old = 通道.onebot_api
    通道.onebot_api = 假.onebot_api
    通道.GROUP_QUOTE_LAST.clear()
    try:
        from core.framework import runtime_state as 状态
        old_spoke = 状态.note_group_spoke
        状态.note_group_spoke = lambda gid: 假.说过话.append(gid)
        try:
            # 引用窗口里刚记过 → 这片本来就不挂引用，是纯文字
            通道.GROUP_QUOTE_LAST["323652497"] = 通道.time.time()
            结果 = 通道.send_text("group", "323652497", "纯文字一句",
                                  reply_to={"id": "1", "seq": "2", "uid": "u_x"},
                                  split=False)
        finally:
            状态.note_group_spoke = old_spoke
    finally:
        通道.onebot_api = old
    是(结果 is False, "纯文字被拒要如实回 False")
    是(len(假.调用) == 1, "没有引用可去，不许重发，实际发了 %d 次" % len(假.调用))
    是(假.说过话 == [], "纯文字被拒也不许记「刚说过话」")


def 测_成功才记说话():
    结果, 假 = 跑([成功], "正常一句")
    是(结果 is True, "正常发送要回 True")
    是(假.说过话 == ["323652497"], "发成功要记「刚说过话」")
    是(bool(通道.GROUP_QUOTE_LAST.get("323652497")), "带引用的首次成功要记引用窗口")


if __name__ == "__main__":
    测_认结果码()
    测_120去掉引用重发()
    测_非120不重发()
    测_纯文字120不重复发()
    测_成功才记说话()
    print("PASS %d 断言" % 断言数[0])
