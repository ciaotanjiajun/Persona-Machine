"""配置加载、端点表与按号路由。

配置是唯一真相；端点表一个号一段；当前线程的号只放线程局部上下文。
"""


import os

from core.framework.path import (PERSONA_PATH, REPLY_PATH, RULES_PATH, PLATFORM_PATH, OUTFIT_PATH,
    PLUGINS_PATH, BEHAVIOR_PATH, PARAMS_PATH, SECRETS_PATH, NETWORK_PATH, 人格根, _读平铺yaml)
from core.framework.context import 当前号
from core.framework.logger import log
from core.framework.config_load import (NETWORK_KEYS, 网络缺什么, Watcher, load as _load_cfg,
                              required_missing)



CFG = _load_cfg([PERSONA_PATH, REPLY_PATH, RULES_PATH, PLATFORM_PATH, OUTFIT_PATH, *PLUGINS_PATH,
                 BEHAVIOR_PATH, PARAMS_PATH],
                secrets_path=SECRETS_PATH, network_path=NETWORK_PATH)

def 端点表():
    """[{uin, url, token}] —— 网络配置.yaml 的 端点: 一段。"""
    出 = []
    原 = CFG.get("端点")
    if isinstance(原, (list, tuple)):
        for 条 in 原:
            if not isinstance(条, dict):
                continue
            址 = str(条.get("url") or "").strip()
            if not 址:
                continue
            出.append({"uin": str(条.get("uin") or "").strip(),
                       "url": 址,
                       "token": str(条.get("token") or "").strip().strip("'\""),
                       # 平台写在配置里，不靠事件猜：查「这个号是谁」时不用先去翻日志
                       "平台": str(条.get("平台") or "").strip()})
    return 出


def 主号():
    """默认替谁干活 = 端点表第一个号（表顺序稳定，不因为重启换人出面）。"""
    表 = 端点表()
    return 表[0]["uin"] if 表 else ""


def 端点(号=""):
    """按 self_id 找这一段的端点；没给号就找主号；找不到返回 None（**不拿别的号替**）。"""
    表 = 端点表()
    if not 表:
        return None
    要找 = str(号 or "").strip()
    if not 要找:
        return 表[0]
    for 条 in 表:
        if 条["uin"] == 要找:
            return 条
    return None

def 端点当前():
    """这一条线程该用哪一段端点：当前号 → 主号；当前号不在表里就**不回话**，
    免得拿别人的号去说（宁可不说，也别用错身份）。"""
    号 = 当前号()
    if 号:
        条 = 端点(号)
        if 条:
            return 条
        log("[端点] %s 不在端点表里，这条线程不发话（网络配置.yaml 缺这个号）" % 号)
        return None
    return 端点()


def 我的号():
    """眼下这个动作该以谁的号出面：当前线程的号 → 主号（再不行就没问到）。"""
    return 当前号() or 主号() or str(SELF_QQ.get("v") or "")

def _detect_self_qq():
    """机器人自己的号 = 端点表第一个号。"""
    表 = 端点表()
    return 表[0]["uin"] if 表 else ""

def 端口占用者(端口, 排除=""):
    """数据/<人格>/网络配置.yaml 里，listen_port 撞上这个端口的**别人**叫什么。

    几个人格各跑一个进程，端口撞了第二个进程根本绑不上 —— 启动时直接说清是谁占了，
    不要让人对着「Address already in use」猜。
    """
    try:
        口 = int(端口)
    except (TypeError, ValueError):
        return ""
    try:
        名们 = sorted(os.listdir(人格根))
    except OSError:
        return ""
    for 名 in 名们:
        目 = os.path.join(人格根, 名)
        if not os.path.isdir(目) or 名.startswith((".", "_")) or 名 == str(排除):
            continue
        值 = _读平铺yaml(os.path.join(目, "网络配置.yaml"))
        if not 值:
            continue
        try:
            别的口 = int(str(值.get("listen_port") or 0))
        except ValueError:
            continue
        if 别的口 == 口:
            return 名
    return ""


