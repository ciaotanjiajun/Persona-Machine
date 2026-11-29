#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「看经验」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="看经验", 作者="伊蕾娜", 简介="看攒下的经验", 版本="1.0", 优先级=10)
class 看经验(插件):
    @on_command("/教")
    def 指令0(self, ctx):
        return self._run(ctx, "/教")

    @on_command("#教")
    def 指令1(self, ctx):
        return self._run(ctx, "#教")

    @on_command("／教")
    def 指令2(self, ctx):
        return self._run(ctx, "／教")

    def _run(self, ctx, 指令名):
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
        lessons = 脑.load_lessons()
        if not lessons:
            send_notice(mtype, target_id, _voice("老主顾想看你还学了什么，可你现在一条经验都没有。用一句话应一声。"))
            return {"已处理": True}
        lines = ["%d. %s" % (i + 1, x) for i, x in enumerate(lessons)]
        head = _voice("老主顾想看你现在攒下的经验，一共 %d 条，清单附在后面。用一句话起个头。" % len(lessons))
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
