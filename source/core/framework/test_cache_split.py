#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试缓存前缀拆分.py —— system 按稳定性排序、动态尾巴留 user（永久测试，不连网）。

当前模型是小米 MiMo-V2.6-Pro（api.zheguang.xyz 中转），官方 Prompt Cache 为
「连续前缀匹配」：从第一条 system 起逐 token 比对，改中间任何字节都让它及其后
整段作废，只有尾部追加不破坏前缀（见官方 issue #2882、test_snapshot_append.py）。
2026-12-31 实测：把「学习经验」贴在 _static 后面，每学一次经验前缀字节就变，
全站读空气缓存作废重预热（16:56–17:09 连续 0% 命中）。改成「越稳定越靠前」、
每轮变化的现场提示留 user 后，稳定前缀长驻缓存。

跑法：env 'QQBOT_人格=伊蕾娜' python3 core/framework/test_cache_split.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import brain as 脑  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_llm_quick_多条system():
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    原冷却 = dict(脑.FAST_COOLDOWN)
    记 = []
    try:
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.FAST_COOLDOWN["until"] = 0.0
        脑.MODEL_COOLDOWN["until"] = 0.0
        脑.GATEWAY_DISABLED["until"] = 0.0

        def _抓(url, payload, key, timeout=None):
            记.append(payload["messages"])
            return {"choices": [{"message": {"content": "不接"}}], "usage": {}}

        脑.http_json = _抓
        脑.llm_quick("现场", system=["固定人设", "群快照", "学习经验"])
        是(len(记) == 1, "只调了一次")
        msgs = 记[0]
        是([m["role"] for m in msgs] == ["system", "system", "system", "user"],
           "三条 system 逐条独立、user 在末尾")
        是([m["content"] for m in msgs[:3]] == ["固定人设", "群快照", "学习经验"],
           "system 顺序保持「越稳定越靠前」")
        是(msgs[-1]["content"] == "现场", "动态尾巴留 user")

        # 兼容旧的单条字符串写法
        脑.llm_quick("现场", system="单条前缀")
        是([m["role"] for m in 记[1]] == ["system", "user"], "str system 仍是单条")
        是(记[1][0]["content"] == "单条前缀", "str system 内容不变")

        # 不传 system：纯 user
        脑.llm_quick("现场")
        是([m["role"] for m in 记[2]] == ["user"], "不传 system 仍是纯 user")
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.FAST_COOLDOWN.clear()
        脑.FAST_COOLDOWN.update(原冷却)


if __name__ == "__main__":
    测_llm_quick_多条system()
    print("缓存前缀拆分：%d 断言全绿" % 断言数[0])
