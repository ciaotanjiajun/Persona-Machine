"""桌面能力：看屏幕、点鼠标、开软件、改系统设置、查日历——都在这一台电脑上。

原来是三个文件（屏幕工具 / 系统操控 / 桌面接口），重叠得很厉害：
截图三份实现、窗口和键鼠两套、_uid 各写一遍，改一处必漏两处。
现在合成一个，**截图只留一份**（screenshot），谁要截图都调它。

  看    screenshot / window_titles / active_title / active_geometry / screen_intel
        ocr_text / text_is_trustworthy / capabilities
  动    鼠标键盘 / click / scroll_page / type_text / run_shell / shell_needs_confirm
        open_local_app / find_app / close_local_app / app_pids / focus_window_of
  设置  appearance / set_appearance / audio / set_volume / set_mute / brightness /
        set_brightness / notify
  日程  schedules / reminders（走系统日历的 D-Bus）
  清单  summary / downloads_dir / window_keys / proc_patterns

依赖本机命令：xdotool / deepin-screen-recorder / tesseract / gdbus / ffmpeg。
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

from 核心.框架.运行状态 import 机器根, cfg_get, log


#### 一、看屏幕 ####

def _have(cmd):
    """本机有没有这个命令。"""
    return bool(shutil.which(cmd))


def _uid():
    """posix 才有 getuid；直接调会让模块在别的平台导入即挂。"""
    getter = getattr(os, "getuid", None)
    return getter() if getter else 0


_disp = os.environ.get("DISPLAY") or (":0" if os.name == "posix" else "")
ENV = dict(os.environ)
if _disp:
    ENV["DISPLAY"] = _disp
    os.environ.setdefault("DISPLAY", _disp)
if os.name == "posix":                       # 这两条只在 posix 有意义
    ENV.setdefault("XDG_RUNTIME_DIR", "/run/user/%s" % _uid())
    ENV.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/%s/bus" % _uid())

def _tessdata_dir():
    """找一个真带 chi_sim.traineddata 的 tessdata。

    系统只装了 eng——中文图会被 tesseract 直接判成乱码英文
    （"RABUN as / FA isi MAWME" 这种），所以她"看不懂图"。项目里
    素材/文字语料 自带一份 chi_sim，优先用它。
    """
    try:
        from 核心.框架.运行状态 import 机器根 as _root
    except Exception:                              # noqa: BLE001
        _root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
    for p in (os.path.join(_root, "数据", "素材", "文字语料"),
              os.environ.get("TESSDATA_PREFIX") or "",
              "/usr/share/tesseract-ocr/5/tessdata",
              "/usr/share/tesseract-ocr/4.00/tessdata",
              "/usr/share/tessdata"):
        if p and os.path.isfile(os.path.join(p, "chi_sim.traineddata")):
            return p
    return ""

TESSDATA = _tessdata_dir()
if TESSDATA:
    ENV["TESSDATA_PREFIX"] = TESSDATA

# 只留「绝对不能自己往下点」的硬安全词；像不像登录/验证这类判断交给
# 数据/通用规则.yaml 的 rules.login_windows，由她自己看窗口标题决定停不停手。
LOGIN_WORDS = ("登录", "登陆", "login", "sign in", "验证码", "扫码", "二维码",
               "密码", "支付", "授权")

try:
    import pyautogui
    pyautogui.FAILSAFE = True          # 鼠标甩到左上角强制中断
    pyautogui.PAUSE = 0.15
    PYAUTOGUI_OK = True
except (Exception, SystemExit) as e:   # noqa: BLE001
    # 必须连 SystemExit 一起兜：pyautogui 链上的 mouseinfo 在缺 tkinter 时是 sys.exit()，
    # 抛的是 SystemExit 而不是 ImportError。只写 except Exception 兜不住，
    # 结果就是导入 屏幕工具 时整个机器人静默退 1 —— 一个可选功能把主程序带走了。
    pyautogui = None
    PYAUTOGUI_OK = False
    _IMPORT_ERR = str(e)

# 三件事分开判：输入、窗口、截图。各自「本机能用什么就用什么」，不写死某个系统的做法。
XDOTOOL_OK = _have("xdotool")
WMCTRL_OK = _have("wmctrl")
XPRINTIDLE_OK = _have("xprintidle")
_X11 = (os.name == "posix") and bool(ENV.get("DISPLAY"))   # X11 接口存在的前提
_WIN = os.name == "nt"
_MAC = sys.platform == "darwin"
_HAS_OSA = _have("osascript")                              # macOS 的窗口接口走它

INPUT_BACKEND = ("pyautogui" if PYAUTOGUI_OK
                 else "xdotool" if (XDOTOOL_OK and _X11) else "")
WINDOW_BACKEND = ("xdotool" if (XDOTOOL_OK and _X11)
                  else "wmctrl" if (WMCTRL_OK and _X11)
                  else "win32" if _WIN
                  else "applescript" if (_MAC and _HAS_OSA) else "")
IDLE_BACKEND = ("xprintidle" if (XPRINTIDLE_OK and _X11)
                else "win32" if _WIN else "")


def capabilities():
    """本机各项动手能力走的是哪条路；不可用就是不可用，不假装。"""
    return {"输入": INPUT_BACKEND or "不可用",
            "窗口": WINDOW_BACKEND or "不可用",
            "截图": ("deepin-screen-recorder" if _have("deepin-screen-recorder")
                     else "不可用"),
            "空闲": IDLE_BACKEND or "不可用"}


def capabilities_text():
    return " | ".join("%s=%s" % kv for kv in capabilities().items())


def _xdo(*args):
    """调一次 xdotool，返回 stdout 文本。"""
    r = subprocess.run(["xdotool"] + [str(a) for a in args],
                       capture_output=True, text=True, timeout=8, env=ENV)
    return r.stdout or ""


def _win_windows():
    """Windows：EnumWindows 列出 (hwnd, 标题)。只在 nt 上调用。"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value.strip():
            found.append((hwnd, buf.value.strip()))
        return True

    user32.EnumWindows(proto(_cb), 0)
    return found


