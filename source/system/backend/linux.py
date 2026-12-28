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

    def 终端命令描述(self):
        return "在这台 Linux 电脑上执行一条 bash 命令"

    def agent命令提示(self, downloads_dir=""):
        """这台 Linux 机器专属的操作提示 —— 只放在 Linux 后端，换机器改这一处。"""
        return ("\n\n【能操作这台电脑】你能直接在这台 Linux 机器上跑命令。"
                "对方让你开程序、搜东西、查状态、改设置、看文件时，"
                "先调 run_command 真的去做，拿到结果再说一句人话。"
                "别只说「好的我去看看」这种空话，也别凭猜测回答电脑上的事。"
                "做不到就说做不到，不要编。"
                "开网页/搜索统一用 xdg-open，例如 xdg-open \"https://www.bilibili.com\"、"
                "xdg-open \"https://www.bing.com/search?q=关键词\"（关键词 URL 编码）。"
                "打开本机客户端直接跑它的可执行文件，例如哔哩哔哩："
                "/opt/apps/io.github.msojocs.bilibili/files/bin/bin/bilibili、"
                "钉钉：/opt/apps/com.alibabainc.dingtalk/files/Elevator.sh（末尾加 & 后台运行）。"
                "**不要用 bilibili:// 这类自定义协议**，本机没注册，必然失败。"
                "命令失败就换一种方式再试，最多试两种，别反复瞎试。\n"
                "开完程序后顺手截图发给对方确认（用 screenshot 工具），别只说「打开了」。"
                "对方追问「开了吗 / 成功了吗 / 刚才那个怎么样了」时，"
                "**不要搜索**：先用 run_command 查进程（pgrep）或截图确认，再回答。"
                "对方的文件一般放在 %s ，找文件先看这里，存文件也存这里。" % downloads_dir)
