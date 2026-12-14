# -*- coding: utf-8 -*-
"""指令插件包 —— 每个指令一个 @on_command 钩子插件。

这些原来散在 handle_message（现 对话流程.阶段_指令处理）的 `if cmd in (...)`
分支里，现在抽成可插拔的钩子插件：@on_command("指令名")，元数据在 plugin.json 里声明。
"""
