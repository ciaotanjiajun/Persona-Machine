# 动作路线 | 自动维护：否
# 合并自：操作路线.py（路线记忆）+ 动作权限.py（风险分级）+ 自定义动作.py（自定义动作加载）
# 三块：路线（走过就记住）· 动作权限（谁能不能用）· 自定义动作（丢 py 文件即插件）

import importlib
import importlib.util
import re
import time
from core.framework.runtime_state import _data_path, log, yaml_dump, yaml_load, TS_FMT
import sys
import traceback
from pathlib import Path


#### ===== 操作路线 ===== ####

"""操作路线：走过一次就记住，下次照着走；走不通就退回重探。

参考 chenkezhen480/evolution-computer-use 的「自进化」那套：第一次一步步探，
第二次记住路，第三次直接走；环境一变就先退回旧路，旧路不通再重新探一条记下来。
区别在于——那边是 Windows + 独立 Edge，本机一个浏览器都没有，所以这里记的是
**桌面操作**：开软件、滚动、点、截图。

存的是「目标 → 步骤摘要 + 验证关键词 + 成功/失败计数」，给人看也够，给模型看也够；
不做严格回放（回放一旦对不上坐标就是死路），让模型按摘要自己走，走不通它会重探。
"""



ROUTE_PATH = _data_path("路线状态.yaml")
MAX_ROUTES = 60          # 只留最近用得多的那些，别无限长
FAIL_LIMIT = 2           # 同一条连续失败两次就丢掉，让它重新探


def _load():
    doc = yaml_load(ROUTE_PATH, {}) or {}
    rows = doc.get("路线") if isinstance(doc, dict) else {}
    return rows if isinstance(rows, dict) else {}


def _save(rows):
    yaml_dump(ROUTE_PATH, {"路线": rows})


def _key(goal):
    """目标名：去掉称呼和标点，压成一句短话当键。"""
    t = re.sub(r"@\S+", " ", str(goal or ""))
    t = re.sub(r"[，。！？、,.!?~～\s]+", "", t)
    return t[:24] or "（没说清）"


def _grams(text):
    t = str(text or "")
    return {t[i:i + 2] for i in range(max(0, len(t) - 1))}


def find(goal, limit=2):
    """按相似度找走过的路线：返回 [(名字, 记录)]。

    「预设」档：按字面相似度找（可预测、省一次调用）。
    「模型判断」档：把候选摆给模型，认不认得出同一条路是它的事。
    """
    rows = _load()
    if not rows or not goal:
        return []
    from core.framework.runtime_state import 是模型判断
    if 是模型判断("动作路线"):
        try:
            from core.framework.model_judge import _query
            候 = "\n".join("- %s：%s" % (n, str(r.get("步骤") or ""))
                          for n, r in list(rows.items())[:20])
            data = _query(
                "目标是「%s」。下面这些走过的路线里，哪一条最像同一件事？"
                "只回序号（1 起），都不像回 0。\n%s" % (goal, 候),
                '{"pick": 0}', max_tokens=20)
            if isinstance(data, dict):
                i = int(data.get("pick") or 0)
                if 1 <= i <= len(rows):
                    name = list(rows.keys())[i - 1]
                    return [(name, rows[name])]
        except Exception:                         # noqa: BLE001
            pass
        return []
    mine = _grams(_key(goal))
    scored = []
    for name, rec in rows.items():
        if not isinstance(rec, dict):
            continue
        score = len(mine & _grams(name))
        if score >= 2:
            scored.append((score, name, rec))
    scored.sort(key=lambda x: (-x[0], -int(x[2].get("成功") or 0)))
    return [(name, rec) for _s, name, rec in scored[:limit]]


def record(goal, steps, expect="", ok=True):
    """记一条路线：同一个目标只留最新那份，成功次数累加。"""
    steps = [str(x) for x in (steps or []) if str(x).strip()][:12]
    if not steps:
        return None
    rows = _load()
    name = _key(goal)
    rec = rows.get(name) if isinstance(rows.get(name), dict) else {}
    rec.update({
        "步骤": steps,
        "验证": str(expect or "")[:60],
        "成功": int(rec.get("成功") or 0) + (1 if ok else 0),
        "失败": 0 if ok else int(rec.get("失败") or 0) + 1,
        "最后": time.strftime(TS_FMT),
    })
    rows[name] = rec
    if len(rows) > MAX_ROUTES:                    # 只留最近用过的
        order = sorted(rows.items(), key=lambda kv: str((kv[1] or {}).get("最后") or ""))
        for old, _v in order[:len(rows) - MAX_ROUTES]:
            rows.pop(old, None)
    _save(rows)
    log("[路线] 记下「%s」：%s" % (name, " → ".join(steps)[:60]))
    return name


