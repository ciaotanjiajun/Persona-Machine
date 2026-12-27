#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「记住」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 记住(插件):
    @on_command("记住")
    def c_368(self, ctx):
        return self._跑(ctx, "记住")

    def _跑(self, ctx, 指令名):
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
        fact = ctx.cmd[len(指令名):].strip(" :：，,")
        if not fact:
            send_notice(mtype, target_id, _title("📌", "记住") + "\n" + "没说要记什么。")
            return {"已处理": True}
        n = 脑.add_memory(uid, fact)
        if n > 0:
            log("[记忆] %s -> %s" % (uid, fact))
            send_notice(mtype, target_id, _title("📌", "记住") + "\n" + ("记下了，这是第 %d 条。" % n))
        elif n == -1:
            send_notice(mtype, target_id, _title("📌", "记住") + "\n" + "这条记过了。")
        else:
            send_notice(mtype, target_id, "没记成。")
        return {"已处理": True}
