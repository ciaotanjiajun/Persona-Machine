"""参数页文本级 YAML 编辑：保留注释、缩进与顺序的行式读写。

从 服务.py 抽出：这是机器人控制台参数保存的核心规则——人一条条挑出来的 yaml，
注释本身就是说明，不能被重排，所以只扫出每个「键: 标量值」的行号替换值段，
写前备份、写完重扫核对，对不上整份还原。改这里等于改参数页保存行为，务必回归。
"""

import json
import os
import time


def _备份根():
    """Bot根/备份 —— 与 服务.py 同源，不反向 import 服务.py（避免循环与副作用）。"""
    服务端 = os.path.dirname(os.path.abspath(__file__))
    本层 = os.path.dirname(服务端)
    src根 = os.path.dirname(本层)
    机器根 = os.path.dirname(src根)
    Bot根 = os.path.dirname(机器根)
    return os.path.join(Bot根, "backup")


def _去注释(值):
    """切掉行尾注释：`auto   # 主对话` → ('auto', '   # 主对话')。"""
    引 = ""
    i = 0
    while i < len(值):
        字 = 值[i]
        if 引 == '"':
            if 字 == "\\":
                i += 2          # 双引号里 \" 是转义，别当成收尾
                continue
            if 字 == 引:
                引 = ""
        elif 引 == "'":
            if 字 == "'" and i + 1 < len(值) and 值[i + 1] == "'":
                i += 2          # 单引号里 '' 是转义
                continue
            if 字 == 引:
                引 = ""
        elif 字 in "\"'":
            引 = 字
        elif 字 == "#" and (i == 0 or 值[i - 1] in " \t"):
            前 = 值[:i]
            值部 = 前.rstrip()
            return 值部, 前[len(值部):] + 值[i:]
        i += 1
    return 值.rstrip(), ""


def _引号跨行(行们, 序, 值):
    """值以引号开头、本行却没合上（`modern_words: '……` 引号在后面的行才收）。

    YAML 允许单/双引号标量跨行 —— 行式解析只认第一行就只能拿到半截，
    编辑保存把半截盖上去、后半截留在原地，整份 yaml 就报废了。
    返回整段的结束行号（不含）；本行已合上或文件到头返回 None/末尾。
    """
    引 = 值[0]
    文, 行号 = 值, 序
    起 = 1                      # 首行跳过开头那个引号；续行从行首看
    while True:
        i = 起
        while i < len(文):
            字 = 文[i]
            合上 = False
            if 引 == "'":
                if 字 == "'":
                    if i + 1 < len(文) and 文[i + 1] == "'":
                        i += 2
                        continue
                    合上 = True
            elif 字 == "\\":
                i += 2
                continue
            elif 字 == '"':
                合上 = True
            if 合上:
                # 首行合上 = 不跨行（返回 None 走老路）；续行合上 = 整段到这行为止
                return None if 行号 == 序 else 行号 + 1
            i += 1
        行号 += 1
        起 = 0
        if 行号 >= len(行们):
            return 行号                             # 到文件尾都没合上：吞到底
        文 = 行们[行号]


def _类型(值):
    文 = 值.strip().strip("\"'")
    if 文 in ("true", "false", "yes", "no"):
        return "开关"
    if 文 == "":
        return "空"
    try:
        int(文)
        return "整数"
    except ValueError:
        pass
    try:
        float(文)
        return "小数"
    except ValueError:
        pass
    return "text"