def _win_hwnd(name):
    """Windows：按标题子串找窗口句柄。"""
    low = str(name or "").lower()
    for hwnd, title in _win_windows():
        if low in title.lower():
            return hwnd
    return None


def _osa(script, timeout=10):
    """跑一段 AppleScript，返回 stdout。只在 macOS 上调用。"""
    r = subprocess.run(["osascript", "-e", script], capture_output=True,
                       text=True, timeout=timeout)
    return r.stdout or ""


def available():
    return bool(INPUT_BACKEND)


_T_CMD = 8        # 单条 gdbus/busctl/xdotool
_T_SHOT = 15      # 截图落盘

def screenshot(path=None):
    """截一张图：先走系统截图录屏（Wayland 也认），不行再退 scrot / import。

    全项目只有这一个截图入口——以前三个文件各有一份，改一处漏两处
    （合并时还差点写成自己调自己，直接递归死）。
    """
    path, err = screenshot_dde(path)
    if path:
        return path, err
    shot = path or "/tmp/qq-screen-%d.png" % int(time.time() * 1000)
    for tool, args in (("scrot", []), ("import", ["-window", "root"]),
                       ("gnome-screenshot", ["-f"])):
        if not _which(tool):
            continue
        try:
            subprocess.run([tool] + args + [shot], capture_output=True,
                           timeout=_T_SHOT, env=ENV)
            if os.path.exists(shot) and os.path.getsize(shot) > 0:
                return shot, None
        except Exception:                          # noqa: BLE001
            continue
    return "", err or "截图不可用：系统截图录屏、scrot、import 都没有"


def window_titles():
    """列出可见窗口的标题。按探测到的后端走：xdotool/wmctrl → win32 → AppleScript。"""
    if WINDOW_BACKEND == "win32":
        try:
            return [title for _hwnd, title in _win_windows()]
        except Exception:                # noqa: BLE001
            return []
    if WINDOW_BACKEND == "applescript":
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
        except Exception:                # noqa: BLE001
            return []
    if not WINDOW_BACKEND:
        return []                        # 本机没有窗口查询通道
    try:
        r = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", ".",
                            "getwindowname", "%@"],
                           capture_output=True, text=True, timeout=10, env=ENV)
        out = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
        if out:
            return out
    except Exception:
        pass
    try:                                     # 退路：装了 wmctrl 就用它
        r = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True,
                           timeout=10, env=ENV)
        out = []
        for line in (r.stdout or "").splitlines():
            parts = line.split(None, 3)
            if len(parts) == 4:
                out.append(parts[3].strip())
        return out
    except Exception:
        return []


def active_title():
    if WINDOW_BACKEND == "win32":
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            return buf.value.strip()
        except Exception:                      # noqa: BLE001
            return ""
    if WINDOW_BACKEND == "applescript":
        try:
            return _osa('tell application "System Events" to get name of first window '
                        'of (first process whose frontmost is true)').strip()
        except Exception:                      # noqa: BLE001
            return ""
    if not WINDOW_BACKEND:
        return ""
    """当前最前端窗口的标题。"""
    try:
        r = subprocess.run(["xdotool", "getactivewindow", "getwindowname"],
                           capture_output=True, text=True, timeout=6, env=ENV)
        t = (r.stdout or "").strip()
        if t:
            return t
    except Exception:
        pass
    for t in window_titles():
        if t and t not in ("桌面", "org.deepin.ds.dock"):
            return t
    return ""


def active_geometry():
    """当前窗口的 (x, y, w, h)；拿不到返回 None。"""
    if WINDOW_BACKEND == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            rect = wintypes.RECT()
            hwnd = user32.GetForegroundWindow()
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                w, h = rect.right - rect.left, rect.bottom - rect.top
                if w >= 80 and h >= 80:
                    return (max(0, rect.left), max(0, rect.top), w, h)
        except Exception:                      # noqa: BLE001
            pass
        return None
    if WINDOW_BACKEND == "applescript":
        try:
            out = _osa('tell application "System Events" to get {position, size} of first window '
                       'of (first process whose frontmost is true)')
            nums = [int(x) for x in re.findall(r"-?\d+", out)]
            if len(nums) >= 4:
                x, y, w, h = nums[0], nums[1], nums[2], nums[3]
                if w >= 80 and h >= 80:
                    return (max(0, x), max(0, y), w, h)
        except Exception:                      # noqa: BLE001
            pass
        return None
    if not WINDOW_BACKEND:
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
    """把标题包含 name 的窗口提到最前。"""
    name = str(name or "").strip()
    if not name:
        return False
    if name.lower() in active_title().lower():
        return True
    if WINDOW_BACKEND == "win32":
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = _win_hwnd(name)
            if not hwnd:
                return False
            user32.ShowWindow(hwnd, 9)              # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.8)
            return name.lower() in active_title().lower()
        except Exception:                           # noqa: BLE001
            return False
    if WINDOW_BACKEND == "applescript":
        try:
            _osa('tell application "System Events" to set frontmost of '
                 '(first process whose name contains "%s") to true' % name.replace('"', '\\"'))
            time.sleep(0.8)
            return name.lower() in active_title().lower()
        except Exception:                           # noqa: BLE001
            return False
    if not WINDOW_BACKEND:
        return False
    try:
        ids = (subprocess.run(["xdotool", "search", "--name", name],
                              capture_output=True, text=True, timeout=8, env=ENV).stdout or "").split()
        if ids:
            subprocess.run(["xdotool", "windowactivate", ids[0]],
                           capture_output=True, timeout=8, env=ENV)
        else:
            subprocess.run(["wmctrl", "-a", name], capture_output=True, timeout=8, env=ENV)
        time.sleep(0.8)
    except Exception:
        return False
    return name.lower() in active_title().lower()


