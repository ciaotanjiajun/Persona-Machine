#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试活动超时.py —— 「自己动手」类动作等宿主多久（永久测试，不连网）。

2026-12-18：日志里 17:55、19:55 各一次
`核心.框架.插件RPC.远程异常: 宿主超时: 等回复 30.0s 超时`，
都是 auto_loop 挑到 qzone（发说说）/ qzone_comment（刷动态顺手评论）。

根因：主进程 → 插件宿主的调用一律按 调用超时=30s 等。而 qzone_comment
一次要 LLM 写一句 + 连发两条评论（中间每条还 sleep 3-6s），单次就可能过 30s，
到点被判「宿主超时」→ 当成失败重排（日志里紧接着又是「这轮做…」）。

改法：只给「自己动手」这类动作放宽到 `框架.超时.活动调用`（默认 120s），
消息主链（读空气、取记忆、写库）仍然是 30s —— 那些卡住就得立刻报。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试活动超时.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from 核心.框架 import 插件加载器 as L  # noqa: E402
from 核心.框架.运行状态 import CFG  # noqa: E402

断言数 = [0]
原值 = (CFG.get("框架") or {}).get("超时", {}).get("活动调用")


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_活动动作放宽():
    是(L.调用时限("do_auto_qzone_comment") == 120.0, "刷动态评论要放宽到配置的 120s")
    是(L.调用时限("do_auto_qzone") == 120.0, "发说说要放宽")
    是(L.调用时限("do_auto_qzone_browse") == 120.0, "逛空间点赞要放宽")


def 测_消息主链不放宽():
    for 名 in ("read_air", "memory_prompt", "is_reply_to_me", "compose",
               "record", "", None, "do_something_else"):
        是(L.调用时限(名) == L.调用超时, "%r 不属于活动动作，应保持 %ss"
           % (名, L.调用超时))


def 测_配置缺失或为0时回落():
    try:
        CFG["框架"]["超时"]["活动调用"] = 0
        是(L.调用时限("do_auto_qzone_comment") == L.调用超时, "配 0 要回落 30s")
        CFG["框架"]["超时"]["活动调用"] = "abc"
        是(L.调用时限("do_auto_qzone_comment") == L.调用超时, "脏值要回落 30s")
        CFG["框架"]["超时"].pop("活动调用", None)
        是(L.调用时限("do_auto_qzone_comment") == L.调用超时, "缺项要回落 30s")
    finally:
        if 原值 is None:
            CFG["框架"]["超时"].pop("活动调用", None)
        else:
            CFG["框架"]["超时"]["活动调用"] = 原值


def 测_名单只收活动动作():
    是(len(L.活动动作) >= 6, "名单太短，漏了动作")
    是(all(名.startswith("do_auto") or 名 == "do_auto_greet" for 名 in L.活动动作),
       "名单里混进了不是「自己动手」的函数（主链绝不能放宽）")


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
