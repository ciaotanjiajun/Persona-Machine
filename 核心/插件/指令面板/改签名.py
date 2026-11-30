#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「改签名」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="改签名", 作者="伊蕾娜", 简介="改 QQ 签名", 版本="1.0", 优先级=10)
class 改签名(插件):
    @on_command("改签名")
    def c_821(self, ctx):
        return self._跑(ctx, "改签名")

    @on_command("签名")
    def c_3303(self, ctx):
        return self._跑(ctx, "签名")

    def _跑(self, ctx, 指令名):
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
        if not is_owner:
            return {"已处理": True}
        value = ctx.cmd[len(指令名):].strip(" :：")
        if not value:
            send_notice(mtype, target_id, _voice("主人让你改签名，但没说要改成什么。用一句话让他说清楚。"))
            return {"已处理": True}
        ok, info = 脑.set_signature(value)
        if ok:
            out = _voice("主人让你把签名改成「%s」，你改好了。用一句话应一声。" % info)
        else:
            out = _voice("主人让你改签名，但没改成，原因是「%s」。用一句话告诉他。" % info)
        send_notice(mtype, target_id, out)
        return {"已处理": True}
