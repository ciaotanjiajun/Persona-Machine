"""夜间维护：她睡着的时候，家里该收拾的都收拾一遍。

日程里本来就有"睡着"的段落（`sleep: true`，每晚 3~14 小时），
这段时间她本来就不说话、不接活，正好拿来干那些"费力又不该打扰人"的活儿：

  · 梗库要不要换新的（默认 7 天一次，十几兆，白天拉会卡）
  · 给今天排一天的事（醒来就有日子可过，不用等第一条消息才临时生成）
  · 重新看她心里该挂着什么事（醒来就有"目的"）
  · 词库换完顺手复核私梗（梗百科.update_db 里自己会做）

规矩：
  · 只在她**睡着**的时候干（`情绪引擎.situation()` 的 phase == "sleep"）；
  · 每夜只干一遍，干完记在 维护状态.yaml；
  · 全程安静：成功不报，出问题才写日志（真的出事才私聊主人）；
  · 醒了不补做，等下一个夜里。
"""

import datetime
import glob
import json
import os
import shutil
import subprocess
import sys
import threading
import time

from 核心.框架.运行状态 import 机器根, 仓库根, _data_path, cfg_get, log, yaml_dump, yaml_load

STATE_PATH = _data_path("维护状态.yaml")


def _load():
    doc = yaml_load(STATE_PATH, {}) or {}
    return doc if isinstance(doc, dict) else {}


def _save(doc):
    try:
        yaml_dump(STATE_PATH, doc)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 写状态失败: %s" % e)


def sleeping():
    """她现在睡着没有——状态判断只有一处：核心/此刻.py。"""
    try:
        from 核心.插件.生活现场.生活现场 import is_sleep
        return is_sleep()
    except Exception as e:                             # noqa: BLE001
        log("[维护] 判断睡没睡失败: %s" % e)
        return False


def _night_key():
    """这一夜算哪一夜——按**她正在睡的这一段**算，不按钟点算。

    她的作息是"22:30 睡到 24:00，接着 00:00 睡到 07:10"，跨了零点还是同一夜。
    以前按"凌晨 4 点前算前一天"，于是 00:10 干一遍、04:10 又干一遍（备份、梗库、
    向量全来两次）。现在认睡段：当前睡段是从 00:00 开始的，就认作接了昨晚上那一段。
    """
    try:
        from 核心.插件.生活现场.生活现场 import current_activity
        act = current_activity() or {}
        if act.get("sleep"):
            start = str(act.get("start") or "")
            if start in ("00:00", "0:00"):
                return time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
            return time.strftime("%Y-%m-%d") + " " + start
    except Exception as e:                             # noqa: BLE001
        log("[维护] 取睡段失败，退回按日算: %s" % e)
    return time.strftime("%Y-%m-%d")


