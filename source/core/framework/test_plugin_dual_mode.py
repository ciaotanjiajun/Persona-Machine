#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试插件双模式.py —— 固定概率档（预设）与 AI 判断档（模型判断）的切换与规则（永久测试，不连网）。

验证：
  1. 两档名与归一口径全框架单一真源（配置.模式档 / 模式归一 / 是预设 / 是模型判断）；
  2. 切到「预设」档 → 结果符合固定概率 / 固定规则，不调模型；
  3. 切到「模型判断」档 → 结果由 AI 判断给出，调用方式、输出格式兼容；
  4. 两档可来回切换，缺省 / 写错落回各自默认档，行为可预测。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试插件双模式.py
"""

import os
import random
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

import core.framework.config as C  # noqa: E402
import core.framework.reply_policy as R  # noqa: E402
import core.plugin.friendships.friend_request as H  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


class 临时配置:
    """临时改 CFG 里若干键，退出时原样还原（不碰磁盘）。"""

    def __init__(self, 改):
        self.改 = 改
        self.旧 = {}

    def __enter__(self):
        for 路, 值 in self.改.items():
            node = C.CFG
            键 = str(路).split(".")
            for k in 键[:-1]:
                node = node.setdefault(k, {})
            self.旧[路] = (node, 键[-1], 键[-1] in node, node.get(键[-1]))
            node[键[-1]] = 值
        return self

    def __exit__(self, *_):
        for 路, (node, 末, 原有, 原值) in self.旧.items():
            if 原有:
                node[末] = 原值
            else:
                node.pop(末, None)


def 测_模式归一单一真源():
    是(C.模式档 == ("预设", "model_judge"), "两档名固定不变")
    是(C.默认模式 == "model_judge", "插件模式默认档为模型判断")
    是(C.模式归一("预设") == "预设", "预设识别")
    是(C.模式归一("model_judge") == "model_judge", "模型判断识别")
    是(C.模式归一(" 预设 ") == "预设", "去空白后识别")
    是(C.模式归一("") == "model_judge", "空值落回默认档")
    是(C.模式归一(None) == "model_judge", "None 落回默认档")
    是(C.模式归一("必回") == "model_judge", "非法档名落回默认档")
    是(C.模式归一("必回", 默认="预设") == "预设", "可指定默认档")
    # 运行状态转发保持一致
    from core.framework import runtime_state as S
    是(S.模式归一 is C.模式归一 and S.是预设 is C.是预设
       and S.是模型判断 is C.是模型判断 and S.模式档 == C.模式档,
       "运行状态转发的判定入口与配置同源")


def 测_插件模式切换():
    with 临时配置({"好友关系.模式": "预设"}):
        是(C.插件模式("好友关系") == "预设", "切到预设生效")
        是(C.是预设("好友关系") and not C.是模型判断("好友关系"), "是预设/是模型判断互斥且正确")
    with 临时配置({"好友关系.模式": "model_judge"}):
        是(C.插件模式("好友关系") == "model_judge", "切到模型判断生效")
        是(C.是模型判断("好友关系") and not C.是预设("好友关系"), "反向判定同样正确")
    with 临时配置({"好友关系.模式": "乱填"}):
        是(C.插件模式("好友关系") == "model_judge", "写错落回默认档")


def 测_回复闸门两档与概率规则():
    with 临时配置({"出话.gate.private": "预设",
                   "出话.gate_chance.private": None, "出话.chance": 1.0}):
        是(R.reply_gate("private") == "预设", "出话闸门读到预设档")
        是(R.过闸("private") is True, "预设档 chance=1.0 必过")
    with 临时配置({"出话.gate.private": "预设",
                   "出话.gate_chance.private": None, "出话.chance": 0.0}):
        是(R.过闸("private") is False, "预设档 chance=0.0 必不过")
    with 临时配置({"出话.gate.private": "预设",
                   "出话.gate_chance.private": None, "出话.chance": 0.5}):
        random.seed(20261227)
        旧log = R.log
        R.log = lambda s: None
        try:
            过 = sum(1 for _ in range(2000) if R.过闸("private") is True)
        finally:
            R.log = 旧log
        是(900 <= 过 <= 1100, "预设档 chance=0.5 过闸率应接近 50%%，实测 %d/2000" % 过)
    with 临时配置({"出话.gate.private": "model_judge", "出话.chance": 1.0}):
        是(R.reply_gate("private") == "model_judge", "出话闸门读到模型判断档")
        是(R.过闸("private") is None, "模型判断档交给 AI 判断链（返回 None），不掷概率")
    with 临时配置({"出话.gate.private": "未知"}):
        是(R.reply_gate("private") == "预设", "出话闸门写错按预设（行为可预测）")


def 测_每类独立概率():
    # 各类各掷各的，互不串；没配的类回退 出话.chance
    with 临时配置({"出话.gate.private": "预设", "出话.gate.group_at": "预设",
                   "出话.gate_chance.private": 1.0,
                   "出话.gate_chance.group_at": 0.0,
                   "出话.gate_chance.poke": None,
                   "出话.chance": 0.7}):
        是(R.类概率("private") == 1.0, "私聊读自己那档概率")
        是(R.类概率("group_at") == 0.0, "点名读自己那档概率")
        是(R.类概率("poke") == 0.7, "未配的类回退兜底 chance")
        是(R.过闸("private") is True, "private=1.0 必过")
        是(R.过闸("group_at") is False, "group_at=0.0 必不过")
    with 临时配置({"出话.gate.group_free": "预设",
                   "出话.gate_chance.group_free": 0.25, "出话.chance": 1.0}):
        random.seed(20261228)
        旧log = R.log
        R.log = lambda s: None
        try:
            过 = sum(1 for _ in range(2000) if R.过闸("group_free") is True)
        finally:
            R.log = 旧log
        是(400 <= 过 <= 600, "插话独立概率 0.25 过闸率应接近 25%%，实测 %d/2000" % 过)


def 测_插件行为随档位切换():
    # 好友申请._auto_ok：预设档按开关，模型判断档问模型
    with 临时配置({"好友关系.模式": "预设",
                   "情绪引擎.interaction.auto_accept_friend": True}):
        是(H._auto_ok() is True, "预设档按 auto_accept_friend=True 放行")
    with 临时配置({"好友关系.模式": "预设",
                   "情绪引擎.interaction.auto_accept_friend": False}):
        是(H._auto_ok() is False, "预设档按 auto_accept_friend=False 拒绝")
    with 临时配置({"好友关系.模式": "model_judge",
                   "情绪引擎.interaction.auto_accept_friend": False}):
        调 = []
        import core.framework.model_judge as M

        旧 = M._query
        M._query = lambda *a, **k: (调.append(1) or {"accept": True})
        try:
            是(H._auto_ok() is True, "模型判断档按 AI 结论放行")
            是(len(调) == 1, "模型判断档确实调用了模型判断入口")
        finally:
            M._query = 旧
    # 模型不可用时的既有兼容语义：返回 False（这次不加）
    with 临时配置({"好友关系.模式": "model_judge"}):
        import core.framework.model_judge as M

        旧 = M._query
        M._query = lambda *a, **k: None
        try:
            是(H._auto_ok() is False, "模型没答时不加，输出类型兼容")
        finally:
            M._query = 旧


def 测_中文模型判断别名():
    # 2026-12-30：yaml/页面写的是「模型判断」，代码内部是 model_judge。
    # 旧实现不认中文，出话闸门落回默认「预设」，把「模型判断」的群插话
    # 变成按 50% 概率放行，还绕过频率硬闸 —— 主动搭话异常频繁的根因。
    是(C.模式归一("模型判断", 默认="预设") == "model_judge", "中文别名归一到模型判断")
    是(C.模式归一("model_judge", 默认="预设") == "model_judge", "英文别名不变")
    是(C.模式归一("预设", 默认="model_judge") == "预设", "预设档不受影响")
    是(C.模式归一("乱填", 默认="预设") == "预设", "写错仍落回调用方默认档")
    with 临时配置({"出话.gate.group_free": "模型判断", "出话.gate_chance.group_free": 0.5}):
        是(R.reply_gate("group_free") == "model_judge", "群里插话配模型判断真正生效")
        是(R.过闸("group_free") is None, "模型判断档不掷概率，交给读空气+频率硬闸")


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
