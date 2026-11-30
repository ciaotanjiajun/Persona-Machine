#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「忘教」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="忘教", 作者="伊蕾娜", 简介="删一条经验", 版本="1.0", 优先级=10)
class 忘教(插件):
    @on_command("忘教 ")
    def c_6494(self, ctx):
        return self._跑(ctx, "忘教 ")

    @on_command("忘教：")
    def c_9878(self, ctx):
        return self._跑(ctx, "忘教：")

    def _跑(self, ctx, 指令名):
        import time
        import 核心.框架.对话大脑 as 脑
        log = 脑.log
        cfg_get = 脑.cfg_get
        mtype = ctx.mtype
        target_id = ctx.target_id or (ctx.gid or ctx.uid)
        uid = ctx.uid
        key = ctx.key or (mtype + ":" + str(ctx.gid or uid))
        is_owner = ctx.is_owner
        send_notice = 脑.send_notice
        _voice = 脑._voice
        try:
            from 核心.框架.指令解析 import title as _title
        except Exception:
            def _title(e, n, x=""):
                return (e + " " + n + ((" · " + x) if x else "")) + "\n" + "─" * 20
        _ = (time, log, cfg_get, key, is_owner, _voice, _title)   # 模板共享解包，各指令按需用
        arg = ctx.cmd[len(指令名):].strip()
        if not arg.isdigit():
            send_notice(mtype, target_id, _voice("老主顾想删一条经验，但没给序号。用一句话让他报个数。"))
            return {"已处理": True}
        item = 脑.drop_lesson(int(arg))
        if item:
            instr = "你按老主顾给的序号删掉了一条经验，删掉的是「%s」。用一句话应一声。" % item
        else:
            instr = "老主顾想删的经验没有第 %s 条。用一句话告诉他。" % arg
        send_notice(mtype, target_id, _voice(instr))
        return {"已处理": True}
