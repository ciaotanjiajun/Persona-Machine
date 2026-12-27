"""状态卡读取：按 (mtime, size) 缓存的 YAML 读取，供服务.py 与端点编辑.py 共用。

从 服务.py 抽出；_状态缓存 必须是同一个字典对象，这样端点写完后 pop 失效，
服务.py 的读状态立刻读到新内容。
"""

import os


_状态缓存 = {}


def 读状态(路径, 默认=None):
    """读状态卡：按 (mtime, size) 缓存 —— 记忆卡 500KB，没必要每 3 秒重解析一遍。

    优先 PyYAML（C 加载器），没装才退 ruamel（纯 Python，一张卡 20ms，卡一多就卡）。
    """
    默认 = 默认 if 默认 is not None else {}
    try:
        st = os.stat(路径)
    except OSError:
        return 默认
    键 = (st.st_mtime_ns, st.st_size)
    中 = _状态缓存.get(路径)
    if 中 and 中[0] == 键:
        return 中[1]
    try:
        import yaml as _y
        # safe_load 默认走纯 Python SafeLoader（900KB 记忆卡 ~0.5s）；
        # 装了 libyaml 就用 C 加载器，其余逻辑不变。
        with open(路径, encoding="utf-8") as f:
            Loader = getattr(_y, "CSafeLoader", None)
            if Loader is not None:
                值 = _y.load(f, Loader=Loader)
            else:
                值 = _y.safe_load(f)
    except Exception:  # noqa: BLE001
        try:
            from ruamel.yaml import YAML
            with open(路径, encoding="utf-8") as f:
                值 = YAML(typ="safe").load(f)
        except Exception:  # noqa: BLE001
            return 默认
    if 值 is None:
        值 = 默认
    _状态缓存[路径] = (键, 值)
    return 值
