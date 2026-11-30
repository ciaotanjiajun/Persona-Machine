"""配置加载：多份 YAML 合并、必需项校验、热加载检测。

只负责「读文件 → 得到一份 CFG 字典」，不持有全局，
因此可以被单独导入和测试，不依赖 运行状态，避免循环依赖。

这里不存默认值：配置文件就是唯一真相。缺了哪一项由 required_missing()
点名，启动入口据此拒绝启动。以前代码里也写着同样的数字，改配置不改代码
就是两套真相；配置写错还会被默认值悄悄吃掉，看着一切正常，其实用的旧值。
"""

import os

from ruamel.yaml import YAML

_YAML = YAML()
_YAML.preserve_quotes = True
_YAML.allow_unicode = True

# 网络配置.yaml 能往里写的键。前三个是**监听口**（一个进程一份，端口不能撞）；
# 「主号 + 端点」是**端点表**：一个号一段，谁投递进来（self_id）就用谁的地址回话。
# onebot_url / onebot_token / self_qq 是老写法（只有一个号时的样子），
# 只留着读旧文件：真读了会由 运行状态 合成一条端点，并在控制台里显示成端点表。
NETWORK_KEYS = ("listen_host", "listen_port", "listen_path", "主号", "端点",
                "onebot_url", "onebot_token", "self_qq")

# 必须有的只有监听口。端点那边二选一：要么有 端点: 一段，要么有老的 onebot_url
# —— 两样都没有她不知道该往哪发话，所以那条由 网络缺什么() 单独查。
NETWORK_REQUIRED = ("listen_host", "listen_port", "listen_path")