def run_once(force=False):
    """把这一夜的维护做掉。返回做过哪些事（给日志/测试看）。"""
    if not force and not sleeping():
        return []
    st = _load()
    night = _night_key()
    if not force and str(st.get("最后维护") or "") == night:
        return []
    done = []
    # 0) 表情图题材：老图没标签，夜里补几张（白天不占资源）
    try:
        from 核心.框架.表情包库 import label_recent
        _n = label_recent(6)
        if _n:
            done.append("表情标签：补了 %d 张" % _n)
    except Exception as e:                            # noqa: BLE001
        _log("表情标签失败: %s" % e)
    # 1) 梗库：**每夜都看一眼有没有新版**，变了才下（不再按天数算）
    try:
        from 核心.插件.网络梗库.网络梗库 import update_db, db_meta, remote_version, available
        tag = remote_version() if available() else ""
        if not available() or (tag and tag != str(st.get("梗库标记") or "")):
            ok, msg = update_db()
            done.append("梗库：" + ("换好了（%s 条）" % db_meta().get("count") if ok else msg))
            if ok:
                st["梗库标记"] = tag or ""
                st["梗库时间"] = time.time()
                st["梗库失败次数"] = 0
            else:
                st["梗库失败次数"] = int(st.get("梗库失败次数") or 0) + 1
                if int(st["梗库失败次数"]) >= 3:
                    _tell_owner("📚 连着几夜没换上新梗库：%s" % msg)
                    st["梗库失败次数"] = 0
        else:
            done.append("梗库：还是最新的%s" % ("（没拿到远端标记）" if not tag else ""))
    except Exception as e:                             # noqa: BLE001
        log("[维护] 梗库更新出错: %s" % e)
        done.append("梗库：出错（%s）" % e)
    # 2) 今天的事先排好（醒来就有日子过）
    try:
        from 核心.插件.生活现场.生活现场 import life_seed as _seed, today_events
        if not today_events():
            evs = _seed()
            done.append("生活：排了 %d 件" % len(evs or []))
    except Exception as e:                             # noqa: BLE001
        log("[维护] 今天的小事预排失败: %s" % e)
    # 3) 记忆维护：账本对账 + 每晚三行（原来定点 00:20 跑，现在跟着睡眠走）
    try:
        from 核心.插件.定时维护.定时任务 import do_memory_nightly
        got = do_memory_nightly()
        if got:
            done.append("记忆：" + got)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 记忆维护失败: %s" % e)
        done.append("记忆：出错（%s）" % e)
    # 4) 备份：只在她睡着的时候备（白天备会把磁盘和 IO 全占了）
    try:
        path, missing = create_backup()
        if path:
            done.append("备份：%s（%s）" % (os.path.basename(path), backup_size(path)))
            if missing:
                log("[维护] 备份缺这些：%s" % "、".join(missing))
        else:
            done.append("备份：没成")
    except Exception as e:                             # noqa: BLE001
        log("[维护] 备份失败: %s" % e)
        done.append("备份：出错（%s）" % e)
    # 5) 顺手清一下收到的图（临时目录里一天前的）
    try:
        from 通道.消息通道 import _sweep_incoming
        _sweep_incoming()
    except Exception as e:                             # noqa: BLE001
        log("[维护] 临时目录清理失败: %s" % e)
    # 5.5) 日志：和 S0 一样，留最近「一级天数」（默认 20 天），更早的清掉
    try:
        from 核心.框架.运行状态 import 日志清理
        gone = 日志清理()
        if gone:
            done.append("日志：" + gone)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 日志清理失败: %s" % e)
        done.append("日志：出错（%s）" % e)
    # 5.6) 聊天档案：按「聊天保留天数」清理（抄 NRM 的 MESSAGE_RETAIN_DAYS）
    try:
        from 核心.框架.聊天档案 import auto_purge
        n = auto_purge()
        if n:
            done.append("聊天档案：清掉 %d 条旧的" % n)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 聊天档案清理失败: %s" % e)
        done.append("聊天档案：出错（%s）" % e)
    # 6) 记忆向量：趁夜里把还没算过的条目先算好，聊天时不用现算（现算要几秒）
    try:
        from 核心.插件.记忆学习.记忆学习 import _embed
        from 核心.插件.记忆学习.记忆学习 import MEMORY
        texts = []
        for _uid, items in list(MEMORY.items()):
            for it in (items or []):
                t = str((it or {}).get("text") or "").strip()
                if t:
                    texts.append(t)
        got = 0
        for i in range(0, len(texts), 32):
            got += sum(1 for v in _embed(texts[i:i + 32]) if v)
        if texts:
            done.append("向量：%d/%d 条算好了" % (got, len(texts)))
    except Exception as e:                             # noqa: BLE001
        log("[维护] 预建向量失败: %s" % e)
    # 7) 目的：夜里重新看一眼，醒来能带着事开口
    try:
        from 核心.插件.生活现场.生活现场 import goal_refresh as _refresh
        n = _refresh(force=True)
        done.append("目的：新挂 %d 件" % n)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 目的提炼失败: %s" % e)
    # 协议端的事一概不在这里：QQ 升到哪个版本、锚点还找不找得到、要不要重编原生层，
    # 那是「连接」那一侧自己的活（连接/QQ/宿主层/巡检.py），机器人不该知道。
    # 她这一侧只认一个 onebot_url，端点不答话就看门狗喊人。

    st["最后维护"] = night
    st["上次维护时间"] = time.time()
    _save(st)
    if done:
        log("[维护] 这一夜收拾完了（%s）：%s" % (night, "；".join(done)))
    return done


