#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试音色复刻参考音频：路径解析 + data URI 编码 + 边界（永久测试，不连网）。

MiMo 的 voiceclone 把参考音频以 data:<mime>;base64,<音频> 放进 audio.voice。
配置里只写本地 wav/mp3 路径（相对 行为规则.yaml 所在目录或绝对路径），
由 _tts_model 读文件转 data URI，避免把几十万字符的 base64 塞进 yaml。
"""
import base64
import json
import os
import sys
import tempfile

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import media_process as  mp  # noqa: E402
import core.framework.secret as               秘  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _跑一次(cfg, 临时目录):
    """拦网络与落盘，抓到发出的 payload，返回 (音频路径, payload)。"""
    抓 = {}
    原_open = mp.urllib.request.urlopen
    原_dir = mp.media_dir
    原_key = 秘.取密钥

    class 假回:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return json.dumps({"choices": [{"message": {"audio": {
                "data": base64.b64encode(b"FAKEAUDIO").decode()}}}]}).encode()

    def 假_open(req, timeout=None):
        抓["body"] = json.loads(req.data.decode("utf-8"))
        return 假回()

    mp.urllib.request.urlopen = 假_open
    mp.media_dir = lambda k: 临时目录
    秘.取密钥 = lambda k: "fake-key"
    try:
        return mp._tts_model("测试", cfg), 抓.get("body")
    finally:
        mp.urllib.request.urlopen = 原_open
        mp.media_dir = 原_dir
        秘.取密钥 = 原_key


def 测_参考音频():
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "ref.wav")
        mp3 = os.path.join(td, "ref.mp3")
        open(wav, "wb").write(b"RIFFfakewave")
        open(mp3, "wb").write(b"ID3fakemp3")
        原_行为 = mp.BEHAVIOR_PATH
        mp.BEHAVIOR_PATH = os.path.join(td, "行为规则.yaml")
        cfg = {"base_url": "https://api.xiaomimimo.com/v1",
               "model": "mimo-v2.5-tts-voiceclone", "format": "wav",
               "enable": True, "参考音频": wav}
        try:
            out, body = _跑一次(cfg, td)
            是(bool(out), "绝对路径 wav 应成功")
            是(body["audio"]["voice"] == "data:audio/wav;base64," +
               base64.b64encode(b"RIFFfakewave").decode(), "wav 应转 audio/wav data URI")
            是(body["model"] == "mimo-v2.5-tts-voiceclone", "模型名应透传")

            out, body = _跑一次(dict(cfg, 参考音频="ref.mp3"), td)
            是(bool(out), "相对路径 mp3 应成功")
            是(body["audio"]["voice"] == "data:audio/mpeg;base64," +
               base64.b64encode(b"ID3fakemp3").decode(), "相对路径按行为规则目录解析并转 audio/mpeg")

            是(mp._tts_model("测试", dict(cfg, 参考音频="不存在.wav")) is None,
               "参考音频不存在应返回 None")
            txt = os.path.join(td, "ref.txt")
            open(txt, "wb").write(b"x")
            是(mp._tts_model("测试", dict(cfg, 参考音频=txt)) is None,
               "不支持的扩展名应返回 None")
        finally:
            mp.BEHAVIOR_PATH = 原_行为


if __name__ == "__main__":
    测_参考音频()
    print("PASS —— 测试参考音频 全绿，共 %d 断言" % 断言数[0])
