# 插件进程级隔离 —— 任务83 定案（一刀切，2026-12-15）

> 用户定调：不要兜底，不要兼容，直接一刀切重做。
> 不留 `plugin_isolation` 开关，不留同进程回退路径。

## 1. 目标

每个插件在自己的宿主进程里跑：
- 插件死循环 / 爆内存 / 崩溃 → 只死它自己，主进程、其它插件、消息主流程照常；
- 每次钩子调用有超时（30s；活动/维护慢动作见 `调用时限()` 白名单可放宽），启动 15s，心跳 5s，停止 1s，内存上限 1024MB（`RLIMIT_AS`）；
- 超时或崩溃 → 状态 `failed`（记原因），不再调度它；只能人工「重载」重新拉起；
- 状态在 `插件表()` 里看得到：running / starting / failed / stopped。

## 2. 进程模型

- 一个插件 = 一个 `subprocess.Popen` 子进程（`core/framework/plugin_host.py --插件 <名>`）。
- 加载器（`core/framework/plugin_loader.py`）= 纯 supervisor：spawn → 握手 → 调用 → 心跳 → 杀。
- **主进程从此不 import 任何 `核心.插件.*`**（旧 `_载入插件` / `_实例化` / `importlib.import_module` 全部删）。
- 无同进程分支、无 try/except 回退、无开关。

## 2.1 两个进程各自怎么加载（一刀切，都不 import 插件代码）

- **本体主进程**（`launcher.py`）：走 `plugin_loader.py` supervisor，插件全在各自宿主子进程里跑，主进程不 import 任何 `core.plugin.*`。
- **控制台进程**（`console/server/service.py`，:8100）：是另一个独立进程，只为 `/api/plugin-ui` 在网页上展示插件的 `ui_schema`；`ui_schema` 是纯静态 UI 描述，已收进各插件的 `plugin.json`，由 `读插件UI()` 直接读清单返回；**既不 import 插件代码、也不跑消息钩子/服务线程**。
- 因此全项目只有一条插件加载路径（supervisor + 宿主子进程），控制台只是读 manifest 里的静态声明，彻底兑现上面的定案。

## 3. 进程协议（NDJSON，stdin/stdout 一行一条）

主 → 子：
- `{"t":"hello","id":1,"插件":"记忆学习","目录":"...","包前缀":"核心.插件","人格":"伊蕾娜"}`
- `{"t":"call","id":2,"kind":"message|command|event","cmd":"...","kinds":[...],"ctx":{...}}`
- `{"t":"ping","id":3}` / `{"t":"shutdown","id":4}` / `{"t":"reload"}`

子 → 主：
- `{"t":"ready","hooks":{"message":1,"command":{...},"event":{...}},"services":[...],"能力":[...],"导出":[...]}`
- `{"t":"result","id":2,"ok":true,"value":{...}}` / `{"t":"result","id":2,"ok":false,"error":"..."}`
- `{"t":"pong","id":3}`
- `{"t":"log","level":"错误","text":"..."}`
- `{"t":"api","id":9,"method":"发文本","args":[...],"kwargs":{...}}` → 主进程回 `{"t":"api_result","id":9,...}`

## 4. 超时 / 心跳

| 项 | 值 | 超时后 |
|---|---:|---|
| 启动（spawn→ready） | 15s | kill，状态 failed |
| 单次钩子调用 | 30s（`活动动作`/`维护动作` 白名单可按配置 `框架.超时.活动调用` 放宽） | kill 整个进程组，状态 failed |
| 心跳 ping/pong | 5s | kill，状态 failed |
| 停止 | 1s | SIGKILL |
| 内存上限 | 1024MB（RLIMIT_AS） | 进程被杀，状态 failed |

- 顺序：按 `_依赖排序` 的优先级；某个 failed 的插件直接跳过（不再等它）。
- 无自动重启（避免死循环占满 CPU）：只有 `重载(名)` / 控制台重载才重新 spawn。

## 5. 边界上要换的东西

1. **ctx**：只传白名单里的可 JSON 字段（事件、mtype、text、uid、self_id、gid、target_id、
   quote_id、nickname、is_owner、is_admin、cmd、key、at_me、quote_me、to_me、at_blank、
   _prev_ask、_media_ask、该接、该接理由、图片/语音等已解好的纯数据）。
   不可 JSON 的对象一律不传（信号量、锁、函数）——插件里不许拿它们。
2. **钩子返回值**：只认 JSON 可序列化的 dict（`{"text":...}`/`{"已处理":True}`）。
   大对象/函数/闭包 → 判该次调用失败（记错），不兜底。
3. **插件 API 门面**：子进程里 `self.API` 是 RPC 客户端，调用转发回主进程的原门面。
4. **能力（`core/framework/capability.py`）**：子进程里的 `注册能力(名, 值)` 只上报名+类型；
   主进程 `取能力(名)` 返回 `RpcProxy`（函数→远程调用，dict/list→远程容器代理）。
   原来的“同进程对象引用”语义（MEMORY/DIARY 容器）按远程容器重做，不保留本地引用。
5. **服务（`core/framework/service.py`）**：服务线程在宿主进程里跑，主进程只记「哪个插件、起没起」；
   停用插件 = 给宿主发 shutdown（整个进程一起退），不在主进程 set Event。
6. **扩展接口（`core/framework/extension_api.py`）**：`模块('X')` 在子进程里改成「问 supervisor 要 X 的代理」，
   走 `call` 到 X 的宿主；删除 `_猜模块路径` + 同进程 `importlib` 回退。

