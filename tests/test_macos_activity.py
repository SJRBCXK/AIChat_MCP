"""只用临时目录、模拟键鼠计数和事件收件箱，不向真实应用投递。"""

import sys
from dataclasses import replace
from pathlib import Path

import pytest

if sys.platform != "darwin":
    pytest.skip("需要 macOS 系统框架", allow_module_level=True)

from aichat_mcp import i18n
from aichat_mcp.macos import activity, ax
from aichat_mcp.system import Busy, Interrupted


class _Desktop(activity.Activity):
    front = 17
    now = 0.0
    events: dict[int, int]
    flags = 0
    button = False
    unavailable = False

    def foreground(self) -> int:
        return self.front

    def pause(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Desktop:
    desk = _Desktop()
    desk.events = {}
    monkeypatch.setattr(activity, "_lock_directory", lambda: tmp_path)
    monkeypatch.setattr(activity, "monotonic", lambda: desk.now)
    monkeypatch.setattr(activity, "_counter", lambda state, event: desk.events.get(event, 0) if state == 1 else 0)
    monkeypatch.setattr(activity, "_flags", lambda state: desk.flags if state == 1 else 0)
    monkeypatch.setattr(activity, "_button", lambda state, button: desk.button and state == 1 and button == 0)
    monkeypatch.setattr(activity, "_elapsed", lambda state, kind: 60.0)
    monkeypatch.setattr(desk, "locked", lambda: desk.unavailable)
    return desk


def test_session_requires_a_logged_in_console(monkeypatch: pytest.MonkeyPatch) -> None:
    """会话字典由测试构造，未锁屏时系统可省略锁屏标志。"""
    desk = activity.Activity()
    monkeypatch.setattr(activity, "_session", lambda: None)
    assert desk.locked()
    with ax.sample():
        keys = ("kCGSSessionOnConsoleKey", "kCGSessionLoginDoneKey", "CGSSessionScreenIsLocked")
        for values, expected in (
            ((True, True), False), ((True, True, False), False), ((True, True, True), True),
            ((False, True), True), ((True, False), True), ((True,), True), ((True, True, "unknown"), True),
        ):
            data = ax.msg(ax.cls(b"NSMutableDictionary"), "dictionary")
            monkeypatch.setattr(activity, "_session", lambda: ax.msg(data, "retain"))
            for key, value in zip(keys, values):
                obj = ax.string(value) if isinstance(value, str) else ax.P(ax.msg(ax.cls(b"NSNumber"), "numberWithBool:", ax.B(value)))
                ax.msg(data, "setObject:forKey:", obj, ax.string(key), result=None)
            assert desk.locked() is expected, values


def test_idle_and_interruption(desktop: _Desktop) -> None:
    with desktop.exclusive(1) as user:
        for flag in (1 << 17, 1 << 18, 1 << 19, 1 << 20, 1 << 23):
            desktop.flags = flag
            assert not desktop.reachable()
            with pytest.raises(Busy):
                user.wait_idle(0, desktop.now + .1)
        desktop.flags = 0
        desktop.button = True
        assert not desktop.reachable()
        desktop.button = False
        for event in (1, 5, 10, 11, 12, 22, 23, 27):
            start = desktop.now
            user.wait_idle(1, start + 2)
            assert desktop.now - start >= 1 and not user.interrupted
            desktop.events[event] = 1
            assert user.interrupted
            with pytest.raises(Interrupted):
                user.check()
        desktop.unavailable = True
        with pytest.raises(ValueError) as locked:
            user.wait_idle(0, desktop.now + 1)
        assert str(locked.value) == i18n.tr("mac.locked")


def test_activity_during_wait_resets_idle_time(desktop: _Desktop, monkeypatch: pytest.MonkeyPatch) -> None:
    def move_during_wait(seconds: float) -> None:
        desktop.now += seconds
        if desktop.now >= .5:
            desktop.events[5] = 1

    monkeypatch.setattr(desktop, "pause", move_during_wait)
    with desktop.exclusive(1) as user:
        user.wait_idle(1, 2)
        assert 1.5 <= desktop.now < 2
        user.check()


def test_a_single_lock_read_cancels_only_this_delivery(desktop: _Desktop, monkeypatch: pytest.MonkeyPatch) -> None:
    with desktop.exclusive(1) as user:
        user.wait_idle(5, 2)
        readings = [True, False]
        monkeypatch.setattr(desktop, "locked", lambda: readings.pop(0) if readings else False)
        with pytest.raises(Interrupted):
            user.check()
        assert readings == [False]  # 一次采样不能再读一次，把刚看到的锁屏抹掉。
        with pytest.raises(ValueError) as error:
            user.wait_idle(5, desktop.now + 10)
        assert str(error.value) == i18n.tr("mac.locked")
    with desktop.exclusive(1) as next_user:
        next_user.wait_idle(5, desktop.now + 2)
        next_user.check()


def test_queue_uses_one_lock_read_per_poll(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from aichat_mcp import jobs, waiting
    from aichat_mcp.macos.desktop import MacDesktop

    desk = MacDesktop()
    notice = waiting.Notice("x", "a", "通知", sent=10, seen=True)
    clock = SimpleNamespace(now=10.0)
    sent: list[float] = []

    def pause(seconds):
        clock.now += seconds

    def send(*args):
        sent.append(clock.now)
        return jobs.DONE, ""

    monkeypatch.setattr(waiting, "time", SimpleNamespace(time=lambda: clock.now, sleep=pause))
    monkeypatch.setattr(waiting, "_send", send)
    monkeypatch.setattr(waiting, "BEAT", 60)
    monkeypatch.setattr(desk, "activity", lambda: (0,))
    monkeypatch.setattr(activity, "_held", lambda: False)
    monkeypatch.setattr(activity, "_elapsed", lambda *_: 90.)
    for tick in (0, 2, 10, None):
        reads: list[float] = []

        def locked():
            reads.append(clock.now)
            return len(reads) - 1 == tick

        monkeypatch.setattr(desk, "locked", locked)
        clock.now = 10.
        state, _ = waiting._work(tmp_path, tmp_path / "任务", notice, desk)
        assert len(set(reads)) == len(reads)
        if tick is not None:
            assert state == jobs.FAILED and not sent
            assert clock.now == 10 + tick * jobs.POLL
        else:
            assert state == jobs.DONE and sent == [15.]  # 桌面历史空闲 90 秒也不能抵扣排队时间。


def test_session_input_and_reachability_guard_every_step(desktop: _Desktop, monkeypatch: pytest.MonkeyPatch) -> None:
    """只改变会话层、保留硬件层不变，前台和后台都应看见。"""
    session = {"generation": 0, "held": False, "idle": 30.0}
    monkeypatch.setattr(activity, "_counter", lambda source, kind: session["generation"] if (source, kind) == (0, 5) else 0)
    monkeypatch.setattr(activity, "_flags", lambda source: (1 << 20) if source == 0 and session["held"] else 0)
    monkeypatch.setattr(activity, "_elapsed", lambda source, kind: session["idle"] if source == 0 else 30.0)
    stamp = desktop.activity()
    with desktop.exclusive(1) as user:
        user.wait_idle(5, 2)
        assert 1 <= desktop.now < 1.21
        session["generation"] = 1
        assert desktop.activity() != stamp
        with pytest.raises(Interrupted):
            user.check()
        session["held"] = True
        assert not desktop.reachable()
        with pytest.raises(Busy):
            user.wait_idle(5, desktop.now + 6)
        session.update(held=False, idle=.1)
        with pytest.raises(Busy):
            user.wait_idle(5, desktop.now + 6)
        session["idle"] = 60.0
        user.wait_idle(5, desktop.now + 6)
        sample = desktop.queue_activity
        monkeypatch.setattr(desktop, "queue_activity", lambda: replace(sample(), reachable=False))
        user.check()  # 放行后只看新的操作和锁屏
        with pytest.raises(Busy):
            user.wait_idle(5, desktop.now + 6)


def test_exclusive_timeout_release_and_unsafe_path(desktop: _Desktop, tmp_path: Path) -> None:
    with desktop.exclusive(1):
        with pytest.raises(Busy):
            with desktop.exclusive(.1):
                pytest.fail("不能同时拿到两把桌面锁")
    with desktop.exclusive(0):
        pass
    path, = tmp_path.iterdir()
    assert path.stat().st_mode & 0o077 == 0
    path.unlink()
    path.symlink_to(tmp_path / "other")
    with pytest.raises(ValueError):
        with desktop.exclusive(0):
            pytest.fail("不能跟随符号链接")
    assert not (tmp_path / "other").exists()


@pytest.fixture
def directed(desktop: _Desktop, monkeypatch: pytest.MonkeyPatch):
    sent = []
    monkeypatch.setattr(activity, "_post", lambda pid, event: sent.append((pid, *event)))
    monkeypatch.setattr(activity, "_event", lambda source, code, down: [code, down])
    monkeypatch.setattr(activity, "_set_flags", lambda event, flags: event.append(flags))
    monkeypatch.setattr(activity, "_preflight", lambda: True)
    monkeypatch.setattr(ax.Attributes, "own", lambda self, value: value)
    monkeypatch.setattr(ax.Attributes, "__call__", lambda self, root, key, kind: 17 if key == "AXFocusedWindow" else None)
    monkeypatch.setattr(ax, "window", lambda attr, hwnd: (7, hwnd))
    monkeypatch.setattr(ax, "pid", lambda root: 127 if root == 7 else 0)
    monkeypatch.setattr(ax, "flag", lambda attr, root, key: key == "AXFrontmost")
    monkeypatch.setattr(ax, "equal", lambda a, b: a == b)
    return sent


def test_directed_key_resets_only_the_total_timer(desktop: _Desktop, directed, monkeypatch: pytest.MonkeyPatch) -> None:
    """实机的定向发键会异步重置两路总时钟，真实按键、手势及系统事件仍须让开。"""
    for case in ("定向键", "连发", "手势", "媒体键", "鼠标", "稍后", "单路"):
        desktop.events.clear()
        monkeypatch.setattr(activity, "_elapsed", lambda source, kind: 60.0)
        with desktop.exclusive(2) as user:
            user.wait_idle(5, desktop.now + 2)
            desktop.press(17, "right", before=user.check)
            at = desktop.now
            desktop.pause(.4)

            def elapsed(source, kind):
                if case == "单路" and source != 0:
                    return 60.0
                if kind == activity._ANY:
                    return desktop.now - at - (.02 if case == "稍后" else 0)
                if source == 0 and kind == {"连发": 10, "手势": 29, "媒体键": 14}.get(case):
                    return desktop.now - at
                return 60.0

            monkeypatch.setattr(activity, "_elapsed", elapsed)
            if case == "鼠标":
                desktop.events[5] = 1
            if case == "定向键":
                user.check()
                desktop.pause(.1)
                user.check()
            else:
                with pytest.raises(Interrupted):
                    user.check()


def test_two_directed_keys_can_share_the_last_confirmed_timer(
    desktop: _Desktop, directed, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """侧栏先展开菜单再粘贴，两路总时钟可能仍同时指向第一键。"""
    for case in ("沿用", "更新", "混合", "稍后", "连发", "手势", "鼠标", "回到旧值"):
        desktop.events.clear()
        times: dict[int, float] = {}
        extra: dict[int, float] = {}

        def elapsed(source, kind):
            if kind == activity._ANY and source in times:
                return desktop.now - times[source]
            return extra.get(kind, 60.0) if source == 0 else 60.0

        monkeypatch.setattr(activity, "_elapsed", elapsed)
        with desktop.exclusive(2) as user:
            user.wait_idle(5, desktop.now + 2)
            desktop.press(17, "right", before=user.check)
            first = desktop.now
            times[0] = times[1] = first
            desktop.pause(1.24)
            user.check()
            desktop.press(17, "primary", "v", before=user.check)
            second = desktop.now
            desktop.pause(.25)
            if case == "混合":
                times[0] = second
            elif case == "稍后":
                times[0] = times[1] = second + .02
            elif case == "鼠标":
                desktop.events[5] = 1
            elif case in ("手势", "连发"):
                extra[29 if case == "手势" else 10] = .05
            elif case in ("更新", "回到旧值"):
                times[0] = times[1] = second
                user.check()
                if case == "回到旧值":
                    times[0] = times[1] = first
            if case in ("沿用", "更新"):
                user.check()
                desktop.press(17, "right", before=user.check)
                desktop.pause(.4)
                user.check()
                # 下一轮等候不继承本轮的发键例外。
                with pytest.raises(Busy):
                    user.wait_idle(5, desktop.now + 1)
            else:
                with pytest.raises(Interrupted):
                    user.check()


def test_only_post_verified_shortcuts(desktop: _Desktop, monkeypatch: pytest.MonkeyPatch, directed) -> None:
    sent = directed
    with pytest.raises(ValueError):
        desktop.press(17, "escape")
    with desktop.exclusive(1) as user:
        user.wait_idle(0, 1)
        desktop.press(17, "primary", "v")
        desktop.keys("escape")
        assert sent == [(127, 9, True, 1 << 20), (127, 9, False, 1 << 20), (127, 53, True, 0), (127, 53, False, 0)]
        sent.clear()
        for names in (("enter",), ("right",), ("ctrl", "v"), ("v",), ("primary", "v", "escape")):
            with pytest.raises(ValueError):
                desktop.press(17, *names)
        with pytest.raises(ValueError):
            desktop.keys("enter")
        with pytest.raises(ValueError):
            desktop.press(18, "escape")
        desktop.front = 18
        with pytest.raises(ValueError):
            desktop.press(18, "escape")  # 前台编号一致，AX 窗口却不符
        desktop.front = 17

        def focus_changed() -> None:
            raise ValueError("同一窗口内焦点已变")

        for names in (("primary", "v"), ("enter",)):
            with pytest.raises(ValueError, match="焦点已变"):
                desktop.press(17, *names, before=focus_changed)
        assert not sent

        def verify() -> None:
            sent.append("核对")

        desktop.press(17, "enter", before=verify)
        assert sent == ["核对", (127, 36, True, 0), (127, 36, False, 0)]
        sent.clear()
        desktop.press(17, "right", before=verify)
        assert sent == ["核对", (127, 124, True, 0), (127, 124, False, 0)]
        sent.clear()

        def interrupt_on_down(pid: int, event: list) -> None:
            sent.append((pid, *event))
            if event[1]:
                raise Interrupted

        with monkeypatch.context() as keys:
            keys.setattr(activity, "_post", interrupt_on_down)
            with pytest.raises(Interrupted):
                desktop.press(17, "enter", before=verify)
            assert sent == ["核对", (127, 36, True, 0), (127, 36, False, 0)]
            sent.clear()

        monkeypatch.setattr(activity, "_preflight", lambda: False)
        with pytest.raises(ValueError):
            desktop.press(17, "escape")
        with pytest.raises(ValueError):
            desktop.press(17, "enter", before=verify)
        monkeypatch.setattr(activity, "_preflight", lambda: True)

        def move_during_check(attr: ax.Attributes, hwnd: int) -> tuple[int, int]:
            desktop.events[5] = 1
            return 7, hwnd

        monkeypatch.setattr(ax, "window", move_during_check)
        with pytest.raises(Interrupted):
            desktop.press(17, "primary", "v")
        with pytest.raises(Interrupted):
            desktop.press(17, "enter", before=verify)
        assert not sent
