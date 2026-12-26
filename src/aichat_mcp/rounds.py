"""自动通知防循环与全局叫停模块：通过短编号校验来源归属并限制无人值守时的连续自动通知次数。

每条通知首尾均携带随机 6 位短编号；Agent 后续发起通知时须原样回填收到的编号，由本模块核验归属与有效性。
自用户上次直接介入起，全项目累计自动送达的通知达到 ``project.auto_stop`` 上限即停止，调用 ``stop`` 后旧编号永久失效。
"""

import json
import os
import re
import secrets
import time
from pathlib import Path

from aichat_mcp import i18n
from aichat_mcp.project import auto_stop, read_text, state_folder, write_lock, write_text

KEEP = 200  # 保留最近通知短编号的滑动窗口容量
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # 剔除易混淆字符（0/o、1/l/i）的短编号字符集
BACKGROUND = "AICHAT_BACKGROUND"  # 后台 CLI 会话环境变量标记（该环境下禁止声明由用户触发）


def new_code() -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(6))


def mark(code: str) -> str:
    """构造置于通知正文首尾的短编号标记。"""
    return f"[aichat:{code}]"


def user_spoke(repo: Path, sender: str, trigger: str) -> bool:
    """校验本次通知的触发来源：返回 ``True`` 表示由用户直接触发，``False`` 表示承接有效自动通知；非法或触发叫停／上限时抛 ``ValueError``。"""
    trigger = trigger.strip()
    if trigger.casefold() in {"user", *(name.casefold() for name in i18n.every("role.user"))}:
        if os.environ.get(BACKGROUND):
            raise ValueError(i18n.tr("rounds.background"))
        return True
    state = _load(repo)
    code = re.fullmatch(r"(?:\[aichat:)?(\w{6})\]?", trigger, re.IGNORECASE)
    notice = state["notices"].get(code[1].lower()) if code else None
    if notice is None or notice["to"] != sender:
        raise ValueError(i18n.tr("rounds.unknown", trigger=trigger))
    if notice["at"] <= state["stopped"]:
        raise ValueError(i18n.tr("rounds.stopped"))
    if not notice["auto"]:  # 当时只粘贴、没回车，它能读到，说明用户按过回车
        return True
    check_limit(repo)
    return False


def check_limit(repo: Path) -> None:
    """若当前累计自动通知次数已达项目上限，抛出 ``ValueError``。"""
    limit = auto_stop(repo)
    if limit and _load(repo)["count"] >= limit:
        raise ValueError(i18n.tr("rounds.limit", limit=limit))


def restart(repo: Path) -> None:
    """用户重新介入后将全项目自动通知计数归零。"""
    with write_lock(repo):
        _save(repo, _load(repo) | {"count": 0})


def record(repo: Path, code: str, to: str, *, auto: bool, by_user: bool) -> None:
    """持久化通知短编号并更新自动计数；仅无需人工回车的自动投递（``auto=True``）计入上限。"""
    with write_lock(repo):
        state = _load(repo)
        state["count"] = (0 if by_user else state["count"]) + auto
        notices = state["notices"] | {code: {"to": to, "auto": auto, "at": time.time()}}
        state["notices"] = dict(list(notices.items())[-KEEP:])
        _save(repo, state)


def stop(repo: Path) -> None:
    """记录全局叫停时间戳，使此前发出的全部通知编号失效。"""
    with write_lock(repo):
        _save(repo, _load(repo) | {"stopped": time.time()})


def waiting_for_user(repo: Path) -> bool:
    """判断是否处于叫停后尚未恢复的状态（需用户重新介入发话）。"""
    state = _load(repo)
    return bool(state["stopped"]) and all(notice["at"] <= state["stopped"] for notice in state["notices"].values())


def is_stopped(repo: Path, sent: float) -> bool:
    """判断发布于 ``sent`` 时刻的通知是否已被后续叫停指令覆盖。"""
    return sent <= _load(repo)["stopped"]


def _load(repo: Path) -> dict:
    path = repo / ".collab/rounds.json"
    return {"stopped": 0.0, "count": 0, "notices": {}} | (json.loads(read_text(path)) if path.exists() else {})


def _save(repo: Path, state: dict) -> None:
    write_text(state_folder(repo) / "rounds.json", json.dumps(state, ensure_ascii=False, indent=2) + "\n")
