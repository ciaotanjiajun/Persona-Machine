#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「记忆」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="记忆", 作者="伊蕾娜", 简介="看对他的记忆", 版本="1.0", 优先级=10)
class 记忆(插件):
    @on_command("记忆")
    def 记忆(self, ctx):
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
        items = 脑.MEMORY.get(uid) or []
        if not items:
            send_notice(mtype, target_id, _voice("老主顾想看你对他的记忆，可你一条都没记。用一句话应一声。"))
            return {"已处理": True}
        cap = int(cfg_get("记忆学习.memory_max_per_user"))
        recent = sorted(items, key=lambda x: float(x.get("last_used") or 0))[:]
        cap_text = ("上限 %d" % cap) if cap else "不限条数"
        lines = ["共 %d 条，%s，这里列最近提过的 %d 条：" % (len(items), cap_text, len(recent))]
        for i, it in enumerate(recent, 1):
            age = (time.time() - float(it.get("last_used") or 0)) / 86400
            lines.append("%d. %s（%.0f 天前提过）" % (i, it["text"], age))
        send_notice(mtype, target_id,
                  _voice("老主顾要看你对他的记忆，一共 %d 条，清单附在后面。用一句话起个头。" % len(items),
                         _title("🧠", "记忆", "%d 条" % len(items)) + "\n" + "\n".join(lines)))
        return {"已处理": True}
