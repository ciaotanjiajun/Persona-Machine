"""说说（动态）引擎：从日记、记忆、最近聊天里取材，写成一条 QQ 空间说说。

只负责「写什么」，发不发、什么时候发由 定时任务 的排期决定。
素材全部取自 记忆卡片，随机性靠模型，不额外造数据。
"""

import os
import time

from 通道.消息通道 import post_qzone, tidy_text
from 核心.框架.对话大脑 import deepseek_chat, deepseek_quick
from 核心.插件.记忆学习.记忆卡片 import MEMORY
from 核心.插件.日程.日程管理 import current_activity
from 核心.插件.记忆学习.记忆卡片 import DIARY
from 核心.框架.运行状态 import (CFG, SESSIONS, cfg_get, check_can_trigger, log,
                           set_active_lock)
from 核心.框架.模型判断 import want_picture as _want_picture


ASK_QZONE = (
    "这是今天的片段：\n"
    "%s\n"
    "%s\n"
    "以伊蕾娜的口吻写一条 QQ 空间说说。**就写「我今天的日记」里的事，或者照「你此刻正在」写**——路上碰见的、吃到的、赚到的、看见的景物。\n"
    "【刚聊到的】只是背景，别把私聊的内容发到空间上。\n"
    "长短跟个性签名差不多：一句就够，十几二十字，最多两句；\n"
    "口语；要有她的味道——自恋、吐槽、带点炫耀或者嫌弃路人的笨；\n"
    "**别写“今天天气真好”这种废话**，也别提「记忆」「日记」「聊天记录」，不要句号，只输出正文。"
)

ASK_QZONE_PLAIN = (
    "以你的口吻写一条 QQ 空间说说，跟个性签名差不多长短：一句，十几二十字；\n"
    "照着这个写：\n"
    "%s只输出正文，不要引号和解释"
)

def gen_auto_text(instruction, limit=None, max_tokens=None):
    """让模型按人设写一小段，失败的返回空串。

    limit 只在确实有界面长度的地方用；说说这类"写多长她自己定"的地方不传，
    长短交给模型判断，代码不再拿一个数字去砍。
    max_tokens 是接口的令牌预算，不是对她的字数要求——素材长的时候要多给点，
    否则推理模型把预算全花在思考上，正文就是空的。
    """
    messages = [
        {"role": "system", "content": CFG.get("persona")},
        {"role": "user", "content": instruction},
    ]
    try:
        text = deepseek_chat(messages, max_tokens=max_tokens) or ""
    except Exception as e:                          # noqa: BLE001
        log("自动生成内容失败: %s" % e)
        return ""
    text = tidy_text(text)
    text = text.strip().strip("\"'“”「」")
    text = text.split("\n")[0].strip()
    return text[:limit] if limit else text


def _diary_prose(raw):
    """日记索引里存的是整页原文（带 YAML 头），这里只取出正文。"""
    text = str(raw or "")
    lines = text.split("\n")
    body, started = [], False
    for line in lines:
        if line.startswith("# "):          # 页首标题
            continue
        if not started:
            if line.strip().startswith("text:"):
                started = True
            continue                       # date/why 这类前置字段全部跳过
        body.append(line[2:] if line.startswith("  ") else line)
    prose = "\n".join(body).strip()
    return prose or text.strip()


# 上一条说说，避免连着发一模一样的内容
LAST_QZONE = {"text": ""}


def recent_posts(n=3):
    """最近发过的几条说说：已经说过的事别再讲一遍（素材是同一批，很容易重样）。"""
    try:
        from 核心.插件.网络.本地冲浪 import _qz_doc
        rows = [r for r in (_qz_doc().get("history") or [])
                if isinstance(r, dict) and str(r.get("kind")) == "qzone"]
        return [str(r.get("text") or "") for r in rows[-n:] if str(r.get("text") or "")]
    except Exception as e:                             # noqa: BLE001
        log("[自动] 取最近发过的说说失败: %s" % e)
        return []