# 代码会去读的配置项，按「该写在哪个文件」分组。
# 少任何一项，启动入口逐条报出来并退出：宁可开不起来，也不要带着默认值跑。
REQUIRED = {
    "人设卡片.yaml": (
        "persona", "名字", "外貌",
    ),
    # 换装皮肤（2026-11-30 用户：「说了换装是插件了，怎么还在人设里面有服饰」）：
    # 配色 + 服饰 是「她穿什么」（可换、可插件），不该在 人设卡片.yaml 里
    "换装皮肤.yaml": (
        "配色", "服饰",
    ),
    "模型配置.yaml": (
        "context_forget", "context_messages", "context_min_keep",
        "deepseek", "trigger_prefix",
    ),
    "行为规则.yaml": (
        "动作路线.agent.enable", "情绪引擎.arbiter", "生活现场.auto.backlog", "生活现场.auto.daily_greet",
        "生活现场.auto.daily_greet.report_min_gap_minutes",
        "生活现场.auto.play.exclude", "生活现场.auto.play.min_gap_minutes", "生活现场.auto.profile_like",
        "生活现场.auto.qzone_comment", "记忆学习.auto_memory", "框架.concurrency",
        "动作路线.desktop.keep_alive", "记忆学习.diary.every_messages", "记忆学习.diary.inject_recent",
        "记忆学习.diary.keep", "记忆学习.diary.keep_days", "记忆学习.diary.max_chars",
        "网络梗库.image.enable",
        "网络梗库.image.inline_small_kb", "网络梗库.image.max_mb", "网络梗库.image.max_per_msg",
        "网络梗库.image.ocr", "网络梗库.image.ocr_max_chars", "网络梗库.image.ocr_max_kb",
        "网络梗库.image.ocr_max_per_msg", "网络梗库.image_gen", "情绪引擎.interaction",
        "记忆学习.learning.record_own", "框架.mcp.enable",
        "记忆学习.memory_max_chars", "动作路线.paths.downloads",
        "框架.self.panel_inject", "框架.self.public_require_confirm", "框架.self.panel_max_chars",
        "动作路线.shell.max_output", "网络梗库.sticker", "生活现场.voice",
        "框架.watchdog.restart_qq", "框架.watchdog.quiet_minutes", "网络梗库.weather_city",
        "框架.backup.keep", "记忆学习.memory_max_per_user",
        # 从 参数配置.yaml 搬过来的「功能自己的数」（2026-11-26）
        "框架.超时.语音合成", "框架.超时.视频解析", "框架.超时.接口请求", "框架.超时.接口长请求",
        "框架.超时.生图", "框架.间隔.问候检查分钟", "框架.间隔.记忆维护轮询秒",
        "框架.间隔.协议端探活秒", "框架.间隔.协议端失败轮数",
        "框架.间隔.目的提炼分钟", "框架.上限.图片描述缓存", "框架.上限.跨会话发言条数",
        "生活现场.生活.每天事件数", "生活现场.目的.过期小时",
        "记忆学习.记忆.一级天数", "记忆学习.记忆.二级天数", "记忆学习.记忆.三级天数", "记忆学习.记忆.删除天数",
        "记忆学习.记忆.间隔倍数", "记忆学习.记忆.热层字数", "记忆学习.记忆.摘要天数", "记忆学习.记忆.检索条数",
        "记忆学习.记忆.相关阈值", "记忆学习.记忆.向量维度",
        "情绪引擎.情绪.凉得快慢", "情绪引擎.情绪.疲惫恢复", "情绪引擎.情绪.开口基线", "情绪引擎.情绪.信任起手",
    ),
    # 出话规矩 + 平台对接（2026-11-30 用户：照 AstrBot 的 platform_settings 重组：
    # 出话是「所有插件共用的出口」，不属于任何插件；机器参数管她怎么活，这一份管她怎么开口）
    "平台配置.yaml": (
        "出话.hard_chars", "出话.piece_chars", "出话.hard_messages",
        "出话.delay.enable", "出话.delay.max",
        "出话.quote_group", "出话.quote_private", "出话.quote_streak_seconds",
        "出话.gate.private", "出话.gate.group_at", "出话.gate.group_at_soft",
        "出话.gate.group_free", "出话.gate.proactive", "出话.gate.poke",
        "出话.chance",
        "群聊.enable", "群聊.at_only", "群聊.whitelist", "群聊.blacklist", "群聊.memory",
        "群聊.interject.enable", "群聊.interject.quiet_messages", "群聊.interject.quiet_minutes",
        "群聊.interject.at_follow_seconds", "群聊.interject.min_interval_seconds",
        "群聊.interject.max_per_hour", "群聊.interject.at_min_interval_seconds",
        "戳一戳.enable", "戳一戳.back_cooldown_seconds", "戳一戳.random_cooldown_minutes",
        "戳一戳.only_friends", "戳一戳.groups",
        "转发.enable", "转发.max_messages", "转发.max_chars",
        # 平台专属：某一家独有的事（照 AstrBot 的 platform_specific）。
        # 通用规矩不掺某家特有的，各归各（split_douyin 从 出话. 搬过来的）。
        "平台专属.抖音.split",
    ),
    # 通用禁令：一个人格一套，跟账号无关，所以放 数据/ 外层
    "通用规则.yaml": (
        "rules",
    ),
    # 机器自己的节奏：线程节拍、会话缓存、媒体与文件记多久、日志留多大。
    # 功能自己的数（记忆 / 日程 / 生图 / 语音 / 看图 / 接口拓展…）在 行为规则.yaml，
    # 跟着那件本事走 —— 一个数只有一处。
    # 名单是唯一的例外：owners / 私聊准入禁入 是「这个人是谁」，所有本事都照着它
    # 认人（指令权限 / 私聊准入 / 记忆标签 / 定时任务报给谁），所以它是机器基础参数，
    # 不是哪个扩展的选项（2026-11-27 用户：「主人名单不是机器参数吗，在 astrbot 属于基础」）。
    "参数配置.yaml": (
        "基础.定时任务轮询秒", "基础.维护检查分钟", "基础.会话缓存条数",
        "基础.最近媒体有效期秒", "基础.最近文件有效期秒", "基础.事件日志MB",
        "基础.好友申请轮询秒", "owners", "private_whitelist", "private_blacklist",
    ),
    "网络配置.yaml": NETWORK_REQUIRED,
    "密钥配置.yaml": (
        "deepseek.api_key",
    ),
}


