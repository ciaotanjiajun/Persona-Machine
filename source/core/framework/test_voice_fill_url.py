#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试语音补地址.py —— 裸文件名语音回头向协议端要本机缓存（永久测试，不连网）。

2026-12-19 01:51:14 日志：
  取媒体失败(a0303c552fcc2cdd675f538f3a1f743e.amr): 不是有效地址
  [媒体] 语音取不到：a0303c552fcc2cdd675f538f3a1f743e.amr
实锤：QQ 客户端 01:51:15.07 才把文件写进 nt_data/Ptt/2026-12/Ori/（12-18 20:32 那次也晚
0.9 秒），协议端收消息时查本机缓存还是空 → CQ 里只有裸文件名。
改法：save_incoming_records 遇裸文件名调协议端 get_record_file（协议端短轮询等落盘）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试语音补地址.py
"""

import os
import sys
import tempfile

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

import channels.message_channel as M  # noqa: E402

断言数 = [0]

语音名 = "a0303c552fcc2cdd675f538f3a1f743e.amr"


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def _装(回文, 目录):
    调用 = []
    日志 = []
    原_api, 原_log, 原_dir = M.onebot_api, M.log, M.media_dir

    def 假api(action, timeout=None, **params):
        调用.append((action, dict(params)))
        if callable(回文):
            return 回文(action, params)
        return 回文

    M.onebot_api = 假api
    M.log = lambda m: 日志.append(str(m))
    M.media_dir = lambda kind="images": 目录

    def 还原():
        M.onebot_api, M.log, M.media_dir = 原_api, 原_log, 原_dir

    return 调用, 日志, 还原


def 测_裸文件名判定():
    是(M._是裸文件名(语音名), "md5.amr 是裸文件名")
    是(M._是裸文件名("video.mp4"), "裸 mp4 也算")
    for 址 in ("http://x/a.amr", "https://x/a.amr", "file:///tmp/a.amr",
               "/tmp/a.amr", "base64://QUJD", ""):
        是(not M._是裸文件名(址), "可直取地址不该当裸文件名：%r" % 址)


def 测_裸名回头问协议端并直接用本地文件():
    with tempfile.TemporaryDirectory() as tmp:
        路 = os.path.join(tmp, 语音名)
        with open(路, "wb") as f:
            f.write(b"#!SILK_V3-test")
        真 = os.path.realpath(路)
        调用, 日志, 还原 = _装({
            "status": "ok", "retcode": 0,
            "data": {"file": 语音名, "path": 真, "url": "file://" + 真}}, tmp)
        try:
            出 = M.save_incoming_records("k", [{"url": "", "file": 语音名}])
            是(出 == [真], "该直接给出本地路径: %r" % (出,))
            是(len(调用) == 1 and 调用[0][0] == "get_record_file",
              "该回头调一次 get_record_file: %r" % (调用,))
            是(调用[0][1].get("file") == 语音名, "要把裸文件名传过去: %r" % (调用[0][1],))
            是(not any(("取不到" in x or "取媒体失败" in x or "不是有效地址" in x)
                       for x in 日志), "成功路径不该打失败日志: %r" % (日志,))
        finally:
            还原()


def 测_协议端只回path也能拼出file地址():
    with tempfile.TemporaryDirectory() as tmp:
        路 = os.path.join(tmp, 语音名)
        with open(路, "wb") as f:
            f.write(b"#!SILK_V3-test")
        真 = os.path.realpath(路)
        调用, 日志, 还原 = _装({
            "status": "ok", "retcode": 0,
            "data": {"file": 语音名, "path": 真}}, tmp)
        try:
            出 = M.save_incoming_records("k", [{"url": "", "file": 语音名}])
            是(出 == [真], "只回 path 也要能用: %r" % (出,))
            是(len(调用) == 1, "只该问一次协议端: %r" % (调用,))
        finally:
            还原()


def 测_取不到只打一行语音取不到():
    with tempfile.TemporaryDirectory() as tmp:
        调用, 日志, 还原 = _装({
            "status": "failed", "retcode": 1404,
            "message": "本机缓存里找不到 %s" % 语音名, "data": None}, tmp)
        try:
            出 = M.save_incoming_records("k", [{"url": "", "file": 语音名}])
            是(出 == [], "取不到该回空: %r" % (出,))
            是(len(调用) == 1, "该问过一次协议端: %r" % (调用,))
            是(len(日志) == 1 and "语音取不到" in 日志[0] and 语音名 in 日志[0],
              "只该打一行语音取不到: %r" % (日志,))
            是(not any("取媒体失败" in x for x in 日志),
              "不该再刷「不是有效地址」: %r" % (日志,))
        finally:
            还原()


def 测_已有地址不反问协议端():
    with tempfile.TemporaryDirectory() as tmp:
        路 = os.path.join(tmp, 语音名)
        with open(路, "wb") as f:
            f.write(b"#!SILK_V3-test")
        真 = os.path.realpath(路)
        调用, 日志, 还原 = _装({
            "status": "ok", "retcode": 0, "data": {"path": 真}}, tmp)
        try:
            出 = M.save_incoming_records("k", [{"url": "file://" + 真, "file": 语音名}])
            是(出 == [真], "file:// 直接用: %r" % (出,))
            是(not 调用, "已有地址不该再问协议端: %r" % (调用,))
            # 绝对路径也不是裸名：走原下载复制路径存到 media_dir
            出2 = M.save_incoming_records("k", [{"url": 真, "file": 语音名}])
            是(len(出2) == 1 and os.path.isfile(出2[0]), "绝对路径该复制落盘: %r" % (出2,))
            是(not 调用, "绝对路径不该问协议端: %r" % (调用,))
        finally:
            还原()


def 测_成功但回包缺地址当取不到():
    with tempfile.TemporaryDirectory() as tmp:
        调用, 日志, 还原 = _装({"status": "ok", "retcode": 0, "data": {}}, tmp)
        try:
            是(M.补语音地址(语音名) == "", "回包没地址该回空串")
            出 = M.save_incoming_records("k", [{"url": "", "file": 语音名}])
            是(出 == [], "没地址就取不到: %r" % (出,))
            是(len(调用) == 2, "补语音地址直调一次 + 落盘再问一次: %r" % (调用,))
        finally:
            还原()


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
