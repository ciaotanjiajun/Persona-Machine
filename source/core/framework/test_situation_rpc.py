#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试 situation() 跨进程返回值的编值安全（永久测试，不连网）。

2026-12-27 发现：情绪引擎宿主里 GLOBAL 是主进程的远程代理，
GLOBAL.get("pending") 的元素也是代理；situation() 若把代理列表直接塞进
返回值，编值或引用 会退化成「返回句柄」，调用方 situation().get("phase")
就成了对远程 dict.get 代理再取 .get，报：
  AttributeError: 'builtin_function_or_method' object has no attribute 'get'
进而拖垮 日常问候 / 规划 / 判断接否 / 预处理 多个阶段。

这里锁住：即便 GLOBAL["pending"] 非空、且元素是远程代理，situation() 的
返回值也必须整块可编值（$d），调用方拿到的是真 dict，.get("phase") 正常。

跑法：env 'QQBOT_人格=伊蕾娜' python3 core/framework/test_situation_rpc.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework.plugin_rpc import (  # noqa: E402
    代理, 对象表, 处理对象请求, 编值, 编值或引用, 编参, 解,
)

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


class 主连接:
    """主进程对象表：持有真实的 GLOBAL。"""

    def __init__(self, 表):
        self.表 = 表

    def 对象请求(self, kw):
        return 处理对象请求(self.表, "", self, kw)

    def 代理(self, h, p="", c=False):
        return 代理(self, h, p, c)

    def 编参(self, x):
        return 编参(x, self.表, "")


class 父连接:
    """插件宿主 → 主进程的连接：属性/调用都打回主进程。"""

    def __init__(self, 主):
        self.主 = 主

    def 对象请求(self, kw):
        r = self.主.对象请求(kw)
        if not r.get("ok"):
            raise RuntimeError(str(r.get("错")))
        return 解(r.get("值"), self)

    def 代理(self, h, p="", c=False):
        return 代理(self, h, p, c)

    def 编参(self, x):
        return 编参(x, 对象表(), "情绪引擎")


def 主测():
    import core.framework.extension_api as EA
    import core.plugin.life_scene.life_scene as LS
    import core.plugin.emotion_engine.emotion_engine as E

    # 让情绪引擎宿主里的「生活现场」映射到真实模块；把 today_blocks 钉成空表，
    # 避免 situation() → current_activity() → today_blocks() 真去问模型排日程、写作息卡
    # 或走在线宿主 RPC（这个测试必须纯离线、不碰运行中的服务数据）
    原模块 = EA.模块
    原today = LS.today_blocks
    EA.模块 = lambda 名: LS if 名 == "生活现场" else 原模块(名)
    LS.today_blocks = lambda: []
    try:
        主表, 情表 = 对象表(), 对象表()
        真实GLOBAL = {"pending": [{"kind": "jealous", "since": 1798380911.0,
                                   "payload": {"reason": "她准备睡了"}}]}
        主 = 主连接(主表)
        情 = 父连接(主)
        # 宿主进程里 GLOBAL 是主进程 dict 的远程代理
        GLOBAL代理 = 情.代理(主表.放(真实GLOBAL))
        原GLOBAL = E.GLOBAL
        E.GLOBAL = GLOBAL代理
        try:
            sit = E.situation()
        finally:
            E.GLOBAL = 原GLOBAL
    finally:
        EA.模块 = 原模块
        LS.today_blocks = 原today

    # 关键：situation() 返回值整块能编值，不能含远程代理
    enc = 编值(sit)
    是("$d" in enc, "situation() 返回值必须是值字典 $d，不能退化成句柄")
    是(enc["$d"]["pending"] == {"$l": []}, "pending 含远程代理时必须退化为纯值空列表")

    # 宿主回传 → 调用方解包 → 拿到真 dict，.get("phase") 是本地调用
    回 = 编值或引用(sit, 情表, "情绪引擎")
    是("$d" in 回, "宿主回传也必须是值字典，不返回句柄")
    调用方 = 父连接(主)
    sit_remote = 解(回, 调用方)
    是(type(sit_remote) is dict, "调用方拿到的是真 dict，不是远程代理")
    是(sit_remote.get("phase") in ("sleep", "busy", "free"), "phase 可直接本地读取")

    print("situation 跨进程返回值测试通过，%d 断言" % 断言数[0])


if __name__ == "__main__":
    主测()
