#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试时间字段双向转换的边界（永久测试，不连网）。

1. 自动维护状态文件里的时间键（梗库时间/born/made/due/when/qzone 等）落盘为可读
   TS_FMT，读回仍是浮点秒，代码里 float() 不崩。
2. 同名键在别处是计数/概率（today.counts.qzone: 1、gate_chance.group_at: 1.0），
   小数字原样往返，不转成 1970 年、也不报"裸数字"。
3. 内存里已是合法 epoch 秒的浮点被二次 ts_in（并发写盘交叉）时幂等返回，
   不刷屏也不归零（否则待回复队列的时间戳会丢）。
"""
import os
import sys
import tempfile

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

from core.framework import storage as st  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测时间往返():
    # 用真实 DATA_DIR 下的临时文件，_is_state_file 才生效
    target_dir = os.path.join(st.DATA_DIR, "配置", "自动维护")
    os.makedirs(target_dir, exist_ok=True)
    p = os.path.join(target_dir, "_探针时间往返.yaml")
    try:
        epoch = 1798373469.5
        readable = st.ts_out(epoch)
        是(readable == "2026-12-27 10:11:09" or len(readable) == 19,
           "epoch 应转成可读时间：%r" % readable)
        是(abs(st.ts_in(readable) - int(epoch)) < 2, "可读时间应转回浮点秒")

        # 落盘 → 读回 → 再落盘，时间键 + 同名计数键共存
        doc = {"qzone": epoch, "上次提炼": 1798572505.6,
               "today": {"counts": {"qzone": 1, "qzone_browse": 2}},
               "gate_chance": {"group_at": 1.0}}
        st.yaml_dump(p, doc)
        text = open(p, encoding="utf-8").read()
        是("1798373469" not in text and "1798572505" not in text,
           "磁盘上不该留裸 epoch")
        是("counts:" in text and "qzone: 1" in text,
           "同名计数键应保持整数")
        back = st.yaml_load(p)
        是(abs(float(back["qzone"]) - int(epoch)) < 2, "时间键读回应是浮点秒")
        是(back["today"]["counts"]["qzone"] == 1, "计数键读回应是 1")
        是(back["gate_chance"]["group_at"] == 1.0, "概率键读回应是 1.0")

        # 内存 epoch 浮点二次 ts_in：幂等、不归零
        是(abs(st.ts_in(1798574625.0) - 1798574625.0) < 0.01,
           "合法 epoch 二次转换应幂等返回")
        是(st.ts_in(0.0) == 0.0, "0 应保持 0")
        是(st.ts_out(0.0) == 0, "0 写盘仍是 0")
        是(st.ts_out(1) == 1, "小数字写盘原样返回")
    finally:
        if os.path.exists(p):
            os.remove(p)


if __name__ == "__main__":
    测时间往返()
    print("PASS —— 测试时间往返 全绿，共 %d 断言" % 断言数[0])
