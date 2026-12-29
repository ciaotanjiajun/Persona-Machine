#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试活动超时.py —— 「自己动手」类动作 / 夜间维护慢动作等宿主多久（永久测试，不连网）。

2026-12-18：日志里 17:55、19:55 各一次
`核心.框架.插件RPC.远程异常: 宿主超时: 等回复 30.0s 超时`，
都是 auto_loop 挑到 qzone（发说说）/ qzone_comment（刷动态顺手评论）。

根因：主进程 → 插件宿主的调用一律按 调用超时=30s 等。而 qzone_comment
一次要 LLM 写一句 + 连发两条评论（中间每条还 sleep 3-6s），单次就可能过 30s，
到点被判「宿主超时」→ 当成失败重排（日志里紧接着又是「这轮做…」）。

改法：只给「自己动手」这类动作放宽到 `框架.超时.活动调用`（默认 120s），
消息主链（读空气、取记忆、写库）仍然是 30s —— 那些卡住就得立刻报。

2026-12-19（任务122）：23:01:10 规划发说说、00:20:28 梗库更新、00:21:32 目的提炼
又各超时一次。任务117 只改了主进程直接调用的 `扩展调用`，宿主→宿主走
`_路由扩展` 仍写死 30s；且夜间维护的慢动作（label_recent / update_db /
life_seed / goal_refresh / _embed）本就不在放宽名单里。
补：`维护动作` 并入 `调用时限`，`_路由扩展` 的 `扩展.调用` 也用 `调用时限(名)`
（`扩展.属性` 与按「属」转发仍 30s，消息主链一个不放）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试活动超时.py
"""

import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import plugin_loader as L  # noqa: E402
from core.framework.runtime_state import CFG  # noqa: E402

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


def 测_维护动作放宽():
    for 名 in ("label_recent", "update_db", "life_seed", "goal_refresh", "_embed"):
        是(L.调用时限(名) == 120.0, "夜间维护慢动作 %s 要放宽到 120s" % 名)


def 测_消息主链不放宽():
    for 名 in ("read_air", "memory_prompt", "is_reply_to_me", "compose",
               "record", "", None, "do_something_else",
               "is_sleep", "current_activity"):
        是(L.调用时限(名) == L.调用超时, "%r 不属于活动/维护动作，应保持 %ss"
           % (名, L.调用超时))


def 测_配置缺失或为0时回落():
    try:
        CFG["框架"]["超时"]["活动调用"] = 0
        是(L.调用时限("do_auto_qzone_comment") == L.调用超时, "配 0 要回落 30s")
        CFG["框架"]["超时"]["活动调用"] = "abc"
        是(L.调用时限("do_auto_qzone_comment") == L.调用超时, "脏值要回落 30s")
        CFG["框架"]["超时"].pop("活动调用", None)
        是(L.调用时限("do_auto_qzone_comment") == L.调用超时, "缺项要回落 30s")
        是(L.调用时限("goal_refresh") == L.调用超时, "维护动作缺项也要回落 30s")
    finally:
        if 原值 is None:
            CFG["框架"]["超时"].pop("活动调用", None)
        else:
            CFG["框架"]["超时"]["活动调用"] = 原值


def 测_名单只收活动动作():
    是(len(L.活动动作) >= 6, "名单太短，漏了动作")
    是(all(名.startswith("do_auto") or 名 == "do_auto_greet" for 名 in L.活动动作),
       "名单里混进了不是「自己动手」的函数（主链绝不能放宽）")
    是(len(L.维护动作) >= 5, "维护动作名单太短")
    是({"label_recent", "update_db", "goal_refresh"} <= L.维护动作,
       "维护动作漏了夜里实际超时的几个")
    是(not (set(L.活动动作) & set(L.维护动作)), "活动动作与维护动作不该重叠")


class _假连接:
    def __init__(self):
        self.叫 = []

    def 请求(self, 请求, 超时):
        self.叫.append((请求, 超时))
        return {"ok": True, "值": None}


class _假项:
    def __init__(self, 慢动作=None):
        self.状态 = "running"
        self.连接 = _假连接()
        self.慢动作 = 慢动作


def 测_manifest自声明慢动作():
    """插件可在 plugin.json 用「慢动作」自声明超时档，未声明则回退兜底名单。"""
    from core.framework import plugin_policy as P
    声明 = P.慢动作名单({"慢动作": {"活动": ["my_auto"], "维护": ["my_night"]}})
    是(声明 == (frozenset(("my_auto",)), frozenset(("my_night",))), "自声明应解析为活动/维护两组")
    是(P.慢动作名单({}) is None, "未声明应返回 None 走兜底")
    是(P.慢动作名单(None) is None, "空 manifest 应返回 None")
    是(L.调用时限("my_auto", 声明) == 120.0, "自声明活动动作要放宽")
    是(L.调用时限("my_night", 声明) == 120.0, "自声明维护动作要放宽")
    是(L.调用时限("read_air", 声明) == L.调用超时, "自声明名单外仍是主链 30s")
    是(L.调用时限("do_auto_qzone", 声明) == L.调用超时, "自声明覆盖兜底，不自动继承兜底的旧动作")
    # 四个内置插件的 manifest 声明与历史兜底名单一致，切换过去行为不变
    声明活动, 声明维护 = set(), set()
    import json, os
    插件根 = os.path.join(os.path.dirname(os.path.dirname(本层)), "core", "plugin")
    for 目 in sorted(os.listdir(插件根)):
        路 = os.path.join(插件根, 目, "plugin.json")
        if not os.path.isfile(路):
            continue
        d = P.慢动作名单(json.load(open(路, encoding="utf-8")))
        if d:
            声明活动.update(d[0]); 声明维护.update(d[1])
    是(声明活动 == set(L.活动动作) and 声明维护 == set(L.维护动作),
       "各插件 manifest 自声明应与历史兜底名单完全一致（零行为变更）")


def 测_路由扩展按调用时限():
    """宿主 A → 主进程 _路由扩展 → 宿主 B：扩展.调用要按 调用时限(名) 等。"""
    加载 = object.__new__(L.插件加载器)
    项 = _假项()
    加载.插件们 = {"网络梗库": 项}
    回复 = 加载._路由扩展({"op": "扩展.调用", "插件": "网络梗库",
                           "名": "update_db", "参数": [], "关键字": {}})
    是(回复.get("ok") is True, "路由应返回 ok")
    是(项.连接.叫[-1][1] == 120.0,
       "宿主→宿主 扩展.调用 update_db 要等 120s，实得 %r" % (项.连接.叫[-1][1],))
    是("参数" in 项.连接.叫[-1][0], "调用请求要带上参数/关键字")
    加载._路由扩展({"op": "扩展.调用", "插件": "网络梗库", "名": "is_sleep",
                   "参数": [], "关键字": {}})
    是(项.连接.叫[-1][1] == L.调用超时, "消息主链用的 is_sleep 跨宿主仍按 30s 等")
    加载._路由扩展({"op": "扩展.属性", "插件": "网络梗库", "名": "db_meta"})
    是(项.连接.叫[-1][1] == L.调用超时, "扩展.属性仍按 30s 等，不放宽")
    # 插件自声明经路由扩展同样生效
    from core.framework import plugin_policy as P
    项2 = _假项(P.慢动作名单({"慢动作": {"活动": ["my_auto"]}}))
    加载.插件们["自声明插件"] = 项2
    加载._路由扩展({"op": "扩展.调用", "插件": "自声明插件",
                     "名": "my_auto", "参数": [], "关键字": {}})
    是(项2.连接.叫[-1][1] == 120.0, "自声明慢动作经路由扩展也要放宽")


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
