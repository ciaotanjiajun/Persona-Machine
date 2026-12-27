"""MCP 桥接：先看本机有没有能接入的 MCP 平台，有就用它执行，没有就退回内置实现。

为什么存在：不同系统上常常已经有一套现成的「能操作本机」的 MCP 服务
（Deepin/UOS 自带 uos-ai-agent 的 mcp-servers 配置、Windows 上的各类 MCP 宿主），
与其在每个平台重写一遍截图/执行命令，不如先探测、能连就复用。

协议：MCP stdio 传输，JSON-RPC 2.0，一行一条消息。
    initialize → notifications/initialized → tools/call

探测顺序：
   1. 环境变量 QQBOT_MCP_CONFIG 指向的 json（结构同 mcpServers）
   2. $XDG_DATA_HOME/deepin/uos-ai-agent/default-agent/mcp-servers/*.json
   3. ~/.config/mcp/servers.json
命令不存在（没装 npx / 二进制缺失）的直接忽略。
"""

import json
import os
import shutil
import subprocess
import threading
import time

from system.env import 配置 as cfg_get, 日志 as log


# 有些平台自带 node/uv 运行时，但不写进登录 shell 的 PATH（Deepin 的 uos-ai-agent 就是），
# 这里显式补上，否则 npx/uvx 会被判成「命令不存在」。
EXTRA_BIN_DIRS = (
    os.path.expanduser("~/.local/bin"),
    "/usr/local/bin",
    "/usr/lib/uos-ai-agent/node/bin",
    "/usr/lib/uos-ai-agent/uv",
)


