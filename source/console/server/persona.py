#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""人格.py —— 「建一个人格」这一件事，只在这里写一遍。

**人格只是机器人那边的东西**（2026-11-24 用户定的）：

    机器/数据/人格/<名>/  她是谁 —— 配置 / 记忆 / 日记 / 流水（机器人控制台管）
    数据/账号/<平台>/<号>/  怎么连上 —— 端口 / 投递 / token（连接控制台管，**不分人格**）

连接层摊平之后不再有「连接/人格/<名>/」这一层：协议端只管把某个号接上，
「这个号是谁的」写在机器人这边的 数据/人格/<名>/网络配置.yaml 端点表里。
所以建人格只落一份目录，就是 数据/人格/<名>/。

    机器人控制台  建人格 = 共享.建()（配置 / 记忆都在这儿，不需要号也能建）
    连接控制台    「创建人格」入口没有，也不该有 —— 那边只连接

目录关系自己算（就一行）：人格根 = 机器/数据/人格。**不去问连接那边**，
两个项目是独立的 —— 人格是机器人自己的东西，连接连它叫什么都别管。
"""

import os
import shutil

本层 = os.path.dirname(os.path.abspath(__file__))          # 机器/源码/控制台/服务端
控制台根 = os.path.dirname(本层)                           # 机器/源码/控制台
src根 = os.path.dirname(控制台根)                          # 机器/src
机器根 = os.path.dirname(src根)                            # 机器/
数据根 = os.environ.get("QQBOT_DATA_DIR") or os.path.join(机器根, "数据")
人格根 = os.path.join(数据根, "人格")

# 一个人格起手要有的全套人工维护配置（12 份）。少一样，启动入口的必填校验就过不去
# （见 核心/配置加载.py 的 REQUIRED）：只抄「人设三件套」新人格会 sys.exit(1)。
# 「照谁抄」抄的就是这一整套；抄完人再改字。
人工维护 = (
    "人设卡片.yaml", "行为规则.yaml", "model_config.yaml",
    "换装皮肤.yaml", "平台配置.yaml",
    "memory_learning.yaml", "meme_bank.yaml", "action_routes.yaml", "life_scene.yaml",
    "emotion_engine.yaml", "maintenance.yaml", "friendships.yaml",
)

网络头 = ("# 网络配置 | 自动维护：否 | 监听口 + 端点表（一个号一段：uin/地址/token），"
          "人格由启动参数定，备份不含本文件\n")


def 名们():
    """现在有哪些人格 = 机器/数据/人格/ 下的目录名（连接侧已经不记人格了）。"""
    出 = []
    try:
        名们全 = sorted(os.listdir(人格根))
    except OSError:
        return 出
    for 名 in 名们全:
        if 名.startswith((".", "_")):
            continue
        if os.path.isdir(os.path.join(人格根, 名)):
            出.append(名)
    return 出


def 有(名):
    return str(名 or "").strip() in 名们()


def _查名(名):
    名 = str(名 or "").strip()
    if not 名:
        raise RuntimeError("人格名不能空")
    if "/" in 名 or "\\" in 名 or 名 in (".", "..") or 名.startswith("."):
        raise RuntimeError("人格名别带 / ，也别用 . 开头")
    return 名


def 抄自们():
    """能当模板抄的人格：数据目录里真有那一整套人工维护配置的人。

    这是「创建人格」下拉里那几项。空手起一个人格，机器人起不来
    （REQUIRED 那一关过不去），所以默认照着现成的抄一份再去改。
    """
    出 = []
    try:
        名们全 = sorted(os.listdir(人格根))
    except OSError:
        return 出
    for 名 in 名们全:
        if 名.startswith((".", "_")):
            continue
        目 = os.path.join(人格根, 名, "配置", "人工维护")
        if all(os.path.isfile(os.path.join(目, 件)) for 件 in 人工维护):
            出.append(名)
    return 出


def 用着的端口():
    """已经被别的人格占掉的 listen_port。新人格挑口要避开它们。"""
    出 = set()
    try:
        名们全 = sorted(os.listdir(人格根))
    except OSError:
        return 出
    for 名 in 名们全:
        路 = os.path.join(人格根, 名, "网络配置.yaml")
        try:
            with open(路, encoding="utf-8") as f:
                for 行 in f:
                    if 行.startswith("listen_port:"):
                        值 = 行.split(":", 1)[1].strip().strip("'\"")
                        if 值.isdigit():
                            出.add(int(值))
                        break
        except OSError:
            continue
    return 出


def _空闲端口(起=8080):
    """给新人格挑一个没人听的 listen_port。

    协议端是「一个号一个口」，这里是「一个人格一个口」；协议端的号平时都在听，
    所以看 _在听() 就能避开它们 —— 不必去读连接那边的数据。
    """
    用 = 用着的端口()
    试 = int(起)
    while 试 < 起 + 200:
        if 试 not in 用 and not _在听(试):
            return 试
        试 += 1
    raise RuntimeError("%d~%d 都占了 | 自己指定一个 listen_port" % (起, 起 + 199))


def _在听(端):
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", int(端)))
        return False
    except OSError:
        return True
    finally:
        s.close()


def 建(名, 名称="", 抄自="", 端口=0):
    """建一个人格：只落机器人侧那一份目录（数据/<名>/）。

    抄自 非空时照那个人的全套人工维护配置抄一份（12 份：人设/行为规则/模型配置 +
    7 个插件自己的配置 + 换装皮肤/平台配置），
    网络配置 照抄机器的监听口另起一个空端口表 —— 端点由连接控制台那边按号写。

    返回一份「建了什么」，好让控制台原话念给用户听。
    """
    名 = _查名(名)
    数据目 = os.path.join(人格根, 名)
    if os.path.isdir(数据目) and os.listdir(数据目):
        raise RuntimeError("数据目录已经有东西了：%s | 换个人格名，"
                           "或者先手工把那份数据挪走" % 数据目)
    源 = str(抄自 or "").strip()
    if 源 and 源 == 名:
        raise RuntimeError("不能照自己抄")
    if 源 and 源 not in 抄自们():
        raise RuntimeError("没有可抄的人格「%s」| 能抄的：%s"
                           % (源, " / ".join(抄自们()) or "（一个都没有）"))

    配置们 = []
    if 源:
        源目 = os.path.join(人格根, 源, "配置", "人工维护")
        到目 = os.path.join(数据目, "配置", "人工维护")
        os.makedirs(到目, exist_ok=True)
        for 件 in 人工维护:
            了 = os.path.join(源目, 件)
            if os.path.isfile(了):
                shutil.copy2(了, os.path.join(到目, 件))
                配置们.append(件)
    else:
        os.makedirs(数据目, exist_ok=True)

    # 网络配置：每个人格一个监听口。端点表先空着 —— 号是在连接控制台加的，
    # 加完那边会把 uin/地址/token 写进这里（控制台「平台账号」页也能改）。
    口 = int(端口 or 0)
    if 口 <= 0:
        口 = _空闲端口()
    elif 口 in 用着的端口():
        raise RuntimeError("端口 %d 已经被别的人格占了" % 口)
    网路 = os.path.join(数据目, "网络配置.yaml")
    if not os.path.isfile(网路):
        with open(网路, "w", encoding="utf-8") as f:
            f.write(网络头
                    + "listen_host: 127.0.0.1\n"
                    + "listen_port: %d\n" % 口
                    + "listen_path: /onebot\n"
                    + "端点:\n")

    return {"人格": 名, "名称": str(名称 or "").strip() or 名,
            "数据目录": 数据目,
            "端口": 口, "抄自": 源, "配置": 配置们}


def 说明():
    """给控制台念的一句「人格到底存在哪」。

    人格只在机器人这边：数据/<名>/。连接那边的号是平铺的，不属于任何人格 ——
    谁用哪个号，写在 数据/<名>/网络配置.yaml 的端点表里。
    """
    return "人格住在 %s/<名>/（她是谁）| 号在连接控制台那边管（怎么连上，不分人格）" % (人格根,)
