"""本机/直连 HTTP 的唯一定义：不走系统代理。

桌面环境下 http_proxy 常被写成 http://127.0.0.1:xxxx，而 Python 的 no_proxy
又不认 127.0.0.0/8 这种写法 —— 回环请求会被塞进代理回 502。所有直连请求共用这里。
"""

import urllib.request

直连 = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def 直连_opener(*handlers):
    """带额外 handler 的直连 opener（例如限定 IPv4 的 HTTPSHandler）。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), *handlers)