def _which(command):
    """在 PATH 和已知运行时目录里找可执行文件。"""
    if os.path.isabs(command):
        return command if os.path.exists(command) else ""
    found = shutil.which(command)
    if found:
        return found
    for directory in EXTRA_BIN_DIRS:
        candidate = os.path.join(directory, command)
        if os.path.exists(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return ""


def _spawn_env():
    """给子进程的 PATH 补上运行时目录。"""
    env = dict(os.environ)
    parts = [d for d in EXTRA_BIN_DIRS if os.path.isdir(d)]
    parts.append(env.get("PATH", ""))
    env["PATH"] = ":".join(parts)
    return env


# 有些平台把 MCP 服务直接做成了可执行文件，不写进 json 配置（Deepin 的 uos-mcp 就是），
# 这里按约定路径登记，存在就算可接入。
BUILTIN_SERVERS = {
    "uos-mcp": "/usr/lib/uos-ai-agent/uos-mcp-servers/uos-mcp-servers",
    "deepresearch": "/usr/lib/uos-ai-agent/deepresearch-servers/deepresearch-servers",
}


def _config_paths():
    paths = []
    env = os.environ.get("QQBOT_MCP_CONFIG")
    if env:
        paths.append(env)
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    paths.append(os.path.join(data_home, "deepin", "uos-ai-agent",
                              "default-agent", "mcp-servers"))
    paths.append(os.path.expanduser("~/.config/mcp/servers.json"))
    return paths


def _iter_server_files():
    for path in _config_paths():
        if os.path.isdir(path):
            for name in sorted(os.listdir(path)):
                if name.endswith(".json"):
                    yield os.path.join(path, name)
        elif os.path.isfile(path):
            yield path


def discover():
    """返回 {名字: {"command": ..., "args": [...], "env": {...}}}，只留命令能跑起来的。"""
    found = {}
    for name, path in BUILTIN_SERVERS.items():
        if os.path.exists(path) and os.access(path, os.X_OK):
            found[name] = {"command": path, "args": [], "env": {}}

    for file_path in _iter_server_files():
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                doc = json.load(f) or {}
        except Exception:
            continue
        for name, spec in (doc.get("mcpServers") or {}).items():
            if not isinstance(spec, dict):
                continue
            command = str(spec.get("command") or "").strip()
            if not command:
                continue
            if not _which(command):
                continue          # 命令不存在，跳过
            found[name] = {
                "command": _which(command) or command,
                "args": [str(a) for a in (spec.get("args") or [])],
                "env": {str(k): str(v) for k, v in (spec.get("env") or {}).items()},
            }
    return found


class StdioClient(object):
    """最小的 MCP stdio 客户端：够发一次 tools/call 就行。"""

    def __init__(self, command, args, env=None, timeout=30):
        self.timeout = timeout
        child_env = _spawn_env()              # npx/uvx 的 shebang 要靠 PATH 找到 node
        child_env.update(env or {})
        self.proc = subprocess.Popen(
            [command] + list(args),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, bufsize=1, env=child_env)
        self._id = 0

    def _send(self, payload):
        self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def _read(self, want_id):
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            line = self.proc.stdout.readline()
            if not line:
                return None
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if msg.get("id") == want_id:
                return msg
        return None

    def request(self, method, params=None):
        self._id += 1
        rid = self._id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        return self._read(rid)

    def notify(self, method, params=None):
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def _text_of(result):
    """把 tools/call 的返回压成一行文本。"""
    if not isinstance(result, dict):
        return None
    content = result.get("content")
    if isinstance(content, list):
        parts = [str(c.get("text")) for c in content if isinstance(c, dict) and c.get("text")]
        if parts:
            return "\n".join(parts)
    if isinstance(result.get("structuredContent"), dict):
        return json.dumps(result["structuredContent"], ensure_ascii=False)
    return None


# 常驻 client：一个服务只起一次进程。
# 原来每次调用都 Popen(npx…) → initialize → 用完 close，光冷启动就 1.5~2 秒，
# uos-mcp 的 web_search 实测 14 秒里有一大半是这么烧掉的。
_CLIENTS = {}
_CLIENT_LOCK = threading.Lock()


def _client_for(server_name, spec, timeout):
    """取这个服务的常驻 client；进程死了就重起一个。"""
    cli = _CLIENTS.get(server_name)
    if cli is not None and cli.proc.poll() is None:
        cli.timeout = timeout
        return cli
    if cli is not None:
        try:
            cli.close()
        except Exception:                        # noqa: BLE001
            pass
        _CLIENTS.pop(server_name, None)
    cli = StdioClient(spec["command"], spec["args"], spec["env"], timeout=timeout)
    init = cli.request("initialize", {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": "qqbot", "version": "1.0"},
    })
    if not init or init.get("error"):
        cli.close()
        return None
    cli.notify("notifications/initialized")
    _CLIENTS[server_name] = cli
    return cli


def call_tool(server_name, tool, arguments=None, timeout=30):
    """调一次 MCP 工具；成功返回文本，任何失败都抛 RuntimeError（不改走本地）。"""
    servers = discover()
    spec = servers.get(server_name)
    if not spec:
        raise RuntimeError("MCP 服务不存在：%s" % server_name)
    try:
        with _CLIENT_LOCK:
            client = _client_for(server_name, spec, timeout)
            if client is None:
                raise RuntimeError("MCP 服务初始化失败：%s" % server_name)
            resp = client.request("tools/call",
                                  {"name": tool, "arguments": arguments or {}})
    except Exception as e:                       # noqa: BLE001
        log("[MCP] 调用 %s/%s 失败: %s" % (server_name, tool, e))
        with _CLIENT_LOCK:
            old = _CLIENTS.pop(server_name, None)
        if old is not None:
            try:
                old.close()
            except Exception:                    # noqa: BLE001
                pass
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError("MCP 调用 %s/%s 失败：%s" % (server_name, tool, e)) from e
    if not resp or resp.get("error"):
        raise RuntimeError("MCP 调用 %s/%s 被拒：%s"
                           % (server_name, tool, (resp or {}).get("error") or "没回话"))
    text = _text_of(resp.get("result"))
    if text is None:
        raise RuntimeError("MCP 调用 %s/%s 返回里没有文本内容" % (server_name, tool))
    return text


# ── 能力级调度：不问「配了哪个动作」，只问「这件事本机有没有现成的工具」──────
# 每类能力给一组关键词，工具名或描述命中任一即算能接。命中就交给它，
# 接不住再回落到本机实现——所以新平台上有 MCP 就不必为它另写一套代码。
# 本地优先：这些能力我们自己有实现，而且比 MCP 快得多（也更好控）。
# 除非配置里 mcp.actions 显式点名，否则 capability() 直接放行给本地实现。
# 判断依据不是"谁更先进"，是实测：自建 search 1.3s / MCP uos web_search 14.1s；
# 自建 fetch 1.5s / MCP fetch 2.0s（每次都要冷启动一个 npx 进程）。
LOCAL_FIRST = {"web_search", "fetch_web", "run_command", "open_app",
               "list_apps", "screenshot"}

CAPABILITIES = {
    "open_app": ("launch_app", "open_app", "start_app", "run_app", "打开应用", "启动应用"),
    "run_command": ("run_command", "execute_command", "shell", "terminal", "执行命令", "终端"),
    "screenshot": ("screenshot", "screen_capture", "capture_screen", "截图", "截屏"),
    "web_search": ("web_search", "search_web", "搜索"),
    "fetch_web": ("fetch_web_content", "fetch_url", "fetch", "网页", "抓取"),
    "list_apps": ("get_installed_apps", "list_apps", "installed_apps", "应用列表"),
}

_TOOL_CACHE = {}          # server -> {"tools": [...]}


def list_tools(server_name, timeout=30):
    """列一个 MCP 服务提供的工具（tools/list），带缓存。失败直接抛 RuntimeError。"""
    if server_name in _TOOL_CACHE:
        return _TOOL_CACHE[server_name]["tools"]
    servers = discover()
    spec = servers.get(server_name)
    if not spec:
        raise RuntimeError("MCP 服务不存在：%s" % server_name)
    client = None
    tools = []
    try:
        client = StdioClient(spec["command"], spec["args"], spec["env"], timeout=timeout)
        init = client.request("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "qqbot", "version": "1.0"},
        })
        if not init or init.get("error"):
            raise RuntimeError("初始化失败：%s" % ((init or {}).get("error") or "没回话"))
        client.notify("notifications/initialized")
        resp = client.request("tools/list", {})
        if not resp or resp.get("error"):
            raise RuntimeError("tools/list 失败：%s"
                               % ((resp or {}).get("error") or "没回话"))
        tools = ((resp.get("result") or {}).get("tools") or [])
    except Exception as e:                      # noqa: BLE001
        log("[MCP] 列 %s 的工具失败: %s" % (server_name, e))
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError("列 %s 的工具失败：%s" % (server_name, e)) from e
    finally:
        if client:
            client.close()
    _TOOL_CACHE[server_name] = {"tools": tools}
    return tools


