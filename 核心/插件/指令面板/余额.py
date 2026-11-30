#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「余额」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="余额", 作者="伊蕾娜", 简介="查 DeepSeek 余额", 版本="1.0", 优先级=10)
class 余额(插件):
    @on_command("余额")
    def 余额(self, ctx):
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
        info, err = 脑.deepseek_balance()
        if err:
            send_notice(mtype, target_id,
                     _voice("主人想查 DeepSeek 账户余额，但查询失败了，原因是「%s」。用一句话说一声。" % err))
        else:
            send_notice(mtype, target_id,
                     _voice("主人想查 DeepSeek 账户余额，数字附在后面。用一句话起个头。",
                            "余额 %s %s\n其中充值 %s，赠送 %s\n账户可用：%s"
                            % (info["total"], info["currency"], info["topped"], info["granted"],
                               "是" if info["available"] else "否（已欠费）")))
        return {"已处理": True}
