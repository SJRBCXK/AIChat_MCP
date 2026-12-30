"""等候规则只接收平台采样。假时钟驱动，不引入任一系统的桌面库。"""

import time
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from aichat_mcp.idle import IdleWatcher
from aichat_mcp.system import ActivitySample, Busy, Interrupted


class Clock:
    def __init__(self, sample: ActivitySample) -> None:
        self.now = 0.0
        self.sample = sample
        self.watch = IdleWatcher(lambda: self.sample, clock=lambda: self.now, pause=self.pause,
                                 locked_message="锁屏", busy_message="忙")

    def pause(self, seconds: float) -> None:
        self.now += seconds
        if self.sample.idle_seconds is not None:
            self.sample = replace(self.sample, idle_seconds=self.sample.idle_seconds + seconds)


def test_idle_credits_previous_inactivity_but_observes_new_input() -> None:
    for age, expected in ((60, 1), (3, 2), (None, 5), (0, 5)):
        clock = Clock(ActivitySample(0, age))
        clock.watch.wait_idle(5, 8)
        assert expected <= clock.now < expected + .21
        clock.watch.check()
        assert not clock.watch.interrupted


@pytest.mark.parametrize(("before", "after"), [(1, 2), ((0, 1), (0, 2))])
def test_changed_generation_restarts_the_wait_and_disarms_the_old_sample(before: object, after: object) -> None:
    """钩子代数和系统计数元组都只是不可解释的活动记号。"""
    clock = Clock(ActivitySample(before, 60))
    clock.watch.wait_idle(5, 8)
    moved = clock.now
    clock.sample = replace(clock.sample, stamp=after)
    with pytest.raises(Interrupted):
        clock.watch.check()
    assert clock.watch.interrupted
    clock.watch.wait_idle(5, moved + 8)
    assert 5 <= clock.now - moved < 5.21
    clock.watch.check()


def test_held_and_unreachable_defer_but_lock_ends_the_delivery() -> None:
    """放行前按着键、切不了窗口都不算停手。放行后切窗和按键是工具在做，这两样不算，只看新的操作和锁屏。"""
    for state in (ActivitySample(0, 30, held=True), ActivitySample(0, 30, reachable=False)):
        clock = Clock(state)
        with pytest.raises(Busy, match="忙"):
            clock.watch.wait_idle(5, 2)
        assert clock.now == 2
        clock.sample = ActivitySample(0, 30)
        clock.watch.wait_idle(5, 8)
        clock.sample = replace(state, idle_seconds=clock.sample.idle_seconds)
        clock.watch.check()
        assert not clock.watch.interrupted
        clock.sample = replace(clock.sample, locked=True)
        with pytest.raises(Interrupted):  # 还没粘贴的会重新等，那时再说锁屏；粘贴过的不能说成没有送
            clock.watch.check()
        with pytest.raises(ValueError, match="锁屏") as error:
            clock.watch.wait_idle(5, 20)
        assert not isinstance(error.value, Busy)


def test_leaving_full_screen_starts_the_pause_again() -> None:
    """放映、管理员确认刚结束时不能马上切窗，和排队时一样重新等满五秒。"""
    clock = Clock(ActivitySample(0, 60, reachable=False))
    with pytest.raises(Busy):
        clock.watch.wait_idle(5, 3)
    clock.sample = replace(clock.sample, reachable=True)
    clock.watch.wait_idle(5, 20)
    assert 7.8 <= clock.now < 8.21


def test_unlocking_does_not_resume_the_delivery() -> None:
    """放行后锁过屏，哪怕马上解锁，这一次也不再送。"""
    clock = Clock(ActivitySample(0, 60))
    clock.watch.wait_idle(5, 8)
    clock.sample = replace(clock.sample, locked=True)
    with pytest.raises(Interrupted):
        clock.watch.check()
    clock.sample = replace(clock.sample, locked=False)
    with pytest.raises(ValueError, match="锁屏") as error:
        clock.watch.wait_idle(5, 20)
    assert not isinstance(error.value, Busy)


def test_recent_input_without_a_counter_change_still_blocks_idle() -> None:
    clock = Clock(ActivitySample("相同计数", 90))

    def repeated() -> ActivitySample:
        return replace(clock.sample, idle_seconds=.05 if clock.now > .2 else 90)

    watch = IdleWatcher(repeated, clock=lambda: clock.now, pause=clock.pause, locked_message="锁屏", busy_message="忙")
    with pytest.raises(Busy):
        watch.wait_idle(5, 6)
    assert clock.now == 6 and watch.interrupted


