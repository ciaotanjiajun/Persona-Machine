"""唯一启动入口：拉起 HTTP 回调服务与各后台线程。

一个人格一个进程：`launcher.py --人格 伊蕾娜`。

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
        print("用法：launcher.py --人格 <人格名>")
        sys.exit(0)
    print("缺少 --人格 <人格名>（一个人格一个进程，必须点名）", file=sys.stderr)
    sys.exit(2)
os.environ["QQBOT_人格"] = _人格

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "source"))

from core.framework.runtime_state import CFG, log, cfg_get, media_dir, 机器根
from system import env as _系统环境
_系统环境.挂载(配置读取=cfg_get, 日志=log, 根=机器根)
_系统环境.挂载媒体目录(media_dir)
try:
    from core.framework.capability import 取能力 as _取能力
    _系统环境.挂载能力表(_取能力)
except Exception:
    pass
from channels.message_channel import (Handler, heart_age_loop, )

# 平台能力登记：各平台在自己的模块里登记收发能力（文件头 import 即登记）
import channels.QQ  # noqa: E402,F401
import channels.bilibili  # noqa: E402,F401
import channels.douyin  # noqa: E402,F401
# 插件服务（定时任务/好友/生活/夜间/日程/学习/梗预热）走「服务表」发现并拉起，
# 不再 from core.plugin.X import y_loop 硬 import（彻底解耦，插件可拆仓）。


def _插件内部命令(动作, 名):
    """控制台发来的插件管理内部命令（在本进程执行）。返回 (HTTP码, 响应体)。"""
    from core.framework.plugin_loader import 取加载器
    加载 = 取加载器()
    if 动作 == "卸下":
        好 = 加载.卸下(名)
    elif 动作 == "重载":
        好 = 加载.重载(名)
    elif 动作 == "启用":
        好 = 加载.启用(名)
    elif 动作 == "停用":
        好 = 加载.停用(名)
    elif 动作 == "重载全部":
        数 = 加载.重载全部()
        return 200, {"ok": True, "输出": "热重载 %d 个" % 数}
    else:
        return 400, {"ok": False, "message": "不认识的插件动作：%s" % 动作}
    说法 = {"卸下": "已卸下", "重载": "已重载",
            "启用": "已启用", "停用": "已停用"}.get(动作, "已处理")
    return 200, {"ok": bool(好),
                 "输出": ("%s：%s" % (说法, 名)) if 好
                         else ("没找到或失败：%s" % 名)}


def _装配通道():
    """组合根：把框架/插件能力注入通道与运行状态，二者都不反向 import 对方。"""
    import core.framework.runtime_state as _运行状态
    import channels.message_channel as _通道
    from core.framework.pipeline_entry import 走管线
    from core.framework.brain import 是系统报错
    from core.framework.model_judge import 拆条, yes_no as _判否
    from core.framework.extension_api import 模块 as _取扩展

    def _活动():
        return getattr(_取扩展("life_scene"), "current_activity")()

    def _情绪(提示, max_tokens=30):
        return getattr(_取扩展("emotion_engine"), "compose")(提示, max_tokens=max_tokens)

    def _上下文():
        return getattr(_取扩展("memory_learning"), "context_usage")()

    _通道.设宿主回调(入站处理=走管线, 风控判定=是系统报错,
                     拆条=拆条, 模型判否=_判否,
                     活动读取=_活动, 情绪生成=_情绪, 上下文用量=_上下文,
                     插件命令=_插件内部命令)
    _运行状态.绑定通道接口(onebot_api=_通道.onebot_api,
                            send_text=_通道.send_text,
                            input_status=_通道.input_status,
                            do_random_poke=_通道.do_random_poke)


def main():
    try:
        _装配通道()
    except Exception as e:                       # noqa: BLE001
        log("装配通道回调失败（消息收发/入站会不可用）: %s" % e)
    # 跨会话上下文：把每人说过的话从聊天档案回填（模块加载完之后再做，避免循环导入）
    try:
        from core.framework.runtime_state import load_user_lines
        load_user_lines()
    except Exception as e:                       # noqa: BLE001
        log("回填跨会话发言失败: %s" % e)
    # 载入钩子插件（plugin.json 声明 + @on_command/@on_message/@on_event）
    try:
        from core.framework.plugin_loader import 取加载器
        from core.framework.plugin_api_facade import 插件API门面
        # 建插件 API 门面（照 astrbot/api），把底层能力挂进来再注入给插件，
        # 这样插件里 self.API.发文本(ctx,"hi") 就能用，不用自己摸底层。
        门面 = 插件API门面()
        try:
            import core.framework.brain as 脑
            from channels.message_channel import send_text, send_notice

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
        已载 = 取加载器(门面).载入全部("core/plugin")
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
        from core.framework.runtime_state import 人格 as _人格名, 端口占用者 as _占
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
        from system.capability_bridge import summary as mcp_summary
        log("MCP 平台：%s" % mcp_summary())
    except Exception as e:                       # noqa: BLE001
        log("MCP 探测失败: %s" % e)
    try:
        from core.framework.runtime_state import endpoint_summary
        log("端点：%s" % endpoint_summary())        # 一个号一段，各报各的
    except Exception as e:                       # noqa: BLE001
        log("端点探测失败: %s" % e)
    try:
        # 探一下对面有哪些扩展接口（空间/戳一戳这些）——只问接口，不问它是谁
        from channels.protocol_adapter import probe as _proto_probe
        from channels.message_channel import onebot_api as _proto_api
        _proto_probe(_proto_api)
    except Exception as e:                       # noqa: BLE001
        log("扩展接口探测失败: %s" % e)
    try:
        from system import desktop_capability as 屏幕工具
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
        from core.framework.runtime_state import load_group_recent, rebuild_sessions
        load_group_recent()
        rebuild_sessions()
    except Exception as e:     # noqa: BLE001
        log("从聊天全档派生失败: %s" % e)
    # 插件服务（定时任务/好友/生活/夜间/日程/学习/梗预热）：从服务表发现并各开守护线程，
    # 不再逐个硬 import（插件可拆仓）。框架自有服务（协议端看门狗）单独拉。
    threading.Thread(target=heart_age_loop, daemon=True, name="proto-watch").start()
    try:
        from core.framework.service import 拉起全部 as _拉服务, 服务清单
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
