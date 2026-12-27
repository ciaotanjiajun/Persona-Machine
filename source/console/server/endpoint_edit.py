"""端点表文本级编辑：只重写 `端点:` 段，其余行/注释/顺序一个字节不动。

从 服务.py 抽出：端点表是结构化列表（一个号一段），增删号、改 token 都走这里。
条与条之间的注释跟着条走，条内注释/行尾注释照搬，值全走 yaml 单引号转义；
写前备份、写完重新解析核对，对不上整份还原 —— 端点写错她一句话都发不出去。
持锁入口 存端点表() 仍留在 服务.py，与 改参数/写原文 共用 _改档锁。
"""

import os
import re

from text_edit import _去注释, _备一份
from state_read import 读状态, _状态缓存


_端点键行 = re.compile(r"^(\s*(?:-\s+)?)(uin|平台|url|token)\s*:")


def _单引号(值):
    """yaml 单引号风格：值里的 ' 写成 ''。token 一直这么做，url/平台 以前漏了。"""
    return "'" + str(值).replace("'", "''") + "'"


def _条值(行们):
    """一条端点的原始行 → {键: 值}（去引号去行尾注释），用来比对这条动没动。"""
    出 = {}
    for 行 in 行们 or []:
        m = _端点键行.match(行)
        if m:
            出[m.group(2)] = _去注释(行.partition(":")[2])[0].strip().strip("'\"")
    return 出


def _拆端点组(行们, 起, 尾):
    """端点段按条拆开：{uin: {"头": 条前注释, "行": 这条的原始行}}。

    条与条之间的注释/空行算**下一条**的头（「# 小号」写在谁上面就是谁的）；
    `端点:` 正下方、第一条之前的注释算块头，跟条无关。
    """
    组 = {}
    块头 = []
    当前 = None
    for 行 in 行们[起 + 1:尾]:
        m = _端点键行.match(行)
        if m and m.group(2) == "uin" and "-" in m.group(1):
            头 = []
            if 当前 is not None:
                while 当前["行"] and (not 当前["行"][-1].strip()
                                      or 当前["行"][-1].lstrip().startswith("#")):
                    头.insert(0, 当前["行"].pop())
            uin = _去注释(行.partition(":")[2])[0].strip().strip("'\"")
            当前 = {"头": 头, "行": [行]}
            组[uin] = 当前
        elif 当前 is not None:
            当前["行"].append(行)
        else:
            块头.append(行)
    return 组, 块头


def _写端点条(旧, 条):
    """一条端点的行。有旧段就以旧段为模板：键行只换值、行尾注释照搬，
    注释/空行一个字节不动；整条没变就整段原样搬（页面上只是存一下，
    不该动文件一个字节）。没有旧段才整条新写。"""
    新值 = (条["uin"], 条["url"], 条["token"], 条.get("平台") or "")
    if 旧 and 旧.get("行") and _条值(旧["行"]):
        旧值 = _条值(旧["行"])
        if (旧值.get("uin"), 旧值.get("url"), 旧值.get("token"),
                旧值.get("平台") or "") == 新值:
            return list(旧.get("头") or []) + list(旧["行"])
    键值 = {"uin": 条["uin"], "平台": 条.get("平台") or "",
            "url": 条["url"], "token": 条["token"]}
    出 = list((旧 or {}).get("头") or [])
    见 = set()
    for 行 in ((旧 or {}).get("行") or []):
        m = _端点键行.match(行)
        if not m:
            出.append(行)                                  # 注释/空行照搬
            continue
        前缀, 键 = m.group(1), m.group(2)
        _旧值, 尾注 = _去注释(行.partition(":")[2])
        if 键 == "平台" and not 键值["平台"]:
            continue                                       # 没平台就不占这一行
        见.add(键)
        出.append("%s%s: %s%s" % (前缀, 键, _单引号(键值[键]), 尾注))
    for 键 in ("uin", "平台", "url", "token"):
        if 键 in 见 or (键 == "平台" and not 键值["平台"]):
            continue
        出.append("%s%s: %s" % ("  - " if 键 == "uin" else "    ",
                               键, _单引号(键值[键])))
    return 出


