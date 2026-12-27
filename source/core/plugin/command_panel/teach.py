#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「教」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 教(插件):
    @on_command("教 ")
    def 指令0(self, ctx):
        return self._run(ctx, "教 ")

    @on_command("教：")
    def 指令1(self, ctx):
        return self._run(ctx, "教：")

    def _run(self, ctx, 指令名):
        import time
        import core.framework.brain as 脑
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
            from core.framework.command_parse import title as _title
        except Exception:
            def _title(e, n, x=""):
                return (e + " " + n + ((" · " + x) if x else "")) + "\n" + "─" * 20
        _ = (time, log, cfg_get, key, is_owner, _voice, _title)   # 模板共享解包，各指令按需用
        body = ctx.cmd[len(指令名):].strip(" :：，,")
        n, dup = 脑.add_lesson(body, source="教")   # source=教：主人亲口教的，出处可查可撤
        if dup:
            send_notice(mtype, target_id, _title("🎓", "教") + "\n" + "这条早就会了。")
        elif n:
            send_notice(mtype, target_id, _title("🎓", "教") + "\n" + ("收下了，现在攒着第 %d 条。" % n))
        else:
            send_notice(mtype, target_id, _title("🎓", "教") + "\n" + "太空或没内容，没收。")
        return {"已处理": True}
