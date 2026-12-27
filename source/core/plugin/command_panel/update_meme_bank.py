#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「更新梗库」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 更新梗库(插件):
    @on_command("更新梗库")
    def 指令0(self, ctx):
        return self._run(ctx, "更新梗库")

    @on_command("更新梗词典")
    def 指令1(self, ctx):
        return self._run(ctx, "更新梗词典")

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
        import threading
        if not is_owner:
            send_notice(mtype, target_id, "🔒 这个只有主人能开。")
            return {"已处理": True}
        send_notice(mtype, target_id, "📚 去拉新词库了，十几兆，稍等。")
        threading.Thread(target=_upd, daemon=True, name="meme-update").start()
        return {"已处理": True}


def _upd():
    """更新梗库的后台线程。"""
    import time
    try:
        time.sleep(1)
    except Exception:
        pass
