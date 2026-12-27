"""桌面能力：看屏幕、点鼠标、开软件、改系统设置、查日历——都在这一台电脑上。

原来是三个文件（屏幕工具 / 系统操控 / 桌面接口），重叠得很厉害：
截图三份实现、窗口和键鼠两套、_uid 各写一遍，改一处必漏两处。
现在合成一个，**截图只留一份**（screenshot），谁要截图都调它。

  看    screenshot / window_titles / active_title / active_geometry / screen_intel
        ocr_text / text_is_trustworthy / capabilities
  动    鼠标键盘 / click / scroll_page / type_text / run_shell / shell_needs_confirm
        open_local_app_ex / find_app / close_local_app / app_pids / focus_window_of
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

from system.env import 配置 as cfg_get, 日志 as log, 根 as _机器根, 媒体目录 as _媒体目录
from system.platform_factory import 当前后端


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
        _root = _机器根()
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

# 输入与截图走本机探测；窗口/空闲与平台分支统一由 系统.平台工厂.当前后端() 提供。
def 输入截图能力():
    """只报「输入」和「截图」两项，窗口/空闲交给分平台后端。"""
    xdo_ok = _have("xdotool")
    x11 = bool(ENV.get("DISPLAY")) and (os.name == "posix")
    return {"输入": ("pyautogui" if PYAUTOGUI_OK
                     else "xdotool" if (xdo_ok and x11) else "不可用"),
            "截图": ("deepin-screen-recorder" if _have("deepin-screen-recorder")
                     else "不可用")}


def capabilities():
    """本机各项动手能力走的是哪条路；不可用就是不可用，不假装。"""
    return 当前后端().能力表()


def capabilities_text():
    return " | ".join("%s=%s" % kv for kv in capabilities().items())


def _xdo(*args):
    """调一次 xdotool，返回 stdout 文本（X11 后端实现）。"""
    from system.backend.x11 import _xdo as _impl
    return _impl(*args)


def available():
    return bool(当前后端().键鼠可用())


_T_CMD = 8        # 单条 gdbus/busctl/xdotool
_T_SHOT = 15      # 截图落盘

def screenshot(path=None):
    """截一张图：只走系统截图录屏工具，不回退到别的截图工具。"""
    path, err = screenshot_dde(path)
    if path:
        return path, None
    return "", err or "截图失败"


def window_titles():
    """列出可见窗口的标题；按当前平台后端走。"""
    return 当前后端().窗口列表()


def active_title():
    """当前最前端窗口的标题。"""
    return 当前后端().当前窗口()


def active_geometry():
    """当前窗口的 (x, y, w, h)；拿不到返回 None。"""
    return 当前后端().当前窗口几何()


def focus_window(name):
    """把标题包含 name 的窗口提到最前。"""
    name = str(name or "").strip()
    if not name:
        return False
    if name.lower() in active_title().lower():
        return True
    return 当前后端().聚焦窗口(name)


def idle_seconds():
    """系统空闲秒数；判定不了返回 None。"""
    return 当前后端().空闲秒数()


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
    """关掉标题包含 name 的窗口：发关闭请求，让它自己走退出流程。

    关闭要时间，所以轮询确认（最多等 wait 秒），别 1 秒没消失就报失败。
    """
    name = str(name or "").strip()
    if not name:
        return False
    return 当前后端().关闭窗口(name, wait)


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
    elif not 当前后端().键鼠可用():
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
    path = os.path.expanduser(str(cfg_get("动作路线.paths.downloads")))
    if path and not os.path.isabs(path):
        path = os.path.join(_机器根(), path)
    return path or _媒体目录("downloads")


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

    先问本机 MCP 平台有没有能执行命令的工具；有就交给它，调用失败直接报错，
    不改走本地 bash；没配 MCP 能力才走本地 bash。
    """
    cap = int(cfg_get("动作路线.shell.max_output"))
    from system.capability_bridge import capability
    try:
        remote = capability("run_command", cmd=cmd)
    except Exception as e:
        return "命令没跑：%s" % e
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
    from system.desktop_capability import screenshot as dde_shot
    got, err = dde_shot(path)              # 系统截图录屏，唯一实现
    if got:
        return got, None
    return "", err or "截图失败"


