#!/usr/bin/env python3
"""把 机器/控制台/前端/统一.js 内联进**本项目**的 控制台/index.html。

为什么不走 /assets/ 外链：面板 服务.py 的静态白名单是**代码里的字面量表**，
加一条就要重启控制台。index.html 是每次请求现读现发的，内联进去改完刷新就生效。

两个控制台现在是两个独立项目，各自带一份 统一.js 和一份本脚本：
这条只改 机器 自己的页面，不会去动 连接/ 那边一个字。

用法：
    python3 机器/控制台/前端/同步统一.py          # 同步
    python3 机器/控制台/前端/同步统一.py --查      # 只查是不是已经是最新的
"""
import io
import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))          # 机器/控制台/前端
控制台 = os.path.dirname(本层)                              # 机器/控制台
源 = os.path.join(本层, "统一.js")

页们 = [os.path.join(控制台, "index.html")]

起 = "<!-- 统一前端层：开始（由本项目自己的 同步统一.py 从 统一.js 生成，别手改这一段） -->"
止 = "<!-- 统一前端层：结束 -->"
外链 = '<script src="/assets/统一.js"></script>'
旧起们 = (
    "<!-- 统一前端层：开始（由 连接/共享/同步统一.py 从 连接/共享/统一.js 生成，别手改这一段） -->",
)


def 块(正文):
    return "%s\n<script>\n%s\n</script>\n%s" % (起, 正文.rstrip("\n"), 止)


def main():
    查 = "--查" in sys.argv
    with io.open(源, encoding="utf-8") as f:
        正文 = f.read()
    新块 = 块(正文)
    坏 = 0
    for 页 in 页们:
        with io.open(页, encoding="utf-8") as f:
            文 = f.read()
        原文 = 文
        for 旧 in 旧起们:                     # 老标记先换成新的，免得对不上
            文 = 文.replace(旧, 起)
        if 起 in 文 and 止 in 文:
            头 = 文.split(起, 1)[0]
            尾 = 文.split(止, 1)[1]
            目标 = 头 + 新块 + 尾
        elif 外链 in 文:
            目标 = 文.replace(外链, 新块, 1)
        else:
            坏 += 1
            print("!! %s 里找不到标记，也没有外链，跳过" % 页)
            continue
        if 目标 == 原文:
            print("=  %s 已经是最新" % 页)
            continue
        if 查:
            坏 += 1
            print("*  %s 需要同步" % 页)
            continue
        with io.open(页, "w", encoding="utf-8") as f:
            f.write(目标)
        print("+  %s 已同步（%d 字节）" % (页, len(新块)))
    return 1 if 坏 else 0


if __name__ == "__main__":
    sys.exit(main())
