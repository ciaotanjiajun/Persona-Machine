#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试插件宿主里 GLOBAL 列表字段的读写安全（永久测试，不连网）。

2026-12-27 发现：插件宿主进程里 core.framework.runtime_state 是代理模块，
GLOBAL 是主进程 dict 的远程代理。直接 GLOBAL.get("待回复") / "said_recent"
拿到的是代理列表，元素也是代理：
  - life_scene._pending() 里 isinstance(rows, list) 为假 → 每次重建本地空表
    写回宿主，主进程的待补回队列根本没更新，pending_all() 永远读不到；
  - emotion_engine._said_recent() 里 str(x) 把代理元素变成代理字符串，
    _remember_said() 再写回主进程，污染去重表。

这里锁住：读写都走主进程提供的纯值快照接口（待回复快照/存待回复、
说过快照/存说过），即便宿主里的 GLOBAL 是远程代理，主进程那份也确实更新，
且过线回来的是纯值，不含代理。

跑法：env 'QQBOT_人格=伊蕾娜' python3 core/framework/test_global_proxy.py
"""

import os
import sys
import types

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework.plugin_rpc import (  # noqa: E402
    代理, 对象表, 处理对象请求, 编值, 编参, 解,
)

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


class 主连接:
    def __init__(self, 表):
        self.表 = 表

    def 对象请求(self, kw):
        return 处理对象请求(self.表, "", self, kw)

    def 代理(self, h, p="", c=False):
        return 代理(self, h, p, c)

    def 编参(self, x):
        return 编参(x, self.表, "")


def 过线(x, 连接):
    """模拟主进程函数返回值过线：编成纯值再解包。"""
    return 解(编值(x), 连接)


def 主测():
    import core.plugin.life_scene.life_scene as LS
    import core.plugin.emotion_engine.emotion_engine as E

    主表 = 对象表()
    主 = 主连接(主表)
    主GLOBAL = {
        "待回复": [{"gid": "123", "text": "昨晚那句", "ts": 1798380000.0}],
        "said_recent": ["昨晚我说过的一句"],
    }
    GLOBAL代理 = 主.代理(主表.放(主GLOBAL))

    # 宿主里的 runtime_state 垫片：GLOBAL 是代理，纯值接口打回主进程执行
    垫片 = types.ModuleType("core.framework.runtime_state")
    垫片.GLOBAL = GLOBAL代理

    def 待回复快照():
        rows = 主GLOBAL.get("待回复")
        return 过线([dict(r) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else [], 主)

    def 存待回复(rows):
        主GLOBAL["待回复"] = [dict(r) for r in (rows or []) if isinstance(r, dict)][-40:]
        return 过线(list(主GLOBAL["待回复"]), 主)

    def 说过快照():
        rows = 主GLOBAL.get("said_recent")
        return 过线([str(x) for x in rows] if isinstance(rows, list) else [], 主)

    def 存说过(lines):
        主GLOBAL["said_recent"] = [str(x) for x in (lines or []) if str(x).strip()][-200:]
        return 过线(list(主GLOBAL["said_recent"]), 主)

    垫片.待回复快照 = 待回复快照
    垫片.存待回复 = 存待回复
    垫片.说过快照 = 说过快照
    垫片.存说过 = 存说过

    原模块 = sys.modules.get("core.framework.runtime_state")
    sys.modules["core.framework.runtime_state"] = 垫片
    原E全局 = E.GLOBAL
    E.GLOBAL = GLOBAL代理
    try:
        # 1) 待回复：宿主追加一条，主进程那份必须真的多条、且读到的是纯值
        是(LS.pending_all() == [{"gid": "123", "text": "昨晚那句", "ts": 1798380000.0}],
           "pending_all 应读到主进程已有的那条")
        是(LS.pending_add("456", "他", "今早新的一句", why="忙着"), "pending_add 应成功")
        是(len(主GLOBAL["待回复"]) == 2, "pending_add 必须写回主进程那份")
        rows = LS.pending_all()
        是(all(type(r) is dict for r in rows), "pending_all 返回纯值 dict 列表，不含代理")
        是(any(r.get("text") == "今早新的一句" for r in rows), "新增那条应可读回")

        # 2) said_recent：宿主读到纯值字符串，写回不污染主进程去重表
        said = E._said_recent()
        是(said == ["昨晚我说过的一句"], "_said_recent 应读到纯值字符串，非代理字符串")
        是(all(type(x) is str for x in said), "_said_recent 元素必须是真 str")
        E._remember_said("今天新说的一句")
        是("今天新说的一句" in 主GLOBAL["said_recent"], "_remember_said 应写回主进程")
        是("昨晚我说过的一句" in 主GLOBAL["said_recent"], "_remember_said 不应丢掉原内容")
        是(all(type(x) is str and "代理" not in x for x in 主GLOBAL["said_recent"]),
           "主进程 said_recent 不能被代理字符串污染")

        # 3) pending_clear：清空主进程那份
        LS.pending_clear()
        是(主GLOBAL["待回复"] == [] and LS.pending_all() == [], "pending_clear 应清空主进程那份")
    finally:
        E.GLOBAL = 原E全局
        if 原模块 is None:
            sys.modules.pop("core.framework.runtime_state", None)
        else:
            sys.modules["core.framework.runtime_state"] = 原模块

    print("GLOBAL 代理链纯值读写测试通过，%d 断言" % 断言数[0])


if __name__ == "__main__":
    主测()
