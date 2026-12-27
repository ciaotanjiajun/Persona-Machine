"""B站/抖音共用的每日配额记账本。

两家的「今天做了几次、上限多少、换天清零、一行摘要」整段都一样，
只有状态文件、配置路径、默认上限、摘要里的叫法不同 —— 全部作参数收进来。
明细账（B站的「互动/看过」、抖音的「记录」）格式各家不同，留在各通道自己写，
这里只管计数、换天、读写盘。

⚠ 公开动作（评论/动态/私信/分享）全走上限，宁可少不可多。
"""

import threading
import time

from core.framework.runtime_state import cfg_get, log, yaml_dump, yaml_load


class 每日配额:
    def __init__(self, 状态路径, 默认上限, 配置路径, 摘要前缀,
                 显示名=None, 标签=""):
        self.状态路径 = 状态路径
        self.默认上限 = dict(默认上限)
        self.配置路径 = 配置路径          # 如 "生活现场.auto.bili.上限"
        self.摘要前缀 = 摘要前缀          # 如 "今天在 B 站："
        self.显示名 = dict(显示名 or {})   # 计数键 → 摘要里的叫法
        self.标签 = 标签                  # 日志前缀，如 "B站"
        self.锁 = threading.Lock()

    # ---------------------------------------------------------- 读写盘
    def 读(self):
        """读状态；换天就清今日计数（别的记录留着）。"""
        文 = yaml_load(self.状态路径, {}) or {}
        文.setdefault("今日", {})
        文.setdefault("日期", "")
        日 = time.strftime("%Y-%m-%d")
        if 文.get("日期") != 日:
            文["日期"] = 日
            文["今日"] = {}
        return 文

    def 存(self, 文):
        try:
            yaml_dump(self.状态路径, 文)
        except Exception as e:                            # noqa: BLE001
            log("[%s] 状态写盘失败：%s" % (self.标签, e))

    # ---------------------------------------------------------- 配额
    def 上限(self, 类):
        """这一类今天最多做几次。配置只允许改已知的类，不认的键丢掉。"""
        限 = dict(self.默认上限)
        try:
            配 = cfg_get(self.配置路径) or {}
        except Exception:                                  # noqa: BLE001
            配 = {}
        if isinstance(配, dict):
            for k, v in 配.items():
                try:
                    if k in 限:
                        限[k] = int(v)
                except (TypeError, ValueError):
                    pass
        return int(限.get(类, 0) or 0)

    def 今日次数(self, 类):
        return int((self.读().get("今日") or {}).get(类, 0) or 0)

    def 还剩(self, 类):
        return max(0, self.上限(类) - self.今日次数(类))

    def 记一笔(self, 类, 明细键=None, 明细=None):
        """记一次。明细键/明细给了就追加到对应明细列表（留最近 200 条）。"""
        with self.锁:
            文 = self.读()
            今 = 文.setdefault("今日", {})
            今[类] = int(今.get(类) or 0) + 1
            if 明细键 and 明细:
                文.setdefault(明细键, [])
                文[明细键] = (文[明细键] + [明细])[-200:]
            self.存(文)

    def 今日摘要(self):
        """一行「今天做了什么」，给提示词/心境用。"""
        今 = self.读().get("今日") or {}
        段 = ["%s %d" % (self.显示名.get(k, k), v)
              for k, v in 今.items() if int(v or 0)]
        return (self.摘要前缀 + "、".join(段)) if 段 else ""
