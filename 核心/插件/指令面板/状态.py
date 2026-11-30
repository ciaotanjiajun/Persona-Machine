#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「状态」指令 —— 看运行状态（仅主人）。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="状态", 作者="伊蕾娜", 简介="看运行状态", 版本="1.0", 优先级=10)
class 状态(插件):
    @on_command("状态")
    def 状态(self, ctx):
        import time
        import 核心.框架.对话大脑 as 脑
        log = 脑.log
        mtype = ctx.mtype
        target_id = ctx.target_id or (ctx.gid or ctx.uid)
        if not ctx.is_owner:
            log("[权限] 非主人 %s 发了状态指令，已忽略" % ctx.uid)
            return {"已处理": True}
        try:
            from 核心.框架.指令解析 import title as _title
        except Exception:                             # noqa: BLE001
            def _title(e, n, x=""):
                return ("%s %s%s" % (e, n, (" · " + x) if x else "")) + "\n" + "─" * 20
        脑.send_notice(mtype, target_id,
                      脑._voice("主人想看你的运行状态，数字附在后面。用一句话起个头。",
                             _title("📊", "状态", time.strftime("%m-%d %H:%M"))
                             + "\n" + 脑.status_text()))
        return {"已处理": True}
