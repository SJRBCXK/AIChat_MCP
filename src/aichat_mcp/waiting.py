"""忙时后台排队投递模块：用户持续操作超时后，将桌面通知转入本进程守护线程等待空闲再送。

等待线程运行在发起方的 ``aichat`` 进程内，宿主软件退出即随之结束。轮询期间不占桌面互斥锁、不挂载键鼠钩子、
不调用大模型；轮到发送前重新校验最新登记地址、自动停止上限与叫停状态，不跨通道降级，粘贴执行后不再重试。
"""

import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from aichat_mcp import i18n, jobs, posts, rounds, router
from aichat_mcp.addresses import load_addresses
from aichat_mcp.idle import IDLE, Stillness
from aichat_mcp.jobs import DONE, FAILED, POLL, RUNNING, STOPPED, WAITING, Job
from aichat_mcp.project import find_role, in_project_language, read_roles, write_lock
from aichat_mcp.system import ActivitySample, Busy, Desktop, InUse, Unkeepable, current

LIMIT = 30 * 60  # 单条排队通知的最长等待时长（秒）
AGAIN = 5  # 投递阶段遇忙后的退避间隔（秒）
LOOK_AGAIN, LOOK_ANYWAY, LOOKS = 60, 300, 5  # 输入框非空重试策略：检测到操作后的最小间隔、无操作时的兜底间隔、最大探查次数
BEAT = 5  # 队列心跳刷新间隔（秒）


@dataclass(frozen=True)
class Notice(Job):
    """排队等待投递的单条桌面通知记录。"""

    sender: str = ""  # 发起通知的角色 id，用于下次 check 汇报投递结果
    code: str = ""  # 通知短编号
    by_user: bool = False  # 是否由用户直接发起（不受自动通知次数上限限制）
    seen: bool = False  # 入队前接收方是否已读过该帖
    told: bool = False  # 最终结果是否已向发起方汇报


QUEUE = jobs.Queue("waiting", lambda path: _start(path), Notice, by_role=True)


def ahead(repo: Path, to: str, post: str) -> bool:
    """检查接收方 ``to`` 是否已有排队中的通知；若同帖已在排队则抛出 ``ValueError`` 防止重复入队。"""
    queued = [job for _, job in QUEUE.unfinished(repo) if job.to == to]
    if any(job.post == post for job in queued):
        raise ValueError(i18n.tr("waiting.twice"))
    return bool(queued)