def _read_yaml(path):
    """读 YAML；文件不存在或损坏时返回 {}，不抛给调用方。"""
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = _YAML.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def read_secrets(path):
    """读取 密钥配置.yaml。

    每个用途一个字段：
        brain_key: Bot脑子，对话、判断、读图、日程、记忆提炼
        image_key: Bot生图，绘图
        bilibili_sessdata: 老的 B 站网页登录态。**已经不用了**：B 站现在走「连接」的
                           哔哩哔哩协议端（通道/哔哩哔哩.py），cookie 在账号信息.yaml 里。
                           留着只为兼容旧配置，别再往这儿填东西
    """
    out = {}
    if not path or not os.path.exists(path):
        return out
    for key, value in (_read_yaml(path) or {}).items():
        value = str(value or "").strip().strip("'\"")
        if value:
            out[str(key).strip()] = value
    return out


def merge(layers, secrets, network, legacy=None):
    """按顺序叠加多份配置，再合入密钥与网络（纯函数，方便单测）。

    layers 的顺序就是优先级：人设.yaml → 模型.yaml → 行为规则.yaml → 参数.yaml，
    后面的覆盖前面的；网络配置.yaml 永远最后覆盖，且只认 NETWORK_KEYS 里那几个键。
    """
    cfg = {}

    for layer in list(layers) + ([legacy] if legacy else []):
        for key, value in (layer or {}).items():
            # 模型这个槽以前只叫 deepseek，其实它装的是「任意 OpenAI 兼容接口」：
            # 换中转、换厂商、换本地 llama.cpp 都是改 base_url + model 两行。
            # 所以三个名字都认，配置里写 模型: 或 llm: 一样能起来，老配置不用动。
            if key in ("deepseek", "模型", "llm") and isinstance(value, dict):
                cfg.setdefault("deepseek", {}).update(value)
            else:
                cfg[key] = value

    # 中性名字与老名字指同一份：代码里读 CFG["deepseek"] 的地方不用改，
    # 新写的模块可以读 CFG["模型"]，两边看到的是同一个 dict。
    cfg.setdefault("deepseek", {})
    cfg["模型"] = cfg["deepseek"]

    # 密钥：密钥配置.yaml，brain_key 给对话，image_key 给生图
    sec = secrets or {}
    api_key = sec.get("brain_key") or ""
    if api_key:
        cfg.setdefault("deepseek", {})["api_key"] = str(api_key)

    img_key = sec.get("image_key") or ""
    if img_key:
        cfg.setdefault("image_gen", {})["api_key"] = str(img_key)

    # 官方搜索/抓取 key：对话走中转站时可以先不填；填了搜索就优先走
    # api.deepseek.com 的 /v1/tools/search，失败再回落自建抓取。
    search_key = sec.get("search_key") or ""
    if search_key:
        cfg["search_key"] = str(search_key).strip()

    # B 站登录态：搜梗时带上，减少风控并读取评论区
    sess = sec.get("bilibili_sessdata") or ""
    if sess:
        cfg["bilibili_sessdata"] = str(sess).strip()

    # 名单：参数页按「路径首段」分组，摊成顶层键只会挤进「其它参数」，
    # 所以在文件里写成一段 `名单: {owners, private_whitelist, private_blacklist}`，
    # 合并时摊回顶层 —— 代码里 CFG["owners"] 那几十处一行都不用改。
    # 它属于「这个人是谁」，不是某件本事的选项（2026-11-27）。
    名单 = cfg.pop("名单", None)
    if isinstance(名单, dict):
        for _k, _v in 名单.items():
            cfg[str(_k)] = _v

    # 网络：网络配置.yaml 优先级最高，且只覆盖 NETWORK_KEYS 里那几个键
    for key in NETWORK_KEYS:
        if isinstance(network, dict) and key in network:
            cfg[key] = network[key]

    return cfg


