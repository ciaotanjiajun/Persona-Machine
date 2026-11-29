#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「api示范」指令 —— 演示插件 API 门面（self.API）怎么用。

这个插件故意**只用 self.API**，不 import 对话大脑 —— 证明写插件靠 API 就够，
不用摸底层。放这个文件到 核心/插件/示范/ 里，重启即加载。

用法：
    api示范        看无副作用的能力（发文本/通知/身份/存取）
    api示范 全     （仅主人）连有副作用的也演示（改签名/画图/戳一戳）
"""
from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command


@注册插件(名="API示范", 作者="伊蕾娜", 简介="演示插件 API 怎么用", 版本="1.0", 优先级=90)
class API示范(插件):
    @on_command("api示范")
    def 示范(self, ctx):
        API = self.API
        参数 = (getattr(ctx, "cmd", "") or "").strip()
        是全 = "全" in 参数

        # ---- 存取（无副作用）----
        次数 = (API.取("api示范.次数", 0) or 0) + 1
        API.存("api示范.次数", 次数)

        # ---- 身份（无副作用）----
        号 = API.自己QQ()
        昵 = API.自己昵称()

        if not 是全:
            API.发通知(ctx, (
                "🧪 插件 API 自检（第 %d 次）\n"
                "· 自己QQ：%s\n"
                "· 自己昵称：%s\n"
                "· 存取：已记到 %d\n"
                "· 发文本/发通知：你现在看到的就是\n"
                "（想看有副作用的：api示范 全）"
            ) % (次数, 号, 昵, 次数))
            return {"已处理": True}

        # ---- 全档：仅主人，演示有副作用的能力 ----
        if not getattr(ctx, "is_owner", False):
            API.发通知(ctx, "🔒 全档演示（改签名/画图/戳）只让主人开。")
            return {"已处理": True}
        API.发通知(ctx, "🧪 全档演示：下面会画一张图、戳一下。签名这类会影响对外的就不动了。")
        路径, 错 = API.画图("一只戴巫师帽的白色小猫，赛璐璐风")
        if 路径:
            API.发图片(ctx, 路径)
        else:
            API.发通知(ctx, "画图没成：%s" % 错)
        try:
            API.发戳一戳(ctx)
        except Exception as e:                        # noqa: BLE001
            API.日志("戳一戳失败: %s" % e, "错误")
        return {"已处理": True}
