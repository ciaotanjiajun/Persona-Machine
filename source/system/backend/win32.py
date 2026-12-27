"""Windows/win32 平台实现：窗口查询、聚焦、关闭与空闲判定。

只放 Windows 的 ctypes 调用，供 系统.后端.windows 与 系统.桌面能力 调用；
模块本身不在非 Windows 平台上执行任何 win32 调用。
"""

import ctypes
import time


def 能力表():
    return {"窗口": "win32", "空闲": "win32"}


def 可用():
    return True


def _win_windows():
    """EnumWindows 列出 (hwnd, 标题)。只在 nt 上调用。"""
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    def _cb(hwnd, lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value:
            found.append((hwnd, buf.value))
        return True

    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(proto(_cb), 0)
    return found


def _win_hwnd(name):
    """按标题子串找窗口句柄。"""
    low = str(name or "").lower()
    for hwnd, title in _win_windows():
        if low in title.lower():
            return hwnd
    return None


def window_titles():
    try:
        return [title for _hwnd, title in _win_windows()]
    except Exception:
        return []


def active_title():
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ""


def active_geometry():
    """当前窗口的 (x, y, w, h)；拿不到返回 None。"""
    try:
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        rect = wintypes.RECT()
        hwnd = user32.GetForegroundWindow()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w, h = rect.right - rect.left, rect.bottom - rect.top
            if w >= 80 and h >= 80:
                return (max(0, rect.left), max(0, rect.top), w, h)
    except Exception:
        pass
    return None


def focus_window(name):
    try:
        user32 = ctypes.windll.user32
        hwnd = _win_hwnd(name)
        if not hwnd:
            return False
        user32.ShowWindow(hwnd, 9)              # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.8)
        return name.lower() in active_title().lower()
    except Exception:
        return False


def idle_seconds():
    try:
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            millis = ctypes.windll.kernel32.GetTickCount() - info.dwTime
            return max(0.0, millis / 1000.0)
    except Exception:
        return None
    return None


def close_window(name, wait=6.0):
    try:
        user32 = ctypes.windll.user32
        hwnd = _win_hwnd(name)
        if not hwnd:
            return False
        user32.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE：让它自己走退出流程
        deadline = time.time() + max(0.0, float(wait or 0))
        while time.time() < deadline:
            time.sleep(0.6)
            if not any(name.lower() in t.lower() for t in window_titles()):
                return True
        return not any(name.lower() in t.lower() for t in window_titles())
    except Exception:
        return False
