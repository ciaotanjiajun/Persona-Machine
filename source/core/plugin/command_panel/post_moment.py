#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「发说说」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 发说说(插件):
    @on_command("发说说", 敏感=True)
    def c_5103(self, ctx):
        return self._跑(ctx, "发说说")

    @on_command("说说", 敏感=True)
    def c_2019(self, ctx):
        return self._跑(ctx, "说说")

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
        if not is_owner:
            # 非主人不发说说，但也不吞话——跟老内置分支一样放给 LLM 接一句
            return None
        value = ctx.cmd[len(指令名):].strip(" :：")
        if not value:
            send_notice(mtype, target_id, _title("📝", "发说说") + "\n" + "没说要写什么。")
            return {"已处理": True}
        ok, info = 脑.post_qzone(value, routine=True)
        out = ("已发说说：%s" % info) if ok else ("说说没发出去：%s" % info)
        send_notice(mtype, target_id, out)
        return {"已处理": True}
