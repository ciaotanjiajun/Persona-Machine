#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试余额不足.py —— 接口「账户余额不足」报错识别（永久测试，不连网）。

2026-12-20 21:07 起折光网关所有模型调用回：
  HTTP 403  {"code":"INSUFFICIENT_BALANCE","message":"Insufficient account balance"}
按状态码只认 402 的旧逻辑把它当「模型接口报错 403」，真正原因被藏掉。
这里锁住：402 仍认、403 + 余额不足 body 也认、其它 403 不被误认；
短调用 llm_quick 的 502 网关抖动退避重试 3 次、上游明确拒绝立即熔断只调 1 次，两条规则都带日志原文。
2026-12-28 补：中转站欠费禁用 key 回 401 {"code":"API_KEY_DISABLED"}，同样进冷却与网关禁用静默，
充值后冷却到期下一轮成功即自动解除，不误归类为余额不足也不误报 Key 无效。

跑法：env 'QQBOT_人格=伊蕾娜' python3 core/framework/test_insufficient_balance.py
"""

import io
import os
import sys
import urllib.error

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import brain as 脑  # noqa: E402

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
        # 纯网关抖动：502 且回包不含上游禁用信号，应退避重试满 3 次
        raise _HTTP错(502, "Bad Gateway",
                      '{"error":{"message":"Bad Gateway upstream connect error","type":"server_error"}}')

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
    是(any("Bad Gateway upstream connect error" in m for m in 记),
       "502 失败日志要带网关回包原文：%s" % 记)


def 测_llm_quick_上游拒绝熔断():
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
    是(回 == "", "上游拒绝短调用回空")
    是(呼[0] == 1, "上游明确拒绝直接熔断，只调用 1 次：%d" % 呼[0])
    是(any("Upstream access forbidden" in m for m in 记),
       "上游拒绝失败日志要带网关回包原文：%s" % 记)


def 测_401API_KEY_DISABLED判定():
    回包 = '{"code":"API_KEY_DISABLED","message":"API key is disabled"}'
    是(脑._上游拒绝重试(回包), "API_KEY_DISABLED 属持续性拒绝，要进冷却")
    是(脑._网关禁用信号(回包), "API key is disabled 要进网关禁用静默")
    是(not 脑._报错是余额不足(回包), "Key 被禁用不等于余额不足，别误归类")
    是(not 脑._上游拒绝重试('{"code":"INSUFFICIENT_BALANCE","message":"Insufficient account balance"}'),
       "纯余额不足回包不混进上游拒绝重试")


def 测_llm_chat_401API_KEY_DISABLED():
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    原log = 脑.log
    记 = []
    try:
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.http_json = lambda *a, **k: (_ for _ in ()).throw(_HTTP错(
            401, "Unauthorized", '{"code":"API_KEY_DISABLED","message":"API key is disabled"}'))
        脑.log = lambda msg: 记.append(str(msg))
        回 = 脑.llm_chat([{"role": "user", "content": "在吗"}])
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.log = 原log
    是("Key 被禁用" in 回 and "余额不足" in 回, "401 API_KEY_DISABLED 要如实提示禁用/余额：%r" % 回)
    是(any("API_KEY_DISABLED" in m for m in 记), "日志要留接口回包原文")


def 测_llm_quick_401API_KEY_DISABLED进冷却():
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    原log = 脑.log
    原冷却 = dict(脑.MODEL_COOLDOWN)
    原禁用 = dict(脑.GATEWAY_DISABLED)
    记 = []
    呼 = [0]

    def 假http(*a, **k):
        呼[0] += 1
        raise _HTTP错(401, "Unauthorized",
                      '{"code":"API_KEY_DISABLED","message":"API key is disabled"}')

    try:
        脑.MODEL_COOLDOWN.update(until=0.0, hits=0, last_log=0.0, signature="")
        脑.GATEWAY_DISABLED.update(until=0.0, reason="")
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.http_json = 假http
        脑.log = lambda msg: 记.append(str(msg))
        是(脑.llm_quick("回一个字", max_tokens=8) == "", "Key 禁用短调用回空")
        是(呼[0] == 1, "API_KEY_DISABLED 只打一次就进冷却：%d" % 呼[0])
        是(脑._模型冷却中() and 脑.网关禁用中(), "要同时进短冷却与网关禁用静默")
        是(any("模型熔断" in m for m in 记), "熔断日志要留痕：%s" % 记)
        是(脑.llm_quick("回一个字", max_tokens=8) == "", "冷却期内短调用直接回空")
        是(呼[0] == 1, "冷却期内不该再打接口：%d" % 呼[0])
        脑.http_json = lambda *a, **k: {"choices": [{"message": {"content": "好"}}], "usage": {}}
        脑.MODEL_COOLDOWN["until"] = 0.0
        脑.GATEWAY_DISABLED["until"] = 0.0
        是(脑.llm_quick("回一个字", max_tokens=8) == "好", "冷却到期后的下一次请求即放行")
        是(not 脑._模型冷却中() and not 脑.网关禁用中(), "成功请求要清零冷却与禁用")
        是(any("上游恢复，解除冷却" in m for m in 记), "恢复要打解除日志：%s" % 记)
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.log = 原log
        脑.MODEL_COOLDOWN.clear()
        脑.MODEL_COOLDOWN.update(原冷却)
        脑.GATEWAY_DISABLED.clear()
        脑.GATEWAY_DISABLED.update(原禁用)


def 测_网关禁用静默与换key解除():
    """持续性拒绝：60s 短冷却到期后仍受 300s 网关禁用静默；换 key 立即重算冷却。"""
    原http = 脑.http_json
    原key = 脑.CFG["模型"].get("api_key", "")
    原log = 脑.log
    原冷却 = dict(脑.MODEL_COOLDOWN)
    原禁用 = dict(脑.GATEWAY_DISABLED)
    记 = []
    呼 = [0]

    def 假http(*a, **k):
        呼[0] += 1
        raise _HTTP错(401, "Unauthorized",
                      '{"code":"API_KEY_DISABLED","message":"API key is disabled"}')

    try:
        脑.MODEL_COOLDOWN.update(until=0.0, hits=0, last_log=0.0, signature="")
        脑.GATEWAY_DISABLED.update(until=0.0, reason="")
        脑.CFG["模型"]["api_key"] = 原key or "test-key"
        脑.http_json = 假http
        脑.log = lambda msg: 记.append(str(msg))
        是(脑.llm_quick("回一个字", max_tokens=8) == "", "首次 401 回空")
        是(呼[0] == 1, "首次 401 只打一次：%d" % 呼[0])
        # 模拟 60s 短冷却到期、但 300s 网关禁用还在：不能每 60s 再打一次 401
        脑.MODEL_COOLDOWN["until"] = 0.0
        是(脑._模型冷却中(), "网关禁用期内总闸门仍拦住")
        是(脑.llm_quick("回一个字", max_tokens=8) == "", "短冷却到期后仍静默")
        是(呼[0] == 1, "网关禁用期内不该再打接口：%d" % 呼[0])
        # 换 key：签名（含密钥指纹）变化，无需等 300s 或重启即可试新 key
        脑.CFG["模型"]["api_key"] = (原key or "test-key") + "-换过"
        是(not 脑._模型冷却中() and not 脑.网关禁用中(), "换 key 应立即解除冷却与网关禁用")
        脑.http_json = lambda *a, **k: {"choices": [{"message": {"content": "好"}}], "usage": {}}
        是(脑.llm_quick("回一个字", max_tokens=8) == "好", "新 key 立刻放行")
        是(呼[0] == 1, "新 key 走的是成功分支，不该再打旧 401：%d" % 呼[0])
    finally:
        脑.http_json = 原http
        脑.CFG["模型"]["api_key"] = 原key
        脑.log = 原log
        脑.MODEL_COOLDOWN.clear()
        脑.MODEL_COOLDOWN.update(原冷却)
        脑.GATEWAY_DISABLED.clear()
        脑.GATEWAY_DISABLED.update(原禁用)


if __name__ == "__main__":
    测_余额不足判定()
    测_llm_chat_403余额不足()
    测_llm_chat_402与其它403()
    测_llm_quick_403余额不足()
    测_llm_quick_其它错误带原文()
    测_llm_quick_上游拒绝熔断()
    测_401API_KEY_DISABLED判定()
    测_llm_chat_401API_KEY_DISABLED()
    测_llm_quick_401API_KEY_DISABLED进冷却()
    测_网关禁用静默与换key解除()
    print("PASS —— 测试余额不足 全绿，共 %d 断言" % 断言数[0])
