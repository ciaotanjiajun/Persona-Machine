#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「帮助/菜单/指令」指令 —— 显示指令表。"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="帮助", 作者="伊蕾娜", 简介="显示指令表", 版本="1.0", 优先级=10)
class 帮助(插件):
    @on_command("帮助")
    def 帮助(self, ctx):
        return self._菜单(ctx, "帮助")

    @on_command("菜单")
    def 菜单(self, ctx):
        return self._菜单(ctx, "菜单")

    @on_command("指令")
    def 指令(self, ctx):
        return self._菜单(ctx, "指令")

    def _菜单(self, ctx, cmd):
        import 核心.框架.对话大脑 as 脑
        log = 脑.log
        mtype = ctx.mtype
        target_id = ctx.target_id or (ctx.gid or ctx.uid)
        try:
            from 核心.框架.指令解析 import menu_text
            if ctx.is_owner:
                脑.send_notice(mtype, target_id, menu_text())
            else:
                脑.send_notice(mtype, target_id, "🎀 我只听主人的，指令表不外借。")
        except Exception as e:                        # noqa: BLE001
            log("[指令] 菜单渲染失败: %s" % e)
        return {"已处理": True}     # 短路，不再走 LLM
