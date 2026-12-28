#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试判断JSON.py —— 模型判断（模型判断.py）的 JSON 容错与 max_tokens（永久测试，不连网）。

2026-12-19 02:58:12 日志：
  [判断] 输出不是 JSON: ```json
  {"goals": [{...}, {...}]}
模型回的是完整合法的 JSON，只是外面包了 Markdown 围栏（```json 开头、末尾没闭合），
`模型判断._extract_json` 的严格 `json.loads` 直接判失败 → 这一轮目的提炼整轮丢掉
（目的状态只更新了「上次提炼」，goals 一条没进）。
同类格式噪声历史（12-17 00:00～12-19 03:00，`[判断] 输出不是 JSON` 共 51 次，
其中空回包 29 / 风控 7 不可控，可控 15 次 = 围栏 3 + max_tokens 截断 9 + 尾随字符 2 +
答非所问 1）：
  - 12-17 17:06:40 围栏 `{"pick": 0}` + 闭合 ```
  - 12-18 00:12:04 / 12-19 02:58:12 围栏 goals
  - 12-17 17:09:59 内嵌 ASCII 引号（"哼/切"）
  - 12-18 04:44:01 JSON 后多一个 `}`
  - 12-18 19:43:52 拆条 msgs 后多一个反引号
  - 12-17 17:28 / 19:04 / 22:19、12-18 16:43 / 17:09 / 19:41（配图 do/reason/extra）
    与 12-17 21:15 / 12-18 19:43（拆条 msgs）是 max_tokens 不够被截断的半截 JSON
改法：`模型判断._extract_json` 改用共享 `核心/框架/宽松JSON.解析JSON对象`（只修围栏 /
内嵌引号 / 尾逗号 / 尾随字符四类格式噪声，截断仍返回 None）；`ask` / `should_reply`
默认 120→300、`yes_no` 90→240、拆条 400→800（`_query` 默认 120→300）。

跑法：env 'QQBOT_人格=伊蕾娜' python3 核心/框架/测试判断JSON.py
"""

import json
import os
import sys

本层 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(本层)))

import core.framework.model_judge as M  # noqa: E402
import core.framework.loose_json as W  # noqa: E402

断言数 = [0]


def 是(条件, 话):
    断言数[0] += 1
    if not 条件:
        raise AssertionError(话)


def 测_围栏目的提炼能解():
    # 12-19 02:58:12 日志原文（围栏开头、末尾没有闭合 ```）
    raw = ('```json\n'
           '{"goals": [{"kind": "做个东西", "text": "把我自己部署的鱼那个token省下来的情绪机制实现出来，'
           '学大肥鱼那套把每天烧几十块压到几块的模拟有机神经-体液调节做法动手改我的配置，看能不能也省下钱", '
           '"conf": 0.7, "risk": 0.3, "why": "用户一直想弄明白大肥鱼那套降本机制搬到自己AI上"}, '
           '{"kind": "弄明白", "text": "把今天群里那个「你只是想我死」的来龙去脉私聊问清到底谁在带节奏，'
           '别在群里跟着猜", "conf": 0.6, "risk": 0.4, "why": "用户列的挂心事里有这条，'
           '之前类似的封号和去世事件都想去问清真相"}]}')
    d = M._extract_json(raw)
    是(isinstance(d, dict), "```json 围栏 + 未闭合围栏不该挡解析（02:58 真实原文）")
    是(len(d.get("goals") or []) == 2, "两条 goals 应原样保留")
    是(d["goals"][0]["conf"] == 0.7 and d["goals"][1]["risk"] == 0.4, "数值字段不能变")
    是("你只是想我死" in d["goals"][1]["text"], "中文引号「」内容保留")
    json.dumps(d, ensure_ascii=False)


def 测_围栏带闭合与pick():
    raw = '```json\n{"pick": 0}\n```'
    是(M._extract_json(raw) == {"pick": 0}, "带闭合 ``` 的围栏取原值（12-17 17:06:40 原文）")
    # goals 围栏带闭合（12-18 00:12:04 同类）
    raw2 = '```json\n{"goals": [{"kind": "x", "text": "y", "conf": 0.5, "risk": 0.2, "why": "z"}]}\n```'
    是(M._extract_json(raw2)["goals"][0]["text"] == "y", "闭合围栏的 goals 应能解")


def 测_内嵌引号能修():
    # 12-17 17:09:59 原文片段：字符串里直接写 ASCII 引号
    raw = ('{"do": true, "reason": "刚好可以加张表情包把这句调侃的语气坐实，更损更自然", '
           '"extra": "可以选带那种"哼/切"或者捂嘴偷笑的表情，跟刚说的那句话一个调性"}')
    d = M._extract_json(raw)
    是(isinstance(d, dict) and d.get("do") is True, "内嵌 ASCII 引号（「哼/切」）不该整轮丢掉")
    是('"哼/切"' in d.get("extra", ""), "正文里的引号要保留下来")


