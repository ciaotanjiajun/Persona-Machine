"""线程局部的运行上下文：当前正在替哪个号、哪个平台干活。

只保存线程局部变量，不依赖配置和其他模块。
"""


import threading


_当前 = threading.local()

def 设当前号(号):
    旧 = getattr(_当前, "v", "")
    _当前.v = str(号 or "")
    return 旧

def 当前号():
    return str(getattr(_当前, "v", "") or "")

def 设平台(名):
    """这一条线程现在说的是哪个平台的话（QQ / 哔哩哔哩）。

    跟「当前号」一个道理：一个进程伺候一个人格、好几个号、好几个平台，
    而 log() 是没有参数的 —— 44 处调用点不该各带一个「我是哪个平台」。
    由入口（协议端投递 / B 站动作）在进来时设一次，出去复原。
    """
    旧 = getattr(_当前, "p", "")
    _当前.p = str(名 or "")
    return 旧

def 平台():
    return str(getattr(_当前, "p", "") or "")
