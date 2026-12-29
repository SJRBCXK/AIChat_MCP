"""用户一直在操作时，通知转到后台排队。用假桌面和假的钟，不真的等。"""

import json
import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from aichat_mcp import cli, jobs, rounds, server, waiting
from aichat_mcp.addresses import register
from aichat_mcp.delivery import notify
from aichat_mcp.posts import check
from aichat_mcp.system import Busy, Interrupted
from test_cli import last_code, set_auto_stop
from test_notify import FakeDesktop, finished_post

BOX = "写了一半"
START = waiting._start  # 夹具会换掉它


class Desk(FakeDesktop):
    """加上一只钟的假桌面。``at`` 里写第几秒发生什么；``busy_until`` 之前用户一直在操作。"""

    def __init__(self, project: str) -> None:
        super().__init__(project)
        self.now, self.busy_until, self.at = 0.0, 0.0, {}
        self.away, self.is_locked = False, False  # 全屏放映；锁屏
        self.remote = False  # 用远程软件操作：系统不记空闲时间，光标也没动
        self.touches, self.tries = 0, []  # 用户动过几次；第几秒去试过

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        for when in [when for when in self.at if when <= self.now]:
            self.at.pop(when)()
        if self.now < self.busy_until and not self.remote:
            self.touches += 1

    def activity(self) -> object:
        return self.touches

    def reachable(self) -> bool:
        return not self.away

    def locked(self) -> bool:
        return self.is_locked

    def wait_idle(self, seconds: float, deadline: float) -> None:
        self.tries.append(round(self.now))
        if self.now < self.busy_until or self.away:
            raise Busy("用户一直在操作")
        super().wait_idle(seconds, deadline)


