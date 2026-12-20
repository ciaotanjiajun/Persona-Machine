#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试余额不足.py —— 接口「账户余额不足」报错识别（永久测试，不连网）。

2026-12-20 21:07 起折光网关所有模型调用回：
  HTTP 403  {"code":"INSUFFICIENT_BALANCE","message":"Insufficient account balance"}
按状态码只认 402 的旧逻辑把它当「模型接口报错 403」，真正原因被藏掉。
这里锁住：402 仍认、403 + 余额不足 body 也认、其它 403 不被误认。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试余额不足.py
"""

import io
import os
import sys
import urllib.error

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from 核心.框架 import 对话大脑 as 脑  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _HTTP错(码, 话, body):
    fp = io.BytesIO(body.encode("utf-8"))
    return urllib.error.HTTPError("https://example.invalid", 码, 话, {}, fp)


def 测_余额不足判定():
    是(脑._报错是余额不足('{"code":"INSUFFICIENT_BALANCE","message":"Insufficient account balance"}'),
       "真实 403 回包要认成余额不足")
    是(脑._报错是余额不足("insufficient account balance"), "英文原样也要认")
    是(脑._报错是余额不足("账户余额不足，请充值"), "中文也要认")
    是(not 脑._报错是余额不足("The request was rejected as high risk"), "风控不算余额不足")
    是(not 脑._报错是余额不足(""), "空 body 不算")


def 测_llm_chat_403余额不足():
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    记 = []
    原log = 脑.log
    try:
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.http_json = lambda *a, **k: (_ for _ in ()).throw(_HTTP错(
            403, "Forbidden",
            '{"code":"INSUFFICIENT_BALANCE","message":"Insufficient account balance"}'))
        脑.log = lambda msg: 记.append(str(msg))
        回 = 脑.llm_chat([{"role": "user", "content": "在吗"}])
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.log = 原log
    是(回 == "（模型接口账户余额不足）", "403 余额不足要如实说余额不足：%r" % 回)
    是(any("INSUFFICIENT_BALANCE" in m for m in 记), "日志要留接口回包原文")


def 测_llm_chat_402与其它403():
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    原log = 脑.log
    try:
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.log = lambda msg: None
        脑.http_json = lambda *a, **k: (_ for _ in ()).throw(_HTTP错(402, "Payment Required", ""))
        是(脑.llm_chat([{"role": "user", "content": "在吗"}]) == "（模型接口账户余额不足）",
           "402 仍然认余额不足")
        脑.http_json = lambda *a, **k: (_ for _ in ()).throw(_HTTP错(
            403, "Forbidden", '{"code":"FORBIDDEN","message":"account suspended"}'))
        是(脑.llm_chat([{"role": "user", "content": "在吗"}]) == "（模型接口报错 403，看 bot.log）",
           "非余额不足的 403 仍报 403")
        脑.http_json = lambda *a, **k: (_ for _ in ()).throw(_HTTP错(401, "Unauthorized", ""))
        是(脑.llm_chat([{"role": "user", "content": "在吗"}]) == "（模型接口的 Key 无效：看 密钥配置.yaml 的 brain_key）",
           "401 仍是 Key 无效")
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.log = 原log


def 测_llm_quick_403余额不足():
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    原log = 脑.log
    记 = []
    呼 = [0]

    def 假http(*a, **k):
        呼[0] += 1
        raise _HTTP错(403, "Forbidden",
                      '{"code":"INSUFFICIENT_BALANCE","message":"Insufficient account balance"}')

    try:
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.http_json = 假http
        脑.log = lambda msg: 记.append(str(msg))
        回 = 脑.llm_quick("回一个字", max_tokens=8)
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.log = 原log
    是(回 == "", "余额不足短调用回空")
    是(呼[0] == 1, "403 余额不足不该退避重试（重试也还是没钱）")
    是(any("余额不足" in m and "INSUFFICIENT_BALANCE" in m for m in 记),
       "llm_quick 失败日志要写清余额不足和回包：%s" % 记)


def 测_llm_quick_其它错误带原文():
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    原log = 脑.log
    原sleep = 脑.time.sleep
    记 = []
    呼 = [0]

    def 假http(*a, **k):
        呼[0] += 1
        raise _HTTP错(502, "Bad Gateway",
                      '{"error":{"message":"Upstream access forbidden, please contact administrator","type":"upstream_error"}}')

    try:
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.http_json = 假http
        脑.log = lambda msg: 记.append(str(msg))
        脑.time.sleep = lambda s: None
        回 = 脑.llm_quick("回一个字", max_tokens=8)
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.log = 原log
        脑.time.sleep = 原sleep
    是(回 == "", "502 短调用回空")
    是(呼[0] == 3, "502 可重试，应退避重试满 3 次：%d" % 呼[0])
    是(any("Upstream access forbidden" in m for m in 记),
       "502 失败日志要带网关回包原文：%s" % 记)


if __name__ == "__main__":
    测_余额不足判定()
    测_llm_chat_403余额不足()
    测_llm_chat_402与其它403()
    测_llm_quick_403余额不足()
    测_llm_quick_其它错误带原文()
    print("PASS —— 测试余额不足 全绿，共 %d 断言" % 断言数[0])
