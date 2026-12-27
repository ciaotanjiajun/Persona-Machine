"""系统层与宿主的边界：配置读取、日志、数据根由上层注入。

系统层不反向 import 核心框架；没注入时退回到惰性导入（插件宿主/测试直接调时兜底）。
"""

_配置读取 = None
_日志 = None
_根 = None


def 挂载(配置读取=None, 日志=None, 根=None):
    global _配置读取, _日志, _根
    if 配置读取 is not None:
        _配置读取 = 配置读取
    if 日志 is not None:
        _日志 = 日志
    if 根 is not None:
        _根 = 根


def 配置(path):
    global _配置读取
    if _配置读取 is None:
        from core.framework.config import cfg_get as _g
        _配置读取 = _g
    return _配置读取(path)


def 日志(msg):
    global _日志
    if _日志 is None:
        try:
            from core.framework.logger import log as _l
            _日志 = _l
        except Exception:
            _日志 = lambda m: print(m, flush=True)
    return _日志(msg)


def 根():
    global _根
    if _根 is None:
        try:
            from core.framework.path import 机器根 as _r
            _根 = _r
        except Exception:
            import os
            _根 = os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))))
    return _根


_媒体目录 = None
_取能力 = None


def 挂载媒体目录(func=None):
    global _媒体目录
    if func is not None:
        _媒体目录 = func


def 挂载能力表(func=None):
    global _取能力
    if func is not None:
        _取能力 = func


def 媒体目录(kind):
    if _媒体目录 is not None:
        return _媒体目录(kind)
    from core.framework.runtime_state import media_dir
    return media_dir(kind)


def 取能力(name):
    if _取能力 is not None:
        return _取能力(name)
    from core.framework.capability import 取能力 as _q
    return _q(name)
