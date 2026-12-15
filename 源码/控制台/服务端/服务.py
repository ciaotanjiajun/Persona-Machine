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
日志根 = os.path.join(数据根, "日志")
媒体根 = os.path.join(数据根, "媒体")
素材根 = os.path.join(数据根, "素材")
配置根 = os.path.join(数据根, "配置")
人格根 = os.path.join(数据根, "人格")
备份根 = os.path.join(Bot根, "备份")     # 备份刻意留在顶层：它是两边的历史副本

单元 = "persona-machine"          # 机器人自己的 systemd 单元：面板说的「在跑」就是它
配置件 = os.path.join(本层, "控制台配置.yaml")

# 跟 核心/框架/运行状态.TS_FMT 同款。本文件不 import 运行状态（一 import 就清临时文件），本地抄一份。
TS_FMT = "%Y-%m-%d %H:%M:%S"

# ---------------------------------------------------------------- 自己带的共用件
# 机器人控制台**不 import 连接侧任何东西**：两个项目是独立的，只走 HTTP 说话。
# 这两样（两端状态 / 访问）在 机器/控制台/脚本库/ 下有自己的一份副本，
# 和连接那份是两份独立文件 —— 改一边不会把另一边拽坏，代价是要改两遍。
# （2026-12-03 修：以前加的是 本层/前端，可 两端状态/访问 实际在 本层/脚本，
#  服务端/ 那一层往里 import 就 ModuleNotFoundError —— 改加 脚本/。）
_脚本 = os.path.join(本层, "脚本库")   # 本层=控制台/，脚本在 控制台/脚本库/
if _脚本 not in sys.path:
    sys.path.insert(0, _脚本)
_服务端 = 服务端
if _服务端 not in sys.path:
    sys.path.insert(0, _服务端)      # 同目录的 配置名词 / 扩展清单 / 人格
# 机器/src（核心.框架 包在 核心/框架/）
if src根 not in sys.path:
    sys.path.insert(0, src根)
# 机器根（兼容入口兜底；加载插件.py 已归 核心/框架/）
if 机器根 not in sys.path:
    sys.path.insert(0, 机器根)
import 两端状态  # noqa: E402
import 访问  # noqa: E402
import 配置名词  # noqa: E402      # 配置的中文名：机器人自己的事
import 扩展清单  # noqa: E402      # 本目录
import 人格 as 人格共享  # noqa: E402   # 本目录：人格只在机器人侧存在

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


_状态缓存 = {}


def 读状态(路径, 默认=None):
    """读状态卡：按 (mtime, size) 缓存 —— 记忆卡 500KB，没必要每 3 秒重解析一遍。

    优先 PyYAML（C 加载器），没装才退 ruamel（纯 Python，一张卡 20ms，卡一多就卡）。
    """
    默认 = 默认 if 默认 is not None else {}
    try:
        st = os.stat(路径)
    except OSError:
        return 默认
    键 = (st.st_mtime_ns, st.st_size)
    中 = _状态缓存.get(路径)
    if 中 and 中[0] == 键:
        return 中[1]
    try:
        import yaml as _y
        with open(路径, encoding="utf-8") as f:
            值 = _y.safe_load(f)
    except Exception:  # noqa: BLE001
        try:
            from ruamel.yaml import YAML
            with open(路径, encoding="utf-8") as f:
                值 = YAML(typ="safe").load(f)
        except Exception:  # noqa: BLE001
            return 默认
    if 值 is None:
        值 = 默认
    _状态缓存[路径] = (键, 值)
    return 值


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
    """journald 尾巴（服务的标准输出）。机器人自己打的流水在 bot.log，那是文件。"""
    try:
        完 = subprocess.run(
            ["journalctl", "--user", "-u", 单元名, "-n", str(int(行数)),
             "--no-pager", "--output=short-iso"],
            capture_output=True, text=True, timeout=15)
    except Exception:  # noqa: BLE001
        return []
    return [x for x in (完.stdout or "").splitlines() if x.strip()]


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
def _进程内存(pid):
    """这个进程实际占了多少物理内存「字节」。读不到就 None，不瞎猜。"""
    try:
        with open("/proc/%d/status" % int(pid), encoding="utf-8", errors="replace") as f:
            for 行 in f:
                if 行.startswith("VmRSS:"):
                    return int(行.split()[1]) * 1024
    except (OSError, ValueError, TypeError):
        return None
    return None


def _进程年龄(pid):
    """活了多久「秒」。从 /proc 的 starttime 算，比解析 systemctl 的时间戳稳。"""
    try:
        钟 = os.sysconf("SC_CLK_TCK")
        with open("/proc/%d/stat" % int(pid), encoding="utf-8", errors="replace") as f:
            段 = f.read().rsplit(")", 1)[1].split()
        起始 = float(段[19]) / 钟
        with open("/proc/uptime", encoding="utf-8") as f:
            开机 = float(f.read().split()[0])
        return max(0, int(开机 - 起始))
    except (OSError, ValueError, IndexError, TypeError):
        return None


def 本机概况():
    """内存总量/可用、负载、开机多久 —— 概览页顶上那排用。"""
    出 = {"内存总量": None, "内存可用": None, "负载": None, "开机": None}
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for 行 in f:
                if 行.startswith("MemTotal:"):
                    出["内存总量"] = int(行.split()[1]) * 1024
                elif 行.startswith("MemAvailable:"):
                    出["内存可用"] = int(行.split()[1]) * 1024
                if 出["内存总量"] and 出["内存可用"]:
                    break
    except (OSError, ValueError):
        pass
    try:
        出["负载"] = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        pass
    try:
        with open("/proc/uptime", encoding="utf-8") as f:
            出["开机"] = int(float(f.read().split()[0]))
    except (OSError, ValueError):
        pass
    return 出


def 服务概况(单元名=单元):
    """机器人这个单元的活性、pid、内存、活了多久、重启过几次。"""
    条 = {"状态": "?", "子": "", "pid": None, "内存": None, "已活": None, "重启": None}
    try:
        完 = subprocess.run(
            ["systemctl", "--user", "show", 单元名 + ".service", "--no-pager",
             "-p", "ActiveState", "-p", "SubState", "-p", "ExecMainPID", "-p", "NRestarts"],
            capture_output=True, text=True, timeout=10)
        值 = {}
        for 行 in (完.stdout or "").splitlines():
            if "=" in 行:
                k, v = 行.split("=", 1)
                值[k.strip()] = v.strip()
        条["状态"] = 值.get("ActiveState") or "?"
        条["子"] = 值.get("SubState") or ""
        try:
            条["pid"] = int(值.get("ExecMainPID") or 0) or None
        except ValueError:
            条["pid"] = None
        try:
            条["重启"] = int(值.get("NRestarts") or 0)
        except ValueError:
            条["重启"] = None
    except Exception as e:  # noqa: BLE001
        条["错"] = "%s: %s" % (type(e).__name__, e)
    if 条["pid"]:
        条["内存"] = _进程内存(条["pid"])
        条["已活"] = _进程年龄(条["pid"])
    return 条


# ---------------------------------------------------------------- 人格
def 默认人格():
    """主单元（ExecStart 里没带 --人格 的那种）实际跑的是谁。

    现在网络配置.yaml 按人格分了（数据/人格/<人格>/网络配置.yaml），进程也由 --人格 启动；
    这里只在「没带 --人格」时兜底，看第一个有数据的目录。
    """
    名们 = 人格们()
    return 名们[0] if 名们 else ""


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
    """这个 unit 现在是不是 active。判断「她在不在跑」就看进程，不看配置。"""
    try:
        完 = subprocess.run(["systemctl", "--user", "is-active",
                              "%s.service" % 单元名],
                            capture_output=True, text=True, timeout=8)
        return (完.stdout or "").strip() == "active"
    except Exception:  # noqa: BLE001
        return False


