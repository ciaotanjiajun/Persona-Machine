#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""换装皮肤插件 —— 她穿什么（配色 + 服饰）。

「一个插件一个 py + 一个配置文件」（2026-12-03 用户）：换装是插件，
逻辑在这儿（不再散在框架 运行状态.py），配置在 数据/<人格>/配置/人工维护/换装皮肤.yaml。

暴露的能力（注册能力 → 别处 取能力 调）：
  换装.outfit_now     此刻穿哪套服饰
  换装.current_version  此刻哪套配色（一天问一次模型）
  换装.look_text      她现在的样子（外貌模板 + 衣服 + 配色，填好占位）
"""
import time

from 核心.框架.运行状态 import CFG, GLOBAL, log, _global_save
from 核心.框架.能力 import 注册能力


_OUTFIT_PICK = {"day": "", "idx": 0}     # 配色：一天只问一次模型


def _pick_by_model(question, count, default, tag):
    """让模型挑一个下标；判断层不可用就用 default（不抛）。"""
    try:
        from 核心.框架.模型判断 import pick_index
        return pick_index(question, count, default=default, tag=tag)
    except Exception as e:                        # noqa: BLE001
        log("[换装] 判断层不可用（%s），沿用第 %d 套" % (e, default + 1))
        return default


def current_version():
    """魔女装的配色（棕黑粉 / 黑紫）穿哪一套——交给模型判断。

    问一次管一天：把「上次换装是几天前、现在这套穿了多久」告诉它，
    让它决定继续穿还是换另一套（所以可能一天一换，也可能好几天才换）。
    当天问过就沿用结论，不会几分钟里来回换。
    """
    vers = (CFG.get("换装皮肤") or {}).get("配色") or []
    if not vers:
        return {}
    today = time.strftime("%Y-%m-%d")
    if _OUTFIT_PICK["day"] == today:
        return vers[_OUTFIT_PICK["idx"] % len(vers)]

    # 「预设」档：不问模型，固定穿第一套（可预测、省一次调用）。
    # 「模型判断」档走下面那条路 —— 每次问「今天穿哪套」。
    from 核心.框架.运行状态 import 插件模式
    if 插件模式("换装皮肤") == "预设":
        _OUTFIT_PICK["day"] = today
        _OUTFIT_PICK["idx"] = 0
        return vers[0]

    st = GLOBAL.setdefault("换装", {})
    last = st.get("版本")
    # since 可能是时间戳（time.time()）也可能是格式化串（'2026-12-03 10:41:09'）——
    # 以前直接 float(st.get('since')) 遇到字符串就 ValueError，整个 current_version 崩，
    # 生图提示词就拿不到配色（2026-12-03 用户：「每次生图都不是根据换装变化」）。两种都认。
    def _秒(v):
        if v is None or v == "":
            return 0.0
        try:
            return float(v)
        except (TypeError, ValueError):
            try:
                return time.mktime(time.strptime(str(v)[:19], "%Y-%m-%d %H:%M:%S"))
            except Exception:
                return 0.0
    since = _秒(st.get("since"))
    worn = (time.time() - since) / 86400 if since else 0.0
    names = "、".join("%d=%s" % (i + 1, v.get("名称") or "另一套")
                     for i, v in enumerate(vers))
    question = ("你的衣柜里有几套魔女装配色：%s。你上次换装是 %s，现在这套已经穿了 %.1f 天。"
                "衣服该换了就换另一套，没必要每天都换——你觉得今天该穿哪套？"
                % (names, time.strftime("%m-%d", time.localtime(since)) if since else "从没记过",
                   worn))
    default = int(last) if last is not None else 0
    idx = _pick_by_model(question, len(vers), default, tag="换装配色")
    if last is not None and idx == int(last) and vers:
        idx = default                              # 模型没打算换，就继续穿这套
    st["版本"] = idx
    if int(last if last is not None else -1) != idx:
        st["since"] = time.strftime("%Y-%m-%d %H:%M:%S")   # 直接写 TS_FMT，不给 yaml_dump 留竞态窗口
        try:
            _global_save()
        except Exception:                         # noqa: BLE001
            pass
        log("[换装] 换成「%s」这套" % (vers[idx].get("名称") or "另一套"))
    _OUTFIT_PICK["day"] = today
    _OUTFIT_PICK["idx"] = idx
    return vers[idx]


def outfit_now():
    """此刻穿哪一套服饰——日程排的时候就定好了，这里直接读那一段。

    排程时模型已经按「这一段在做什么」挑了 outfit（睡裙/便服/魔女装/学园制服），
    所以运行期不再额外问模型。只有老日程（那时候还没这个字段）读不到，
    才补问一次并把结论写回那一段，下次直接用。
    """
    items = (CFG.get("换装皮肤") or {}).get("服饰") or []
    if not items:
        return {}
    try:
        from 核心.框架.能力 import 取能力
        _cur = 取能力("生活.current_activity")
        _load = 取能力("生活.load_schedule_state")
        _save = 取能力("生活.save_schedule_state")
        act = _cur() if _cur else {}
    except Exception:                             # noqa: BLE001
        return items[0]

    name = str(act.get("outfit") or "")
    for it in items:
        if name and str(it.get("名称") or "") == name:
            return it

    # 老日程没带服饰：问一次模型，写回这一段
    title = str(act.get("title") or "")
    if act and title:
        names = "、".join("%d=%s" % (i + 1, it.get("名称") or "一件") for i, it in enumerate(items))
        idx = _pick_by_model(
            "你现在在做：%s。从自己的衣柜里挑一套最合适当下穿的：%s。"
            % (title, names), len(items), 0, tag="今天穿什么")
        pick = str(items[idx].get("名称") or "")
        try:
            state = _load() or {}
            for blk in (state.get("blocks") or []):
                if isinstance(blk, dict) and str(blk.get("start")) == str(act.get("start")) \
                        and str(blk.get("title")) == title:
                    blk["outfit"] = pick
                    break
            _save(state)
            log("[换装] 老日程补上服饰：%s（%s）" % (pick, title))
        except Exception:                         # noqa: BLE001
            pass
        return items[idx]

    return items[0]


def look_text():
    """她现在的样子：人设外貌模板 + 这套衣服 + 这套配色，填好占位。"""
    text = str((CFG.get("换装皮肤") or {}).get("外貌") or "")
    dress = outfit_now() or {}
    ver = current_version() or {}
    text = text.replace("{服饰英文}", str(dress.get("描述英文") or ""))
    text = text.replace("{服饰}", str(dress.get("描述") or ""))
    for key in ("斗篷英文", "斗篷", "领结英文", "领结", "帽子英文", "帽子",
                "裙英文", "裙"):
        text = text.replace("{%s}" % key, str(ver.get(key) or ""))
    return text


def _注册能力():
    try:
        注册能力("换装.outfit_now", outfit_now)
        注册能力("换装.current_version", current_version)
        注册能力("换装.look_text", look_text)
        # UI Schema：插件自己定义 UI，框架只负责加载和显示
        注册能力("换装皮肤.ui_schema", {
            "段": [
                {
                    "标题": "这几件小功能",
                    "类型": "chips",
                    "数据源": "项",
                    "字段": {"名": "名", "状态": "开"}
                },
                {
                    "标题": "当前装扮",
                    "类型": "text",
                    "数据源": "装扮",
                    "字段": {"文本": "描述"}
                },
                {
                    "标题": "皮肤版本",
                    "类型": "kv",
                    "数据源": "版本",
                    "字段": {
                        "当前版本": "当前版本",
                        "可用皮肤": "可用皮肤数"
                    }
                }
            ]
        })
    except Exception:                             # noqa: BLE001
        pass


_注册能力()
