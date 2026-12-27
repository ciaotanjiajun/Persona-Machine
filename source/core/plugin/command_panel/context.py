#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「上下文」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 上下文(插件):
    @on_command("上下文")
    def 上下文(self, ctx):
        return self._跑(ctx)

    @on_command("上下文用量")
    def 上下文用量(self, ctx):
        return self._跑(ctx)

    @on_command("用量")
    def 用量(self, ctx):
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
        if not is_owner:
            return {"已处理": True}
        try:
            from core.framework.extension_api import 模块 as _扩展模块_42
            context_usage = getattr(_扩展模块_42('记忆学习'), 'context_usage')
            u = context_usage()
            window = u.get("模型上限") or 0
            used = u.get("总字数") or 0
            warn = u.get("压缩阈值", 0.8)
            pct = ("%.2f" % (used * 100.0 / window)).rstrip("0").rstrip(".") if window else "0"
            send_notice(mtype, target_id,
                      _title("📈", "上下文用量") + "\n"
                      + "已用 %s 字 ≈ %s token，占上限 %s 的 %s%%\n到 %s 也就是八成时开始自动压缩"
                      % ("{:,}".format(used), "{:,}".format(used), "{:,}".format(window), pct,
                         "{:,}".format(int(window * warn))))
        except Exception as e:
            log("[上下文] 查询失败: %s" % e)
        return {"已处理": True}
