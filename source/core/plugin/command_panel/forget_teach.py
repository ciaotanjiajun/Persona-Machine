#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「忘教」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 忘教(插件):
    @on_command("忘教 ", 敏感=True)
    def c_6494(self, ctx):
        return self._跑(ctx, "忘教 ")

    @on_command("忘教：", 敏感=True)
    def c_9878(self, ctx):
        return self._跑(ctx, "忘教：")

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
        arg = ctx.cmd[len(指令名):].strip()
        if not arg.isdigit():
            send_notice(mtype, target_id, _title("🗑️", "忘教") + "\n" + "没给序号，写法是 /忘教 序号。")
            return {"已处理": True}
        item = 脑.drop_lesson(int(arg))
        if item:
            send_notice(mtype, target_id, "删了：%s" % item)
        else:
            send_notice(mtype, target_id, "没有第 %s 条。" % arg)
        return {"已处理": True}
