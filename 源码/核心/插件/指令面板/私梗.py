#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「私梗」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.钩子 import on_command


class 私梗(插件):
    @on_command("她的私梗")
    def 指令0(self, ctx):
        return self._run(ctx, "她的私梗")

    @on_command("私梗")
    def 指令1(self, ctx):
        return self._run(ctx, "私梗")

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
        try:
            from 核心.框架.扩展接口 import 模块 as _扩展模块_36
            own_report = getattr(_扩展模块_36('网络梗库'), 'own_report')
            send_notice(mtype, target_id, own_report())
        except Exception as e:
            log("[梗百科] 私梗清单失败: %s" % e)
            send_notice(mtype, target_id, "📚 私梗读不出来：%s" % e)
        return {"已处理": True}
