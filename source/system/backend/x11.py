"""X11 / xdotool 平台实现：窗口查询、聚焦、关闭与空闲判定。

只放 Linux/X11 的具体命令与环境变量，供 系统.后端.linux 与 系统.桌面能力 调用；
平台探测集中在本模块，业务层不直接碰 xdotool / xprintidle。
"""

import os
import re
import shutil
import subprocess
import time

_UID = getattr(os, "getuid", lambda: 0)()
_DISP = os.environ.get("DISPLAY") or ":0"
ENV = dict(os.environ)
ENV["DISPLAY"] = _DISP
os.environ.setdefault("DISPLAY", _DISP)
ENV.setdefault("XDG_RUNTIME_DIR", "/run/user/%s" % _UID)
ENV.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/%s/bus" % _UID)

XDOTOOL_OK = bool(shutil.which("xdotool"))
XPRINTIDLE_OK = bool(shutil.which("xprintidle"))
_X11 = bool(ENV.get("DISPLAY"))


def 能力表():
    return {
        "窗口": "xdotool" if (XDOTOOL_OK and _X11) else "不可用",
        "空闲": "xprintidle" if (XPRINTIDLE_OK and _X11) else "不可用",
    }


def 可用():
    return bool(XDOTOOL_OK and _X11)


def _xdo(*args):
    """调一次 xdotool，返回 stdout 文本。"""
    r = subprocess.run(["xdotool"] + [str(a) for a in args],
                       capture_output=True, text=True, timeout=8, env=ENV)
    return r.stdout or ""


def window_titles():
    if not 可用():
        return []
    try:
        r = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", ".",
                            "getwindowname", "%@"],
                           capture_output=True, text=True, timeout=10, env=ENV)
        return [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
    except Exception:
        return []


def active_title():
    if not 可用():
        return ""
    try:
        r = subprocess.run(["xdotool", "getactivewindow", "getwindowname"],
                           capture_output=True, text=True, timeout=6, env=ENV)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def active_geometry():
    """当前窗口的 (x, y, w, h)；拿不到返回 None。"""
    if not 可用():
        return None
    try:
        r = subprocess.run(["xdotool", "getactivewindow", "getwindowgeometry", "--shell"],
                           capture_output=True, text=True, timeout=6, env=ENV)
        d = {}
        for line in (r.stdout or "").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip()
        x, y = int(d["X"]), int(d["Y"])
        w, h = int(d["WIDTH"]), int(d["HEIGHT"])
        if w >= 80 and h >= 80:
            return (max(0, x), max(0, y), w, h)
    except Exception:
        pass
    return None


def focus_window(name):
    if not 可用():
        return False
    try:
        ids = (subprocess.run(["xdotool", "search", "--name", name],
                              capture_output=True, text=True, timeout=8, env=ENV).stdout or "").split()
        if not ids:
            return False
        subprocess.run(["xdotool", "windowactivate", ids[0]],
                       capture_output=True, timeout=8, env=ENV)
        time.sleep(0.8)
    except Exception:
        return False
    return name.lower() in active_title().lower()


def idle_seconds():
    if 能力表()["空闲"] == "不可用":
        return None
    try:
        r = subprocess.run(["xprintidle"], capture_output=True, text=True,
                           timeout=5, env=ENV)
        return int((r.stdout or "0").strip()) / 1000.0
    except Exception:
        return None


def close_window(name, wait=6.0):
    if not 可用():
        return False
    try:
        ids = (subprocess.run(["xdotool", "search", "--name", name],
                              capture_output=True, text=True, timeout=8, env=ENV).stdout or "").split()
        if not ids:
            return False
        for wid in ids:
            subprocess.run(["xdotool", "windowclose", wid],
                           capture_output=True, timeout=8, env=ENV)
        deadline = time.time() + max(0.0, float(wait or 0))
        while time.time() < deadline:
            time.sleep(0.6)
            if not any(name.lower() in t.lower() for t in window_titles()):
                return True
            for wid in (subprocess.run(["xdotool", "search", "--name", name],
                                       capture_output=True, text=True,
                                       timeout=8, env=ENV).stdout or "").split():
                subprocess.run(["xdotool", "windowclose", wid],
                               capture_output=True, timeout=8, env=ENV)
        return not any(name.lower() in t.lower() for t in window_titles())
    except Exception:
        return False
