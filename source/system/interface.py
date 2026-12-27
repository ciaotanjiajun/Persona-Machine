"""系统平台抽象接口：业务层只认这里的后端接口和能力名，不直接依赖具体实现。

能力不可用统一返回 False / 空值 / None，不抛平台细节异常。
"""

import os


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
