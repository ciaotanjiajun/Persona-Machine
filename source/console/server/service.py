#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务.py —— 机器人控制台（「她」的控制台，不是连接那一侧的）

## 这个文件管什么

机器人自己的一摊：人格、记忆、对话、情绪、模型、参数、日志、日子过得怎么样。
分类照着 AstrBot 的 WebUI 摆（概览 / 平台 / 模型 / 人格 / 记忆 / 对话 / 情绪 / 参数 / 日志）。

## 和连接控制台（Bot/连接/面板/）的关系

**没有关系，也不许有关系。**

    连接控制台  管「怎么连上 QQ」：人格 → 软件 → 账号 → 每个号一个 OneBot 端点
    这个控制台  管「她是谁、记得什么、今天怎么样」

协议端只是把软件的接口翻成 OneBot 递给机器人，它不该知道记忆、人设、情绪这些东西；
反过来，机器人也不该知道底下的协议端是自研的还是别家的 —— 对它来说只有一张**端点表**
（`数据/人格/<人格>/网络配置.yaml` 的 `端点:`，一个号一段：uin / 地址 / token）。
两边各自一个网页，各自读自己那一半的文件，谁也不 import 谁。

## 为什么不 import 机器/核心/运行状态.py

那个模块**一被 import 就清临时文件**，
还可能跟正在跑的机器人抢同一份 yaml。控制台是旁观者：只读、只改值，不搬文件。
所以这里自己读 yaml（PyYAML 的 C 加载器），自己按 (mtime,size) 缓存。

## 改值（参数页）的做法

人一条条挑出来的 yaml，注释本身就是说明，**不能被重排**。
所以不「读成对象再 dump 回去」，而是扫出每个 `键: 标量值` 的行号，只替换那一行的值段：
行首缩进、行尾注释对齐、上下文一个字节不动。写之前先备份，写完重扫核对，对不上整份还原。

用法：
    python3 机器/控制台/服务.py                # 按 控制台/控制台配置.yaml 起（默认 127.0.0.1:8100）
    python3 机器/控制台/服务.py --端口 8100    # 临时覆盖
