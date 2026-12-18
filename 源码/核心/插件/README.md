# 插件 · persona-plugins —— 机器人本体（persona-machine）的插件包

> **AI 制作的项目**：本项目由 AI 编程助手开发与维护。框架是框架、插件是插件，分开维护——这里是插件侧。
>
> **派生关系**：正本在 persona-machine 仓库的 `核心/插件/`，跟着框架一起演进；本仓是导出的派生仓，方便单看插件、外部安装。
> 配套：[机器 · persona-machine](https://github.com/ciaotanjiajun/persona-machine)、[连接 · persona-bridge](https://github.com/ciaotanjiajun/persona-bridge)。

[![Python](https://img.shields.io/badge/Python-3.12%20(框架同款)-3776AB?logo=python&logoColor=white)](https://python.org)
[![Platform](https://img.shields.io/badge/Platform-Linux-FCC624?logo=linux&logoColor=black)](#运行要求)
[![插件](https://img.shields.io/badge/%E6%8F%92%E4%BB%B6-10%20%E4%B8%AA%E6%A8%A1%E5%9D%97%20%7C%2040%20%E4%B8%AA%20py-blue)](#这里放什么)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

---

> [!IMPORTANT]
>
> ### 三条前提
>
> 1. **不能单独跑**：依赖 persona-machine 的 `核心/框架/`（插件基类、注册、钩子、API 门面、能力表、RPC）。离开框架，这些插件一个都用不了。
> 2. **进程级隔离**：框架不 import 插件代码，每个插件一个宿主子进程，能力/服务/扩展全走 RPC。插件崩了不连坐主进程，这是框架的承诺，也是写插件时的边界。
> 3. **仓库里没有私货**：`__pycache__`、`自定义库/` 里的人侧私货、以及任何账号数据都不导出。

---

## 目录

- [插件 · persona-plugins —— 机器人本体（persona-machine）的插件包](#插件--persona-plugins--机器人本体persona-machine的插件包)
  - [目录](#目录)
  - [这里放什么](#这里放什么)
  - [插件一览与能力](#插件一览与能力)
  - [插件注册的能力](#插件注册的能力)
  - [主人口令面板](#主人口令面板)
  - [安装与挂载](#安装与挂载)
  - [写自己的插件](#写自己的插件)
  - [运行要求](#运行要求)
  - [已知限制](#已知限制)
  - [与主仓的关系](#与主仓的关系)
  - [免责声明](#免责声明)
  - [License](#license)

---

## 这里放什么

随框架出厂的插件，按「她这个人」分类，**一个目录一个 py**（2026-12-03 起）：

| 目录 | 模块 | 规模 | 干什么 |
| :--- | :--- | ---: | :--- |
| `生活现场/` | 生活现场 | 1943 行 | 此刻处境：目的、日程、心里挂着的承诺、屏幕所见、给提示词的那一包 |
| `网络梗库/` | 网络梗库 | 2842 行 | 搜索 + 梗百科/私梗词典 + 冲浪（看屏幕、B站、空间）+ 说说（发/删/评论/点赞） |
| `记忆学习/` | 记忆学习 | 2300 行 | 记忆卡 + 记忆账本 + 学习引擎（样本归纳、经验、反思循环） |
| `定时维护/` | 定时维护 | 1740 行 | 问候 / 说说 / 点赞 / 冲浪 / 提醒 + 夜间维护 / 备份 / 记忆提炼 |
| `情绪引擎/` | 情绪引擎 | 663 行 | 心情惯性、拟人打字延迟、现场生成一句话、信任度 |
| `动作路线/` | 动作路线 | 434 行 | 路线记忆 + 动作权限分级 + 自定义动作加载 |
| `好友关系/` | 好友申请 | 246 行 | 好友申请、群请求处理 |
| `换装皮肤/` | 换装皮肤 | 138 行 | 她穿什么（配色 + 服饰） |
| `指令面板/` | 20 个指令 | 20 个 py | 主人指令集：记忆 / 日记 / 说说 / 签名 / 提醒 / 状态 / 余额…  |
| `示范插件/` | 插件模板 / API示范 | 2 个 py | 开发模板 + `插件开发.md` |
| `自定义库/` | （空） | — | 自己写的插件丢这里，按分类放 |

每个目录可带 `plugin.json`（`名` / `版本` / `作者` / `简介` / `优先级` / `入口` / `依赖` / `敏感指令`），控制台的「插件扩展」页按它展示。

---

## 插件一览与能力

| 插件 | 标记 | 钩子 | 注册能力（节选） |
| :--- | :---: | :--- | :--- |
| 生活现场 | 自动维护：否 | 指令 / 消息 | `生活.life_block` · `生活.schedule_text` · `生活.current_activity` · `生活.add_reminder` · `生活.pledge_*` · `生活.pressure_check` |
| 记忆学习 | 自动维护：否 | 指令 / 消息 | `记忆.memory_prompt` · `记忆.record_prompt` · `记忆.clip` · `记忆.enforce_cap` · `记忆.budget_chars` · `记忆.group_chars` · `学习.learning_prompt` · `学习.record` |
| 网络梗库 | 自动维护：否 | 指令 / 消息 / `do_auto_*` | `网络.search` · `网络.fetch` · `梗.tool_lookup` · `梗.update_db` · `冲浪.本机软件` · `冲浪.load_explore` |
| 定时维护 | 自动维护：是 | 服务 + 定时 | `定时维护.ui_schema`（问候/说说/点赞/冲浪/提醒 + 夜间维护） |
| 情绪引擎 | 自动维护：否 | 指令 | `情绪.compose` · `情绪.feel` · `情绪.situation` · `情绪.reply_delay` · `情绪.human_pause` · `情绪.trust_*` |
| 动作路线 | 自动维护：否 | 指令 | `动作.run_action` · `动作.can_run` · `动作.get_tools` · `路线.record` · `路线.route_prompt` |
| 好友关系 | 自动维护：否 | 事件 | `好友.handle_request` · `好友.answer_group_request` |
| 换装皮肤 | 自动维护：否 | 指令 | `换装.outfit_now` · `换装.look_text` · `换装.current_version` |
| 指令面板 | 自动维护：否 | 指令（20 个） | — |
| 示范插件 | 自动维护：否 | 指令 / 模板 | 示例 |

> 每个插件都能注册 `xxx.ui_schema`，控制台据此渲染配置表单 —— 加配置项不用改前端。

---

## 插件注册的能力

能力表是**插件对框架的公开承诺**：框架只按名字取能力，不知道插件怎么实现。
这些都是代码里真注册过的（`注册能力("...")`）：

| 前缀 | 代表能力 | 谁提供 |
| :--- | :--- | :--- |
| `生活.*` | `life_block` / `life_bundle` / `schedule_prompt` / `today_events` / `pledge_scan` / `sleep_note` / `warm_up` | 生活现场 |
| `记忆.*` / `学习.*` | `memory_prompt` / `enforce_cap` / `clip` / `budget_chars` / `group_chars` / `learning_prompt` / `with_lessons` / `open_questions` | 记忆学习 |
| `网络.*` / `梗.*` / `冲浪.*` | `search` / `fetch` / `tool_lookup` / `update_db` / `本机软件` / `软件清单文本` | 网络梗库 |
| `情绪.*` | `compose` / `feels` / `mood_now` / `set_mood` / `reply_delay` / `说话系数` / `trust_level` | 情绪引擎 |
| `动作.*` / `路线.*` | `run_action` / `can_run` / `get_tools` / `record` / `fail` / `route_prompt` | 动作路线 |
| `好友.*` | `handle_request` / `answer_group_request` / `is_friend_note` | 好友关系 |
| `换装.*` | `outfit_now` / `look_text` / `current_version` | 换装皮肤 |

---

## 主人口令面板

`指令面板/` 里一个指令一个 py，共 20 个：

| 类别 | 指令 |
| :--- | :--- |
| 记忆 | `记忆` · `记住` · `忘教` · `教` · `私梗` · `她的私梗` · `/教`(看经验) |
| 日记与说说 | `日记` · `写日记` · `发说说` / `说说` · `删说说` · `改签名` / `签名` |
| 会话 | `上下文` / `上下文用量` / `用量` · `重置对话` / `清空对话` |
| 维护 | `插件` · `更新梗库` / `更新梗词典` · `换日程` |
| 其他 | `状态` · `余额` · `提醒` · `示范`（`#示范` / `/示范` / `示范：` 也算） |

> 指令只对主人名单（`参数配置.yaml` 的 owners）生效；危险动作另受「动作权限」分级约束。

---

## 安装与挂载

框架启动时从**插件根目录**（`核心/插件/`）加载。两种挂法：

1. **软链接**（推荐，派生仓这么用）：

   ```bash
   ln -s /path/to/persona-plugins /path/to/机器/源码/核心/插件
   ```

2. **配置路径**：`参数配置.yaml` 设 `插件根目录: /path/to/persona-plugins`

外部插件（不进本目录）丢 `~/.persona-plugins/`，平铺或分类都行；
`参数配置.yaml` 加 `外部插件目录: /你的路径` 可换。改完用「插件」指令热重载（或重启本体）。

---

## 写自己的插件

见 `示范插件/插件开发.md`。最小插件：

```python
from 核心.框架.插件基类 import 插件
from 核心.框架.钩子 import on_command, on_message, on_event


class 我的插件(插件):
    def 当载入(self):
        self.API.日志("我的插件 装好了")

    @on_command("天气")
    def 查天气(self, ctx, 参数):
        return {"回复": "今天晴，25℃"}

    @on_message
    def 每条消息(self, ctx):
        return None          # None = 不接，交给下一个插件

    @on_event("notice")
    def 通知(self, ctx):
        return None

    def 当卸载(self):
        self.API.日志("我的插件 卸载了")
```

| 装饰器 | 何时触发 | 返回 |
| :--- | :--- | :--- |
| `@on_command("指令名")` | 用户发「指令名 xxx」 | `dict` 短路 / `None` 接着走 |
| `@on_message` | 每条消息都过 | 同上 |
| `@on_event("事件种")` / `@on_event("*")` | 非消息事件（入群 / 戳一戳 / 通知…） | 同上 |

要真发消息用 `self.API.发文本(ctx, ...)` / `self.API.发图片(ctx, ...)`；返回 `dict` 只是「这条我接了」的信号。

也可以在**控制台 → 插件扩展**页面导入（粘代码 / 粘 GitHub 链接）。

---

## 运行要求

| 项 | 要求 |
| :--- | :--- |
| 运行宿主 | persona-machine 本体（插件跑在它的插件宿主子进程里） |
| Python | 与框架同款（Docker 基础镜像 `python:3.12-slim`） |
| 系统 | Linux |
| 依赖 | 随框架的 `requirements.txt`；单个插件若额外依赖，写在 `plugin.json` 的 `依赖` 里 |

---

## 已知限制

- **不能单独跑**：没有框架的插件基类、能力表、RPC，插件实例化都做不到。
- **插件之间别互相 import**：跨插件要能力就走 `注册能力` / `取能力`；直接 import 会被进程隔离挡住。
- **热重载有边界**：改 `.py` 走「插件」指令重载；改了 `plugin.json` 的入口或依赖，建议重启本体。
- **控制台表单由 `ui_schema` 决定**：新配置项不写 schema，控制台上就看不见（但 YAML 里仍可手改）。

---

## 与主仓的关系

- 依赖 persona-machine 的 `核心/框架/`（插件基类、注册、钩子、API 门面），**不能单独跑**。
- 正本在主仓 `核心/插件/`：那边改完同步到这里，或在这里改完合回主仓。
- 派生导出时不含 `__pycache__`、`自定义库/` 里的人侧私货。

---

## 免责声明

自用的学习与研究项目；插件会操作真实账号（发消息、发说说、点赞、冲浪），请只在自己有权限的账号上启用，并遵守所在平台的服务条款。

---

## License

MIT