def _实例单元名(模板, 人):
    """模板实例的 systemd 单元名（不带 .service）。**中文必须转义**：
    `systemctl` 不认 `persona-machine@伊蕾娜` → 要 `persona-machine@\\xe4\\xbc...` 这种。

    用 systemd-escape 拿正式名（跟 systemctl 自己说的是同一个）；拿不到就退回原名。
    """
    名 = str(人 or "").strip()
    if not 名:
        return 模板
    try:
        完 = subprocess.run(["systemd-escape", "--template=%s@.service" % 模板, 名],
                            capture_output=True, text=True, timeout=5)
        出 = (完.stdout or "").strip()
        if 完.returncode == 0 and 出.endswith(".service"):
            return 出[:-8]
    except Exception:  # noqa: BLE001
        pass
    return "%s@%s" % (模板, 名)


def 机器人单元(人格名=""):
    """这个人格该由哪个 unit 管 —— 一个人格一个进程，别再一律用主单元。

    判据跟连接侧 协议端单元() 一个思路：**主单元的 ExecStart 里带的 `--人格 X`
    是不是它**。是 → persona-machine；不是（或者主单元压根没带参数、跑的是别人）→
    persona-machine@<人格> 实例，端口/数据/端点全在它自己的 数据/人格/<人格>/ 里。
    """
    人 = str(人格名 or "").strip() or 默认人格()      # 没说是谁就按默认那个人格算
    if not 人:
        return "persona-machine"
    try:
        完 = subprocess.run(["systemctl", "--user", "show", "persona-machine",
                             "-p", "ExecStart", "--value"],
                            capture_output=True, text=True, timeout=10)
        文 = (完.stdout or "") + (完.stderr or "")
    except Exception:  # noqa: BLE001
        文 = ""
    m = re.search(r"--人格[\s=]+(\S+)", 文)
    if m:
        return "persona-machine" if m.group(1).strip("'\"") == 人 else _实例单元名("persona-machine", 人)
    return "persona-machine" if 人 in ("", 默认人格()) else _实例单元名("persona-machine", 人)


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
    新 = os.path.join(人格根, 人, "网络配置.yaml") if 人 else ""
    if 新 and os.path.isfile(新):
        return 新
    旧 = os.path.join(人格根, "网络配置.yaml")
    return 旧 if os.path.isfile(旧) else 新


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
    with _rq.build_opener(_rq.ProxyHandler({})).open(请求, timeout=超时) as 回:
        return json.loads(回.read().decode("utf-8"))


def 端点表(人格名=""):
    """[{uin,url,token,平台}] —— 端点: 一段，一个号一段。

    规矩跟机器人侧一模一样（运行状态.端点表）：控制台看到的必须是机器人真在用的那张表，
    两边各写一套的话，改完页面机器人还在用旧的，就成了两处真相。

    平台是端点自己报的（认平台() 问 app_name），不是人填的配置项 ——
    2026-11-26 用户：「你之前那个自动识别平台不是挺好的，你自己非要加个平台选择干嘛」。
    配置里没填就从连接控制台借（连接端点们() 有「平台」字段）。
    """
    值 = 读状态(网络配置路(人格名))
    出 = []
    原 = (值 or {}).get("端点") if isinstance(值, dict) else None
    连接表 = 连接端点们()  # 从连接控制台借平台/token
    if isinstance(原, list):
        for 条 in 原:
            if not isinstance(条, dict):
                continue
            址 = str(条.get("url") or "").strip()
            if not 址:
                continue
            uin = str(条.get("uin") or "").strip()
            # 平台优先用配置里的，没填就从连接控制台借
            平台 = str(条.get("平台") or "").strip()
            if not 平台:
                借 = 连接一处(uin, 连接表)
                平台 = str(借.get("平台") or "").strip()
            出.append({"uin": uin, "url": 址,
                       "token": str(条.get("token") or "").strip(),
                       "平台": 平台})
    return 出


def 端点主号(人格名="", 表=None):
    """哪个号是「默认出面号」：后台主动行为（问候、空间、学习）用它出面。

    2026-11-23 改：**不再让人挑主号**（用户：「不要分什么主号了」）。
    理由很实在：主号是个实现细节 —— 机器人需要一个「没人指定时用谁」的答案，
    但这个答案该由它自己算，不该让配置的人去点一颗「主号」按钮。

    算法（不看网络，纯读配置）：配置文件里记的那个号还在表里就用它（老文件就是这样）；
    不在了就取表里的第一个。注意**不能**在这里去问端点是什么平台（那要发 HTTP，
    而 端点们() 又会回头调这个函数，会绕成环）。
    """
    值 = 读状态(网络配置路(人格名))
    表 = 表 if 表 is not None else 端点表(人格名)
    if not 表:
        return ""
    名们 = [x["uin"] for x in 表]
    号 = str((值 or {}).get("主号") or "").strip()
    return 号 if 号 in 名们 else 名们[0]


def 认平台(端名=""):
    """这个号是哪个平台的：只看端点自己报的 app_name（qqhook-bili / qqhook-protocol）。

    认不出来就返回空串 —— 控制台只写「不知道」，不猜。
    刻意不去翻 连接/人格/账号索引.yaml：那份清单归连接那边，机器人这边连它叫什么
    都不该知道（端点表就是机器人眼里的全部），两边各读各的文件才不会有第二处真相。
    """
    名 = str(端名 or "").strip().lower()
    if not 名:
        return ""
    if "bili" in 名:
        return "哔哩哔哩"
    # 抖音协议端（连接/抖音）自报的是 qqhook-douyin。不认这一条的话，
    # 一个抖音号会在这一页被标成 QQ —— 那正是「猜错一个号，记忆和语气全串台」。
    if "douyin" in 名 or "qqhook-dy" in 名 or "dyhook" in 名:
        return "抖音"
    return "QQ"


def _解状态(答):
    """get_status 的两种形状都认。

    11 是扁的：{online, good, app_name, ...}
    12 是：{good, bots: [{self: {platform, user_id}, online}]}
    控制台不该因为对面换了协议版本就瞎 —— 认两代是这一层的事，
    上面那些页面用的还是同一套字段。
    """
    数据 = (答 or {}).get("data") if isinstance(答, dict) else None
    if not isinstance(数据, dict):
        return {}
    if isinstance(数据.get("bots"), list) and 数据["bots"]:
        第 = 数据["bots"][0] if isinstance(数据["bots"][0], dict) else {}
        自己 = 第.get("self") or {}
        出 = dict(数据)
        出.update({"online": 第.get("online"), "good": 数据.get("good", True),
                   # 12 里没有 app_name，平台写在 self.platform 里
                   "app_name": 自己.get("platform") or "",
                   "账号": 自己.get("user_id") or "", "协议": "12"})
        return 出
    return 数据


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
        _直连 = urllib.request.build_opener(urllib.request.ProxyHandler({}))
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
        _直连 = _rq.build_opener(_rq.ProxyHandler({}))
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

    「主」这个字段留着只为兼容老调用方（后台主动行为要知道默认用谁），
    **页面上不再显示、也不能再点** —— 用户 2026-11-23 定的：账号一律平等。
    """
    表 = 端点表(人格名)
    主 = 端点主号(人格名, 表)
    出 = []
    连接表 = 连接端点们()  # 从连接控制台借平台
    for 段 in 表:
        记 = {"uin": 段["uin"], "url": 段["url"], "主": 段["uin"] == 主,
              "掩": 掩码(段["token"])}
        敲 = _敲一敲(段)
        记.update(敲)
        # 平台是端点自己报的（认平台() 问 app_name），不是人填的配置项 ——
        # 2026-11-26 用户：「你之前那个自动识别平台不是挺好的，你自己非要加个平台选择干嘛」。
        # 优先用连接控制台的「平台」（配置的真相），其次端点实测，最后才退回文件里那行老值。
        借 = 连接一处(段["uin"], 连接表)
        记["平台实测"] = 敲.get("平台") or ""
        记["平台"] = str(借.get("平台") or "").strip() or 记["平台实测"] or str(段.get("平台") or "").strip()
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


def 她的日程(名):
    日程 = 读状态(_人格目录(名, "配置", "自动维护", "日程状态.yaml"))
    块们 = [x for x in (日程.get("blocks") or []) if isinstance(x, dict)] \
        if isinstance(日程.get("blocks"), list) else []
    现在 = time.strftime("%H:%M")
    当前 = None
    for 块 in 块们:
        起, 止 = str(块.get("start") or ""), str(块.get("end") or "")
        if 起 and 止 and 起 <= 现在 < 止:
            当前 = 块
            break
    return {"日期": str(日程.get("date") or ""), "段数": len(块们),
            "当前": None if not 当前 else {
                "时段": "%s-%s" % (当前.get("start"), 当前.get("end")),
                "在做什么": 当前.get("title") or "",
                "忙": bool(当前.get("busy")), "睡": bool(当前.get("sleep")),
                "穿": 当前.get("outfit") or ""},
            "块们": [{"时段": "%s-%s" % (x.get("start"), x.get("end")),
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
            "最后维护": _时刻(维.get("最后维护") or 维.get("上次维护时间"))}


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
    「主号 + 端点」由端点编辑器管（那是结构化的一段），监听口那几个平铺键走字段表。
    """
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    路 = 网络配置路(看)
    字段 = 出字段([字 for 字 in 扫参数(路)
                   if 字["键"] not in ("端点", "主号")])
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
            "连接端点": 连接端点们()}


