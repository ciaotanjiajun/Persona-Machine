#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试群聊快照「只追加不重截」保住 MiMo 连续前缀（永久测试，不连网）。

小米 MiMo 官方 Prompt Cache 是连续前缀匹配：从第一条 system 起逐 token 比对，
改中间任何一个字节都让其后整段作废，只有尾部追加不破坏已缓存前缀
（命中 ¥0.025 vs 未命中 ¥3.00 / 百万，差 120 倍；官方 issue #2882）。
2026-12-31 实测确认中转站同样遵循此规则：改第 2 条 system 命中归零，
尾部追加则保住 2432/2536 token 命中。

旧实现攒够 120 新行就 snap = cur[-80:] 滑动重截：新旧窗口完全不重叠，
整段群快照从第一行起全变 → 读空气缓存周期性整片归零。
改成「尾部追加、超上限才收缩」后，前缀长期稳定。

跑法：env 'QQBOT_人格=伊蕾娜' python3 core/framework/test_snapshot_append.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import group_chat as 群  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_追加保前缀():
    gid = "999999999999_append_test"
    原recent = dict(群.GROUP_RECENT)
    原irt = dict(群._IRT_CTX)
    原上限 = 群._IRT_CTX_SHRINK_LINES
    try:
        群._IRT_CTX_SHRINK_LINES = 10000  # 隔离收缩，专测「追加保前缀」
        群.GROUP_RECENT.pop(gid, None)
        群._IRT_CTX.pop(gid, None)
        lines = ["第%d行" % i for i in range(1, 101)]
        群.GROUP_RECENT[gid] = list(lines)

        snap1, fresh1 = 群._群聊快照分段(gid, keep=80)
        是(snap1 == lines[-80:], "首次取最近 80 行")
        是(fresh1 == [], "首次没有新行")

        # 来 1 行：应该留在 fresh，快照一个字节不动
        群.GROUP_RECENT[gid].append("第101行")
        snap2, fresh2 = 群._群聊快照分段(gid, keep=80)
        是(snap2 == snap1, "少量新行时冻结快照完全不变")
        是(fresh2 == ["第101行"], "新行进动态尾巴")

        # 攒够 _IRT_CTX_REBUILD_LINES 行：只追加到快照尾部，旧前缀一个不动
        for i in range(102, 102 + 群._IRT_CTX_REBUILD_LINES):
            群.GROUP_RECENT[gid].append("第%d行" % i)
        snap3, fresh3 = 群._群聊快照分段(gid, keep=80)
        是(snap3[:len(snap1)] == snap1, "触发追加后，旧快照作为前缀完整保留")
        是(len(snap3) > len(snap1), "新行追加到了快照尾部")
        是(fresh3 == [], "并进快照后动态尾巴清空")

        # 再攒一批，前缀仍逐级保住
        base = len(snap3)
        n0 = len(群.GROUP_RECENT[gid])
        for k in range(群._IRT_CTX_REBUILD_LINES):
            群.GROUP_RECENT[gid].append("再第%d行" % (n0 + k + 1))
        snap4, _ = 群._群聊快照分段(gid, keep=80)
        是(snap4[:base] == snap3, "二次追加后，前一批快照仍完整保留")
    finally:
        群._IRT_CTX_SHRINK_LINES = 原上限
        群.GROUP_RECENT.clear()
        群.GROUP_RECENT.update(原recent)
        群._IRT_CTX.clear()
        群._IRT_CTX.update(原irt)


def 测_超上限才收缩():
    gid = "999999999999_shrink_test"
    原recent = dict(群.GROUP_RECENT)
    原irt = dict(群._IRT_CTX)
    try:
        群.GROUP_RECENT.pop(gid, None)
        群._IRT_CTX.pop(gid, None)
        lines = ["行%d" % i for i in range(1, 241)]
        群.GROUP_RECENT[gid] = list(lines)
        snap1, _ = 群._群聊快照分段(gid, keep=80)
        是(len(snap1) == 80, "首次快照 80 行")
        # 一次涌进 200 行，超过收缩上限 240 → 整体收缩回最新 80 行
        for i in range(241, 441):
            群.GROUP_RECENT[gid].append("行%d" % i)
        snap2, _ = 群._群聊快照分段(gid, keep=80)
        是(len(snap2) == 80, "超上限后收缩回 80 行，防止无限膨胀")
        是(snap2 == 群.GROUP_RECENT[gid][-80:], "收缩取最新 80 行")
    finally:
        群.GROUP_RECENT.clear()
        群.GROUP_RECENT.update(原recent)
        群._IRT_CTX.clear()
        群._IRT_CTX.update(原irt)


if __name__ == "__main__":
    测_追加保前缀()
    测_超上限才收缩()
    print("追加式群快照：%d 断言全绿" % 断言数[0])