def fail(goal, why=""):
    """这条路没走通：失败计数 +1，连续两次就丢掉（让它重新探）。"""
    rows = _load()
    name = _key(goal)
    rec = rows.get(name)
    if not isinstance(rec, dict):
        return False
    rec["失败"] = int(rec.get("失败") or 0) + 1
    rec["最后"] = time.strftime(TS_FMT)
    if rec["失败"] >= FAIL_LIMIT:
        rows.pop(name, None)
        log("[路线] 「%s」连着 %d 次没走通，丢掉，下次重新探（%s）"
            % (name, rec["失败"], why or "没说原因"))
    else:
        log("[路线] 「%s」没走通（第 %d 次），先留着" % (name, rec["失败"]))
    _save(rows)
    return True


def route_prompt(goal, limit=2):
    """把相关的旧路摆进提示词：照着走，走不通就自己重探。"""
    hits = find(goal, limit=limit)
    if not hits:
        return ""
    lines = []
    for name, rec in hits:
        steps = rec.get("步骤") or []
        if not steps:
            continue
        line = "- %s：%s" % (name, " → ".join(str(s) for s in steps))
        if rec.get("验证"):
            line += "（做完应该能看到「%s」）" % rec["验证"]
        if int(rec.get("成功") or 0) > 1:
            line += "（走过 %d 次）" % int(rec["成功"])
        lines.append(line)
    if not lines:
        return ""
    return ("\n\n【你走过的路】以前办过类似的事，可以照这个走；"
            "环境变了走不通，就退回来自己重新找一条，别硬撞：\n" + "\n".join(lines))


def report(limit=8):
    """面板/自检用：现在记住了哪些路。"""
    rows = _load()
    order = sorted(rows.items(), key=lambda kv: str((kv[1] or {}).get("最后") or ""),
                   reverse=True)[:limit]
    return ["%s（成 %s / 败 %s）：%s" % (k, (v or {}).get("成功", 0), (v or {}).get("失败", 0),
                                    " → ".join((v or {}).get("步骤") or [])[:60])
            for k, v in order]


#### ===== 动作权限 ===== ####

# 动作权限分级 | 抄 NRM 的 neronet-actions.json profiles
# 每个动作标 risk：low=闲聊/查、mid=发/写、high=删/踢/退/管
# 配置：行为规则.yaml 的 动作风险 看开关
# 默认：high 给主人、mid 给主人+群管理、low 全开

RISK = {
    # ---- low：只读/闲聊 ----
    "web_search": "low", "meme_wiki": "low", "recall_history": "low",
    "read_document": "low", "desktop_state": "low", "today_schedule": "low",
    "screenshot": "low", "screen_look": "low", "desktop_set": "mid",
    "fetch_msg": "low", "fetch_history": "low",
    "list_requests": "low", "qzone_list": "low", "qzone_detail": "low",
    "group_announce_list": "low",
    "fetch_ptt_text": "low",

    # ---- mid：写/发 ----
    "remember": "mid", "save_image": "mid", "set_reminder": "mid",
    "draw_image": "mid", "set_signature": "mid", "post_qzone": "mid",
    "open_app": "mid", "mouse_click": "mid", "mouse_scroll": "mid",
    "type_text": "mid", "scroll_page": "mid",
    "send_json_card": "mid", "fav_sticker": "mid",
    "qzone_comment": "mid", "qzone_like": "mid", "qzone_set_right": "mid",
    "group_announce": "mid", "mark_read": "mid",
    "bili_browse": "low", "bili_watch": "low", "bili_act": "mid",
    "bili_post": "mid", "bili_dm": "mid",
    "douyin_browse": "low", "douyin_watch": "low", "douyin_share": "mid",
    "douyin_act": "mid",

    # ---- high：删/踢/管/退 ----
    "run_command": "high",
    "group_kick": "high", "group_mute": "high", "group_mute_all": "high",
    "group_set_admin": "high", "group_set_card": "high",
    "group_set_name": "high", "group_set_title": "high",
    "group_leave": "high", "qzone_delete": "high",
    "approve_friend": "high", "approve_group": "high",
}

