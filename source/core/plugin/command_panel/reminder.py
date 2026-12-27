#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「提醒」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 提醒(插件):
    @on_command("提醒")
    def 提醒(self, ctx):
        return self._跑(ctx, "提醒")

    def _跑(self, ctx, 指令名):
        import time
        import core.framework.brain as 脑
        mtype = ctx.mtype
        target_id = ctx.target_id or (ctx.gid or ctx.uid)
        uid = ctx.uid
        send_notice = 脑.send_notice
        arg = ctx.cmd[len(指令名):].strip(" :：")
        when, rest = 脑.parse_when(arg)
        if not when or not rest:
            send_notice(mtype, target_id,
                      "格式没写对。写法：/提醒 18:30 吃饭、/提醒 +30m 喝水、"
                      "/提醒 2026-10-30 09:00 开会。")
            return {"已处理": True}
        脑.add_reminder(uid, when, rest)
        send_notice(mtype, target_id,
                  "记下了：%s %s"
                  % (time.strftime("%m-%d %H:%M", time.localtime(when)), rest))
        return {"已处理": True}
