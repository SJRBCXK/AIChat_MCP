"""通知链轮次熔断与全局叫停模块：防止多 Agent 自动接力陷入无限循环。

用户主动发起的通知开启新通知链（``count=1``）；收到通知的一方随后自动发起的通知沿用同一链并递增计数，
达到 ``MAX_ROUNDS`` 上限或收到用户 ``stop`` 叫停指令时立即拦截，等待人类重新授权。
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path

from aichat_mcp import i18n
from aichat_mcp.project import read_text, state_folder, write_lock, write_text

MAX_ROUNDS = 10  # 单条自动通知链允许的最大连续传递次数
FRESH = 2 * 3600  # 距上次收到通知超过该时长（秒）后，视为用户新发起的独立回合


@dataclass(frozen=True)
class Chain:
    """通知链元数据：记录链路发起时间戳与当前连续自动传递计数。"""

    started: float
    count: int


def next_in_chain(repo: Path, sender: str, *, user_asked: bool) -> Chain:
    """计算 ``sender`` 本次通知所属的通知链与序号；若命中叫停标记或达到轮次上限则抛出 ``ValueError``。"""
    state = _load(repo)
    now = time.time()
    received = state["received"].get(sender)
    if user_asked or received is None or now - received["at"] > FRESH:
        return Chain(now, 1)
    if received["started"] <= state["stopped"]:
        raise ValueError(i18n.tr("rounds.stopped"))
    if received["count"] >= MAX_ROUNDS:
        raise ValueError(i18n.tr("rounds.limit", limit=MAX_ROUNDS))
    return Chain(received["started"], received["count"] + 1)


def remember(repo: Path, receiver: str, chain: Chain) -> None:
    """记录 ``receiver`` 收到了某条通知链，供它后续自动回信时延续计数。"""
    with write_lock(repo):
        state = _load(repo)
        state["received"][receiver] = {"started": chain.started, "count": chain.count, "at": time.time()}
        _save(repo, state)


def stop(repo: Path) -> None:
    """记录全局叫停时间戳，使此前发起的所有通知链立即失效，无法再自动往下发。"""
    with write_lock(repo):
        _save(repo, _load(repo) | {"stopped": time.time()})


def is_stopped(repo: Path, started: float) -> bool:
    """判断在 ``started`` 时刻发起的通知链是否已被用户叫停。"""
    return started <= _load(repo)["stopped"]


def _load(repo: Path) -> dict:
    path = repo / ".collab/rounds.json"
    return json.loads(read_text(path)) if path.exists() else {"stopped": 0.0, "received": {}}


def _save(repo: Path, state: dict) -> None:
    write_text(state_folder(repo) / "rounds.json", json.dumps(state, ensure_ascii=False, indent=2) + "\n")
