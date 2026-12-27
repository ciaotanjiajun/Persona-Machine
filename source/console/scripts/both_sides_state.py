#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""两端状态 —— 两个控制台之间**唯一**的一份「现在看的是谁」。

## 为什么需要这个文件

两个控制台是**两个不同的进程、两个不同的端口**：

    连接控制台   http://127.0.0.1:8000   （连接/面板/服务.py，管人格 → 平台 → 账号）
    机器人控制台 http://127.0.0.1:8100   （机器/控制台/服务.py，管她是谁、记得什么）

浏览器的 localStorage 和 BroadcastChannel 都是**按源（含端口）隔离**的，
所以「在 8000 上把人格切成 A」这件事，8100 那一页自己的 localStorage 永远看不见。
前端那一层（`统一.js` 的跨端段）能把同一个端口下的多个标签页同步好，
跨端口这一跳只能走服务器 —— 而服务器之间唯一安全的中介就是**一个文件**。

放在 `连接/共享/` 下：那里本来就是「两个控制台共用的一份」（`统一.js` 也在那儿）。

## 里面有什么

    {
      "版本": 1763987123456,     ← 单调递增，前端只认「比我手上的大」
      "时间戳": 1763987123456,
      "当前人格": "伊蕾娜",       ← 空串 = 还没人选过（各端按自己的默认来）
      "平台": "全部",             ← 人格内部二级筛选（目前只有日志页用，先一起存着）
      "来源": "连接控制台"        ← 谁改的，只为了在界面上说清楚
    }

**人格名字不在这份状态里定生死**：2026-11-24 摊平之后只有机器人控制台认人格
（清单来自 `机器/数据/` 目录），连接控制台不分人格、不读也不写 `当前人格` ——
它只跟着这份状态同步外观三项（动效 / 取色 / 种子）。

## 并发

两个服务都可能同时写。所以：
  1. 写之前抢一个 `两端状态.json.lock`（O_CREAT|O_EXCL，拿不到就等，超时就算了），
  2. 版本号取 `max(旧版本 + 1, 毫秒时间戳)` —— 两个进程的钟一样，撞号也撞不到同一个，
  3. 落盘用 临时文件 + os.replace，读的一方永远读到完整的 JSON（不会读到半份）。

## 怎么用

    import both_sides_state as 两端状态
    两端状态.读()                       -> dict
    两端状态.写({"当前人格": "伊蕾娜"}, "连接控制台")  -> dict（写完之后的样子）

