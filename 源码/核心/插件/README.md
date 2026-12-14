# persona-plugins —— 机器人的插件包（persona-machine 的派生项目）

> **AI 制作的项目**：本项目由 AI 编程助手开发与维护。框架是框架、插件是插件，分开维护——这里是插件侧。
>
> **派生关系**：正本在 persona-machine 仓库的 `核心/插件/`，跟着框架一起演进；
> [ciaotanjiajun/persona-plugins](https://github.com/ciaotanjiajun/persona-plugins) 是导出的派生仓，方便单看插件、外部安装。

![Python](https://img.shields.io/badge/Python-3.8B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Linux-FCC624?logo=linux&logoColor=black)
![OneBot](https://img.shields.io/badge/OneBot-12%20%7C%2011-blue)
![License](https://img.shields.io/badge/License-MIT-green)

## 这里放什么

随框架出厂的插件，按「她这个人」分类，**一个目录一个 py**（2026-12-03 起）：

| 目录 | 模块 | 干什么 |
|---|---|---|
| `生活现场/` | 生活现场 | 此刻处境：目的、屏幕所见、给提示词的那一包 |
| `情绪引擎/` | 情绪引擎 | 心情惯性、拟人打字延迟、现场生成一句话 |
| `记忆学习/` | 记忆学习 | 记忆卡 + 记忆账本 + 学习引擎（合并自三块） |
| `网络梗库/` | 网络梗库 | 搜索 + 梗词库 + 冲浪 + 说说（合并自四块） |
| `动作路线/` | 动作路线 | 路线记忆 + 动作权限 + 自定义动作（合并自三块） |
| `好友关系/` | 好友申请 | 好友/群请求处理 |
| `换装皮肤/` | 换装皮肤 | 她穿什么（配色 + 服饰），配置在 `数据/<人格>/配置/人工维护/换装皮肤.yaml` |
| `定时维护/` | 定时维护 | 问候/说说/点赞/冲浪/提醒 + 夜间维护/备份/记忆提炼（合并自两块） |
| `指令面板/` | 各指令 | 20 个主人指令（插件/发说说/改签名/更新梗库/换日程/记忆/记住/教/看经验/日记/删说说/上下文/示范/私梗/提醒/忘教/写日记/余额/重置对话/状态） |
| `示范插件/` | 插件模板 / API示范 | 开发模板 + `插件开发.md` 文档 |
| `自定义/` | （空） | 自己写的插件丢这里，按分类放 |

## 怎么装

框架启动时从**插件根目录**（`核心/插件/`）加载。两种挂法：

1. **软链接**（推荐，派生仓这么用）：
   ```
   ln -s /path/to/persona-plugins /path/to/机器/核心/插件
   ```
2. **配置路径**：`参数配置.yaml` 设 `插件根目录: /path/to/persona-plugins`

外部插件（不进本目录）丢 `~/.persona-plugins/`，平铺或分类都行；
`参数配置.yaml` 加 `外部插件目录: /你的路径` 可换。改完用「插件」指令热重载（或重启）。

## 写自己的插件

见 `示范插件/插件开发.md`。最小插件：

```python
from 核心.框架.插件基类 import 插件
from 核心.框架.钩子 import on_command

class 我的插件(插件):
    @on_command("天气")
    def 查天气(self, ctx, 参数):
        return {"回复": "今天晴，25℃"}
```

也可以在**控制台 → 插件扩展**页面导入（粘代码 / 粘 GitHub 链接）。

## 与主仓的关系

- 依赖 persona-machine 的 `核心/框架/`（插件基类、注册、钩子、API 门面），**不能单独跑**。
- 主仓升级框架后，把 `核心/插件/` 同步过来（或反过来：在这里改完合回主仓）。
- 派生仓导出时不含 `__pycache__`、`自定义/` 里的人侧私货。

## License

MIT