def _模型段(深):
    """模型那段拿出来。段名只有一种写法：`模型:` —— 这一格装的是
    「任意 OpenAI 兼容接口」，不是只有 DeepSeek（2026-11-26 用户：
    「模型不只有 ds，想换其他模型都行」）。"""
    if not isinstance(深, dict):
        return {}
    段 = 深.get("模型")
    return 段 if isinstance(段, dict) else {}


def _模型接口(要求人格="", 址="", 模型="", 密钥=""):
    """凑齐「用哪个地址、哪把钥匙、哪个模型」：页面传来的优先（还没保存也能先试），
    没传就读这个人的配置。密钥只从 密钥配置.yaml 的 brain_key 读，不落页面。"""
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    深 = _模型段(读状态(_人格目录(看, "配置", "人工维护", "模型配置.yaml")))
    址 = str(址 or "").strip() or str(深.get("base_url") or "").strip()
    模 = str(模型 or "").strip() or str(深.get("model") or "").strip()
    if not 密钥:
        密 = 读状态(os.path.join(配置根, "密钥配置.yaml"))
        密钥 = str((密 or {}).get("brain_key") or "") if isinstance(密, dict) else ""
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


def 模型候选(要求人格="", 址=""):
    """拉这个接口自己的模型表（OpenAI 兼容的 `GET /models`）。

    为什么不是内置一份模型名单：名单会过期，而且中转站上的模型跟官方不一样。
    拉不到就说拉不到 —— 绝不拿一份编的名单让人挑。
    """
    看, 址, _, 钥 = _模型接口(要求人格, 址)
    if not 址:
        raise ValueError("还没填接口地址")
    头 = {"Accept": "application/json"}
    if 钥:
        头["Authorization"] = "Bearer " + 钥
    import urllib.request as _rq
    try:
        with _rq.urlopen(_rq.Request(址 + "/models", headers=头), timeout=20) as r:
            答 = json.loads(r.read().decode("utf-8", "replace") or "{}")
    except Exception as e:                     # noqa: BLE001
        raise RuntimeError(_接口错(e, "拉不到模型表"))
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
    return {"ok": True, "看的": 看, "址": 址, "模型": sorted(set(名们)),
            "数": len(set(名们))}