@pytest.fixture
def desk(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Desk:
    desk, start = Desk(repo.name), time.time()
    monkeypatch.setattr(waiting, "time", SimpleNamespace(time=lambda: start + desk.now, sleep=desk.sleep))
    for name, app in (("后端", "claude"), ("前端", "codex"), ("第三方", "antigravity")):
        register(repo, name, app, method="sidebar" if app != "claude" else "window", window="server.py" if app != "claude" else "写工具",
                 auto_send=True, desktop=desk)
    for anchor in ("a", "b", "c"):
        finished_post(repo, anchor)
    return desk


@pytest.fixture
def send(repo: Path, desk: Desk) -> Callable[..., str]:
    """用户正忙时通知前端，应该转去排队。"""
    def send(post: str = "a", *, to: str = "前端", sender: str = "后端", trigger: str = "user", until: float = 100) -> str:
        desk.busy_until = desk.now + 1
        told = notify(repo, sender, to, post, f"看{post}", trigger=trigger, desktop=desk)
        desk.busy_until = until
        desk.tries.clear()
        return told
    return send


def work(repo: Path, desk: Desk) -> list[waiting.Notice]:
    """后台进程接着做，做完返回全部任务。"""
    while path := next((path for path, job in waiting.QUEUE.jobs(repo) if job.state == jobs.WAITING), None):
        waiting.QUEUE.run(path, partial(waiting._work, desktop=desk))
    return [job for _, job in waiting.QUEUE.jobs(repo)]


def test_a_busy_user_puts_the_notice_in_line(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    told = send()
    assert "排队" in told and "30 分钟" in told and desk.sent == []
    assert "排队" in server.check(str(repo), "第三方", mark_read=False)
    [job] = work(repo, desk)
    # 用户停手 3 秒后送，等的时候不去碰桌面
    assert (job.state, len(desk.sent)) == (jobs.DONE, 1) and 104 <= desk.tries[0] <= 106 and len(desk.tries) == 1
    # 编号和正文里的一致，对方能凭它接着通知
    code = last_code(repo)
    assert desk.sent[0].startswith(rounds.mark(code)) and desk.clipboard == "用户复制的"
    assert not rounds.user_spoke(repo, "frontend", code)
    # 结果只告诉发通知的那一方，而且只说一次
    assert "已发送" not in server.check(str(repo), "第三方")
    assert "已发送给前端" in server.check(str(repo), "后端", mark_read=False)
    assert "已发送给前端" in server.check(str(repo), "后端") and "已发送给前端" not in server.check(str(repo), "后端")


def test_other_problems_do_not_wait_in_line(repo: Path, desk: Desk) -> None:
    for name, value, match in (("box", BOX, "已经有内容"), ("unsafe", "剪贴板里是 Excel", "Excel")):
        setattr(desk, name, value)
        with pytest.raises(ValueError, match=match):
            notify(repo, "后端", "前端", "a", "看下", trigger="user", desktop=desk)
        setattr(desk, name, "")
    assert list(waiting.QUEUE.jobs(repo)) == []


def test_it_gives_up_after_half_an_hour(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send(until=10_000)
    [job] = work(repo, desk)
    assert job.state == jobs.FAILED and "30 分钟" in job.note and desk.sent == [] and desk.tries == []
    assert waiting.LIMIT <= desk.now <= waiting.LIMIT + 5
    assert "没有送" in server.check(str(repo), "后端") and "没有送" not in server.check(str(repo), "后端")


def test_a_full_screen_is_not_a_pause(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send(until=0)
    desk.away, desk.at = True, {200.0: lambda: setattr(desk, "away", False)}
    [job] = work(repo, desk)
    assert job.state == jobs.DONE and 204 <= desk.tries[0] <= 206


def test_locking_the_screen_ends_it(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    """锁屏就取消，解锁以后也不再送。"""
    send(until=10_000)
    start = desk.now
    desk.at = {start + 50: lambda: setattr(desk, "is_locked", True), start + 60: lambda: setattr(desk, "is_locked", False)}
    [job] = work(repo, desk)
    assert job.state == jobs.FAILED and "锁屏" in job.note and desk.sent == [] and desk.now - start < 55
    assert "锁屏" in server.check(str(repo), "后端")


def test_remote_control_does_not_make_it_spin(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    """远程软件的操作系统不记，看起来一直空闲，要真去试才知道：试了不行就歇几秒，不能一直占着桌面。"""
    desk.remote = True
    send(until=60)
    [job] = work(repo, desk)
    gaps = [later - sooner for sooner, later in zip(desk.tries, desk.tries[1:])]
    assert job.state == jobs.DONE and len(desk.tries) > 3 and min(gaps) >= waiting.AGAIN


def test_words_in_the_box_are_left_alone_until_the_user_acts(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send(until=0)
    desk.box = BOX

    def finish() -> None:
        desk.box, desk.touches = "", desk.touches + 1

    desk.at = {150.0: finish}
    [job] = work(repo, desk)
    # 没有新的操作就不去看；用户发完以后再送
    assert job.state == jobs.DONE and len(desk.tries) == 2 and 154 <= desk.tries[1] <= 156 and desk.sent[0].startswith("[aichat:")
    # 一直在动、字一直在：两次至少隔 1 分钟，看几次就算了
    send("b", until=0)
    desk.box, start = BOX, desk.now
    desk.at = {start + when: lambda: setattr(desk, "touches", desk.touches + 1) for when in range(10, 1500, 10)}
    *_, job = work(repo, desk)
    gaps = [later - sooner for sooner, later in zip(desk.tries, desk.tries[1:])]
    assert job.state == jobs.FAILED and "已经有内容" in job.note and desk.box == BOX
    assert len(desk.tries) == waiting.LOOKS and min(gaps) >= waiting.LOOK_AGAIN
    # 看不到操作时（远程），隔久一点也看一次，不然发完了也不知道
    desk.at = {}
    send("c", until=0)
    desk.at = {desk.now + 30: lambda: setattr(desk, "box", "")}
    *_, job = work(repo, desk)
    assert job.state == jobs.DONE and waiting.LOOK_ANYWAY <= desk.tries[1] - desk.tries[0] <= waiting.LOOK_ANYWAY + 5


def test_it_waits_for_another_clipboard(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send(until=0)
    desk.unsafe = "剪贴板里是 Excel"

    def copy() -> None:
        desk.unsafe, desk.clipboard, desk.version = "", "新复制的", desk.version + 1

    desk.at = {500.0: copy}
    [job] = work(repo, desk)
    assert job.state == jobs.DONE and len(desk.tries) == 2 and 500 <= desk.tries[1] <= 505 and desk.clipboard == "新复制的"
    # 有字又还不回剪贴板时，不能再来一次：剪贴板里剩的是我们的东西
    send("b", until=0)
    desk.box, desk.stuck = BOX, True
    *_, job = work(repo, desk)
    assert job.state == jobs.FAILED and len(desk.tries) == 1


def test_it_never_pastes_twice(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send(until=0)
    desk._paste = lambda: None  # type: ignore[method-assign]  # 粘贴了，但一直读不到
    [job] = work(repo, desk)
    assert job.state == jobs.FAILED and sum("ctrl+v「[aichat" in action for action in desk.actions) == 1
    assert rounds.user_spoke(repo, "frontend", last_code(repo))  # 晚一点进了输入框，用户按回车发出去，编号照样认


def test_stop_and_reading_the_post_cancel_it(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send()
    send("b", to="第三方")
    assert "前端" in server.stop(str(repo))
    assert [job.state for job in work(repo, desk)] == [jobs.STOPPED] * 2 and desk.sent == []
    # 已经轮到、正在等用户停手时叫停，也马上停
    time.sleep(0.01)
    send(until=500)
    desk.at, start = {desk.now + 50: lambda: rounds.stop(repo)}, desk.now
    *_, job = work(repo, desk)
    assert job.state == jobs.STOPPED and desk.sent == [] and desk.now - start < 60

    # 等的时候对方自己看过帖子了：不用送
    time.sleep(0.01)
    send("c")
    desk.at = {desk.now + 50: lambda: check(repo, "前端")}
    *_, job = work(repo, desk)
    assert job.state == jobs.DONE and "看过" in job.note and desk.sent == []
    # 以前就看过的帖子再通知一次，照样送
    send("c")
    *_, job = work(repo, desk)
    assert job.state == jobs.DONE and len(desk.sent) == 1


def test_notices_to_one_side_keep_their_order(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send("a")
    # 用户刚好停手了，后来的也不能插队；送给别人的不用等
    desk.busy_until = 0
    assert "排队" in notify(repo, "后端", "前端", "b", "看b", trigger="user", desktop=desk) and desk.sent == []
    assert "已发送" in notify(repo, "后端", "第三方", "b", "看b", trigger="user", desktop=desk)
    with pytest.raises(ValueError, match="已经在排队"):
        notify(repo, "后端", "前端", "b", "再说一次", trigger="user", desktop=desk)
    desk.sent.clear()
    # 给前端的正在等，不耽误给别人的
    first, *_ = waiting.QUEUE.jobs(repo)
    waiting.QUEUE.save(first[0], replace(first[1], state=jobs.RUNNING))
    desk.busy_until = desk.now + 1
    notify(repo, "后端", "第三方", "c", "看c", trigger="user", desktop=desk)
    ahead, behind, other = [path for path, _ in waiting.QUEUE.jobs(repo)]
    assert (waiting.QUEUE._claim(repo, behind), waiting.QUEUE._claim(repo, other)) == (False, True)
    waiting.QUEUE.save(ahead, first[1])
    other.unlink()
    work(repo, desk)
    assert ["看a" in desk.sent[0], "看b" in desk.sent[1]] == [True, True]
    # 意外退出的不算排队，同一帖可以重新通知
    send("c")
    path = [path for path, _ in waiting.QUEUE.jobs(repo)][-1]
    long_ago = time.time() - jobs.SILENT - 1
    os.utime(path, (long_ago, long_ago))
    desk.busy_until = 0
    assert "软件退出了" in server.check(str(repo), "后端")
    assert "已发送" in notify(repo, "后端", "前端", "c", "看c", trigger="user", desktop=desk)


def test_two_at_the_same_moment_do_not_line_up_twice(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    """两边同时通知同一帖，都等满了 40 秒：只排一条。"""
    wait = desk.wait_idle

    def meanwhile(seconds: float, deadline: float) -> None:
        desk.wait_idle = wait  # type: ignore[method-assign]
        send("a")
        desk.busy_until = desk.now + 1
        wait(seconds, deadline)

    desk.wait_idle = meanwhile  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="已经在排队"):
        notify(repo, "后端", "前端", "a", "看a", trigger="user", desktop=desk)
    assert len(list(waiting.QUEUE.jobs(repo))) == 1


def test_a_sender_without_an_address_is_told(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    (repo / ".collab/addresses.json").write_text(
        json.dumps({"frontend": json.loads((repo / ".collab/addresses.json").read_text(encoding="utf-8"))["frontend"]}), encoding="utf-8"
    )
    for post in ("a", "b"):  # 第一条是等满了才排队，第二条直接排在后面
        told = send(post)
        assert "排队" in told and "没建联" in told


def test_waiting_does_not_upset_the_count(repo: Path, desk: Desk, send: Callable[..., str], monkeypatch: pytest.MonkeyPatch) -> None:
    count = lambda: rounds._load(repo)["count"]  # noqa: E731
    set_auto_stop(repo, limit=2)
    rounds._save(repo, rounds._load(repo) | {"count": 1})
    send("a")
    assert count() == 0  # 用户这时候开了口，马上重新数
    rounds._save(repo, rounds._load(repo) | {"count": 1})
    work(repo, desk)
    assert count() == 2  # 送到时只加一次，不会把这段时间别人发的清掉
    # 排队时还没满，轮到时满了：不送
    rounds._save(repo, rounds._load(repo) | {"count": 1})
    rounds.record(repo, "abcdef", "backend", auto=True, by_user=True)
    send("b", trigger="abcdef")
    rounds._save(repo, rounds._load(repo) | {"count": 2})
    *_, job = work(repo, desk)
    assert job.state == jobs.FAILED and "自动通知了 2 次" in job.note and len(desk.sent) == 1


def test_a_new_address_is_used_but_never_another_channel(repo: Path, desk: Desk, send: Callable[..., str]) -> None:
    send("a")
    desk.open[14] = f"新窗口 - {desk.open[11].split(' - ', 1)[1]}"
    register(repo, "前端", "codex", method="window", window="新窗口", desktop=desk)
    desk.at = {}
    [job] = work(repo, desk)
    assert job.state == jobs.DONE and "没有回车" in job.note and desk.front == 14
    send("b")
    register(repo, "前端", "codex", method="cli")
    *_, job = work(repo, desk)
    assert job.state == jobs.STOPPED and "改了送法" in job.note and list(cli.QUEUE.jobs(repo)) == []


def test_it_waits_inside_the_sender(repo: Path, desk: Desk, send: Callable[..., str], monkeypatch: pytest.MonkeyPatch) -> None:
    """就在发通知的 aichat 里等：马上返回，退出时不拖着。"""
    monkeypatch.setattr(waiting, "current", lambda: desk)
    monkeypatch.setattr(waiting, "_start", START)
    helpers: list[threading.Thread] = []
    begin = threading.Thread.start
    monkeypatch.setattr(threading.Thread, "start", lambda self: (helpers.append(self), begin(self))[1])
    send("a")
    deadline = time.monotonic() + 10
    while not any(job.state == jobs.DONE for _, job in waiting.QUEUE.jobs(repo)):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert len(desk.sent) == 1 and helpers and all(thread.daemon for thread in helpers)
    # 不替别人接着做，也不替别人报平安：那边的软件退出了，它的通知就不该再送
    monkeypatch.setattr(waiting, "_start", lambda path: None)
    send("b")
    send("c")
    first, second = [path for path, job in waiting.QUEUE.jobs(repo) if job.state == jobs.WAITING]
    long_ago = time.time() - jobs.SILENT - 1
    os.utime(second, (long_ago, long_ago))
    waiting.QUEUE.beat(repo, first)
    waiting.QUEUE.run(first, partial(waiting._work, desktop=desk))
    assert waiting.QUEUE.load(second).state == jobs.WAITING and not jobs.alive(second)
    assert "软件退出了" in server.check(str(repo), "后端")


def test_a_background_session_cannot_wait(repo: Path, desk: Desk, send: Callable[..., str], monkeypatch: pytest.MonkeyPatch) -> None:
    rounds.record(repo, "abcdef", "backend", auto=True, by_user=True)
    monkeypatch.setenv(rounds.BACKGROUND, "1")
    with pytest.raises(ValueError, match="在回话里说明"):
        send("a", trigger="abcdef")
    assert list(waiting.QUEUE.jobs(repo)) == []


def test_which_windows_states_can_be_interrupted(monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        pytest.skip("只有 Windows 有")
    from aichat_mcp.windows import activity as win32

    reachable = win32._reachable

    def shows(state: int) -> bool:
        ask = lambda box: setattr(box._obj, "value", state)  # noqa: E731
        monkeypatch.setattr("ctypes.WinDLL", lambda _: SimpleNamespace(SHQueryUserNotificationState=lambda box: ask(box) or 0))
        return reachable()

    usual = shows(5)  # 没有登录桌面的机器上，什么状态都不行
    assert not win32._locked()
    shows(1)
    assert win32._locked()
    assert [shows(state) for state in range(1, 8)] == [False] * 4 + [usual] * 3


def test_nobody_at_the_desk_is_not_a_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        pytest.skip("只有 Windows 有")
    from aichat_mcp.windows import activity as win32

    monkeypatch.setattr(win32, "_modifiers_held", lambda: False)
    monkeypatch.setattr(win32, "_locked", lambda: False)
    monkeypatch.setattr(win32.InputWatcher, "WATCH", 0)
    watcher = win32.InputWatcher()
    for away in (True, False):
        monkeypatch.setattr(win32, "_reachable", lambda away=away: not away)
        if away:
            with pytest.raises(Busy):
                watcher.wait_idle(0, time.monotonic() - 1)
        else:
            watcher.wait_idle(0, time.monotonic() + 5)
    # 锁着屏就不用等了，也不去排队
    monkeypatch.setattr(win32, "_locked", lambda: True)
    monkeypatch.setattr(win32, "_reachable", lambda: False)
    with pytest.raises(ValueError, match="锁屏") as caught:
        watcher.wait_idle(0, time.monotonic() + 60)
    assert not isinstance(caught.value, Busy)


def test_after_the_pause_only_the_hooks_count(monkeypatch: pytest.MonkeyPatch) -> None:
    """放行后切窗、按键都是我们自己在做：窗口全屏、Ctrl 还没弹起都不算用户操作，钩子看到的和锁屏才算。"""
    if sys.platform != "win32":
        pytest.skip("只有 Windows 有")
    from aichat_mcp.windows import activity as win32

    state = {"held": False, "reachable": True, "locked": False}
    monkeypatch.setattr(win32, "_modifiers_held", lambda: state["held"])
    monkeypatch.setattr(win32, "_locked", lambda: state["locked"])
    monkeypatch.setattr(win32, "_idle_seconds", lambda: 60.0)
    monkeypatch.setattr(win32.InputWatcher, "WATCH", 0)
    start, at_the_end = win32.InputWatcher, []
    watcher = start()

    def reachable() -> bool:
        if at_the_end:
            at_the_end.pop()()
        return state["reachable"]

    def touch() -> None:
        watcher._last_real = time.monotonic()

    monkeypatch.setattr(win32, "_reachable", reachable)
    watcher.wait_idle(5, time.monotonic() + 1)
    for name, value in (("held", True), ("reachable", False)):
        usual, state[name] = state[name], value
        watcher.check()
        state[name] = usual
    for happens in (touch, lambda: state.update(locked=True)):  # 粘贴后锁屏也是让开，报成锁屏的话，会说没有送
        watcher = start()
        watcher.wait_idle(5, time.monotonic() + 1)
        happens()
        assert watcher.interrupted
        for _ in range(2):
            with pytest.raises(Interrupted):
                watcher.check()
    state["locked"] = False
    # 刚要放行时用户动了，也不能漏掉
    watcher = start()
    at_the_end.append(touch)
    with pytest.raises(Busy):
        watcher.wait_idle(5, time.monotonic() + 0.5)
