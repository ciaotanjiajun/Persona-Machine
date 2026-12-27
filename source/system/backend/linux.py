"""Linux/X11 后端：窗口/空闲走 x11 实现，截图/输入委托 系统.桌面能力，进程与主机信息走 /proc。"""

import os

from system.interface import 系统后端


class Linux后端(系统后端):
    名称 = "linux"

    def _桌面(self):
        from system.backend import x11
        return x11

    def _impl(self):
        from system import desktop_capability as 桌面能力
        return 桌面能力

    def 能力表(self):
        try:
            cap = self._impl().输入截图能力()
        except Exception:
            cap = {"输入": "不可用", "截图": "不可用"}
        cap.update(self._桌面().能力表())
        return {"输入": cap.get("输入", "不可用"),
                "窗口": cap.get("窗口", "不可用"),
                "截图": cap.get("截图", "不可用"),
                "空闲": cap.get("空闲", "不可用")}

    def 截图(self, path=None):
        return self._impl().screenshot(path)

    def 键鼠可用(self):
        return self.能力表().get("输入", "不可用") != "不可用"

    def 进程内存(self, pid):
        """这个进程实际占了多少物理内存「字节」。读不到就 None，不瞎猜。"""
        try:
            with open("/proc/%d/status" % int(pid), encoding="utf-8", errors="replace") as f:
                for 行 in f:
                    if 行.startswith("VmRSS:"):
                        return int(行.split()[1]) * 1024
        except (OSError, ValueError, TypeError):
            return None
        return None

    def 进程年龄(self, pid):
        """活了多久「秒」。从 /proc 的 starttime 算，比解析服务管理器的时间戳稳。"""
        try:
            钟 = os.sysconf("SC_CLK_TCK")
            with open("/proc/%d/stat" % int(pid), encoding="utf-8", errors="replace") as f:
                段 = f.read().rsplit(")", 1)[1].split()
            起始 = float(段[19]) / 钟
            with open("/proc/uptime", encoding="utf-8") as f:
                开机 = float(f.read().split()[0])
            return max(0, int(开机 - 起始))
        except (OSError, ValueError, IndexError, TypeError):
            return None

    def 进程活(self, pid):
        try:
            pid = int(pid or 0)
            if pid <= 0:
                return False
            os.kill(pid, 0)
            return os.path.isdir("/proc/%d" % pid)
        except (OSError, ValueError, TypeError):
            return False

    def 命令行(self, pid):
        try:
            with open("/proc/%d/cmdline" % int(pid), "rb") as f:
                return [x.decode("utf-8", "replace") for x in f.read().split(b"\0") if x]
        except OSError:
            return []

    def 本机概况(self):
        """内存总量/可用、负载、开机多久 —— 概览页顶上那排用。"""
        出 = {"内存总量": None, "内存可用": None, "负载": None, "开机": None}
        try:
            with open("/proc/meminfo", encoding="utf-8") as f:
                for 行 in f:
                    if 行.startswith("MemTotal:"):
                        出["内存总量"] = int(行.split()[1]) * 1024
                    elif 行.startswith("MemAvailable:"):
                        出["内存可用"] = int(行.split()[1]) * 1024
                    if 出["内存总量"] and 出["内存可用"]:
                        break
        except (OSError, ValueError):
            pass
        try:
            出["负载"] = [round(x, 2) for x in os.getloadavg()]
        except OSError:
            pass
        try:
            with open("/proc/uptime", encoding="utf-8") as f:
                出["开机"] = int(float(f.read().split()[0]))
        except (OSError, ValueError):
            pass
        return 出
