#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试语音模型.py —— 语音合成接入小米 MiMo TTS（永久测试，不连网）。

2026-12-20 接的小米 MiMo TTS（限时免费，OpenAI 兼容 /v1/chat/completions）：
  - 语音是框架自带（不归插件）：行为规则.yaml 的 框架.voice.provider 选 mimo / edge
  - key 在 数据/配置/密钥配置.yaml 的 voice_key（合进 框架.voice.api_key）
  - 请求：messages = [可选 user 风格指令, assistant 目标文本]；
          audio = {format: wav, voice: 预置音色}；非流式
  - 回包：choices[0].message.audio.data（base64 音频）
  - 认证头同时带 Authorization: Bearer 与 api-key（文档两种都支持）
  - 缺 key / HTTP 错 / 没回音频 → 返回 None 并记日志；旧 edge_tts 路径仍可用

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试语音模型.py
"""

import base64
import io
import json
import os
import sys
import tempfile
import urllib.error

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from 核心.框架 import 媒体处理 as 媒  # noqa: E402
from 核心.框架 import 配置加载  # noqa: E402
from 核心.框架 import 密钥 as 钥  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


class 假回包(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _假配置(provider="mimo", style="慵懒 刚睡醒", **改):
    cfg = {
        "enable": True,
        "provider": provider,
        "mimo": {
            "base_url": "https://api.xiaomimimo.com/v1/",
            "model": "mimo-v2.5-tts",
            "voice": "冰糖",
            "style": style,
        },
        "voice": "zh-CN-XiaoyiNeural",
        "bin": "",
    }
    cfg.update(改)
    return cfg


def _搭环境(cfg, 取key=lambda 名: "sk-test-key"):
    """临时替换 cfg_get / 密钥.取密钥 / media_dir / log；返回 (还原函数, 日志列表, 临时目录)。"""
    原cfg = 媒.cfg_get
    原key = 钥.取密钥
    原media = 媒.media_dir
    原log = 媒.log
    原urlopen = 媒.urllib.request.urlopen
    日志 = []
    临时 = tempfile.mkdtemp(prefix="tts-test-")

    def 新cfg(路):
        if 路 == "框架.voice":
            return cfg
        if 路 == "框架.超时.语音合成":
            return 60
        raise KeyError(路)

    媒.cfg_get = 新cfg
    钥.取密钥 = 取key
    媒.media_dir = lambda 类="": 临时
    媒.log = lambda msg: 日志.append(str(msg))

    def 还原():
        媒.cfg_get = 原cfg
        钥.取密钥 = 原key
        媒.media_dir = 原media
        媒.log = 原log
        媒.urllib.request.urlopen = 原urlopen
        try:
            for 名 in os.listdir(临时):
                os.remove(os.path.join(临时, 名))
            os.rmdir(临时)
        except OSError:
            pass
    return 还原, 日志, 临时


def 测_配置与密钥映射():
    cfg = 配置加载.merge([{"框架": {"voice": {"provider": "mimo"}}}],
                        {"voice_key": "sk-voice-1"}, {})
    是(cfg["框架"]["voice"]["api_key"] == "sk-voice-1",
       "voice_key 应合进 框架.voice.api_key（语音是框架自带，配置在 行为规则.yaml 的 框架.voice）：%r"
       % ((cfg.get("框架") or {}).get("voice"),))
    是(cfg["框架"]["voice"]["provider"] == "mimo", "配置里的其它 框架.voice 字段不能被冲掉")
    没配 = 配置加载.merge([{}], {}, {})
    是("api_key" not in ((没配.get("框架") or {}).get("voice") or {}),
       "没配 voice_key 时不该造出空的 api_key")
    是(钥.字段表.get("语音") == "框架.voice.api_key",
       "密钥钩子「语音」要指向 框架.voice.api_key：%r" % 钥.字段表.get("语音"))
    是(钥._深取(cfg, 钥.字段表["语音"]) == "sk-voice-1",
       "按钩子路径应能取到 voice_key")


def 测_mimo成功():
    原VOICE_DAY = dict(媒.VOICE_DAY)
    媒.VOICE_DAY.update(date="", count=0)
    cfg = _假配置()
    还原, 日志, 临时 = _搭环境(cfg)
    抓 = {}
    声音 = b"RIFF-fake-wav-bytes"
    try:
        def 假urlopen(req, timeout=None):
            抓["url"] = req.full_url
            抓["headers"] = {k.lower(): v for k, v in dict(req.headers).items()}
            抓["method"] = req.get_method()
            抓["body"] = json.loads(req.data.decode("utf-8"))
            抓["timeout"] = timeout
            return 假回包(json.dumps({
                "choices": [{"message": {"role": "assistant",
                                         "audio": {"data": base64.b64encode(声音).decode()}}}]
            }).encode("utf-8"))
        媒.urllib.request.urlopen = 假urlopen
        路 = 媒.tts_say("才不是特意等你的")
        在 = bool(路) and os.path.isfile(路)
        内容 = open(路, "rb").read() if 在 else b""
    finally:
        还原()
        媒.VOICE_DAY.update(原VOICE_DAY)

    是(在, "合成成功应返回真实存在的文件：%r" % (路,))
    是(路 and 路.endswith(".wav"), "mimo 默认输出 wav：%r" % (路,))
    是(内容 == 声音, "落盘内容应是回包 base64 解出的音频字节")
    是(抓.get("url") == "https://api.xiaomimimo.com/v1/chat/completions",
       "请求地址要去掉多余斜杠并拼 /chat/completions：%r" % (抓.get("url"),))
    是(抓.get("method") == "POST", "要用 POST")
    是(抓.get("timeout") == 60, "超时应取 框架.超时.语音合成：%r" % (抓.get("timeout"),))
    h = 抓.get("headers") or {}
    是(h.get("authorization") == "Bearer sk-test-key", "带 Bearer 认证头：%r" % (h.get("authorization"),))
    是(h.get("api-key") == "sk-test-key", "也带 api-key 认证头：%r" % (h.get("api-key"),))
    体 = 抓.get("body") or {}
    是(体.get("model") == "mimo-v2.5-tts", "模型名要传对：%r" % (体.get("model"),))
    是(体.get("stream") is False, "非流式 stream=false")
    是(体.get("audio") == {"format": "wav", "voice": "冰糖"},
       "audio 参数要带 format=wav / 预置音色：%r" % (体.get("audio"),))
    是(体.get("messages") == [{"role": "user", "content": "慵懒 刚睡醒"},
                              {"role": "assistant", "content": "才不是特意等你的"}],
       "消息顺序应为 user 风格 + assistant 正文：%r" % (体.get("messages"),))


def 测_mimo无风格不传user消息():
    还原, 日志, 临时 = _搭环境(_假配置(style="  "))
    抓 = {}
    try:
        def 假urlopen(req, timeout=None):
            抓["body"] = json.loads(req.data.decode("utf-8"))
            return 假回包(json.dumps({"choices": [{"message": {
                "audio": {"data": base64.b64encode(b"wav").decode()}}}]}).encode("utf-8"))
        媒.urllib.request.urlopen = 假urlopen
        路 = 媒.tts_say("哼")
    finally:
        还原()
    是(bool(路), "无风格也应合成成功")
    是(抓["body"].get("messages") == [{"role": "assistant", "content": "哼"}],
       "style 留空时只发 assistant 一条：%r" % (抓["body"].get("messages"),))


def 测_mimo缺Key():
    cfg = _假配置()
    还原, 日志, 临时 = _搭环境(cfg, 取key=lambda 名: "")
    调用 = [0]
    try:
        def 假urlopen(req, timeout=None):
            调用[0] += 1
            return 假回包(b"{}")
        媒.urllib.request.urlopen = 假urlopen
        路 = 媒.tts_say("在吗")
    finally:
        还原()
    是(路 is None, "没配 key 应返回 None")
    是(调用[0] == 0, "没配 key 不该真的发请求")
    是(any("voice_key" in m for m in 日志), "日志要点名 voice_key：%r" % (日志,))


def 测_mimo_HTTP错误():
    还原, 日志, 临时 = _搭环境(_假配置())
    fp = io.BytesIO(b'{"error":{"message":"invalid api key"}}')
    错 = urllib.error.HTTPError("https://api.xiaomimimo.com/v1/chat/completions",
                              401, "Unauthorized", {}, fp)
    try:
        def 假urlopen(req, timeout=None):
            raise 错
        媒.urllib.request.urlopen = 假urlopen
        路 = 媒.tts_say("在吗")
    finally:
        还原()
    是(路 is None, "HTTP 错应返回 None，不崩")
    是(any("401" in m and "invalid api key" in m for m in 日志),
       "日志要带状态码和回包原文：%r" % (日志,))


def 测_mimo没回音频():
    还原, 日志, 临时 = _搭环境(_假配置())
    try:
        def 假urlopen(req, timeout=None):
            return 假回包(json.dumps({"choices": [{"message": {"content": "嗯"}}]}).encode("utf-8"))
        媒.urllib.request.urlopen = 假urlopen
        路 = 媒.tts_say("在吗")
    finally:
        还原()
    是(路 is None, "回包没音频应返回 None")
    是(any("没回音频" in m for m in 日志), "日志要说明没回音频：%r" % (日志,))


def 测_未知provider():
    还原, 日志, 临时 = _搭环境(_假配置(provider="openai"))
    try:
        路 = 媒.tts_say("在吗")
    finally:
        还原()
    是(路 is None, "不认识的 provider 应返回 None")
    是(any("provider" in m for m in 日志), "日志要点名 provider：%r" % (日志,))


def 测_edge仍可用():
    原VOICE_DAY = dict(媒.VOICE_DAY)
    媒.VOICE_DAY.update(date="", count=0)
    原sub = 媒.subprocess.run
    还原, 日志, 临时 = _搭环境(_假配置(provider="edge", style=""))
    抓 = {}
    try:
        class 结果:
            returncode = 0
            stderr = b""
        def 假run(cmd, capture_output=True, timeout=None):
            抓["cmd"] = cmd
            out = cmd[cmd.index("--write-media") + 1]
            open(out, "wb").write(b"fake-mp3")
            return 结果()
        媒.subprocess.run = 假run
        路 = 媒.tts_say("你好")
        在 = bool(路) and os.path.isfile(路)
    finally:
        还原()
        媒.subprocess.run = 原sub
        媒.VOICE_DAY.update(原VOICE_DAY)
    是(在 and 路.endswith(".mp3"),
       "edge 路径仍应输出 mp3：%r" % (路,))
    是("edge_tts" in 抓.get("cmd", []) and "zh-CN-XiaoyiNeural" in 抓.get("cmd", []),
       "edge 命令仍走 edge_tts + 配置音色：%r" % (抓.get("cmd"),))


if __name__ == "__main__":
    测_配置与密钥映射()
    测_mimo成功()
    测_mimo无风格不传user消息()
    测_mimo缺Key()
    测_mimo_HTTP错误()
    测_mimo没回音频()
    测_未知provider()
    测_edge仍可用()
    print("PASS —— 测试语音模型 全绿，共 %d 断言" % 断言数[0])
