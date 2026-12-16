"""唯一启动入口：拉起 HTTP 回调服务与各后台线程。

一个人格一个进程：`启动入口.py --人格 伊蕾娜`。

为什么人格必须由启动参数定、不能"进程里切"：
    路径、配置、数据目录、HTTP 口全是导入期就绑死的模块级常量，
    进程里切换人格等于把一堆单例原地换血 —— 那是最容易出幽灵 bug 的写法。
    一人格一进程，各自读自己的 数据/<人格>/网络配置.yaml，端口互不相干，
    崩一个也不带走另一个。
"""

import os
import sys
import threading
from http.server import ThreadingHTTPServer

# 人格必须**在导入任何核心模块之前**定下来：路径与配置都是导入期就绑死的。
# 所以这里先啃一遍命令行（--人格 X / --人格=X），再用环境变量传给 运行状态。
def _定人格(参):
    for i, 词 in enumerate(参):
        if 词 == "--人格" and i + 1 < len(参):
            return 参[i + 1].strip()
        if 词.startswith("--人格="):
            return 词.split("=", 1)[1].strip()
    return ""


_人格 = _定人格(sys.argv[1:])
if not _人格:
    if "-h" in sys.argv or "--help" in sys.argv:
        print("用法：启动入口.py --人格 <人格名>")
        sys.exit(0)
    print("缺少 --人格 <人格名>（一个人格一个进程，必须点名）", file=sys.stderr)
    sys.exit(2)
os.environ["QQBOT_人格"] = _人格

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "源码"))

from 核心.框架.运行状态 import CFG, log, cfg_get
from 通道.消息通道 import (Handler, heart_age_loop, )
# 插件服务（定时任务/好友/生活/夜间/日程/学习/梗预热）走「服务表」发现并拉起，
# 不再 from 核心.插件.X import y_loop 硬 import（彻底解耦，插件可拆仓）。

