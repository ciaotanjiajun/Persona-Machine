#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件策略 —— 服务归属推断 + 慢动作超时档（优先各插件 plugin.json 自声明）。

- 服务归属前缀表：服务名没显式带插件名时，按前缀推断归属哪个插件
  （用于停用插件时能停掉它名下的服务线程）。
- 慢动作超时档：不是消息主链的动作（写空间、刷视频、夜间维护等）等得起，
  允许按配置放宽调用超时；主链动作（读空气、取记忆）绝不放宽。
  权威来源是各插件 plugin.json 的「慢动作」字段（活动 / 维护 两组动作名），
  由 `慢动作名单()` 读取；下面的 `活动动作` / `维护动作` 只作未声明插件的兜底
  （外部单文件插件、旧插件、以及测试）。新增慢动作只改插件清单，不必改框架。
"""

# 服务名前缀 → 归属插件名（按长度降序匹配，长的优先）
服务归属 = {
    "好友.": "好友关系", "定时任务.": "定时维护", "夜间维护.": "定时维护",
    "生活.": "生活现场", "学习.": "记忆学习", "梗.": "网络梗库",
}

# 兜底慢动作名单（对应 manifest 未声明「慢动作」的插件）。
# 「自己动手做一件事」的动作（刷空间顺手评论、发说说、自主冲浪）不是消息主链，
# 等得起：一次里要 LLM 写一句 + 连发几条，中间还歇几秒，30 秒会半路认输、当成失败重排
# （2026-12-18 17:55、19:55 的「宿主超时: 等回复 30.0s」都是 qzone_comment）。
活动动作 = frozenset((
    "do_auto_qzone_comment", "do_auto_qzone", "do_auto_qzone_browse",
    "do_auto_profile_like", "do_auto_bili", "do_auto_douyin", "do_auto_play",
    "do_auto_greet",
))

# 夜间维护里跨插件调的慢动作（下词库、批量补表情标签、LLM 排今天的事/提炼目的、预建向量）：
# 同样不是消息主链，等得起。此前宿主→宿主经主进程转发一律按 30s 硬等，
# 12-19 00:20 梗库更新、00:21 目的提炼各白判一次超时（实际还在干）。
维护动作 = frozenset((
    "label_recent", "update_db", "life_seed", "goal_refresh", "_embed",
))


def 慢动作名单(manifest):
    """读插件自声明的慢动作，返回 (活动集, 维护集)；未声明返回 None 表示用兜底名单。"""
    if not isinstance(manifest, dict):
        return None
    声明 = manifest.get("慢动作")
    if not isinstance(声明, dict):
        return None
    活动 = frozenset(str(x) for x in (声明.get("活动") or []))
    维护 = frozenset(str(x) for x in (声明.get("维护") or []))
    return (活动, 维护)