@pytest.mark.parametrize("age", [.05, 30.0, None, -1.0, float("inf"), float("nan")])
def test_idle_drop_or_loss_disarms_after_wait_idle(age: float | None) -> None:
    """同一活动记号下，时长回落或失效也要让开，再观察完整的五秒。"""
    clock = Clock(ActivitySample((0, 0), 60))
    clock.watch.wait_idle(5, 8)
    moved = clock.now
    clock.sample = replace(clock.sample, idle_seconds=age)
    assert clock.watch.interrupted
    # 即使下一次采样立刻恢复了很长的历史空闲，也不能撤销这次打断。
    clock.sample = replace(clock.sample, idle_seconds=90)
    with pytest.raises(Interrupted):
        clock.watch.check()
    clock.watch.wait_idle(5, moved + 6)
    assert 5 <= clock.now - moved < 5.21
    clock.watch.check()


def test_rounding_or_an_unchanged_idle_reading_does_not_interrupt() -> None:
    clock = Clock(ActivitySample(0, 60))
    clock.watch.wait_idle(5, 8)
    # 系统时长可能按毫秒取整，不能要求它与单调时钟同步递增。
    for age in (61.0, 60.9995, 61.0, 61.0):
        clock.now += 1
        clock.sample = replace(clock.sample, idle_seconds=age)
        clock.watch.check()
        assert not clock.watch.interrupted
    clock.sample = replace(clock.sample, idle_seconds=.05)
    with pytest.raises(Interrupted):
        clock.watch.check()


def test_recent_activity_reported_after_unknown_idle_time_interrupts() -> None:
    clock = Clock(ActivitySample(0, None))
    clock.watch.wait_idle(5, 6)
    assert 5 <= clock.now < 5.21
    clock.watch.check()
    clock.sample = replace(clock.sample, idle_seconds=.05)
    with pytest.raises(Interrupted):
        clock.watch.check()


def test_foreground_timeout_and_queue_share_the_same_idle_window(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """持续操作 42 秒。前台放弃后，后台只在停手满五秒时才进桌面锁，随后观察一秒。"""
    from aichat_mcp import chatbox, jobs, rounds, waiting
    from aichat_mcp.addresses import register
    from aichat_mcp.delivery import notify
    from test_notify import FakeDesktop, finished_post

    clock, start = Clock(ActivitySample(0, 0)), time.time()
    desk = FakeDesktop(repo.name)
    locks: list[tuple[float, float]] = []
    delivered: list[float] = []

    def stamp() -> float:
        return min(clock.now, 42)

    @contextmanager
    def lock(timeout):
        locks.append((clock.now, timeout))
        yield IdleWatcher(lambda: ActivitySample(stamp(), clock.now - stamp()), clock=lambda: clock.now,
                          pause=clock.pause, locked_message="锁屏", busy_message="忙")

    def paste(address, window, user, text, *, project):
        assert project == repo.name
        user.check()
        delivered.append(clock.now)
        return True, True, True

    monkeypatch.setattr(desk, "exclusive", lock)
    monkeypatch.setattr(desk, "activity", stamp)
    monkeypatch.setattr(desk, "paste_verified", paste, raising=False)
    monkeypatch.setattr(chatbox, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(waiting, "time", SimpleNamespace(time=lambda: start + clock.now, sleep=clock.pause))
    register(repo, "前端", "codex", method="sidebar", window="server.py", auto_send=True, desktop=desk)
    post = finished_post(repo, "turn")
    message = notify(repo, "后端", "前端", post, "测试", trigger="user", desktop=desk)
    assert "排队" in message and locks == [(0, 40)] and clock.now == 40 and not delivered
    (path, _), = waiting.QUEUE.jobs(repo)
    waiting.QUEUE.run(path, partial(waiting._work, desktop=desk))
    assert waiting.QUEUE.load(path).state == jobs.DONE
    assert locks == [(0, 40), (47, 8)]
    assert len(delivered) == 1 and 48 <= delivered[0] < 48.21
    assert rounds._load(repo)["count"] == 1