SELF_QQ_DIR = _detect_self_qq()                       # 机器人 QQ 号（端点表 主号）

SELF_QQ = {"v": SELF_QQ_DIR if SELF_QQ_DIR.isdigit() else ""}
SELF_NICK = {"v": ""}      # 她自己的 QQ 昵称，用到时再问接口，认不出就是空串

def cfg_get(path):
    """按 'a.b.c' 取值。取不到就当场报出这个键，不返回代码里写死的默认值。

    配置是唯一真相：默认值写在代码里的后果是改配置不生效、过一阵还会跟配置对不上，
    所以缺项交给启动校验拦（见下面的 REQUIRED 检查），运行期再缺就是真出错。
    """
    node = CFG
    for key in str(path).split("."):
        if not isinstance(node, dict):
            raise KeyError(path)
        try:
            node = node[key]
        except KeyError:
            raise KeyError(path) from None
    return node

# 插件双模式的唯一真源：
#   预设     = 固定概率 / 固定规则档（可预测、省模型调用）
#   模型判断 = AI 判断档（每次让模型决定）
# 两档名、归一规则、兜底都收在这一处，各插件只调用下面的语义化判定，
# 不再各自写 `== "预设"` / `!= "model_judge"` 这类反向条件。
模式档 = ("预设", "model_judge")
# 页面下拉和 yaml 里写的是中文「模型判断」，代码/老配置写的是 model_judge，
# 两者指同一档（AI 判断），统一归一到 model_judge。
# 2026-12-30 修复：出话.gate.* 配「模型判断」时旧实现不认中文，落回默认「预设」，
# 于是按 gate_chance 掷概率（群里插话 50%）且直接 return True 绕过频率硬闸，
# 导致群里主动搭话异常频繁；认下中文别名后，「模型判断」才真正走读空气 + 频率闸。
模型判断别名 = ("模型判断", "model_judge")
默认模式 = "model_judge"


def 模式归一(v, 默认=默认模式) -> str:
    """把任意配置值归一到 模式档 之一；没配、写错、非字符串一律落回默认档。"""
    s = str(v or "").strip()
    if s == "预设":
        return "预设"
    if s in 模型判断别名:
        return "model_judge"
    return 默认


def 插件模式(名: str, 默认=默认模式) -> str:
    """这个插件现在是哪一档：'预设' / 'model_judge'。没配/写错按默认档。"""
    try:
        v = cfg_get("%s.模式" % 名)
    except KeyError:
        return 默认
    return 模式归一(v, 默认)


def 是预设(名: str) -> bool:
    """该插件是否走固定概率 / 固定规则档。"""
    return 插件模式(名) == "预设"


def 是模型判断(名: str) -> bool:
    """该插件是否走 AI 判断档。"""
    return 插件模式(名) == "model_judge"

_CFG_WATCHER = Watcher(PERSONA_PATH, REPLY_PATH, RULES_PATH, PLATFORM_PATH, OUTFIT_PATH, *PLUGINS_PATH,
                       BEHAVIOR_PATH, PARAMS_PATH, SECRETS_PATH, NETWORK_PATH)


def maybe_reload_config():
    """三份配置任一变更就热加载（端口/监听地址/token 除外）。"""
    changed = _CFG_WATCHER.changed()
    if not changed:
        return
    new = _load_cfg([PERSONA_PATH, REPLY_PATH, RULES_PATH, PLATFORM_PATH, OUTFIT_PATH, *PLUGINS_PATH,
                     BEHAVIOR_PATH, PARAMS_PATH],
                    secrets_path=SECRETS_PATH, network_path=NETWORK_PATH)
    miss = required_missing(new)
    if miss:
        log("热加载没生效：%s 缺 %s（补回来再存一次）"
            % ("、".join("%s" % w for _p, w in miss),
               "、".join(p for p, _w in miss)))
        return
    keep = {k: CFG.get(k) for k in NETWORK_KEYS}
    CFG.update(new)
    CFG.update(keep)        # 网络配置要重启才生效
    log("检测到 %s 变更，已热加载（端口/token 需重启）" % "、".join(changed))
