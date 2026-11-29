#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「插件」指令 —— 查看/启用/停用/热重载插件（仅主人）。

插件管理的命令行入口（面板界面之前先能用命令管）：
    插件          列出所有插件（名/版本/启用/简介）
    插件 启用 X   启用插件 X
    插件 停用 X   停用插件 X（调度时跳过，不删代码）
    插件 重载 X   热重载插件 X（改完 .py 不用重启进程）
    插件 重载     热重载全部插件
"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="插件管理", 作者="伊蕾娜", 简介="查看/启停/热重载插件", 版本="1.0", 优先级=10)
class 插件管理(插件):
    @on_command("插件")
    def 插件(self, ctx):
        import 核心.框架.对话大脑 as 脑
        log = 脑.log
        mtype = ctx.mtype
        target_id = ctx.target_id or (ctx.gid or ctx.uid)
        if not getattr(ctx, "is_owner", False):
            log("[权限] 非主人 %s 发了插件管理指令，已忽略" % ctx.uid)
            return {"已处理": True}

        # 参数：「插件 <动作> <名字>」或「插件」列全部
        全文 = (getattr(ctx, "cmd", "") or "").strip()
        正文 = 全文[2:].strip() if 全文.startswith("插件") else 全文
        部 = 正文.split(None, 1)
        动作 = 部[0] if 部 else ""
        名字 = 部[1].strip() if len(部) > 1 else ""

        from 核心.框架.插件加载器 import 取加载器
        加载器 = 取加载器()
        self.API = self.API or getattr(加载器, "API", None)

        def 回(文本):
            脑.send_notice(mtype, target_id, 文本)

        if not 动作:
            表 = 加载器.插件表()
            行 = ["📦 共 %d 个插件：" % len(表)]
            for p in 表:
                灯 = "🟢" if p["启用"] else "⚫"
                行.append("%s %s v%s · %s" % (灯, p["名"], p["版本"] or "?", p["简介"] or ""))
            行.append("\n（启用/停用/重载：插件 启用 X）")
            回("\n".join(行))
            return {"已处理": True}

        if 动作 in ("启用", "停用") and 名字:
            ok = 加载器.启用(名字) if 动作 == "启用" else 加载器.停用(名字)
            回(("✅ 已%s「%s」" % (动作, 名字)) if ok else ("❓ 没找到插件「%s」" % 名字))
            return {"已处理": True}

        if 动作 == "重载":
            if not 名字:
                n = 加载器.重载全部()
                回("🔄 热重载了 %d 个插件。" % n)
            else:
                ok = 加载器.重载(名字)
                回(("🔄 已热重载「%s」" % 名字) if ok else ("❓ 重载失败/没找到「%s」" % 名字))
            return {"已处理": True}

        回("用法：插件 [启用|停用|重载] [名字]（不带参数列全部）")
        return {"已处理": True}
