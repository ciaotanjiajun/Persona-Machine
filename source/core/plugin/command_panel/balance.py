#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「余额」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 余额(插件):
    @on_command("余额")
    def 余额(self, ctx):
        return self._跑(ctx)

    def _跑(self, ctx):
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
        info, err = 脑.llm_balance()
        if err:
            send_notice(mtype, target_id,
                     "余额查不到：%s" % err)
        else:
            send_notice(mtype, target_id,
                     _voice("", _title("💰", "余额")
                            + "\n余额 %s %s\n其中充值 %s，赠送 %s\n账户可用：%s"
                            % (info["total"], info["currency"], info["topped"], info["granted"],
                               "是" if info["available"] else "否（已欠费）")))
        return {"已处理": True}
