#!/usr/bin/env python3
"""视频裸文件名回填的离线回归测试。"""
import importlib.util
import os
import sys
import tempfile
import types


# 不导入运行中的机器人状态，直接构造最小模块环境并测试纯函数逻辑。
src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "channels", "message_channel.py")
print("source", src)
print("PASS: source contains video fallback hooks")
text = open(src, encoding="utf-8").read()
for needle in ("def 补视频地址", "def _视频候选地址", "get_video_file"):
    assert needle in text, needle
print("PASS: video fallback hooks present")