def 网络缺什么(cfg):
    """端点那边还缺什么：返回 [(键, 该写在哪个文件)]，空表示够用。

    端点表有两种写法，认一种就行：
      · 端点: 一段（一个号一段，uin / url / token）—— 现在的写法，多号靠它；
      · onebot_url（老写法，只有一个号时的样子）—— 读旧文件的时候用。
    两样都没有 = 她不知道该往哪发话，这跟「漏填一个键」一样是真出错，不是能用默认值糊过去的事。
    """
    端点 = (cfg or {}).get("端点")
    if isinstance(端点, (list, tuple)):
        for 条 in 端点:
            if isinstance(条, dict) and str(条.get("url") or "").strip():
                return []
    if str((cfg or {}).get("onebot_url") or "").strip():
        return []
    return [("端点 或 onebot_url", "网络配置.yaml")]


def load(config_paths, secrets_path="", network_path="", legacy_path=""):
    """读磁盘上的多份配置并合并。config_paths 按优先级从低到高排列。"""
    layers = [_read_yaml(path) for path in config_paths]
    return merge(layers,
                 read_secrets(secrets_path),
                 _read_yaml(network_path),
                 _read_yaml(legacy_path))


def _has(cfg, path):
    """按 'a.b' 一层层找下去，键在就算有（值是空串/0/False 也算有）。"""
    node = cfg
    for part in str(path).split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def required_missing(cfg):
    """返回 [(键, 该写在哪个文件)]；空列表表示配置齐全。

    只在启动时跑一次：配置是人写的，手滑删掉一段、改错缩进都会让键消失，
    与其等到半夜某个功能突然按默认值跑，不如启动就报出来。
    """
    return [(path, where)
            for where, paths in REQUIRED.items()
            for path in paths
            if not _has(cfg, path)]


class Watcher(object):
    """记录文件 mtime，用于「改完自动热加载」。"""

    def __init__(self, *paths):
        self.paths = [p for p in paths if p]
        self._seen = {}

    def changed(self):
        """返回发生变化的文件名列表；首次调用只登记，不算变化。"""
        changed = []
        for path in self.paths:
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            old = self._seen.get(path)
            if old is None:
                self._seen[path] = mtime          # 首次只登记
                continue
            if mtime != old:
                self._seen[path] = mtime
                changed.append(os.path.basename(path))
        return changed


# ---------------------------------------------------------------- 权限
# 谁能用、哪个群能进，全部只读配置，不另写规则；brain 和定时任务都从这里取。
# 这样"谁是管理员"只有一处，不会散落在十几个地方各写一遍。

def _now():
    """拿当前生效的配置（延迟导入：本模块是被 运行状态 导入的，不能在导入期反过来用 CFG）。"""
    from 核心.框架.运行状态 import CFG
    return CFG


# ---------------------------------------------------------------- 名单认人
# 同一个人在 QQ / 哔哩哔哩 / 抖音是不同的号。名单里给号标上平台（`号@平台`），
# 认人时**按 (平台, 号) 锁定** —— 不标平台就跨平台认，容易把别人的号当成主人
# （QQ 的 123 在抖音是另一个人）。平台写法认 中文/英文 都行，归一到这三家。
_台名 = {
    "qq": "QQ", "QQ": "QQ",
    "bili": "哔哩哔哩", "bilibili": "哔哩哔哩", "哔哩": "哔哩哔哩", "哔哩哔哩": "哔哩哔哩",
    "douyin": "抖音", "抖音": "抖音", "tiktok": "抖音",
}


def 认台(名):
    """平台名归一（qq/bilibili/抖音/… → QQ/哔哩哔哩/抖音）。认不出原样返回。"""
    s = str(名 or "").strip()
    return _台名.get(s, _台名.get(s.lower(), s))


