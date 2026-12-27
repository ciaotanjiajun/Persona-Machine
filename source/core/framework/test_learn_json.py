#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试学习JSON.py —— 记忆学习「总结」的 JSON 容错（永久测试，不连网）。

2026-12-18 夜里反复出现 `[学习] 总结的 JSON 解析失败`（12-18 共 5 次：12:45 /
15:20 / 16:53 / 20:33 / 22:37）。最新一次原文 /tmp/learn_raw.txt 的根因不是截断，是
模型在中文句子里直接写 ASCII 双引号：

    "得吃=发生性关系的网络黑话（如"睡觉叫得吃"）"

标准 json 在这里报 Expecting ',' delimiter，整轮 confirm/revise/merge/knowledge
全丢。另有回合在 JSON 后面追加「> **meta note**…」——原来的 `{.*}` 贪心匹配把
说明也圈进来也会挂。修法：`记忆学习._解析总结JSON` 先按第一个 `{` 起
`raw_decode`，失败只修「未转义引号 / 尾逗号 / 后附说明」三类格式噪声，不改字段语义；
总结的 max_tokens 也从 2000 提到 4000（1530 字那次仍可能被截断）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试学习JSON.py
"""

import json
import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.plugin.memory_learning import memory_learning as M  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_真实失败原样能解():
    raw = (
        '{"confirm": [2], "revise": [{"idx": 31, "text": "别人复读/发一大段魔怔中二台词时，'
        '挑一个显著槽点轻吐槽顶回去或干脆刷过去", "why": "没人跟我对话，认真接梗多余", '
        '"纠正": false}], "merge": [], "drop": [], "add": [], '
        '"knowledge": ["大雷=胸部的网络戏谑说法（黑称）", '
        '"得吃=发生性关系的网络黑话（如"睡觉叫得吃"）", '
        '"⭕️到=被某人圈到/点到的网络说法"]}\n\n'
        '> **meta note**：本轮样本本身没有「他纠正她的」内容，所有 `纠正` 字段均为 false。'
    )
    d = M._解析总结JSON(raw)
    是(isinstance(d, dict), "真实失败样（内嵌 ASCII 引号 + meta note）应能解析")
    是(d.get("confirm") == [2], "confirm 字段应原样保留")
    是(d["revise"][0]["idx"] == 31, "revise 的编号应原样保留")
    是(d["knowledge"][1] == '得吃=发生性关系的网络黑话（如"睡觉叫得吃"）',
       "中文里的引号要作为正文保留下来（不是截断）")
    json.dumps(d, ensure_ascii=False)        # 结果必须能再序列化回 JSON


def 测_正常JSON不受影响():
    raw = '{"confirm": [1, 3], "add": [{"text": "ok", "纠正": true}], "knowledge": ["词=意思"]}'
    d = M._解析总结JSON(raw)
    是(d == json.loads(raw), "合法 JSON 必须原样返回，不能改内容")


def 测_代码块和尾随文字():
    raw = '```json\n{"confirm": [1], "knowledge": ["a=b"]}\n```\n以上。'
    d = M._解析总结JSON(raw)
    是(d == {"confirm": [1], "knowledge": ["a=b"]}, "代码块围栏/后附说明不该挡解析")


def 测_尾逗号能修():
    raw = '{"confirm": [1, 2,], "revise": [{"idx": 3, "text": "x", "为什么": "y",},],}'
    d = M._解析总结JSON(raw)
    是(d == {"confirm": [1, 2], "revise": [{"idx": 3, "text": "x", "为什么": "y"}]},
       "对象/数组末尾多一个逗号应能修掉")


def 测_字符串里的逗号括号保持原样():
    raw = '{"text": "他说"好",然后走了", "ok": true}'
    d = M._解析总结JSON(raw)
    是(d == {"text": '他说"好",然后走了', "ok": True},
       "内嵌引号后面跟中文逗号时，那个引号是正文不是 JSON 分隔")
    raw2 = '{"text": "保留 x,} 这种正文", "ok": true}'
    是(M._解析总结JSON(raw2) == {"text": "保留 x,} 这种正文", "ok": True},
       "字符串里的 ,} 不能被尾逗号修复误删")


def 测_截断或乱码返回None():
    是(M._解析总结JSON('{"confirm": [1], "revise": [{"idx": 2, "text": "abc') is None,
       "半截 JSON 修不了就回 None（调用方会存原文并记日志）")
    是(M._解析总结JSON("confirm: [1, 2, 3]") is None, "根本没有 JSON 对象回 None")
    是(M._解析总结JSON("") is None and M._解析总结JSON(None) is None, "空输入回 None")
    是(M._解析总结JSON('[1, 2, 3]') is None, "数组不是总结要的对象结构，回 None")


def 测_空回包记为模型没回而不是格式错():
    # 12-20 22:45 后折光持续 502：llm_quick 返回空串，summarize 把 161 条空回包
    # 全记成「[学习] 总结输出不是 JSON: 」（冒号后空白），误导排查解析层。
    import core.framework.brain as 脑
    原 = (M.enabled, M._load_all, M._load_state, M._interval_seconds,
          M.load_samples, M._entries, M.log, 脑.llm_quick)
    记 = []
    M.enabled = lambda: True
    M._load_all = lambda: {}
    M._load_state = lambda: {}
    M._interval_seconds = lambda: 0
    M.load_samples = lambda limit=None: [{"kind": "chat", "text": "在吗"}]
    M._entries = lambda doc: []
    M.log = lambda s: 记.append(s)
    脑.llm_quick = lambda prompt, max_tokens=None, temperature=None, **kw: ""
    try:
        条 = M.summarize(force=True)
    finally:
        (M.enabled, M._load_all, M._load_state, M._interval_seconds,
         M.load_samples, M._entries, M.log, 脑.llm_quick) = 原
    是(条 == 0, "模型空回包 summarize 返回 0")
    是(any("模型没回" in s for s in 记), "空回包要记「模型没回」：%r" % (记,))
    是(not any("不是 JSON" in s for s in 记), "空回包不该记成「总结输出不是 JSON」：%r" % (记,))

    # 真·非空乱答仍记原文（解析层的锅要留证据）
    原 = (M.enabled, M._load_all, M._load_state, M._interval_seconds,
          M.load_samples, M._entries, M.log, 脑.llm_quick)
    记2 = []
    M.enabled = lambda: True
    M._load_all = lambda: {}
    M._load_state = lambda: {}
    M._interval_seconds = lambda: 0
    M.load_samples = lambda limit=None: [{"kind": "chat", "text": "在吗"}]
    M._entries = lambda doc: []
    M.log = lambda s: 记2.append(s)
    脑.llm_quick = lambda prompt, max_tokens=None, temperature=None, **kw: "好的，我学到了"
    try:
        M.summarize(force=True)
    finally:
        (M.enabled, M._load_all, M._load_state, M._interval_seconds,
         M.load_samples, M._entries, M.log, 脑.llm_quick) = 原
    是(any("总结输出不是 JSON" in s and "好的" in s for s in 记2),
       "非空乱答仍要记原文：%r" % (记2,))


def 测_多余闭合括号能修():
    # 2026-12-23 19:10 真实失败样：knowledge 数组最后一项后面模型多写了一个 `}`
    #（正常应是 `...「铃铛」"]}`，实际 `...「铃铛」"}]}`）。
    raw = ('{"confirm": [1, 3], "revise": [{"idx": 14, "text": "abc", "纠正": false}], '
           '"merge": [], "drop": [], "add": [], '
           '"knowledge": ["甲=一", "乙=二"}]}')
    d = M._解析总结JSON(raw)
    是(isinstance(d, dict), "数组里多写一个 `}` 应能修掉并解析")
    是(d["knowledge"] == ["甲=一", "乙=二"], "knowledge 内容要原样保留")
    是(d["revise"][0]["idx"] == 14, "revise 的编号要原样保留")
    是(M._解析总结JSON('{"a": [1, 2]]}') == {"a": [1, 2]}, "对象里多写 `]` 也能修")
    是(M._解析总结JSON('{"a": 1}}') == {"a": 1}, "根对象后面多写 `}` 也能修")
    是(M._解析总结JSON('{"text": "x } ] 正文"}') == {"text": "x } ] 正文"},
       "字符串里的括号不能被误删")


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