def main():
    # 跨会话上下文：把每人说过的话从聊天档案回填（模块加载完之后再做，避免循环导入）
    try:
        from 核心.框架.运行状态 import load_user_lines
        load_user_lines()
    except Exception as e:                       # noqa: BLE001
        log("回填跨会话发言失败: %s" % e)
    # 载入钩子插件（plugin.json 声明 + @on_command/@on_message/@on_event）
    try:
        from 核心.框架.插件加载器 import 取加载器
        from 核心.框架.插件API门面 import 插件API门面
        # 建插件 API 门面（照 astrbot/api），把底层能力挂进来再注入给插件，
        # 这样插件里 self.API.发文本(ctx,"hi") 就能用，不用自己摸底层。
        门面 = 插件API门面()
        try:
            import 核心.框架.对话大脑 as 脑
            from 通道.消息通道 import send_text, send_notice

            def _发送(ctx, 回复):
                """插件发消息的底层：从 ctx 认群/私聊，走消息通道发出去。"""
                ev = getattr(ctx, "事件", None) or {}
                mtype = getattr(ctx, "mtype", None) or ev.get("message_type")
                gid = getattr(ctx, "gid", None) or ev.get("group_id")
                uid = getattr(ctx, "uid", None) or ev.get("user_id")
                target = getattr(ctx, "target_id", None) or gid or uid
                kind = "group" if (gid and mtype == "group") else "private"
                text = 回复 if isinstance(回复, str) else (回复 or {}).get("text", "")
                quote = getattr(ctx, "quote_id", None)
                if quote:
                    # 引用要带群序号/发送者 uid（协议端 reply 段要 seq，不是 id）
                    quote = {"id": quote, "seq": getattr(ctx, "quote_seq", "") or "",
                             "uid": getattr(ctx, "quote_uid", "") or ""}
                send_text(kind, target, text, reply_to=quote)

            def _日志(级别, 文本):
                log("[%s] %s" % (级别, 文本))

            def _配置():
                return dict(CFG or {})

            门面.挂发送(_发送)
            门面.挂日志(_日志)
            门面.挂配置(_配置)
        except Exception as e:                       # noqa: BLE001
            log("注入插件 API 底层失败（插件发消息不可用）: %s" % e)
        已载 = 取加载器(门面).载入全部("核心/插件")
        log("钩子插件已载入：%s" % ("、".join(已载) if 已载 else "无"))
        # 外部插件目录：别人写插件丢进来即生效，不碰主仓库（默认 ~/.persona-plugins/）
        try:
            外部目录 = (脑.CFG or {}).get("外部插件目录") or os.path.expanduser("~/.persona-plugins")
            外载 = 取加载器(门面).载入外部(外部目录)
            if 外载:
                log("外部插件已载入（%s）：%s" % (外部目录, "、".join(外载)))
        except Exception as e:                       # noqa: BLE001
            log("载入外部插件失败: %s" % e)
    except Exception as e:                       # noqa: BLE001
        log("载入钩子插件失败: %s" % e)
    port = int(CFG.get("listen_port"))
    host = CFG.get("listen_host")
    # 几个人格各跑一个进程，端口撞了第二个根本绑不上 —— 说清是谁占了，别让人对着
    # "Address already in use" 猜是哪一个她。
    try:
        from 核心.框架.运行状态 import 人格 as _人格名, 端口占用者 as _占
        _别人 = _占(port, 排除=_人格名)
        if _别人:
            log("端口 %s 已经被「%s」占了（数据/%s/网络配置.yaml 里写着同一个 listen_port）"
                % (port, _别人, _别人))
            log("一个人格一个进程：把这个人格的 listen_port 改成别的口，再启一次。")
            sys.exit(1)
        log("人格：%s（数据/%s/）| 监听 %s:%s" % (_人格名, _人格名, host, port))
    except SystemExit:
        raise
    except Exception as e:                       # noqa: BLE001
        log("端口检查没做成（照常启动）：%s" % e)
    try:
        from 系统.能力桥接 import summary as mcp_summary
        log("MCP 平台：%s" % mcp_summary())
    except Exception as e:                       # noqa: BLE001
        log("MCP 探测失败: %s" % e)
    try:
        from 核心.框架.运行状态 import endpoint_summary
        log("端点：%s" % endpoint_summary())        # 一个号一段，各报各的
    except Exception as e:                       # noqa: BLE001
        log("端点探测失败: %s" % e)
    try:
        # 探一下对面有哪些扩展接口（空间/戳一戳这些）——只问接口，不问它是谁
        from 通道.协议适配 import probe as _proto_probe
        from 通道.消息通道 import onebot_api as _proto_api
        _proto_probe(_proto_api)
    except Exception as e:                       # noqa: BLE001
        log("扩展接口探测失败: %s" % e)
    try:
        from 系统 import 桌面能力 as 屏幕工具
        log("动手通道：%s" % 屏幕工具.capabilities_text())   # 输入/窗口/截图各走哪条路
        if getattr(屏幕工具, "TESSDATA", ""):
            log("OCR 语料：chi_sim 可用（%s）" % 屏幕工具.TESSDATA)
        else:
            # 少了中文语料，tesseract 会把中文图认成一串乱码英文，比认不出更误导
            log("OCR 语料：缺 chi_sim，中文图认不了——把 chi_sim.traineddata 放进 "
                "素材/文字语料/ 就好")
    except Exception as e:                       # noqa: BLE001
        log("动手通道探测失败: %s" % e)
    log("=" * 56)
    log("机器人启动: http://%s:%s%s" % (host, port, CFG.get("listen_path")))
    if cfg_get("群聊.enable"):
        group_desc = "开启（@ 必回，其余由模型判断接不接）"
    else:
        group_desc = "关闭"
    log("模型: %s | API Key: %s | 私聊白名单: %s | 私聊黑名单: %s | 群聊: %s | 群白名单: %s | %s" % (
        CFG["模型"]["model"],
        "已配置" if CFG["模型"].get("api_key") else "未配置",
        CFG.get("private_whitelist"),
        CFG.get("private_blacklist"),
        group_desc,
        cfg_get("群聊.whitelist"),
        "群引用: %s | 私聊引用: %s"
        % ("开" if cfg_get("出话.quote_group") else "关",
           "开" if cfg_get("出话.quote_private") else "关")))
    log("=" * 56)
    try:                       # 群近况、会话历史都是 聊天全档 的视图：全部模块加载完之后再派生
        from 核心.框架.运行状态 import load_group_recent, rebuild_sessions
        load_group_recent()
        rebuild_sessions()
    except Exception as e:     # noqa: BLE001
        log("从聊天全档派生失败: %s" % e)
    # 插件服务（定时任务/好友/生活/夜间/日程/学习/梗预热）：从服务表发现并各开守护线程，
    # 不再逐个硬 import（插件可拆仓）。框架自有服务（协议端看门狗）单独拉。
    threading.Thread(target=heart_age_loop, daemon=True, name="proto-watch").start()
    try:
        from 核心.框架.服务 import 拉起全部 as _拉服务, 服务清单
        _n = _拉服务()
        _已起 = [s for s in 服务清单() if s["已起"]]
        log("插件服务已拉起 %d 个：%s" % (
            len(_已起), "、".join(s["线程名"] for s in _已起)))
    except Exception as e:     # noqa: BLE001
        log("拉起插件服务失败: %s" % e)

    log("协议端看门狗已启动：只看心跳（协议端每 30 秒推一次），不再轮询 get_status")
    # 备份和记忆维护都不再单独定时：她睡着以后由「夜间维护」一起做
    # （睡着的时段没人说话、磁盘闲着，正是搬几十上百兆的时候）
    log("备份排在睡眠时段：每夜一份，保留最近 %s 份（不按小时算）"
        % (cfg_get("框架.backup") or {}).get("keep", 10))
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log("收到退出信号，正在关闭")
    finally:
        srv.server_close()

if __name__ == "__main__":
    main()
