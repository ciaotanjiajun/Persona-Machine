#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「更新梗库」指令。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="更新梗库", 作者="伊蕾娜", 简介="拉新梗词库", 版本="1.0", 优先级=10)
class 更新梗库(插件):
    @on_command("更新梗库")
    def 指令0(self, ctx):
        return self._run(ctx, "更新梗库")

    @on_command("更新梗词典")
    def 指令1(self, ctx):
        return self._run(ctx, "更新梗词典")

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
        import threading
        if not is_owner:
            send_notice(mtype, target_id, "🔒 这个只有主人能开。")
            return {"已处理": True}
        send_notice(mtype, target_id, "📚 去拉新词库了，十几兆，稍等。")
        def _upd():
            try:
                from 核心.插件.网络梗库.网络梗库 import update_db
                ok, msg = update_db()
                from 核心.框架.配置加载 import 主人号 as _主号
                号 = _主号(脑.平台() if callable(getattr(脑, "平台", None)) else "")
                脑.send_text("private", 号 or str((脑.CFG.get("owners") or [""])[0]),
                          ("📚 " if ok else "📚 没成：") + msg)
            except Exception as e:
                log("[梗百科] 更新失败: %s" % e)
        threading.Thread(target=_upd, daemon=True, name="meme-update").start()
        return {"已处理": True}
