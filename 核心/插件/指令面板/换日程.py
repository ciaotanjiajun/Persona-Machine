#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「换日程」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="换日程", 作者="伊蕾娜", 简介="重排今天日程", 版本="1.0", 优先级=10)
class 换日程(插件):
    @on_command("换日程")
    def 换日程(self, ctx):
        return self._跑(ctx)

    def _跑(self, ctx):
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
        send_notice(mtype, target_id,
                 _voice("", _title("🔄", "换日程", time.strftime("%m-%d %H:%M"))
                        + "\n" + 脑.schedule_text(force_new=True)))
        return {"已处理": True}
