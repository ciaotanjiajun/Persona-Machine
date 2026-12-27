#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试探群友.py —— 探群成员空间是并发还是串行（永久测试，不连网）。

2026-12-18：`_group_member_feeds` 串行探 8 个人，每人一次 get_qzone_msg_list，
协议端慢起来一次 30s → 整轮最坏 240s，把活动动作的 120s 也撑爆
（19:55 又超时一次）。改成并发 4 路 + 单人 12s / 整轮 20s 两道时限。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试探群友.py
"""

import os
import sys
import time

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import runtime_state as S  # noqa: E402

import importlib.util  # noqa: E402

_p = os.path.join(os.path.dirname(os.path.dirname(本层)), "core", "plugin",
                  "meme_bank", "meme_bank.py")
_spec = importlib.util.spec_from_file_location("网络梗库", _p)
梗库 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(梗库)

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


class 假环境:
    """把网络、群成员、配置都换成假的。"""

    def __init__(self, 成员=None, 每人几条=1, 睡=0.0, 抛错=False):
        self.成员 = 成员 or {str(i): "群友%d" % i for i in range(10001, 10009)}
        self.每人几条 = 每人几条
        self.睡 = 睡
        self.抛错 = 抛错
        self.调用 = []

    def __enter__(self):
        self._原 = (梗库.onebot_api, 梗库.get_self_qq, 梗库.cfg_get,
                    S.refresh_group_members, dict(梗库.GROUP_RECENT))
        梗库.onebot_api = self._假接口
        梗库.get_self_qq = lambda: "99999"
        梗库.cfg_get = lambda k: (["88888"] if "blacklist" in str(k) else [])
        S.refresh_group_members = lambda gid, force=False: self.成员
        梗库.GROUP_RECENT.clear()
        梗库.GROUP_RECENT["123456"] = ["随便一行"]
        return self

    def __exit__(self, *a):
        梗库.onebot_api, 梗库.get_self_qq, 梗库.cfg_get, S.refresh_group_members, 旧 = self._原
        梗库.GROUP_RECENT.clear()
        梗库.GROUP_RECENT.update(旧)

    def _假接口(self, action, timeout=None, **kw):
        self.调用.append({"action": action, "timeout": timeout, "kw": kw,
                          "号": S.当前号()})
        if self.睡:
            time.sleep(self.睡)
        if self.抛错:
            raise RuntimeError("炸了")
        if action != "get_qzone_msg_list":
            return {"status": "ok", "data": []}
        uin = kw.get("target_uin")
        return {"status": "ok", "data": {"msglist": [
            {"tid": "t-%s-%d" % (uin, i), "content": "说说 %s-%d" % (uin, i)}
            for i in range(self.每人几条)]}}


def 测_并发不串行():
    with 假环境(每人几条=1, 睡=0.3) as 环:
        t0 = time.time()
        得 = 梗库._group_member_feeds(limit=4, probe=8, timeout=5)
        花 = time.time() - t0
    是(len(得) == 4, "要凑够 4 条，拿到 %d 条" % len(得))
    是(花 < 1.8, "8 人×0.3s 串行要 2.4s，并发 4 路应 < 1.8s，实际 %.2fs" % 花)
    是(len(环.调用) <= 8, "探的人数不该超过 probe")


def 测_整轮到点就收工():
    with 假环境(每人几条=1, 睡=3.0):
        t0 = time.time()
        得 = 梗库._group_member_feeds(limit=4, probe=8, timeout=0.4)
        花 = time.time() - t0
    是(得 == [], "到点没回来的不能拿假数据凑（实际 %r）" % 得)
    是(花 < 1.5, "总时限 0.4s，最多等一小会儿，实际 %.2fs" % 花)


def 测_单人时限传下去():
    with 假环境(每人几条=1, 睡=0.0) as 环:
        梗库._group_member_feeds(limit=2, probe=3, timeout=5)
    是(len(环.调用) == 3, "probe=3 就探 3 个人，实际 %d" % len(环.调用))
    是(all(c["timeout"] == 梗库._探群友_单人时限 for c in 环.调用),
       "单个人的时限要用 _探群友_单人时限（%s）" % 梗库._探群友_单人时限)
    是(梗库._探群友_单人时限 <= 30, "单个人不能比常规 30s 还久")


def 测_当前号传到工作线程():
    S.设当前号("10001")
    try:
        with 假环境(每人几条=1, 睡=0.05) as 环:
            梗库._group_member_feeds(limit=4, probe=8, timeout=5)
        是(len(环.调用) >= 4, "至少探了 4 个人")
        是(all(c["号"] == "10001" for c in 环.调用),
           "工作线程要带住当前号，不能退成主号：%r" % [c["号"] for c in 环.调用])
    finally:
        S.设当前号("")


def 测_上限与过滤():
    with 假环境(每人几条=3) as 环:
        得 = 梗库._group_member_feeds(limit=2, probe=8, timeout=5)
    是(len(得) == 2, "limit=2 只能给 2 条，实际 %d" % len(得))
    是(all(str(f["uin"]) not in ("99999", "88888") for f in 得),
       "自己 / 黑名单不能进候选")
    是(all(f["from_group"] and f["nickname"] for f in 得), "条目字段要齐")


def 测_一个人炸了不连累别人():
    with 假环境(每人几条=1, 睡=0.0, 抛错=True):
        得 = 梗库._group_member_feeds(limit=4, probe=4, timeout=3)
    是(得 == [], "全炸了就是空，不能抛出去")


def main():
    测_并发不串行()
    测_整轮到点就收工()
    测_单人时限传下去()
    测_当前号传到工作线程()
    测_上限与过滤()
    测_一个人炸了不连累别人()
    print("测试探群友 PASS %d" % 断言数[0])


if __name__ == "__main__":
    main()
