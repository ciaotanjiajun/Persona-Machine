#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""敏感门 —— 敏感指令的安全门：开关 + 二次确认 + 留痕。

from __future__ import annotations
原则（2026-12-14 用户拍板）：
- 敏感性由插件自己声明（@on_command(敏感=True)），框架只给机制不硬编码。
- 敏感 = 对外有不可逆影响（发说说/删数据等）；内部写入（记住/写日记）不算。
- 插件管理不算敏感——插件本就可插拔，启停是日常操作，别把插件和主体捆回去。

三道防线：
1. 开关   —— 配置里默认关，手动开才放行（`配置/人工维护/安全门.yaml`）。
2. 确认   —— 开了开关还要主人回复「确认」才执行，30 秒过期。
3. 留痕   —— 不管成没成，全量写 `流水/敏感操作.jsonl`。

用法（框架侧，在 调指令 里）：
    from core.framework.sensitive_gate import 闸
    拦, 回 = 闸("删说说", ctx)
    if 拦: return {"text": 回}    # 被拦下或等确认

用法（插件侧，在 @on_command 上声明）：
    @on_command("删说说", 敏感=True)
    def c_xxx(self, ctx): ...
"""

import json
import os
import time

from core.framework.runtime_state import TS_FMT

# ---- 路径 ----
_源码根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_机器根 = os.path.dirname(_源码根)


def _配置路径():
    return os.path.join(_机器根, "数据", "config", "人工维护", "安全门.yaml")


def _留痕路径():
    return os.path.join(_机器根, "数据", "流水", "敏感操作.jsonl")


# ---- 开关 ----
def _读开关() -> dict:
    """读安全门配置。返回 {指令名: True/False}，没配的默认 False（关）。"""
    路 = _配置路径()
    if not os.path.isfile(路):
        return {}
    try:
        import yaml
        with open(路, encoding="utf-8") as f:
            读 = yaml.safe_load(f) or {}
        return {str(k): bool(v) for k, v in 读.items() if not str(k).startswith("_")}
    except Exception:
        return {}


def _写开关(表: dict):
    路 = _配置路径()
    os.makedirs(os.path.dirname(路), exist_ok=True)
    try:
        import yaml
        with open(路, "w", encoding="utf-8") as f:
            yaml.safe_dump(表, f, allow_unicode=True, sort_keys=False)
    except Exception:
        pass


def 开着(指令: str) -> bool:
    """这条敏感指令的开关开没开。没配 = 关。"""
    return _读开关().get(指令, False)


def 设开关(指令: str, 开: bool) -> bool:
    """改开关。返回是否写成功。"""
    表 = _读开关()
    表[指令] = bool(开)
    _写开关(表)
    return True


# ---- 二次确认 ----
# 挂着等确认的：{确认码: {"指令", "uid", "gid", "mtype", "ts"}}
_待确认: dict = {}

_确认过期秒 = 30


def _确认码(uid: str) -> str:
    return str(uid)


def 挂确认(指令: str, uid, gid, mtype) -> str:
    """挂一条待确认。返回确认码（=uid）。"""
    码 = _确认码(uid)
    _待确认[码] = {"指令": 指令, "uid": uid, "gid": gid, "mtype": mtype, "ts": time.time()}
    return 码


def 取确认(uid) -> dict | None:
    """取挂起的确认。过期的自动清掉。"""
    码 = _确认码(uid)
    条 = _待确认.get(码)
    if not 条:
        return None
    if time.time() - 条["ts"] > _确认过期秒:
        _待确认.pop(码, None)
        return None
    return 条


def 消确认(uid):
    _待确认.pop(_确认码(uid), None)


# ---- 留痕 ----
def 留痕(指令: str, uid, gid, 结果: str, 备注: str = ""):
    """写一条敏感操作流水。全量、只增不改。"""
    路 = _留痕路径()
    os.makedirs(os.path.dirname(路), exist_ok=True)
    rec = {"时间": time.strftime(TS_FMT), "指令": 指令,
           "uid": str(uid or ""), "gid": str(gid or ""), "结果": 结果}
    if 备注:
        rec["备注"] = 备注
    try:
        with open(路, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ---- 主入口：闸 ----
def 闸(指令: str, ctx) -> tuple[bool, str]:
    """安全门主入口。返回 (拦截?, 回复文本)。

    - 拦截=True + 回复文本：要么提示"已关闭"，要么提示"回复确认"。
    - 拦截=False + ""：放行，插件正常执行。
    插件执行后应再调 留痕() 记结果。
    """
    uid = getattr(ctx, "uid", None)
    gid = getattr(ctx, "gid", None)
    mtype = getattr(ctx, "mtype", "private")

    # 1. 开关
    if not 开着(指令):
        留痕(指令, uid, gid, "被拦", "开关未开")
        return True, ("「%s」是敏感指令，默认关闭。"
                      "主人可以在控制台「安全门」里开启。" % 指令)

    # 2. 二次确认：已经确认过（ctx._已确认）或挂了确认单且指令一致 → 放行
    if getattr(ctx, "_已确认", False):
        留痕(指令, uid, gid, "已确认", "二次确认通过(_已确认)")
        return False, ""
    条 = 取确认(uid)
    if 条 and 条.get("指令") == 指令:
        消确认(uid)
        留痕(指令, uid, gid, "已确认", "二次确认通过")
        return False, ""

    # 3. 没确认 → 挂单等确认
    挂确认(指令, uid, gid, mtype)
    留痕(指令, uid, gid, "等确认", "已发确认请求")
    return True, ("「%s」是敏感操作，确认要执行吗？\n"
                  "回复「确认」继续，%d 秒后过期。"
                  % (指令, _确认过期秒))


def 确认(指令: str, ctx) -> bool:
    """用户回复「确认」时调用。如果挂了匹配的确认单，返回 True 表示可以执行。

    这个给 阶段_指令处理 里处理「确认」文本用。
    """
    条 = 取确认(getattr(ctx, "uid", None))
    if not 条:
        return False
    if 条.get("指令") != 指令:
        return False
    消确认(getattr(ctx, "uid", None))
    留痕(指令, getattr(ctx, "uid", None), getattr(ctx, "gid", None),
         "已确认", "二次确认通过")
    return True


def 处理确认文本(ctx) -> dict | None:
    """检查用户说的「确认」是不是在兑现一个待确认单。

    在 阶段_指令处理 里调，优先于插件指令钩子。
    返回 None = 不是确认 / 没挂单；返回 dict = 确认通过，执行挂着的指令。
    """
    text = str(getattr(ctx, "text", "") or "").strip()
    if text not in ("确认", "确认执行", "确定"):
        return None
    条 = 取确认(getattr(ctx, "uid", None))
    if not 条:
        return None
    # 标记为已确认，然后让插件钩子跑
    指令 = 条["指令"]
    消确认(getattr(ctx, "uid", None))
    留痕(指令, 条.get("uid"), 条.get("gid"), "已确认", "用户回复「确认」")
    return {"指令": 指令}
