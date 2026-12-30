#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置名词 —— 配置文件里的键叫什么、中文该叫什么的**唯一一份**。

## 为什么要有这个文件

2026-11-24 之前，界面上那些中文标签是**从 yaml 注释里截出来的**：

    接口请求: 30           # OneBot 常规调用
                          ↑ 这段注释就被当成标签

于是有两类坏结果：
  1. 注释写长一点（「超过这个大小的图直接跳过、不下载 | 防大文件拖慢」），
     标签跟着变长，那一行跟旁边的值对不齐，甚至撑成三行；
  2. 只要有人改注释（注释本来是写给自己看的），界面文案就跟着变 ——
     **文案和注释被绑在一起了**，谁都不敢动。

所以拆开：注释继续写给人和机器人看，界面标签一律查这张表。
表里没有的键，界面上就照原样显示英文键（前端会把它摆成小号等宽的「原名」），
**绝不回头去读注释**。

## 查找顺序

    完整路径（`auto.qzone_comment.max_chars`）—— 同名字段不同意思时用这张
    末段键（`max_chars`）—— 绝大多数够用
    分组（顶层键）—— 给 <details> 那个组标题用

## 规矩

- 只写「名词」，别写句子：这里是标签，不是说明。
- 符号用 `|` 和「」；不用英文括号、不用波浪线。
- 什么时候加：新配置键进了 yaml，就在这三张表里挑一张添一行。
  没添也不报错，界面上显示原键 + 小号原名，一眼能看出漏了。