def 测_尾随字符能忽略():
    # 12-18 19:43:52 原文：拆条 msgs 后多一个反引号
    raw = ('{"msgs": [{"text": "左手右手都这么能耐，那这巫女打架怕是不带输的😂", "gap": 0}], '
           '"reason": "整句语义连贯，一条带过即可"}`')
    d = M._extract_json(raw)
    是(isinstance(d, dict) and len(d.get("msgs") or []) == 1, "JSON 后多一个反引号不该挡解析")
    # 12-18 04:44:01 同类：JSON 后多一个 }
    是(M._extract_json('{"goals": [{"kind": "x"}]}}') == {"goals": [{"kind": "x"}]},
       "JSON 后多一个 } 不该挡解析（raw_decode 只取第一个完整对象）")
    # 前后带说明文字
    d2 = M._extract_json('好的，结果如下：\n{"do": false, "reason": "不想回"}\n希望有帮助')
    是(d2 == {"do": False, "reason": "不想回"}, "前后说明文字不该挡解析")


def 测_截断与不可恢复仍返回空():
    # 12-17 21:15:46 同类：msgs 写到一半被截断
    是(M._extract_json('{"msgs": [{"text": "有谁？", "gap": 1}, {"text": "这我哪知道啊') is None,
       "被 max_tokens 截断的半截 JSON 仍返回 None（不瞎补）")
    是(M._extract_json('{"do": true, "reason": "写到一半') is None, "截断的 do/reason 仍返回 None")
    # 12-17 17:45:11 模型没按 JSON 答、用英文解释
    是(M._extract_json('The user just spoke in the group and wants to know if they should "poke"') is None,
       "答非所问（不是 JSON）返回 None")
    # 上游风控原文
    是(M._extract_json("The request was rejected because it was considered high risk") is None,
       "风控拒答原文返回 None")
    是(M._extract_json("") is None and M._extract_json(None) is None, "空输入返回 None")
    是(M._extract_json("[1, 2, 3]") is None, "数组不是对象结构，返回 None")
    是(M._extract_json("{}") == {}, "空对象 {} 是合法对象，原样返回")


def 测_合法JSON原样():
    raw = '{"do": true, "reason": "正常", "extra": ""}'
    是(M._extract_json(raw) == json.loads(raw), "合法 JSON 必须原样返回，不改内容")
    是(M._extract_json('  {"pick": 2}  ') == {"pick": 2}, "前后空白照常处理")


def 测_共享模块与记忆学习同源():
    from core.plugin.memory_learning import memory_learning as L
    是(L._解析总结JSON is W.解析JSON对象, "记忆学习的 _解析总结JSON 应指向共享实现（不是两份代码）")
    是(L._修未转义引号 is W.修未转义引号 and L._去尾逗号 is W.去尾逗号,
       "记忆学习的引号/尾逗号修复应指向共享实现")
    raw = '{"confirm": [1], "knowledge": ["a=b"]}'
    是(L._解析总结JSON(raw) == W.解析JSON对象(raw) == {"confirm": [1], "knowledge": ["a=b"]},
       "同输入共享实现结果一致")


def _用假脑(回文, 函数):
    """临时替换 对话大脑.llm_quick，记录入参后调用 函数。"""
    import core.framework.brain as 脑
    原 = 脑.llm_quick
    记录 = []

    def 假(prompt, max_tokens=None, temperature=None, **kw):
        记录.append({"prompt": prompt, "max_tokens": max_tokens})
        if callable(回文):
            return 回文(prompt, max_tokens)
        return 回文

    脑.llm_quick = 假
    try:
        return 函数(), 记录
    finally:
        脑.llm_quick = 原


def 测_query层使用宽松解析():
    # 围栏回包经 _query → ask 应拿到 dict
    回包 = '```json\n{"do": true, "reason": "可以"}\n```'
    d, _ = _用假脑(回包, lambda: M.ask("问一句"))
    是(d == {"do": True, "reason": "可以"}, "ask 走围栏回包也能返回结论")

    # 截断回包 → _query 返回 None（不抛错）
    d2, _ = _用假脑('{"do": true, "reason": "截断了', lambda: M._query("问", '{"do": true}'))
    是(d2 is None, "截断回包 _query 返回 None")


