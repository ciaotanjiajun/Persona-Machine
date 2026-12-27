#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「看经验」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 看经验(插件):
    @on_command("/teach")
    def 指令0(self, ctx):
        return self._run(ctx, "/teach")

    @on_command("#教")
    def 指令1(self, ctx):
        return self._run(ctx, "#教")

    @on_command("／教")
    def 指令2(self, ctx):
        return self._run(ctx, "／教")

    def _run(self, ctx, 指令名):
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
        rows = 脑.load_lesson_rows()
        if not rows:
            send_notice(mtype, target_id, _title("📚", "经验") + "\n" + "现在一条经验都没有。")
            return {"已处理": True}
        lines = []
        for i, x in enumerate(rows, 1):
            src = str(x.get("source") or "").strip()
            lines.append("%d. %s%s" % (i, x.get("text") or "",
                                       ("（%s）" % src) if src else ""))
        head = _title("📚", "经验", "%d 条" % len(rows))
        send_notice(mtype, target_id, head)
        _buf = ""
        for ln in lines:
            if len(_buf) + len(ln) + 1 > 1200:
                send_notice(mtype, target_id, _buf)
                _buf = ""
            _buf += ln + "\n"
        if _buf.strip():
            send_notice(mtype, target_id, _buf)
        return {"已处理": True}
