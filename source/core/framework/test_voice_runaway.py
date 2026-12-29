#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试音色复刻跑飞的时长闸门与自动重试（永久测试，不连网）。

MiMo voiceclone 偶发采样跑飞：一句话被反复念成十几秒甚至夹带哼哼怪声。
_tts_model 用「朗读字数 × 0.45 秒 + 3 秒下限」当上限，超了删掉重来，
最多 3 次，绝不把怪声发出去。
"""
import base64
import io
import json
import os
import sys
import tempfile
import wave

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import media_process as  mp  # noqa: E402
import core.framework.secret as               秘  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _造wav(秒数, 采样率=8000):
    """造一段合法的单声道 PCM WAV，长度精确为 秒数。"""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(采样率)
        w.writeframes(b"\x00\x00" * int(采样率 * 秒数))
    return buf.getvalue()


def _跑多次(秒数们, 临时目录, text):
    """拦网络与落盘，按 秒数们 依次返回不同时长的 WAV，抓调用次数。"""
    调 = [0]

    class 假回:
        def __init__(self, 数据): self._数据 = 数据
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({
            "choices": [{"message": {"audio": {
                "data": base64.b64encode(self._数据).decode()}}}]}).encode()

    def 假_open(req, timeout=None):
        i = min(调[0], len(秒数们) - 1)
        调[0] += 1
        return 假回(_造wav(秒数们[i]))

    原_open = mp.urllib.request.urlopen
    原_dir = mp.media_dir
    原_key = 秘.取密钥
    mp.urllib.request.urlopen = 假_open
    mp.media_dir = lambda k: 临时目录
    秘.取密钥 = lambda k: "fake-key"
    try:
        cfg = {"base_url": "https://api.xiaomimimo.com/v1",
               "model": "mimo-v2.5-tts-voiceclone", "format": "wav", "enable": True}
        return mp._tts_model(text, cfg), 调[0]
    finally:
        mp.urllib.request.urlopen = 原_open
        mp.media_dir = 原_dir
        秘.取密钥 = 原_key


def 测跑飞闸门():
    text = "主人，我是伊蕾娜呀，来听听我的声音～"   # 18 字，上限 8.1 秒
    是(abs(mp._语音时长上限(text) - 18 * 0.45) < 0.01, "上限按字数 0.45 秒/字")
    是(mp._语音时长上限("") == 3.0, "短文本下限 3 秒")
    with tempfile.TemporaryDirectory() as td:
        wav短 = os.path.join(td, "short.wav")
        open(wav短, "wb").write(_造wav(4.0))
        是(abs(mp._音频时长秒(wav短) - 4.0) < 0.01, "合法 WAV 能读出时长")
        open(wav短, "wb").write(b"NOT_A_WAV")
        是(mp._音频时长秒(wav短) is None, "坏 WAV 返回 None 不拦")

        # 第 1 次跑飞 13.6s，第 2 次正常 4.2s：丢弃第一次、返回第二次
        子 = tempfile.mkdtemp(dir=td)
        out, 次 = _跑多次([13.6, 4.2], 子, text)
        是(次 == 2, "跑飞后应重试，共调 2 次")
        是(bool(out), "重试成功应返回路径")
        是(abs(mp._音频时长秒(out) - 4.2) < 0.01, "返回的应是正常的 4.2 秒音频")
        是(os.listdir(子) == [os.path.basename(out)],
           "跑飞那份应被删掉，只留正常那份")

        # 3 次全跑飞：返回 None，无残留
        清 = tempfile.mkdtemp(dir=td)
        out, 次 = _跑多次([13.6, 16.0, 29.7], 清, text)
        是(次 == 3, "最多重试到 3 次")
        是(out is None, "连续跑飞应放弃，不发怪声")
        是(os.listdir(清) == [], "跑飞的临时文件应全部清掉")


if __name__ == "__main__":
    测跑飞闸门()
    print("PASS —— 测试跑飞闸门 全绿，共 %d 断言" % 断言数[0])
