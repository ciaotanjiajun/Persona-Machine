# 插件开发指南

给 Persona-Machine 写插件。写完把 `.py` 丢进**外部插件目录**就生效，不用碰主仓库、不用改框架。

## 装到哪

外部插件目录（默认）：`~/.persona-plugins/`

- 平铺：`~/.persona-plugins/我的插件.py`
- 分类：`~/.persona-plugins/某类/我的插件.py`

改配置可换目录：`参数配置.yaml` 加一行 `外部插件目录: /你的路径`。
机器人启动时扫一次，改完文件用「插件」指令热重载（或重启）。

## 一个最小插件

```python
# 我的插件.py
from 核心.框架.插件基类 import 插件, 插件元数据

from 核心.框架.钩子 import on_command, on_message, on_event


class 我的插件(插件):
    def 当载入(self):
        self.API.日志("我的插件 装好了")

    @on_command("天气")
    def 查天气(self, ctx, 参数):
        return {"回复": "今天晴，25℃"}

    @on_message
    def 每条消息(self, ctx):
        # 返回 None = 不接，交给下一个插件；返回 dict = 短路，直接回复
        return None

    @on_event("notice")
    def 通知(self, ctx):
        if ctx.get("sub_type") == "poke":
            self.API.发文本(ctx, "别戳我")
        return None

    def 当卸载(self):
        self.API.日志("我的插件 卸载了")
```

## 钩子（三种，装饰方法即可）

| 装饰器 | 何时触发 | 返回 |
|---|---|---|
| `@on_command("指令名")` | 用户发「指令名 xxx」 | dict 短路 / None 接着走 |
| `@on_message` | 每条消息都过 | dict 短路 / None 接着走 |
| `@on_event("事件种")` | 非消息事件（入群/戳/通知…） | dict 短路 / None 接着走 |
| `@on_event("*")` | 任意事件 | 同上 |

**返回 dict 就短路**（这次对话由你回），返回 `None` 就交给下一个插件。
要真发消息就用 `self.API.发文本(ctx, ...)` / `发图片(ctx, ...)`；返回 dict 只是「这条我接了」的信号。

## ctx（上下文）里有什么

钩子收到的 `ctx` 是消息上下文，常用属性直接点：

- `ctx.text` — 用户说的话
- `ctx.uid` — 谁发的
- `ctx.gid` — 哪个群（私聊没有）
- `ctx.nickname` — 发言者名片/昵称
- `ctx.target_id` — 私聊对象/群
- `ctx.is_owner` — 是不是主人

字段名以 `core/framework/message_context.py` 为准，拿不准就 `self.API.日志(str(ctx))` 打出来看。

## self.API 能干什么（API 门面）

插件里 `self.API.xxx()` 直接用：

**发东西**：`发文本(ctx, 文本, 回复引用=None, 艾特=None)` · `发通知(ctx, 文本)` · `发图片(ctx, 路径)` · `发语音(ctx, 路径)` · `发戳一戳(ctx, 目标)` · `发语音播(ctx, 文本)`

**机器人能做的**：`画图(提示词)` · `文转语音(文本)` · `改签名(文本)` · `发说说(内容, 日常=False, 图片=None)` · `删说说(tid)` · `描述图片(url)` · `描述视频(路径)`

**查信息**：`自己QQ()` · `自己昵称()` · `配置() -> dict`

**存取**：`存(键, 值)` · `取(键, 默认=None)` — 跨消息记住东西

**其他**：`日志(文本, 级别)` · `发事件(事件种, 载荷)` · `发消息(ctx, 回复)`

## 调框架的能力（能力表）

框架的能力（记忆/情绪/搜索/生活…）按名字取，取不到就降级，不崩：

```python
from 核心.框架.能力 import 取能力
搜 = 取能力("网络.search")          # 拿搜索能力
结果 = 搜("今天天气") if 搜 else "搜不到"
```

常用能力名（`core/plugin/` 下各模块注册的）：
- 记忆：`记忆.add_memory` / `记忆.memory_prompt`
- 学习：`学习.record` / `学习.with_lessons`
- 网络：`网络.search` / `网络.fetch`
- 梗：`梗.tool_lookup` / `梗.prefetch`
- 情绪：`情绪.xxx`（见 情绪引擎）
- 生活：`生活.xxx`（见 生活现场）

## 注册自己的能力给别人用

```python
from 核心.框架.能力 import 注册能力
注册能力("我的插件.查天气", 查天气函数)
# 别人就能 取能力("我的插件.查天气") 用你的
```

## 后台服务（定时跑）

```python
from 核心.框架.服务 import 注册服务
def 我的循环():
    import time
    while True:
        ...  # 干活
        time.sleep(60)
注册服务("我的插件.循环", 我的循环, 线程名="my-loop")
```

## 注意

- 单个插件崩了不会拖垮别人（加载器有兜底），但别故意搞事。
- 别 `while True` 卡住主线程，长活儿注册成「服务」。
- 改完文件热重载用「插件」指令（主人），或重启。