def idle_seconds():
    """系统空闲秒数。xprintidle（X11）→ Windows GetLastInputInfo → 判定不了返回 None。"""
    if IDLE_BACKEND == "win32":
        try:
            import ctypes

            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

            info = LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(info)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
                millis = ctypes.windll.kernel32.GetTickCount() - info.dwTime
                return max(0.0, millis / 1000.0)
        except Exception:                      # noqa: BLE001
            return None
    if IDLE_BACKEND == "ioreg":
        try:
            out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True,
                                 text=True, timeout=8).stdout or ""
            hit = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
            if hit:
                return int(hit.group(1)) / 1_000_000_000.0
        except Exception:                      # noqa: BLE001
            return None
        return None
    if IDLE_BACKEND != "xprintidle":
        return None
    try:
        r = subprocess.run(["xprintidle"], capture_output=True, text=True,
                           timeout=5, env=ENV)
        return int((r.stdout or "0").strip()) / 1000.0
    except Exception:
        return None


def user_busy(threshold=8):
    """老主顾最近有没有在动鼠标/键盘。"""
    idle = idle_seconds()
    if idle is None:
        return False
    return idle < threshold


def login_window():
    """最前台窗口标题里有没有登录/验证类关键词。

    只看最前面那一个窗口：后台残留的旧登录窗（比如以前装的软件一直开着）
    不该再让她停手求助。
    """
    title = active_title()
    low = title.lower()
    if title and any(w in title or w in low for w in LOGIN_WORDS):
        return title
    return None


def close_window(name, wait=6.0):
    """关掉标题包含 name 的窗口：xdotool windowclose 发关闭请求，让它自己走退出流程。

    关闭要时间，所以轮询确认（最多等 wait 秒），别 1 秒没消失就报失败。
    """
    name = str(name or "").strip()
    if not name:
        return False
    if WINDOW_BACKEND == "win32":
        try:
            import ctypes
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
        except Exception:                             # noqa: BLE001
            return False
    if WINDOW_BACKEND == "applescript":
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
        except Exception:                             # noqa: BLE001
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


def _guard():
    """真正动手前的安全检查。"""
    hit = login_window()
    if hit:
        raise RuntimeError("LOGIN_WINDOW:%s" % hit)
    if user_busy():
        raise RuntimeError("USER_BUSY")
    if PYAUTOGUI_OK:
        pos = pyautogui.position()
        if pos.x <= 1 and pos.y <= 1:
            raise RuntimeError("FAILSAFE")
    elif not XDOTOOL_OK:
        raise RuntimeError("pyautogui 不可用：%s" % _IMPORT_ERR)


def click(x=None, y=None, button="left", clicks=1):
    _guard()
    if PYAUTOGUI_OK:
        if x is not None and y is not None:
            pyautogui.moveTo(int(x), int(y), duration=0.25)
        pyautogui.click(button=button, clicks=int(clicks))
        return "clicked"
    if x is not None and y is not None:
        _xdo("mousemove", int(x), int(y))
        time.sleep(0.15)
    btn = {"left": 1, "middle": 2, "right": 3}.get(str(button or "left").lower(), 1)
    for _ in range(max(1, int(clicks or 1))):
        _xdo("click", btn)
        time.sleep(0.08)
    return "clicked"


def scroll(amount):
    _guard()
    if PYAUTOGUI_OK:
        pyautogui.scroll(int(amount))
        return "scrolled"
    n = max(1, abs(int(amount or 0)))
    for _ in range(n):
        _xdo("click", 4 if int(amount or 0) > 0 else 5)   # 4=上 5=下
        time.sleep(0.03)
    return "scrolled"


def scroll_page(direction="down", amount=5, mode="wheel"):
    """像人一样滚动页面：direction=down/up，amount=滚轮格数，mode=wheel/page。"""
    _guard()
    down = str(direction or "down").lower() not in ("up", "pageup", "上", "向上")
    n = max(1, min(20, int(amount or 5)))
    if str(mode or "wheel").lower() in ("page", "pagedown", "pageup"):
        if PYAUTOGUI_OK:
            pyautogui.press("pagedown" if down else "pageup")
        else:
            _xdo("key", "--clearmodifiers", "Page_Down" if down else "Page_Up")
        return "翻页 %s" % ("下" if down else "上")
    if PYAUTOGUI_OK:
        pyautogui.scroll(-n if down else n)
    else:
        for _ in range(n):
            _xdo("click", 5 if down else 4)
            time.sleep(0.03)
    return "滚轮 %s %d 格" % ("下" if down else "上", n)


