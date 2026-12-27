"""Deepin/UOS 桌面设置后端：gdbus / pactl / deepin-screen-recorder / 系统日历。

只放 Deepin/UOS 的具体命令与 D-Bus 服务名，供 系统.后端.linux 与 系统.桌面能力 调用；
其它平台不加载本模块，平台差异集中在 系统/后端/ 目录。
"""

import json
import os
import re
import shutil
import subprocess
import time

from system.env import 日志 as log
from system.backend.x11 import ENV

_T_CMD = 8        # 单条 gdbus/busctl/xdotool
_T_SHOT = 15      # 截图落盘


# ENV 在文件头建好（含 TESSDATA_PREFIX）；这里只补系统设置用的默认值。
# 以前这里是 ENV = dict(os.environ) 重新拷贝一份，把前面补的 TESSDATA_PREFIX
# 覆盖丢了——后面 env=ENV 的 tesseract 全退回 eng，中文 OCR 乱码。
# 系统接口的超时写死在模块里：这些跟这台机器的硬件/服务快慢绑定，
# 不是"可以随手调的业务参数"，不往 数据/参数配置.yaml 里搬。


# ---------------------------------------------------------------- 底层
def _gdbus(dest, path, method, *args, **kw):
    """调一次 gdbus（session 总线），返回 (ok, 输出文本)。"""
    cmd = ["gdbus", "call", "--session", "--dest", dest,
           "--object-path", path, "--method", method] + [str(a) for a in args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=kw.get("timeout", _T_CMD), env=ENV)
    except Exception as e:                        # noqa: BLE001
        return False, str(e)
    if r.returncode != 0:
        return False, (r.stderr or "").strip()
    return True, (r.stdout or "").strip()


def _get_prop(service, path, iface, name):
    ok, out = _gdbus(service, path, "org.freedesktop.DBus.Properties.Get",
                     iface, name)
    if not ok:
        return None
    # gdbus 的输出长这样：(<'x'>,) / (<1.0>,) / (<objectpath '/'>,) / (<@a{sd} {}>,)
    m = re.search(r"<\s*'(.*?)'\s*>", out, re.S)
    if m:
        return m.group(1)
    m = re.search(r"<\s*objectpath\s+'(.*?)'\s*>", out)
    if m:
        return m.group(1)
    m = re.search(r"<\s*(@?\w+\s*)?(\{[^}]*\}|[^>]+?)\s*>", out)
    return m.group(2).strip() if m else None


def _first(regex, text):
    m = re.search(regex, text or "")
    return m.group(1) if m else ""


# ---------------------------------------------------------------- 截图
def screenshot_dde(path=None):
    """全屏截图：走系统截图录屏工具（Wayland 也认）。没有它就明确报不可用。"""
    path = path or "/tmp/qq-screen-%d.png" % int(time.time() * 1000)
    if not _which("deepin-screen-recorder"):
        return "", "截图不可用：没装 deepin-screen-recorder"
    try:
        subprocess.run(["deepin-screen-recorder", "-f", "-s", path],
                       capture_output=True, timeout=_T_SHOT, env=ENV)
    except Exception as e:                        # noqa: BLE001
        return "", "截图失败：%s" % e
    for _ in range(20):                           # 它异步落盘，等文件出现
        if os.path.exists(path) and os.path.getsize(path) > 0:
            return path, None
        time.sleep(0.15)
    return "", "截图失败：系统截图工具没产出文件"


def _which(cmd):
    import shutil
    return shutil.which(cmd)


# ---------------------------------------------------------------- 外观
APPEARANCE = "org.deepin.dde.Appearance1"
APPEARANCE_PATH = "/org/deepin/dde/Appearance1"
THEME_KEYS = {
    "global": "GlobalTheme", "gtk": "GtkTheme", "icon": "IconTheme",
    "cursor": "CursorTheme", "font": "StandardFont", "font_size": "FontSize",
    "background": "Background", "active_color": "QtActiveColor",
}


def appearance():
    """当前外观：全局主题/GTK/图标/字体/字号/壁纸/活动色。"""
    out = {}
    for key, prop in THEME_KEYS.items():
        out[key] = _get_prop(APPEARANCE, APPEARANCE_PATH, APPEARANCE, prop)
    out["dark"] = bool(out.get("global") and "dark" in str(out["global"]).lower())
    return out, ""


def set_appearance(kind, value):
    """改外观。kind 用 Set 的类型名：globaltheme/gtk/icon/cursor/fontsize/background…"""
    ok, out = _gdbus(APPEARANCE, APPEARANCE_PATH,
                     "org.deepin.dde.Appearance1.Set", kind, value)
    if not ok:
        return "", "设置外观失败：%s" % out
    log("[桌面] 外观 %s → %s" % (kind, value))
    return "ok", ""


