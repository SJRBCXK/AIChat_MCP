"""自动停止和叫停：用户不在时，几个 Agent 不能一直互相通知下去。

每条通知首尾都带一个短编号。Agent 再通知别人时照抄它收到的编号，这里核对是不是真给它送过；
消息首尾没有编号，就是用户说的话。排队、中途插话、打断后再说都一样，不用管各家软件怎么实现。

从用户上次开口算起，没人按回车也会送达的通知满一定次数就停，次数见 ``project.auto_stop``。整个项目共用一个计数。
"""

import json
import os
import re
import secrets
import time
from pathlib import Path

from aichat_mcp import i18n
from aichat_mcp.project import auto_stop, read_text, state_folder, write_lock, write_text

KEEP = 200  # 记住最近多少条通知的编号
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # 不用容易看混的 0 和 o、1 和 l、i
BACKGROUND = "AICHAT_BACKGROUND"  # 后台会话的环境变量记号：旁边没有用户


def new_code() -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(6))


def mark(code: str) -> str:
    """放在通知首尾的编号。"""
    return f"[aichat:{code}]"


def user_spoke(repo: Path, sender: str, trigger: str) -> bool:
    """``sender`` 这次要通知别人，是不是用户开的头。``trigger`` 是 ``user``，或它收到的通知编号；对不上或该停了就抛 ``ValueError``。"""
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
    limit = auto_stop(repo)
    if limit and state["count"] >= limit:
        raise ValueError(i18n.tr("rounds.limit", limit=limit))
    return False


def record(repo: Path, code: str, to: str, *, auto: bool, by_user: bool) -> None:
    """记下送给 ``to`` 的一条通知。``auto`` 表示没人按回车也会送达，只有这种才计数。"""
    with write_lock(repo):
        state = _load(repo)
        state["count"] = (0 if by_user else state["count"]) + auto
        notices = state["notices"] | {code: {"to": to, "auto": auto, "at": time.time()}}
        state["notices"] = dict(list(notices.items())[-KEEP:])
        _save(repo, state)


def stop(repo: Path) -> None:
    """记下叫停的时间。在这之前送出的通知全部作废，收到的一方不能再凭它往下发。"""
    with write_lock(repo):
        _save(repo, _load(repo) | {"stopped": time.time()})


def is_stopped(repo: Path, sent: float) -> bool:
    """``sent`` 这个时刻送出的通知是不是已经被叫停。"""
    return sent <= _load(repo)["stopped"]


def _load(repo: Path) -> dict:
    path = repo / ".collab/rounds.json"
    return {"stopped": 0.0, "count": 0, "notices": {}} | (json.loads(read_text(path)) if path.exists() else {})


def _save(repo: Path, state: dict) -> None:
    write_text(state_folder(repo) / "rounds.json", json.dumps(state, ensure_ascii=False, indent=2) + "\n")
