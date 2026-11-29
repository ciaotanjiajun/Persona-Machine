#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「提醒」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="提醒", 作者="伊蕾娜", 简介="设一个提醒", 版本="1.0", 优先级=10)
class 提醒(插件):
    @on_command("提醒")
    def 提醒(self, ctx):
        return self._跑(ctx, "提醒")

    def _跑(self, ctx, 指令名):
        import time
        import 核心.框架.对话大脑 as 脑
        mtype = ctx.mtype
        target_id = ctx.target_id or (ctx.gid or ctx.uid)
        uid = ctx.uid
        send_notice = 脑.send_notice
        _voice = 脑._voice
        arg = ctx.cmd[len(指令名):].strip(" :：")
        when, rest = 脑.parse_when(arg)
        if not when or not rest:
            send_notice(mtype, target_id,
                      _voice("老主顾想设个提醒，但格式没写对。用一句话告诉他可以这样写："
                             "/提醒 18:30 吃饭、/提醒 +30m 喝水、/提醒 2026-10-30 09:00 开会。"))
            return {"已处理": True}
        脑.add_reminder(uid, when, rest)
        send_notice(mtype, target_id,
                  _voice("老主顾让你在 %s 提醒他「%s」，你记下了。用一句话应一声。"
                         % (time.strftime("%m-%d %H:%M", time.localtime(when)), rest)))
        return {"已处理": True}