def add(repo: Path, notice: Notice) -> str:
    """将通知写入排队队列并启动等待线程；后台 CLI 会话退出后无法维持线程，直接抛出 ``ValueError``。"""
    if os.environ.get(rounds.BACKGROUND):
        raise ValueError(i18n.tr("waiting.background"))
    with write_lock(repo):  # 在同一写锁内完成防重检查与入队，避免并发重复排队
        ahead(repo, notice.to, notice.post)
        QUEUE.add(repo, notice)
    if notice.by_user:
        rounds.restart(repo)  # 用户发话即刻清零计数，避免延迟清零抹掉等待期间的自动计数
    return i18n.tr("waiting.added", name=find_role(repo, notice.to).name, seconds=IDLE, minutes=LIMIT // 60)


def active(repo: Path) -> list[str]:
    """返回当前有通知处于排队状态的接收角色显示名列表。"""
    return QUEUE.active(repo)


@in_project_language
def status(repo: Path, role: str, *, mark_told: bool = True) -> list[str]:
    """汇总当前排队通知及 ``role`` 发起的已结束排队结果；已结束结果默认仅汇报一次。"""
    me, names, lines = find_role(repo, role), {role.id: role.name for role in read_roles(repo)}, []
    for path, job in QUEUE.jobs(repo):
        gone = job.state in (WAITING, RUNNING) and not jobs.alive(path)
        ended = gone or job.state in (DONE, FAILED, STOPPED)
        if ended and (job.told or job.sender != me.id):
            continue
        if gone:
            state = i18n.tr("waiting.crashed")
        else:
            state = {
                DONE: job.note, FAILED: i18n.tr("waiting.failed", reason=job.note), STOPPED: i18n.tr("waiting.stopped", reason=job.note)
            }.get(job.state) or i18n.tr("waiting.still")
        lines.append(i18n.tr("waiting.line", name=names.get(job.to, job.to), post=job.post, state=state))
        if ended and mark_told:
            QUEUE.save(path, replace(job, told=True, state=FAILED if gone else job.state))
    return lines


class _Turn:
    """投递时机控制器：追踪用户空闲、桌面可达性与异常退避窗口。"""

    def __init__(self, desktop: Desktop) -> None:
        self._desktop, self._looks = desktop, 0
        self._rest(0)

    def _rest(self, earliest: float, latest: float | None = None, changed: Callable[[], bool] = lambda: True) -> None:
        """设置退避窗口：至少等待 ``earliest`` 秒，满足 ``changed`` 条件或到达 ``latest`` 后允许再次尝试。"""
        now = time.time()
        self._still, self.moved = Stillness(now), False
        # 这里只需初始活动记号。锁屏与可达性一并留给轮询，不能先读一次又丢掉。
        self._still.see(ActivitySample(self._desktop.activity(), None), now)
        self._earliest, self._latest, self._changed = now + earliest, now + (earliest if latest is None else latest), changed

    def look(self) -> ActivitySample:
        if sample := getattr(self._desktop, "queue_activity", None):
            return sample()
        if self._desktop.locked():
            return ActivitySample(None, None, reachable=False, locked=True)
        return ActivitySample(self._desktop.activity(), None, reachable=self._desktop.reachable())

    def come(self, state: ActivitySample) -> bool:
        now = time.time()
        if self._still.see(state, now, restart=not state.reachable) or not state.reachable:
            self.moved = True
        return now - self._still.since >= IDLE and now >= self._earliest and (self._changed() or now >= self._latest)

    def put_off(self, reason: Busy | InUse | Unkeepable) -> None:
        """按阻塞原因调整下一次重试窗口；输入框非空达到上限时重新抛出以结束等待。"""
        if isinstance(reason, InUse):
            self._looks += 1
            if self._looks >= LOOKS:
                raise reason
            self._rest(LOOK_AGAIN, LOOK_ANYWAY, lambda: self.moved)
        elif isinstance(reason, Unkeepable):  # 仅在剪贴板序列号变化后再尝试读取，避免频繁触发密码管理器等敏感源
            version = self._desktop.clipboard_version()
            self._rest(0, LIMIT, lambda: self._desktop.clipboard_version() != version)
        else:
            self._rest(AGAIN)


def _work(repo: Path, path: Path, notice: Notice, desktop: Desktop | None) -> tuple[str, str]:
    """轮询等待空闲窗口并执行重投，返回最终 ``(状态, 说明)``。"""
    if desktop is None:
        raise ValueError(i18n.tr("notify.window_needs_windows", to=notice.to))
    turn, beaten = _Turn(desktop), time.time()
    while True:
        if rounds.is_stopped(repo, notice.sent):
            return STOPPED, ""
        state = turn.look()
        if state.locked:
            return FAILED, i18n.tr("win32.locked")
        if time.time() > notice.sent + LIMIT:
            return FAILED, i18n.tr("waiting.too_long", minutes=LIMIT // 60)
        if time.time() - beaten >= BEAT:
            QUEUE.beat(repo, path)
            beaten = time.time()
        if turn.come(state):
            if not notice.seen and posts.has_read(repo, notice.to, notice.post):
                return DONE, i18n.tr("waiting.already_read")
            try:
                return _send(repo, path, notice, desktop)
            except (Busy, InUse, Unkeepable) as reason:
                turn.put_off(reason)
        time.sleep(POLL)


def _send(repo: Path, path: Path, notice: Notice, desktop: Desktop) -> tuple[str, str]:
    address = load_addresses(repo).get(notice.to)
    again = address and router.channel_of(address).again
    if address is None or again is None:
        return STOPPED, i18n.tr("cli.moved")
    if not notice.by_user:
        rounds.check_limit(repo)
    record = partial(rounds.record, repo, notice.code, notice.to, by_user=False)
    with QUEUE.beating(repo, path):  # 切窗与核对耗时数秒，期间保持心跳
        return DONE, again(repo, address, notice.post, notice.text, record=record, desktop=desktop)


def _start(path: Path) -> None:
    work = partial(_work, desktop=current())
    threading.Thread(target=QUEUE.run, args=(path, work), daemon=True).start()  # 守护线程随宿主进程退出而终止
