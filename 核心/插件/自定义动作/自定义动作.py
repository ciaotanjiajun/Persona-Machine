# 自定义动作 | 自动维护：否 | 抄 NRM 的 custom-actions/*.mjs 架构，改成 Python
# 用法：把 .py 文件丢进 数据/伊蕾娜/自定义动作/ 目录，每个文件导出：
#   ACTIONS = [{"name":..., "description":..., "parameters":..., "run":...}, ...]
#   或者用 @tool 装饰器
# 加载：每次调用 _tools_now() 时热加载（改完文件不用重启，下一轮生效）
# 权限：在 文件头用 # @require-owner 标注只给主人用

import sys
import importlib.util
import traceback
from pathlib import Path

# 项目根
_ROOT = Path(__file__).resolve().parent.parent
_DATA = _ROOT / "数据"

# 插件目录：数据/伊蕾娜/自定义动作/
# 多账号时按人格名分子目录
_PLUGINS_DIR_CACHE = {}


def _plugins_dir(persona="伊蕾娜"):
    """插件目录：数据/<人格>/自定义动作/，不存在就建一个。"""
    d = _DATA / persona / "自定义动作"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _current_persona():
    """当前人格名：从 人设卡片.yaml 读，读不到就默认伊蕾娜。"""
    try:
        from 核心.框架.运行状态 import persona_name
        return persona_name() or "伊蕾娜"
    except Exception:
        return "伊蕾娜"


class PluginError(Exception):
    pass


def _load_plugin(path: Path):
    """加载单个插件文件，返回它导出的 ACTIONS 列表。"""
    try:
        spec = importlib.util.spec_from_file_location(path.stem, str(path))
        if spec is None or spec.loader is None:
            return []
        mod = importlib.util.module_from_spec(spec)
        # 给插件一个好用的命名空间
        mod.__dict__.setdefault("tool", tool)
        spec.loader.exec_module(mod)
        actions = getattr(mod, "ACTIONS", None)
        if not isinstance(actions, list):
            return []
        return [a for a in actions if isinstance(a, dict) and a.get("name")]
    except Exception as e:  # noqa: BLE001
        # 插件有 bug 不该拖垮主流程
        traceback.print_exc()
        print(f"[自定义动作] 加载 {path.name} 失败: {e}", file=sys.stderr)
        return []


def tool(name, description, parameters=None, require_owner=False):
    """装饰器：把一个函数包成动作定义。

    @tool("my_action", "干某事", {"arg": {"type": "string"}})
    def my_action(args):
        return "结果"
    """
    def deco(fn):
        return {
            "name": name,
            "description": description,
            "parameters": parameters or {"type": "object", "properties": {}},
            "run": fn,
            "require_owner": require_owner,
        }
    return deco


def _scan_plugins():
    """扫插件目录，返回 (tools, runners)。

    tools: OpenAI function-calling 格式
    runners: name -> (fn, require_owner)
    """
    persona = _current_persona()
    d = _plugins_dir(persona)
    tools = []
    runners = {}
    for p in sorted(d.glob("*.py")):
        if p.name.startswith("_"):
            continue
        for a in _load_plugin(p):
            name = a["name"]
            if name in runners:
                continue
            tools.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": a.get("description", ""),
                    "parameters": a.get("parameters", {"type": "object", "properties": {}}),
                }
            })
            runners[name] = (a.get("run"), bool(a.get("require_owner")))
    return tools, runners


_CACHE = {"ts": 0.0, "tools": [], "runners": {}}
_CACHE_TTL = 2.0  # 秒：改完文件 2 秒内生效，别每轮都扫盘


def get_tools():
    """拿当前可用的自定义动作工具（带 2 秒缓存）。"""
    import time
    now = time.time()
    if now - _CACHE["ts"] > _CACHE_TTL:
        _CACHE["tools"], _CACHE["runners"] = _scan_plugins()
        _CACHE["ts"] = now
    return _CACHE["tools"]


def run_action(name, args, is_owner=False):
    """执行一个自定义动作。返回 (ok, result_str)。"""
    if not _CACHE["runners"]:
        _CACHE["tools"], _CACHE["runners"] = _scan_plugins()
    entry = _CACHE["runners"].get(name)
    if not entry:
        return False, f"没有叫 {name} 的自定义动作"
    fn, require_owner = entry
    if require_owner and not is_owner:
        return False, "这个动作只给主人用"
    try:
        result = fn(args or {})
        return True, str(result)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return False, f"{type(e).__name__}: {e}"


def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("动作.get_tools", get_tools)
        注册能力("动作.run_action", run_action)
    except Exception:            # noqa: BLE001
        pass


_注册能力()