"""

import glob
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.parse

# 服务.py 在 控制台/服务端/ 里，但 index.html / 静态 / 脚本 都在它上一层 控制台/ 下。
# 本层 指「控制台根」（这些资源的基准），服务端目录单独记（import 同目录的 配置名词 等）。
服务端 = os.path.dirname(os.path.abspath(__file__))         # Bot/机器/源码/控制台/服务端
本层 = os.path.dirname(服务端)                              # Bot/机器/源码/控制台
src根 = os.path.dirname(本层)                               # Bot/机器/src
机器根 = os.path.dirname(src根)                             # Bot/机器（机器人本体）
Bot根 = os.path.dirname(机器根)                              # Bot（它旁边还住着 连接/ 和 备份/）
数据根 = os.path.join(机器根, "数据")
运行根 = os.path.join(数据根, "运行")
日志根 = os.path.join(数据根, "日志")
媒体根 = os.path.join(数据根, "media")
素材根 = os.path.join(数据根, "素材")
配置根 = os.path.join(数据根, "config")
人格根 = os.path.join(数据根, "人格")
备份根 = os.path.join(Bot根, "backup")     # 备份刻意留在顶层：它是两边的历史副本

单元 = "persona-machine"          # 机器人自己的 systemd 单元：面板说的「在跑」就是它
配置件 = os.path.join(本层, "console_config.yaml")

# 跟 核心/框架/运行状态.TS_FMT 同款。本文件不 import 运行状态（一 import 就清临时文件），本地抄一份。
TS_FMT = "%Y-%m-%d %H:%M:%S"

# ---------------------------------------------------------------- 自己带的共用件
# 机器人控制台**不 import 连接侧任何东西**：两个项目是独立的，只走 HTTP 说话。
# 这两样（两端状态 / 访问）在 机器/控制台/脚本库/ 下有自己的一份副本，
# 和连接那份是两份独立文件 —— 改一边不会把另一边拽坏，代价是要改两遍。
# （2026-12-03 修：以前加的是 本层/前端，可 两端状态/访问 实际在 本层/脚本，
#  服务端/ 那一层往里 import 就 ModuleNotFoundError —— 改加 脚本/。）
_脚本 = os.path.join(本层, "scripts")   # 本层=console/，脚本在 console/scripts/
if _脚本 not in sys.path:
    sys.path.insert(0, _脚本)
_服务端 = 服务端
if _服务端 not in sys.path:
    sys.path.insert(0, _服务端)      # 同目录的 配置名词 / 扩展清单 / 人格
import persona as 人格共享  # noqa: E402

# 机器/src（核心.框架 包在 核心/框架/）
if src根 not in sys.path:
    sys.path.insert(0, src根)
import sides as 两端状态  # noqa: E402
import access as 访问  # noqa: E402
import config_terms as 配置名词  # noqa: E402      # 配置的中文名：机器人自己的事
import manifest as 扩展清单  # noqa: E402      # 本目录
from text_edit import (  # noqa: E402  参数页文本级 YAML 编辑（保留注释/顺序）
    _去注释, _引号跨行, _类型, 扫参数, _写成值, _改参数, _备一份)
from state_read import 读状态, _状态缓存  # noqa: E402  状态卡 YAML 读取（共用缓存）
from endpoint_edit import (  # noqa: E402  端点表文本级编辑（保留注释/顺序）
    _端点键行, _单引号, _条值, _拆端点组, _写端点条, _存端点表)
import persona as 人格共享  # noqa: E402
from core.framework.config_load import openai_chat_url
from core.framework.direct import 直连 as _直连

# 服务.py 不导入机器人运行状态，模型地址规范化在配置加载模块里保持纯函数。
# 这台控制台自己的配置键：中文名 → (类型, 默认值)
配置键 = [("监听地址", "文本", "127.0.0.1"),
          ("监听端口", "数字", 8100),
          ("自动开浏览器", "开关", True),
          ("刷新间隔", "数字", 3),
          # 留空＝不校验（跟以前一模一样）。只有「监听地址不是本机」+「这儿写了东西」
          # 同时成立，外面那条路才要令牌；本机访问永远不要 —— 不会把人锁在门外。
          ("访问令牌", "文本", "")]


# ---------------------------------------------------------------- 读文件
def 读平铺(路径):
    """只读不等价于 yaml 全量：小文件（网络配置这种）直接解成 dict。读不到就 {}。"""
    try:
        import yaml as _y
        with open(路径, encoding="utf-8") as f:
            值 = _y.safe_load(f)
    except Exception:  # noqa: BLE001 —— 配置写坏了不该把整页拖死
        return {}
    return 值 if isinstance(值, dict) else {}


def _读尾巴(路径, 行数):
    """从文件尾部读最后 行数 行。日志十几兆，只 seek 到靠近末尾的位置。"""
    try:
        with open(路径, "rb") as f:
            f.seek(0, 2)
            大小 = f.tell()
            块 = max(int(行数) * 220, 65536)
            f.seek(max(0, 大小 - 块))
            文 = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    行 = 文.splitlines()
    if 块 < 大小 and 行:
        行 = 行[1:]                       # 从中间切进去的第一行多半是半截
    return 行[-int(行数):] if 行数 else 行


def _读服务(单元名, 行数):
    """服务输出尾巴：和 启动.sh 一样落 数据/日志/<单元>.log，不依赖 journald。"""
    名 = str(单元名 or "").strip()
    if 名.endswith(".service"):
        名 = 名[:-8]
    路 = os.path.join(日志根, 名 + ".log")
    if not os.path.isfile(路):
        路 = os.path.join(日志根, 单元 + ".log")
    return _读尾巴(路, int(行数))


_文件量缓存 = {}


def _记文件(路径):
    """行数 + 大小。按 (mtime, size) 记住 —— 别每次刷新都把 15MB 的全档重数一遍。"""
    try:
        st = os.stat(路径)
    except OSError:
        return {"行数": 0, "大小": 0}
    键 = (st.st_mtime_ns, st.st_size)
    中 = _文件量缓存.get(路径)
    if 中 and 中[0] == 键:
        return 中[1]
    行 = 0
    try:
        with open(路径, "rb") as f:
            while True:
                块 = f.read(1 << 20)
                if not 块:
                    break
                行 += 块.count(b"\n")
    except OSError:
        pass
    结果 = {"行数": 行, "大小": st.st_size}
    _文件量缓存[路径] = (键, 结果)
    return 结果


def _数条(路径, 前缀):
    """数有多少行以某前缀开头 —— 记忆卡这种「结构固定、量又大」的文件用它，
    比整份解析快两个数量级。"""
    n = 0
    try:
        with open(路径, encoding="utf-8", errors="replace") as f:
            for 行 in f:
                if 行.startswith(前缀):
                    n += 1
    except OSError:
        pass
    return n


def _时刻(值):
    """epoch 和 '2026-11-20 12:39:51' 都认，统一成人话。"""
    if 值 in (None, "", 0):
        return ""
    if isinstance(值, (int, float)) and 值 > 10 ** 9:
        return time.strftime("%m-%d %H:%M", time.localtime(值))
    return str(值)


def _人读(字节):
    if not 字节:
        return "0 B"
    if 字节 < 1024:
        return "%d B" % 字节
    for 单位 in ("KB", "MB", "GB"):
        字节 /= 1024.0
        if 字节 < 1024:
            return "%.1f %s" % (字节, 单位)
    return "%.1f TB" % (字节 / 1024.0)


def _占盘(st):
    """实际占多少盘：按块算，不是按内容长度（16MB 的 jsonl 占盘就是 16MB，
    但一堆小文件差得远）。要跟人说「清它能省多少」，就得说块。"""
    return (getattr(st, "st_blocks", 0) or 0) * 512 or st.st_size


def _量的(路径):
    """(文件数, 占盘字节)。目录递归，文件直接算。"""
    try:
        st = os.lstat(路径)
    except OSError:
        return 0, 0
    if not os.path.isdir(路径) or os.path.islink(路径):
        return 1, _占盘(st)
    n = b = 0
    for 根, _目们, 文件们 in os.walk(路径):
        for f in 文件们:
            路2 = os.path.join(根, f)
            try:
                if os.path.islink(路2):
                    continue
                n += 1
                b += _占盘(os.lstat(路2))
            except OSError:
                pass
    return n, b


# ---------------------------------------------------------------- 进程 / 服务
def _系统():
    from system.factory import 当前后端
    return 当前后端()


def _进程内存(pid):
    """这个进程实际占了多少物理内存「字节」。读不到就 None，不瞎猜。"""
    return _系统().进程内存(pid)


def _进程年龄(pid):
    """活了多久「秒」。具体怎么算由系统后端实现决定。"""
    return _系统().进程年龄(pid)


def 本机概况():
    """内存总量/可用、负载、开机多久 —— 概览页顶上那排用。"""
    return _系统().本机概况()


def _pid文件(单元名):
    return os.path.join(运行根, "%s.pid" % 单元名)


def _读pid(路径):
    try:
        with open(路径, encoding="utf-8") as f:
            值 = f.read().strip()
        return int(值) if 值.isdigit() else 0
    except OSError:
        return 0


def _进程活(pid):
    return _系统().进程活(pid)


def _命令行(pid):
    return _系统().命令行(pid)


def _本体pid(人格名=""):
    """本地进程 pid：和 启动.sh / 停止.sh 共用 数据/运行/<单元>.pid，不再找 systemd。"""
    人 = str(人格名 or "").strip()
    单元名 = 单元 if (not 人 or 人 == 默认人格()) else "persona-machine@%s" % 人
    pid = _读pid(_pid文件(单元名))
    if not _进程活(pid) and 单元名 != 单元:
        # 别人格没有独立 pid 文件时，主 pid 文件里也可能正是这个人格
        pid = _读pid(_pid文件(单元))
    if not _进程活(pid):
        return 0
    if 人:
        参 = _命令行(pid)
        带的 = ""
        for i, x in enumerate(参):
            if x == "--人格" and i + 1 < len(参):
                带的 = 参[i + 1]
                break
            if x.startswith("--人格="):
                带的 = x.split("=", 1)[1]
                break
        if 带的 and 带的 != 人:
            return 0
    return pid


def 服务pid(单元名=单元):
    名 = str(单元名 or 单元).strip()
    if 名.endswith(".service"):
        名 = 名[:-8]
    if 名 == "persona-machine-web":
        pid = _读pid(_pid文件(名))
        return pid if _进程活(pid) else 0
    if 名 == 单元:
        return _本体pid(默认人格())
    if 名.startswith(单元 + "@"):
        return _本体pid(名.split("@", 1)[1])
    return 0


def 服务概况(单元名=单元):
    """机器人这个进程的活性、pid、内存、活了多久、重启过几次（本地 pid 文件）。"""
    pid = 服务pid(单元名)
    if not pid:
        return {"状态": "inactive", "子": "dead", "pid": None,
                "内存": None, "已活": None, "重启": 0}
    return {"状态": "active", "子": "running", "pid": pid,
            "内存": _进程内存(pid), "已活": _进程年龄(pid), "重启": 0}


# ---------------------------------------------------------------- 人格
def 默认人格():
    """调用方没指定人格时，取第一个有数据的人格。"""
    名们 = 人格们()
    return 名们[0] if 名们 else ""


def 备插件加载环境():
    """给控制台进程补一个默认 QQBOT_人格，供读取运行状态/人格目录等通用逻辑使用。

    控制台服务单元没有 --人格 参数，也不再 import 插件模块（ui_schema 已迁到 plugin.json，
    由 读插件UI() 直接读）；这里只兜底人格环境变量，保证涉及人格目录的页面能正常工作。
    """
    if os.environ.get("QQBOT_人格"):
        return
    人 = 默认人格()
    if 人:
        os.environ["QQBOT_人格"] = 人


def 人格们():
    """现有的人格：**只看 机器/数据/人格/**（2026-11-24 起连接层不记人格了）。

    判据放宽到「目录存在就算」：刚建好的人格里还没有记忆、没有配置产出，
    只看 记忆/ 或 配置/ 会「建完看不见」，像是没建成。
    连接那边是平铺的号，跟人格没有对应关系 —— 别再往那边找人格。
    """
    出 = []
    try:
        名们 = sorted(os.listdir(人格根))
    except OSError:
        名们 = []
    for 名 in 名们:
        if 名.startswith((".", "_")):
            continue
        目 = os.path.join(人格根, 名)
        if os.path.isdir(目) and (os.path.isdir(os.path.join(目, "记忆"))
                                  or os.path.isdir(os.path.join(目, "配置"))):
            出.append(名)
    return 出


def 单元活(单元名):
    """这个人格的本体现在是不是在跑。判断就看本地进程，不看配置。"""
    return bool(服务pid(单元名))


def _实例单元名(模板, 人):
    return "%s@%s" % (模板, str(人 or "").strip())


def 机器人单元(人格名=""):
    """这个人格对应的本地进程名：默认人格用主单元，其他人格用 @ 实例。"""
    人 = str(人格名 or "").strip() or 默认人格()
    if not 人:
        return 单元
    return 单元 if 人 == 默认人格() else _实例单元名(单元, 人)


def 运行中的人格():
    """现在真有进程在跑的人格（主单元 + 各个 persona-machine@ 实例）。"""
    return [人 for 人 in 人格们() if 单元活(机器人单元(人))]


def 当前人格():
    """控制台默认看哪个「她」：正在跑的那个；都没跑就第一个有数据的。"""
    跑 = 运行中的人格()
    if 跑:
        return 跑[0]
    return 默认人格() or ((人格们() or [""])[0])


def 选人格(要="", 名们=None):
    """要看的那个：给了就用（存在才行），没给就是现在跑着的那个，再不然第一个。"""
    名们 = 名们 if 名们 is not None else 人格们()
    要 = str(要 or "").strip()
    if 要 and 要 in 名们:
        return 要
    当前 = 当前人格()
    if 当前 in 名们:
        return 当前
    return 名们[0] if 名们 else 要


def _人格目录(名, *子):
    # 人格数据都在 数据/人格/<人格>/ 下（记忆·流水·对话·配置…）。曾经少拼了「人格/」
    # 这一层，导致按 数据根/<人格>/ 去找 —— 路径全不存在，插件开关拨不动（"没法拨"）、
    # 记忆/对话读空。统一从 人格根（=数据/人格）拼，跟 人格们/网络配置 同口径。
    if not 名:
        return os.path.join(人格根, *子)
    return os.path.join(人格根, str(名), *子)


# ---------------------------------------------------------------- 端点（OneBot）
def _拆地址(地址):
    """'http://127.0.0.1:3000' → ('127.0.0.1', 3000)。拆不出来就当没有。"""
    文 = str(地址 or "").strip()
    if not 文:
        return "", 0
    m = re.match(r"^(?:https?://)?([^/:]+)(?::(\d+))?/?", 文)
    if not m:
        return "", 0
    主机 = m.group(1) or "127.0.0.1"
    端口 = int(m.group(2) or (443 if 文.startswith("https") else 80))
    return 主机, 端口


def 掩码(值):
    """token 不回真值：前 6 后 4，认得出是哪一把就行。"""
    文 = str(值 or "")
    if not 文:
        return "未配置"
    return (文[:6] + "…" + 文[-4:]) if len(文) > 12 else "已配置"


def 网络配置路(人格名=""):
    """这个人格的网络配置在哪：数据/人格/<人>/网络配置.yaml。"""
    人 = str(人格名 or "").strip()
    return os.path.join(人格根, 人, "网络配置.yaml") if 人 else ""


def _机器人内部(人格名, 内容, 超时=20):
    """控制台 → 机器人本体 的内部命令（POST http://127.0.0.1:<listen_port>/内部/插件）。

    控制台和机器人是两个进程：插件加载器只在机器人进程里（实例/能力/服务都在那儿）。
    热重载、删完卸下，都得让机器人自己去做 —— 以前在控制台进程里 取加载器(None).重载()
    拿的是个空加载器，永远失败。返回它的回包 dict。
    """
    口 = int((读状态(网络配置路(人格名)) or {}).get("listen_port") or 0)
    if not 口:
        raise RuntimeError("没找到「%s」的 listen_port" % (人格名 or "?"))
    import urllib.request as _rq
    请求 = _rq.Request(
        "http://127.0.0.1:%d/internal/plugins" % 口,
        data=json.dumps(内容, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with _直连.open(请求, timeout=超时) as 回:
        return json.loads(回.read().decode("utf-8"))


def 端点表(人格名=""):
    """[{uin,url,token,平台}] —— 端点: 一段，一个号一段。

    规矩跟机器人侧一模一样（运行状态.端点表）：控制台看到的必须是机器人真在用的那张表，
    两边各写一套的话，改完页面机器人还在用旧的，就成了两处真相。
    """
    值 = 读状态(网络配置路(人格名))
    出 = []
    原 = (值 or {}).get("端点") if isinstance(值, dict) else None
    if isinstance(原, list):
        for 条 in 原:
            if not isinstance(条, dict):
                continue
            址 = str(条.get("url") or "").strip()
            if not 址:
                continue
            uin = str(条.get("uin") or "").strip()
            出.append({"uin": uin, "url": 址,
                       "token": str(条.get("token") or "").strip(),
                       "平台": str(条.get("平台") or "").strip()})
    return 出


def 端点主号(人格名="", 表=None):
    """默认出面号 = 端点表第一个号（账号一律平等，表顺序稳定，不因为重启换人）。"""
    表 = 表 if 表 is not None else 端点表(人格名)
    return 表[0]["uin"] if 表 else ""


def 认平台(端名=""):
    """这个号是哪个平台的：只看端点自己报的 app_name。

    认不出来就返回空串 —— 控制台只写「不知道」，不猜。
    刻意不去翻 连接/人格/账号索引.yaml：那份清单归连接那边，机器人这边连它叫什么
    都不该知道（端点表就是机器人眼里的全部），两边各读各的文件才不会有第二处真相。
    """
    名 = str(端名 or "").strip().lower()
    if 名 in ("qq", "qq-protocol"):
        return "QQ"
    if 名 in ("bilibili", "qqhook-bili"):
        return "哔哩哔哩"
    if 名 in ("douyin", "qqhook-douyin"):
        return "抖音"
    return ""


def _解状态(答):
    """get_status 的 data（OneBot 11 扁平形状：{online, good, app_name, ...}）。"""
    数据 = (答 or {}).get("data") if isinstance(答, dict) else None
    return 数据 if isinstance(数据, dict) else {}


# ---------------------------------------------------------------- 连接控制台那边（只读）
# 一个号真正的接法（端口 / token）是连接控制台生成的，机器人这边只是「怎么拨过去」。
连接面板 = os.environ.get("连接面板") or "http://127.0.0.1:8000"
_连接端表 = {"时": 0.0, "值": []}


def 连接端点们(强刷=False):
    """连接控制台（127.0.0.1:8000）那边有哪些号、各自怎么接：{uin, 平台, url, token, 投递}。

    为什么要问它：**端口和 token 是连接那边生成的**，机器人这边只决定「怎么拨过去」。
    让人手抄 token，抄错一位就是 401 —— 2026-11-26 就是这么撞上的：抖音那条 token 空着，
    平台页报「端点回 401（token 对不对？）」，看着像抖音没接通，其实号是好的
    （连接控制台里 get_status 是 online、会话也在收）。

    只走它的公开只读接口 `/api/index`（那份出参本来就是给别家框架抄接法用的），
    不 import 它的任何代码 —— 两边还是各自读自己那一半文件。
    连接面板没起也不要紧：回空表，调用方按「不知道」处理。
    """
    现在 = time.time()
    if not 强刷 and _连接端表["值"] and 现在 - _连接端表["时"] < 30:
        return _连接端表["值"]
    出 = []
    try:
        with _直连.open(连接面板.rstrip("/") + "/api/index", timeout=2) as r:
            数 = json.loads(r.read().decode("utf-8", "replace"))
        for 条 in (数.get("索引") or []):
            if not isinstance(条, dict):
                continue
            端口 = str(条.get("端口") or "")
            出.append({"uin": str(条.get("uin") or ""),
                       "平台": str(条.get("平台") or ""),
                       "url": ("http://127.0.0.1:%s" % 端口) if 端口.isdigit() else "",
                       "token": str(条.get("token") or ""),
                       "投递": str(条.get("投递") or ""),
                       "昵称": str(条.get("昵称") or "")})
    except Exception:                                        # noqa: BLE001
        出 = []
    if 出:
        _连接端表.update({"时": 现在, "值": 出})
    return 出


def 连接一处(uin, 表=None):
    """连接控制台里这个号的接法（找不到回 {}）。"""
    uin = str(uin or "").strip()
    for 条 in (表 if 表 is not None else 连接端点们()):
        if 条["uin"] == uin:
            return 条
    return {}


def _敲一敲(段):
    """敲一下这个端点的 get_status：回了就是在，不回就是不在。

    这里**不认任何一家的协议端**（NapCat / SnowLuma / 我们自研的都一样）：
    说 OneBot 就行，回了就照收。
    """
    出 = {"在听": False, "回话": "", "在线": None, "健康": None, "消息源": "",
           "已活": None, "收包": {}, "距上次收包": None, "端": "", "平台": ""}
    主机, 端口 = _拆地址(段.get("url"))
    if not 主机 or not 端口:
        出["回话"] = "没配地址"
        return 出
    try:
        with socket.create_connection((主机, 端口), timeout=0.5):
            出["在听"] = True
    except OSError:
        出["回话"] = "端点没在听（%s）" % (段.get("url") or "没配地址")
        return 出
    try:
        import urllib.request as _rq
        import urllib.error as _er
        头 = {"Content-Type": "application/json"}
        令 = str(段.get("token") or "").strip()
        借来的 = False
        if not 令:
            # 配置里 token 空着，但连接控制台那边知道这个号的真 token —— 借来敲一次。
            # 不借的话人看到的永远是「端点回 401（token 对不对？）」，明明号是好的：
            # token 是连接那边生成的，他这边根本抄不到（2026-11-26 抖音那条就是这样）。
            令 = str(连接一处(段.get("uin")).get("token") or "").strip()
            借来的 = bool(令)
        if 令:
            头["Authorization"] = "Bearer " + 令
        请求 = _rq.Request(段["url"].rstrip("/") + "/get_status", data=b"{}", headers=头)
        # 本机回环绝不能被系统代理接走：桌面上 http_proxy 常被写成 127.0.0.1:xxxx，
        # 而 Python 的 no_proxy 不认 127.0.0.0/8 这种写法 —— 于是「敲一下」永远回 502，
        # 看着像端点坏了，其实请求根本没到端点。
        try:
            with _直连.open(请求, timeout=5) as r:
                答 = json.loads(r.read().decode("utf-8", "replace"))
        except _er.HTTPError as e:            # 401/403：地址通、token 不对
            出["回话"] = "端点回 %s（token 对不对？）" % e.code
            return 出
        数据 = _解状态(答)
        if not isinstance(数据, dict):
            出["回话"] = str((答 or {}).get("message") or "端点没给 data")
            return 出
        出.update({"回话": "ok", "在线": 数据.get("online"), "健康": 数据.get("健康"),
                   "消息源": 数据.get("消息源") or "", "已活": 数据.get("uptime"),
                   "端": str(数据.get("app_name") or "").strip()})
        出["平台"] = 认平台(出["端"])
        计数 = 数据.get("计数") if isinstance(数据.get("计数"), dict) else {}
        出["收包"] = 计数
        最后 = 数据.get("最后收包") or 0
        if 最后:
            出["距上次收包"] = max(0, int(time.time()) - int(最后))
        if 借来的:
            # 如实说：这次敲通了，但配置文件里那一格还是空的 —— 按「保存账号」落下去
            出["回话"] = "ok（token 借的连接那边的，按保存账号写进去）"
            出["借token"] = True
    except Exception as e:  # noqa: BLE001
        出["回话"] = "端点没回话：%s" % e
    return 出


def 端点们(人格名=""):
    """每个号一段：uin / 平台 / 地址 / 在不在听 / 回没回话 / 载荷通不通。

    以前这里只报一个端点 —— 第二个号接上之后，控制台根本看不见它。
    现在一个号可能是 QQ、也可能是哔哩哔哩（同一个端点表里混着），
    所以每段都带上「平台」，页面才分得出这个号是谁。
    """
    表 = 端点表(人格名)
    出 = []
    for 段 in 表:
        记 = {"uin": 段["uin"], "url": 段["url"],
              "掩": 掩码(段["token"])}
        敲 = _敲一敲(段)
        记.update(敲)
        记["平台实测"] = 敲.get("平台") or ""
        记["平台"] = 记["平台实测"] or str(段.get("平台") or "").strip()
        出.append(记)
    return 出


# ---------------------------------------------------------------- 今日统计
def 今日统计(行们):
    """从 bot.log 里数今天干了什么。只数能给决策用的，不堆流水账。"""
    今天 = time.strftime("%Y-%m-%d")
    出 = {"收到": 0, "回复": 0, "接": 0, "不接": 0, "打断": 0, "失败": 0, "标签": {}}
    for 行 in 行们:
        if not 行.startswith(今天):
            continue
        标 = re.search(r"^\S+ \S+ \[([^\]]+)\]", 行)
        if 标:
            名 = 标.group(1)
            出["标签"][名] = 出["标签"].get(名, 0) + 1
        # 「收到事件 #N: message/…」是真正进来的一条消息；meta_event 是心跳，不算
        if "收到事件" in 行 and "message/" in 行:
            出["收到"] += 1
        if " 回复 " in 行:
            出["回复"] += 1
        if "[读空气] 接" in 行:
            出["接"] += 1
        elif "[读空气] 不接" in 行:
            出["不接"] += 1
        if "[打断]" in 行:
            出["打断"] += 1
        if "失败" in 行:
            出["失败"] += 1
    return 出


# ---------------------------------------------------------------- 一个「她」的各个面
def 她的心情(名):
    情绪 = 读状态(_人格目录(名, "配置", "自动维护", "情绪状态.yaml"))
    感觉 = 情绪.get("feels") if isinstance(情绪.get("feels"), dict) else {}
    排 = sorted(感觉.items(), key=lambda kv: -float(kv[1] or 0))
    return {"心情": {"normal": "平常", "angry": "生气", "ignored": "被冷落"}
                     .get(str(情绪.get("mood") or ""), str(情绪.get("mood") or "")),
            "原因": 情绪.get("reason") or "",
            "从": _时刻(情绪.get("since")), "到": _时刻(情绪.get("until")),
            "感觉": [{"名": k, "值": round(float(v or 0), 1)} for k, v in 排 if float(v or 0) > 0]}


def _日程分钟(v):
    """日程里的时间字段兼容 HH:MM 与整数分钟（YAML 1.1 会把 13:00 读成 780）。"""
    if isinstance(v, bool):
        return -1
    if isinstance(v, int):
        return v if 0 <= v <= 1440 else -1
    s = str(v or "").strip()
    if s.isdigit() and int(s) <= 1440:
        return int(s)
    try:
        h, m = s.split(":")
        h, m = int(h), int(m)
        if 0 <= h <= 24 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        pass
    return -1


def _日程时刻(v):
    m = _日程分钟(v)
    if m < 0:
        return str(v or "")
    if m >= 1440:
        return "24:00"
    return "%02d:%02d" % (m // 60, m % 60)


def 她的日程(名):
    日程 = 读状态(_人格目录(名, "配置", "自动维护", "日程状态.yaml"))
    块们 = [x for x in (日程.get("blocks") or []) if isinstance(x, dict)] \
        if isinstance(日程.get("blocks"), list) else []
    现在 = time.strftime("%H:%M")
    _现在分 = _日程分钟(现在)
    当前 = None
    for 块 in 块们:
        起, 止 = _日程分钟(块.get("start")), _日程分钟(块.get("end"))
        if 0 <= 起 <= _现在分 < 止:
            当前 = 块
            break
    return {"日期": str(日程.get("date") or ""), "段数": len(块们),
            "当前": None if not 当前 else {
                "时段": "%s-%s" % (_日程时刻(当前.get("start")), _日程时刻(当前.get("end"))),
                "在做什么": 当前.get("title") or "",
                "忙": bool(当前.get("busy")), "睡": bool(当前.get("sleep")),
                "穿": 当前.get("outfit") or ""},
            "块们": [{"时段": "%s-%s" % (_日程时刻(x.get("start")), _日程时刻(x.get("end"))),
                      "事": x.get("title") or "",
                      "忙": bool(x.get("busy")), "睡": bool(x.get("sleep"))} for x in 块们]}


def 她挂着的事(名, 条数=6):
    目的 = 读状态(_人格目录(名, "配置", "自动维护", "目的状态.yaml"))
    想 = 目的.get("目的") if isinstance(目的.get("目的"), list) else []
    活 = [x for x in 想 if isinstance(x, dict) and not x.get("成了")]
    出 = []
    for x in (活 or [x for x in 想 if isinstance(x, dict)])[:条数]:
        出.append({"类别": x.get("kind") or "", "事": str(x.get("text") or "")[:90],
                   "为什么": str(x.get("why") or "")[:60],
                   "起于": _时刻(x.get("born")), "说过": str(x.get("说过") or ""),
                   "成了": bool(x.get("成了"))})
    return {"总": len(想), "还挂着": len(活), "条": 出}


def 她的记忆数(名):
    """记忆的规模。卡片整份解析太贵，这里只用行数/字节数说规模。"""
    记 = _人格目录(名, "记忆")
    卡 = _记文件(os.path.join(记, "记忆卡片.yaml"))
    账 = _记文件(_人格目录(名, "流水", "记忆账本.jsonl"))
    矢 = _记文件(_人格目录(名, "缓存", "记忆向量.json"))
    群 = _记文件(_人格目录(名, "对话", "群聊全档.jsonl"))
    私 = _记文件(_人格目录(名, "对话", "私聊全档.jsonl"))
    学 = 读状态(_人格目录(名, "配置", "自动维护", "学习卡片.yaml"))
    样 = 学.get("samples") if isinstance(学.get("samples"), list) else []
    经 = 读状态(_人格目录(名, "配置", "自动维护", "学习经验.yaml"))
    课们 = 经.get("lessons") if isinstance(经.get("lessons"), list) else []
    维 = 读状态(_人格目录(名, "配置", "自动维护", "维护状态.yaml"))
    原稿 = 0
    for 根, _目, 文件们 in os.walk(os.path.join(记, "日记原稿")):
        原稿 += len(文件们)
    return {"记忆条数": _数条(os.path.join(记, "记忆卡片.yaml"), "  - text:"),
            "记过几个人": len([k for k in (读状态(os.path.join(记, "记忆卡片.yaml")) or {})
                            if not str(k).startswith("_")]),
            "记忆卡大小": 卡["大小"], "日记篇数": _数条(os.path.join(记, "日记卡片.yaml"), "  - ts:"),
            "日记原稿": 原稿, "账本条数": 账["行数"],
            "向量缓存": 矢["大小"],
            "群档": 群, "私档": 私, "学习样本": len(样), "经验条数": len(课们),
            "最后维护": _时刻(维.get("最后维护"))}


def 概览(要求人格=""):
    """概览：她活着没有、今天干了多少、心里什么滋味、记了多少。

    全部读文件 —— 机器人只有一个 POST /onebot 的接收口，没有查询口。
    与其为了控制台给它加一组接口，不如读它本来就要落盘的东西。
    """
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    人设 = 读状态(_人格目录(看, "配置", "人工维护", "人设卡片.yaml"))
    模型 = 读状态(_人格目录(看, "配置", "人工维护", "模型配置.yaml"))
    深 = _模型段(模型)
    自动 = 读状态(_人格目录(看, "配置", "自动维护", "自动状态.yaml"))
    今 = 自动.get("today") if isinstance(自动.get("today"), dict) else {}
    行们 = _读尾巴(os.path.join(日志根, "bot.log"), 4000)
    return {"ok": True, "时间": time.strftime(TS_FMT),
            "看的": 看, "当前": 当前人格(), "人格们": 名们,
            "昵称": str(人设.get("名字") or "") if isinstance(人设, dict) else "",
            "服务": 服务概况(机器人单元(看)), "本机": 本机概况(),
            "端点": 端点们(看),
            "今日": 今日统计(行们),
            "心情": 她的心情(看), "日程": 她的日程(看), "目的": 她挂着的事(看, 4),
            "记忆": 她的记忆数(看),
            "模型": {"模型": 深.get("model") or "", "地址": 深.get("base_url") or ""},
            "主动": {"今天": 今.get("counts") or {}, "日期": 今.get("date") or "",
                     "问候": 自动.get("问候") or {}}}


def 平台页(要求人格=""):
    """平台：机器人自己怎么被连上（这是它唯一知道的「协议端」信息）。

    一个号一段：uin / 地址 / token 全在 数据/人格/<人格>/网络配置.yaml 里。
    底下是自研还是别家的协议端，这里一个字都不提，也不用提：OneBot 就是全部。
    「端点」由端点编辑器管（那是结构化的一段），监听口那几个平铺键走字段表。
    """
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    路 = 网络配置路(看)
    字段 = 出字段([字 for 字 in 扫参数(路)
                   if 字["键"] != "端点"])
    表 = 端点表(看)
    主 = 端点主号(看, 表)
    # 端口撞了：两个人格一个进程，第二个绑不上口 —— 直接说她跟谁撞
    撞 = ""
    口 = 读状态(路).get("listen_port") if os.path.isfile(路) else 0
    for 别 in 名们:
        if 别 == 看:
            continue
        别路 = 网络配置路(别)
        if not os.path.isfile(别路):
            continue
        if str(读状态(别路).get("listen_port") or "") == str(口 or ""):
            撞 = 别
            break
    # 这里原来还单独算一遍「平台们 / 未指定平台」，给页面上单开的那一段「平台」用。
    # 2026-11-26 用户看着那一页问「平台是什么意思，你不觉得重复吗」—— 号那一行
    # 本来就有平台，再单开一段列一遍就是同一件事说两遍，那段撤了，这份也不再算。
    return {"ok": True, "文件": "网络配置.yaml", "档": "网络", "看的": 看,
            "路径": os.path.relpath(路, Bot根) if 路 else "",
            "字段": 字段,
            "组名": 配置名词.分组名, "组开关": _组开关(字段),
            "端点": 端点们(看),
            # 端点表给「编辑框要填的那几格」：号 / 地址 / 令牌掩码 / 平台（只读）。
            "端点表": [{"uin": 段["uin"], "url": 段["url"], "掩": 掩码(段["token"]),
                     "有token": bool(段["token"]),
                     "平台": str(段.get("平台") or "").strip()} for 段 in 表],
            # 「默认出面号」只在后端用（后台主动行为没人点名时用谁），
            # 页面上不显示、也不能改：账号一律平等。
            "默认号": 主, "端口": 口, "端口冲突": 撞,
            "人格们": 名们, "当前人格": 当前人格(),
            "跑着的": 运行中的人格(), "单元": 机器人单元(看),
            # 连接控制台那边有哪些号、怎么接（只读）。「加一个号」照这份填，人不用抄 token。
            "连接端点": [{k: v for k, v in 段.items() if k != "token"}
                         for 段 in 连接端点们()]}


def _模型段(深):
    """模型那段拿出来。段名只有一种写法：`模型:` —— 这一格装的是
    「任意 OpenAI 兼容接口」，不是只有 DeepSeek（2026-11-26 用户：
    「模型不只有 ds，想换其他模型都行」）。"""
    if not isinstance(深, dict):
        return {}
    段 = 深.get("模型")
    return 段 if isinstance(段, dict) else {}


def _生图段(深):
    """生图那段（网络梗库.yaml 的 网络梗库.image_gen）。

    生图不跟大脑共用一个服务商：中转站里生图是一个单独的分组、单独的 key，
    地址甚至不一定是同一个（2026-12-16 用户：「生图、大脑每个的服务商都可能有
    可能不一样」）。所以这里单独认它的地址和模型。"""
    if not isinstance(深, dict):
        return {}
    梗 = 深.get("网络梗库")
    段 = 梗.get("image_gen") if isinstance(梗, dict) else None
    return 段 if isinstance(段, dict) else {}


def _语音段(深):
    """语音那段：行为规则.yaml 的 框架.voice。

    当前格式是扁平的 voice；旧版本曾把服务商再包在 voice.mimo 里，读取时兼容旧结构，
    但页面和保存路径始终以实际字段为准。
    """
    if not isinstance(深, dict):
        return {}
    框 = 深.get("框架")
    声 = 框.get("voice") if isinstance(框, dict) else None
    if not isinstance(声, dict):
        return {}
    if any(k in 声 for k in ("base_url", "model", "voice", "style", "format")):
        return 声
    for 值 in 声.values():
        if isinstance(值, dict) and any(k in 值 for k in ("base_url", "model")):
            合 = dict(声)
            合.update(值)
            return 合
    return 声


def _模型接口(要求人格="", 址="", 模型="", 密钥="", 类="大脑"):
    """凑齐「用哪个地址、哪把钥匙、哪个模型」：页面传来的优先（还没保存也能先试），
    没传就读这个人的配置。

    类=大脑 → 模型配置.yaml 的 模型段 + 密钥配置.yaml 的 brain_key
    类=生图 → 网络梗库.yaml 的 image_gen 段 + 密钥配置.yaml 的 image_key
    # 类=语音 → 行为规则.yaml 的 框架.voice 段 + 密钥配置.yaml 的 voice_key
    # 每个模型服务的地址、模型、音色和密钥独立配置，统一使用 OpenAI 兼容 TTS。"""
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    是生图 = str(类 or "").strip() in ("生图", "绘图", "image", "image_gen")
    是语音 = str(类 or "").strip() in ("语音", "voice", "tts", "语音合成")
    if 是语音:
        深 = _语音段(读状态(_人格目录(看, "配置", "人工维护", "行为规则.yaml")))
        密键 = "voice_key"
    elif 是生图:
        深 = _生图段(读状态(_人格目录(看, "配置", "人工维护", "网络梗库.yaml")))
        密键 = "image_key"
    else:
        深 = _模型段(读状态(_人格目录(看, "配置", "人工维护", "模型配置.yaml")))
        密键 = "brain_key"
    址 = str(址 or "").strip() or str(深.get("base_url") or "").strip()
    模 = str(模型 or "").strip() or str(深.get("model") or "").strip()
    if not 密钥:
        密 = 读状态(os.path.join(配置根, "密钥配置.yaml"))
        密钥 = str((密 or {}).get(密键) or "") if isinstance(密, dict) else ""
    return 看, 址.rstrip("/"), 模, str(密钥 or "").strip()


def _接口错(错, 人话):
    """把 HTTP/网络错误翻成用户看得懂的一句。"""
    码 = getattr(错, "code", None)
    if isinstance(错, urllib.error.HTTPError):
        详 = ""
        try:
            详 = 错.read().decode("utf-8", "replace")[:240]
        except Exception:                     # noqa: BLE001
            pass
        return "%s：接口回 %s%s" % (人话, 码, "（%s）" % 详 if 详 else "")
    return "%s：%s" % (人话, 错)


def 模型候选(要求人格="", 址="", 类="大脑", 密钥=""):
    """拉这个接口自己的模型表（OpenAI 兼容的 `GET /models`）。

    为什么不是内置一份模型名单：名单会过期，而且中转站上的模型跟官方不一样。
    拉不到就说拉不到 —— 绝不拿一份编的名单让人挑。

    两件事以前漏了，2026-12-16 用户点出来：
    1. 地址可能填到 `/v1` 也可能只填到域名（「地址」那一格本来就两种都见过），
       所以 `…/models` 回 404 时再试 `…/v1/models`，谁通就用谁，并在回包里说清拉的是哪个。
    2. 按钮在页面上，地址和密钥可能还没保存。这里一律以页面传来的 `址`/`密钥` 优先；
       没传才按 `类` 读各自的配置（大脑=brain_key、生图=image_key），不混用。
    """
    是生图 = str(类 or "").strip() in ("生图", "绘图", "image", "image_gen")
    是语音 = str(类 or "").strip() in ("语音", "voice", "tts", "语音合成")
    看, 址, _, 钥 = _模型接口(要求人格, 址, 密钥=密钥, 类=类)
    if not 址:
        raise ValueError("还没填接口地址")
    头 = {"Accept": "application/json"}
    if 钥:
        头["Authorization"] = "Bearer " + 钥
    基 = 址.rstrip("/")
    候选 = [基 + "/models"]
    if not re.search(r"/v\d+$", 基, re.I):
        候选.append(基 + "/v1/models")
    import urllib.request as _rq
    答 = None
    拉的 = ""
    最后 = None
    for 路 in 候选:
        try:
            with _rq.urlopen(_rq.Request(路, headers=头), timeout=20) as r:
                答 = json.loads(r.read().decode("utf-8", "replace") or "{}")
            拉的 = 路
            break
        except urllib.error.HTTPError as e:       # noqa: PERF203
            最后 = e
            if e.code in (404, 405):
                continue                           # 这个前缀下面没有 /models，换下一个
            raise RuntimeError(_接口错(e, "拉不到模型表")) from e
        except Exception as e:                     # noqa: BLE001
            最后 = e
            raise RuntimeError(_接口错(e, "拉不到模型表")) from e
    if 答 is None:
        raise RuntimeError(_接口错(最后, "拉不到模型表"))
    条们 = 答.get("data") if isinstance(答, dict) else None
    if not isinstance(条们, list):
        条们 = 答.get("models") if isinstance(答, dict) else None
    名们 = []
    for 条 in (条们 or []):
        if isinstance(条, dict):
            名 = str(条.get("id") or 条.get("name") or "").strip()
        else:
            名 = str(条 or "").strip()
        if 名:
            名们.append(名)
    return {"ok": True, "看的": 看, "类": "语音" if 是语音 else ("生图" if 是生图 else "大脑"),
            "址": 址, "拉的": 拉的, "有钥": bool(钥),
            "模型": sorted(set(名们)), "数": len(set(名们))}


def 模型试连(要求人格="", 址="", 模型="", 密钥="", 类="大脑"):
    """按用途发一次真请求，报用时与回包要点 —— 配完到底通不通，只认这一下。

    三张服务商卡各测各的：走的就是正式那条路（同一个地址、同一把钥匙、同一个模型，
    生图走 images/generations、语音走模型 TTS 的 chat/completions+audio），
    所以页面没保存的地址/模型也能先试。
    """
    看, 址, 模, 钥 = _模型接口(要求人格, 址, 模型, 密钥, 类=类)
    if not 址:
        raise ValueError("还没填接口地址")
    if not 模:
        raise ValueError("还没填模型名")
    if not 钥:
        raise ValueError("还没有密钥：去这张卡的「密钥」那一段填对应那把 key")
    类 = str(类 or "大脑").strip()
    是生图 = 类 in ("生图", "绘图", "image", "image_gen")
    是语音 = 类 in ("语音", "voice", "tts", "语音合成")
    import urllib.request as _rq
    起 = time.time()
    if 是生图:
        # 跟 media_process.画一张图 同一条路：images/generations，一张小图即可
        深 = _生图段(读状态(_人格目录(看, "配置", "人工维护", "网络梗库.yaml")))
        尺寸 = str(深.get("size") or "1024x1024")
        体 = {"model": 模, "prompt": "一只橘猫", "n": 1, "size": 尺寸}
        路 = 址.rstrip("/") + "/images/generations"
        try:
            with _rq.urlopen(_rq.Request(
                    路, data=json.dumps(体).encode("utf-8"),
                    headers={"Content-Type": "application/json",
                             "Authorization": "Bearer " + 钥}, method="POST"),
                    timeout=60) as r:
                答 = json.loads(r.read().decode("utf-8", "replace") or "{}")
        except Exception as e:                     # noqa: BLE001
            raise RuntimeError(_接口错(e, "连不上")) from e
        用时 = round(time.time() - 起, 2)
        张 = (答.get("data") or []) if isinstance(答, dict) else []
        if not 张:
            raise RuntimeError("生图接口没返回图：%s" % json.dumps(答, ensure_ascii=False)[:200])
        return {"ok": True, "类": "生图", "看的": 看, "址": 址,
                "模型": str(答.get("model") or 模), "用时": 用时,
                "张数": len(张), "尺寸": 尺寸}
    if 是语音:
        # 跟 media_process._tts_model 同一条路：chat/completions + audio，回包取 audio.data
        行路 = _人格目录(看, "配置", "人工维护", "行为规则.yaml")
        深 = _语音段(读状态(行路))
        音色 = str(深.get("voice") or "").strip()
        风格 = str(深.get("style") or "").strip()
        格式 = str(深.get("format") or "wav").strip().lower()
        参考 = str(深.get("参考音频") or "").strip()
        # 音色复刻：参考音频是本地 wav/mp3，读出来转 data URI 填进 audio.voice
        # （相对路径按 行为规则.yaml 所在目录解析，跟 media_process._tts_model 一致）
        if 参考:
            import base64 as _b64
            参路 = 参考 if os.path.isabs(参考) else os.path.join(os.path.dirname(行路), 参考)
            if not os.path.isfile(参路):
                raise RuntimeError("参考音频文件不存在：%s" % 参路)
            扩 = os.path.splitext(参路)[1].lower()
            类 = {".wav": "audio/wav", ".mp3": "audio/mpeg"}.get(扩)
            if not 类:
                raise RuntimeError("参考音频仅支持 wav/mp3：%s" % 参路)
            with open(参路, "rb") as f:
                原 = f.read()
            if len(原) > 7 * 1024 * 1024:
                raise RuntimeError("参考音频太大（base64 后超 10MB）：%s" % 参路)
            音色 = "data:%s;base64,%s" % (类, _b64.b64encode(原).decode("ascii"))
        消息 = []
        if 风格:
            消息.append({"role": "user", "content": 风格})
        消息.append({"role": "assistant", "content": "好"})
        音频 = {"format": 格式}
        if 音色:
            音频["voice"] = 音色
        体 = {"model": 模, "messages": 消息, "audio": 音频, "stream": False}
        路 = openai_chat_url(址)
        try:
            with _rq.urlopen(_rq.Request(
                    路, data=json.dumps(体, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json",
                             "Authorization": "Bearer " + 钥, "api-key": 钥},
                    method="POST"), timeout=60) as r:
                答 = json.loads(r.read().decode("utf-8", "replace") or "{}")
        except Exception as e:                     # noqa: BLE001
            raise RuntimeError(_接口错(e, "连不上")) from e
        用时 = round(time.time() - 起, 2)
        音频数据 = ((((答.get("choices") or [{}])[0] or {}).get("message") or {})
                    .get("audio") or {}).get("data") or ""
        if not 音频数据:
            raise RuntimeError("语音接口没返回音频：%s" % json.dumps(答, ensure_ascii=False)[:200])
        return {"ok": True, "类": "语音", "看的": 看, "址": 址,
                "模型": str(答.get("model") or 模), "用时": 用时,
                "音频字节": len(音频数据), "格式": 格式}
    # 大脑：chat/completions，问一句「回一个字：好」
    体 = {"model": 模, "messages": [{"role": "user", "content": "回一个字：好"}],
          "max_tokens": 16, "stream": False}
    try:
        with _rq.urlopen(_rq.Request(
                openai_chat_url(址), data=json.dumps(体).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + 钥}, method="POST"),
                timeout=45) as r:
            答 = json.loads(r.read().decode("utf-8", "replace") or "{}")
    except Exception as e:                     # noqa: BLE001
        raise RuntimeError(_接口错(e, "连不上"))
    用时 = round(time.time() - 起, 2)
    选 = (((答.get("choices") or [{}])[0] or {}).get("message") or {}).get("content") or ""
    用 = 答.get("usage") if isinstance(答.get("usage"), dict) else {}
    return {"ok": True, "类": "大脑", "看的": 看, "址": 址, "模型": str(答.get("model") or 模),
            "用时": 用时, "回话": str(选).strip()[:80],
            "tokens": 用.get("total_tokens"), "她说": True}


def 模型页(要求人格=""):
    """模型：接口地址、模型名、采样参数（按人格各一份）+ 两把 key（机器级、共用）。"""
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    模路 = _人格目录(看, "配置", "人工维护", "模型配置.yaml")
    密路 = os.path.join(配置根, "密钥配置.yaml")
    深 = 读状态(模路)
    深 = _模型段(深)

    # 密钥真值下发到本机控制台（127.0.0.1 + 令牌闸保护）：前端框默认密码点遮住，
    # 点眼睛显示完整真值；「没动原值＝不改」由前端比对初值决定，不走掩码。
    密 = []
    for 字 in 扫参数(密路):
        值 = str(字.get("值") or "")
        掩 = (值[:6] + "…" + 值[-4:]) if len(值) > 12 else ("已配置" if 值 else "未配置")
        密.append(dict(字, 值=值, 密=True, 掩=掩))
    # 服务商那一块：接口地址与模型名这两行不走通用字段表（哪儿都是同一个键，
    # 摆两处就成「一个东西两个入口」，用户为这个说过好几次）。所以从字段里剔掉，
    # 交给页面上那张「服务商」卡：地址 / 模型名 / 拉模型 / 试连通 / 保存。
    全字段 = 出字段(扫参数(模路))
    址键 = 模键 = ""
    for 字 in 全字段:
        路 = str(字.get("路径") or "")
        if 路.endswith(".base_url") and not 址键:
            址键 = 路
        elif 路.endswith(".model") and not 模键:
            模键 = 路
    密态 = 读状态(密路)
    有钥 = bool(str(密态.get("brain_key") or "")) if isinstance(密态, dict) else False
    有图钥 = bool(str((密态 or {}).get("image_key") or "")) if isinstance(密态, dict) else False
    有语钥 = bool(str((密态 or {}).get("voice_key") or "")) if isinstance(密态, dict) else False
    服务商 = {"地址键": 址键, "模型键": 模键,
              "地址": str(深.get("base_url") or ""), "模型": str(深.get("model") or ""),
              "密钥": 有钥, "协议": "OpenAI 兼容"}
    # 生图那一块：地址/模型在 网络梗库.yaml 的 image_gen 里，密钥是 image_key。
    # 它跟大脑是两个服务商，页面上必须分开摆、分开拉表（2026-12-16 用户点出来的）。
    梗路 = _人格目录(看, "配置", "人工维护", "网络梗库.yaml")
    图深 = _生图段(读状态(梗路))
    图字段 = 扫参数(梗路) if os.path.isfile(梗路) else []
    图址键 = next((str(字.get("路径") or "") for 字 in 图字段
                   if str(字.get("路径") or "").endswith("image_gen.base_url")),
                  "网络梗库.image_gen.base_url")
    图模键 = next((str(字.get("路径") or "") for 字 in 图字段
                   if str(字.get("路径") or "").endswith("image_gen.model")),
                  "网络梗库.image_gen.model")
    生图 = {"文件": "网络梗库.yaml", "地址键": 图址键, "模型键": 图模键,
            "地址": str(图深.get("base_url") or ""), "模型": str(图深.get("model") or ""),
            "尺寸": str(图深.get("size") or ""), "密钥": 有图钥,
            "有文件": os.path.isfile(梗路), "bridge": "OpenAI 兼容（images）"}
    # 语音配置：行为规则.yaml 的 框架.voice，密钥使用 voice_key。
    # 地址、模型、音色和密钥独立于对话与生图，统一走 OpenAI 兼容 TTS。
    行路 = _人格目录(看, "配置", "人工维护", "行为规则.yaml")
    声字段 = 扫参数(行路) if os.path.isfile(行路) else []
    声深 = _语音段(读状态(行路))
    声址键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.base_url")),
                  "框架.voice.base_url")
    声模键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.model")),
                  "框架.voice.model")
    声音键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.voice")),
                  "框架.voice.voice")
    参考键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.参考音频")),
                  "框架.voice.参考音频")
    风格键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.style")),
                  "框架.voice.style")
    格式键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.format")),
                  "框架.voice.format")
    启用键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.enable")),
                  "框架.voice.enable")
    字数键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.max_chars")),
                  "框架.voice.max_chars")
    每日键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.max_per_day")),
                  "框架.voice.max_per_day")
    群聊键 = next((str(字.get("路径") or "") for 字 in 声字段
                   if str(字.get("路径") or "").endswith("voice.allow_group")),
                  "框架.voice.allow_group")
    语音 = {"文件": "行为规则.yaml", "地址键": 声址键, "模型键": 声模键,
            "音色键": 声音键, "参考音频键": 参考键, "风格键": 风格键, "格式键": 格式键,
            "启用键": 启用键, "最大字数键": 字数键, "每天上限键": 每日键,
            "允许群聊键": 群聊键,
            "地址": str(声深.get("base_url") or ""), "模型": str(声深.get("model") or ""),
            # 只有 voice_key 属于密钥；其余语音配置按原值返回给页面，不做脱敏。
            "音色": str(声深.get("voice") or ""),
            "参考音频": str(声深.get("参考音频") or ""),
            "风格": str(声深.get("style") or ""),
            "格式": str(声深.get("format") or ""),
            "启用": bool(声深.get("enable")), "最大字数": 声深.get("max_chars"),
            "每天上限": 声深.get("max_per_day"), "允许群聊": bool(声深.get("allow_group")),
            "密钥": 有语钥, "有文件": os.path.isfile(行路),
            "bridge": "OpenAI 兼容（chat/audio）"}
    剩字段 = [字 for 字 in 全字段
              if str(字.get("路径") or "") not in (址键, 模键)]
    return {"ok": True, "看的": 看, "人格们": 名们, "服务商": 服务商, "生图": 生图,
            "语音": 语音,
            "摘要": {"模型": 深.get("model") or "", "地址": 深.get("base_url") or "",
                     "温度": 深.get("temperature"), "回复上限": 深.get("max_tokens"),
                     "上下文": 深.get("context_window_tokens"),
                     "思考": 深.get("thinking"), "判定思考": 深.get("quick_thinking")},
            "表": [{"文件": "模型配置.yaml", "档": "人格", "人格": 看,
                    "标题": "模型采样", "组名": 配置名词.分组名,
                    "字段": 剩字段, "组开关": _组开关(扫参数(模路))},
                   {"文件": "密钥配置.yaml", "档": "机器", "人格": "",
                    "标题": "密钥设置", "组名": 配置名词.分组名, "字段": 出字段(密)}]}


def _搬走人格(名):
    """把 数据/人格/<名>/ 整个挪进 备份/<时间>/删除人格/<名>/，并停掉她那个单元。

    为什么是挪不是删：人设、记忆、日记、情绪全在这一个目录里，删了拿不回来。
    挪走之后 人格们() 立刻看不见她（页面刷新就没了），要找回就把目录搬回来。
    """
    import shutil
    from persona import _查名            # 人格名校验（挡 / \ .. 和 . 开头，防路径穿越）
    名 = _查名(名)                    # 不校验的话 `名=../..` 能把整个 数据根 搬进备份
    目 = os.path.join(人格根, 名)
    if not os.path.isdir(目):
        raise RuntimeError("没有这个人格目录：%s" % 目)
    行 = []
    # 在跑就先停：进程还开着文件句柄，挪走了它会往旧 inode 里继续写，看着像「没删干净」
    单元 = 机器人单元(名)
    if 单元活(单元):
        try:
            行.append(停止本体(名))
        except Exception as e:  # noqa: BLE001
            行.append("停 %s 没成：%s" % (单元, e))
    到 = os.path.join(备份根, time.strftime("%Y%m%d-%H%M%S"), "删除人格", 名)
    os.makedirs(os.path.dirname(到), exist_ok=True)
    shutil.move(目, 到)
    行.append("已把 %s 挪到 %s（人设、记忆、日记都在里面，要找回搬回来就行）" % (目, 到))
    行.append("连接那边的号没动：号是平铺的，跟人格没有对应关系")
    return "\n".join(行)


def _本体端口(人):
    try:
        深 = 读状态(os.path.join(人格根, 人, "网络配置.yaml")) or {}
        return int(深.get("listen_port") or 8080)
    except (TypeError, ValueError):
        return 8080


def _端口在听(端口号):
    try:
        with socket.create_connection(("127.0.0.1", int(端口号)), timeout=0.4):
            return True
    except OSError:
        return False


def 启动本体(人):
    """按人格起本地本体进程，pid 写进 数据/运行/<单元>.pid（和 启动.sh 同一套）。"""
    人 = str(人 or "").strip()
    if 人 not in 人格们():
        raise RuntimeError("没有这个人格：%s" % 人)
    单元名 = 机器人单元(人)
    pid = 服务pid(单元名)
    if pid:
        return "已在运行：人格「%s」（%s，PID %d）" % (人, 单元名, pid)
    入口 = os.path.join(机器根, "source", "launcher.py")
    if not os.path.isfile(入口):
        raise RuntimeError("找不到启动入口：%s" % 入口)
    os.makedirs(运行根, exist_ok=True)
    os.makedirs(日志根, exist_ok=True)
    日志路 = os.path.join(日志根, 单元名 + ".log")
    环境 = dict(os.environ)
    环境["PYTHONUNBUFFERED"] = "1"
    # 脱离会话：Linux 用 start_new_session；Windows 用 DETACHED_PROCESS +
    # CREATE_NEW_PROCESS_GROUP（Popen 在 Windows 不接受 start_new_session/close_fds）
    启动参数 = dict(cwd=os.path.join(机器根, "source"),
                 stdin=subprocess.DEVNULL, stdout=日志, stderr=subprocess.STDOUT, env=环境)
    if os.name == "nt":
        启动参数["creationflags"] = (subprocess.DETACHED_PROCESS
                                     | subprocess.CREATE_NEW_PROCESS_GROUP)
    else:
        启动参数["start_new_session"] = True
        启动参数["close_fds"] = True
    with open(日志路, "ab") as 日志:
        进程 = subprocess.Popen([sys.executable, 入口, "--人格", 人], **启动参数)
    try:
        with open(_pid文件(单元名), "w", encoding="utf-8") as f:
            f.write(str(进程.pid))
    except OSError:
        pass
    口 = _本体端口(人)
    for _ in range(80):
        if not _进程活(进程.pid):
            break
        if _端口在听(口):
            return "已启动 人格「%s」（%s，PID %d，端口 %d）" % (人, 单元名, 进程.pid, 口)
        time.sleep(0.25)
    if not _进程活(进程.pid):
        try:
            os.remove(_pid文件(单元名))
        except OSError:
            pass
        尾 = "\n".join(_读尾巴(日志路, 12))
        raise RuntimeError("启动人格「%s」失败，日志：%s%s"
                           % (人, 日志路, ("\n" + 尾) if 尾 else ""))
    return "已启动 人格「%s」（%s，PID %d），端口 %d 还没应答，看日志：%s" % (
        人, 单元名, 进程.pid, 口, 日志路)


def 停止本体(人):
    人 = str(人 or "").strip()
    if 人 not in 人格们():
        raise RuntimeError("没有这个人格：%s" % 人)
    单元名 = 机器人单元(人)
    pid = 服务pid(单元名)
    if not pid:
        try:
            os.remove(_pid文件(单元名))
        except OSError:
            pass
        return "人格「%s」本来就没在跑" % 人
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as e:
        raise RuntimeError("停止人格「%s」（PID %d）失败：%s" % (人, pid, e))
    for _ in range(40):
        if not _进程活(pid):
            break
        time.sleep(0.2)
    if _进程活(pid):
        try:
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass
        for _ in range(10):
            if not _进程活(pid):
                break
            time.sleep(0.1)
    try:
        os.remove(_pid文件(单元名))
    except OSError:
        pass
    return "已停止 人格「%s」（%s，PID %d）" % (人, 单元名, pid)


def 重启本体(人):
    在跑 = 单元活(机器人单元(人))
    停 = 停止本体(人) if 在跑 else "人格「%s」本来就没在跑" % 人
    return 停 + "；" + 启动本体(人)


def 人格运行(名, 开=True):
    """起/停一个人格的本体进程（一人格一进程，本地 pid 文件）。"""
    名 = str(名 or "").strip()
    if 名 not in 人格们():
        raise RuntimeError("没有这个人格：%s" % 名)
    return 启动本体(名) if 开 else 停止本体(名)


def 人格页(要求人格=""):
    """人格：她是谁（人设卡）+ 这个人格的数据规模。"""
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    人 = _人格目录(看, "配置", "人工维护")
    人设 = 读状态(os.path.join(人, "人设卡片.yaml"))
    出 = []
    # 这一页只管「她是谁」= 人设卡片.yaml（名字 / 外貌 / 配色 / 服饰 / 人设正文）。
    # 「她准干什么」= 行为规则.yaml 整份归「插件扩展」那一页 —— 从前这里也摊一份
    # 167 个键，其中 26 个开关跟插件页那 26 颗是同一份文件的同几个键，用户
    # 2026-11-24 点出来了：「人设是人设，插件是插件，她准干什么啊是插件」。
    路 = os.path.join(人, "人设卡片.yaml")
    if os.path.isfile(路):
        字们 = 扫参数(路)
        出.append({"文件": "人设卡片.yaml", "档": "人格", "人格": 看,
                   "标题": "人设卡片", "组名": 配置名词.分组名,
                   "字段": 出字段(字们), "组开关": _组开关(字们)})
    日程 = 她的日程(看)
    # 每个人格一句话状态：建好了但还没跑过的（没 记忆/ 没 配置/），人设页是空的，
    # 页面得说清「这是新建的，去填人设 / 去连接控制台配号」，别让人以为页坏了。
    状态 = [{"名": n,
             "有数据": os.path.isdir(os.path.join(人格根, n, "配置")),
             "在跑": 单元活(机器人单元(n))} for n in 名们]
    return {"ok": True, "看的": 看, "人格们": 名们, "状态": 状态,
            # 「创建人格」要照着现成的抄一份配置，能抄谁由后端给（数据目录里真有三份配置的人）
            "抄自们": 人格共享.抄自们(), "人格在哪": 人格共享.说明(),
            "名字": str(人设.get("名字") or "") if isinstance(人设, dict) else "",
            "外貌": str(人设.get("外貌") or "") if isinstance(人设, dict) else "",
            "规模": 她的记忆数(看), "日程": 日程,
            "自动": [{"文件": os.path.basename(x), "改于": time.strftime(
                "%m-%d %H:%M", time.localtime(os.path.getmtime(x)))}
                for x in sorted(glob.glob(_人格目录(看, "配置", "自动维护", "*")))
                if os.path.isfile(x)],
            "表": 出}


def 记忆页(要求人格="", 条数=40):
    """记忆：按人记了什么、最近想起谁、日记写了什么、学到什么。

    卡片 500KB，整份解析一次两百毫秒 —— 有 (mtime,size) 缓存兜着，
    只有真变了才重解析。
    """
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    卡路 = _人格目录(看, "记忆", "记忆卡片.yaml")
    卡 = 读状态(卡路)
    按人 = []
    最近 = []
    档 = {}
    for qq, 条们 in (卡 or {}).items():
        if str(qq).startswith("_") or not isinstance(条们, list):
            continue
        按人.append({"qq": str(qq), "条数": len(条们)})
        for 条 in 条们:
            if not isinstance(条, dict):
                continue
            s = str(条.get("档位") or "S0 原文")
            档[s] = 档.get(s, 0) + 1
            最近.append({"qq": str(qq), "text": str(条.get("text") or ""),
                         "档位": s, "记得": _时刻(条.get("created")),
                         "上次": _时刻(条.get("last_used")),
                         "到期": _时刻(条.get("due_at"))})
    按人.sort(key=lambda x: -x["条数"])
    最近.sort(key=lambda x: str(x["上次"]), reverse=True)
    日 = 读状态(_人格目录(看, "记忆", "日记卡片.yaml"))
    日们 = []
    for qq, 条们 in (日 or {}).items():
        if str(qq).startswith("_") or not isinstance(条们, list):
            continue
        for 条 in 条们[-3:]:
            if isinstance(条, dict):
                日们.append({"qq": str(qq), "ts": _时刻(条.get("ts")),
                             "text": str(条.get("text") or "")[:400]})
    日们.sort(key=lambda x: x["ts"], reverse=True)
    # 学习分两处（都在人格目录里）：
    #   samples（学习卡片.yaml）：攒着还没总结的聊天样本，总结完就清空 → 通常是个位数或 0；
    #   lessons（配置/自动维护/学习经验.yaml）：她真正攒下来的经验条，一人格一份。
    # 界面上「学到的」看的是后者 —— 前者清空后它才是留下来的东西。
    经 = 读状态(_人格目录(看, "配置", "自动维护", "学习经验.yaml"))
    课们 = 经.get("lessons") if isinstance(经.get("lessons"), list) else []
    课们 = [x for x in 课们 if isinstance(x, dict)]
    课们.sort(key=lambda x: (float(x.get("conf") or 0), int(x.get("seen") or 0)),
              reverse=True)
    学们 = [{"text": str(x.get("text") or "")[:220],
             "来源": str(x.get("source") or x.get("kind") or ""),
             "见": int(x.get("seen") or 0),
             "把握": x.get("conf"),
             "记于": _时刻(x.get("born"))}
            for x in 课们[:12]]
    return {"ok": True, "看的": 看, "人格们": 名们,
            "计数": 她的记忆数(看), "按人": 按人[:24], "人": len(按人),
            "档": sorted([{"名": k, "条数": v} for k, v in 档.items()], key=lambda x: x["名"]),
            "最近": 最近[:int(条数)], "diary": 日们[:8], "学习": 学们}


_名单缓存 = {}


def _名单快照(人格名):
    """协议端的名单快照（群名 + 群成员名片/昵称）：只读文件，不 import 机器人本体。"""
    路 = os.path.join(人格根, 人格名, "配置", "自动维护", "名单快照.json")
    try:
        st = os.stat(路)
        键 = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}, {}
    中 = _名单缓存.get(路)
    if 中 and 中[0] == 键:
        return 中[1]
    try:
        with open(路, encoding="utf-8") as f:
            原 = json.load(f)
    except Exception:  # noqa: BLE001
        return {}, {}
    群名表 = {}
    if isinstance(原, dict):
        for g in (原.get("群") or []):
            if isinstance(g, dict) and g.get("group_id"):
                群名表[str(g.get("group_id"))] = str(g.get("group_name") or "")
    成员表 = {}
    原成员 = 原.get("成员") if isinstance(原, dict) else None
    if isinstance(原成员, dict):
        for gid, 行们 in 原成员.items():
            mm = {}
            for it in (行们 or []):
                if isinstance(it, dict) and it.get("user_id"):
                    nm = str(it.get("card") or it.get("nickname") or "").strip()
                    if nm:
                        mm[str(it.get("user_id"))] = nm
            成员表[str(gid)] = mm
    出 = (群名表, 成员表)
    _名单缓存[路] = (键, 出)
    return 出


def 对话页(要求人格="", 类别="群聊", 行数=60):
    """对话：她跟人说过什么。群聊/私聊各一份全档（jsonl），从尾巴读。"""
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    件 = "群聊全档.jsonl" if str(类别).startswith("群") else "私聊全档.jsonl"
    路 = _人格目录(看, "对话", 件)
    原行 = _读尾巴(路, int(行数) * 2)
    群名表, 成员表 = _名单快照(看)
    行们 = []
    for 行 in 原行:
        try:
            记 = json.loads(行)
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(记, dict):
            continue
        me = bool(记.get("me"))
        chat = str(记.get("chat") or "")
        uid = str(记.get("uid") or "")
        who = str(记.get("who") or uid)
        群名 = 群名表.get(chat, "")
        群显示 = ""
        if 件 == "群聊全档.jsonl" and chat:
            群显示 = ("QQ群「%s」(%s)" % (群名, chat)) if 群名 else ("群 %s" % chat)
        显示谁 = who
        if me:
            显示谁 = "我"
        else:
            人名 = ""
            if who and who != uid and not who.isdigit():
                人名 = who
            if not 人名:
                人名 = (成员表.get(chat) or {}).get(uid, "")
            if 人名 and uid and 人名 != uid:
                前缀 = "QQ" if 群名 else ""
                显示谁 = "%s(%s%s)" % (人名, 前缀, uid)
            elif 人名:
                显示谁 = 人名
            elif uid:
                前缀 = "QQ" if 群名 else ""
                显示谁 = "%s%s" % (前缀, uid) or who
        行们.append({"ts": str(记.get("ts") or ""), "me": me,
                     "who": 显示谁, "原who": who, "uid": uid,
                     "chat": chat, "群": 群显示, "群名": 群名,
                     "text": str(记.get("text") or "")[:300]})
    行们 = 行们[-int(行数):]
    谁们 = {}
    for 记 in 行们:
        键 = 记["chat"] or 记["who"]
        谁们[键] = 谁们.get(键, 0) + 1
    排行 = sorted([{"键": k, "条数": v} for k, v in 谁们.items()], key=lambda x: -x["条数"])
    return {"ok": True, "看的": 看, "人格们": 名们, "类别": 件,
            "规模": _记文件(路), "行": 行们, "排行": 排行[:8],
            "我说的": sum(1 for x in 行们 if x["me"]),
            "别的类别": _记文件(_人格目录(看, "对话",
                                        "私聊全档.jsonl" if 件 == "群聊全档.jsonl" else "群聊全档.jsonl"))}


def 情绪页(要求人格=""):
    """情绪：这会儿什么心情、今天主动干了什么、空间里留了什么话、日程排到了哪。"""
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    全 = 读状态(_人格目录(看, "配置", "自动维护", "全局状态.yaml"))
    自 = 读状态(_人格目录(看, "配置", "自动维护", "社交状态.yaml"))
    动 = 读状态(_人格目录(看, "配置", "自动维护", "自动状态.yaml"))
    承 = 读状态(_人格目录(看, "配置", "自动维护", "承诺状态.yaml"))
    空间 = 自.get("空间") if isinstance(自.get("空间"), dict) else {}
    历 = 空间.get("history") if isinstance(空间.get("history"), list) else []
    评论 = [{"ts": _时刻(x.get("ts")), "uin": str(x.get("uin") or ""),
             "text": str(x.get("text") or "")[:160]}
            for x in 历[-8:] if isinstance(x, dict)]
    承们 = []
    for 方 in ("mine", "his"):
        for x in (承.get(方) or [])[-4:]:
            if isinstance(x, dict):
                承们.append({"事": str(x.get("what") or "")[:120],
                             "到": _时刻(x.get("due")),
                             "了": bool(x.get("done"))})
    return {"ok": True, "看的": 看, "人格们": 名们,
            "心情": 她的心情(看), "日程": 她的日程(看), "目的": 她挂着的事(看, 8),
            "活跃": {"私聊": _时刻(全.get("last_private")), "群": _时刻(全.get("last_group")),
                     "空间": _时刻(全.get("last_qzone")),
                     "锁到": _时刻(全.get("lock_until")),
                     "最近说过": [str(x) for x in (全.get("said_recent") or [])[-6:]]},
            "今天": (动.get("today") or {}).get("counts") or {},
            "问候": 动.get("问候") or {},
            "空间": {"评论今天": ((空间.get("comment") or {}).get("count")
                              if isinstance(空间.get("comment"), dict) else None),
                     "最近": 评论},
            "承诺": 承们}


# ---------------------------------------------------------------- 参数编辑
# 人一条条挑出来的 yaml，注释本身就是说明，**不许被重排**。
# 所以：扫出每个 `键: 标量值` 的行号，改的时候只换那一行的值段。
# 只接标量 / 多行块 / 长文本 / 列表块；增删结构走「改原文」。
_改档锁 = threading.Lock()   # 改参数/存端点表/写原文 共用：读-改-写-核对-还原必须一体，
                             # 否则核对失败的「整份还原」会把别人的并发写覆盖掉


def 改参数(路径, 改动):
    """公开入口：全程持锁。返回 (改了几项, 跳过的键)。"""
    with _改档锁:
        return _改参数(路径, 改动)


def 存端点表(路, 端点们=None):
    """公开入口：全程持 _改档锁（跟 改参数/写原文 一把锁）。"""
    with _改档锁:
        return _存端点表(路, 端点们)


# 能改的文件：机器级（数据/配置/*.yaml）与人格级（数据/人格/<人格>/配置/人工维护/*.yaml）。
# 只认白名单：路径全靠前端传，绝不用文件名拼路径（防穿目录）。
# 网络配置**不在这里**：它按人格分了（数据/人格/<人格>/网络配置.yaml），走 档="网络"。
机器件 = ("参数配置.yaml", "通用规则.yaml", "软件清单.yaml", "密钥配置.yaml")


def 定位文件(档, 名, 人格=""):
    名 = os.path.basename(str(名 or "").strip())
    if not 名:
        raise ValueError("没说要改哪个文件")
    if 档 == "网络":
        名们 = 人格们()
        看 = 选人格(人格, 名们)
        if not 看:
            raise ValueError("还没有任何人格的数据目录")
        路 = 网络配置路(看)
        if not 路 or not os.path.isfile(路):
            raise ValueError("「%s」还没有 网络配置.yaml：先在「平台」页建端点" % 看)
        return 路
    if 档 == "机器":
        if 名 not in 机器件:
            raise ValueError("机器级只有这几份能改：%s" % "、".join(机器件))
        路 = os.path.join(配置根, 名)
    else:
        名们 = 人格们()
        看 = 选人格(人格, 名们)
        if not 看:
            raise ValueError("还没有任何人格的数据目录")
        if not 名.endswith((".yaml", ".yml")):
            raise ValueError("只认 .yaml")
        路 = os.path.join(_人格目录(看, "配置", "人工维护"), 名)
    if not os.path.isfile(路):
        raise ValueError("没有这个文件：%s" % 名)
    return 路


def 参数页(要求人格=""):
    """参数页：机器级那三张卡 + 人格档的「平台配置」（出话规矩）+ 行为规则.yaml 的「框架」层
    + 人格目录里自动维护那堆（只读清单）。

    出话规矩 + 框架（并发/备份/守护/自我/接口/外接工具）归这一层不归插件：它们是
    「机器怎么活」的规矩，跟「机器参数」（基础/名单）平起平坐但不同层
    （2026-11-30 用户：照 AstrBot 重组）。
    """
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    出 = []
    # 通用规则.yaml 归这儿（机器参数）：剩下的 rules.* 都是**说话/应对/人格规矩**
    # （never_ai 别承认 AI / say_human 说人话 / privacy 隐私 / 群聊语气 / 八条准则…），
    # 不属于任何插件 —— 插件自己的规矩（冲浪/查词典/现代词）已挪到各自插件文件了。
    for 件, 标 in (("参数配置.yaml", "机器参数"),
                   ("通用规则.yaml", "通用规则"),
                   ("软件清单.yaml", "软件清单")):
        路 = os.path.join(配置根, 件)
        if os.path.isfile(路):
            出.append({"文件": 件, "档": "机器", "人格": "", "标题": 标,
                       "改于": time.strftime("%m-%d %H:%M",
                                            time.localtime(os.path.getmtime(路))),
                       "组名": 配置名词.分组名,
                       "字段": 出字段(扫参数(路)),
                       "组开关": _组开关(扫参数(路))})
    # 平台配置.yaml（人格档）：出话/群聊/戳一戳/转发 4 个通用顶层键 + 平台专属
    # （照 AstrBot 的 platform_settings + platform_specific：通用规矩一份，
    #  某家独有的事（抖音分条）归「平台专属」段，别掺进出话里）
    平路 = _人格目录(看, "配置", "人工维护", "平台配置.yaml") if 看 else ""
    if 平路 and os.path.isfile(平路):
        出.append({"文件": "平台配置.yaml", "档": "人格", "人格": 看,
                   "标题": "平台配置（出话规矩）",
                   "改于": time.strftime("%m-%d %H:%M",
                                        time.localtime(os.path.getmtime(平路))),
                   "组名": 配置名词.分组名,
                   "字段": 出字段(扫参数(平路)),
                   "组开关": _组开关(扫参数(平路))})
    # 行为规则.yaml 里的「框架」层（concurrency / backup / watchdog / self / mcp / 接口 / 超时 / 间隔 / 上限）
    行路 = _人格目录(看, "配置", "人工维护", "行为规则.yaml") if 看 else ""
    if 行路 and os.path.isfile(行路):
        出.append({"文件": "行为规则.yaml", "档": "人格", "人格": 看,
                   "标题": "框架（机器自己的规矩）",
                   "改于": time.strftime("%m-%d %H:%M",
                                        time.localtime(os.path.getmtime(行路))),
                   "组名": 配置名词.分组名,
                   "字段": [字 for 字 in 出字段(扫参数(行路))
                            if str(字.get("路径") or "").split(".", 1)[0] == "框架"],
                   "组开关": _组开关(扫参数(行路))})
    return {"ok": True, "看的": 看, "人格们": 名们, "表": 出,
            "自动": [{"文件": os.path.basename(x), "改于": time.strftime(
                "%m-%d %H:%M", time.localtime(os.path.getmtime(x)))}
                for x in sorted(glob.glob(_人格目录(看, "配置", "自动维护", "*")))
                if os.path.isfile(x)]}


def 读原文(档, 名, 人格=""):
    路 = 定位文件(档, 名, 人格)
    with open(路, encoding="utf-8") as f:
        return f.read()


def 写原文(档, 名, 文本, 人格=""):
    """公开入口：全程持 _改档锁（跟 改参数/存端点表 一把锁）。"""
    with _改档锁:
        return _写原文(档, 名, 文本, 人格)


def _写原文(档, 名, 文本, 人格=""):
    """写整份原文，但**先拿 yaml 解一遍**：解不出来就是写错了，一个字节都不落盘。

    配置是这个项目的唯一真相：写坏了，机器人下次热加载就带着坏配置跑，或者起不来。
    所以宁可拒绝，也不「先写进去再说」。
    """
    路 = 定位文件(档, 名, 人格)
    try:
        import yaml as _pyyaml
        解 = _pyyaml.safe_load(文本)
    except Exception as e:  # noqa: BLE001
        raise ValueError("这份 yaml 解析不了，没写：%s" % str(e).splitlines()[0][:160])
    if not isinstance(解, dict):
        raise ValueError("顶层得是个字典「键: 值」，现在解出来是 %s" % type(解).__name__)
    with open(路, encoding="utf-8") as f:
        原 = f.read()
    if 原 == 文本:
        return 0
    _备一份(路, 原)
    with open(路, "w", encoding="utf-8") as f:
        f.write(文本)
    return len(文本.splitlines())


# 配置的中文名：**只查表，不读注释**（表在 机器/控制台/配置名词.py）。
#
# 2026-11-24 之前这里是「注释优先、对照表兜底」：注释写长一点标签就变长，
# 有人改注释界面文案跟着变 —— 文案和注释被绑死了。现在注释只写给人看，
# 标签一律查表；表里没有就照原样给英文键，前端会把它摆成小号等宽的「原名」，
# 绝不回头去读注释。
def 参数中文名(条):
    return 配置名词.取(条.get("路径") or "", 条.get("键") or "")


def 出字段(条们):
    """给前端的字段：带上中文名，**把 yaml 注释（说明）摘掉**。

    规格里说得很明确：文件注释不当说明文字、不当提示语、也不额外长成一条。
    所以注释到这里为止 —— 后端还留着（改参数要认行），但一个字节都不往页面发。
    """
    出 = []
    for 字 in 条们 or []:
        条 = dict(字, 名=参数中文名(字))
        条.pop("说明", None)
        # 三选一那种值（必回 / 模型判断 / 预设概率）：带上候选，前端给下拉，
        # 别让人对着文本框手打「预设概率」这种字符串。
        选 = 配置名词.选项.get(str(条.get("路径") or ""))
        if 选:
            条["选项"] = list(选)
        出.append(条)
    return 出


# 「数一数这个分组有没有真正的启用开关」——
# 配置里有一就把整组的灰掉/放开，没有就不摆开关（宁可没有，也不给假控件）。
def _组开关(字段):
    开 = {}
    for 字 in 字段 or []:
        路 = str(字.get("路径") or "")
        父, _, 末 = 路.rpartition(".")
        if 末 == "enable":
            开[父] = {"路径": 路, "开": str(字.get("值")).strip().lower() in ("true", "yes", "1", "开")}
    return 开


# ---------------------------------------------------------------- 扩展
def _扩展文件(看):
    return _人格目录(看, "配置", "人工维护", "行为规则.yaml")


def _扩展深(看):
    """扩展页看各插件层（记忆学习 / 网络梗库 / 动作路线 / 生活现场 / 情绪引擎）。
    「一个插件一个文件」（2026-12-03）：各插件的开关/参数/规矩在自己的 yaml 里
    （网络梗库.yaml…），加上 行为规则.yaml 的框架层，全读进 淺 一份。
    出话/群聊/戳一戳/转发 在 平台配置.yaml，框架/concurrency/backup 在 行为规则.yaml，
    都归「机器参数」页 —— 插件扩展只列她真会的事。
    """
    深 = {}
    行路 = _扩展文件(看)
    if 行路 and os.path.isfile(行路):
        深.update(读状态(行路) or {})
    # 各插件独立文件（网络梗库.yaml / 记忆学习.yaml…）：顶层键就是插件段名
    # 层名从 plugin.json 派生，不在这里另抄一份中英对照（见 _插件yaml层）。
    if 看:
        for 路 in _插件yaml文件们(看):
            深.update(读状态(路) or {})
    return 深


def _深读(深, 键):
    """'auto.qzone' → 深['auto']['qzone']，中途断了就返回 None。"""
    值 = 深
    for 段 in str(键 or "").split("."):
        if not isinstance(值, dict):
            return None
        值 = 值.get(段)
    return 值


def _项归属(路径, 键们):
    """这条设置归哪个本事：按最长前缀匹配（`auto.qzone_browse` 比 `auto.qzone` 长，
    就归前者）。谁都不属于的返回空串 —— 并发、备份、路径这些本来就没有开关。"""
    路 = str(路径 or "")
    最好 = ""
    for 键 in 键们:
        if 路 == 键 or 路.startswith(键 + "."):
            if len(键) > len(最好):
                最好 = 键
    return 最好


def 扩展页(要求人格=""):
    """插件与扩展中心：一个本事一个开关，开关指向配置里**真的** enable。

    这一页就是「她准干什么」的**唯一**入口（2026-11-24 用户：
    「人设是人设，插件是插件，她准干什么是插件啊」）。行为规则.yaml 整份归这里，
    按平台分四段（通用 / QQ / 哔哩哔哩 / 抖音），每段里就是一条条平铺的本事：
      · 项   —— 一个本事一个插件，一颗开关，每条配一句话和「关了会怎样」；
      · 设置 —— 这个本事自己的数值（上限、间隔、超时…）挂在它下面，
                不再另起一段「细则」（2026-11-26 用户：「不要分细则了，
                本来就是对应功能下面的设置」）。
    这四段底下**没有「大类」**：按「影响聊天的哪一环」分桶是假结构
    （2026-11-26 用户：「影响聊天不代表属于聊天方式，就像 astrbot 一样，
    属于扩展插件」）—— 一个本事就是一个插件，自己带开关、自己带配置。
    哪一条的 enable 在文件里找不到，就标 `在` = False 并在状态里说实话 ——
    绝不摆一颗拨了不落盘的开关。
    """
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    路 = _扩展文件(看) if 看 else ""
    深 = _扩展深(看) if 看 else {}
    出 = []
    开着 = 0
    开关们 = set()          # 已经当开关摆出去的那些键：细则段不再摊第二遍
    # 扩展清单是能力说明，插件目录才是安装事实。删除插件后不再返回残留卡片。
    # 目录英文化后，清单里的「层」仍是中文配置命名空间；认 plugin.json 的「名」
    # 才对得上（记忆学习 ↔ memory_learning），别拿英文目录名直接比中文层名。
    已装层 = set(_插件层表().values())
    for 段 in 扩展清单.表():
        层 = str(段.get("层", 段.get("台", "")))
        if 层 not in 已装层:
            continue
        项们 = []
        for 条 in 段["项"]:
            # 只设置的那几条（并发、备份…）本来就没有 enable，
            # 它们只是「这一组数值挂哪」的落点，没有开关可拨。
            if 条.get("只设置"):
                项们.append(dict(条, 开=False, 在=True, 依赖开=True, 开关=""))
                continue
            # 开关有两种写法：`auto: qzone: enable:` 和顶层的 `group_enable: true`。
            # 先找 <.enable>，没有就把这个键本身当开关（只认真正的布尔）。
            值 = _深读(深, 条["键"] + ".enable")
            目标 = 条["键"] + ".enable"
            if 值 is None and isinstance(_深读(深, 条["键"]), bool):
                值 = _深读(深, 条["键"])
                目标 = 条["键"]
            在 = 值 is not None
            开 = str(值).strip().lower() in ("true", "yes", "1", "开") if 在 else False
            依 = _深读(深, 条["依赖库"] + ".enable") if 条["依赖库"] else True
            依开 = str(依).strip().lower() in ("true", "yes", "1", "开") if 依 is not None else True
            if 开:
                开着 += 1
            if 在:
                开关们.add(目标)
            项们.append(dict(条, 开=开, 在=在, 依赖开=依开, 开关=目标))
        出.append({"台": 段["台"], "说明": 段.get("说明") or "",
                   "层": 段.get("层", 段["台"]), "项": 项们})
    # 同一份文件里剩下的数值 —— 上限、间隔、超时这些「本事开着的时候按什么规矩来」。
    # 开关自己那几个 enable 键不算（它们已经是上面那颗开关了）。
    细则 = []
    # 一处一入口（2026-12-31 用户：「设置项还有插件设置项很乱」）：
    # 行为规则.yaml 的「框架」层与 平台配置.yaml 全量都归「机器参数」页，
    # 插件弹层不再扫这两份 —— 以前整份读进细则，出话/框架/群聊这 73 项
    # 在两页各出现一遍，用户不知道该去哪改。这里只读各插件自己的 yaml。
    插件文件们 = _插件yaml文件们(看)
    for 文件 in 插件文件们:
        if 文件 and os.path.isfile(文件):
            # 每条也带上台：一个文件横跨好几家，页面上按 通用 / QQ / 哔哩哔哩 / 抖音 摊。
            # 也带上来源文件名：配置弹层的字段来自好几份 yaml，保存要各写各的文件，
            # 不带的话前端只能写死 行为规则.yaml，插件 yaml 里的键被 改参数 静默跳过。
            细则 += [dict(字, 台=扩展清单.键平台(字.get("路径")), 文件=os.path.basename(文件))
                     for 字 in 出字段(扫参数(文件))
                     if str(字.get("路径") or "") not in 开关们]
    # 挂在对应本事下面：`image.max_per_msg` 归「看图」，`auto.bili.上限.coin` 归「逛 B 站」。
    # 能收数值的不只是「有开关的键」：只设置 的那几条（backup、interaction…）也收，
    # 另外每条本事还能点名收几个前缀（群名单挂在「群聊总开关」下面）。
    收们 = []
    for 段 in 出:
        for 条 in 段["项"]:
            收们.append(条["键"])
            收们.extend(条.get("收") or ())
    归属 = {}
    for 字 in 细则:
        归属.setdefault(_项归属(字.get("路径"), 收们), []).append(字)
    for 段 in 出:
        for 条 in 段["项"]:
            条["设置"] = 归属.get(条["键"], [])
            for 别名 in (条.get("收") or ()):
                条["设置"] = 条["设置"] + 归属.get(别名, [])
    其它 = 归属.get("", [])
    # 通用规则.yaml 不在这页（2026-12-03）：剩下的 rules.* 是说话/应对/人格规矩，不属于插件，
    # 归「机器参数」页；插件自己的规矩（冲浪/查词典/现代词）已挪到各自插件文件，靠 细则 读入。
    return {"ok": True, "看的": 看, "人格们": 名们, "文件": "行为规则.yaml",
            "台们": list(扩展清单.台序), "台说明": dict(扩展清单.台说明),
            "路径": os.path.relpath(路, Bot根) if 路 else "",
            "组名": 配置名词.分组名, "档": "人格",
            "段": 出, "细则": 细则, "细则数": len(细则), "其它": 其它,
            "其它数": len(其它), "开着": 开着,
            "共": sum(1 for g in 出 for x in g["项"] if not x.get("只设置"))}


def 拨扩展(键, 开, 要求人格=""):
    """把某一项的 enable 写成 true / false。只认清单里有的键（= 插件层的开关）。

    开关住在哪份 yaml 就写哪份（2026-12-03「一个插件一个文件」后 enable 跟着
    插件搬了家，只认 行为规则.yaml 会报「没法拨」）—— 逐行替换，注释和顺序
    不动，机器人下一轮热加载就按新值走。面板不另存一份「开关状态」，
    免得两边说法不一样。
    """
    键 = str(键 or "").strip()
    if 键 not in 扩展清单.键们():
        raise ValueError("清单里没有这一项：%s" % (键 or "(空)"))
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    # enable 可能在 行为规则.yaml，也可能在某个插件自己的 yaml 里 ——
    # 跟 _扩展深 同口径逐份扫，谁有能拨的键就写谁。
    候选 = [_扩展文件(看)] + _插件yaml文件们(看)
    for 路 in 候选:
        if not (路 and os.path.isfile(路)):
            continue
        路们 = {字.get("路径"): 字.get("类型") for 字 in 扫参数(路)}
        目标 = 键 + ".enable"
        if 路们.get(目标) != "开关":
            # 顶层布尔那种写法（框架.voice.enable 这种）
            目标 = 键 if 路们.get(键) == "开关" else None
        if 目标:
            改参数(路, {目标: "true" if 开 else "false"})
            return 扩展页(看)
    raise ValueError("配置里没有能拨的 %s.enable，没法拨" % 键)


# ---------------------------------------------------------------- 插件管理
def _插件根():
    """插件统一目录：机器/core/plugin/。所有插件（她出厂的 + 你导入的）都在这儿，一视同仁。"""
    return os.path.join(机器根, "source", "core", "plugin")


def _插件层表():
    """插件目录 → 中文层名（读各目录 plugin.json 的「名」，缺就退回目录名）。

    路径英文化后目录叫 memory_learning、meme_bank，而扩展清单的「层」和配置
    命名空间仍是中文「记忆学习」「网络梗库」。以 plugin.json 为准对接，既不用
    硬编码中英对照，用户导入的新插件也能自动挂上它的中文名。
    """
    出 = {}
    根 = _插件根()
    if not os.path.isdir(根):
        return 出
    for 条目 in sorted(os.listdir(根)):
        目录 = os.path.join(根, 条目)
        if 条目.startswith(("_", ".")) or not os.path.isdir(目录):
            continue
        名 = 条目
        try:
            with open(os.path.join(目录, "plugin.json"), encoding="utf-8") as f:
                清 = json.load(f)
            if isinstance(清, dict) and str(清.get("名") or "").strip():
                名 = str(清["名"]).strip()
        except Exception:              # noqa: BLE001
            pass
        出[条目] = 名
    return 出


def 读插件UI(插件名):
    """从 plugin.json 读插件自声明的 ui_schema，取代控制台进程直接 import 插件模块。"""
    if not 插件名:
        return {}
    根 = _插件根()
    if not os.path.isdir(根):
        return {}
    for 条目 in sorted(os.listdir(根)):
        目录 = os.path.join(根, 条目)
        if 条目.startswith(("_", ".")) or not os.path.isdir(目录):
            continue
        路 = os.path.join(目录, "plugin.json")
        if not os.path.isfile(路):
            continue
        try:
            with open(路, encoding="utf-8") as f:
                清 = json.load(f)
        except Exception:              # noqa: BLE001
            continue
        if isinstance(清, dict) and str(清.get("名") or "").strip() == 插件名:
            ui = 清.get("ui_schema")
            return ui if isinstance(ui, dict) else {}
    return {}


def _插件yaml文件们(看):
    """某个配置人格下，各插件自己的 <中文层名>.yaml 路径列表。

    以 plugin.json 的「名」为唯一事实源派生，新增/删插件不必再改控制台硬编码清单；
    没有对应 yaml 的插件（指令面板 / 自定义库 / 示范插件）自动跳过。
    """
    if not 看:
        return []
    出 = []
    for 名 in _插件层表().values():
        路 = _人格目录(看, "配置", "人工维护", 名 + ".yaml")
        if os.path.isfile(路):
            出.append(路)
    return 出


def _扫插件目录(根, 来源):
    """扫一个插件根目录，返回 [{名,层,文件,来源,路径,大小,时间}]。不解析源码。"""
    出 = []
    if not 根 or not os.path.isdir(根):
        return 出
    层表 = _插件层表()
    for 条目 in sorted(os.listdir(根)):
        if 条目.startswith(("_", ".")):
            continue
        全 = os.path.join(根, 条目)
        收 = []
        if os.path.isfile(全) and 条目.endswith(".py"):
            收.append((条目, 全, os.path.basename(根)))
        elif os.path.isdir(全):
            for 子 in sorted(os.listdir(全)):
                子路 = os.path.join(全, 子)
                if 子.startswith(("_", ".")) or not 子.endswith(".py"):
                    continue
                if os.path.isfile(子路):
                    收.append((条目 + "/" + 子, 子路, 层表.get(条目, 条目)))
        for 显示, 路, 层 in 收:
            try:
                st = os.stat(路)
                出.append({
                    "名": 显示[:-3] if 显示.endswith(".py") else 显示,
                    "层": 层,
                    "文件": 显示, "来源": 来源, "路径": 路,
                    "大小": st.st_size, "时间": int(st.st_mtime),
                })
            except Exception:              # noqa: BLE001
                pass
    return 出


def 插件们():
    """插件列表：都在 核心/plugin/ 里，一视同仁（都能改/删/重载/停用）。"""
    出 = _扫插件目录(_插件根(), "插件")
    return {"ok": True, "插件目录": _插件根(), "插件": 出}


def _安全文件名(名):
    import re as _re
    名 = os.path.basename(str(名 or "").strip())
    名 = _re.sub(r'[\\/:*?"<>|\s]', "_", 名)
    if not 名.endswith(".py"):
        名 += ".py"
    if 名.startswith("_"):
        名 = "插件" + 名
    return 名[:80]


def 导入插件(内容=None, 链接=None, 文件名=""):
    """导入一个插件到 核心/插件/<类>/。内容=文本 / 链接=URL 拉取。返回落盘路径。

    文件名可带分类：`某类/名字.py` 放进 核心/插件/某类/；不带就放 默认的 自定义/。
    """
    根 = _插件根()
    文件名 = str(文件名 or "").strip()
    # 分类：文件名里带 斜杠 就按分类放，否则放 自定义/。
    # 必须在 _安全文件名 之前拆——它走 basename，斜杠先被削掉的话
    # 下面这句永远为假，分类功能整条死路（以前所有导入都落 自定义/）。
    类 = "自定义库"
    if "/" in 文件名:
        类, 文件名 = 文件名.split("/", 1)
        类 = _安全文件名(类).replace(".py", "")
        if not 类 or 类.startswith((".", "_")):
            类 = "自定义库"
    名 = _安全文件名(文件名)
    目录 = os.path.join(根, 类)
    os.makedirs(目录, exist_ok=True)
    if 链接:
        链 = str(链接).strip()
        # GitHub 网页链接 → raw 直链
        if "github.com" in 链 and "/blob/" in 链:
            链 = 链.replace("github.com", "raw.githubusercontent.com").replace("/blob/", "/")
        try:
            import urllib.request as _u
            req = _u.Request(链, headers={"User-Agent": "persona-machine"})
            with _u.urlopen(req, timeout=20) as r:
                内容 = r.read().decode("utf-8", "replace")
            if not 文件名:
                名 = _安全文件名(链.rstrip("/").rsplit("/", 1)[-1])
        except Exception as e:             # noqa: BLE001
            raise ValueError("链接拉取失败：%s" % e)
    if not 内容 or not str(内容).strip():
        raise ValueError("没有内容（要么粘代码，要么给链接）")
    内容 = str(内容)
    # 基本体检：得像 python、得有 class 定义
    if "class " not in 内容:
        raise ValueError("这不是一个插件：里面没有 class 定义（照 插件模板.py 写）")
    路 = os.path.join(目录, 名)
    i = 1
    while os.path.exists(路):              # 重名加序号
        路 = os.path.join(目录, "%s_%d.py" % (名[:-3], i))
        i += 1
    with open(路, "w", encoding="utf-8") as f:
        f.write(内容)
    return {"ok": True, "输出": "已导入：%s" % os.path.basename(路), "路径": 路}


def 删除插件(路径):
    """删一整个插件（= 核心/插件/ 下那一个目录）。

    控制台交上来的是列表里某一行的 .py 路径 —— 按它找到所属插件目录，整个目录删
    （plugin.json、所有 .py、__pycache__ 一起走）。以前只 os.remove 那一个 .py：
    指令面板 20 个文件只删掉 1 个，插件还半死着。一视同仁，她出厂的也能删。

    返回的 "名" 是 plugin.json 里的插件名 —— 删完要让机器人进程把它卸下（服务端来叫）。
    """
    import shutil
    路 = os.path.realpath(str(路径 or ""))
    根 = os.path.realpath(_插件根())
    if not 路.startswith(根 + os.sep):
        raise ValueError("只能删 核心/plugin/ 里的插件")
    if not os.path.exists(路):
        raise ValueError("没这个文件")
    相 = os.path.relpath(路, 根).split(os.sep)
    目 = os.path.join(根, 相[0]) if 相 and 相[0] not in ("", ".") else ""
    if not 目 or not os.path.isdir(目):
        raise ValueError("找不到插件目录：%s" % (目 or 路))
    名 = ""
    try:
        with open(os.path.join(目, "plugin.json"), encoding="utf-8") as f:
            名 = str((json.load(f) or {}).get("名") or "").strip()
    except Exception:  # noqa: BLE001
        名 = ""
    名 = 名 or os.path.basename(目)
    shutil.rmtree(目)
    # 插件状态表里的键也清掉（不然换回来的时候状态还是旧那份）
    try:
        状态路 = os.path.join(配置根, "插件状态.json")
        with open(状态路, encoding="utf-8") as f:
            状态 = json.load(f) or {}
        if isinstance(状态, dict) and 状态.pop(名, None) is not None:
            with open(状态路, "w", encoding="utf-8") as f:
                json.dump(状态, f, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "输出": "已删除整个插件目录：%s（%s）" % (os.path.basename(目), 名),
            "名": 名, "目录": 目}


# ---------------------------------------------------------------- 容量
def _备份目录们():
    """备份/ 下那些「20261120_002821」形式的目录，按时间新到旧。"""
    出 = []
    try:
        名们 = os.listdir(备份根)
    except OSError:
        return []
    for 名 in 名们:
        路 = os.path.join(备份根, 名)
        if not os.path.isdir(路):
            continue
        if len(名) == 15 and 名[8] == "_" and 名[:8].isdigit():
            出.append((名, 路))
    出.sort(key=lambda x: x[0], reverse=True)
    return 出


def _备份占用():
    """(总占盘, {(dev,ino): [占盘, 出现在哪几份里]}) —— **按 inode 去重**。

    夜间维护是用硬链接做快照的：10 个备份目录各自看着 1.3G，合起来才 1.4G。
    按文件大小直接加会得到 11.6G，那种数只会误导人。
    """
    号 = {}
    for 名, 路 in _备份目录们():
        for 根, _目, 文件们 in os.walk(路):
            for f in 文件们:
                路2 = os.path.join(根, f)
                try:
                    if os.path.islink(路2):
                        continue
                    st = os.lstat(路2)
                except OSError:
                    continue
                键 = (st.st_dev, st.st_ino)
                中 = 号.get(键)
                if 中 is None:
                    号[键] = [_占盘(st), {名}]
                else:
                    中[1].add(名)
    return sum(v[0] for v in 号.values()), 号


def 容量页():
    """日志与容量：谁在吃盘、清一次能省多少。只算机器人自己的那一摊。"""
    项 = []

    def 加(名, 路, 说明, 能清, 备注=""):
        n, b = _量的(路)
        项.append({"名": 名, "路": 路, "文件数": n, "大小": b,
                   "说明": 说明, "能清": 能清, "备注": 备注})

    加("bot.log", os.path.join(日志根, "bot.log"), "她自己的流水", False,
      "夜间维护按「记忆.一级天数」自己清")
    加("events.jsonl", os.path.join(日志根, "events.jsonl"), "收到的原始事件", False,
      "同上，归它自己清")
    加("记忆向量", _人格目录(当前人格(), "缓存"), "语义检索的向量",
      False, "重建很便宜，但没必要")
    加("媒体", 媒体根, "收到的图片文档", False, "她发过的东西，删了她就找不到了")
    备们 = _备份目录们()
    项.append({"名": "备份", "路": 备份根, "文件数": len(备们),
               "大小": _备份占用()[0], "说明": "夜间维护留下的历史快照", "能清": True,
               "备注": "%d 份 | 最老 %s" % (len(备们), 备们[-1][0] if 备们 else "无")})
    加("数据", 数据根, "记忆、日记、对话全在这", False, "这是她本人，不要动")
    return {"ok": True, "时间": time.strftime(TS_FMT), "项": 项,
            "合计": sum(x["大小"] for x in 项),
            "备份": [{"名": 名, "大小": _量的(路)[1]} for 名, 路 in 备们]}


def 清备份(留份=3, 天=0):
    """留最近 留份 份，其余删掉。天 > 0 时把比这还老的也删。"""
    留份 = max(1, int(留份 or 1))
    天 = float(天 or 0)
    限 = time.time() - 天 * 86400 if 天 else 0
    将删 = []
    for 位, (名, 路) in enumerate(_备份目录们()):
        if 位 < 留份 and not (限 and os.path.getmtime(路) < 限):
            continue
        将删.append((名, 路))
    if not 将删:
        return "没有可删的备份「留 %d 份」" % 留份
    要删名 = {名 for 名, _路 in 将删}
    _, 号 = _备份占用()
    # 只算「删完真能拿回来」的那部分：inode 还挂在别的备份里，一分盘都没省
    省 = sum(大小 for 大小, 现 in 号.values() if 现 <= 要删名)
    删 = []
    for 名, 路 in 将删:
        try:
            import shutil as _sh
            _sh.rmtree(路)
            删.append(名)
        except OSError as e:
            raise RuntimeError("%s 删不掉：%s" % (名, e))
    return "删了 %d 份，真省 %s「硬链接跟别的备份共用的不算」\n%s" % (
        len(删), _人读(省), "\n".join(删))


# ---------------------------------------------------------------- 日志
日志源 = ("运行日志", "事件流", "服务输出", "记忆体检")
平台们 = ("全部", "QQ", "哔哩哔哩", "抖音")
# 筛选那一排的「值 / 显示字」：筛本来就是「行里含这个词」，
# 这一串只是常用词的短名字（值要跟 bot.log 里真打的字一致，别改）。
# 放后端是因为前端原来在页面里抄了一份，加一个常用词就得改两边。
筛词们 = (("", "全部"), ("失败", "失败"), ("读空气", "空气"),
          ("回复", "说话"), ("收到事件", "收到"))

# uin → 平台 的缓存：问端点一次要连一次 socket，日志页两秒刷一遍，不能每次都问
_号平台缓存 = {"ts": 0.0, "表": {}}


def 号平台(人格名=""):
    """{uin: 平台} —— 每个号属于哪个平台，按端点自己报的 app_name 认（认不出就不放进来）。

    日志行里既有人格也有平台：一个人格可能同时挂 QQ 和哔哩哔哩两个号，
    光看「这个人格」分不出「她是在群里说还是在私信里说」。
    """
    if time.time() - _号平台缓存["ts"] < 60:
        return _号平台缓存["表"]
    表 = {}
    for 段 in 端点表(人格名):
        try:
            平 = 认平台(_敲一敲(段).get("端"))
        except Exception:  # noqa: BLE001
            continue
        if 段["uin"] and 平:
            表[段["uin"]] = 平
    _号平台缓存.update(ts=time.time(), 表=表)
    return 表


def _尾标(行):
    """行尾的〔人格｜平台〕→ (人格, 平台)；没有这段返回 ("", "")。"""
    m = re.search(r"〔([^〕]{0,40})〕\s*$", 行)
    if not m:
        return "", ""
    段 = m.group(1).split("｜")
    人 = 段[0].strip()
    平 = 段[1].strip() if len(段) > 1 else ""
    return 人, 平


def _事件平台(行, 号表):
    """events.jsonl 一行 → (平台)。body 里的 self_id 就是投递进来的那个号。"""
    try:
        条 = json.loads(行)
        体 = 条.get("body")
        内 = json.loads(体) if isinstance(体, str) else (体 or {})
    except Exception:  # noqa: BLE001
        return ""
    号 = str(内.get("self_id") or "")
    return 号表.get(号, "")


def 日志页(源="运行日志", 行数=300, 筛="", 人格名="", 平台名="全部"):
    """日志：她打的流水 / 收到的原始事件 / journald / 记忆体检。

    筛（可选）：只留含这个词的行 —— 「失败」「读空气」「发送」「收到」这几个最常用。
    「服务输出」按人格取 unit：一人格一进程，第二个她的输出在 persona-machine@她 里，
    写死主单元就只能看到第一个人的。

    人格 / 平台（2026-11-23）：bot.log 是整个机器共用的一份，一个人格挂两个平台时
    全混在一个文件里。现在每一行行尾都带〔人格｜平台〕，这里按两维切；
    没有行尾标记的行不归任何人格/平台。
    """
    源 = 源 if 源 in 日志源 else "运行日志"
    平台名 = 平台名 if 平台名 in 平台们 else "全部"
    号表 = 号平台(人格名)
    if 源 == "服务输出":
        行们 = _读服务(机器人单元(人格名), 行数)
        标 = [("", "")] * len(行们)
    else:
        路 = {"运行日志": os.path.join(日志根, "bot.log"),
              "事件流": os.path.join(日志根, "events.jsonl"),
              "记忆体检": os.path.join(日志根, "memory_health.log")}[源]
        行们 = _读尾巴(路, 行数)
        标 = []
        for 行 in 行们:
            if 源 == "事件流":
                标.append(("", _事件平台(行, 号表)))
            elif 源 == "运行日志":
                标.append(_尾标(行))
            else:
                标.append(("", ""))
    总 = len(行们)
    未标 = sum(1 for 人, _平 in 标 if not 人) if 源 == "运行日志" else 0
    # 人格：只认带〔人格｜平台〕标记的行
    留 = [(行, 标[i][1]) for i, 行 in enumerate(行们)
         if (not 人格名) or 标[i][0] == 人格名]
    if 筛:
        留 = [(行, 平) for 行, 平 in 留 if 筛 in 行]
    if 平台名 != "全部" and 源 in ("运行日志", "事件流"):
        留 = [(行, 平) for 行, 平 in 留 if 平 == 平台名]
    行们 = [行 for 行, _平 in 留]
    return {"ok": True, "源": 源, "源们": list(日志源), "行": 行们,
            "行数": len(行们), "筛后": len(行们) != 总, "原行数": 总,
            "平台": 平台名, "平台们": list(平台们),
            "人格": 人格名, "人格们": 人格们(),
            # 筛选芯片那份清单也从这儿念：前端别自己再抄一遍词表
            "筛们": [{"值": v, "字": n} for v, n in 筛词们],
            "平台可切": 源 in ("运行日志", "事件流"), "未标": 未标}


# ---------------------------------------------------------------- 配置 / 取色 / 页面
def 读控制台配置():
    值 = 读平铺(配置件)
    出 = {}
    for 键, 类, 默 in 配置键:
        v = 值.get(键, 默)
        if 类 == "数字":
            try:
                v = int(v)
            except (TypeError, ValueError):
                v = 默
        elif 类 == "开关":
            v = str(v).strip().lower() in ("是", "true", "1", "yes")
        出[键] = v
    return 出


def 写控制台配置(新值):
    """只换值不动注释 —— 跟参数页同一套做法。返回 (改了几项, 跳过的键)。"""
    return 改参数(配置件, {k: v for k, v in (新值 or {}).items()
                          if k in {x[0] for x in 配置键}})


_取色 = {"时候": 0.0, "值": None}
_外观服务 = "com.deepin.daemon.Appearance"
_外观对象 = "/com/deepin/daemon/Appearance"


def _跑(命令, 超时=2.5):
    try:
        return subprocess.run(命令, capture_output=True, text=True, timeout=超时).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def _bus串(文本):
    文本 = (文本 or "").strip()
    if len(文本) > 1 and 文本[0] == "s" and 文本[1] in " \"'":
        文本 = 文本[1:].strip()
    return 文本.strip("\"'")


def 取色(强制=False):
    """壁纸主色，给前端生成整套 M3 配色（「跟随壁纸」）。

    深度/UOS 的外观服务本来就在做这件事：GetActiveColors 给的就是从壁纸里挑出来的
    强调色（浅一个、深一个），换壁纸它自己会重算 —— 不用去解码图片。
    """
    现在 = time.time()
    if not 强制 and _取色["值"] is not None and 现在 - _取色["时候"] < 10:
        return _取色["值"]
    出 = {"ok": False, "源": "", "壁纸": "", "种子": "", "种子浅": "", "种子深": ""}
    # busctl + 深度/UOS 外观服务只在 Linux 桌面存在；其它平台安静降级到前端默认色
    if os.name != "posix" or not shutil.which("busctl"):
        _取色["时候"] = 现在
        _取色["值"] = 出
        return 出
    壁纸 = _bus串(_跑(["busctl", "--user", "call", _外观服务, _外观对象,
                       _外观服务, "GetCurrentWorkspaceBackground"]))
    if 壁纸.startswith("file:"):
        出["壁纸"] = 壁纸
    色们 = [s.strip() for s in _bus串(_跑(["busctl", "--user", "call", _外观服务, _外观对象,
                                           _外观服务, "GetActiveColors"])).split(",")
            if s.strip().startswith("#")]
    if 色们:
        出.update({"ok": True, "源": "桌面外观服务 GetActiveColors",
                   "种子浅": 色们[0], "种子深": (色们[1] if len(色们) > 1 else 色们[0]),
                   "种子": 色们[1] if len(色们) > 1 else 色们[0]})
    _取色["时候"] = 现在
    _取色["值"] = 出
    return 出


def 构建号():
    """页面每隔几秒问一次：这个数变了就整页刷（改了文件不用手动 F5）。"""
    flutter入口 = os.path.join(本层, "client", "build", "web", "index.html")
    return int(os.stat(flutter入口).st_mtime)


# ---------------------------------------------------------------- CSRF 令牌
# 「本机免访问令牌」只是**鉴权**口径，不是免 CSRF：网页里藏一段 fetch 就能
# 以 127.0.0.1 的身份 POST —— /api/plugins/import 等价于直接装任意插件（RCE）。
# 所以写操作（POST）一律另要一把「页面令牌」：
#   1. Origin/Referer 对得上自己（浏览器总会带，带上就查）；
#   2. X-CSRF-Token 带的是页面加载时下发的那把（防表单/简单请求伪造）。
# 命令行想写就先 `GET /api/csrf` 取一把，再带上。
_csrf表 = {}
_csrf锁 = threading.Lock()


def 发csrf():
    """发一把写操作令牌。**每次加载页面发一把新的**（不是一次请求一把 ——
    页面一次会话要写很多回，一把用到关页）。旧的留 24 小时再清。"""
    令 = secrets.token_urlsafe(32)
    现 = time.time()
    with _csrf锁:
        for k, 时 in list(_csrf表.items()):
            if 现 - float(时 or 0) > 86400:
                _csrf表.pop(k, None)
        _csrf表[令] = 现
    return 令


def 验csrf(值):
    """这把令牌是不是我们发出去的。"""
    令 = str(值 or "").strip()
    if not 令:
        return False
    with _csrf锁:
        return 令 in _csrf表


def 页面():
    flutter入口 = os.path.join(本层, "client", "build", "web", "index.html")
    try:
        with open(flutter入口, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return "<h1>index.html 不见了</h1>"


def _端口占用(地址, 端口):
    try:
        with socket.create_connection((地址, 端口), timeout=0.4):
            return True
    except OSError:
        return False


def _开(网址):
    try:
        import webbrowser
        webbrowser.open(网址)
    except Exception:  # noqa: BLE001
        print("[控制台] 自己开浏览器访问 %s" % 网址)


def _监听地址(服务, 配=None):
    """服务**实际**绑在哪个地址上（配置文件里那个只是「重启后会用的」）。

    令牌闸拿它判断「这条访问是不是从外面进来的」：用配的值会判错 ——
    命令行 `--地址 0.0.0.0` 覆盖时文件里还写着 127.0.0.1；
    改了文件没重启时同理。`0.0.0.0` / `::` 这种「全听」一律算非本机。
    """
    址 = ""
    try:
        址 = str((服务.server_address or ("", 0))[0] or "")
    except (AttributeError, IndexError, TypeError):
        址 = ""
    if not 址:
        址 = str((配 or {}).get("监听地址") or "")
    return 址


def 网页(端口=0, 地址="", 开浏览器=True):
    """起控制台。参数全从 控制台/控制台配置.yaml 来，命令行只做临时覆盖。"""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    配置 = 读控制台配置()
    端口 = int(端口 or 配置["监听端口"])
    地址 = 地址 or 配置["监听地址"]
    开浏览器 = 配置["自动开浏览器"] if 开浏览器 is None else 开浏览器
    if _端口占用(地址, 端口):
        网址 = "http://%s:%d/" % (地址, 端口)
        print("[控制台] %s 已经在跑了，直接打开浏览器" % 网址, flush=True)
        if 开浏览器:
            _开(网址)
        return 0

    锁 = threading.Lock()          # 改参数/重启一次只做一件

    class 处理(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _写(self, 原):
            try:
                self.wfile.write(原)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def _回(self, 体, 类型="application/json; charset=utf-8", 状态=200):
            原 = 体.encode("utf-8") if isinstance(体, str) else 体
            self.send_response(状态)
            self.send_header("Content-Type", 类型)
            self.send_header("Cache-Control", "no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Length", str(len(原)))
            self.end_headers()
            self._写(原)

        def _参(self):
            import urllib.parse as _up
            原 = self.path.split("?", 1)[1] if "?" in self.path else ""
            return dict(_up.parse_qsl(原))

        def _安全(self, 做, 坏话):
            try:
                return self._回(json.dumps(做(), ensure_ascii=False, default=str))
            except Exception as e:  # noqa: BLE001
                return self._回(json.dumps(
                    {"ok": False, "message": "%s：%s: %s" % (坏话, type(e).__name__, e)},
                    ensure_ascii=False))

        def _访问信息(self, 参=None):
            """这一趟从哪儿来、要不要令牌。顶栏那颗小标签和 /api/访问 都读它。"""
            配 = 读控制台配置()
            层 = 访问.分层(self.client_address[0])
            # **听着的地址**要用服务器自己的（配置文件改了但没重启时，配置里那个是「以后」，
            # 命令行 --地址 覆盖掉的更是压根没进文件）—— 用配置值会把令牌闸判错。
            听 = _监听地址(self.server, 配)
            要 = 访问.要令牌(self.client_address[0], 听, 配.get("访问令牌") or "")
            return {"访问": 层, "客户端": self.client_address[0],
                    "监听": 听,
                    "端口": int(配.get("监听端口") or 0),
                    "要令牌": 要, "有令牌": bool(str(配.get("访问令牌") or "").strip()),
                    "说明": 访问.说明(self.client_address[0], 听, 配.get("访问令牌") or "")}

        def _令牌闸(self, 参=None):
            """要不要令牌。放行返回 True（顺手把 401 页也发了，调用方直接 return）。"""
            信 = self._访问信息(参)
            if not 信["要令牌"]:
                return True
            配 = 读控制台配置()
            if 访问.比对(访问.取令牌(self.headers, 参), 配.get("访问令牌") or ""):
                return True
            正文 = ("<!doctype html><meta charset=\"utf-8\"><title>要令牌</title>"
                    "<h2>这个控制台要令牌</h2><p>它在「%s」上听着，从%s进来得带令牌："
                    "在网址后面加 <code>?令牌=…</code>。令牌写在 "
                    "<code>机器/console/控制台配置.yaml</code> 的「访问令牌」那一行。</p>"
                    % (信["监听"], 信["访问"])).encode("utf-8")
            try:
                self.send_response(401)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(正文)))
                self.end_headers()
                self._写(正文)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            return False

        def _csrf闸(self):
            """写操作的 CSRF 闸。放行返回 True；不放行回 403 并 return False。

            两道，都要过：
              1. Origin/Referer 是不是自己（浏览器跨站 POST 一定带攻击源）；
              2. X-CSRF-Token 是不是页面加载时下发的那把（表单/简单请求带不了自定义头）。
            """
            自 = str(self.headers.get("Host") or "").strip()
            for 键 in ("Origin", "Referer"):
                来 = str(self.headers.get(键) or "").strip()
                if not 来 or 来 == "null":
                    continue
                主 = urllib.parse.urlsplit(来).netloc
                if 主 and 主 != 自:
                    self._回(json.dumps(
                        {"ok": False,
                         "message": "跨站请求被拒（%s 不是这个控制台）" % 主},
                        ensure_ascii=False), 状态=403)
                    return False
            # 浏览器自己声明的来源：跨站一律拒（比 Origin 更严，老浏览器没有就跳过）
            站 = str(self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if 站 in ("cross-site", "same-site"):
                self._回(json.dumps(
                    {"ok": False, "message": "跨站请求被拒（Sec-Fetch-Site: %s）" % 站},
                    ensure_ascii=False), 状态=403)
                return False
            if not 验csrf(self.headers.get("X-CSRF-Token")):
                self._回(json.dumps(
                    {"ok": False,
                     "message": ("缺写操作令牌：页面带上 X-CSRF-Token"
                                 "（加载时已下发）；命令行先 GET /api/csrf 取一把")},
                    ensure_ascii=False), 状态=403)
                return False
            return True

        def do_GET(self):
            路 = self.path.split("?")[0]
            # 浏览器发中文路径时是百分号编码的（/api/%E5%90%8C%E6%AD%A5），
            # 不解码就跟字面量对不上 —— 表现是「页面报 404，路由明明写着」。
            路 = urllib.parse.unquote(路)
            # 健康检查：免令牌、只回静态状态，供监控/脚本探活
            if 路 == "/healthz":
                return self._回(json.dumps({"ok": True, "status": "up",
                                            "service": "persona-machine"},
                                           ensure_ascii=False))
            参 = self._参()
            if not self._令牌闸(参):
                return
            if 路 == "/api/访问":
                return self._回(json.dumps(dict(self._访问信息(参), ok=True),
                                           ensure_ascii=False))
            if 路 == "/api/csrf":
                # 给命令行/脚本发一把写操作令牌（页面自己的在 HTML 里）
                return self._回(json.dumps({"ok": True, "csrf": 发csrf()},
                                           ensure_ascii=False))
            if 路 in ("/", "/index.html"):
                return self._回(页面(), "text/html; charset=utf-8")
            # Flutter 构建产物：/main.dart.js /flutter.js /assets/... 等静态文件
            # 只从 客户端/build/web/ 里取，防穿目录（绝不拿 路 拼绝对路径）。
            flutter根 = os.path.join(本层, "client", "build", "web")
            if os.path.isdir(flutter根) and 路 != "/" and not 路.startswith("/api/"):
                相对 = 路.lstrip("/")
                if 相对 and not 相对.startswith("..") and not os.path.isabs(相对):
                    实际 = os.path.normpath(os.path.join(flutter根, 相对))
                    if 实际.startswith(os.path.normpath(flutter根) + os.sep):
                        if os.path.isfile(实际):
                            类型表 = {
                                ".js": "text/javascript; charset=utf-8",
                                ".html": "text/html; charset=utf-8",
                                ".css": "text/css; charset=utf-8",
                                ".json": "application/json",
                                ".png": "image/png",
                                ".jpg": "image/jpeg",
                                ".svg": "image/svg+xml",
                                ".ico": "image/x-icon",
                                ".woff2": "font/woff2",
                                ".wasm": "application/wasm",
                                ".ttf": "font/ttf",
                                ".otf": "font/otf",
                            }
                            扩 = os.path.splitext(实际)[1].lower()
                            类型 = 类型表.get(扩, "application/octet-stream")
                            try:
                                with open(实际, "rb") as f:
                                    原 = f.read()
                            except OSError:
                                return self.send_error(404)
                            self.send_response(200)
                            self.send_header("Content-Type", 类型)
                            self.send_header("Cache-Control", "no-store, must-revalidate")
                            self.send_header("Content-Length", str(len(原)))
                            self.end_headers()
                            return self._写(原)
            if 路 == "/api/同步":
                return self._回(json.dumps(两端状态.同步包(参.get("自")),
                                           ensure_ascii=False))
            if 路 == "/api/build":
                return self._回(json.dumps({"id": 构建号()}))
            if 路 == "/api/config":
                return self._回(json.dumps(读控制台配置(), ensure_ascii=False))
            if 路 == "/api/monet":
                return self._安全(取色, "取色失败")
            if 路 == "/api/overview":
                return self._安全(lambda: 概览(参.get("人格") or ""), "概览拼不出来")
            if 路 == "/api/platform":
                return self._安全(lambda: 平台页(参.get("人格") or ""), "平台页拼不出来")
            if 路 == "/api/model":
                return self._安全(lambda: 模型页(参.get("人格") or ""), "模型页拼不出来")
            if 路 == "/api/model/models":
                return self._安全(lambda: 模型候选(参.get("人格") or "",
                                                   参.get("址") or "",
                                                   参.get("类") or "大脑",
                                                   参.get("密钥") or ""),
                                  "拉不到模型表")
            if 路 == "/api/persona":
                return self._安全(lambda: 人格页(参.get("人格") or ""), "人格页拼不出来")
            if 路 == "/api/memory":
                return self._安全(lambda: 记忆页(参.get("人格") or "",
                                                参.get("条数") or 40), "记忆页拼不出来")
            if 路 == "/api/chat":
                return self._安全(lambda: 对话页(参.get("人格") or "",
                                                参.get("类别") or "群聊",
                                                参.get("行数") or 60), "对话页拼不出来")
            if 路 == "/api/mood":
                return self._安全(lambda: 情绪页(参.get("人格") or ""), "情绪页拼不出来")
            if 路 == "/api/ext":
                return self._安全(lambda: 扩展页(参.get("人格") or ""), "扩展页拼不出来")
            if 路 == "/api/params":
                return self._安全(lambda: 参数页(参.get("人格") or ""), "参数页拼不出来")
            if 路 == "/api/params/raw":
                return self._安全(lambda: {"ok": True, "文本": 读原文(
                    参.get("档") or "机器", 参.get("文件"), 参.get("人格") or "")},
                    "读原文失败")
            if 路 == "/api/logs":
                return self._安全(lambda: 日志页(参.get("源") or "运行日志",
                                                参.get("行数") or 300, 参.get("筛") or "",
                                                参.get("人格") or "",
                                                参.get("平台") or "全部"),
                                  "日志读不出来")
            if 路 == "/api/clean":
                return self._安全(容量页, "容量算不出来")
            if 路 == "/api/plugins":
                return self._安全(插件们, "插件列表读不出")
            if 路 == "/api/connection":
                # 连接状态：三个协议端的连接看护写 协议/数据/连接状态.json，这里读出来给控制台
                try:
                    _状态路径 = os.path.join(Bot根, "Bridge", "数据", "连接状态.json")
                    _状态 = {}
                    if os.path.isfile(_状态路径):
                        with open(_状态路径, encoding="utf-8") as f:
                            _状态 = json.load(f)
                    return self._回(json.dumps({"ok": True, "连接": _状态}, ensure_ascii=False))
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps({"ok": False, "message": str(e)}, ensure_ascii=False))
            if 路 == "/api/plugin-ui":
                # 插件 UI Schema 是静态声明，直接读 plugin.json：控制台进程不再 import 插件代码
                插件名 = self._参().get("插件", "")
                try:
                    ui_schema = 读插件UI(插件名)
                    return self._回(json.dumps({"ok": True, "ui_schema": ui_schema}, ensure_ascii=False))
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps({"ok": False, "message": str(e)}, ensure_ascii=False))
            if 路 == "/favicon.ico":
                # 浏览器一定会来要一次图标，没有就吃一个 404 —— 干脆给个空 204，
                # 控制台不该在 console 里留红字
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self.send_error(404)

        def do_POST(self):
            路 = self.path.split("?")[0]
            路 = urllib.parse.unquote(路)
            if not self._令牌闸(self._参()):
                return
            if not self._csrf闸():
                return
            try:
                长 = int(self.headers.get("Content-Length") or 0)
                体 = json.loads(self.rfile.read(长).decode("utf-8") or "{}")
            except Exception:  # noqa: BLE001
                体 = {}
            if not isinstance(体, dict):
                体 = {}

            if 路 == "/api/persona":
                # 建一个人格。**建人格只在机器人这边**：人格是「她是谁」，不是「她怎么被连上」。
                # 只落 机器/数据/人格/<名>/ 一份目录，规则在 机器/控制台/服务端/人格.py；
                # 号是连接的事（平铺在 数据/账号/），建完去连接控制台「加一个号」。
                try:
                    造 = 人格共享.建(体.get("名") or "", 名称=体.get("名称") or "",
                                     抄自=体.get("抄自") or "", 端口=体.get("端口") or 0)
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                段 = ["已建人格「%s」" % 造["人格"],
                      "落在 %s | 监听口 %d" % (造["数据目录"], 造["端口"])]
                if 造["抄自"]:
                    段.append("配置照「%s」抄了一份：%s" % (造["抄自"], " / ".join(造["配置"])))
                else:
                    段.append("配置没抄：去「人格设定」填人设，或者照现成的抄一份再改")
                段.append("号在连接控制台加（那一页不分人格，一个号一行）")
                return self._回(json.dumps(
                    {"ok": True, "输出": "\n".join(段), "造的": 造,
                     "人格": 人格页(造["人格"])}, ensure_ascii=False, default=str))

            if 路 == "/api/persona-run":
                # 起/停一个人格（一人格一进程：主单元 or persona-machine@<名> 模板实例）
                try:
                    名 = str(体.get("名") or "").strip()
                    输出 = 人格运行(名, bool(体.get("开", True)))
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(
                    {"ok": True, "输出": 输出, "人格": 人格页(名)},
                    ensure_ascii=False, default=str))

            if 路 == "/api/persona-delete":
                # 删一个人格 = 把它那整份数据目录挪进 备份/，**不是 rm**：
                # 人设、记忆、日记都在里面，删错了还能捞回来。
                # （连接那边现在是平铺的号，跟人格没有对应关系，所以这里没有「名下的号」要收。）
                名 = str(体.get("名") or "").strip()
                try:
                    输出 = _搬走人格(名)
                except Exception as e:  # noqa: BLE001
                     return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(
                    {"ok": True, "输出": 输出, "人格们": 人格们()},
                    ensure_ascii=False, default=str))

            if 路 == "/api/model/test":
                # 「测试连通」：真发一次请求（就问一句「回一个字：好」），
                # 用页面上还没保存的地址/模型也能先试 —— 配完到底通不通，只认这一下。
                try:
                    出 = 模型试连(体.get("人格") or "", 体.get("址") or "",
                                  体.get("模型") or "", 体.get("密钥") or "",
                                  类=体.get("类") or "大脑")
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": str(e)}, ensure_ascii=False))
                return self._回(json.dumps(出, ensure_ascii=False))

            if 路 == "/api/同步":
                try:
                    出 = 两端状态.写(体, str(体.get("来源") or "机器人控制台"))
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(dict(出, ok=True), ensure_ascii=False))
            if 路 == "/api/endpoints":
                try:
                    人 = 选人格(体.get("人格") or "", 人格们())
                    路2 = 网络配置路(人)
                    端点 = 体.get("端点") or []
                    # token 空着的那一条：连接控制台那边知道这个号的真 token，照它补上。
                    # 不补就是「页面敲一下 401、机器人发消息也 401」—— 而那不是人抄漏了，
                    # 是这格本来就不该由他填（token 是连接那边生成的）。
                    补了 = []
                    for 条 in 端点:
                        if not isinstance(条, dict):
                            continue
                        uin = str(条.get("uin") or "").strip()
                        if not str(条.get("token") or "").strip():
                            一 = 连接一处(uin)
                            if 一.get("token"):
                                条["token"] = 一["token"]
                                补了.append(uin)
                        口 = str(条.get("url") or "").strip()
                        if not 口:
                            一 = 连接一处(uin)
                            if 一.get("url"):
                                条["url"] = 一["url"]
                    文 = 存端点表(路2, 端点)
                    if 补了:
                        文 = ("（%s 的 token 是照连接控制台那份补的，省得抄错）\n" % "、".join(补了)) + 文
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(
                    {"ok": True, "输出": 文, "平台": 平台页(人)}, ensure_ascii=False))
            if 路 == "/api/ext":
                try:
                    出 = 拨扩展(体.get("键") or "", bool(体.get("开")), 体.get("人格") or "")
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(出, ensure_ascii=False, default=str))
            if 路 == "/api/plugins/import":
                try:
                    出 = 导入插件(体.get("内容"), 体.get("链接"), 体.get("文件名") or "")
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(出, ensure_ascii=False, default=str))
            if 路 == "/api/plugins/delete":
                try:
                    出 = 删除插件(体.get("路径") or "")
                    # 文件删了只是磁盘上没了 —— 机器人进程里那个实例还在。
                    # 让它把「卸下」这个插件（实例/能力/服务/导出/模块缓存全摘），别人不动。
                    卸 = []
                    for 人 in 运行中的人格():
                        try:
                            回 = _机器人内部(人, {"动作": "卸下", "名": 出.get("名") or ""})
                            卸.append("%s：%s" % (人, 回.get("输出") or 回.get("message") or "?"))
                        except Exception as e:  # noqa: BLE001
                            卸.append("%s：卸下没成（%s）" % (人, e))
                    if 卸:
                        出["输出"] = "%s；%s" % (出.get("输出") or "", "；".join(卸))
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(出, ensure_ascii=False, default=str))
            if 路 == "/api/plugins/reload":
                # 热重载一个插件：**机器人进程里**那个加载器才作数（控制台是另一个进程）。
                # 走 127.0.0.1:<listen_port>/内部/插件 的内部命令，让机器人自己 reload。
                try:
                    名 = str(体.get("名") or "").split("/")[0].strip()
                    个们 = 运行中的人格() or [选人格(体.get("人格") or "", 人格们())]
                    回们 = []
                    for 人 in 个们:
                        回 = _机器人内部(人, {"动作": "重载", "名": 名})
                        回们.append("%s：%s" % (人, 回.get("输出") or 回.get("message") or "?"))
                    出 = {"ok": True, "输出": "；".join(回们)}
                except Exception as e:  # noqa: BLE001
                    出 = {"ok": False, "message": "热重载要在机器人进程里做：%s" % e}
                return self._回(json.dumps(出, ensure_ascii=False, default=str))
            if 路 == "/api/plugins/toggle":
                try:
                    名 = str(体.get("名") or "").strip()
                    if not 名:
                        raise ValueError("没给插件名")
                    开 = bool(体.get("开"))
                    动作 = "启用" if 开 else "停用"
                    # 热生效：加载器只在机器人进程里，得让它自己去 启用/停用
                    # （以前只写 插件状态.json，页面显示改了、机器人还在跑旧的）。
                    个们 = 运行中的人格()
                    if not 个们:
                        raise RuntimeError("机器人没在跑")
                    回们 = []
                    热 = 0
                    for 人 in 个们:
                        try:
                            回 = _机器人内部(人, {"动作": 动作, "名": 名})
                            if 回.get("ok"):
                                热 += 1
                            回们.append("%s：%s" % (
                                人, 回.get("输出") or 回.get("message") or "?"))
                        except Exception as e:      # noqa: BLE001
                            回们.append("%s：机器人没应（%s）" % (人, e))
                    if 热:
                        出 = {"ok": True, "输出": "；".join(回们)}
                    else:
                        出 = {"ok": False, "message": "；".join(回们) or "机器人没应"}
                except Exception as e:  # noqa: BLE001
                    出 = {"ok": False, "message": "%s: %s" % (type(e).__name__, e)}
                return self._回(json.dumps(出, ensure_ascii=False, default=str))
            if 路 == "/api/params":
                档 = 体.get("档") or "机器"
                名 = 体.get("文件")
                改 = 体.get("改动") or {}
                try:
                    路2 = 定位文件(档, 名, 体.get("人格") or "")
                    条数, 跳过 = 改参数(路2, 改)
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                出 = 参数页(体.get("人格") or "")
                _说明 = "存了 %d 项" % 条数
                if 跳过:
                    _说明 += "；跳过（没找到或只读）：%s" % "、".join(跳过)
                return self._回(json.dumps(
                    {"ok": True, "输出": _说明, "参数": 出}, ensure_ascii=False))
            if 路 == "/api/params/raw":
                try:
                    行数 = 写原文(体.get("档") or "机器", 体.get("文件"),
                                  体.get("内容") if "内容" in 体 else (体.get("文本") or ""),
                                  体.get("人格") or "")
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps(
                    {"ok": True, "输出": "整份写进去了（%d 行）" % 行数,
                     "参数": 参数页(体.get("人格") or "")}, ensure_ascii=False))
            if 路 == "/api/clean":
                if not 锁.acquire(blocking=False):
                    return self._回(json.dumps({"ok": False, "message": "上一下还没做完"},
                                               ensure_ascii=False))
                try:
                    文 = 清备份(体.get("留份") or 3, 体.get("天") or 0)
                    出 = 容量页()
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                finally:
                    锁.release()
                return self._回(json.dumps({"ok": True, "输出": 文, "容量": 出},
                                           ensure_ascii=False))
            if 路 == "/api/restart":
                if not 锁.acquire(blocking=False):
                    return self._回(json.dumps({"ok": False, "message": "上一下还没做完"},
                                               ensure_ascii=False))
                try:
                    # 一个人格一个进程：重启的是「她」那个本地本体，不用 systemd
                    人 = 选人格(体.get("persona") or "", 人格们())
                    文 = 重启本体(人)
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "重启没发出去：%s" % e}, ensure_ascii=False))
                finally:
                    锁.release()
                return self._回(json.dumps({"ok": True, "输出": 文}, ensure_ascii=False))
            if 路 == "/api/config":
                try:
                    写控制台配置(体.get("值") or {})
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps(
                        {"ok": False, "message": "%s: %s" % (type(e).__name__, e)},
                        ensure_ascii=False))
                return self._回(json.dumps({"ok": True, "值": 读控制台配置()},
                                           ensure_ascii=False))
            return self.send_error(404)

    class 静默默认(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, 请求, 对方):
            """浏览器刷新/切页会把连接掐掉：那是它自己走了，不是出错，别往日志里撒堆栈。
            别的异常照旧打出来 —— 真出问题时不能静音。"""
            import sys as _sys
            错 = _sys.exc_info()[1]
            if isinstance(错, (BrokenPipeError, ConnectionResetError)):
                return
            return super().handle_error(请求, 对方)

    srv = 静默默认((地址, 端口), 处理)
    
    # 控制台进程只读 plugin.json 拿 ui_schema，不 import 任何 core.plugin.*（一刀切进程隔离）
    备插件加载环境()

    网址 = "http://%s:%d/" % (地址, 端口)
    print("[控制台] 机器人控制台 %s（%s）" % (网址, os.path.join(Bot根, "")), flush=True)
    if 开浏览器:
        线程 = threading.Thread(target=lambda: (time.sleep(0.8), _开(网址)), daemon=True)
        线程.start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[控制台] 收到退出信号", flush=True)
    finally:
        srv.server_close()
    return 0


def main(argv=None):
    # ui_schema 直接读 plugin.json，无需预加载插件
    备插件加载环境()

    import argparse
    ap = argparse.ArgumentParser(description="机器人控制台（她自己的 WebUI）")
    ap.add_argument("--端口", type=int, default=0)
    ap.add_argument("--地址", default="")
    ap.add_argument("--不开浏览器", dest="浏览器", action="store_false", default=None)
    ap.add_argument("--看", nargs="*", default=None,
                    help="调试用：概览/平台/模型/人格/记忆/对话/情绪/参数/日志（打进 stdout 退出）")
    a = ap.parse_args(argv)
    if a.看:
        名前 = a.看[0] if a.看 else "概览"
        表 = {"概览": 概览, "平台": 平台页, "模型": 模型页, "人格": 人格页,
              "记忆": 记忆页, "对话": 对话页, "情绪": 情绪页, "参数": 参数页,
              "日志": 日志页, "容量": 容量页, "扩展": 扩展页}
        if 名前 not in 表:
            print("只有这些：%s" % "、".join(表))
            return 2
        print(json.dumps(表[名前](), ensure_ascii=False, indent=2, default=str))
        return 0
    return 网页(a.端口, a.地址, a.浏览器)


if __name__ == "__main__":
    sys.exit(main())