def today_material(uid, with_chat=True, with_memory=True):
    """收集今天可用的素材：今天的日记、记忆卡片、最近的聊天。

    这条只在要发说说的时候调一次——是拿她自己的日记当灵感，
    跟"每轮都往聊天提示词里塞日记"是两回事。
    """
    today = time.strftime("%Y-%m-%d")
    parts = []
    for it in (DIARY.get(str(uid)) or []):
        if str(it.get("date", "")).startswith(today):
            parts.append("【我今天的日记】" + _diary_prose(it.get("text")))
    if with_memory:                 # 签名不给记忆卡：那里面全是跟他有关的事
        for it in (MEMORY.get(str(uid)) or []):
            parts.append("【我记着的事】" + str(it.get("text", "")))
    if with_chat:                    # 签名是公开的东西，私聊内容不往那儿带
        hist = SESSIONS.get("private:%s" % uid) or []
        for m in hist:
            txt = str(m.get("content", "")).replace("\n", " ")
            if txt:
                parts.append("【刚聊到的·只当背景】%s说：%s"
                             % ("他" if m.get("role") == "user" else "我", txt))
    return "\n".join(parts)

def do_auto_qzone():
    _ok, _why = check_can_trigger("qzone")
    if not _ok:
        log("[仲裁] 发动态 跳过：%s" % _why)
        return
    act = current_activity()
    if act and act.get("busy"):
        log("[自动] 正在「%s」，忙，这轮不发说说" % act.get("title"))
        return
    owner = str(cfg_get("owners")[0])
    material = today_material(owner)
    if not material:                     # 今天没日记没记忆没聊过：那就照她此刻的日子写
        try:
            from 核心.插件.日程.日程管理 import life_block as _life
            material = (_life() or "").strip()
        except Exception:                # noqa: BLE001
            material = ""
    # 当前状态（在做什么 + 心情）总是跟着，说说要写"这会儿"的她，不是空话
    act_line = ""
    act_now = current_activity()
    if act_now:
        act_line = "你此刻正在：%s\n" % act_now.get("title")
    try:
        from 核心.插件.情绪.情绪引擎 import situation
        act_line += "你现在的心情：%s\n" % (situation().get("mood") or "normal")
    except Exception:                    # noqa: BLE001
        pass
    _recent = recent_posts(3)
    if _recent:
        act_line += ("今天已经发过的说说（**别再讲同一件事**，换一件）：\n"
                     + "".join("- %s\n" % x for x in _recent))
    if material:
        prompt = ASK_QZONE % (material, act_line)
        text = tidy_text(deepseek_quick(
            prompt, max_tokens=int(CFG["deepseek"]["max_tokens"]),
            temperature=0.9) or "")
    else:
        text = gen_auto_text(ASK_QZONE_PLAIN % (act_line,))
    text = str(text or "").strip()
    if not text or text == LAST_QZONE["text"]:
        return

    # 配不配图也交给她自己判断：这条值不值得配一张，问她；画不出就只发文字
    pics = []
    if _want_picture(text, tag="说说配图"):
        try:
            from 核心.框架.媒体处理 import draw_generate as _draw
            from 核心.框架.媒体处理 import picture_prompt
            path, err = _draw(picture_prompt(text))
            if path and not err:
                pics = [path]
                log("[自动] 这条说说配了图：%s" % os.path.basename(path))
            else:
                log("[自动] 配图没画成（%s），只发文字" % (err or "无返回"))
        except Exception as e:                          # noqa: BLE001
            log("[自动] 配图出错（%s），只发文字" % e)
    ok, info = post_qzone(text, routine=True, images=pics)   # 日常动态：预授权 routine
    LAST_QZONE["text"] = text
    if ok:
        try:
            from 核心.插件.网络.本地冲浪 import qz_history_add as _qzh
            _qzh("qzone", "", text)                   # 记一笔：下次别再说同一件事
        except Exception as e:                        # noqa: BLE001
            log("[自动] 记下这次说说失败: %s" % e)
        from 核心.插件.定时维护.定时任务 import mark_auto_last      # 这笔账归调度模块
        mark_auto_last("qzone")
        set_active_lock()
    log("[自动] 发说说%s（%d 字%s）：%s" % (
        "成功 tid=" + info if ok else "失败 " + info, len(text),
        "，配图 %d 张" % len(pics) if pics else "", text))

