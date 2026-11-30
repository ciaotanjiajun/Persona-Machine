"""聊天侧的指令层：解析「开个软件 / 截个图」这类话，交给桌面自动化执行。

真正的动手能力在 系统/桌面能力，这里只管把自然语言翻成动作。
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from 系统 import 桌面能力 as gui

from 系统.桌面能力 import (find_app, run_shell, shell_needs_confirm,
                                take_screenshot)

from 核心.框架.运行状态 import (CFG, HELP_STATE, SHELL_ALIASES, SHELL_PENDING,
                           cfg_get, log, )

ASK_HELP = (
    "你操作电脑时被「%s」挡住了（你刚打开的是「%s」），需要老主顾本人来弄。%s用一句傲娇求助，句子里必须点出你开的是什么软件，别客气。"
)

ASK_HELP_AGAIN = (
    "%s\n"
    "（务必把「%s」这个名字说出来）"
)

def _voice(instruction, max_tokens=40):
    """让她自己说一句；模型写不出来就返回空串（绝不念稿）。"""
    try:
        from 核心.框架.能力 import 取能力
        compose = 取能力("情绪.compose", lambda *a, **k: '')        # 延迟导入，避免循环
        return (compose(instruction, max_tokens=max_tokens) or "").strip()
    except Exception:                               # noqa: BLE001
        return ""


def handle_shell(text, key, mtype, target_id):
    sh = cfg_get("动作路线.shell")
    if not sh["enable"]:
        return False, None
    low = text.strip().lower()
    if low in ("y", "yes", "确认", "是") and key in SHELL_PENDING:
        entry = SHELL_PENDING.pop(key)
        if time.time() - entry["ts"] > float(sh["confirm_ttl"] or 90):
            return True, _voice("主人刚才让你跑一条要确认的命令，但他回得太慢，"
                                "九十秒已经过了。用一句话说这次不算、让他重说一遍。")
        return True, run_shell(entry["cmd"])
    prefix = sh["prefix"]
    cmd = None
    if text.strip().startswith(prefix):
        cmd = text.strip()[len(prefix):].strip()
    elif text.strip() in SHELL_ALIASES:
        cmd = text.strip()
    if not cmd:
        return False, None
    if cmd in SHELL_ALIASES:
        cmd = SHELL_ALIASES[cmd]
    if not cmd:
        return True, _voice("主人发了指令但没说要跑什么。用一句话让他说清楚。")
    if cmd == "__screenshot__":
        path, err = take_screenshot()
        if err:
            return True, _voice("你想给主人截图，但没截成，原因是「%s」。"
                                "用一句话告诉他。" % err)
        from 通道.消息通道 import send_image              # 延迟导入，避免循环依赖
        发出, 原因 = send_image(mtype, target_id, path)
        if not 发出:
            return True, _voice("你截了屏但**图没发出去**（%s）。"
                                "用一句话告诉他图传不上来，别说发好了。" % 原因)
        return True, _voice("你刚给主人截了屏，图已经发过去了。"
                            "用一句话让他自己看。")
    if shell_needs_confirm(cmd):
        SHELL_PENDING[key] = {"cmd": cmd, "ts": time.time()}
        line = _voice("主人让你跑的这条命令有点狠，得他本人点头你才敢跑："
                      "要他回 y 确认，九十秒内有效。用一句话说清楚。")
        if not line:
            log("[指令] 确认提示没写出来，只把命令原文发出去")
        return True, (line + "\n" + cmd) if line else cmd
    return True, run_shell(cmd)

def gui_action(fn, *args, **kwargs):
    """统一包装 GUI 操作，把安全异常翻译成人话。"""
    if HELP_STATE.get("suspended"):
        return "上次求助还没解决，先不动鼠标"
    try:
        fn(*args, **kwargs)
        return None
    except RuntimeError as e:
        msg = str(e)
        if msg.startswith("LOGIN_WINDOW:"):
            gui_help(msg.split(":", 1)[1])
            return "遇到登录/验证窗口，已停手并求助主人"
        if msg == "USER_BUSY":
            return "主人正在用电脑，先不动鼠标"
        if msg == "FAILSAFE":
            return "鼠标在左上角安全区，已停止操作"
        return "操作失败：%s" % msg
    except Exception as e:              # noqa: BLE001
        return "操作失败：%s" % e

def _look_at(path):
    """求助前先看清楚屏幕上是什么，再说给主人听。

    截图只发不看是这套流程以前的窟窿：图发出去了，画面内容一个字也没进她的上下文，
    于是被问「你自己截的图上不是迅雷吗」时她真的没得可答。这里先看图模型说一句，
    不行再用本机 OCR 兜底（缺 tesseract 也不会崩）。
    """
    seen = ""
    try:
        from 核心.框架.媒体处理 import describe_image
        from 核心.框架.媒体处理 import shot_enabled as _desc_enabled
        if _desc_enabled():
            seen = describe_image(path) or ""
    except (Exception, SystemExit):                 # noqa: BLE001
        seen = ""
    if not seen:
        try:
            seen = gui.ocr_text(path, max_chars=200) or ""
        except (Exception, SystemExit):             # noqa: BLE001
            seen = ""
    return str(seen).strip()


def gui_help(reason, need=True, app=""):
    """GUI 被登录/验证挡住时：截图 + 看清画面 + 傲娇求助。

    app 是这次被挡住的软件名（调用方知道就传）。它和画面里认出来的字一起
    记进 HELP_STATE，聊天提示词会用上——她得知道自己刚才在开哪个软件。
    """
    from 通道.消息通道 import send_image, send_text      # 延迟导入，避免循环依赖
    owner = str(cfg_get("owners")[0])
    path, err = gui.screenshot()
    seen = ""
    if path:
        发出, _为什么 = send_image("private", owner, path)
        if not 发出:
            log("[求助] 截图没发出去：%s" % _为什么)
        seen = _look_at(path)                         # 先看清楚，再开口
        if seen:
            log("[求助] 画面上认出来：%s" % seen)
    label = str(app or "").strip()
    from 核心.框架.能力 import 取能力
    compose = 取能力("情绪.compose", lambda *a, **k: '')            # 延迟导入，避免循环
    base = ASK_HELP % (reason or "登录/验证窗口", label or "一个软件",
                       ("你看到的画面上写着：%s。" % seen) if seen else "")
    tip = compose(base, max_tokens=800)
    if label and tip and label not in tip:            # 模型把软件名漏了，再要一次
        again = compose(ASK_HELP_AGAIN % (base, label), max_tokens=800)
        tip = again or tip
    if tip:
        send_text("private", owner, tip)
    else:
        log("[求助] 求助文案没写出来，只发了截图")
    HELP_STATE.update(suspended=True, ts=time.time(), last_msg=time.time(),
                      reason=(reason or "登录/验证窗口"), app=label, seen=seen)
    log("[求助] 已向 %s 求助：%s" % (owner, reason or "登录/验证窗口"))
    return True

SITE_APP_MAP = [
    (("bilibili", "b23.tv", "b站", "哔哩哔哩"), ("哔哩哔哩",)),
    (("youtube", "油管", "ytb"), ("哔哩哔哩",)),
    (("douyin", "抖音", "tiktok"), ("抖音", "快手")),
    (("kuaishou", "快手"), ("快手",)),
    (("xiaohongshu", "小红书", "xhslink"), ("小红书",)),
    (("weibo", "微博"), ("微博",)),
    (("iqiyi", "爱奇艺"), ("爱奇艺",)),
    (("youku", "优酷"), ("优酷",)),
    (("v.qq.com", "腾讯视频"), ("腾讯视频",)),
    (("music.163", "网易云"), ("网易云音乐",)),
    (("y.qq.com", "qq音乐"), ("QQ音乐",)),
    (("zhihu", "知乎"), ("知乎",)),
]

BROWSER_HINT = ("http://", "https://", "www.", "浏览器", "browser", "网页版", "网页",
                "chrome", "firefox", "edge")

def local_client_for(target):
    """把站点/网址翻译成本机对应客户端；没有就返回 None。"""
    q = str(target or "").lower()
    if not q:
        return None
    for keys, names in SITE_APP_MAP:
        if any(k in q for k in keys):
            for n in names:
                app = find_app(n)
                if app:
                    return app
            return None
    return find_app(target)

def is_browser_intent(action, target):
    """这次动作是不是在开浏览器 / 网页版。"""
    if str(action or "").lower() in ("open_url", "browser", "open_browser"):
        return True
    t = str(target or "").lower()
    return any(w in t for w in BROWSER_HINT)

# ---------------------------------------------------------------- 指令菜单
# 一份表管展示：名字、别名、emoji、一句话说明。分发逻辑不在这里（在对话大脑），
# 这里只管「怎么说才好看、能一眼找到」。

COMMANDS = (
    ("📊", "状态", "此刻在做什么"),
    ("📈", "上下文", "用了多少字"),
    ("🧠", "记忆", "记得你的事"),
    ("📖", "日记", "看她的日记"),
    ("✍️", "写日记", "现在写一篇"),
    ("📅", "日程", "今天的安排"),
    ("🔄", "换日程", "重排今天的"),
    ("📚", "她的私梗", "她自己攒的梗"),
    ("📥", "更新梗库", "重下词库并复核私梗"),
    ("💰", "余额", "额度还剩多少"),
    ("🧾", "充值", "拿充值链接"),
    ("♻️", "重置对话", "清空这段记忆"),
    ("💻", "系统命令", "在本机执行"),
    ("❓", "菜单", "就是这张表"),
)


def _w(text):
    """按显示宽度算：中文/全角算 2，英文数字算 1。"""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in str(text))


def menu_text():
    """指令菜单：一列到底，不带第三列说明。

    QQ 聊天窗口不是等宽字体，气泡也窄；用空格去凑三列必然歪，说明又会折行顶格。
    所以这里只留「emoji 中文名 · 命令」，每行都短，一行一个，看着就齐。
    """
    try:
        from 核心.框架.运行状态 import persona_name
        who = persona_name() or "她"
    except Exception:                             # noqa: BLE001
        who = "她"
    lines = ["🎀 %s的指令" % who, ""]
    for emoji, name, desc in COMMANDS:
        lines.append("%s %s — %s" % (emoji, name, desc))
    return "\n".join(lines)


def title(emoji, name, extra=""):
    """每条指令回复的抬头，就一行「emoji 名字 · 备注」。

    以前后面还跟一条横线，可 QQ 里那行横线的宽度是按字体算的，
    补不齐就会断成两截，看着像两条——干脆不要线。
    """
    head = "%s %s" % (emoji, name)
    if extra:
        head += " · " + str(extra)
    return head