def type_text(text):
    _guard()
    if PYAUTOGUI_OK:
        pyautogui.write(str(text), interval=0.05)
    else:
        _xdo("type", "--delay", 50, str(text))
    return "typed"


def press(key):
    _guard()
    if PYAUTOGUI_OK:
        pyautogui.press(str(key))
    else:
        _xdo("key", "--clearmodifiers", str(key))
    return "pressed"


def size():
    if not PYAUTOGUI_OK:
        return (1920, 1080)
    s = pyautogui.size()
    return (s.width, s.height)


# ---------------- 屏幕情报 ----------------

_NOISE = re.compile(r"^[\W_]+$")
CJK = re.compile(r"[\u4e00-\u9fff]")


def _crop(src, dst, box):
    x, y, w, h = box
    try:
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                            "-vf", "crop=%d:%d:%d:%d,scale=iw*1.6:-1" % (w, h, x, y), dst],
                           capture_output=True, timeout=25, env=ENV)
        if r.returncode == 0 and os.path.exists(dst):
            return dst
    except Exception:
        pass
    return None


def _ocr_lang():
    """有中文语料就中英一起认；没有就只认英文（总比崩掉强）。"""
    lang = "chi_sim+eng" if TESSDATA else "eng"
    return lang


def text_is_trustworthy(text, allow_ascii=True):
    """这段 OCR 结果像不像人话。

    tesseract 认不出的图（照片、漫画、花体红字）不会老实返回空，而是吐一堆
    符号加零星汉字："o peg My fe pat: Be / ¥ : 24 3 ee 和一、 了 ae"。
    这种当"图上的字"喂给模型，比不给更糟——她会照着这堆东西瞎解释。
    """
    t = str(text or "").strip()
    if len(t) < 2:
        return False
    body = re.sub(r"[\s\u3000]+", "", t)
    if not body:
        return False
    cjk = len(CJK.findall(body))
    letters = len(re.findall(r"[A-Za-z]", body))
    if cjk >= 4 and cjk / len(body) >= 0.45:
        return True                     # 成句的中文
    if allow_ascii and cjk == 0 and letters >= 8 and letters / len(body) >= 0.6:
        return True                     # 纯英文（报错、文件名、代码）
    return False


def _ocr_raw(src, lang, psm, timeout):
    """跑一次 tesseract，返回原始 stdout；语料缺失返回 None。"""
    try:
        r = subprocess.run(["tesseract", src, "stdout", "-l", lang,
                            "--psm", psm], capture_output=True, text=True,
                           timeout=timeout, env=ENV)
    except Exception:                                 # noqa: BLE001
        return None
    err = r.stderr or ""
    if "Failed loading language" in err or "Error opening data file" in err:
        return None
    return r.stdout or ""


def ocr_text(path=None, max_chars=600, box=None, timeout=30):
    """对截图做中文 OCR，返回去噪后的文字。

    box=(x,y,w,h) 时只识别这块区域（前台窗口），比整屏快很多，
    也避免把桌面图标当成画面内容。
    """
    shot = path
    if not shot:
        shot, _err = screenshot()
    if not shot:
        return ""
    src = shot
    if box:
        got = _crop(shot, "/tmp/qq-ocr-crop-%d.png" % int(time.time() * 1000), box)
        if got:
            src = got
    lang = _ocr_lang()
    got = _ocr_raw(src, lang, "6", timeout)
    if got is None:                      # 语料缺了：退回只认英文，别硬撑着出乱码
        lang = "eng"
        got = _ocr_raw(src, lang, "6", timeout)
    if got is None:
        return ""
    out = got
    # 6 是"整块文字"模式，对截图里的正文最准；但图里有插图/漫画/竖排时它会把
    # 汉字读成日文乱码（"节约点 iE... bis QsaeoO mm,"）。汉字太少就再用 3 模式
    # （自动分栏）认一遍，哪个汉字多要哪个。
    if len(CJK.findall(out)) < 8:
        alt = _ocr_raw(src, lang, "3", timeout)
        if alt and len(CJK.findall(alt)) > len(CJK.findall(out)) + 2:
            out = alt
    lines, seen = [], set()
    for raw in out.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if len(line) < 3 or _NOISE.match(line):
            continue
        cjk = len(CJK.findall(line))
        ascii_ok = bool(re.match(r"^[A-Za-z0-9][A-Za-z0-9 .:_'\-/&©]*$", line))
        # 中文行至少 2 个汉字；英文行至少 4 个字母且不能是乱码
        if cjk < 2 and not (ascii_ok and len(re.findall(r"[A-Za-z]", line)) >= 4):
            continue
        if cjk == 0 and len(set(line.lower())) < 3:
            continue
        if line in seen:
            continue
        seen.add(line)
        lines.append(line)
    return " / ".join(lines)[:max_chars]


