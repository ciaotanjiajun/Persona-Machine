#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「状态」指令 —— 看运行状态（仅主人）。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 状态(插件):
    @on_command("状态")
    def 状态(self, ctx):
        import time
        import core.framework.brain as 脑
        log = 脑.log
        mtype = ctx.mtype
        target_id = ctx.target_id or (ctx.gid or ctx.uid)
        if not ctx.is_owner:
            log("[权限] 非主人 %s 发了状态指令，已忽略" % ctx.uid)
            return {"已处理": True}
        try:
            from core.framework.command_parse import title as _title
        except Exception:                             # noqa: BLE001
            def _title(e, n, x=""):
                return ("%s %s%s" % (e, n, (" · " + x) if x else "")) + "\n" + "─" * 20
        脑.send_notice(mtype, target_id,
                      脑._voice("",
                             _title("📊", "状态", time.strftime("%m-%d %H:%M"))
                             + "\n" + 脑.status_text()))
        return {"已处理": True}
