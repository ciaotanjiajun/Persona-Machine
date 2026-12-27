"""系统后端工厂：按当前运行平台选择唯一实现，并统一提供能力查询。"""

import sys

_后端 = None


def 选择后端():
    平台 = sys.platform
    if 平台.startswith("win"):
        from system.backend.windows import Windows后端
        return Windows后端()
    if 平台 == "darwin":
        from system.backend.macos import Mac后端
        return Mac后端()
    from system.backend.linux import Linux后端
    return Linux后端()


def 当前后端():
    global _后端
    if _后端 is None:
        _后端 = 选择后端()
    return _后端


def 设后端(后端):
    global _后端
    _后端 = 后端
