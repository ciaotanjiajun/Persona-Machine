#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「示范」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="示范", 作者="伊蕾娜", 简介="收下一个例子", 版本="1.0", 优先级=10)
class 示范(插件):
    @on_command("示范 ")
    def c_6243(self, ctx):
        return self._跑(ctx, "示范 ")

    @on_command("示范：")
    def c_2296(self, ctx):
        return self._跑(ctx, "示范：")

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
        body = ctx.cmd[len(指令名):].strip(" :：，,")
        ok = 脑.record_expectation(body, "来自 %s" % uid)
        instr = ("你收下了一个例子，攒进样本里，下次总结时跟别人的话一起看，不是什么标准答案。用一句话应一声。"
                 if ok else "老主顾发了 /示范 但没说清要示范什么。用一句话让他说明白。")
        send_notice(mtype, target_id, _voice(instr))
        return {"已处理": True}
