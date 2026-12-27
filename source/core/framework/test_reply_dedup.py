#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试回复去重.py —— 她的一条回复不许在档案/历史/群近况里记三遍（永久测试，不连网）。

2026-12-18 查「回复经常前言不搭后语」时发现：`send_text` 按气泡发出去，
`_archive_mine` 又整条记一次，端点开了 reportSelfMessage 还会把每个气泡再报一遍。
结果全档里一条回复有三条记录：

    她：[CQ:reply,seq=908597]哈？
    她：谁跟你说的你问谁去，我可没在你们那话题里掺和😂
    她：哈？ 谁跟你说的你问谁去，我可没在你们那话题里掺和😂

派生出的会话历史把它们并成一条 assistant，就成了「她一句话说了三遍」；
群近况（每轮都整块重发）里同样是三行复读。模型读着自己复读的上下文接话，
自然前言不搭后语。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试回复去重.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import runtime_state as S  # noqa: E402
from channels import message_channel as M  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_归一化():
    是(S._平文本("哈？ 谁跟你说的") == S._平文本("[CQ:reply,seq=1]哈?谁跟你说的"),
       "CQ 码/空格/全半角标点都不该影响比对")
    是(S._平文本("这我哪知道，你直接问胡萝卜牢猫去，我又没盯着那猫。")
       == S._平文本("这我哪知道 你直接问胡萝卜牢猫去 我又没盯着那猫"),
       "标点不同也应是同一句")
    是(S._平文本("") == "", "空串归空")
    是(S._平文本("哈？") != S._平文本("嗯？"), "不同的话不能当成一句")


def 测_发送侧认得出分片():
    原 = (M._我发过, M.我的号)
    原记 = None
    try:
        from core.framework import chat_archive as 聊天档案
        原记 = 聊天档案.record
        聊天档案.record = lambda *a, **k: None      # 别真写进生产档案
        M._我发过.clear()
        M.我的号 = lambda: "1508472365"
        M._archive_mine("group", "1047671116",
                        "哈？ 谁跟你说的你问谁去，我可没在你们那话题里掺和😂")
        是(M.自己发过的("group", "1047671116", "[CQ:reply,seq=908597]哈？"),
           "第一个气泡（带引用段）应认出已记过")
        是(M.自己发过的("group", "1047671116",
                        "谁跟你说的你问谁去，我可没在你们那话题里掺和😂"),
           "第二个气泡应认出已记过")
        是(M.自己发过的("group", "1047671116",
                        "哈？ 谁跟你说的你问谁去，我可没在你们那话题里掺和😂"),
           "整条本身当然算记过")
        是(not M.自己发过的("group", "1047671116", "这我哪知道"),
           "不在那条里的新话不能算记过")
        是(not M.自己发过的("group", "539706963", "哈？"),
           "换个去处就不算（按群/按号认）")
    finally:
        if 原记 is not None:
            from core.framework import chat_archive as 聊天档案
            聊天档案.record = 原记
        M._我发过.clear()
        M.我的号 = 原[1]


def 假档案(行):
    """把 聊天档案.all_items 换成假数据。行 = [(ts, me, text, uid)]"""
    from core.framework import chat_archive as 聊天档案
    原 = 聊天档案.all_items
    聊天档案.all_items = lambda kind="": [
        {"ts": t, "kind": "group", "chat": "1047671116", "uid": u or "2135498758",
         "who": "我" if me else "群友", "me": me, "text": x}
        for t, me, x, u in 行]
    return 原


def 测_群近况只留一份():
    行 = [
        (1000.0, True, "[CQ:reply,seq=1]哈？", ""),
        (1001.0, True, "谁跟你说的你问谁去，我可没在你们那话题里掺和😂", ""),
        (1002.0, True, "哈？ 谁跟你说的你问谁去，我可没在你们那话题里掺和😂", ""),
        (1003.0, False, "我去不早说", "2135498758"),
        (1004.0, True, "嗯", ""),
    ]
    原 = 假档案(行)
    try:
        S.load_group_recent()
    finally:
        from core.framework import chat_archive as 聊天档案
        聊天档案.all_items = 原
    近 = list(S.GROUP_RECENT.get("1047671116") or [])
    她说 = [x for x in 近 if str(x).startswith("我：")]
    是(len(她说) == 2, "同一条回复的三条记录要并成一条（+ 后面那句「嗯」），实际 %d 条：%r"
       % (len(她说), 她说))
    是("谁跟你说的你问谁去" in 她说[0], "留下的那条要是最长的整条：%r" % 她说[0])
    是(近[-1] == "我：嗯", "隔开的新话不能跟着被合并")


def 测_会话历史不重复():
    行 = [
        (1000.0, False, "谁跟你说的", "2135498758"),
        (1001.0, True, "[CQ:reply,seq=1]哈？", ""),
        (1002.0, True, "谁跟你说的你问谁去", ""),
        (1003.0, True, "哈？ 谁跟你说的你问谁去，我可没在你们那话题里掺和😂", ""),
    ]
    原 = 假档案(行)
    try:
        S.rebuild_sessions()
    finally:
        from core.framework import chat_archive as 聊天档案
        聊天档案.all_items = 原
    史 = S.SESSIONS.get("group:1047671116") or []
    她 = [m["content"] for m in 史 if m.get("role") == "assistant"]
    是(len(她) == 1, "一轮只该有一条她的回复，实际 %d 条：%r" % (len(她), 她))
    是(她[0].count("谁跟你说的你问谁去") == 1,
       "不许出现「同一句话说了三遍」：%r" % 她[0])


def main():
    测_归一化()
    测_发送侧认得出分片()
    测_群近况只留一份()
    测_会话历史不重复()
    print("测试回复去重 PASS %d" % 断言数[0])


if __name__ == "__main__":
    main()