def 扫参数(路径):
    """摊成 [字段]：开关 / 整数 / 小数 / 短文本 / 多行块 / 长文本 / 列表块。"""
    try:
        with open(路径, encoding="utf-8") as f:
            行们 = f.read().splitlines()
    except OSError:
        return []
    件 = []
    容器 = {}
    栈 = []
    列表缩进 = []
    块头 = None
    说明 = []
    for 序, 行 in enumerate(行们):
        去空 = 行.strip()
        缩进 = len(行) - len(行.lstrip(" \t"))
        if 块头 is not None:
            if not 去空 or 缩进 > 块头:
                continue
            块头 = None
        if not 去空:
            说明 = []
            continue
        if 去空.startswith("#"):
            说 = 去空.lstrip("#").strip()
            # 文件头那一行（`# 网络配置 | 自动维护：否 | …`）不是下一条的说明，别粘上去
            if "自动维护：" not in 说:
                说明.append(说)
            continue
        while 栈 and 栈[-1]["缩进"] >= 缩进:
            栈.pop()
        while 列表缩进 and 列表缩进[-1] >= 缩进:
            列表缩进.pop()
        if 去空.startswith("-"):
            列表缩进.append(缩进)
            说明 = []
            if 栈:
                父 = 容器.get(栈[-1]["path"])
                if 父:
                    父["有列表"] = True
            continue
        if 列表缩进:
            说明 = []
            continue
        if ":" not in 行:
            说明 = []
            continue
        键, _, 剩 = 行.strip().partition(":")
        键 = 键.strip()
        路径键 = ".".join([层["键"] for 层 in 栈] + [键])
        值, _尾 = _去注释(剩)
        值 = 值.strip()
        条 = {"path": 路径键, "键": 键, "层": len(栈), "行号": 序,
              "缩进": 缩进, "说明": " ".join(说明), "有列表": False}
        说明 = []
        if 值 == "" or 值.startswith("&") or 值.startswith("*"):
            容器[路径键] = 条
            栈.append({"缩进": 缩进, "键": 键, "path": 路径键})
            continue
        if 值 in ("[]", "{}"):
            条.update({"值": "", "类型": "列表", "只读": False, "空表": True,
                       "块首": 序, "块尾": 序 + 1})
            件.append(条)
            continue
        if len(值) > 1 and 值[0] in "|>" and set(值[1:]) <= set("-+0123456789") or 值 in ("|", ">"):
            内容 = []
            内容缩 = None
            尾 = 序 + 1
            while 尾 < len(行们):
                行2 = 行们[尾]
                if not 行2.strip():
                    内容.append("")
                    尾 += 1
                    continue
                缩2 = len(行2) - len(行2.lstrip(" \t"))
                if 缩2 <= 缩进:
                    break
                if 内容缩 is None:
                    内容缩 = 缩2
                内容.append(行2[内容缩:] if len(行2) > 内容缩 else "")
                尾 += 1
            while 内容 and not 内容[-1]:
                内容.pop()
            条.update({"值": "\n".join(内容), "类型": "多行", "只读": False,
                       "首行": 序 + 1, "尾行": 尾,
                       "内容缩": 内容缩 if 内容缩 is not None else 缩进 + 2})
            件.append(条)
            块头 = 缩进
            continue
        # 跨行引号标量：`键: '……` 引号到后面的行才合上。整段吞进来按长文本处理，
        # 记下尾行让 改参数 整段替换 —— 只认第一行的话，改一次就写坏整份 yaml。
        if 值[:1] in ("'", '"'):
            跨尾 = _引号跨行(行们, 序, 值)
            if 跨尾 is not None:
                原文 = "\n".join([值] + 行们[序 + 1:跨尾])
                try:
                    import yaml as _pyyaml
                    真 = _pyyaml.safe_load(原文)
                except Exception:  # noqa: BLE001
                    真 = 原文
                文 = str(真) if 真 is not None else ""
                条.update({"值": 文, "类型": "长文本", "只读": False, "全长": len(文),
                           "尾行": 跨尾})
                件.append(条)
                块头 = 缩进
                continue
        净 = 值.strip("\"'")
        类 = _类型(值)
        if 类 == "text" and (len(净) > 120 or "\\" in 净):
            真 = 净
            if 值[:1] in ("'", '"'):
                try:
                    import yaml as _pyyaml
                    真 = _pyyaml.safe_load(值)
                except Exception:  # noqa: BLE001
                    真 = 净
            条.update({"值": str(真), "类型": "长文本", "只读": False, "全长": len(str(真))})
            件.append(条)
            continue
        条.update({"值": 净, "类型": 类, "只读": False})
        件.append(条)
    for 路径键, 条 in 容器.items():
        if not 条["有列表"] or 路径键 in {x["path"] for x in 件}:
            continue
        首 = 条["行号"] + 1
        尾 = 首
        while 尾 < len(行们):
            行2 = 行们[尾]
            if 行2.strip() and (len(行2) - len(行2.lstrip(" \t"))) <= 条["缩进"]:
                break
            尾 += 1
        件.append({"path": 路径键, "键": 条["键"], "层": 条["层"], "行号": 条["行号"],
                   "缩进": 条["缩进"], "说明": 条["说明"],
                   "值": "\n".join(行们[首:尾]).rstrip(), "类型": "列表", "只读": False,
                   "块首": 首, "块尾": 尾, "空表": False})
    import yaml as _pyyaml
    for 条 in 件[:]:
        if 条["类型"] != "列表":
            continue
        try:
            值 = _pyyaml.safe_load(条["值"]) if 条["值"] else []
        except _pyyaml.YAMLError:
            continue
        if isinstance(值, list):
            条["条目"] = 值
        elif isinstance(值, dict) and any(x["path"].startswith(条["path"] + ".") for x in 件):
            件.remove(条)
    件.sort(key=lambda x: x["行号"])
    return 件


def _写成值(类型, 值):
    if 类型 == "开关":
        if isinstance(值, str):
            return "true" if 值.strip().lower() in ("true", "yes", "1", "开", "是") else "false"
        return "true" if 值 else "false"
    if 类型 in ("整数", "小数"):
        return str(值).strip()
    return str(值)


