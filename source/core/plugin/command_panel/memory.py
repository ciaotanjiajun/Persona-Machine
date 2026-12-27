#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「记忆」指令。"""
from core.framework.plugin_base import 插件
from core.framework.hook import on_command


class 记忆(插件):
    @on_command("记忆")
    def 记忆(self, ctx):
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
        items = 脑.取记忆().get(uid) or []
        if not items:
            send_notice(mtype, target_id, _title("🧠", "记忆") + "\n" + "一条都没记。")
            return {"已处理": True}
        cap = int(cfg_get("记忆学习.memory_max_per_user"))
        recent = sorted(items, key=lambda x: float(x.get("last_used") or 0))[:]
        cap_text = ("上限 %d" % cap) if cap else "不限条数"
        lines = ["共 %d 条，%s，这里列最近提过的 %d 条：" % (len(items), cap_text, len(recent))]
        for i, it in enumerate(recent, 1):
            age = (time.time() - float(it.get("last_used") or 0)) / 86400
            lines.append("%d. %s（%.0f 天前提过）" % (i, it["text"], age))
        send_notice(mtype, target_id,
                  _voice("", _title("🧠", "记忆", "%d 条" % len(items)) + "\n" + "\n".join(lines)))
        return {"已处理": True}
