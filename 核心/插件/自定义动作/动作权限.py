# 动作权限分级 | 抄 NRM 的 neronet-actions.json profiles
# 每个动作标 risk：low=闲聊/查、mid=发/写、high=删/踢/退/管
# 配置：行为规则.yaml 的 动作风险 看开关
# 默认：high 给主人、mid 给主人+群管理、low 全开

RISK = {
    # ---- low：只读/闲聊 ----
    "web_search": "low", "meme_wiki": "low", "recall_history": "low",
    "read_document": "low", "desktop_state": "low", "today_schedule": "low",
    "screenshot": "low", "screen_look": "low", "desktop_set": "mid",
    "fetch_msg": "low", "fetch_history": "low", "query_msg": "low",
    "list_requests": "low", "qzone_list": "low", "qzone_detail": "low",
    "group_announce_list": "low",
    "fetch_ptt_text": "low",

    # ---- mid：写/发 ----
    "remember": "mid", "save_image": "mid", "set_reminder": "mid",
    "draw_image": "mid", "set_signature": "mid", "post_qzone": "mid",
    "open_app": "mid", "mouse_click": "mid", "mouse_scroll": "mid",
    "type_text": "mid", "scroll_page": "mid",
    "send_json_card": "mid", "fav_sticker": "mid",
    "qzone_comment": "mid", "qzone_like": "mid", "qzone_set_right": "mid",
    "group_announce": "mid", "mark_read": "mid",
    "bili_browse": "low", "bili_watch": "low", "bili_act": "mid",
    "bili_post": "mid", "bili_dm": "mid",
    "douyin_browse": "low", "douyin_watch": "low", "douyin_share": "mid",
    "douyin_act": "mid",

    # ---- high：删/踢/管/退 ----
    "run_command": "high",
    "group_kick": "high", "group_mute": "high", "group_mute_all": "high",
    "group_set_admin": "high", "group_set_card": "high",
    "group_set_name": "high", "group_set_title": "high",
    "group_leave": "high", "qzone_delete": "high",
    "approve_friend": "high", "approve_group": "high",
}

# 默认门槛：谁能不能用某一档
DEFAULT_GATE = {
    "low": "anyone",       # 群友也能用
    "mid": "member",       # 群成员（含主人）
    "high": "owner",       # 只主人
}


def action_risk(name):
    return RISK.get(str(name), "mid")


def can_run(name, is_owner=False, is_member=True):
    """这一档的动作这人能不能用。"""
    risk = action_risk(name)
    gate = DEFAULT_GATE.get(risk, "mid")
    if gate == "anyone":
        return True
    if gate == "member":
        return bool(is_member or is_owner)
    return bool(is_owner)


def allow(action_name, role="anyone", config=None):
    """配置覆盖默认门槛。config: {动作名: 'anyone'|'member'|'owner'}"""
    if config and action_name in config:
        gate = config[action_name]
    else:
        gate = DEFAULT_GATE.get(action_risk(action_name), "mid")
    if gate == "anyone":
        return True
    if gate == "member":
        return role in ("member", "owner")
    return role == "owner"


def _注册能力():
    try:
        from 核心.框架.能力 import 注册能力
        注册能力("动作.can_run", can_run)
    except Exception:            # noqa: BLE001
        pass


_注册能力()
