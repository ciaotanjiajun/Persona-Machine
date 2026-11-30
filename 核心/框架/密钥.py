#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""密钥钩子 —— 需要密钥的功能按名字取，不用管密钥存哪。

以前散着：生图的在 image_gen.api_key、搜索的在 search_key、对话的在
deepseek.api_key，每处各记各的 CFG 路径，新插件想用一把 key 还得翻源码找它塞哪了。

这里收口成一把钩子 `取密钥(名)`：按功能名（生图 / 搜索 / 对话 / 自定义）取，
底层认的是 CFG 里那几个字段。功能和插件只认名字，不认它存哪 ——
以后密钥搬到哪儿、加了哪把新 key，只改这张表，用的人不用动。

用法（框架侧）：
    from 核心.框架.密钥 import 取密钥
    key = 取密钥("生图")          # 没配返回空串

用法（插件侧，走 API 门面）：
    self.API.密钥("搜索")          # 同一把钩子

自定义密钥：在 数据/密钥配置.yaml 里加一个字段（如 my_key: 'xxx'），
按名 取密钥("my_key") 就能取到，不用改这张表。内置那几个是「别名 → 字段」，
认不出来就当字段名直查。
"""
from __future__ import annotations

# 内置别名 → CFG 里那把 key 落在哪个字段。
# 对话/生图/搜索这三把是原来就有的；新插件的 key 用字段名直查即可。
别名表 = {
    "对话": "deepseek.api_key",
    "脑子": "deepseek.api_key",
    "brain": "deepseek.api_key",
    "brain_key": "deepseek.api_key",

    "生图": "image_gen.api_key",
    "画图": "image_gen.api_key",
    "绘图": "image_gen.api_key",
    "image": "image_gen.api_key",
    "image_key": "image_gen.api_key",

    "搜索": "search_key",
    "search": "search_key",
    "search_key": "search_key",
}


def _深取(cfg, 路):
    """按 'a.b' 一层层取；中间断了或不是 dict 就返回空串。"""
    节 = cfg
    for 段 in str(路).split("."):
        if not isinstance(节, dict):
            return ""
        节 = 节.get(段)
    return str(节).strip() if 节 is not None else ""


def 取密钥(名, 默认=""):
    """按功能名取一把密钥。没配返回 `默认`（默认空串，不抛异常）。

    认 别名表 里的别名；认不出来就当它就是 CFG 字段名（自定义 key 直查）。
    """
    from 核心.框架.运行状态 import CFG        # 延迟 import，避免循环依赖
    名 = str(名 or "").strip()
    if not 名:
        return 默认
    路 = 别名表.get(名, 名)                   # 认不出别名就当字段名直查
    值 = _深取(CFG, 路)
    return 值 if 值 else 默认


def 有密钥(名) -> bool:
    """这把 key 配了没（空串算没配）。"""
    return bool(取密钥(名))


# 顺手登记成能力：框架/插件也能 取能力("密钥.取")(名) 取，跟别的能力一个待遇。
# 直接 from 核心.框架.密钥 import 取密钥 也行，两条路都通。
try:
    from 核心.框架.能力 import 注册能力
    注册能力("密钥.取", 取密钥)
    注册能力("密钥.有", 有密钥)
except Exception:                             # noqa: BLE001
    pass
