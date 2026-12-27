"""宽松JSON.py —— 模型回包 JSON 的格式噪声容错（共享纯函数，不碰业务语义）。

模型按约定只回一个 JSON 对象，但真实回包偶尔带格式噪声：
  1. 包在 Markdown 代码围栏里（```json ... ```），或前后带说明文字；
  2. 在中文句子里直接写 ASCII 双引号（如 "得吃=…（如"睡觉叫得吃"）"）把字符串截断；
  3. 对象/数组末尾多一个逗号（`{"a": 1,}`）；
  4. JSON 后面多一个 `}` / 反引号 / 一段说明（raw_decode 只取第一个完整对象）。

这里只修以上几类格式噪声，不补字段、不改字段语义；
**半截 JSON（输出被截断）仍然解析不了，返回 None**，由调用方按失败处理。
"""

import json


def 修未转义引号(s):
    """JSON 字符串里直接写 ASCII 双引号（如 （如"睡觉叫得吃"））会把 JSON 截断。

    逐字符扫：字符串内看到 `"`，看它后面跟着的是不是合法的 JSON 结构——
    闭合引号后面只能是 `:` / `,` / `}` / `]` / 结尾，且 `:`/`,` 后面还要接得上
    合法的 JSON 下一个 token；否则就是正文里的引号，转义成 `\\"`。
    """
    out = []
    in_str = False
    esc = False
    i, n = 0, len(s)

    def 下一非空(k):
        while k < n and s[k] in " \t\r\n":
            k += 1
        return k

    while i < n:
        ch = s[i]
        if not in_str:
            out.append(ch)
            if ch == '"':
                in_str = True
            i += 1
            continue
        if esc:
            out.append(ch)
            esc = False
            i += 1
            continue
        if ch == "\\":
            out.append(ch)
            esc = True
            i += 1
            continue
        if ch == '"':
            j = 下一非空(i + 1)
            nxt = s[j] if j < n else ""
            闭合 = False
            if nxt == "":
                闭合 = True
            elif nxt == ":":
                k = 下一非空(j + 1)
                闭合 = k < n and s[k] in '"{}[-0123456789tfn'
            elif nxt == ",":
                k = 下一非空(j + 1)
                闭合 = k >= n or s[k] in '"{}[]-0123456789tfn'
            elif nxt in "}]":
                闭合 = True
            if 闭合:
                out.append(ch)
                in_str = False
            else:
                out.append('\\"')
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def 去尾逗号(s):
    """去掉对象/数组末尾多余的逗号（`{"a":1,}` / `[1,2,]`），字符串里的不动。"""
    out = []
    in_str = False
    esc = False
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and s[j] in " \t\r\n":
                j += 1
            if j < n and s[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def 去错配括号(s):
    """删掉与当前容器不匹配的多余闭合括号（如数组里多写的 `}`：`"x"}]}`）。

    只按括号栈判断，字符串里的括号不动；合法 JSON 经此函数不变。
    删完若结构仍不完整（比如真的少了个 `]`），交给后面的解析返回 None。
    """
    out = []
    stack = []
    in_str = False
    esc = False
    for ch in s:
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
        elif ch in "{[":
            stack.append(ch)
            out.append(ch)
        elif ch == "}":
            if stack and stack[-1] == "{":
                stack.pop()
                out.append(ch)
            # 数组里多写的 }：丢掉
        elif ch == "]":
            if stack and stack[-1] == "[":
                stack.pop()
                out.append(ch)
            # 对象里多写的 ]：丢掉
        else:
            out.append(ch)
    return "".join(out)


def 解析JSON对象(raw):
    """从模型回包里取出第一个 JSON 对象（dict）；取不出返回 None。

    从第一个 `{` 起 `raw_decode`（自动忽略前导的 ```json 围栏和尾随的 ``` / 说明 /
    多余花括号），失败再依次尝试「修未转义引号」「去尾逗号 + 修未转义引号」
    「去错配括号 + 去尾逗号 + 修未转义引号」。
    只接受 dict（不是对象结构就回 None）；半截 JSON 修不了也回 None。
    """
    text = str(raw or "").strip()
    if not text:
        return None
    start = text.find("{")
    if start < 0:
        return None
    body = text[start:]
    修引号 = 修未转义引号(body)
    候选们 = (body, 修引号, 去尾逗号(修引号),
              去错配括号(去尾逗号(修引号)))
    for 候选 in 候选们:
        try:
            obj, _ = json.JSONDecoder(strict=False).raw_decode(候选)
        except Exception:                       # noqa: BLE001
            continue
        if isinstance(obj, dict):
            return obj
    return None