def _存端点表(路, 端点们=None):
    """只重写 `端点:` 那一段，别的行、注释、顺序一个字节不动。

    段内也一样：条与条之间的注释跟着条走，条内注释/行尾注释照搬，键行只换值；
    整条没动过就整段原样搬 —— 页面上只是存一下，文件不该变。
    值全部走 yaml 单引号转义（url/平台 以前漏了，token 一直有）。

    为什么单开一个函数、不走 改参数()：端点表是**结构化的列表**（一个号一段），
    逐行换标量值那一套表达不了「加一个号 / 删一个号」。
    但规矩一样：先校验、先备份、写完重新解析核对，对不上整份还原 ——
    端点写错的后果是她一句话都发不出去，不能「先写进去再说」。
    """
    if not 路 or not os.path.isfile(路):
        raise ValueError("没有这份网络配置：%s" % (路 or "?"))
    with open(路, encoding="utf-8") as f:
        原 = f.read()
    行们 = 原.splitlines()
    旧表 = {}
    旧值 = 读状态(路)
    for 条 in (旧值.get("端点") or []) if isinstance(旧值.get("端点"), list) else []:
        if isinstance(条, dict) and str(条.get("uin") or "").strip():
            旧表[str(条["uin"]).strip()] = str(条.get("token") or "").strip()
    新表 = []
    for 条 in (端点们 or []):
        if not isinstance(条, dict):
            continue
        uin = str(条.get("uin") or "").strip()
        url = str(条.get("url") or "").strip()
        tok = str(条.get("token") or "").strip()
        台 = str(条["平台"]).strip()
        if not uin and not url and not tok:
            continue                                     # 空行，跳过
        if not (uin.isdigit() and len(uin) >= 5):
            raise ValueError("uin 得是号（5 位以上数字，QQ 号或 B 站 uid 都行）：%r" % uin)
        if not re.match(r"^https?://", url):
            raise ValueError("%s 的地址得是 http:// 或 https:// 开头" % uin)
        if any(x["uin"] == uin for x in 新表):
            raise ValueError("uin %s 写了两次" % uin)
        if not tok:
            tok = 旧表.get(uin, "")                      # 框留空＝不改，沿用原来那把
        新表.append({"uin": uin, "url": url, "token": tok, "平台": 台})
    if not 新表:
        raise ValueError("一个端点都没有：至少留一个号，不然她不知道往哪发话")

    # 找 `端点:` 那一段的起止（缩进 0 的键就是段尾，跟 扫参数 一个规矩）
    起 = 尾 = -1
    for i, 行 in enumerate(行们):
        if re.match(r"^端点\s*:", 行):
            起 = i
            尾 = i + 1
            while 尾 < len(行们):
                行2 = 行们[尾]
                if 行2.strip() and (len(行2) - len(行2.lstrip(" \t"))) == 0:
                    break
                尾 += 1
            break
    # 旧段按条拆开当模板：条内注释/行尾注释照搬，只换值（见 _写端点条）
    旧组, 块头 = _拆端点组(行们, 起, 尾) if 起 >= 0 else ({}, [])
    块 = ["端点:"] + list(块头)
    for 条 in 新表:
        块.extend(_写端点条(旧组.get(条["uin"]), 条))
    结果 = 行们[:起] + 块 + 行们[尾:] if 起 >= 0 else (行们 + [""] + 块)

    新文 = "\n".join(结果).rstrip() + "\n"
    _备一份(路, 原)
    tmp = 路 + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(新文)
    os.replace(tmp, 路)
    _状态缓存.pop(路, None)

    # 核对：重新读一遍，跟交出去的东西逐条比
    核 = 读状态(路)
    核表 = 核.get("端点") if isinstance(核.get("端点"), list) else []
    错 = ""
    if len(核表) != len(新表):
        错 = "端点条数对不上（写了 %d，读到 %d）" % (len(新表), len(核表))
    else:
        for 要, 得 in zip(新表, 核表):
            if str((得 or {}).get("uin") or "") != 要["uin"] \
                    or str((得 or {}).get("url") or "") != 要["url"] \
                    or str((得 or {}).get("平台") or "") != 要["平台"]:
                错 = "端点 %s 读回来不一样" % 要["uin"]
                break
    if 错:
        with open(路, "w", encoding="utf-8") as f:
            f.write(原)                                  # 整份还原，宁可不改
        _状态缓存.pop(路, None)
        raise ValueError("%s —— 已整份还原，一个字节都没动" % 错)
    return "端点 %d 个（改前已备份到 备份/参数-*）" % len(新表)