# 默认门槛：谁能不能用某一档
DEFAULT_GATE = {
    "low": "anyone",       # 群友也能用
    "mid": "member",       # 群成员（含主人）
    "high": "owner",       # 只主人
}


def action_risk(name):
    return RISK.get(str(name), "mid")


def can_run(name, is_owner=False, is_member=True):
    """这一档的动作这人能不能用。"""
    risk = action_risk(name)
    gate = DEFAULT_GATE.get(risk, "mid")
    if gate == "anyone":
        return True
    if gate == "member":
        return bool(is_member or is_owner)
    return bool(is_owner)


def allow(action_name, role="anyone", config=None):
    """配置覆盖默认门槛。config: {动作名: 'anyone'|'member'|'owner'}"""
    if config and action_name in config:
        gate = config[action_name]
    else:
        gate = DEFAULT_GATE.get(action_risk(action_name), "mid")
    if gate == "anyone":
        return True
    if gate == "member":
        return role in ("member", "owner")
    return role == "owner"


#### ===== 自定义动作 ===== ####

# 自定义动作 | 自动维护：否 | 抄 NRM 的 custom-actions/*.mjs 架构，改成 Python
# 用法：把 .py 文件丢进 数据/伊蕾娜/自定义动作/ 目录，每个文件导出：
#   ACTIONS = [{"name":..., "description":..., "parameters":..., "run":...}, ...]
#   或者用 @tool 装饰器
# 加载：每次调用 _tools_now() 时热加载（改完文件不用重启，下一轮生效）
# 权限：在 文件头用 # @require-owner 标注只给主人用


# 数据根：机器根/数据/（自定义动作放在 数据/<人格>/自定义动作/）
# 用 运行状态.机器根 拿绝对路径，别用 __file__ 拼（搬目录就崩）
def _data_root():
    try:
        from core.framework.runtime_state import 机器根
        return Path(机器根) / "数据" / "人格"
    except Exception:
        return Path(机器根) / "数据" / "人格"

# 插件目录：数据/伊蕾娜/自定义动作/
# 多账号时按人格名分子目录
_PLUGINS_DIR_CACHE = {}


def _plugins_dir(persona="伊蕾娜"):
    """插件目录：数据/<人格>/自定义动作/，不存在就建一个。"""
    d = _data_root() / persona / "自定义动作"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _current_persona():
    """当前人格名：从 人设卡片.yaml 读，读不到就默认伊蕾娜。"""
    try:
        from core.framework.runtime_state import persona_name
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

    第三个参数是**属性表**，不是完整的 JSON Schema：这里补上 type/properties。
    以前原样透传，等于给上游递了一份假 schema —— 参数名叫 title 时正好撞上
    JSON Schema 的关键字，中转站解析工具定义时直接崩，报 502
    「Upstream service temporarily unavailable」，看着像上游抽风，其实是自己发的报文不合法。
    """
    params = dict(parameters or {})
    if "type" not in params or "properties" not in params:
        params = {"type": "object", "properties": params}

    def deco(fn):
        return {
            "name": name,
            "description": description,
            "parameters": params,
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
        from core.framework.capability import 注册能力
        注册能力("路线.record", record)
        注册能力("路线.fail", fail)
        注册能力("路线.route_prompt", route_prompt)
        注册能力("动作.get_tools", get_tools)
        注册能力("动作.run_action", run_action)
        注册能力("动作.can_run", can_run)
        # UI Schema：插件自己定义 UI，框架只负责加载和显示
        注册能力("动作路线.ui_schema", {
            "段": [
                {
                    "标题": "这几件小功能",
                    "类型": "chips",
                    "数据源": "项",
                    "字段": {"名": "名", "状态": "开"}
                },
                {
                    "标题": "统计信息",
                    "类型": "kv",
                    "数据源": "动作",
                    "字段": {
                        "状态": "状态",
                        "数量": "数量",
                        "最后更新": "最后更新"
                    }
                }
            ]
        })
    except Exception:            # noqa: BLE001
        pass


_注册能力()
