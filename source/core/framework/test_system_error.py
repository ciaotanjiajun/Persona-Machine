#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试系统报错.py —— 「这句不是她的话」判别（永久测试，不连网）。

2026-12-16 17:40 群 1047671116 里她回了一条
  The request was rejected because it was considered high risk
中转站的风控原文被当正文发了出去（他还问「你是谁」）。
`对话大脑.是系统报错` 负责认出这类文本：生成处当成「没答上来」重生成，
发送出口再挡一次（`消息通道.send_text`）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试系统报错.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework.brain import 是系统报错  # noqa: E402

断言数 = [0]

该挡 = [
    "The request was rejected because it was considered high risk",
    "（模型接口报错 500，看 bot.log）",
    "（还没配置模型接口的 Key：填在 密钥配置.yaml 的 brain_key）",
    "（模型接口账户余额不足）",
    "（网络异常，暂时没问到模型接口，稍后再试）",
    "Your request violates our content policy.",
    "I'm sorry, but I can't help with that request.",
    # 2026-12-18 09:29 真发进群的那条中文拒答
    "抱歉，系统检测到您当前输入的信息存在敏感内容，我无法响应您的请求，请检查后重新输入。",
    "系统检测到您当前输入的信息存在违规内容",
    "我无法响应您的请求，请检查后重新输入",
]

不该挡 = [
    "哈？你哪只眼睛看出来我是AI了😤",
    "这种 high risk 的委托我才不接呢",
    "## CONTENT POLICY 那段是群友在贴规矩",
    "",
    "这是个常见成语，不用查～",
    "群友说「谁跟你说的」我就问了句谁啊",
    "你说系统检测这功能啥时候上线的？",
]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_该挡的都挡住():
    for t in 该挡:
        是(是系统报错(t), "该挡没挡：%s" % t)


def 测_正常话不误伤():
    for t in 不该挡:
        是(not 是系统报错(t), "误伤了：%s" % t)


def 测_长文本不当拒答():
    long_text = "The request was rejected because it was considered high risk " \
                + "这行是群友复读的截图文字" * 40
    是(len(long_text) > 300, "样例该够长")
    是(not 是系统报错(long_text), "长文本不该当拒答（避免把复读的话吞了）")


if __name__ == "__main__":
    测_该挡的都挡住()
    测_正常话不误伤()
    测_长文本不当拒答()
    print("PASS —— 测试系统报错 全绿，共 %d 断言" % 断言数[0])