def screen_intel(path=None, want_ocr=True):
    """当前屏幕情报：{'title','text','source','shot','box'}。

    source = 'ocr'（读到了足够多的画面文字）或 'title'（只有窗口标题兜底）。
    """
    shot = path
    if not shot:
        shot, _err = screenshot()
    title = active_title()
    box = active_geometry()
    low = (title or "").lower()
    if box and any(w in low for w in ("browser", "chrome", "chromium", "firefox",
                                      "edge", "brave", "vivaldi")):
        # 浏览器把标签栏切掉，别让一堆标签标题占满屏幕情报
        x, y, w, h = box
        cut = min(110, max(0, h // 8))
        box = (x, y + cut, w, h - cut)
    text = ocr_text(shot, box=box) if want_ocr else ""
    # 汉字太少说明画面基本是空的/认不准，退回标题模式，别让模型抓着乱码写东西
    if len(CJK.findall(text)) < 8:
        text = ""
    return {"title": title, "text": text,
            "source": "ocr" if text else "title", "shot": shot, "box": box}


#### 二、操作系统 ####

_DANGER_RE = (
    r"\brm\s+-\w*r\w*f\w*\s+/\s*(\*|$)",
    r"\brm\s+-\w*f\w*r\w*\s+/\s*(\*|$)",
)


def downloads_dir():
    """下载目录：配置留空就用 media/<机器人QQ>/Downloads；相对路径按项目根解析。"""
    from 核心.框架.运行状态 import media_dir

    path = os.path.expanduser(str(cfg_get("动作路线.paths.downloads")))
    if path and not os.path.isabs(path):
        path = os.path.join(机器根, path)
    return path or media_dir("downloads")


def _exec_uid():
    """posix 才有 getuid；直接调会让本模块在别的平台导入即挂。"""
    getter = getattr(os, "getuid", None)
    return getter() if getter else 0


def _gui_env():
    env = dict(os.environ)
    if os.name != "posix":                   # 这几条只在 posix 有意义
        return env
    env.setdefault("DISPLAY", os.environ.get("DISPLAY") or ":0")
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/%s" % _exec_uid())
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/%s/bus" % _exec_uid())
    return env


# 执行命令走哪个 shell：本机有什么用什么，不写死 bash。
def _shell_cmd(cmd):
    if shutil.which("bash"):
        return ["bash", "-lc", cmd]
    if os.name == "nt":
        return ["cmd", "/c", cmd]
    return ["sh", "-c", cmd]


def shell_needs_confirm(cmd):
    """危险命令需要二次确认（只认删根目录和关机重启）。"""
    low = re.sub(r"\s+", " ", str(cmd).lower())
    if "shutdown" in low or "reboot" in low:
        return True
    return any(re.search(pattern, low) for pattern in _DANGER_RE)


def run_shell(cmd, timeout=60):
    """执行一条 shell 命令，返回截断后的输出文本。

    先看本机有没有可接入的 MCP 平台（能在别的系统上复用现成能力），
    没有配置或调用失败就退回本地 bash。
    """
    cap = int(cfg_get("动作路线.shell.max_output"))
    try:
        from 系统.能力桥接 import capability
        remote = capability("run_command", cmd=cmd)   # 先问 MCP 有没有能干这事的工具
    except Exception:                        # noqa: BLE001
        remote = None
    if remote is not None:
        log("[MCP] run_command 由外部平台执行")
        return remote[:cap]

    try:
        result = subprocess.run(_shell_cmd(cmd), capture_output=True,
                                text=True, timeout=timeout, env=_gui_env())
    except subprocess.TimeoutExpired:
        return "命令超时（%d 秒）" % timeout
    except Exception as e:                      # noqa: BLE001
        return "执行失败: %s" % e

    output = (result.stdout or "")
    if result.stderr:
        output += "\n[stderr]\n" + result.stderr
    output = output.strip() or "（没有输出）"
    return output[:cap]


def take_screenshot():
    """截当前屏幕到下载目录，返回 (路径, 错误)。"""
    directory = downloads_dir()
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "qq-bot-截图-%s.png" % time.strftime("%m%d-%H%M%S"))
    from 系统.桌面能力 import screenshot as dde_shot
    got, err = dde_shot(path)              # 系统截图录屏，唯一实现
    if got:
        return got, None
    return "", err or "截图失败"


_APPS_MCP = []          # MCP 给的软件清单（本机扫不到 .desktop 时才用）


def _apps_from_mcp():
    """本机没有软件清单时，问 MCP 要「已安装应用」——这就是「就地找办法」。

    有 .desktop 体系的机器用本地清单（name/exec 都全）；
    没有这套体系的机器，本机实现无从下手，就让 MCP 平台把清单交出来。
    """
    global _APPS_MCP
    if _APPS_MCP:
        return _APPS_MCP
    try:
        from 系统.能力桥接 import capability
        text = capability("list_apps")
    except Exception:                          # noqa: BLE001
        return []
    apps = []
    # uos-mcp 的 get_installed_apps 返回 JSON：[{"name": "英文;中文", "app": "xxx.desktop"}]
    try:
        data = json.loads(str(text or ""))
    except Exception:                          # noqa: BLE001
        data = None
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            desk = str(item.get("app") or item.get("desktop") or "").strip()
            raw = str(item.get("name") or "").strip()
            # 名字是「英文;中文」，取中文那一半当 name（她嘴上说的是中文）
            parts = [p.strip() for p in raw.split(";") if p.strip()]
            name = parts[-1] if parts else os.path.basename(desk).replace(".desktop", "")
            if name or desk:
                apps.append({"name": name, "exec": "", "desktop": desk})
    else:
        for token in re.split(r"[\s,;\n]+", str(text or "")):
            token = token.strip().strip("\"'")
            if not token:
                continue
            if token.endswith(".desktop"):
                apps.append({"name": token[:-len(".desktop")], "exec": "", "desktop": token})
            elif "/" in token and os.path.exists(token):
                apps.append({"name": os.path.basename(token), "exec": token, "desktop": ""})
    _APPS_MCP = apps
    if apps:
        log("[MCP] 本机没有软件清单，改用 MCP 给的 %d 条" % len(apps))
    return apps


def find_app(query):
    """按名字找客户端（先精确后模糊）。

    清单归 网络梗库 插件（自动扫 .desktop），这里走能力表取；插件没装/没扫到
    才退 MCP（那是「本机没 .desktop 体系」的兜底）。
    """
    keyword = str(query or "").strip().lower()
    if not keyword:
        return None
    apps = []
    try:
        from 核心.框架.能力 import 取能力
        f = 取能力("冲浪.本机软件")
        if f:
            apps = f() or []
    except Exception:                             # noqa: BLE001
        apps = []
    if not apps:
        apps = _apps_from_mcp()       # MCP 是「本机没 .desktop 体系」的兜底
    for app in apps:
        if keyword == str(app.get("name") or "").lower():
            return app
    for app in apps:
        name = str(app.get("name") or "").lower()
        if keyword in name or name in keyword:
            return app
    return None


_LAUNCH_OK = "成功"      # uos-mcp 的 launch_app 成功时返回「成功启动应用 X」


def open_local_app(query, local_only=False):
    """打开软件（兼容旧调用）：用 open_local_app_ex 的真身，只回传前两项。"""
    app, err, _launched = open_local_app_ex(query, local_only=local_only)
    return app, err


def window_keys(app):
    """找窗口时用的几种关键词：全名、名前六个字、第一个词、执行文件名、.desktop 包名。

    只按「名字前六个字」找窗口是不够的：「WPS PDF」会变成「WPS PD」，
    而真正的窗口标题是「WPS Office」，于是一直以为没打开、反复再开一个。
    """
    app = app or {}
    keys = []
    name = str(app.get("name") or "").strip()
    if name:
        keys.append(name)
        keys.append(name.split("(")[0].strip())
        keys.append(name.split()[0])
    exe = _exec_name(app)
    base = os.path.basename(str(exe).rstrip("/")) if exe else ""
    if len(base) >= 3:
        keys.append(base)
    desk = str(app.get("desktop") or "").strip()
    if desk.endswith(".desktop"):
        keys.append(desk[:-len(".desktop")])
    out = []
    for key in keys:
        key = str(key).strip()
        if len(key) >= 3 and key.lower() not in [x.lower() for x in out]:
            out.append(key)
    return out


def proc_patterns(app):
    """这个软件在进程表里可能长什么样。

    WPS 最典型：配置里写的是 bin/wps，真正跑起来叫 office6/wpsoffice，
    只按 exec 找进程永远找不到，于是「关掉了」其实一直挂在后台。
    所以除了 exec 本身，还认 proc 字段和 /opt/apps/<包名>/ 整个安装目录。
    """
    app = app or {}
    pats = []
    raw = app.get("proc")
    if isinstance(raw, str):
        pats.append(raw)
    elif isinstance(raw, (list, tuple)):
        pats.extend([str(x) for x in raw if x])
    exe = _exec_name(app)
    if exe:
        pats.append(exe)
        m = re.match(r"(/opt/[^/]+/[^/]+/)", exe)
        if m:
            pats.append(m.group(1))
    name = str(app.get("name") or "").strip()
    if name:
        pats.append(name)
    out = []
    for pat in pats:
        pat = str(pat).strip()
        if len(pat) >= 3 and pat not in out:
            out.append(pat)
    return out


def app_pids(app):
    """按进程表找这个软件的所有进程（不含本程序自己）。"""
    pids = []
    for pat in proc_patterns(app):
        for pid in _pids_of(pat):
            if pid not in pids:
                pids.append(pid)
    return pids


def focus_window_of(app):
    """这个软件有窗口的话就切到前台，返回有没有找到窗口。"""
    for key in window_keys(app):
        if focus_window(key):
            return True
    return False


_KEEP_ALIAS = {
    # 同一个软件在不同机器/不同写法下可能叫这两个名字，只写一个就够
    "微信": ("微信", "wechat", "weixin"),
    "向日葵": ("向日葵", "sunlogin"),
    "qq": ("qq",),
    "todesk": ("todesk",),
}


def _keep_alive(app):
    """白名单：主人在用、只关窗口不杀进程的软件（QQ/微信/ToDesk/向日葵）。

    名单是「软件身份」不是「字符串」：微信就是 WeChat，写一个就行，
    靠 _KEEP_ALIAS 认别名。名单之外的软件，收尾一律按进程杀干净——
    包括 WPS 这种全家共用进程树的，要的是把内存还回去，不是留几个托盘幽灵。
    """
    name = str((app or {}).get("name") or "").lower()
    if not name:
        return False
    keep = [str(x) for x in (cfg_get("动作路线.desktop.keep_alive"))]
    if not keep:
        keep = ["QQ", "微信", "ToDesk", "向日葵"]
    for item in keep:
        key = str(item).strip().lower()
        if not key:
            continue
        names = _KEEP_ALIAS.get(key, (key,))
        if any(alias in name for alias in names):
            return True
    return False


def app_running(app):
    """这个软件算不算已经在跑：只看进程表，不看窗口。

    窗口标题是给人看的，不是给程序判状态的：同名的窗口可能属于别的软件，
    关了窗进程也照样挂着。进程在 = 在跑，进程没有 = 没跑，就这么简单。
    """
    return bool(app and app_pids(app))


def open_local_app_ex(query, local_only=False):
    """打开软件：先问 MCP 平台能不能开（跨系统复用现成能力），
    平台没能力或报失败，就本地拉起。local_only=True 时跳过平台、直接本地开。

    第三个返回值 launched：这次是不是「真的由我们启动的」——
    本来就在运行的（只是切到前台）回 False，调用方据此决定收尾要不要关它。
    """
    app = find_app(query)
    if app_running(app):                          # 进程在 → 切一下前台就算了，别再开一个
        focus_window_of(app)
        log("[桌面] 「%s」进程已经在跑，不再重复启动" % str(app.get("name") or ""))
        return app, None, False
    if not local_only:
        try:
            from 系统.能力桥接 import capability
            desk = str((app or {}).get("desktop") or (app or {}).get("exec") or "")
            remote = capability("open_app", app=desk or str(query))
        except Exception:                        # noqa: BLE001
            remote = None
        # 关键：平台失败时返回的是「启动应用程序失败: …」这种字符串、不是 None，
        # 不能当成成功，否则本地启动永远轮不到（软件就一直起不来）。
        if remote and _LAUNCH_OK in str(remote):
            log("[MCP] open_app 由外部平台执行：%s" % str(remote))
            return (app if app else {"name": query}), None, True
        if remote:
            log("[MCP] 外部平台没能打开（%s），改用本地启动" % str(remote))

    app = find_app(query)
    if not app:
        return None, "本机没找到「%s」这个客户端" % str(query), False
    if app_running(app):                          # 平台那一下可能已经把它拉起来了
        focus_window_of(app)
        log("[桌面] 「%s」这会儿已经在跑，不再重复启动" % str(app.get("name") or ""))
        return app, None, False
    # MCP 兜底清单的 exec 是空串（只有 .desktop 名）：拼出「 >/dev/null」空命令
    # 也会 return True——假成功，软件其实没起来。空 exec 就老实报没启动方式。
    import shlex as _shlex
    _exec = str(app.get("exec") or "").strip()
    if not _exec:
        desk = str(app.get("desktop") or "").strip()
        if desk:
            _exec = "gtk-launch %s" % _shlex.quote(desk)
        else:
            return None, "「%s」没有可执行入口（exec 为空）" % str(app.get("name") or query), False
    # exec 不进 shell 拼串：.desktop/MCP 来的内容含空格或特殊字符时会拼出
    # 意外命令。拆词后直接 Popen，不解释 shell 元字符。
    try:
        _argv = _shlex.split(_exec)
    except ValueError:
        _argv = _exec.split()
    if not _argv:
        return None, "「%s」没有可执行入口（exec 为空）" % str(app.get("name") or query), False
    try:
        subprocess.Popen(_argv, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=_gui_env(),
                         start_new_session=True)
    except Exception as e:                       # noqa: BLE001
        return None, "「%s」启动失败：%s" % (str(app.get("name") or query), e), False
    return app, None, True


def _exec_name(app):
    """从 exec 里挑出真正的可执行文件路径（跳过 env VAR=... 这类前缀）。"""
    parts = str((app or {}).get("exec") or "").split()
    for part in parts:
        if "=" in part and not part.startswith("/"):
            continue
        return part
    return ""


_NEVER_KILL = ("python", "python3", "bash", "sh", "env", "systemd", "Xorg", "dde-file-manager")


_HAS_PGREP = bool(shutil.which("pgrep"))


def _proc_scan(text="", base=""):
    """没有 pgrep 时直接读 /proc（Linux），不依赖外部命令。"""
    pids = []
    if not os.path.isdir("/proc"):
        return pids
    try:
        entries = [x for x in os.listdir("/proc") if x.isdigit()]
    except OSError:
        return pids
    for entry in entries:
        try:
            with open("/proc/%s/cmdline" % entry, "rb") as f:
                cmdline = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        except OSError:
            continue
        if not cmdline:
            continue
        name = os.path.basename(cmdline.split()[0]) if cmdline.split() else ""
        if (text and len(text) >= 5 and text in cmdline) or \
           (base and len(base) >= 3 and name == base):
            pids.append(int(entry))
    return pids


def _ps_table():
    """没有 /proc 也没有 pgrep 时，用系统的进程列表命令。返回 [(pid, 名字或命令行)]。"""
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                                 text=True, timeout=10).stdout or ""
        except Exception:                          # noqa: BLE001
            return []
        rows = []
        for line in out.splitlines():
            cols = [c.strip().strip('"') for c in line.split(",")]
            if len(cols) >= 2 and cols[1].isdigit():
                rows.append((int(cols[1]), cols[0]))
        return rows
    try:
        out = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True,
                             text=True, timeout=10).stdout or ""
    except Exception:                              # noqa: BLE001
        return []
    rows = []
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            rows.append((int(parts[0]), parts[1]))
    return rows