def _改参数(路径, 改动):
    """改动 = {路径: 新值}。逐处只动该动的那几行，注释和顺序一个字节不动。

    三件事保命：从下往上改（多行块会改行数）、写完重扫核对、对不上整份还原。
    找不到/只读的键不再静默丢——列进返回值的「跳过」，让前端如实回报。
    """
    with open(路径, encoding="utf-8") as f:
        原 = f.read()
    行们 = 原.splitlines()
    字段 = {字["path"]: 字 for 字 in 扫参数(路径)}
    任务 = []
    跳过 = []
    for 键路, 新值 in (改动 or {}).items():
        字 = 字段.get(键路)
        if not 字 or 字["只读"]:
            跳过.append(键路)          # 别静默丢：前端发了就要如实回「没存上」
            continue
        任务.append((字, 新值))
    任务.sort(key=lambda 对: -对[0]["行号"])
    改动过 = []
    for 字, 新值 in 任务:
        键路 = 字["path"]
        类 = 字["类型"]
        if 类 in ("整数", "小数"):
            try:
                int(str(新值).strip()) if 类 == "整数" else float(str(新值).strip())
            except (TypeError, ValueError):
                raise ValueError("%s 要一个%s，收到的是 %r"
                                 % (键路, "整数" if 类 == "整数" else "数字", 新值))
        if 类 == "多行":
            行们[字["首行"]:字["尾行"]] = [
                ((" " * int(字["内容缩"])) + 行 if 行.strip() else "")
                for 行 in str(新值).replace("\r\n", "\n").split("\n")]
            改动过.append((键路, str(新值).strip()))
            continue
        if 类 == "列表":
            import yaml as _pyyaml
            if isinstance(新值, list):
                新文本 = _pyyaml.safe_dump(新值, allow_unicode=True, sort_keys=False) if 新值 else ""
                前缀 = " " * (字["缩进"] + 2)
                新行们 = [前缀 + 行 for 行 in 新文本.splitlines()]
            elif isinstance(新值, str):
                新行们 = [x for x in 新值.replace("\r\n", "\n").split("\n") if x.strip()]
            else:
                raise ValueError("%s 需要列表" % 键路)
            头 = 行们[字["行号"]].partition(":")[0]
            试验 = 头 + ":\n" + "\n".join(新行们) if 新行们 else 头 + ": []"
            try:
                _pyyaml.safe_load(试验)
            except Exception as e:  # noqa: BLE001
                raise ValueError("%s 这段 yaml 不对，没写：%s"
                                 % (键路, str(e).splitlines()[0][:120]))
            if 字.get("空表") or not 新行们:
                _旧值, 尾注 = _去注释(行们[字["行号"]].partition(":")[2])
                首行 = 头 + (":" if 新行们 else ": []")
                if 尾注:
                    首行 += " " + 尾注.lstrip()
                行们[字["行号"]:字["块尾"]] = [首行] + 新行们
            else:
                行们[字["块首"]:字["块尾"]] = 新行们
            改动过.append((键路, "\n".join(新行们).strip()))
            continue
        if 类 == "长文本":
            新行 = 行们[字["行号"]].partition(":")[0] + ": " + json.dumps(
                str(新值), ensure_ascii=False)
            if 字.get("尾行") and 字["尾行"] > 字["行号"] + 1:
                行们[字["行号"]:字["尾行"]] = [新行]   # 跨行标量：整段换成一行
            else:
                行们[字["行号"]] = 新行
            改动过.append((键路, str(新值).strip()))
            continue
        行 = 行们[字["行号"]]
        旧值, 尾注 = _去注释(行.partition(":")[2])
        新文 = _写成值(类, 新值)
        if 类 in ("text", "空") and (not 新文 or any(c in 新文 for c in "#:")
                                    or 新文 != 新文.strip()
                                    or 新文[0] in "-[]{}&*!|>"):
            新文 = "'" + 新文.replace("'", "''") + "'"
        头 = 行.partition(":")[0] + ":"
        新行 = 头 + (" " + 新文 if 新文 else "")
        if 尾注:
            原列 = len(头) + len(旧值) + len(尾注) - len(尾注.lstrip())
            新行 += " " * max(1, 原列 - len(新行)) + 尾注.lstrip()
        行们[字["行号"]] = 新行
        改动过.append((键路, 新文.strip("'")))
    if not 改动过:
        return 0, 跳过
    新文全 = "\n".join(行们) + ("\n" if 原.endswith("\n") else "")
    if 新文全 == 原:
        return 0, 跳过

    def 还原(因为):
        with open(路径, "w", encoding="utf-8") as f:
            f.write(原)
        raise RuntimeError("改完核对不上，已整份还原：%s" % 因为)

    _备一份(路径, 原)
    with open(路径, "w", encoding="utf-8") as f:
        f.write(新文全)
    新字段 = {字["path"]: 字 for 字 in 扫参数(路径)}
    for 键路, 想要 in 改动过:
        实 = 新字段.get(键路)
        if 实 is None:
            还原("%s 改完就找不到了" % 键路)
        if str(实["值"]).strip() != str(想要).strip():
            还原("%s 想要 %r，落盘成了 %r" % (键路, str(想要)[:40], str(实["值"])[:40]))
    return len(改动过), 跳过


def _备一份(路径, 原):
    """改之前把原件塞进 备份/参数-<时间>/：人一条条挑的文件，改坏了得找得回来。"""
    备用 = os.path.join(_备份根(), "参数-%s" % time.strftime("%Y%m%d-%H%M%S"))
    try:
        os.makedirs(备用, exist_ok=True)
        with open(os.path.join(备用, os.path.basename(路径)), "w", encoding="utf-8") as f:
            f.write(原)
    except OSError:
        pass
