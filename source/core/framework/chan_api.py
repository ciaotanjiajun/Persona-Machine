"""通道能力注入点：启动入口装配时写入，框架内只读。

依赖倒置：运行状态/群聊等核心模块不 import 通道，只从这里取已注入的函数。
"""

通道接口 = {}
_通道接口 = 通道接口       # 兼容旧名（同一对象，注入后所有模块可见）


def 绑定通道接口(**接口):
    """启动入口注入通道能力：onebot_api / send_text / input_status / do_random_poke。"""
    通道接口.update({str(k): v for k, v in 接口.items() if v is not None})