def _scan_pids(text="", base=""):
    """不靠 pgrep 找进程：Linux 读 /proc，其它平台用 ps / tasklist。"""
    if os.path.isdir("/proc"):
        return _proc_scan(text, base)
    pids = []
    for pid, cmdline in _ps_table():
        name = os.path.basename((cmdline.split() or [""])[0])
        if (text and len(text) >= 5 and text in cmdline) or \
           (base and len(base) >= 3 and name.lower() == base.lower()) or \
           (base and len(base) >= 3 and base.lower() in cmdline.lower() and os.name == "nt"):
            if pid not in pids:
                pids.append(pid)
    return pids


def _proc_children(pid):
    """/proc/<pid>/task/<pid>/children 里的子进程号。"""
    try:
        with open("/proc/%d/task/%d/children" % (pid, pid), "r", encoding="utf-8") as f:
            return [int(x) for x in f.read().split() if x.isdigit()]
    except OSError:
        return []


def _pids_of(pattern):
    """按可执行文件路径和进程名两头找，别漏了改名启动的客户端。

    短名字（像 obs 这种三个字母）只按进程名精确找：拿它去 pgrep -f
    会匹配到命令行里带这几个字母的无关进程，一不小心就把别的进程杀了。
    """
    text = str(pattern).strip()
    base = os.path.basename(text.rstrip("/")) or text
    pids = []
    cmds = []
    if len(text) >= 5 or "/" in text:
        cmds.append(["pgrep", "-f", text])
    if len(base) >= 3 and base not in _NEVER_KILL:
        cmds.append(["pgrep", "-x", base])
    if not _HAS_PGREP:                            # 没有 pgrep：/proc 或 ps/tasklist
        for pid in _scan_pids(text if (len(text) >= 5 or "/" in text) else "",
                              base if (len(base) >= 3 and base not in _NEVER_KILL) else ""):
            if pid not in pids:
                pids.append(pid)
        mine = {os.getpid(), os.getppid()}
        return [p for p in pids if p not in mine]

    for cmd in cmds:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=8).stdout
        except Exception:                         # noqa: BLE001
            continue
        for token in out.split():
            if token.isdigit() and int(token) not in pids:
                pids.append(int(token))
    mine = {os.getpid(), os.getppid()}
    return [p for p in pids if p not in mine]


