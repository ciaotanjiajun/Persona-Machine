# 机器 · persona-machine —— 让一个 AI 人格住进你自己的账号

> 机器人本体：人格、记忆、情绪、日程、学习，加一个 Web 控制台。
> 配套仓库：[**persona-bridge**](https://github.com/ciaotanjiajun/persona-bridge) —— 把 QQ / 哔哩哔哩接成 **OneBot 11** 的那一半（桥 / 协议端）。

![Python](https://img.shields.io/badge/Python-3.8B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Linux-FCC624?logo=linux&logoColor=black)
![OneBot](https://img.shields.io/badge/OneBot-11-blue)
![License](https://img.shields.io/badge/License-MIT-green)

---

## 这是什么

一个跑在你自己机器上的聊天机器人（QQ、哔哩哔哩都在接），但目标不是「关键词回复」，而是**一个有人格、有记忆、会自己安排日子的角色**：她自己记日记、攒梗、有情绪、会挑时机开口，也会在你忙的时候安静地看着。

这个仓库只有「她是谁」这一半：

- **`启动入口.py`** —— 唯一启动入口，一人格一进程（默认 `:8080`）
- **`核心/`** —— 对话大脑、记忆卡片、日程、情绪、学习、媒体处理
- **`通道/`** —— OneBot 客户端：收发消息、分条、表情包、看图、语音
- **`系统/`** —— 本机能力（文件、命令、截屏之类）
- **`控制台/`** —— 机器人控制台（`服务.py` + `index.html`，`:8100`）
- **`数据/`** —— 人格级数据与机器级配置（密钥、参数、行为规则）

它不自己连 QQ：所有消息都来自一个 OneBot 11 端点，往里 POST 事件、往外调 action。所以这个仓库可以配任何 OneBot 实现；我自用的那个是上面的 `persona-bridge`。

---

## 和「连接」那半边的关系

```
   persona-bridge（协议端）                 本仓库（机器人本体）
   :3000 action / 事件投递   ──────▶   :8080/onebot
```

两边**互不 import**，只靠 HTTP 说话。唯一耦合是 OneBot 11 的 JSON 格式。
`数据/<人格>/网络配置.yaml` 里的端点表决定「这个号用哪个协议端」。

---

## 目录结构

```
机器/
├── 启动入口.py                唯一启动入口（--人格 X，一人格一进程）
├── 核心/ 通道/ 系统/           记忆 · 人设 · 情绪 · 日程 · 学习 · 接入 · 系统能力
├── 控制台/                    机器人控制台（:8100）
├── 机器人控制台.desktop|.sh|.bat
├── 数据/                      人格级数据与机器级配置（密钥、参数、行为规则）
├── 日志/ 媒体/ 素材/            运行日志 · 收到的文件 · 表情包与梗库（不进 Git）
└── 部署手册.md                 详细部署与排障（先看这个）
```

---

## 快速开始

```bash
pip install ruamel.yaml requests pillow qrcode jieba trafilatura
cp 数据/密钥配置.示例.yaml 数据/密钥配置.yaml      # 填对话模型 / 生图的 key
python3 启动入口.py --人格 伊蕾娜                  # 监听 127.0.0.1:8080/onebot
```

然后让协议端把事件投到这个地址（见 `persona-bridge` 的 README）。

---

## 配置在哪

| 要配什么 | 文件 |
|---|---|
| 对话 / 生图 API Key | `数据/密钥配置.yaml`（模板：`数据/密钥配置.示例.yaml`） |
| 端点表（哪个号接哪个协议端） | `数据/<人格>/网络配置.yaml` |
| 行为规则、上限、超时 | `数据/本体/配置/人工维护/行为规则.yaml` |

**这个仓库里没有任何钥匙**：密钥、人格记忆、聊天记录、媒体、日志都在 `.gitignore` 里。

---

## 免责声明

自用项目，只在 Linux 上跑通过。协议端那一侧涉及注入自己的客户端进程，**请只在自己的号上折腾**，别拿去干违反平台条款的事。出了问题自己兜着。

## License

MIT