def _tell_owner(text):
    try:
        from 核心.框架.配置加载 import 主人号
        from 通道.消息通道 import send_text, 平台 as 当前台
        # 按当前平台挑主人号：同一个人在 QQ/B站/抖音是不同号，发错平台就发给别人了
        号 = 主人号(当前台())
        if 号:
            send_text("private", 号, text)
    except Exception as e:                             # noqa: BLE001
        log("[维护] 通知主人失败: %s" % e)


def loop():
    """常驻：睡着的时候干活，隔一阵看一次。"""
    log("[维护] 夜间维护已启动：她睡着的时候换梗库、排今天的事、提炼目的")
    while True:
        try:
            time.sleep(float(cfg_get("基础.维护检查分钟")) * 60)
            run_once()
        except Exception as e:                         # noqa: BLE001
            log("[维护] 循环出错: %s" % e)
            time.sleep(300)


# ---------------------------------------------------------------- 备份
# 备份本来就只在睡觉时跑（见上面 run_once 的第 4 步），所以并进来，
# 不再单独一个"备份管理"模块来回 import。

BACKUP_ROOT = os.path.join(仓库根, "备份")
BACKUP_README = os.path.join(机器根, "部署手册.md")

def newest_backup_age():
    """最近一份备份是多少秒之前做的；一份都没有返回 None。

    启动时用它决定要不要补备份：一小时内备过就别再备，
    否则反复重启会把几天前的历史快照全挤出保留份数（真丢过东西才发现）。
    """
    if not os.path.isdir(BACKUP_ROOT):
        return None
    stamps = []
    for name in os.listdir(BACKUP_ROOT):
        path = os.path.join(BACKUP_ROOT, name)
        if not os.path.isdir(path):
            continue
        try:
            stamps.append(os.path.getmtime(path))
        except OSError:
            continue
    if not stamps:
        return None
    return max(0.0, time.time() - max(stamps))


INTERVAL = 12 * 3600      # 兜底节流（手动跑 backup_loop 时用）；自动备份由夜间维护调度
KEEP = int(cfg_get("框架.backup.keep") or 10)      # 保留几份：全项目只此一处（行为规则.yaml 的 backup）

# 代码项：机器/ 下的这几项才进快照。数据/ 日志/ 媒体/ 素材/ 控制台/ 各自有各自的副本，
# 系统/ 也不备 —— 那层是跟本机绑定的适配（D-Bus、截图、进程、MCP），换机器要按那台机器重写。
# 备份只带机器人本体（核心/ 通道/ 启动入口.py）。
_IGNORE_CODE = ["__pycache__/", "*.pyc", "*.pyo", "*.tmp", ".git/"]
_代码项 = ("核心", "通道", "启动入口.py")
_IGNORE_DATA = ["__pycache__/", "*.pyc", "*.pyo", "*.tmp", "*.log", "thumbs.db", ".DS_Store",
                # 这两份跟机器环境走，换机器要现场重建，备了反而会被照抄。
                # 不带前导斜杠：网络配置**按人格分**了（数据/<人格>/网络配置.yaml），
                # 锚在根上只排掉一份，别的她的端口/token 就跟着备份走了。
                "网络配置.yaml", "软件清单.yaml"]
_IGNORE_MEDIA = ["*.tmp", "thumbs.db", ".DS_Store", ".cache/"]


_LOCK = threading.Lock()


