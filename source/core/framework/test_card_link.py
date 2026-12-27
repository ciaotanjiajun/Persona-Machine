#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试卡片链接.py —— 群近况里「不是人说的话」的链接与卡片要压成一句（永久测试，不连网）。

2026-12-19 07:38 实锤：她发闪传文件后自己收到一条卡片气泡，原文是
  「[ 对方通过QQ闪传发送文件给你，请打开链接查看：https://qfile.qq.com/q/… \\
    更新QQ立享免费极速下载，升级链接：https://im.qq.com/… （Linux、鸿蒙暂不支持）]」
这行字进了 群聊全档 → 群近况（每轮全量重发）→ 主提示词 16-20 万 token，
其中绝大部分是 **URL 本体**（每条 200-400 字），而且这段本身就是广告语，
模型还可能顺着「对方」的口气以为自己收到了别人发的东西。

改法：群近况出提示词前，带链接/图片地址的行压成「（发了张图 / 发了条链接：域名）」，
保留发言人和「发过东西」这件事，把 URL 与广告语丢掉。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试卡片链接.py（全绿打 PASS，断言失败退出码 1）。
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework.dialogue_flow import _压卡片行  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


闪传原文 = ("[ 对方通过QQ闪传发送文件给你，请打开链接查看：https://qfile.qq.com/q/cIb4JXGtmo \n"
            " 更新QQ立享免费极速下载，升级链接：https://im.qq.com/index/index.html?download=1 "
            "（Linux、鸿蒙暂不支持）]")


def 测_闪传卡片压一句():
    行 = "我：" + 闪传原文
    出 = _压卡片行(行)
    是("闪传" in 出 and "cIb4JXGtmo" in 出, "该认出这是闪传并留下口令: %r" % 出)
    是("https://" not in 出, "URL 本体不该进提示词: %r" % 出)
    是("更新QQ立享免费极速下载" not in 出, "广告语该丢掉: %r" % 出)
    是(len(出) < 60, "压完该很短: %d 字 %r" % (len(出), 出))
    是(出.startswith("我："), "发言人要保住: %r" % 出)


def 测_普通对话不动():
    for 行 in ("QQ123：今天吃啥", "我：就这样吧", "QQ1：哈哈哈哈哈"):
        是(_压卡片行(行) == 行, "普通对话原样保留: %r -> %r" % (行, _压卡片行(行)))


def 测_图片占位不动():
    是(_压卡片行("QQ1：[图片]") == "QQ1：[图片]", "[图片] 占位原样")
    是(_压卡片行("[图片]") == "[图片]", "没有发言人也要原样")


def 测_纯链接行():
    出 = _压卡片行("QQ7：看看这个 https://www.bilibili.com/video/BV1xx 好玩")
    是("https://" not in 出, "URL 该压掉: %r" % 出)
    是("bilibili.com" in 出, "域名该留: %r" % 出)
    是(len(出) < 40, "带链接的行整行压短（卡片那种长广告整句都不该进来）: %r" % 出)


def 测_长URL单行():
    长 = "QQ2：" + "https://multimedia.nt.qq.com.cn/download?appid=1407&fileid=" + "A" * 300
    出 = _压卡片行(长)
    是(len(出) < 60, "超长 URL 该整段压掉: %d 字" % len(出))
    是("multimedia.nt.qq.com.cn" in 出, "域名该留: %r" % 出)


if __name__ == "__main__":
    测_闪传卡片压一句()
    测_普通对话不动()
    测_图片占位不动()
    测_纯链接行()
    测_长URL单行()
    print("PASS —— 测试卡片链接 全绿，共 %d 断言" % 断言数[0])