## 6. 要删的旧符号（一刀切）

- `插件加载器._载入插件`、`_实例化`、`_跑`、`_清模块`、`_卸载模块`、`_模块文件`（同进程 import 全删）
- `扩展接口._猜模块路径`、`_模块代理`（同进程 import 路径）
- `能力.注册上下文` / `服务.注册上下文` 在主进程的用法（子进程里才用）
- `载入外部()` 的 `spec_from_file_location` 同进程加载（外部插件也走宿主）

## 7. 落地顺序

1. `core/framework/plugin_rpc.py`：NDJSON 收发 + 请求/响应 id + 超时/心跳。
2. `core/framework/plugin_host.py`：子进程入口（读 hello → import 插件 → 收钩子 → 收 call → 回 result）。
3. `插件加载器.py`：改 supervisor（spawn/握手/调度/state/重载/停用）。
4. `能力.py`/`服务.py`/`扩展接口.py`+`插件API门面.py`：RPC 代理化。
5. 删旧同进程路径，跑 31 插件 / 8 服务 / 消息主流程回归。

## 8. 验收

- 31 个插件全在各自宿主进程：`ps` 能看到 31 个 `插件宿主.py`；
- 坏插件（死循环 15s / 分配 1GB）→ 只有它 failed；其余 30 个 + 消息主流程照常；
- `插件表()` 有状态字段；`重载` 只重启指定宿主；`停用` 后钩子不再被调；
- message/指令/事件三类钩子结果与改前一致；8 个服务全起。

## 9. 参考实现（2026-12-15 对照）

- **WhaleLife（iinukami/whalelife）**：`core/plugin-process.ts` 的 `PluginProcess` 用 `child_process.fork`
  起 `plugin-process-relay.ts`（可丢弃的 relay 进程）→ 进程里再 `new Worker(plugin-worker.ts,
  resourceLimits.maxOldGenerationSizeMb=256)` 跑插件本体；host 与 worker 只走 MessageChannel/IPC。
  `pluginRuntimeOptions` 默认：startup 15000、call 600000、heartbeat 5000、stop 1000、heap 256MB。
  worker 每 100ms 发 `pulse`，host 用 `setInterval(..., min(250, heartbeat/2))` 查 `lastPulse`；
  超时 → `fault("插件执行无响应，已切割")` → `close(true)` 只关这一个。
  `PluginState` 只存用户手动 disabled，故障不改变启用位；重载=换新进程。
  `core/plugin-rpc.ts` 是完整的对象引用 RPC（function/object/iterator/signal 跨进程、timeout、cancel）；
  `kernel.ctx.get(name, strict)` / `ctx.optional(name, listener)` 把主干服务暴露给插件。
  测试 `tests/plugin-isolation.test.ts`：启动死循环/永不 settle 不挡别的插件（<5s 判 failed）、
  两插件 pid 不同、进程 exit/异常/工具死循环只死自己、内存耗尽隔离、挂起 event/HTTP 回调超时、
  reload 新进程且拾取子模块改动、插件进程挂后 Web/模型会话照常。
- **AstrBot**：`astrbot/core/star/star_manager.py` 的 `load()` 是 `__import__(path)` 同进程 import +
  `star_map`/`star_handlers_registry` 注册（`plugin_scope` contextvar 记归属）；`turn_off_plugin`
  只摘注册。**没有子进程/多进程代码**（全文无 subprocess/multiprocessing）——它能「删一个不影响别的」
  是模块化注册表，不是故障隔离，挡不住死循环/爆内存。
- **NeroNet / SnowNative**：OneBot 实现端，无插件加载体系，不相关。

## 10. 落地实现（2026-12-15 23:35，照 WhaleLife 的对象引用 RPC）

文件：`插件RPC.py`（传输 + 编解码 + 代理）、`插件远程.py`（宿主侧垫片）、
`插件宿主.py`（子进程入口）、`插件加载器.py`（纯 supervisor）。

- **值/引用**：基础类型过值；其它对象一律句柄 `{"$h":id,"$p":属主,"$c":值回}`，
  对面拿到 `代理`（`__getattr__/__call__/__getitem__/__setitem__/__len__/__iter__/
  __contains__/__bool__/__enter__/__exit__` 全走 RPC）。
- **值回 `$c`**：`能力.取 / 模块.属性 / 扩展.属性` 里 callable 的标 1 → 调它结果按值搬；
  容器方法结果按引用回（`记忆.DIARY.setdefault(...)` 拿回同一个容器，改得回去）。
- **参数**：`编参` 值优先（本地纯数据整块搬），代理/对象才走句柄。
- **主干模块代理**：宿主里 `核心.框架.运行状态/brain/…` 与 `通道.*` 全换成
  `代理模块`（属性访问一次 RPC），所以 `GLOBAL/SESSIONS/GROUP_RECENT/USER_LINES`
  还是主进程那一份，不在子进程里长第二份。
- **`capability/service/extension_api` 垫片**：注册走 RPC 上报；`服务` 线程在宿主里跑，主进程只登记；
  `扩展接口.模块(X)` 主进程侧是延迟属性 → RPC 到 X 的宿主。
- **超时**：启动 15s / 调用 30s（消息主链等不起 600s；活动/维护慢动作见 `调用时限()`）/ 心跳 5s / 停止 1s / 内存 1024MB。