# ---------------------------------------------------------------- 音频
AUDIO = "org.deepin.dde.Audio1"
AUDIO_PATH = "/org/deepin/dde/Audio1"


def _sink_path():
    prop = _get_prop(AUDIO, AUDIO_PATH, AUDIO, "DefaultSink")
    if prop and prop not in ("/", ""):
        return prop
    try:                                          # DefaultSink 没设就挑第一个输出设备
        r = subprocess.run(["busctl", "--user", "tree", AUDIO],
                           capture_output=True, text=True, timeout=8, env=ENV)
        ids = re.findall(r"(Sink\d+)", r.stdout or "")
        if ids:
            return "/org/deepin/dde/Audio1/%s" % ids[0]
    except Exception:                             # noqa: BLE001
        pass
    return ""


def audio():
    """默认输出的音量与静音状态。

    这台机器的默认输出是 HDMI、没有真实声卡，daemon 的 Sink.SetVolume 会回
    "invalid card id"，所以以 pactl 为准；机器上没有 pactl 才回去问 DDE。
    """
    try:
        r = subprocess.run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
                           capture_output=True, text=True, timeout=8, env=ENV)
        m = re.search(r"(\d+)%", r.stdout or "")
        if r.returncode == 0 and m:
            vol = round(int(m.group(1)) / 100.0, 2)
            rm = subprocess.run(["pactl", "get-sink-mute", "@DEFAULT_SINK@"],
                                capture_output=True, text=True, timeout=8, env=ENV)
            return {"volume": vol,
                    "mute": "yes" in (rm.stdout or "").lower()}, ""
    except Exception:                             # noqa: BLE001
        pass
    path = _sink_path()
    if not path:
        return {}, "读不到音量：没有 pactl，也没有默认音频输出"
    vol = _get_prop(AUDIO, path, "org.deepin.dde.Audio1.Sink", "Volume")
    mute = _get_prop(AUDIO, path, "org.deepin.dde.Audio1.Sink", "Mute")
    try:
        volume = round(float(vol), 2)
    except Exception:                             # noqa: BLE001
        volume = None
    return {"volume": volume, "mute": str(mute).lower() == "true"}, ""


def set_volume(value):
    """0~1 或 0~100 的音量。"""
    v = float(value)
    if v > 1:
        v = v / 100.0
    v = max(0.0, min(1.0, v))
    try:
        r = subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@",
                            "%d%%" % round(v * 100)],
                           capture_output=True, text=True, timeout=10, env=ENV)
        if r.returncode == 0:
            return "%d%%" % round(v * 100), ""
    except Exception:                             # noqa: BLE001
        pass
    path = _sink_path()
    if path:
        ok, out = _gdbus(AUDIO, path, "org.deepin.dde.Audio1.Sink.SetVolume",
                         repr(v), "true")
        if ok:
            return "%d%%" % round(v * 100), ""
        return "", "调音量失败：%s" % out
    return "", "调音量失败：没有 pactl，也没有默认音频输出"


def set_mute(on=True):
    try:
        r = subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@",
                            "1" if on else "0"],
                           capture_output=True, text=True, timeout=10, env=ENV)
        if r.returncode == 0:
            return ("已静音" if on else "已取消静音"), ""
    except Exception:                             # noqa: BLE001
        pass
    path = _sink_path()
    if path:
        ok, out = _gdbus(AUDIO, path, "org.deepin.dde.Audio1.Sink.SetMute",
                         "true" if on else "false")
        if ok:
            return ("已静音" if on else "已取消静音"), ""
        return "", "静音失败：%s" % out
    return "", "静音失败：没有 pactl，也没有默认音频输出"


# ---------------------------------------------------------------- 亮度
DISPLAY = "org.deepin.dde.Display1"
DISPLAY_PATH = "/org/deepin/dde/Display1"


def brightness():
    """各显示器的亮度（0~1）。"""
    ok, out = _gdbus(DISPLAY, DISPLAY_PATH,
                     "org.deepin.dde.Display1.GetBrightness")
    if not ok:
        return {}, "读亮度失败：%s" % out
    pairs = re.findall(r"'([^']+)':\s*<?\s*([\d.]+)", out or "")
    return {name: round(float(v), 3) for name, v in pairs}, ""


def set_brightness(value, monitor=None):
    """0~1 的亮度；不指定显示器就改第一个。"""
    v = max(0.05, min(1.0, float(value) / (100.0 if float(value) > 1 else 1.0)))
    if not monitor:
        cur, _err = brightness()
        monitor = next(iter(cur), "")
    if not monitor:
        return "", "找不到显示器"
    ok, out = _gdbus(DISPLAY, DISPLAY_PATH,
                     "org.deepin.dde.Display1.SetAndSaveBrightness",
                     monitor, repr(v))
    if not ok:
        return "", "调亮度失败：%s" % out
    return "%d%%" % round(v * 100), ""