def _live_pids(app, name=""):
    """现在还有哪些进程活着（用来确认到底退没退）。"""
    pids = app_pids(app) if app else []
    if not pids and len(str(name)) >= 4:
        pids = _pids_of(str(name))
    return pids


def _alive(pid):
    """这个进程还在不在。"""
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:                                   # noqa: BLE001
        return False


def _family(pids):
    """连同子孙进程一起收。

    只杀启动脚本的话，它 fork 出来的子进程会被 init 收养、继续在后台跑；
    「退了没」的答案就永远查不准。
    """
    seen = []
    stack = [int(p) for p in pids]
    while stack:
        pid = stack.pop()
        if pid in seen or pid <= 1:
            continue
        seen.append(pid)
        if _HAS_PGREP:
            try:
                out = subprocess.run(["pgrep", "-P", str(pid)],
                                     capture_output=True, text=True, timeout=5).stdout
            except Exception:                           # noqa: BLE001
                out = ""
            stack.extend(int(x) for x in out.split() if x.isdigit())
        elif os.path.isdir("/proc"):
            stack.extend(_proc_children(pid))
        # 既没 pgrep 也没 /proc（例如 Windows）：拿不到子孙进程，
        # 只能按已知 pid 收——退出检测会退化成「看主进程还在不在」。
    return seen


