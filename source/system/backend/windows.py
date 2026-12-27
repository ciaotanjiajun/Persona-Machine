"""Windows 后端：窗口/空闲走 win32 实现，其余未实现能力按不可用报告。"""

from system.interface import 系统后端


class Windows后端(系统后端):
    名称 = "windows"

    def _桌面(self):
        from system.backend import win32
        return win32

    def 能力表(self):
        cap = {"输入": "不可用", "截图": "不可用"}
        cap.update(self._桌面().能力表())
        return cap

    def 键鼠可用(self):
        return False