def find_tool(capability, timeout=30):
    """本机有没有能实现这件事的 MCP 工具。返回 (server, tool_dict) 或 None。

    先只看工具名（准），名字都不中才退到看描述（宽）——描述里常提到别的工具名，
    只按描述匹配会把 list_apps 误配给 launch_app 这种。
    """
    keys = [k.lower() for k in (CAPABILITIES.get(capability) or (capability,))]
    servers = discover()

    for server in servers:
        for tool in list_tools(server, timeout=timeout):
            name = str(tool.get("name") or "").lower()
            if any(k in name for k in keys):
                return server, tool

    for server in servers:
        for tool in list_tools(server, timeout=timeout):
            blob = str(tool.get("description") or "").lower()
            if any(k in blob for k in keys):
                return server, tool
    return None


def _fill_args(tool, value):
    """按工具自己的参数表装值：优先必填的字符串参数，没有就第一个字符串参数。

    只做「一个字符串入参」这类工具的适配；入参结构复杂的工具不猜，返回 None。
    """
    schema = (tool or {}).get("inputSchema") or {}
    props = schema.get("properties") or {}
    required = schema.get("required") or []
    if not props:
        return {}                     # 不收参数的工具有的是，别当成「猜不出入参」
    strings = [k for k, v in props.items() if (v or {}).get("type") == "string"]
    for key in required:
        if key in strings:
            return {key: value}
    if len(strings) == 1:
        return {strings[0]: value}
    return None


def capability(capability_name, value=None, **kwargs):
    """按能力调 MCP：命名映射优先，其次自动找工具。接不住返回 None。

    返回值为工具的原始文本（和 call_tool 一致），调用方据此判断成没成。
    """
    if not enabled():
        return None
    conf = cfg_get("框架.mcp")
    mapping = (conf["actions"] or {}).get(capability_name)
    # 本地优先的能力：没有显式映射就别问 MCP，直接让调用方走本机实现
    if capability_name in LOCAL_FIRST and not isinstance(mapping, dict):
        return None
    # 1) 配置里显式映射过这个动作，就用映射（用户说了算）
    if isinstance(mapping, dict):
        fmt = dict(kwargs)
        fmt.setdefault("value", value)
        args = {}
        for key, tpl in (mapping.get("args") or {}).items():
            if isinstance(tpl, str):
                try:
                    args[str(key)] = tpl.format(**fmt)
                except (KeyError, IndexError):
                    args[str(key)] = tpl
            else:
                args[str(key)] = tpl
        return call_tool(str(mapping.get("server") or ""), str(mapping.get("tool") or ""), args)
    # 2) 没映射就自己找：本机哪个 MCP 服务有能干这事的工具
    hit = find_tool(capability_name)
    if not hit:
        return None
    server, tool = hit
    seed = value if value is not None else (next(iter(kwargs.values()), "") if kwargs else "")
    args = _fill_args(tool, seed)
    if args is None:                  # None 才是「猜不出入参」；{} 是「这工具不收参数」
        return None
    log("[MCP] %s 交给 %s/%s" % (capability_name, server, tool.get("name")))
    return call_tool(server, str(tool.get("name") or ""), args)


def enabled():
    return bool(cfg_get("框架.mcp.enable"))


def summary():
    """给自检 / 日志用：当前能接入哪些 MCP 服务。"""
    servers = discover()
    if not servers:
        return "无（用内置 Python 实现）"
    return "、".join("%s(%s)" % (name, os.path.basename(spec["command"]))
                     for name, spec in sorted(servers.items()))
