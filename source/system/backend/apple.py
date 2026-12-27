"""macOS/AppleScript 平台实现：窗口查询、聚焦、关闭与空闲判定。

只放 macOS 的 osascript / ioreg 调用，供 系统.后端.macos 与 系统.桌面能力 调用。
"""

import re
import shutil
import subprocess
import time

_HAS_OSA = bool(shutil.which("osascript"))
_HAS_IOREG = bool(shutil.which("ioreg"))


def 能力表():
    return {"窗口": "applescript" if _HAS_OSA else "不可用",
            "空闲": "ioreg" if _HAS_IOREG else "不可用"}


def 可用():
    return bool(_HAS_OSA)


def _osa(script, timeout=10):
    """跑一段 AppleScript，返回 stdout。只在 macOS 上调用。"""
    r = subprocess.run(["osascript", "-e", script], capture_output=True,
                       text=True, timeout=timeout)
    return r.stdout or ""


def window_titles():
    if not 可用():
        return []
    script = ('tell application "System Events"\n'
              '  set out to ""\n'
              '  repeat with p in (every process whose visible is true)\n'
              '    try\n'
              '      repeat with w in (every window of p)\n'
              '        set out to out & (name of w as text) & linefeed\n'
              '      end repeat\n'
              '    end try\n'
              '  end repeat\n'
              '  return out\n'
              'end tell')
    try:
        return [ln.strip() for ln in _osa(script).splitlines() if ln.strip()]
    except Exception:
        return []


def active_title():
    if not 可用():
        return ""
    try:
        return _osa('tell application "System Events" to get name of first window '
                    'of (first process whose frontmost is true)').strip()
    except Exception:
        return ""


def active_geometry():
    if not 可用():
        return None
    try:
        out = _osa('tell application "System Events" to get {position, size} of first window '
                   'of (first process whose frontmost is true)')
        nums = [int(x) for x in re.findall(r"-?\d+", out)]
        if len(nums) >= 4:
            x, y, w, h = nums[0], nums[1], nums[2], nums[3]
            if w >= 80 and h >= 80:
                return (max(0, x), max(0, y), w, h)
    except Exception:
        pass
    return None


def focus_window(name):
    if not 可用():
        return False
    try:
        _osa('tell application "System Events" to set frontmost of '
             '(first process whose name contains "%s") to true' % name.replace('"', '\\"'))
        time.sleep(0.8)
        return name.lower() in active_title().lower()
    except Exception:
        return False


def idle_seconds():
    if 能力表()["空闲"] == "不可用":
        return None
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True,
                             text=True, timeout=8).stdout or ""
        hit = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
        if hit:
            return int(hit.group(1)) / 1_000_000_000.0
    except Exception:
        return None
    return None


def close_window(name, wait=6.0):
    if not 可用():
        return False
    try:
        safe = name.replace('"', '\\"')
        _osa('tell application "System Events" to tell (first process whose name contains "%s") '
             'to click button 1 of window 1' % safe)
        deadline = time.time() + max(0.0, float(wait or 0))
        while time.time() < deadline:
            time.sleep(0.6)
            if not any(name.lower() in t.lower() for t in window_titles()):
                return True
        return not any(name.lower() in t.lower() for t in window_titles())
    except Exception:
        return False