# ---------------------------------------------------------------- 通知
def notify(title, body="", timeout_ms=5000):
    """在桌面上弹一条系统通知（走 Notification daemon，不是自己造窗口）。"""
    t = str(title or "")
    b = str(body or "")
    ok, out = _gdbus("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                     "org.freedesktop.Notifications.Notify",
                     '"qqbot"', "0", '""', '"%s"' % t.replace('"', "'"),
                     '"%s"' % b.replace('"', "'"), "[]", "{}", str(int(timeout_ms)))
    if not ok:
        return "", "通知失败：%s" % out
    return "ok", ""


# ---------------------------------------------------------------- 剪贴板
# ---------------------------------------------------------------- 电源
POWER = "org.deepin.dde.Power1"


def power():
    """电池/供电状态（会话总线上的 Power1；台机上电池字典是空的）。"""
    path = "/org/deepin/dde/Power1"
    present = _get_prop(POWER, path, POWER, "BatteryIsPresent")
    percent = _get_prop(POWER, path, POWER, "BatteryPercentage") or ""
    on_battery = _get_prop(POWER, path, POWER, "OnBattery")
    has_batt = bool(present) and "{}" not in str(present) and str(present).lower() != "false"
    pct = None
    m = re.search(r":\s*([\d.]+)", str(percent))
    if m:
        pct = round(float(m.group(1)))
    return {"has_battery": has_batt, "percent": pct,
            "on_battery": str(on_battery).lower() == "true"}, ""


# ---------------------------------------------------------------- CPU / 内存
SYS_MON = "org.deepin.SystemMonitorDaemon"
SYS_MON_PATH = "/org/deepin/SystemMonitorDaemon"


def usage():
    """内存占用（系统监视器 daemon 的采样值）。

    CPU 那个 getCpuUsage 在这台机器上一律回 100（采样没初始化），属于"功能不全"，
    按原方案处理：不给假数字，也不拿 top/proc 冒充；需要看 CPU 就用 run_command。
    """
    time.sleep(0.5)                               # 等一个采样周期
    ok, mem = _gdbus(SYS_MON, SYS_MON_PATH,
                     "org.deepin.SystemMonitorDaemon.getMemoryUsage")
    if not ok:
        return {}, "读内存占用失败（系统监视器 daemon 没响应）"
    return {"memory": int(_first(r"[( ](\d+)", mem) or 0)}, ""


# ---------------------------------------------------------------- 日历
CALENDAR = "com.deepin.Calendar"
CALENDAR_PATH = "/com/deepin/Calendar"


def schedules(date=None):
    """某天的日程（默认今天）。返回 (列表, 错误)。"""
    d = date or time.strftime("%Y-%m-%d")
    ok, out = _gdbus(CALENDAR, CALENDAR_PATH,
                     "com.deepin.Calendar.QuerySchedules", '"%s"' % d, timeout=10)
    if not ok:
        return [], "读日程失败：%s" % out
    try:
        data = json.loads(_unwrap_string(out))
    except Exception:                             # noqa: BLE001
        return [], "日程返回看不懂：%s" % out
    items = data if isinstance(data, list) else (data.get("schedules") or [])
    out_list = []
    for it in items:
        if not isinstance(it, dict):
            continue
        out_list.append({
            "title": it.get("title") or it.get("summary") or "",
            "start": it.get("start") or it.get("begin") or "",
            "end": it.get("end") or "",
        })
    return out_list, ""


def reminders(limit=5):
    ok, out = _gdbus(CALENDAR, CALENDAR_PATH,
                     "com.deepin.Calendar.GetReminders", int(limit), timeout=10)
    if not ok:
        return [], "读提醒失败：%s" % out
    try:
        data = json.loads(_unwrap_string(out))
    except Exception:                             # noqa: BLE001
        return [], "提醒返回看不懂：%s" % out
    return (data if isinstance(data, list) else []), ""


def _unwrap_string(gvariant):
    """gdbus 输出 ('{"json":1}',) 或 (<'json'>,) → json 文本。"""
    m = re.search(r"[(<]\s*'(.*)'\s*[,>]", gvariant or "", re.S)
    raw = m.group(1) if m else (gvariant or "")
    return raw.replace("\\'", "'").replace('\\"', '"').replace("\\n", "\n")


def summary():
    """一眼看全：主题/音量/亮度/CPU内存/电源。给工具用。"""
    app, _ = appearance()
    au, _ = audio()
    br, _ = brightness()
    us, _ = usage()
    pw, _ = power()
    return {"theme": app, "audio": au, "brightness": br, "usage": us, "power": pw}

