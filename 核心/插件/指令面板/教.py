#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「教」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="教", 作者="伊蕾娜", 简介="教一条经验", 版本="1.0", 优先级=10)
class 教(插件):
    @on_command("教 ")
    def 指令0(self, ctx):
        return self._run(ctx, "教 ")

    @on_command("教：")
    def 指令1(self, ctx):
        return self._run(ctx, "教：")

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
        body = ctx.cmd[len(指令名):].strip(" :：，,")
        n, dup = 脑.add_lesson(body)
        if dup:
            instr = "老主顾又教了你一条你早就会的经验。用一句话应一声，别显得不耐烦也别啰嗦。"
        elif n:
            instr = "你把这条收进了自己的经验里，现在攒着第 %d 条；它跟别的经验一样，以后能不能站住，看它被印证还是被推翻。用一句话应一声。" % n
        else:
            instr = "老主顾想塞给你一条经验，但没塞成（太空或没内容）。用一句话说清没成。"
        send_notice(mtype, target_id, _voice(instr))
        return {"已处理": True}
