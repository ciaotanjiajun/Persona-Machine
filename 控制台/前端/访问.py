#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""访问 —— 谁在连这两个控制台，要不要令牌。

## 为什么

两个控制台默认都只听 `127.0.0.1`，所以「谁在连」这件事一直没被写出来过：
页面上看不出自己是从本机开的，还是从局域网里另一台机器开的。
一旦有人把 监听地址 改成 `0.0.0.0`（想用手机看），**整个控制台就裸奔了** ——
没有任何地方会提醒他这件事。

所以这里做两件很小的事：

  1. **分层**：本机 / 局域网 / 远程。界面上照实标出来（顶栏那颗小标签）。
  2. **可选令牌**：只在「监听地址不是回环」**并且**「配置里写了访问令牌」时才生效。
     没写令牌＝跟以前一模一样，本机访问永远放行 —— 不会把任何人锁在门外。

## 令牌怎么给

配置里写一行就行（两份控制台配置各管自己）：

    监听地址: 0.0.0.0
    访问令牌: 一串你自己定的字

   · 浏览器第一次带 `?令牌=…` 打开，页面把它记进 sessionStorage，
     之后每个 fetch 自带 `X-控制台令牌` 头；
   · 命令行 `curl -H 'X-控制台令牌: …'`；
   · 本机（127.0.0.1 / ::1）**永远不需要** —— 令牌是给外面那条路的。

令牌比对用 `hmac.compare_digest`：定长比较，别让时间差把令牌一位一位试出来。
"""

import hmac
import ipaddress


def 分层(ip):
    """本机 / 局域网 / 远程 / 未知。"""
    文 = str(ip or "").strip()
    if not 文:
        return "未知"
    try:
        址 = ipaddress.ip_address(文.split("%")[0])
    except ValueError:
        return "未知"
    if 址.is_loopback:
        return "本机"
    if 址.is_private or 址.is_link_local:
        return "局域网"
    return "远程"


def 是回环(地址):
    文 = str(地址 or "").strip()
    if 文 in ("", "localhost"):
        return True
    try:
        return ipaddress.ip_address(文.split("%")[0]).is_loopback
    except ValueError:
        return False


def 比对(给, 要):
    """给了的和要的对不对得上。要的是空串＝不需要令牌。

    **比的是字节，不是字符串**：`hmac.compare_digest` 对非 ASCII 的 str 会直接抛
    TypeError（令牌里写中文是很正常的事，自测就是这么撞上的）。编码成 UTF-8 再比，
    定长比较的安全性质不变。
    """
    期 = str(要 or "")
    if not 期:
        return True
    try:
        return hmac.compare_digest(str(给 or "").encode("utf-8"), 期.encode("utf-8"))
    except (TypeError, ValueError):
        return False


def 要令牌(客户端ip, 监听地址, 令牌):
    """这一趟要不要令牌：只有「不是本机」+「监听在非回环」+「配了令牌」才要。"""
    if 分层(客户端ip) == "本机":
        return False
    if 是回环(监听地址):
        return False
    return bool(str(令牌 or "").strip())


def _正(值):
    """HTTP 头是 latin-1 解出来的：令牌里写中文时，把它当 UTF-8 字节再解一次。

    不这么做的表现很难查：同一串中文，`?令牌=…` 放行、`X-控制台令牌` 不放行。
    解不出来就原样返回（多半本来就是个 ASCII 令牌）。
    """
    文 = str(值 or "")
    try:
        return 文.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return 文


def 取令牌(头们, 查询):
    """从请求里捞令牌：优先请求头（前端 fetch 用），其次 URL 上的 `令牌`。

    令牌建议用 ASCII（`secrets.token_urlsafe()` 那种）；中文也能用，只是要多这道正字。
    """
    # **头名必须是 ASCII**：`X-控制台令牌` 这种中文头名 http.server 直接不认（实测 401 就是这个），
    # 所以对外叫 `X-Console-Token`；中文名留着，给「自己拼头」的老调用方一个机会。
    for 键 in ("X-Console-Token", "x-console-token", "X-Token", "x-token",
               "X-控制台令牌", "x-控制台令牌"):
        try:
            值 = 头们.get(键) if 头们 is not None else None
        except AttributeError:
            值 = None
        if 值:
            return _正(值).strip()
    for 键 in ("令牌", "token"):
        if 查询 and 查询.get(键):
            return str(查询.get(键)).strip()
    return ""


def 说明(客户端ip, 监听地址, 令牌):
    """给界面的一句话：这一趟从哪儿来、要不要令牌。"""
    层 = 分层(客户端ip)
    有token = bool(str(令牌 or "").strip())
    if 层 == "本机":
        return "本机"
    if 是回环(监听地址):
        return 层 + " | 但只听了本机，实际连不进来"
    if 有token:
        return 层 + " | 要令牌"
    return 层 + " | 没有令牌，谁都能连"