- 改名搬家的键（reply_* → 出话.*、rules.* → 各插件文件）按**新路径**写一行。
"""

# ---------------------------------------------------------------- 完整路径（优先）
路径名 = {
    # 模型 · 采样
    # 这一页的标签一律四个字（2026-11-26 用户：「我说了字数对齐」）：
    # 标签一样宽，右边那列原名才落在同一根竖线上。
    # 段名只有一种写法：`模型:`（模型配置.yaml 里那一段）。
    "模型.base_url": "接口地址",
    "模型.model": "模型名称",
    "模型.temperature": "采样温度",
    "模型.max_tokens": "回复上限",
    "模型.timeout": "超时秒数",
    "模型.thinking": "思考开关",
    "模型.quick_thinking": "判定思考",
    "模型.balance_url": "余额接口",
    "context_window_tokens": "窗口上限",
    "context_warn_ratio": "压缩阈值",
    "context_messages": "携带条数",
    "context_min_keep": "最少保留",
    "trigger_prefix": "触发前缀",
    "context_forget.relevance": "相关权重",
    "context_forget.recency": "新旧权重",
    "context_forget.info": "信息权重",
    "context_forget.protect_recent": "保护最近",
    # 连接 · 监听
    "listen_host": "监听地址",
    "listen_port": "监听端口",
    "listen_path": "回调路径",
    # 密钥
    "brain_key": "对话模型密钥",
    "image_key": "生图密钥",
    "voice_key": "语音模型密钥",
    "bilibili_sessdata": "B 站登录态",
    # 人设卡
    "persona": "人设正文",
    # 行为规则：同名不同意思的几条
    "group_enable": "群聊总开关",
    "group_at_only": "群里只 @ 才回",
    "group_memory": "群聊记忆",
    "concurrency": "同时处理几个会话",
    "weather_city": "天气城市",
    "memory_max_chars": "记忆字数上限",
    "memory_max_per_user": "记忆条数",
    # 图片
    "image.max_per_msg": "一条消息最多几张图",
    "image.ocr": "收到图认字",
    "image.ocr_max_per_msg": "每条最多识几张",
    "image.ocr_max_chars": "识字字数上限",
    "image.ocr_max_kb": "识字图片体积上限",
    "image.max_mb": "单张图体积上限",
    "image.inline_small_kb": "内嵌小图体积上限",
    "image.describe": "生成图片描述",
    "image.desc_model": "写描述用哪个模型",
    "image.desc_base_url": "看图接口地址",
    "image.desc_api_key": "看图接口密钥",
    "image.desc_max_tokens": "描述输出上限",
    "image.desc_chars": "描述字数",
    "image.desc_effort": "描述详略",
    "image.desc_timeout": "描述超时 秒",
    "image.desc_max_mb": "描述图片体积上限",
    # 生图
    "image_gen.base_url": "接口地址",
    "image_gen.model": "绘图模型",
    "image_gen.size": "出图尺寸",
    # 桌面
    "desktop.keep_alive": "常驻不关的应用",
    # 转发
    "forward.max_messages": "一次最多转几条",
    "forward.max_chars": "转发字数上限",
    # 备份
    "backup.every_hours": "备份间隔 小时",
    "backup.keep": "保留份数",
    "backup.include_media": "连媒体一起备",
    # 终端
    "shell.prefix": "命令前缀",
    "shell.timeout": "超时 秒",
    "shell.max_output": "输出上限",
    "shell.confirm_ttl": "确认有效期 秒",
    # 自主操作
    "agent.max_rounds": "最多几轮",
    # 路径
    "paths.downloads": "下载目录",
    # 主动行为
    "auto.plan_minutes": "规划间隔 分钟",
    "auto.qzone_browse.count": "每次看几条",
    "auto.qzone_browse.like_max_per_run": "单次点赞上限",
    "auto.qzone_browse.only_friends": "只看好友",
    "auto.qzone_browse.from_group_members": "从群成员里挑",
    "auto.qzone_browse.member_probe": "每群探几个成员",
    "auto.qzone_comment.count": "每次评几条",
    "auto.qzone_comment.max_chars": "评论字数上限",
    "auto.qzone_comment.from_group_members": "从群成员里挑",
    "auto.qzone_comment.member_probe": "每群探几个成员",
    "auto.profile_like.count_min": "每次最少点几个",
    "auto.profile_like.count_max": "每次最多点几个",
    "auto.profile_like.times_per_friend": "每位好友几次",
    "auto.profile_like.stop_on_limit": "到上限就停",
    "auto.profile_like.maximize": "冲上限模式",
    "auto.profile_like.recent_hours": "跳过最近点过的人 小时",
    "auto.profile_like.skip": "跳过名单",
    "auto.profile_like.groups": "从哪些群挑",
    "auto.profile_like.with_group_members": "含群成员",
    "auto.play.exclude": "排除名单",
    "auto.play.min_gap_minutes": "最短间隔 分钟",
    "auto.play.max_steps": "步数上限",
    "auto.play.min_steps": "步数下限",
    "auto.bili.min_gap_minutes": "最短间隔 分钟",
    "auto.bili.post_dynamic_p": "发动态概率",
    "auto.backlog.max_items": "条目上限",
    "auto.backlog.text_len": "每条摘录几字",
    "auto.daily_greet.targets": "问候谁",
    "auto.daily_greet.max_unanswered": "没回就不追几条",
    "auto.daily_greet.report_min_gap_minutes": "汇报最短间隔 分钟",
    # 自动记忆
    "auto_memory.every_turns": "每几轮记一次",
    "auto_memory.private_only": "只记私聊",
    # 群插话
    "group_interject.quiet_messages": "安静多少条才算冷场",
    "group_interject.quiet_minutes": "安静多少分钟算冷场",
    "group_interject.max_per_hour": "小时上限",
    "group_interject.at_follow_seconds": "被 @ 后跟进 秒",
    "group_interject.min_interval_seconds": "两句最短间隔 秒",
    "group_interject.at_min_interval_seconds": "被 @ 后最短间隔 秒",
    # 表情包
    "sticker.dir": "表情包目录",
    "sticker.collect": "自动收藏",
    "sticker.collect_max": "收藏上限",
    "sticker.collect_max_kb": "收集体积上限",
    "sticker.ask_model": "问模型挑哪张",
    "sticker.ask_gap": "询问间隔 条",
    "sticker.send_min_gap": "发送最短间隔 秒",
    "sticker.allow_group": "群里能发",
    "sticker.allow_private": "私聊能发",
    # 语音合成：框架自带，统一使用 OpenAI 兼容模型 TTS。
    "框架.voice.enable": "启用语音",
    "框架.voice.base_url": "接口地址",
    "框架.voice.model": "模型名称",
    "框架.voice.voice": "音色",
    "框架.voice.style": "风格提示",
    "框架.voice.format": "音频格式",
    "框架.voice.max_chars": "语音字数上限",
    "框架.voice.max_per_day": "每天最多几条",
    "框架.voice.allow_group": "群里能发",
    # 旧路径（还可能有别的地方拿相对路径查，留着不碍事）
    "voice.enable": "启用语音",
    "voice.base_url": "接口地址",
    "voice.model": "模型名称",
    "voice.voice": "音色",
    "voice.style": "风格提示",
    "voice.format": "音频格式",
    "voice.max_chars": "语音字数上限",
    "voice.max_per_day": "每天最多几条",
    "voice.allow_group": "群里能发",
    # 日记
    "diary.private_only": "只写私聊里的事",
    "diary.min_interval_minutes": "最短间隔 分钟",
    "diary.max_chars": "日记字数上限",
    "diary.inject_recent": "带进记忆几篇",
    "diary.keep": "保留份数",
    "diary.keep_days": "保留天数",
    "diary.every_messages": "每攒多少条写一篇",
    # 戳一戳
    "poke.back_cooldown_seconds": "回戳冷却 秒",
    "poke.random_cooldown_minutes": "随机戳间隔 分钟",
    "poke.only_friends": "只戳好友",
    "poke.groups": "随机戳哪些群",
    # 互动节制
    "interaction.auto_accept_friend": "自动同意好友",
    "interaction.cooldown_minutes": "对方不回就停 分钟",
    "interaction.burst_window_minutes": "连发窗口 分钟",
    "interaction.burst_limit": "窗口内最多几条",
    "interaction.mute_minutes": "被凶后静音 分钟",
    "interaction.nag_window_minutes": "催促窗口 分钟",
    "interaction.wind_down_rounds": "收尾轮次",
    "interaction.greet_skip_minutes": "刚问候过就别再问 分钟",
    "interaction.group_chat_window_minutes": "群聊活跃窗口 分钟",
    # 仲裁
    "arbiter.private_cold_minutes": "私聊冷场 分钟",
    "arbiter.group_hot_minutes": "群里多近算聊得正欢 分钟",
    "arbiter.private_hot_minutes": "私聊热聊 分钟",
    "arbiter.jealous_cooldown_minutes": "争宠冷却 分钟",
    "arbiter.jealous_burst": "争宠就多发几条",
    "arbiter.angry_minutes": "生气持续 分钟",
    "arbiter.recent_chat_minutes": "刚聊过算多近 分钟",
    "arbiter.active_lock_minutes": "主动开口后锁 分钟",
    # 外部工具
    "mcp.actions.open_app.server": "MCP 服务名",
    "mcp.actions.open_app.tool": "工具名",
    "mcp.actions.open_app.args.app_name": "应用名参数",
    # 学习
    "learning.interval_minutes": "学习间隔 分钟",
    "learning.min_samples": "攒够几条就总结",
    "learning.record_own": "也记自己说的话",
    # 看门狗（哑掉几分钟算哑，跟「要不要重启」是同一件事的两半）
    "watchdog.restart_qq": "QQ 哑了就重启它",
    "watchdog.quiet_minutes": "哑掉分钟",
    # 通用规则（通用规则.yaml 的 rules 段）
    "rules.constitution": "基本准则",
    "rules.group_tone": "群聊语气",
    "rules.low_chat": "低频聊天",
    "rules.modern_words": "现代用语",
    "rules.never_ai": "身份限制",
    "rules.play_apps": "娱乐应用",
    "rules.play_window": "娱乐时段",
    "rules.say_human": "自然表达",
    "rules.say_time": "时间表达",
    "rules.task_words": "任务用语",
    "rules.unknown_slang": "陌生用语",
    "rules.login_windows": "登录时段",
    "rules.desktop_exclude": "桌面排除项",
    "rules.privacy": "隐私规则",
    # 软件清单
    "apps": "应用列表",
    # 自我
    "self.panel_inject": "面板注入进提示词",
    "self.panel_max_chars": "面板字数",
    "self.public_require_confirm": "公开操作要确认",
    # B 站各项上限
    "auto.bili.上限.like": "点赞上限",
    "auto.bili.上限.coin": "投币上限",
    "auto.bili.上限.fav": "收藏上限",
    "auto.bili.上限.comment": "评论上限",
    "auto.bili.上限.danmaku": "弹幕上限",
    "auto.bili.上限.dynamic": "动态上限",
    "auto.bili.上限.dm": "私信上限",
    # 抖音各项上限
    "auto.douyin.上限.comment": "评论上限",
    "auto.douyin.上限.like": "点赞上限",
    "auto.douyin.上限.share": "分享上限",
    "auto.douyin.上限.frame": "看懂上限",
}

# ---------------------------------------------------------------- 末段键（主力）
# ---------------------------------------------------------------- 一条设置一个四字名
# 这一列字数不齐，右边那列「原名」就跟着参差（用户 2026-11-26：
# 「能不能统一字数，这里我说了很多遍了，还是 425 这样排」）。
# 单位不写进名字：名字四个字，单位交给这一条自己的注释和取值范围交代。
_四字名 = {
    "auto.plan_minutes": "规划间隔",
    "auto.signature.enable": "说说签名",
    "auto.play.exclude": "排除名单",
    "auto.play.min_gap_minutes": "最短间隔",
    "auto.play.max_steps": "步数上限",
    "auto.play.min_steps": "步数下限",
    "auto.backlog.max_items": "条目上限",
    "auto.backlog.text_len": "摘录字数",
    "weather_city": "天气城市",
    "owners": "主人名单",
    "private_whitelist": "私聊准入",
    "private_blacklist": "私聊禁入",
    "名单.owners": "主人名单",
    "名单.private_whitelist": "私聊准入",
    "名单.private_blacklist": "私聊禁入",
    "concurrency": "并发会话",
    "group_interject.chance": "插话概率",
    "interaction.auto_accept_friend": "自动同意",
    "interaction.cooldown_minutes": "不回就停",
    "interaction.burst_window_minutes": "连发窗口",
    "interaction.burst_limit": "窗口条数",
    "interaction.mute_minutes": "被凶静音",
    "interaction.nag_window_minutes": "催促窗口",
    "interaction.wind_down_rounds": "收尾轮次",
    "interaction.greet_skip_minutes": "问候冷却",
    "interaction.group_chat_window_minutes": "群聊窗口",
    "arbiter.private_cold_minutes": "私聊冷场",
    "arbiter.group_hot_minutes": "群里热聊",
    "arbiter.private_hot_minutes": "私聊热聊",
    "arbiter.jealous_cooldown_minutes": "争宠冷却",
    "arbiter.jealous_burst": "争宠多发",
    "arbiter.angry_minutes": "生气持续",
    "arbiter.recent_chat_minutes": "聊过多久",
    "arbiter.active_lock_minutes": "开口后锁",
    "sticker.dir": "表情目录",
    "sticker.collect": "自动收藏",
    "sticker.collect_max": "收藏上限",
    "sticker.collect_max_kb": "收集体积",
    "sticker.ask_model": "问模型挑",
    "sticker.ask_gap": "询问间隔",
    "sticker.send_min_gap": "发送间隔",
    "sticker.allow_group": "群里能发",
    "sticker.allow_private": "私聊能发",
    "image.max_per_msg": "单条张数",
    "image.ocr": "认字开关",
    "image.ocr_max_per_msg": "识图张数",
    "image.ocr_max_chars": "识字字数",
    "image.ocr_max_kb": "识字图量",
    "image.max_mb": "单张图量",
    "image.inline_small_kb": "小图内嵌",
    "image.describe": "生成描述",
    "image.desc_model": "描述模型",
    "image.desc_base_url": "看图地址",
    "image.desc_api_key": "看图密钥",
    "image.desc_max_tokens": "描述上限",
    "image.desc_chars": "描述字数",
    "image.desc_effort": "描述详略",
    "image.desc_timeout": "描述超时",
    "image.desc_max_mb": "描述图量",
    "image.desc_cache_max": "描述缓存",
    "image_gen.base_url": "接口地址",
    "image_gen.model": "绘图模型",
    "image_gen.size": "出图尺寸",
    "image_gen.timeout": "生图超时",
    "auto_memory.every_turns": "记忆轮数",
    "auto_memory.private_only": "只记私聊",
    "diary.private_only": "只写私聊",
    "diary.min_interval_minutes": "日记间隔",
    "diary.max_chars": "日记字数",
    "diary.inject_recent": "带进几篇",
    "diary.keep": "保留份数",
    "diary.keep_days": "保留天数",
    "diary.every_messages": "攒够几篇",
    "memory_max_chars": "记忆字数",
    "memory_max_per_user": "记忆条数",
    "learning.interval_minutes": "学习间隔",
    "learning.min_samples": "攒够样本",
    "learning.record_own": "记己发言",
    "shell.prefix": "命令前缀",
    "shell.timeout": "命令超时",
    "shell.max_output": "输出上限",
    "shell.confirm_ttl": "确认时效",
    "agent.max_rounds": "最多几轮",
    "desktop.keep_alive": "常驻应用",
    "backup.every_hours": "备份间隔",
    "backup.keep": "保留份数",
    "backup.include_media": "连媒体备",
    "paths.downloads": "下载目录",
    "watchdog.restart_qq": "哑后重启",
    "watchdog.quiet_minutes": "哑掉分钟",
    "self.panel_inject": "面板注入",
    "self.public_require_confirm": "公开确认",
    "self.panel_max_chars": "面板字数",
    "mcp.actions.open_app.server": "服务名称",
    "mcp.actions.open_app.tool": "工具名称",
    "mcp.actions.open_app.args.app_name": "应用参数",
    "auto.qzone_browse.count": "浏览条数",
    "auto.qzone_browse.like_max_per_run": "单次点赞",
    "auto.qzone_browse.only_friends": "只看好友",
    "auto.qzone_browse.from_group_members": "群成员挑",
    "auto.qzone_browse.member_probe": "每群探几",
    "auto.qzone_comment.count": "评论条数",
    "auto.qzone_comment.max_chars": "评论字数",
    "auto.qzone_comment.from_group_members": "群成员挑",
    "auto.qzone_comment.member_probe": "每群探几",
    "auto.profile_like.count_min": "最少点赞",
    "auto.profile_like.count_max": "最多点赞",
    "auto.profile_like.times_per_friend": "每人几次",
    "auto.profile_like.stop_on_limit": "到顶就停",
    "auto.profile_like.maximize": "冲满模式",
    "auto.profile_like.recent_hours": "跳过几时",
    "auto.profile_like.skip": "跳过名单",
    "auto.profile_like.groups": "挑哪些群",
    "auto.profile_like.with_group_members": "含群成员",
    "auto.daily_greet.targets": "问候名单",
    "auto.daily_greet.max_unanswered": "没回不追",
    "auto.daily_greet.report_min_gap_minutes": "汇报间隔",
    "auto.daily_greet.check_minutes": "问候检查",
    "group_whitelist": "群白名单",
    "group_blacklist": "群黑名单",
    "group_at_only": "只认艾特",
    "group_interject.quiet_messages": "安静条数",
    "group_interject.quiet_minutes": "安静分钟",
    "group_interject.at_follow_seconds": "艾特跟进",
    "group_interject.min_interval_seconds": "两句间隔",
    "group_interject.max_per_hour": "小时上限",
    "group_interject.at_min_interval_seconds": "艾特间隔",
    "poke.back_cooldown_seconds": "回戳冷却",
    "poke.random_cooldown_minutes": "随机戳隔",
    "poke.only_friends": "只戳好友",
    "poke.groups": "戳哪些群",
    "voice.base_url": "接口地址",
    "voice.model": "语音模型",
    "voice.voice": "音色",
    "voice.style": "语气风格",
    "voice.format": "音频格式",
    "voice.max_chars": "语音字数",
    "voice.max_per_day": "每天几条",
    "voice.allow_group": "群里能发",
    "voice.timeout": "语音超时",
    "forward.max_messages": "转发条数",
    "forward.max_chars": "转发字数",
    "auto.bili.min_gap_minutes": "逛站间隔",
    "auto.bili.post_dynamic_p": "发动态率",
    "auto.bili.上限.like": "点赞上限",
    "auto.bili.上限.coin": "投币上限",
    "auto.bili.上限.fav": "收藏上限",
    "auto.bili.上限.comment": "评论上限",
    "auto.bili.上限.danmaku": "弹幕上限",
    "auto.bili.上限.dynamic": "动态上限",
    "auto.bili.上限.dm": "私信上限",
    "超时.接口请求": "接口超时",
    "超时.接口长请求": "长等超时",
    "超时.生图": "生图超时",
    "超时.活动调用": "活动超时",
    "超时.语音合成": "语音超时",
    "超时.视频解析": "视频超时",
    "超时.抖音发送": "抖音发送",
    "间隔.问候检查分钟": "问候检查",
    "间隔.记忆维护轮询秒": "维护轮询",
    "间隔.协议端探活秒": "探活秒数",
    "间隔.协议端失败轮数": "失败轮数",
    "间隔.目的提炼分钟": "提炼间隔",
    "目的素材字数": "素材字数",
    "上限.图片描述缓存": "描述缓存",
    "上限.跨会话发言条数": "发言保留",
    "生活.每天事件数": "每天几件",
    "目的.过期小时": "过期小时",
    "记忆.一级天数": "一级天数",
    "记忆.二级天数": "二级天数",
    "记忆.三级天数": "三级天数",
    "记忆.删除天数": "删除天数",
    "记忆.间隔倍数": "间隔倍数",
    "记忆.热层字数": "热层字数",
    "记忆.摘要天数": "摘要天数",
    "记忆.检索条数": "检索条数",
    "记忆.相关阈值": "相关阈值",
    "记忆.向量维度": "向量维度",
    "基础.定时任务轮询秒": "任务轮询",
    "基础.维护检查分钟": "维护检查",
    "基础.会话缓存条数": "会话缓存",
    "基础.最近媒体有效期秒": "媒体时效",
    "基础.最近文件有效期秒": "文件时效",
    "基础.事件日志MB": "日志上限",
    # 剩下三条（规矩与密钥）也收成四字
    "rules.desktop_exclude": "排除桌面",
    "brain_key": "模型密钥",
    "voice_key": "语音密钥",
    "bilibili_sessdata": "登录凭据",
    # 情绪这四档
    "情绪.凉得快慢": "凉得快慢", "情绪.疲惫恢复": "疲惫恢复",
    "情绪.开口基线": "主动找你意愿", "情绪.信任起手": "信任起手",
    "情绪.判断间隔分钟": "判断间隔",
    # ---- 2026-11-30 照 AstrBot 重组：reply_* / group_* 搬进 平台配置.yaml 的
    # 出话 / 群聊 两段，这里按新路径列标签。
    "出话.hard_chars": "回复字数",
    "出话.piece_chars": "分段字数",
    "出话.hard_messages": "连发条数",
    "出话.delay.max": "打字上限",
    "出话.quote_group": "群里引用",
    "出话.quote_private": "私聊引用",
    "出话.quote_streak_seconds": "引用窗口",
    "出话.gate.private": "私聊回复",
    "出话.gate.group_at": "群里点名",
    "出话.gate.group_at_soft": "软性点名",
    "出话.gate.group_free": "主动搭话",
    "出话.gate.poke": "戳一戳",
    "出话.gate_chance.private": "私聊回复概率",
    "出话.gate_chance.group_at": "点名回复概率",
    "出话.gate_chance.group_at_soft": "软点回复概率",
    "出话.gate_chance.group_free": "主动搭话概率",
    "出话.gate_chance.poke": "戳一戳概率",
    "出话.chance": "兜底回复概率",
    "群聊.at_only": "只认艾特",
    "群聊.whitelist": "群白名单",
    "群聊.blacklist": "群黑名单",
    "群聊.memory": "群聊记忆",
    "群聊.interject.quiet_messages": "安静条数",
    "群聊.interject.quiet_minutes": "安静分钟",
    "群聊.interject.at_follow_seconds": "艾特跟进",
    "群聊.interject.min_interval_seconds": "两句间隔",
    "群聊.interject.max_per_hour": "小时上限",
    "群聊.interject.at_min_interval_seconds": "艾特间隔",
    # ---- 2026-12-03 一个插件一个文件：rules.* 的几条规矩搬进各插件 yaml，
    # 路径整个换了名（rules.play_apps → 网络梗库.play_apps），剥前缀也找不着，按新路径补。
    "记忆学习.modern_words": "现代用语",
    "网络梗库.play_apps": "娱乐应用",
    "网络梗库.play_window": "娱乐时段",
    "网络梗库.desktop_exclude": "排除桌面",
    "网络梗库.login_windows": "登录时段",
    "网络梗库.unknown_slang": "陌生用语",
    "网络梗库.主动.proactive_gate": "主动搭话模式",
    # 模型配置.yaml 的字符预算（记忆检索用；不填就按模型窗口算）
    "context_budget_chars": "字符预算",
    # 群近况单独上限（任务112）；留空＝不额外限制
    "context_group_chars": "群聊预算",
    "context_history_chars": "历史预算",
    # 2026-12-30 补齐「框架.self.*」三段路径的中文名：此前词典只有 self.xxx，
    # 实际路径带 框架. 前缀查不到，页面上漏成 panel_inject 等英文键。
    "框架.self.panel_inject": "面板注入进提示词",
    "框架.self.public_require_confirm": "公开操作要确认",
    "框架.self.panel_max_chars": "面板字数上限",
    # 同一张表里 5 个开关都叫「启用」分不清是谁：给精确路径各起一个名字
    # （取代 键名["enable"]="启用" 的笼统回退）。
    "出话.delay.enable": "打字延迟开关",
    "群聊.enable": "群聊总开关",
    "群聊.interject.enable": "主动搭话总开关",
    "戳一戳.enable": "回戳总开关",
    "转发.enable": "转发总开关",
    "框架.mcp.enable": "外部工具开关",
    # ---- 2026-12-30 插件配置整理：此前词典只写了剥前缀的短路径（如
    # auto.bili.上限.like），实际 yaml 路径带「生活现场.」前缀，查不到就回退
    # 末段键，页面上漏成 like/coin/模式 这类英文或 7 个重名「行为模式」。
    "框架.watchdog.restart_qq": "QQ 哑了重启",
    # 这条路径实际带「情绪引擎.」前缀，旧表只写了「情绪.开口基线」，
    # 于是插件配置里一直显示「开口基线」，用户认不出它就是主动搭话的底数。
    "情绪引擎.情绪.开口基线": "主动找你意愿",
    "动作路线.模式": "动作路线模式",
    "情绪引擎.模式": "情绪引擎模式",
    "好友关系.模式": "好友关系模式",
    "生活现场.模式": "生活现场模式",
    "定时维护.模式": "定时维护模式",
    "记忆学习.模式": "记忆学习模式",
    "网络梗库.模式": "网络梗库模式",
    "生活现场.auto.bili.上限.like": "B站点赞上限",
    "生活现场.auto.bili.上限.coin": "B站投币上限",
    "生活现场.auto.bili.上限.fav": "B站收藏上限",
    "生活现场.auto.bili.上限.comment": "B站评论上限",
    "生活现场.auto.bili.上限.danmaku": "B站弹幕上限",
    "生活现场.auto.bili.上限.dynamic": "B站动态上限",
    "生活现场.auto.bili.上限.dm": "B站私信上限",
    "生活现场.auto.douyin.上限.comment": "抖音评论上限",
    "生活现场.auto.douyin.上限.like": "抖音点赞上限",
    "生活现场.auto.douyin.上限.share": "抖音分享上限",
    "生活现场.auto.douyin.上限.frame": "抖音看懂上限",
}
路径名.update(_四字名)

键名 = {
    # 开关类：统一叫「启用」，分组标题上就是这么显示的
    "enable": "启用",
    "group_enable": "群聊总开关",
    # 人设卡
    "名字": "名字", "昵称": "昵称", "外貌": "外貌", "配色": "配色", "服饰": "服饰",
    # 插件模式（2026-12-04）：预设 / 模型判断，两档下拉
    "模式": "行为模式",
    # 行为规则
    "owners": "主人", "private_whitelist": "私聊白名单", "private_blacklist": "私聊黑名单",
    "group_whitelist": "群白名单", "group_blacklist": "群黑名单",
    # 通用量词
    "max_chars": "字数上限", "max_mb": "体积上限 兆", "max_tokens": "输出上限",
    "max_messages": "条数上限", "max_items": "条目上限", "max_rounds": "轮次上限",
    "max_per_day": "每日上限", "max_per_msg": "每条上限", "max_output": "输出上限",
    "max": "上限", "min": "下限", "keep": "保留", "keep_days": "保留天数",
    "count": "条数", "count_min": "最少几个", "count_max": "最多几个",
    "delay": "延迟", "timeout": "超时 秒", "interval_minutes": "间隔 分钟",
    "min_interval_minutes": "最短间隔 分钟", "min_gap_minutes": "最短间隔 分钟",
    "every_hours": "间隔 小时", "every_turns": "每几轮一次", "every_messages": "每几条一次",
    "dir": "目录", "paths": "路径", "prefix": "前缀", "size": "尺寸",
    "targets": "对象名单", "groups": "群名单", "skip": "跳过名单", "exclude": "排除名单",
    "only_friends": "只对好友", "private_only": "只在私聊", "allow_group": "群里能用",
    "allow_private": "私聊能用", "from_group_members": "从群成员里挑",
    "with_group_members": "含群成员", "record_own": "记自己说的话",
    "bin": "程序路径", "voice": "音色", "server": "服务名", "tool": "工具名",
    "app_name": "应用名", "keep_alive": "常驻不关", "include_media": "连媒体一起备",
    "downloads": "下载目录", "collect": "自动收集", "collect_max": "收集上限",
    "collect_max_kb": "收集体积上限", "ask_model": "问模型挑", "ask_gap": "询问间隔",
    "send_min_gap": "发送最短间隔 秒", "back_cooldown_seconds": "回戳冷却 秒",
    "random_cooldown_minutes": "随机戳间隔 分钟", "inject_recent": "带进记忆几篇",
    "post_dynamic_p": "发动态概率", "like_max_per_run": "单次点赞上限",
    "times_per_friend": "每位好友几次", "member_probe": "每群探几个成员",
    "stop_on_limit": "到上限就停", "maximize": "冲上限模式", "recent_hours": "跳过最近 小时",
    "text_len": "摘录几字", "max_unanswered": "没回就不追几条",
    "report_min_gap_minutes": "汇报最短间隔 分钟", "quiet_messages": "安静多少条算冷场",
    "quiet_minutes": "安静多少分钟算冷场", "at_follow_seconds": "被 @ 后跟进 秒",
    "min_interval_seconds": "两句最短间隔 秒",
    "at_min_interval_seconds": "被 @ 后最短间隔 秒", "send_min": "发送最短间隔",
    "desc_model": "写描述用哪个模型", "desc_max_tokens": "描述输出上限",
    "desc_chars": "描述字数", "desc_effort": "描述详略", "desc_timeout": "描述超时 秒",
    "desc_max_mb": "描述图片体积上限", "describe": "生成图片描述",
    "inline_small_kb": "内嵌小图体积上限", "ocr": "收到图认字",
    "ocr_max_per_msg": "每条最多识几张", "ocr_max_chars": "识字字数上限",
    "ocr_max_kb": "识字图片体积上限", "base_url": "接口地址", "model": "模型名称",
    "balance_url": "余额接口",
    "temperature": "采样温度", "thinking": "思考开关", "quick_thinking": "判定思考",
    "context_window_tokens": "窗口上限", "context_warn_ratio": "压缩阈值",
    "context_messages": "携带条数", "trigger_prefix": "触发前缀",
    "context_group_chars": "群聊预算", "context_history_chars": "历史预算",
    # 平台专属（照 AstrBot 的 platform_specific）：某一家独有的事
    "平台专属.抖音.split": "抖音也分条",
    "auto_accept_friend": "自动同意好友", "cooldown_minutes": "冷却 分钟",
    "burst_window_minutes": "连发窗口 分钟", "burst_limit": "窗口内最多几条",
    "mute_minutes": "静音 分钟", "nag_window_minutes": "催促窗口 分钟",
    "wind_down_rounds": "收尾轮次", "greet_skip_minutes": "刚问候过就别再问 分钟",
    "group_chat_window_minutes": "群聊活跃窗口 分钟",
    "private_cold_minutes": "私聊冷场 分钟", "group_hot_minutes": "群里多近算聊得正欢 分钟",
    "private_hot_minutes": "私聊热聊 分钟", "jealous_cooldown_minutes": "争宠冷却 分钟",
    "jealous_burst": "争宠就多发几条", "angry_minutes": "生气持续 分钟",
    "recent_chat_minutes": "刚聊过算多近 分钟", "active_lock_minutes": "主动开口后锁 分钟",
    "restart_qq": "QQ 哑了就重启它", "min_samples": "攒够几条就总结",
    "plan_minutes": "规划间隔 分钟", "steps": "步数", "max_steps": "步数上限",
    "min_steps": "步数下限", "confirm_ttl": "确认有效期 秒",
    "bilibili_sessdata": "B 站登录态", "brain_key": "对话模型密钥",
    "image_key": "生图密钥", "voice_key": "语音模型密钥",
}

# ---------------------------------------------------------------- 分组（<details> 标题）
# 分组标题一律四个字：一列标题字数不齐，右边那个「N 项」就跟着参差（用户点过几次）。
分组名 = {
    # 7 个插件层（2026-11-27 用户：「所有插件一视同仁」「卡片跟着插件合并」）：
    # 行为规则.yaml 顶层就是这 7 个，分组标题直接叫它们的名字。
    "记忆学习": "记忆学习", "网络梗库": "网络梗库", "动作路线": "动作路线",
    "生活现场": "生活现场", "情绪引擎": "情绪引擎", "好友关系": "好友关系",
    "framework": "框架设置",
    # 平台专属：某一家平台独有的事（照 AstrBot 的 platform_specific.lark/telegram/…）
    "平台专属": "平台专属",
    "基础": "基础设置", "顶层": "其它参数", "情绪": "情绪设置", "名单": "主人准入",
    "超时": "超时设置", "间隔": "间隔设置", "上限": "上限设置", "生活": "生活节奏",
    "目的": "目的设置", "记忆": "记忆设置", "人设": "人设设置",
    "模型": "对话模型",
    "context_forget": "遗忘规则",
    "image": "图片设置", "image_gen": "生图设置", "desktop": "桌面设置",
    "forward": "转发设置", "backup": "备份设置", "shell": "终端设置",
    "agent": "自主操作", "paths": "路径设置",
    "auto": "主动行为", "auto_memory": "自动记忆", "group_interject": "群聊插话",
    "sticker": "表情设置", "voice": "语音设置", "diary": "日记设置", "poke": "戳人设置",
    "interaction": "互动节制", "arbiter": "仲裁规则",
    "mcp": "外部工具", "learning": "学习设置", "watchdog": "进程守护", "self": "自我设定",
    "backend": "后端设置", "前端": "前端设置", "面板": "面板设置",
    "rules": "通用规则", "apps": "应用列表", "desc": "说明文字", "cats": "分类设置",
}


# 三选一那种值：扫出来是「文本」，但页面上该给下拉，不该让人手打字符串。
# key = 配置里的路径，值 = 候选（顺序就是下拉里的顺序）。
选项 = {
    # ---- 两选一：回不回谁定 | AstrBot 把这种叫 platform_settings.rate_limit.strategy ----
    # 现在路径是 平台配置.yaml 的 出话.gate.X（2026-11-30 用户：照 AstrBot 重组）
    # 2026-12-04 用户：「必回是什么，100% 概率不就是必回吗」—— 旧的「必回」就是
    # 「预设 + 概率 100%」的特例，去掉它，跟插件的 模式 一致（预设 / 模型判断）。
    "出话.gate.private": ("预设", "模型判断"),
    "出话.gate.group_at": ("预设", "模型判断"),
    "出话.gate.group_at_soft": ("预设", "模型判断"),
    "出话.gate.group_free": ("预设", "模型判断"),
    "出话.gate.poke": ("预设", "模型判断"),
    # 主动开口归 网络梗库 插件（她自己发起的网络动作）
    "网络梗库.主动.proactive_gate": ("预设", "模型判断"),

    # ---- 统一 OpenAI 兼容模型 TTS：地址/模型/音色/风格/格式由行为规则.yaml 配置 ----

    # ---- 插件模式（2026-12-04 用户：「给所有的插件都添加几个设置：1.预设 2.模型判断」）----
    # 预设=按配置写死的规则走；模型判断=每次让模型决定。两档，前端给下拉切换。
    "定时维护.模式": ("预设", "模型判断"),
    "动作路线.模式": ("预设", "模型判断"),
    "好友关系.模式": ("预设", "模型判断"),
    "记忆学习.模式": ("预设", "模型判断"),
    "情绪引擎.模式": ("预设", "模型判断"),
    "生活现场.模式": ("预设", "模型判断"),
    "网络梗库.模式": ("预设", "模型判断"),

    # ---- 模型：思考档位 / 判定时思考档位 | 见 核心/框架/对话大脑.py 的 _thinking_param ----
    # disabled=关；low/medium/high/max=强度档（顶层 reasoning_effort）；auto/enabled 兼容旧值
    "模型.thinking": ("disabled", "low", "medium", "high", "max"),
    "模型.quick_thinking": ("disabled", "low", "medium", "high", "max"),
    "网络梗库.image.desc_thinking": ("disabled", "enabled", "auto"),

    # ---- 看图：描述详略 | 见 核心/框架/媒体处理.py：effort 是 OpenRouter/DeepSeek 的参数 ----
    "网络梗库.image.desc_effort": ("low", "medium", "high"),
    "image.desc_effort": ("low", "medium", "high"),

    # ---- 生图：出图尺寸 | OpenAI DALL-E / GPT-Image 标准 WxH ----
    "网络梗库.image_gen.size": ("1024x1024", "1024x1536", "1536x1024", "512x512", "256x256"),
    "image_gen.size": ("1024x1024", "1024x1536", "1536x1024", "512x512", "256x256"),
}


def 取(路径="", 键=""):
    """一个键的中文名。查不到就返回原键（前端会把它当「原名」小号显示）。

    查找顺序：完整路径 → 末段键 → 裸键 → 原键。
    """
    路 = str(路径 or "")
    末 = str(键 or (路.rsplit(".", 1)[-1] if 路 else ""))
    名 = 路径名.get(路)
    if 名:
        return 名
    return 键名.get(末) or 路径名.get(末) or 键名.get(路) or 末


def 组(键="", 路径=""):
    """分组标题。顶层键查不到就按名词表试一次，再不行就原样。"""
    顶 = str(键 or "")
    if not 顶:
        路 = str(路径 or "")
        顶 = 路.split(".", 1)[0] if 路 else "顶层"
    return 分组名.get(顶) or 键名.get(顶) or 顶


def 翻译表():
    """给前端那一份（字段名 / 分组名两张）。"""
    return {"字段": dict(键名), "路径": dict(路径名), "分组": dict(分组名)}


if __name__ == "__main__":       # 手工查一眼：python3 机器/控制台/配置名词.py sticker.dir voice.bin
    import sys as _sys

    for _词 in _sys.argv[1:]:
        print("%-42s %s" % (_词, 取(_词)))