def 模型试连(要求人格="", 址="", 模型="", 密钥=""):
    """发一次真请求（就问一句「回一个字：好」），报用时、她那句话、花了几个 token。

    这是「配完到底通不通」的唯一实话：按钮点下去走的是跟正式对话同一条路 ——
    同一个地址、同一把钥匙、同一个模型，只是 max_tokens 很小。
    """
    看, 址, 模, 钥 = _模型接口(要求人格, 址, 模型, 密钥)
    if not 址:
        raise ValueError("还没填接口地址")
    if not 模:
        raise ValueError("还没填模型名")
    if not 钥:
        raise ValueError("还没有密钥：去这张卡的「密钥」那一段填对话模型密钥")
    体 = {"model": 模, "messages": [{"role": "user", "content": "回一个字：好"}],
          "max_tokens": 16, "stream": False}
    import urllib.request as _rq
    起 = time.time()
    try:
        with _rq.urlopen(_rq.Request(
                址 + "/chat/completions", data=json.dumps(体).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + 钥}, method="POST"),
                timeout=45) as r:
            答 = json.loads(r.read().decode("utf-8", "replace") or "{}")
    except Exception as e:                     # noqa: BLE001
        raise RuntimeError(_接口错(e, "连不上"))
    用时 = round(time.time() - 起, 2)
    选 = (((答.get("choices") or [{}])[0] or {}).get("message") or {}).get("content") or ""
    用 = 答.get("usage") if isinstance(答.get("usage"), dict) else {}
    return {"ok": True, "看的": 看, "址": 址, "模型": str(答.get("model") or 模),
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

    # key 不回真值：只给前 6 后 4 的掩码 + 已配置/未配置，`值` 一律清空
    # （前端那个框留空＝不改；真值要是跟着 JSON 下发，掩码就白做了）
    密 = []
    for 字 in 扫参数(密路):
        值 = str(字.get("值") or "")
        掩 = (值[:6] + "…" + 值[-4:]) if len(值) > 12 else ("已配置" if 值 else "未配置")
        密.append(dict(字, 值="", 密=True, 掩=掩))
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
    服务商 = {"地址键": 址键, "模型键": 模键,
              "地址": str(深.get("base_url") or ""), "模型": str(深.get("model") or ""),
              "密钥": 有钥, "协议": "OpenAI 兼容"}
    剩字段 = [字 for 字 in 全字段
              if str(字.get("路径") or "") not in (址键, 模键)]
    return {"ok": True, "看的": 看, "人格们": 名们, "服务商": 服务商,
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
    from 人格 import _查名            # 人格名校验（挡 / \ .. 和 . 开头，防路径穿越）
    名 = _查名(名)                    # 不校验的话 `名=../..` 能把整个 数据根 搬进备份
    目 = os.path.join(人格根, 名)
    if not os.path.isdir(目):
        raise RuntimeError("没有这个人格目录：%s" % 目)
    行 = []
    # 在跑就先停：进程还开着文件句柄，挪走了它会往旧 inode 里继续写，看着像「没删干净」
    单元 = 机器人单元(名)
    if 单元活(单元):
        try:
            subprocess.run(["systemctl", "--user", "stop", "%s.service" % 单元],
                           capture_output=True, text=True, timeout=90)
            行.append("已停 %s" % 单元)
        except Exception as e:  # noqa: BLE001
            行.append("停 %s 没成：%s" % (单元, e))
    到 = os.path.join(备份根, time.strftime("%Y%m%d-%H%M%S"), "删除人格", 名)
    os.makedirs(os.path.dirname(到), exist_ok=True)
    shutil.move(目, 到)
    行.append("已把 %s 挪到 %s（人设、记忆、日记都在里面，要找回搬回来就行）" % (目, 到))
    行.append("连接那边的号没动：号是平铺的，跟人格没有对应关系")
    return "\n".join(行)


def 人格运行(名, 开=True):
    """起/停一个人格那个 systemd 单元（一人格一进程）。

    主单元（persona-machine）跑的是主单元 ExecStart 里 --人格 写的那个；
    其他人格走 persona-machine@<转义名> 模板单元（~/.config/systemd/user/persona-machine@.service）。
    """
    名 = str(名 or "").strip()
    if 名 not in 人格们():
        raise RuntimeError("没有这个人格：%s" % 名)
    单元 = 机器人单元(名)
    动作 = "start" if 开 else "stop"
    完 = subprocess.run(["systemctl", "--user", 动作, "%s.service" % 单元],
                        capture_output=True, text=True, timeout=90)
    if 完.returncode != 0:
        raise RuntimeError("systemctl %s %s 失败：%s"
                           % (动作, 单元, ((完.stderr or "") + (完.stdout or "")).strip()[:300]))
    return "%s %s（%s）" % ("已启动" if 开 else "已停止", 名, 单元)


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
            "最近": 最近[:int(条数)], "日记": 日们[:8], "学习": 学们}


def 对话页(要求人格="", 类别="群聊", 行数=60):
    """对话：她跟人说过什么。群聊/私聊各一份全档（jsonl），从尾巴读。"""
    名们 = 人格们()
    看 = 选人格(要求人格, 名们)
    件 = "群聊全档.jsonl" if str(类别).startswith("群") else "私聊全档.jsonl"
    路 = _人格目录(看, "对话", 件)
    原行 = _读尾巴(路, int(行数) * 2)
    行们 = []
    for 行 in 原行:
        try:
            记 = json.loads(行)
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(记, dict):
            continue
        行们.append({"ts": str(记.get("ts") or ""), "me": bool(记.get("me")),
                     "who": str(记.get("who") or 记.get("uid") or ""),
                     "chat": str(记.get("chat") or ""),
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
    许 = 承.get("承诺") if isinstance(承.get("承诺"), list) else \
        (承.get("items") if isinstance(承.get("items"), list) else [])
    承们 = [{"事": str(x.get("text") or x.get("事") or "")[:120],
             "到": _时刻(x.get("until") or x.get("due")),
             "了": bool(x.get("done") or x.get("成了"))}
            for x in 许[-8:] if isinstance(x, dict)]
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
def _去注释(值):
    """切掉行尾注释：`auto   # 主对话` → ('auto', '   # 主对话')。"""
    引 = ""
    i = 0
    while i < len(值):
        字 = 值[i]
        if 引 == '"':
            if 字 == "\\":
                i += 2          # 双引号里 \" 是转义，别当成收尾
                continue
            if 字 == 引:
                引 = ""
        elif 引 == "'":
            if 字 == "'" and i + 1 < len(值) and 值[i + 1] == "'":
                i += 2          # 单引号里 '' 是转义
                continue
            if 字 == 引:
                引 = ""
        elif 字 in "\"'":
            引 = 字
        elif 字 == "#" and (i == 0 or 值[i - 1] in " \t"):
            前 = 值[:i]
            值部 = 前.rstrip()
            return 值部, 前[len(值部):] + 值[i:]
        i += 1
    return 值.rstrip(), ""


def _引号跨行(行们, 序, 值):
    """值以引号开头、本行却没合上（`modern_words: '……` 引号在后面的行才收）。

    YAML 允许单/双引号标量跨行 —— 行式解析只认第一行就只能拿到半截，
    编辑保存把半截盖上去、后半截留在原地，整份 yaml 就报废了。
    返回整段的结束行号（不含）；本行已合上或文件到头返回 None/末尾。
    """
    引 = 值[0]
    文, 行号 = 值, 序
    起 = 1                      # 首行跳过开头那个引号；续行从行首看
    while True:
        i = 起
        while i < len(文):
            字 = 文[i]
            合上 = False
            if 引 == "'":
                if 字 == "'":
                    if i + 1 < len(文) and 文[i + 1] == "'":
                        i += 2
                        continue
                    合上 = True
            elif 字 == "\\":
                i += 2
                continue
            elif 字 == '"':
                合上 = True
            if 合上:
                # 首行合上 = 不跨行（返回 None 走老路）；续行合上 = 整段到这行为止
                return None if 行号 == 序 else 行号 + 1
            i += 1
        行号 += 1
        起 = 0
        if 行号 >= len(行们):
            return 行号                             # 到文件尾都没合上：吞到底
        文 = 行们[行号]


def _类型(值):
    文 = 值.strip().strip("\"'")
    if 文 in ("true", "false", "yes", "no"):
        return "开关"
    if 文 == "":
        return "空"
    try:
        int(文)
        return "整数"
    except ValueError:
        pass
    try:
        float(文)
        return "小数"
    except ValueError:
        pass
    return "文本"


def 扫参数(路径):
    """摊成 [字段]：开关 / 整数 / 小数 / 短文本 / 多行块 / 长文本 / 列表块。"""
    try:
        with open(路径, encoding="utf-8") as f:
            行们 = f.read().splitlines()
    except OSError:
        return []
    件 = []
    容器 = {}
    栈 = []
    列表缩进 = []
    块头 = None
    说明 = []
    for 序, 行 in enumerate(行们):
        去空 = 行.strip()
        缩进 = len(行) - len(行.lstrip(" \t"))
        if 块头 is not None:
            if not 去空 or 缩进 > 块头:
                continue
            块头 = None
        if not 去空:
            说明 = []
            continue
        if 去空.startswith("#"):
            说 = 去空.lstrip("#").strip()
            # 文件头那一行（`# 网络配置 | 自动维护：否 | …`）不是下一条的说明，别粘上去
            if "自动维护：" not in 说:
                说明.append(说)
            continue
        while 栈 and 栈[-1]["缩进"] >= 缩进:
            栈.pop()
        while 列表缩进 and 列表缩进[-1] >= 缩进:
            列表缩进.pop()
        if 去空.startswith("-"):
            列表缩进.append(缩进)
            说明 = []
            if 栈:
                父 = 容器.get(栈[-1]["路径"])
                if 父:
                    父["有列表"] = True
            continue
        if 列表缩进:
            说明 = []
            continue
        if ":" not in 行:
            说明 = []
            continue
        键, _, 剩 = 行.strip().partition(":")
        键 = 键.strip()
        路径键 = ".".join([层["键"] for 层 in 栈] + [键])
        值, _尾 = _去注释(剩)
        值 = 值.strip()
        条 = {"路径": 路径键, "键": 键, "层": len(栈), "行号": 序,
              "缩进": 缩进, "说明": " ".join(说明), "有列表": False}
        说明 = []
        if 值 == "" or 值.startswith("&") or 值.startswith("*"):
            容器[路径键] = 条
            栈.append({"缩进": 缩进, "键": 键, "路径": 路径键})
            continue
        if 值 in ("[]", "{}"):
            条.update({"值": "", "类型": "列表", "只读": False, "空表": True,
                       "块首": 序, "块尾": 序 + 1})
            件.append(条)
            continue
        if len(值) > 1 and 值[0] in "|>" and set(值[1:]) <= set("-+0123456789") or 值 in ("|", ">"):
            内容 = []
            内容缩 = None
            尾 = 序 + 1
            while 尾 < len(行们):
                行2 = 行们[尾]
                if not 行2.strip():
                    内容.append("")
                    尾 += 1
                    continue
                缩2 = len(行2) - len(行2.lstrip(" \t"))
                if 缩2 <= 缩进:
                    break
                if 内容缩 is None:
                    内容缩 = 缩2
                内容.append(行2[内容缩:] if len(行2) > 内容缩 else "")
                尾 += 1
            while 内容 and not 内容[-1]:
                内容.pop()
            条.update({"值": "\n".join(内容), "类型": "多行", "只读": False,
                       "首行": 序 + 1, "尾行": 尾,
                       "内容缩": 内容缩 if 内容缩 is not None else 缩进 + 2})
            件.append(条)
            块头 = 缩进
            continue
        # 跨行引号标量：`键: '……` 引号到后面的行才合上。整段吞进来按长文本处理，
        # 记下尾行让 改参数 整段替换 —— 只认第一行的话，改一次就写坏整份 yaml。
        if 值[:1] in ("'", '"'):
            跨尾 = _引号跨行(行们, 序, 值)
            if 跨尾 is not None:
                原文 = "\n".join([值] + 行们[序 + 1:跨尾])
                try:
                    import yaml as _pyyaml
                    真 = _pyyaml.safe_load(原文)
                except Exception:  # noqa: BLE001
                    真 = 原文
                文 = str(真) if 真 is not None else ""
                条.update({"值": 文, "类型": "长文本", "只读": False, "全长": len(文),
                           "尾行": 跨尾})
                件.append(条)
                块头 = 缩进
                continue
        净 = 值.strip("\"'")
        类 = _类型(值)
        if 类 == "文本" and (len(净) > 120 or "\\" in 净):
            真 = 净
            if 值[:1] in ("'", '"'):
                try:
                    import yaml as _pyyaml
                    真 = _pyyaml.safe_load(值)
                except Exception:  # noqa: BLE001
                    真 = 净
            条.update({"值": str(真), "类型": "长文本", "只读": False, "全长": len(str(真))})
            件.append(条)
            continue
        条.update({"值": 净, "类型": 类, "只读": False})
        件.append(条)
    for 路径键, 条 in 容器.items():
        if not 条["有列表"] or 路径键 in {x["路径"] for x in 件}:
            continue
        首 = 条["行号"] + 1
        尾 = 首
        while 尾 < len(行们):
            行2 = 行们[尾]
            if 行2.strip() and (len(行2) - len(行2.lstrip(" \t"))) <= 条["缩进"]:
                break
            尾 += 1
        件.append({"路径": 路径键, "键": 条["键"], "层": 条["层"], "行号": 条["行号"],
                   "缩进": 条["缩进"], "说明": 条["说明"],
                   "值": "\n".join(行们[首:尾]).rstrip(), "类型": "列表", "只读": False,
                   "块首": 首, "块尾": 尾, "空表": False})
    import yaml as _pyyaml
    for 条 in 件[:]:
        if 条["类型"] != "列表":
            continue
        try:
            值 = _pyyaml.safe_load(条["值"]) if 条["值"] else []
        except _pyyaml.YAMLError:
            continue
        if isinstance(值, list):
            条["条目"] = 值
        elif isinstance(值, dict) and any(x["路径"].startswith(条["路径"] + ".") for x in 件):
            件.remove(条)
    件.sort(key=lambda x: x["行号"])
    return 件


def _写成值(类型, 值):
    if 类型 == "开关":
        if isinstance(值, str):
            return "true" if 值.strip().lower() in ("true", "yes", "1", "开", "是") else "false"
        return "true" if 值 else "false"
    if 类型 in ("整数", "小数"):
        return str(值).strip()
    return str(值)


_改档锁 = threading.Lock()   # 改参数/存端点表/写原文 共用：读-改-写-核对-还原必须一体，
                             # 否则核对失败的「整份还原」会把别人的并发写覆盖掉


def 改参数(路径, 改动):
    """公开入口：全程持锁。返回 (改了几项, 跳过的键)。"""
    with _改档锁:
        return _改参数(路径, 改动)


def _改参数(路径, 改动):
    """改动 = {路径: 新值}。逐处只动该动的那几行，注释和顺序一个字节不动。

    三件事保命：从下往上改（多行块会改行数）、写完重扫核对、对不上整份还原。
    找不到/只读的键不再静默丢——列进返回值的「跳过」，让前端如实回报。
    """
    with open(路径, encoding="utf-8") as f:
        原 = f.read()
    行们 = 原.splitlines()
    字段 = {字["路径"]: 字 for 字 in 扫参数(路径)}
    任务 = []
    跳过 = []
    for 键路, 新值 in (改动 or {}).items():
        字 = 字段.get(键路)
        if not 字 or 字["只读"]:
            跳过.append(键路)          # 别静默丢：前端发了就要如实回「没存上」
            continue
        任务.append((字, 新值))
    任务.sort(key=lambda 对: -对[0]["行号"])
    改动过 = []
    for 字, 新值 in 任务:
        键路 = 字["路径"]
        类 = 字["类型"]
        if 类 in ("整数", "小数"):
            try:
                int(str(新值).strip()) if 类 == "整数" else float(str(新值).strip())
            except (TypeError, ValueError):
                raise ValueError("%s 要一个%s，收到的是 %r"
                                 % (键路, "整数" if 类 == "整数" else "数字", 新值))
        if 类 == "多行":
            行们[字["首行"]:字["尾行"]] = [
                ((" " * int(字["内容缩"])) + 行 if 行.strip() else "")
                for 行 in str(新值).replace("\r\n", "\n").split("\n")]
            改动过.append((键路, str(新值).strip()))
            continue
        if 类 == "列表":
            import yaml as _pyyaml
            if isinstance(新值, list):
                新文本 = _pyyaml.safe_dump(新值, allow_unicode=True, sort_keys=False) if 新值 else ""
                前缀 = " " * (字["缩进"] + 2)
                新行们 = [前缀 + 行 for 行 in 新文本.splitlines()]
            elif isinstance(新值, str):
                新行们 = [x for x in 新值.replace("\r\n", "\n").split("\n") if x.strip()]
            else:
                raise ValueError("%s 需要列表" % 键路)
            头 = 行们[字["行号"]].partition(":")[0]
            试验 = 头 + ":\n" + "\n".join(新行们) if 新行们 else 头 + ": []"
            try:
                _pyyaml.safe_load(试验)
            except Exception as e:  # noqa: BLE001
                raise ValueError("%s 这段 yaml 不对，没写：%s"
                                 % (键路, str(e).splitlines()[0][:120]))
            if 字.get("空表") or not 新行们:
                _旧值, 尾注 = _去注释(行们[字["行号"]].partition(":")[2])
                首行 = 头 + (":" if 新行们 else ": []")
                if 尾注:
                    首行 += " " + 尾注.lstrip()
                行们[字["行号"]:字["块尾"]] = [首行] + 新行们
            else:
                行们[字["块首"]:字["块尾"]] = 新行们
            改动过.append((键路, "\n".join(新行们).strip()))
            continue
        if 类 == "长文本":
            新行 = 行们[字["行号"]].partition(":")[0] + ": " + json.dumps(
                str(新值), ensure_ascii=False)
            if 字.get("尾行") and 字["尾行"] > 字["行号"] + 1:
                行们[字["行号"]:字["尾行"]] = [新行]   # 跨行标量：整段换成一行
            else:
                行们[字["行号"]] = 新行
            改动过.append((键路, str(新值).strip()))
            continue
        行 = 行们[字["行号"]]
        旧值, 尾注 = _去注释(行.partition(":")[2])
        新文 = _写成值(类, 新值)
        if 类 in ("文本", "空") and (not 新文 or any(c in 新文 for c in "#:")
                                    or 新文 != 新文.strip()
                                    or 新文[0] in "-[]{}&*!|>"):
            新文 = "'" + 新文.replace("'", "''") + "'"
        头 = 行.partition(":")[0] + ":"
        新行 = 头 + (" " + 新文 if 新文 else "")
        if 尾注:
            原列 = len(头) + len(旧值) + len(尾注) - len(尾注.lstrip())
            新行 += " " * max(1, 原列 - len(新行)) + 尾注.lstrip()
        行们[字["行号"]] = 新行
        改动过.append((键路, 新文.strip("'")))
    if not 改动过:
        return 0, 跳过
    新文全 = "\n".join(行们) + ("\n" if 原.endswith("\n") else "")
    if 新文全 == 原:
        return 0, 跳过

    def 还原(因为):
        with open(路径, "w", encoding="utf-8") as f:
            f.write(原)
        raise RuntimeError("改完核对不上，已整份还原：%s" % 因为)

    _备一份(路径, 原)
    with open(路径, "w", encoding="utf-8") as f:
        f.write(新文全)
    新字段 = {字["路径"]: 字 for 字 in 扫参数(路径)}
    for 键路, 想要 in 改动过:
        实 = 新字段.get(键路)
        if 实 is None:
            还原("%s 改完就找不到了" % 键路)
        if str(实["值"]).strip() != str(想要).strip():
            还原("%s 想要 %r，落盘成了 %r" % (键路, str(想要)[:40], str(实["值"])[:40]))
    return len(改动过), 跳过


def 存端点表(路, 主号="", 端点们=None):
    """公开入口：全程持 _改档锁（跟 改参数/写原文 一把锁）。"""
    with _改档锁:
        return _存端点表(路, 主号, 端点们)


_端点键行 = re.compile(r"^(\s*(?:-\s+)?)(uin|平台|url|token)\s*:")


def _单引号(值):
    """yaml 单引号风格：值里的 ' 写成 ''。token 一直这么做，url/平台 以前漏了。"""
    return "'" + str(值).replace("'", "''") + "'"


def _条值(行们):
    """一条端点的原始行 → {键: 值}（去引号去行尾注释），用来比对这条动没动。"""
    出 = {}
    for 行 in 行们 or []:
        m = _端点键行.match(行)
        if m:
            出[m.group(2)] = _去注释(行.partition(":")[2])[0].strip().strip("'\"")
    return 出


def _拆端点组(行们, 起, 尾):
    """端点段按条拆开：{uin: {"头": 条前注释, "行": 这条的原始行}}。

    条与条之间的注释/空行算**下一条**的头（「# 小号」写在谁上面就是谁的）；
    `端点:` 正下方、第一条之前的注释算块头，跟条无关。
    """
    组 = {}
    块头 = []
    当前 = None
    for 行 in 行们[起 + 1:尾]:
        m = _端点键行.match(行)
        if m and m.group(2) == "uin" and "-" in m.group(1):
            头 = []
            if 当前 is not None:
                while 当前["行"] and (not 当前["行"][-1].strip()
                                      or 当前["行"][-1].lstrip().startswith("#")):
                    头.insert(0, 当前["行"].pop())
            uin = _去注释(行.partition(":")[2])[0].strip().strip("'\"")
            当前 = {"头": 头, "行": [行]}
            组[uin] = 当前
        elif 当前 is not None:
            当前["行"].append(行)
        else:
            块头.append(行)
    return 组, 块头


def _写端点条(旧, 条):
    """一条端点的行。有旧段就以旧段为模板：键行只换值、行尾注释照搬，
    注释/空行一个字节不动；整条没变就整段原样搬（页面上只是存一下，
    不该动文件一个字节）。没有旧段才整条新写。"""
    新值 = (条["uin"], 条["url"], 条["token"], 条.get("平台") or "")
    if 旧 and 旧.get("行") and _条值(旧["行"]):
        旧值 = _条值(旧["行"])
        if (旧值.get("uin"), 旧值.get("url"), 旧值.get("token"),
                旧值.get("平台") or "") == 新值:
            return list(旧.get("头") or []) + list(旧["行"])
    键值 = {"uin": 条["uin"], "平台": 条.get("平台") or "",
            "url": 条["url"], "token": 条["token"]}
    出 = list((旧 or {}).get("头") or [])
    见 = set()
    for 行 in ((旧 or {}).get("行") or []):
        m = _端点键行.match(行)
        if not m:
            出.append(行)                                  # 注释/空行照搬
            continue
        前缀, 键 = m.group(1), m.group(2)
        _旧值, 尾注 = _去注释(行.partition(":")[2])
        if 键 == "平台" and not 键值["平台"]:
            continue                                       # 没平台就不占这一行
        见.add(键)
        出.append("%s%s: %s%s" % (前缀, 键, _单引号(键值[键]), 尾注))
    for 键 in ("uin", "平台", "url", "token"):
        if 键 in 见 or (键 == "平台" and not 键值["平台"]):
            continue
        出.append("%s%s: %s" % ("  - " if 键 == "uin" else "    ",
                               键, _单引号(键值[键])))
    return 出


def _存端点表(路, 主号="", 端点们=None):
    """只重写 `端点:` 那一段（和 `主号` 一行），别的行、注释、顺序一个字节不动。

    段内也一样：条与条之间的注释跟着条走，条内注释/行尾注释照搬，键行只换值；
    整条没动过就整段原样搬 —— 页面上只是存一下，文件不该变。
    值全部走 yaml 单引号转义（url/平台 以前漏了，token 一直有）。

    `主号` 现在是**可选**的：页面上不再让人挑（账号一律平等）。传空就沿用文件里
    原来那个（还在表里的话），不在就取第一个 —— 见 端点主号()。

    为什么单开一个函数、不走 改参数()：端点表是**结构化的列表**（一个号一段），
    逐行换标量值那一套表达不了「加一个号 / 删一个号 / 换主号」。
    但规矩一样：先校验、先备份、写完重新解析核对，对不上整份还原 ——
    端点写错的后果是她一句话都发不出去，不能「先写进去再说」。
    """
    if not 路 or not os.path.isfile(路):
        raise ValueError("没有这份网络配置：%s" % (路 or "?"))
    with open(路, encoding="utf-8") as f:
        原 = f.read()
    行们 = 原.splitlines()
    旧表 = {}
    旧台 = {}
    旧值 = 读状态(路)
    for 条 in (旧值.get("端点") or []) if isinstance(旧值.get("端点"), list) else []:
        if isinstance(条, dict) and str(条.get("uin") or "").strip():
            旧表[str(条["uin"]).strip()] = str(条.get("token") or "").strip()
            旧台[str(条["uin"]).strip()] = str(条.get("平台") or "").strip()
    新表 = []
    for 条 in (端点们 or []):
        if not isinstance(条, dict):
            continue
        uin = str(条.get("uin") or "").strip()
        url = str(条.get("url") or "").strip()
        tok = str(条.get("token") or "").strip()
        # 平台：整条**没带这个键**就是「没说」，沿用文件里原来那个（老脚本 / 旧版页面
        # 发上来的就是这样）；明确带了空串才是「我就是要改成未指定」。
        # 2026-11-26 出过一次：接口出参漏了平台，页面草稿里全是空，一按保存就把
        # yaml 里的平台名抹平 —— 平台一走空，她的记忆和语气就串到另一家平台上。
        if "平台" in 条:
            台 = str(条.get("平台") or "").strip()
        else:
            台 = 旧台.get(uin, "")
        if not uin and not url and not tok:
            continue                                     # 空行，跳过
        if not (uin.isdigit() and len(uin) >= 5):
            raise ValueError("uin 得是号（5 位以上数字，QQ 号或 B 站 uid 都行）：%r" % uin)
        if not re.match(r"^https?://", url):
            raise ValueError("%s 的地址得是 http:// 或 https:// 开头" % uin)
        if any(x["uin"] == uin for x in 新表):
            raise ValueError("uin %s 写了两次" % uin)
        if not tok:
            tok = 旧表.get(uin, "")                      # 框留空＝不改，沿用原来那把
        新表.append({"uin": uin, "url": url, "token": tok, "平台": 台})
    if not 新表:
        raise ValueError("一个端点都没有：至少留一个号，不然她不知道往哪发话")
    # 默认出面号：没指定就沿用文件里记的（还在表里才算），再不行取第一个。
    # 这只是「没人点名时用谁」的默认值，已经不是要人维护的设置了。
    号们 = [x["uin"] for x in 新表]
    主号 = str(主号 or "").strip()
    if 主号 not in 号们:
        旧主 = str((旧值 or {}).get("主号") or "").strip()
        主号 = 旧主 if 旧主 in 号们 else 号们[0]

    # 找 `端点:` 那一段的起止（缩进 0 的键就是段尾，跟 扫参数 一个规矩）
    起 = 尾 = -1
    for i, 行 in enumerate(行们):
        if re.match(r"^端点\s*:", 行):
            起 = i
            尾 = i + 1
            while 尾 < len(行们):
                行2 = 行们[尾]
                if 行2.strip() and (len(行2) - len(行2.lstrip(" \t"))) == 0:
                    break
                尾 += 1
            break
    # 旧段按条拆开当模板：条内注释/行尾注释照搬，只换值（见 _写端点条）
    旧组, 块头 = _拆端点组(行们, 起, 尾) if 起 >= 0 else ({}, [])
    块 = ["端点:"] + list(块头)
    for 条 in 新表:
        块.extend(_写端点条(旧组.get(条["uin"]), 条))
    结果 = 行们[:起] + 块 + 行们[尾:] if 起 >= 0 else (行们 + [""] + 块)

    # 主号：有就换值（保留行尾注释），没有就摆在 `端点:` 上面
    有主号 = False
    for i, 行 in enumerate(结果):
        m = re.match(r"^(主号\s*:\s*)(\S+)(.*)$", 行)
        if m:
            结果[i] = m.group(1) + "'%s'" % 主号 + m.group(3)
            有主号 = True
            break
    if not 有主号:
        for i, 行 in enumerate(结果):
            if re.match(r"^端点\s*:", 行):
                结果.insert(i, "主号: '%s'" % 主号)
                break

    新文 = "\n".join(结果).rstrip() + "\n"
    _备一份(路, 原)
    tmp = 路 + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(新文)
    os.replace(tmp, 路)
    _状态缓存.pop(路, None)

    # 核对：重新读一遍，跟交出去的东西逐条比
    核 = 读状态(路)
    核表 = 核.get("端点") if isinstance(核.get("端点"), list) else []
    错 = ""
    if len(核表) != len(新表):
        错 = "端点条数对不上（写了 %d，读到 %d）" % (len(新表), len(核表))
    else:
        for 要, 得 in zip(新表, 核表):
            if str((得 or {}).get("uin") or "") != 要["uin"] \
                    or str((得 or {}).get("url") or "") != 要["url"] \
                    or str((得 or {}).get("平台") or "") != 要["平台"]:
                错 = "端点 %s 读回来不一样" % 要["uin"]
                break
        if not 错 and str(核.get("主号") or "") != 主号:
            错 = "主号读回来是 %r" % (核.get("主号"),)
    if 错:
        with open(路, "w", encoding="utf-8") as f:
            f.write(原)                                  # 整份还原，宁可不改
        _状态缓存.pop(路, None)
        raise ValueError("%s —— 已整份还原，一个字节都没动" % 错)
    return "端点 %d 个（改前已备份到 备份/参数-*）" % len(新表)


def _备一份(路径, 原):
    """改之前把原件塞进 备份/参数-<时间>/：人一条条挑的文件，改坏了得找得回来。"""
    备用 = os.path.join(备份根, "参数-%s" % time.strftime("%Y%m%d-%H%M%S"))
    try:
        os.makedirs(备用, exist_ok=True)
        with open(os.path.join(备用, os.path.basename(路径)), "w", encoding="utf-8") as f:
            f.write(原)
    except OSError:
        pass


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
    # 换装皮肤.yaml 不在这里（2026-12-03 用户：换装是插件）—— 归「插件扩展」页，
    # 跟其它插件配置放一起，别混进「机器参数」。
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
    if 看:
        for 名 in ("记忆学习", "网络梗库", "动作路线", "生活现场", "情绪引擎", "定时维护", "好友关系"):
            路 = _人格目录(看, "配置", "人工维护", 名 + ".yaml")
            if os.path.isfile(路):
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
    for 段 in 扩展清单.表():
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
    # 「一个插件一个文件」（2026-12-03）：各插件的参数/规矩在自己的 yaml（网络梗库.yaml…）；
    # 换装皮肤.yaml 是换装插件自己的配置（配色/服饰）；平台配置.yaml 是出话规矩。
    # 全读进 细则，靠各项的 键/收 挂到对应插件层。
    if 看:
        插件文件们 = [_人格目录(看, "配置", "人工维护", 名 + ".yaml")
                     for 名 in ("记忆学习", "网络梗库", "动作路线", "生活现场", "情绪引擎", "定时维护", "好友关系")]
    else:
        插件文件们 = []
    for 文件 in [路, _人格目录(看, "配置", "人工维护", "平台配置.yaml") if 看 else "",
                 _人格目录(看, "配置", "人工维护", "换装皮肤.yaml") if 看 else ""] + 插件文件们:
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
    # 换装皮肤.yaml 归「换装皮肤」插件自己的配置（细则 已读、靠 换装皮肤 项的收 挂进它）。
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
    候选 = [_扩展文件(看)]
    if 看:
        候选 += [_人格目录(看, "配置", "人工维护", 名 + ".yaml")
                 for 名 in ("记忆学习", "网络梗库", "动作路线", "生活现场", "情绪引擎",
                            "定时维护", "好友关系")]
    for 路 in 候选:
        if not (路 and os.path.isfile(路)):
            continue
        路们 = {字.get("路径"): 字.get("类型") for 字 in 扫参数(路)}
        目标 = 键 + ".enable"
        if 路们.get(目标) != "开关":
            # 顶层布尔那种写法（生活现场.voice.enable 这种）
            目标 = 键 if 路们.get(键) == "开关" else None
        if 目标:
            改参数(路, {目标: "true" if 开 else "false"})
            return 扩展页(看)
    raise ValueError("配置里没有能拨的 %s.enable，没法拨" % 键)


# ---------------------------------------------------------------- 插件管理
def _插件根():
    """插件统一目录：机器/核心/插件/。所有插件（她出厂的 + 你导入的）都在这儿，一视同仁。"""
    return os.path.join(机器根, "源码", "核心", "插件")


def _扫插件目录(根, 来源):
    """扫一个插件根目录，返回 [{名,文件,来源,路径,大小,时间}]。不解析内容。"""
    出 = []
    if not 根 or not os.path.isdir(根):
        return 出
    for 条目 in sorted(os.listdir(根)):
        if 条目.startswith(("_", ".")):
            continue
        全 = os.path.join(根, 条目)
        收 = []
        if os.path.isfile(全) and 条目.endswith(".py"):
            收.append((条目, 全))
        elif os.path.isdir(全):
            for 子 in sorted(os.listdir(全)):
                子路 = os.path.join(全, 子)
                if 子.startswith(("_", ".")) or not 子.endswith(".py"):
                    continue
                if os.path.isfile(子路):
                    收.append((条目 + "/" + 子, 子路))
        for 显示, 路 in 收:
            try:
                st = os.stat(路)
                出.append({
                    "名": 显示[:-3] if 显示.endswith(".py") else 显示,
                    "文件": 显示, "来源": 来源, "路径": 路,
                    "大小": st.st_size, "时间": int(st.st_mtime),
                })
            except Exception:              # noqa: BLE001
                pass
    return 出


def 插件们():
    """插件列表：都在 核心/插件/ 里，一视同仁（都能改/删/重载/停用）。"""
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
        raise ValueError("只能删 核心/插件/ 里的插件")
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
    # 插件状态表里的老键也清掉（不然换回来的时候状态还是旧那份）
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
    """行尾的〔人格｜平台〕→ (人格, 平台)；没有就 ("", "")。

    2026-11-23 之前的行没有这段，只能按内容猜（含 B 站标记的算哔哩哔哩，其余算 QQ）。
    """
    m = re.search(r"〔([^〕]{0,40})〕\s*$", 行)
    if not m:
        return "", ""
    段 = m.group(1).split("｜")
    人 = 段[0].strip()
    平 = 段[1].strip() if len(段) > 1 else ""
    return 人, 平


def _猜平台(行, 号表):
    """没有标记的老行：先看行里有没有那家的标记字，再看是哪家的号，其余按 QQ 算。"""
    if "哔哩哔哩" in 行 or "[B站]" in 行 or " B站" in 行:
        return "哔哩哔哩"
    if "[抖音]" in 行 or "抖音" in 行:
        return "抖音"
    for 号, 平 in 号表.items():
        if 平 in ("哔哩哔哩", "抖音") and 号 and 号 in 行:
            return 平
    return "QQ"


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
    改之前的老行没有标记，按内容猜平台、人格算「未标」，照旧显示不丢。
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
                人, 平 = _尾标(行)
                标.append((人, 平 or _猜平台(行, 号表)))
            else:
                标.append(("", ""))
    总 = len(行们)
    未标 = sum(1 for 人, _平 in 标 if not 人) if 源 == "运行日志" else 0
    # 人格：有标记的就按标记；没标记（改动前的老行）一律留下，不能因为分了维就把历史吃掉
    留 = [(行, 标[i][1]) for i, 行 in enumerate(行们)
         if (not 标[i][0]) or (not 人格名) or 标[i][0] == 人格名]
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
    if not 出["ok"]:
        一 = _bus串(_跑(["busctl", "--user", "get-property", _外观服务, _外观对象,
                        _外观服务, "QtActiveColor"]))
        if 一.startswith("#"):
            出.update({"ok": True, "源": "桌面外观服务 QtActiveColor",
                       "种子": 一, "种子浅": 一, "种子深": 一})
    _取色["时候"] = 现在
    _取色["值"] = 出
    return 出


def 构建号():
    """页面每隔几秒问一次：这个数变了就整页刷（改了文件不用手动 F5）。"""
    # 优先 Flutter 构建产物的 index.html
    flutter入口 = os.path.join(本层, "客户端", "build", "web", "index.html")
    try:
        return int(os.stat(flutter入口).st_mtime)
    except OSError:
        pass
    try:
        return int(os.stat(os.path.join(本层, "index.html")).st_mtime)
    except OSError:
        return 0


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
    # 优先 Flutter 构建产物（客户端/build/web/index.html）
    flutter入口 = os.path.join(本层, "客户端", "build", "web", "index.html")
    try:
        with open(flutter入口, encoding="utf-8") as f:
            return f.read()
    except OSError:
        pass
    # 兜底：老 HTML
    try:
        with open(os.path.join(本层, "index.html"), encoding="utf-8") as f:
            return (f.read()
                    .replace("__构建__", str(构建号()))
                    .replace("__CSRF__", 发csrf()))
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
                    "<code>机器/控制台/控制台配置.yaml</code> 的「访问令牌」那一行。</p>"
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
            flutter根 = os.path.join(本层, "客户端", "build", "web")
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
            if 路.startswith("/assets/"):
                表 = {"material.js": ("text/javascript; charset=utf-8", "material.js"),
                      "material-symbols-rounded.woff2": ("font/woff2",
                                                         "material-symbols-rounded.woff2"),
                      # 控制台自己的标识（抽屉头那颗 psychology 的同一张图）：
                      # 浏览器标签和项目目录里的快捷方式共用它。
                      "logo.svg": ("image/svg+xml", "logo.svg")}
                名 = 路[len("/assets/"):]
                if 名 not in 表:
                    return self.send_error(404)
                类型, 文件名 = 表[名]
                try:
                    with open(os.path.join(本层, "资源库", 文件名), "rb") as f:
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
                                                   参.get("址") or ""), "拉不到模型表")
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
                # 连接状态：三个协议端的连接看护写 数据/连接状态.json，这里读出来给控制台
                try:
                    _状态路径 = os.path.join(Bot根, "数据", "连接状态.json")
                    _状态 = {}
                    if os.path.isfile(_状态路径):
                        with open(_状态路径, encoding="utf-8") as f:
                            _状态 = json.load(f)
                    return self._回(json.dumps({"ok": True, "连接": _状态}, ensure_ascii=False))
                except Exception as e:  # noqa: BLE001
                    return self._回(json.dumps({"ok": False, "message": str(e)}, ensure_ascii=False))
            if 路 == "/api/plugin-ui":
                # 获取插件的 UI Schema（插件自己定义 UI，框架只负责加载和显示）
                插件名 = self._参().get("插件", "")
                try:
                    from 核心.框架.能力 import 取能力
                    ui_schema = 取能力(f"{插件名}.ui_schema") or {}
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
                    名 = str(体.get("名") or 体.get("人格") or "").strip()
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
                名 = str(体.get("名") or 体.get("人格") or "").strip()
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
                                  体.get("模型") or "", 体.get("密钥") or "")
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
                    文 = 存端点表(路2, 体.get("主号") or "", 端点)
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
                    个们 = 运行中的人格() or [选人格(体.get("人格") or "", 人格们())]
                    回们 = []
                    热 = 0
                    错 = ""
                    for 人 in 个们:
                        try:
                            回 = _机器人内部(人, {"动作": 动作, "名": 名})
                            if 回.get("ok"):
                                热 += 1
                            else:
                                错 = str(回.get("输出") or 回.get("message") or "")
                            回们.append("%s：%s" % (
                                人, 回.get("输出") or 回.get("message") or "?"))
                        except Exception as e:      # noqa: BLE001
                            回们.append("%s：机器人没应（%s）" % (人, e))
                    if 热:
                        出 = {"ok": True, "输出": "；".join(回们)}
                    elif 错:
                        出 = {"ok": False, "message": "；".join(回们)}
                    else:
                        # 机器人没在跑：只存盘，下次启动生效
                        import json as _j
                        状态路 = os.path.join(配置根, "插件状态.json")
                        try:
                            with open(状态路, encoding="utf-8") as f:
                                状态 = _j.load(f) or {}
                        except Exception:           # noqa: BLE001
                            状态 = {}
                        状态[名] = 开
                        with open(状态路, "w", encoding="utf-8") as f:
                            _j.dump(状态, f, ensure_ascii=False, indent=2)
                        出 = {"ok": True,
                              "输出": "%s 已设为 %s（机器人没在跑，下次启动生效）"
                                      % (名, 动作)}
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
                                  体.get("文本") or "", 体.get("人格") or "")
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
                    # 一个人格一个进程：重启的是「她」那个 unit，不是写死的主单元
                    单元名 = 机器人单元(选人格(体.get("人格") or "", 人格们()))
                    完 = subprocess.run(["systemctl", "--user", "restart", 单元名],
                                        capture_output=True, text=True, timeout=60)
                    坏 = (完.returncode != 0)
                    文 = ("重启已发出（%s）" % 单元名) if not 坏 else ("重启失败：%s" % ((完.stderr or "").strip()[:160]))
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
    
    # 加载所有插件到能力注册表
    try:
        from 核心.框架 import 加载插件
        加载插件.加载所有插件()
        print("[控制台] 插件加载完成", flush=True)
    except Exception as e:
        print(f"[控制台] 插件加载失败: {e}", flush=True)
    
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
    # 加载所有插件，确保能力注册表被填充
    try:
        from 核心.框架 import 加载插件
        加载插件.加载所有插件()
    except Exception as e:
        print(f"⚠ 加载插件时出错: {e}")
    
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