def 测_max_tokens放宽():
    _, 记1 = _用假脑('{"do": true}', lambda: M.ask("问"))
    是(记1 and 记1[0]["max_tokens"] == 300, "ask 默认 max_tokens=300（原 120，配图 extra 常被截断）")
    _, 记2 = _用假脑('{"do": true}', lambda: M.yes_no("问"))
    是(记2 and 记2[0]["max_tokens"] == 240, "yes_no max_tokens=240（原 90）")
    _, 记3 = _用假脑('{"do": true, "reason": "x"}', lambda: M.should_reply("group", {"phase": "free", "mood": "normal", "activity": "发呆"}, "在吗"))
    是(记3 and 记3[0]["max_tokens"] == 300, "should_reply 走 ask 300（原 120）")
    _, 记4 = _用假脑('{"msgs": [{"text": "好", "gap": 0}]}', lambda: M.拆条("好"))
    是(记4 and 记4[0]["max_tokens"] == 800, "拆条 max_tokens=800（原 400，长回复+reason 会截断）")
    _, 记5 = _用假脑('{"pick": 2, "reason": "x"}', lambda: M.pick_index("选一个", 3))
    是(记5 and 记5[0]["max_tokens"] == 90, "pick_index 仍 90（短输出，不放大）")
    _, 记6 = _用假脑('{"delay": 2, "reason": "x"}', lambda: M.delay_seconds("回一句", "叫", sit={"phase": "free", "mood": "normal"}))
    是(记6 and 记6[0]["max_tokens"] == 80, "delay_seconds 仍 80（短输出，不放大）")


def 测_拆条走围栏回包():
    回包 = '```json\n{"msgs": [{"text": "第一句", "gap": 1}, {"text": "第二句", "gap": 0}], "reason": "拆两条"}\n```'
    msgs, _ = _用假脑(回包, lambda: M.拆条("第一句。第二句"))
    是(len(msgs) == 2 and msgs[0]["text"] == "第一句" and msgs[1]["gap"] == 0.0,
       "拆条收到围栏回包也能拆出来，最后一条 gap 归 0")


def 测_空回包记为模型没回而不是格式错():
    # 12-20 22:45 后折光持续 502：llm_quick 吞掉异常返回空串，上层把这 47 条空回包
    # 全记成「[判断] 输出不是 JSON: 」，查日志会误以为解析层挂了。
    旧log = M.log
    记 = []
    M.log = lambda s: 记.append(s)
    try:
        d, _ = _用假脑("", lambda: M._query("问一句", '{"do": true}'))
    finally:
        M.log = 旧log
    是(d is None, "模型空回包 _query 返回 None（不瞎答）")
    是(any("模型没回" in s for s in 记), "空回包要记「模型没回」：%r" % (记,))
    是(not any("不是 JSON" in s for s in 记), "空回包不该记成「输出不是 JSON」：%r" % (记,))

    # 真·格式错（非空、不是 JSON）仍按原样记，不能一起吞掉
    旧log = M.log
    记2 = []
    M.log = lambda s: 记2.append(s)
    try:
        d2, _ = _用假脑("我觉得可以", lambda: M._query("问一句", '{"do": true}'))
    finally:
        M.log = 旧log
    是(d2 is None, "答非所问返回 None")
    是(any("输出不是 JSON" in s and "我觉得可以" in s for s in 记2),
       "非空但不是 JSON 的回包仍要记原文：%r" % (记2,))


def 测_判断提示词固定前缀在前():
    """判断提示词必须「固定骨架在前、每轮动态在后」，否则前缀缓存吃不到。

    中转站按前缀缓存，llm_quick 又是单条 user message；把每轮变的现场插在骨架
    中间，前缀到第二行就断。这里对每类判断换两次动态输入，要求公共前缀占大头，
    且动态内容落在末尾（2026-12-28 判断提示词优化）。
    """
    def 公共前缀(a, b):
        i = 0
        while i < min(len(a), len(b)) and a[i] == b[i]:
            i += 1
        return i

    def 两次(名, f1, f2):
        _, 记 = _用假脑('{"do": true, "reason": "ok", "msgs": [{"text": "好", "gap": 0}]}',
                      lambda: (f1(), f2()))
        是(len(记) == 2, "%s 调用了两次模型" % 名)
        a, b = 记[0]["prompt"], 记[1]["prompt"]
        n = 公共前缀(a, b)
        是(n >= 0.7 * max(len(a), len(b)),
           "%s 公共前缀应占 >=70%%，实测 %d/%d (%.1f%%)"
           % (名, n, max(len(a), len(b)), n * 100.0 / max(len(a), 1)))

    两次("should_reply",
         lambda: M.should_reply("private", {"phase": "free", "mood": "normal", "activity": "发呆"}, "在吗"),
         lambda: M.should_reply("private", {"phase": "busy", "mood": "tired", "activity": "写东西"}, "晚饭吃什么"))
    两次("want_picture",
         lambda: M.want_picture("今天路上看到一只橘猫"),
         lambda: M.want_picture("这主管喜欢搞人"))
    两次("delay_seconds",
         lambda: M.delay_seconds("哈哈真的吗", "在吗", sit={"phase": "free", "mood": "normal"}),
         lambda: M.delay_seconds("我晚点再说", "忙不忙", sit={"phase": "busy", "mood": "tired"}))
    两次("拆条",
         lambda: M.拆条("好家伙还整上门了呀"),
         lambda: M.拆条("行吧明天见"))


def main():
    for 名, 函数 in list(globals().items()):
        if 名.startswith("测_") and callable(函数):
            函数()
    print("PASS  %d 断言" % 断言数[0])


if __name__ == "__main__":
    main()
