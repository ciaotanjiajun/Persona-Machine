#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「重置对话」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="重置对话", 作者="伊蕾娜", 简介="清空这段对话记忆", 版本="1.0", 优先级=10)
class 重置对话(插件):
    @on_command("重置对话")
    def 指令0(self, ctx):
        return self._run(ctx, "重置对话")

    @on_command("清空对话")
    def 指令1(self, ctx):
        return self._run(ctx, "清空对话")

    def _run(self, ctx, 指令名):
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
        脑.maybe_write_diary(key, uid, list(脑.get_history(key)), "reset", force=True)
        脑.reset_history(key)
        if is_owner:
            instr = "主人让你把这段对话的记忆清空，你照做了，还有点嫌他费你脑子。用一句话傲娇地应一声，让他重新说。"
        else:
            instr = "老主顾让你把这段对话的记忆清空，你照做了。用一句话说句重新开始。"
        send_notice(mtype, target_id, _voice(instr))
        return {"已处理": True}
