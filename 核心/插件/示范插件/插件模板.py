# 插件模板 | 复制这个文件改成你的插件
# 装法：改名成 你的插件.py，丢进 ~/.persona-plugins/，重启或「插件」指令热重载即生效
# 说明：见同目录 插件开发.md

from 核心.框架.插件基类 import 插件
from 核心.框架.插件注册 import 注册插件
from 核心.框架.钩子 import on_command, on_message, on_event


@注册插件(名="插件模板", 简介="示例插件：一个指令 + 一条消息钩子 + 一个事件钩子", 作者="你", 版本="1.0")
class 插件模板(插件):

    # 装载时跑一次（初始化）
    def 当载入(self):
        self.API.日志("插件模板 装好了")
        self.计数 = 0

    # 卸载时跑一次（清理）
    def 当卸载(self):
        self.API.日志("插件模板 卸载了")

    # ── 指令钩子：用户发「你好 xxx」触发 ──
    @on_command("你好")
    def 打招呼(self, ctx, 参数):
        谁 = ctx.nickname or "你"
        self.计数 += 1
        return {"回复": "你好呀 %s！（我被打过招呼 %d 次）" % (谁, self.计数)}

    # ── 消息钩子：每条消息都过；返回 None 不接，返回 dict 短路 ──
    @on_message
    def 关键词(self, ctx):
        文本 = str(ctx.text or "")
        if "自定义动作" in 文本:
            return {"回复": "这事儿我插件接了！"}
        return None   # 不接，交给下一个插件 / 基础对话

    # ── 事件钩子：非消息事件（戳一戳/入群/通知…）──
    # 平台专属字段（sub_type/notice_type…）从 ctx.事件 原始事件取
    @on_event("notice")
    def 被戳(self, ctx):
        if (ctx.事件 or {}).get("sub_type") == "poke":
            self.API.发文本(ctx, "别戳我，我在忙")
        return None

    # ── 用框架能力（可选）：按名取，取不到就降级 ──
    @on_command("搜一下")
    def 搜索(self, ctx, 参数):
        from 核心.框架.能力 import 取能力
        搜 = 取能力("网络.search")
        if not 搜:
            return {"回复": "搜索能力没装"}
        结果 = 搜(参数 or "今天天气")
        首条 = (结果[0].get("title") if 结果 else "没搜到")
        return {"回复": "搜到：%s" % 首条}

    # ── 用密钥（可选）：按功能名取，不用管密钥存哪 ──
    # 需要密钥的功能（调第三方接口、生图、搜索…）按名取这把钩子，
    # 不用翻源码找 key 塞在哪个字段。名字认 生图/搜索/对话，或直接写
    # 密钥配置.yaml 里的字段名（自定义 key）。没配返回空串，记得自己兜。
    @on_command("查密钥")
    def 查密钥(self, ctx, 参数):
        from 核心.框架.密钥 import 取密钥
        名 = (参数 or "生图").strip()
        key = 取密钥(名)
        # 只报「配没配」，别把真 key 发出去
        return {"回复": "「%s」那把密钥%s" % (名, "配了" if key else "没配")}
