#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""归档分流测试（永久测试，勿删）——2026-12-15 任务75。

私聊进私档、群聊进群档，互不污染。踩过的坑（2026-12-13 真机）：
协议端把私聊错报成 message_type=group，照 message_type 分流会把私聊污染进群聊全档
（私聊被劈成两半、一半错投群档）。改用「真实群号 >0 才算群」的硬信号分流。

验证三件事：
  1. 归档kind() 判定：>0 → group，否则 private（不信 message_type）。
  2. 数据干净：私档全 private、群档全 group，两边无对方会话号、无 0/空残留。
  3. 12-13 私聊污染已搬回：那两条在私档、kind=private、chat=私聊号。

跑法：cd 机器/源码 && python3 核心/框架/测试归档分流.py
"""
import json
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(_here)))  # 让 核心.* 可导入

# 测真函数（不测复制品）——归档kind 是归档分流的单一真相
from core.framework.chat_archive import 归档kind  # noqa: E402

对话 = os.path.expanduser("~/Downloads/Bot/Machine/数据/人格/伊蕾娜/对话")
群档 = os.path.join(对话, "群聊全档.jsonl")
私档 = os.path.join(对话, "私聊全档.jsonl")

失败 = 0


def 断言(条件, 文案):
    global 失败
    if 条件:
        print("  ✓", 文案)
    else:
        失败 += 1
        print("  ✗", 文案)


def 读(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


print("[1] 归档kind() 判定")
断言(归档kind(922305427) == "group", "group_id=922305427 → group")
断言(归档kind(12345) == "group", "group_id=12345 → group")
断言(归档kind("922305427") == "group", "group_id='922305427'(字符串) → group")
断言(归档kind(0) == "private", "group_id=0 → private")
断言(归档kind(None) == "private", "group_id=None → private")
断言(归档kind("") == "private", "group_id='' → private")
断言(归档kind(-1) == "private", "group_id=-1 → private")

print("[2] 数据干净（无跨档污染）")
群 = 读(群档)
私 = 读(私档)
私号 = {str(d.get("chat") or "") for d in 私}
群号 = {str(d.get("chat") or "") for d in 群}
断言(all(d.get("kind") == "group" for d in 群), "群档全 group（%d 条）" % len(群))
断言(all(d.get("kind") == "private" for d in 私), "私档全 private（%d 条）" % len(私))
# 群档里不该出现私聊会话号（私档出现过的 chat）或 0/空——那是私聊被错投群档的痕迹
污染群 = [d for d in 群 if str(d.get("chat") or "") in 私号 or str(d.get("chat") or "") in ("0", "")]
断言(not 污染群, "群档无私聊号/0残留（%d 条污染）" % len(污染群))
for d in 污染群[:5]:
    print("      污染:", d.get("ts"), "chat=", d.get("chat"), repr(str(d.get("text"))[:20]))
污染私 = [d for d in 私 if str(d.get("chat") or "") in 群号]
断言(not 污染私, "私档无群号残留（%d 条污染）" % len(污染私))
for d in 污染私[:5]:
    print("      污染:", d.get("ts"), "chat=", d.get("chat"), repr(str(d.get("text"))[:20]))

print("[3] 12-13 私聊污染已搬回")
目标 = [d for d in 私 if str(d.get("ts")) in ("2026-12-13 22:04:05", "2026-12-13 22:04:49")]
断言(len(目标) == 2, "两条 12-13 私聊都在私档（找到 %d）" % len(目标))
断言(all(d.get("kind") == "private" for d in 目标), "两条都 kind=private")
断言(all(str(d.get("chat")) == "2135498758" for d in 目标), "两条都 chat=2135498758（私聊号）")

print()
if 失败:
    print("失败 %d 条" % 失败)
    sys.exit(1)
print("全部通过")