def find_app(query):
    """按名字找客户端（先精确后模糊）。

    清单归 网络梗库 插件（自动扫 .desktop），这里走能力表取。
    """
    keyword = str(query or "").strip().lower()
    if not keyword:
        return None
    apps = []
    try:
        from system.env import 取能力
        f = 取能力("冲浪.本机软件")
        if f:
            apps = f() or []
    except Exception:                             # noqa: BLE001
        apps = []
    for app in apps:
        if keyword == str(app.get("name") or "").lower():
            return app
    for app in apps:
        name = str(app.get("name") or "").lower()
        if keyword in name or name in keyword:
            return app
    return None


_LAUNCH_OK = "成功"      # uos-mcp 的 launch_app 成功时返回「成功启动应用 X」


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
    """打开软件：先问 MCP 平台能不能开（跨系统复用现成能力）；
    有平台能力但调用失败就直接报错，不改走本地启动。local_only=True 时直接本地开。

    第三个返回值 launched：这次是不是「真的由我们启动的」——
    本来就在运行的（只是切到前台）回 False，调用方据此决定收尾要不要关它。
    """
    app = find_app(query)
    if app_running(app):                          # 进程在 → 切一下前台就算了，别再开一个
        focus_window_of(app)
        log("[桌面] 「%s」进程已经在跑，不再重复启动" % str(app.get("name") or ""))
        return app, None, False
    if not local_only:
        from system.capability_bridge import capability
        desk = str((app or {}).get("desktop") or (app or {}).get("exec") or "")
        try:
            remote = capability("open_app", app=desk or str(query))
        except Exception as e:
            return None, "外部平台执行失败：%s" % e, False
        if remote is not None:
            if _LAUNCH_OK in str(remote):
                log("[MCP] open_app 由外部平台执行：%s" % str(remote))
                return (app if app else {"name": query}), None, True
            return None, "外部平台没能打开：%s" % str(remote), False

    app = find_app(query)
    if not app:
        return None, "本机没找到「%s」这个客户端" % str(query), False
    if app_running(app):                          # 平台那一下可能已经把它拉起来了
        focus_window_of(app)
        log("[桌面] 「%s」这会儿已经在跑，不再重复启动" % str(app.get("name") or ""))
        return app, None, False
    # 本机扫描清单的 exec 是空串（只有 .desktop 名）：拼出「 >/dev/null」空命令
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
    except ValueError as e:
        return None, "「%s」的入口命令解析失败：%s" % (str(app.get("name") or query), e), False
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


#### 三、系统设置与日程（Deepin/UOS 后端实现，此处只做兼容转发）####

def _dde():
    from system.backend import deepin
    return deepin


def _gdbus(*a, **k):
    return _dde()._gdbus(*a, **k)


def _get_prop(*a, **k):
    return _dde()._get_prop(*a, **k)


def _first(*a, **k):
    return _dde()._first(*a, **k)


def _which(cmd):
    return _dde()._which(cmd)


def _unwrap_string(gvariant):
    return _dde()._unwrap_string(gvariant)


def screenshot_dde(path=None):
    return _dde().screenshot_dde(path)


def appearance():
    return _dde().appearance()


def set_appearance(kind, value):
    return _dde().set_appearance(kind, value)


def _sink_path():
    return _dde()._sink_path()


def audio():
    return _dde().audio()


def set_volume(value):
    return _dde().set_volume(value)


def set_mute(on=True):
    return _dde().set_mute(on)


def brightness():
    return _dde().brightness()


def set_brightness(value, monitor=None):
    return _dde().set_brightness(value, monitor)


def notify(title, body="", timeout_ms=5000):
    return _dde().notify(title, body, timeout_ms)


def power():
    return _dde().power()


def usage():
    return _dde().usage()


def schedules(date=None):
    return _dde().schedules(date)


def reminders(limit=5):
    return _dde().reminders(limit)


def summary():
    return _dde().summary()