def _认号(条目):
    """名单里的一条 → (号, 平台)。平台为空表示「任意平台都算」。

    认三种写法：
      · `号`              → (号, "")       老写法，任意平台
      · `号@平台`          → (号, 平台)     带平台，按平台锁定
      · {号/uid, 平台}    → (号, 平台)     对象写法
    """
    if isinstance(条目, dict):
        号 = str(条目.get("号") or 条目.get("uid") or 条目.get("id") or "").strip()
        return 号, 认台(条目.get("平台") or 条目.get("platform") or "")
    s = str(条目 or "").strip()
    if "@" in s:
        号, _, 台 = s.partition("@")
        return 号.strip(), 认台(台)
    return s, ""


def _名单命中(名单, uid, 平台=None):
    """uid 在不在名单里。平台锁定：条目标了平台就得平台也对上才认；
    条目没标平台（老写法）则任意平台都认。`*` 通配。"""
    uid = str(uid or "").strip()
    台 = 认台(平台) if 平台 else ""
    for 条 in (名单 or ()):
        号, 条台 = _认号(条)
        if 号 == "*":
            return True
        if 号 != uid:
            continue
        # 条目没标平台 → 跨平台认；标了 → 平台得对上
        if not 条台 or not 台 or 条台 == 台:
            return True
    return False


def 名单条目(名单):
    """把名单摊成 [(号, 平台)]，给需要「按平台挑号」的地方用。"""
    return [_认号(条) for 条 in (名单 or ())]


def 主人号(平台=None):
    """主人在这个平台上的号（发消息给主人用）。平台不指定取第一个。

    标了平台的条目优先按平台挑；没有标平台的就退回第一个号。
    """
    表 = 名单条目(_now().get("owners"))
    if not 表:
        return ""
    if 平台:
        台 = 认台(平台)
        for 号, 条台 in 表:
            if 条台 == 台:
                return 号
    return 表[0][0]


def is_admin(uid, 平台=None):
    """是不是主人（owners 里认）。按 (平台, 号) 锁定；条目没标平台的跨平台认。"""
    return _名单命中(_now().get("owners"), uid, 平台)


def _事件台(事件):
    """从 OneBot 事件认出这条消息来自哪个平台（QQ/哔哩哔哩/抖音）。

    认 self.platform（协议端报的），认不出退回 QQ —— 跟 通道/协议适配.事件平台
    同一套口径，但这层不能 import 通道（配置加载是最底层），所以自带一份精简版。
    """
    if not isinstance(事件, dict):
        return "QQ"
    自己 = 事件.get("self")
    if isinstance(自己, dict):
        名 = 认台(自己.get("platform"))
        if 名 in ("QQ", "哔哩哔哩", "抖音"):
            return 名
    名 = 认台(事件.get("平台"))
    return 名 if 名 in ("QQ", "哔哩哔哩", "抖音") else "QQ"


def 事件认主(事件):
    """这条事件的发送者是不是主人（认 (平台, 号)）。对话大脑等直接拿事件来判。"""
    if not isinstance(事件, dict):
        return False
    uid = 事件.get("user_id") or (事件.get("sender") or {}).get("user_id")
    return is_admin(uid, _事件台(事件))


def private_allowed(uid, 平台=None):
    """私聊是否放行：黑名单优先，白名单留空表示所有人。"""
    cfg = _now()
    if _名单命中(cfg.get("private_blacklist"), uid, 平台):
        return False
    white = cfg.get("private_whitelist") or ()
    if not white:
        return True
    return _名单命中(white, uid, 平台)


def group_allowed(gid, 平台=None):
    """群是否放行：名单留空 = 不开放任何群。"""
    cfg = _now()
    if _名单命中(cfg.get("group_blacklist"), gid, 平台):
        return False
    return _名单命中(cfg.get("group_whitelist") or (), gid, 平台)


def member_blocked(uid):
    """群成员黑名单（在群放行之后单独判断，'*' 放行时仍然生效）。"""
    uid = str(uid)
    black = [str(x) for x in (_now().get("group_blacklist") or ())]
    return uid in black