def _log(msg):
    print("[备份] %s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def _cfg(path, default):
    try:
        from 核心.框架.运行状态 import cfg_get
        val = cfg_get(path, default)
        return default if val is None else val
    except Exception:                             # noqa: BLE001
        return default


def _list_backups():
    if not os.path.isdir(BACKUP_ROOT):
        return []
    out = []
    for name in os.listdir(BACKUP_ROOT):
        path = os.path.join(BACKUP_ROOT, name)
        if os.path.isdir(path) and len(name) == 15 and name[8] == "_":
            out.append((name, path))
    out.sort()
    return out


def cleanup(keep=KEEP):
    """只保留最近 keep 份，返回删掉的目录名。"""
    removed = []
    items = _list_backups()
    for name, path in items[:-keep] if keep > 0 else items:
        try:
            shutil.rmtree(path, ignore_errors=True)
            removed.append(name)
        except Exception as e:                    # noqa: BLE001
            _log("清理失败 %s: %s" % (name, e))
    return removed


def _copy_tree(src, dst, prev=None, ignore=()):
    """复制目录到 dst；prev 是上一份快照的同名目录，内容没变就做硬链接（省空间）。

    rsync 不在的话退回普通复制——慢一点，但不会备份失败。
    """
    if not os.path.isdir(src):
        return False
    os.makedirs(dst, exist_ok=True)
    if shutil.which("rsync"):
        args = ["rsync", "-a", "--delete"]
        for pat in ignore:
            args += ["--exclude", pat]
        if prev and os.path.isdir(prev):
            args += ["--link-dest", os.path.abspath(prev)]
        args += [src.rstrip("/") + "/", dst.rstrip("/") + "/"]
        try:
            subprocess.run(args, check=True, capture_output=True, text=True, timeout=3600)
            return True
        except Exception as e:                    # noqa: BLE001
            _log("rsync 失败（%s），改用普通复制" % str(e))
    shutil.copytree(src, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(*[p.strip("*/") for p in ignore]))
    return True


def _copy_file(src, dst):
    if not os.path.isfile(src):
        return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return True


def create_backup():
    """立刻做一次完整备份，返回 (备份目录, 缺失清单)；失败返回 (None, 缺失清单)。"""
    with _LOCK:
        if not os.path.isdir(os.path.join(机器根, "核心")):
            _log("找不到 机器/核心/，跳过")
            return None, []
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = os.path.join(BACKUP_ROOT, stamp)
        prev = _list_backups()[-1][1] if _list_backups() else None
        include_media = bool(_cfg("backup.include_media", True))
        keep = KEEP
        missing = []
        try:
            os.makedirs(dest, exist_ok=True)
            # 1. 代码：机器/ 下 核心/ 通道/ 启动入口.py（快照里仍叫 源码副本，老备份不断档）
            for _项 in _代码项:
                源 = os.path.join(机器根, _项)
                落 = os.path.join(dest, "源码副本", _项)
                if os.path.isfile(源):
                    _copy_file(源, 落)
                else:
                    _copy_tree(源, 落,
                               prev=os.path.join(prev, "源码副本", _项) if prev else None,
                               ignore=_IGNORE_CODE)
            # 2. 账号数据（顺手把跟机器环境走的 network / installed_apps 剔掉）
            _copy_tree(os.path.join(机器根, "数据"), os.path.join(dest, "数据副本"),
                       prev=os.path.join(prev, "数据副本") if prev else None,
                       ignore=_IGNORE_DATA)
            for rel in ("网络配置.yaml", "软件清单.yaml"):
                for 落 in (os.path.join(dest, "数据副本", rel),
                           *glob.glob(os.path.join(dest, "数据副本", "*", rel))):
                    if os.path.exists(落):
                        os.remove(落)
            # 3. 媒体（硬链接去重）
            if include_media:
                _copy_tree(os.path.join(机器根, "媒体"), os.path.join(dest, "媒体副本"),
                           prev=os.path.join(prev, "媒体副本") if prev else None,
                           ignore=_IGNORE_MEDIA)
            # 部署手册：机器/ 那一份，原样带进快照
            _copy_file(BACKUP_README, os.path.join(dest, "部署手册.md"))
        except Exception as e:                    # noqa: BLE001
            _log("备份失败: %s" % e)
            shutil.rmtree(dest, ignore_errors=True)
            return None, missing
        removed = cleanup(keep)
        _log("完成 → %s（清理 %d 份旧备份）" % (dest, len(removed)))
        if missing:
            _log("这些没找到、没备进这一份：%s" % "、".join(missing))
        return dest, missing


def backup_size(path):
    """这份快照实占多少（硬链接只算一次）。"""
    try:
        out = subprocess.run(["du", "-sh", path], capture_output=True, text=True, timeout=600).stdout
        return out.split()[0]
    except Exception:                             # noqa: BLE001
        return "?"




def _注册服务():
    try:
        from 核心.框架.服务 import 注册服务
        注册服务("夜间维护.loop", loop, 线程名="night-work")
    except Exception:            # noqa: BLE001
        pass


_注册服务()