只走标准库，不 import 连接侧任何模块 —— 机器人控制台也会 import 这个文件。
"""

import json
import os
import time

# 状态文件落在**系统状态目录**，不落在任何一个仓库里：
#   $XDG_STATE_HOME/persona/两端状态.json（默认 ~/.local/state/persona/）
# 两个控制台现在是两个**互相独立**的项目（两个端口、两套代码，谁也不 import 谁），
# 但浏览器按源隔离，想让两边「看的是同一个人格」只能靠一份两边都认得的约定路径。
# 这是运行时约定，不是代码依赖 —— 路径写错也不影响任何一边单独跑。
状态件 = os.path.join(
    os.environ.get("XDG_STATE_HOME")
    or os.path.join(os.path.expanduser("~"), ".local", "state"),
    "persona", "both_sides_state.json")

# 只认这几个键：别的字段不进文件（免得哪天有人往里塞凭据）。
# 「外观」三项（动效档 / 莫奈开关 / 莫奈自定义色）也放在这儿，理由是同一个：
# 两个控制台是两个端口，浏览器按源隔离，想让它们「看起来是一套东西」就只能落一次盘。
# 这三项都不敏感（一个档位名 + 一个布尔 + 一个 #RRGGBB），可以进。
键们 = ("当前人格", "平台", "动效档", "莫奈开", "莫奈色")

空态 = {"版本": 0, "时间戳": 0, "当前人格": "", "平台": "全部",
        "动效档": "", "莫奈开": "", "莫奈色": "", "来源": ""}

_缓存 = {"签": None, "值": None}      # (mtime_ns, size) → 读出来的 dict


def _签(路):
    try:
        信 = os.stat(路)
        return (信.st_mtime_ns, 信.st_size)
    except OSError:
        return None


def 读():
    """当前状态。文件还没生成过就给空态（前端见到空态＝还没人选过人格）。"""
    签 = _签(状态件)
    if 签 is not None and 签 == _缓存["签"] and _缓存["值"] is not None:
        return dict(_缓存["值"])
    出 = dict(空态)
    if 签 is not None:
        try:
            with open(状态件, "r", encoding="utf-8") as f:
                数 = json.load(f)
            if isinstance(数, dict):
                for 键 in ("版本", "时间戳"):
                    try:
                        出[键] = int(数.get(键) or 0)
                    except (TypeError, ValueError):
                        出[键] = 0
                for 键 in 键们 + ("来源",):
                    值 = 数.get(键)
                    出[键] = "" if 值 is None else str(值)
        except (OSError, ValueError):
            出 = dict(空态)        # 坏文件当没写过：宁可从默认开始，别让页面白屏
    _缓存["签"], _缓存["值"] = 签, dict(出)
    return 出


def _拿锁(等=0.5):
    """抢写锁。返回锁文件路径；抢不到返回空串（那就直接写，宁可漏一次也别卡住页面）。"""
    锁 = 状态件 + ".lock"
    截止 = time.time() + 等
    while True:
        try:
            句 = os.open(锁, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(句, str(os.getpid()).encode())
            finally:
                os.close(句)
            return 锁
        except FileExistsError:
            # 上一回写崩了留下的死锁：超过两秒就收掉
            if (time.time() - (os.stat(锁).st_mtime if os.path.exists(锁) else time.time())) > 2:
                try:
                    os.remove(锁)
                except OSError:
                    pass
                continue
            if time.time() >= 截止:
                return ""
            time.sleep(0.01)
        except OSError:
            return ""


def _原子写(数):
    os.makedirs(os.path.dirname(状态件), exist_ok=True)   # 状态目录第一次用还不存在
    临 = 状态件 + ".tmp%d" % os.getpid()
    with open(临, "w", encoding="utf-8") as f:
        json.dump(数, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
        os.replace(临, 状态件)


def 写(改动=None, 来源=""):
    """合并写一次：只认 键们 里的字段，版本一定涨。

    参数：
        改动    dict，要改的字段（没给的字段保持原值）
        来源    str，谁改的（"连接控制台" / "机器人控制台" / "命令行"）
    返回：写完之后整份状态
    """
    锁 = _拿锁()
    try:
        return _写进去(改动 or {}, 来源)
    finally:
        if 锁:
            try:
                os.remove(锁)
            except OSError:
                pass


def _写进去(改动, 来源):
    旧 = 读()
    新 = dict(旧)
    for 键 in 键们:
        if 键 in 改动 and 改动[键] is not None:
            新[键] = str(改动[键])
    新["来源"] = str(来源 or 改动.get("来源") or 旧.get("来源") or "")
    新["时间戳"] = int(time.time() * 1000)
    try:
        旧版本 = int(旧.get("版本") or 0)
    except (TypeError, ValueError):
        旧版本 = 0
    新["版本"] = max(旧版本 + 1, 新["时间戳"])
    _原子写(新)
    _缓存["签"], _缓存["值"] = _签(状态件), dict(新)
    return 新


def 版本():
    return int(读().get("版本") or 0)


def 同步包(自=None):
    """给 `/api/同步` 用的一包。

    `变` 是给前端的省事标记：客户端把手上那版（`自`）报上来，
    只有比它新才需要重画一遍 —— 每 1.5 秒重画一次界面比没有同步还糟。
    """
    现在 = 读()
    出 = dict(现在)
    try:
        客 = int(自 or 0)
    except (TypeError, ValueError):
        客 = 0
    出["ok"] = True
    出["变"] = int(现在.get("版本") or 0) > 客
    return 出


if __name__ == "__main__":       # 手工看一眼：python3 连接/共享/两端状态.py
    print(json.dumps(读(), ensure_ascii=False, indent=2))