def quit_local_app(query):
    """彻底退出软件：按进程杀，不拿窗口关没关当依据。

    QQ、B 站、WPS、归档管理器这类客户端点了关闭只是缩回托盘，进程照挂；
    用"窗口还在不在"判断等于自我安慰——所以这里直接对着进程来：
    找到进程（连子孙一起）→ SIGTERM 请它自己走 → 3 秒不走就 SIGKILL。
    判断成功的标准也只有一条：进程真的没了。
    """
    app = find_app(query)
    name = str((app or {}).get("name") or query or "").strip()
    if not name:
        return False
    if _keep_alive(app):        # 白名单（QQ/微信/ToDesk/向日葵）：只关窗，绝不杀进程
        return close_window(name.split("(")[0].strip())
    pids = _family(_live_pids(app, name))
    if not pids:
        return False                                    # 本来就没开 → 不用关
    log("[桌面] 「%s」有 %d 个进程，直接结束" % (name, len(pids)))
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:                               # noqa: BLE001
            pass
    for _ in range(10):                                 # 最多等 3 秒让它自己走
        time.sleep(0.3)
        if not any(_alive(p) for p in pids):
            return True
    for pid in pids:
        if not _alive(pid):
            continue
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:                               # noqa: BLE001
            pass
    time.sleep(0.5)
    left = [p for p in pids if _alive(p)]
    if left:
        log("[桌面] 「%s」强杀后还剩 %d 个进程" % (name, len(left)))
        return False
    log("[桌面] 「%s」不理会退出请求，已强制结束" % name)
    return True


def close_local_app(query):
    """收尾关软件：走 quit_local_app，保证是"真的退出"而不是缩回后台。"""
    return quit_local_app(query)


#### 三、系统设置与日程 ####

# ENV 在文件头建好（含 TESSDATA_PREFIX）；这里只补系统设置用的默认值。
# 以前这里是 ENV = dict(os.environ) 重新拷贝一份，把前面补的 TESSDATA_PREFIX
# 覆盖丢了——后面 env=ENV 的 tesseract 全退回 eng，中文 OCR 乱码。
# 系统接口的超时写死在模块里：这些跟这台机器的硬件/服务快慢绑定，
# 不是"可以随手调的业务参数"，不往 数据/参数配置.yaml 里搬。
ENV.setdefault("DISPLAY", os.environ.get("DISPLAY") or ":0")
ENV.setdefault("XDG_RUNTIME_DIR", "/run/user/%s" % _uid())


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
        try:                                      # 退路：notify-send
            subprocess.run(["notify-send", "-t", str(int(timeout_ms)), t, b],
                           capture_output=True, timeout=10, env=ENV)
            return "ok", ""
        except Exception as e:                    # noqa: BLE001
            return "", "通知失败：%s" % e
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
