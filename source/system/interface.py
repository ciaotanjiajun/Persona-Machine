"""系统平台抽象接口：业务层只认这里的后端接口和能力名，不直接依赖具体实现。

能力不可用统一返回 False / 空值 / None，不抛平台细节异常。
"""

import os
import shutil
import tempfile
import webbrowser


class 系统后端:
    名称 = "base"

    def _桌面(self):
        """子类返回本平台的窗口/空闲实现模块（x11 / win32 / apple）。"""
        raise NotImplementedError

    def 能力表(self):
        return {"输入": "不可用", "窗口": "不可用", "截图": "不可用", "空闲": "不可用"}

    def 支持(self, 能力):
        return self.能力表().get(能力, "不可用") != "不可用"

    def 截图(self, path=None):
        raise NotImplementedError

    def 窗口列表(self):
        try:
            return self._桌面().window_titles()
        except Exception:
            return []

    def 当前窗口(self):
        try:
            return self._桌面().active_title()
        except Exception:
            return ""

    def 当前窗口几何(self):
        try:
            return self._桌面().active_geometry()
        except Exception:
            return None

    def 聚焦窗口(self, name):
        try:
            return bool(self._桌面().focus_window(name))
        except Exception:
            return False

    def 关闭窗口(self, name, wait=6.0):
        try:
            return bool(self._桌面().close_window(name, wait))
        except Exception:
            return False

    def 空闲秒数(self):
        try:
            return self._桌面().idle_seconds()
        except Exception:
            return None

    def 键鼠可用(self):
        return False

    # ---- 进程与本机概况（控制台等只读调用）----
    def 进程内存(self, pid):
        return None

    def 进程年龄(self, pid):
        return None

    def 进程活(self, pid):
        try:
            pid = int(pid or 0)
            if pid <= 0:
                return False
            os.kill(pid, 0)
            return True
        except (OSError, ValueError, TypeError):
            return False

    def 命令行(self, pid):
        return []

    def 本机概况(self):
        return {"内存总量": None, "内存可用": None, "负载": None, "开机": None}

    # ---- 跨平台通用操作：业务层只调这里，不直接写 xdg-open / /tmp / curl ----
    def 打开网页(self, url):
        """跨平台打开浏览器。Linux 上 webbrowser 走 xdg-open，Win/macOS 走各自默认浏览器。"""
        try:
            return webbrowser.open(url)
        except Exception:                                     # noqa: BLE001
            return False

    def 外部命令(self, 名):
        """外部命令在不在 PATH 上；不在就返回空串，调用方据此降级，不硬崩。"""
        return shutil.which(名) or ""

    def 临时目录(self):
        """跨平台临时目录（Linux /tmp、Windows %TEMP%、macOS /var/folders/...）。"""
        return tempfile.gettempdir()

    def 终端命令描述(self):
        """给 run_command 工具的业务描述（系统相关措辞只在这里）。"""
        return "在这台电脑上执行一条命令"

    def agent命令提示(self, downloads_dir=""):
        """给 agent 的「怎么操作这台电脑」提示词片段。

        基类给跨平台通用版；Linux 后端覆盖成它自己那套（xdg-open / pgrep / 本机客户端），
        Win/macOS 不写死 Linux 命令，避免教模型去调不存在的程序。
        """
        return ("\n\n【能操作这台电脑】你能直接在这台电脑上跑命令。"
                "对方让你开程序、搜东西、查状态、看文件时，先调 run_command 真的去做，"
                "拿到结果再说一句人话；别只说「好的我去看看」，也别凭猜测回答电脑上的事。"
                "做不到就说做不到，不要编。"
                "开网页用系统默认浏览器（run_command 里按当前系统打开），"
                "命令失败就换一种方式再试，最多试两种。\n"
                "开完程序后顺手截图发给对方确认（用 screenshot 工具），别只说「打开了」。"
                + ("对方的文件一般放在 %s ，找文件先看这里，存文件也存这里。" % downloads_dir
                   if downloads_dir else ""))
