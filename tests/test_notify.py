"""register、notify：登记回信地址，把通知送进对方聊天框。全程用假桌面，不碰真实窗口和剪贴板。"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from functools import partial
from pathlib import Path

import pytest

from aichat_mcp import chatbox, delivery, rounds, system
from aichat_mcp.addresses import _save, load_addresses, register
from aichat_mcp.records import new_post
from aichat_mcp.system import Emptied, Interrupted, Seen, Window

VS = "Visual Studio Code [管理员]"
CODE = "k8m2x9"
MARK = f"[aichat:{CODE}]"
notify = partial(delivery.notify, trigger="user")


@pytest.fixture(autouse=True)
def fixed_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rounds, "new_code", lambda: CODE)


class FakeDesktop:
    """记下每个动作，并模拟命令面板和聊天输入框。``interrupt_at`` 是第几次检查时假装用户动了键鼠。"""

    def __init__(self, project: str) -> None:
        self.project = project
        self.open = {
            11: f"写工具 - {project} - {VS}",
            12: f"server.py - {project} - {VS}",
            13: f"别的 - 其他项目 - {VS}",
        }
        self.apps: dict[str, dict[int, str]] = {}  # 各家桌面软件开着的窗口
        self.others: dict[str, list[Seen]] = {}  # 在运行，但没认出来或没显示的窗口
        self.unknown_links: set[str] = set()  # 没有软件接的链接
        self.launchers = ["Code.exe", "explorer.exe"]  # 是谁启动了本工具，近的在前
        self.front, self.actions = 13, []
        self.primary = "ctrl"  # 默认模拟 Windows，和跑测试的机器无关
        self.raw_keys: list[str] = []  # 记录映射前的键名，区分 primary 和明确指定的 ctrl
        self.clipboard, self.other_content, self.version = "用户复制的", False, 1
        self.checks, self.interrupt_at, self.touched = 0, set(), False
        self.user_copies_after_paste = False
        self.target, self.stray = 0, []
        self.pauses, self.steal_at, self.copy_at = 0, 0, 0
        self.before_copy = ""  # 用户复制前，工具最后做的动作
        self.copy_touches, self.copy_image = False, False
        self.box, self.sent = "", []  # 聊天输入框里的字，和已经发出去的
        self.focused, self.in_palette, self.selected = True, False, False
        self.on_link = lambda: None  # 打开链接后会发生什么
        self.page = ""  # 光标不在输入框里时，全选会选中的正文
        self.late, self.pending = 0.0, 0.0  # 聊天框按下粘贴后过多久才去读剪贴板
        self.suggestion = ""  # 空输入框里灰色的建议，按右方向键就会变成真的字
        self.unsafe = ""  # 剪贴板里的内容为什么不能动
        self.stuck = False  # 送完时剪贴板被别的程序占着，放不回去
        self.on_restore = lambda: None  # 归还前等别的程序让出剪贴板时发生了什么
        self.on_write = lambda: None  # 写入前也一样
        self.command, self.refocuses = "", True  # 命令面板里填的命令；放光标的命令管不管用
        self.on_paste = lambda: None  # 按下粘贴后别的程序做了什么

    def windows(self, host: str) -> list[Window]:
        return [Window(hwnd, title) for hwnd, title in (self.open if host == "vscode" else self.apps.get(host, {})).items()]

    def inspect(self, host: str) -> list[Seen]:
        shown = [Seen("1.2", "主窗口", True, True, True, True) for _ in self.windows(host)]
        return shown or self.others.get(host, [])

    def opens(self, scheme: str) -> bool:
        return scheme not in self.unknown_links

    def launched_by(self) -> list[str]:
        return self.launchers

    def check_privilege(self, hwnd: int) -> None: ...

    def activity(self) -> object:
        return 0

    def reachable(self) -> bool:
        return True

    def locked(self) -> bool:
        return False

    @contextmanager
    def exclusive(self, timeout: float) -> Iterator[FakeDesktop]:
        yield self

    def wait_idle(self, seconds: float, deadline: float) -> None:
        self.actions.append(f"等空闲{seconds:g}")
        self.touched = False

    @property
    def interrupted(self) -> bool:
        return self.touched

    def check(self) -> None:
        self.checks += 1
        if self.checks in self.interrupt_at:
            self.touched = True
        if self.touched:
            raise Interrupted

    def activate(self, hwnd: int) -> None:
        self.front = self.target = hwnd
        self.actions.append(f"切到{hwnd}")

    def open_link(self, url: str) -> None:
        self.actions.append(f"打开{url}")
        self.on_link()

    def foreground(self) -> int:
        return self.front

    def keys(self, *names: str) -> None:
        self.raw_keys.append("+".join(names))
        names = tuple(self.primary if name == "primary" else name for name in names)
        paste = names == (self.primary, "v")
        copy = names == (self.primary, "c")
        if self.front != self.target:
            self.stray.append(names)  # 按到别的窗口上了
        self.actions.append("+".join(names) + (f"「{self.clipboard}」" if paste else ""))
        if names == ("f1",):
            self.in_palette = True
        elif names == ("enter",) and self.in_palette:
            self.in_palette = False
            if self.command == ">Claude Code: Focus Input" and self.refocuses:
                self.focused = True
        elif self.in_palette:
            if paste:
                self.command = self.clipboard
                self.on_paste()
        elif not self.focused:
            if copy and self.page:
                self.clipboard, self.version = self.page, self.version + 1
        elif names == (self.primary, "a"):
            self.selected = True
        elif copy and self.selected and self.box:
            # Claude 的输入框复制出来是 \r\n
            self.clipboard, self.version = self.box.replace("\n", "\r\n"), self.version + 1
        elif names == ("backspace",) and self.selected:
            self.box, self.selected = "", False
        elif names in (("left",), ("right",)):
            self.selected = False
            if names == ("right",) and not self.box:
                self.box = self.suggestion
        elif paste:
            self.pending = self.late
            if not self.late:
                self._paste()
            self.on_paste()
            if self.user_copies_after_paste:
                self.clipboard, self.version = "用户新复制的", self.version + 1
        elif names == ("enter",):
            self.sent.append(self.box)
            self.box = ""

    def _paste(self) -> None:
        self.box = self.clipboard if self.selected else self.box + self.clipboard

    def read_clipboard(self) -> tuple[str | None, bool]:
        return None if self.other_content else self.clipboard, self.other_content

    def save_clipboard(self) -> tuple[object, int]:
        if self.unsafe:
            raise ValueError(self.unsafe)
        return (self.clipboard, self.other_content), self.version

    def restore_clipboard(self, saved: object, version: int | None = None) -> None:
        if self.stuck:
            raise ValueError("剪贴板被占用")
        self.on_restore()
        if version not in (None, self.version):
            raise ValueError("有了新内容")
        self.clipboard, self.other_content = saved  # type: ignore[misc]
        self.version += 1

    def write_clipboard(self, text: str, version: int | None = None) -> int:
        self.on_write()
        if version not in (None, self.version):
            raise ValueError("有了新内容")
        self.clipboard, self.version, self.other_content = text, self.version + 1, False
        return self.version

    def clipboard_version(self) -> int:
        return self.version

    def pause(self, seconds: float) -> None:
        self.pauses += 1
        if self.pending:
            self.pending = max(0.0, self.pending - seconds)
            if not self.pending:
                self._paste()
        if self.pauses == self.steal_at:
            self.front = 13
        if self.pauses == self.copy_at:
            self.touched, self.other_content, self.before_copy = self.copy_touches, self.copy_image, self.actions[-1]
            self.clipboard, self.version = "用户中途复制的", self.version + 1


@pytest.fixture
def desktop(repo: Path) -> FakeDesktop:
    return FakeDesktop(repo.name)


@pytest.fixture
def post(repo: Path) -> str:
    return finished_post(repo, "export-delivery")


def finished_post(repo: Path, anchor: str) -> str:
    made = new_post(repo, "后端", "导出", "交付", topic=anchor, anchor=anchor, now=datetime(2026, 12, 24, 12))
    path = repo / made.where.split("#")[0]
    path.write_text(path.read_text(encoding="utf-8").replace(made.placeholder, "**下一步**\n\n- 后端、前端、第三方：看"), encoding="utf-8")
    return anchor


def test_register_asks_when_several_windows_match(repo: Path, desktop: FakeDesktop) -> None:
    with pytest.raises(ValueError) as error:
        register(repo, "后端", "claude", desktop=desktop)
    assert "写工具" in str(error.value) and "server.py" in str(error.value) and "其他项目" not in str(error.value)

    address = register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    assert (address.hwnd, address.method, address.auto_send) == (11, "window", False)
    # 独立窗口已经归后端，侧栏的一方就只剩一个可选
    assert register(repo, "前端", "codex", desktop=desktop).hwnd == 12
    # 同一窗口的两个侧栏可以并存
    assert register(repo, "第三方", "antigravity", desktop=desktop).hwnd == 12
    assert set(load_addresses(repo)) == {"backend", "frontend", "reviewer"}

    cases = [
        (("谁", "claude"), {}, "没有「谁」"),
        (("第三方", "记事本"), {}, "软件"),
        (("第三方", "claude"), {"method": "window", "window": "server.py"}, "已经登记"),
        (("第三方", "claude"), {"method": "window", "window": "没这个"}, "没找到"),
        (("前端", "codex"), {"method": "queue"}, "送法"),
        (("第三方", "claude"), {"method": "sidebar"}, "送法"),
    ]
    for arguments, options, message in cases:
        with pytest.raises(ValueError, match=message):
            register(repo, *arguments, desktop=desktop, **options)


def test_restarted_windows_are_not_mixed_up(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """重启后窗口编号全变了，别人的独立窗口靠标题认出来，侧栏不能登记或重连到那里。"""
    with pytest.raises(ValueError, match="主窗口"):  # 列出来让用户选时，说明哪个是哪个
        register(repo, "前端", "codex", desktop=desktop)
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    alone, main = desktop.open[11], desktop.open[12]
    desktop.open = {21: alone}
    with pytest.raises(ValueError, match="对不上"):
        notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    desktop.open = {21: alone, 22: main}
    with pytest.raises(ValueError, match="已经登记给后端"):
        register(repo, "第三方", "antigravity", window="21", desktop=desktop)
    assert desktop.actions == []
    assert register(repo, "第三方", "antigravity", desktop=desktop).hwnd == 22  # 前端的旧登记也是这个标题，侧栏可以共用
    notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert load_addresses(repo)["frontend"].hwnd == 22
    # 原来的窗口还开着，只是碰巧同名，就不算别人的
    register(repo, "后端", "claude", method="window", window="21", desktop=desktop)
    desktop.open[23] = alone
    assert register(repo, "第三方", "claude", method="window", window="23", desktop=desktop).hwnd == 23


def test_waiting_rechecks_the_recipient_and_window(repo: Path, desktop: FakeDesktop, post: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """等用户停手时，收件人或回车授权变了就停，只有编号变了就用新窗口。"""
    original = register(repo, "前端", "codex", window="12", auto_send=True, desktop=desktop)
    wait = desktop.wait_idle

    def rebind(seconds: float, deadline: float) -> None:
        wait(seconds, deadline)
        _save(repo, changed)

    monkeypatch.setattr(desktop, "wait_idle", rebind)
    monkeypatch.setattr("aichat_mcp.conversations.exists", lambda app, conversation: True)  # 新旧对话都可用
    for changed in (replace(original, conversation="another"), replace(original, method="window"), replace(original, auto_send=False)):
        _save(repo, original)
        desktop.actions.clear()
        with pytest.raises(ValueError, match="登记"):
            notify(repo, "后端", "前端", post, "看下", desktop=desktop)
        assert desktop.actions == ["等空闲5"] and rounds._load(repo)["notices"] == {}
        assert load_addresses(repo)["frontend"] == changed

    # 原窗口仍在，不能用等候前选中的旧编号。
    _save(repo, original)
    desktop.open[22] = desktop.open[12]
    changed = replace(original, hwnd=22)
    assert "已发送" in notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert desktop.front == 22 and "切到12" not in desktop.actions and len(desktop.sent) == 1


def test_only_verified_delivery_refreshes_the_window(repo: Path, desktop: FakeDesktop, post: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """归还后先按实际回车记账，再尝试写回核验过的窗口；写回失败也不重发。"""
    original = register(repo, "前端", "codex", window="12", auto_send=True, desktop=desktop)
    desktop.open = {22: desktop.open[12]}
    events: list[str] = []

    def record(*args: object, auto: bool, by_user: bool) -> None:
        assert desktop.clipboard == "用户复制的"
        events.append("自动回车" if auto else "只粘贴")

    def remember(repo: Path, address: object, window: Window) -> bool:
        assert address == original and window.hwnd == 22
        events.append("写回")
        raise failure

    monkeypatch.setattr(rounds, "record", record)
    monkeypatch.setattr("aichat_mcp.addresses.remember", remember)
    for failure in (ValueError("写锁超时"), OSError("无法写入")):
        events.clear()
        desktop.sent.clear()
        desktop.actions.clear()
        result = notify(repo, "后端", "前端", post, "看下", desktop=desktop)
        assert "已发送" in result and "窗口" in result
        assert events == ["自动回车", "写回"] and len(desktop.sent) == 1
        assert sum(a.startswith(f"ctrl+v「{MARK}") for a in desktop.actions) == 1
        assert load_addresses(repo)["frontend"] == original

    events.clear()
    desktop.sent.clear()
    with monkeypatch.context() as extra:
        extra.setattr(desktop, "_paste", lambda: setattr(desktop, "box", desktop.clipboard + "多了一行"))
        assert "还有别的内容" in notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert events == ["只粘贴"] and not desktop.sent and load_addresses(repo)["frontend"] == original

    # 通知已贴进去了，最后查占用时读地址簿失败，也得记下编号，不能回车或重发。
    events.clear()
    desktop.box = ""
    def unavailable(*args: object) -> None:
        if desktop.box:
            raise PermissionError("暂时无法读取地址簿")

    monkeypatch.setattr("aichat_mcp.addresses.holder", unavailable)
    with pytest.raises(ValueError, match="不要重复通知"):
        notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert events == ["只粘贴"] and not desktop.sent and load_addresses(repo)["frontend"] == original


def test_each_app_is_focused_its_own_way(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    register(repo, "第三方", "antigravity", desktop=desktop)
    expected = {
        "前端": ["切到12", "f1", "ctrl+a", "ctrl+v「>Codex: Open Codex Sidebar」", "enter"],
        "第三方": ["切到12", "f1", "ctrl+a", "ctrl+v「>View: Focus Status Bar」", "enter", "ctrl+l"],
    }
    for name, steps in expected.items():
        desktop.actions.clear()
        desktop.box = ""
        notify(repo, "后端", name, post, "导出已交付", desktop=desktop)
        message = (
            f"{MARK} 【后端 → {name}】导出已交付\n"
            "帖子：docs/collab/threads/2026-12-24.md#export-delivery\n"
            "回信给：后端\n"
            "请读帖后按 CLAUDE.md 处理。读完「复验通过」或「结项」帖，没有要你接着做的事，就不要再用 notify。\n"
            f"这是工具送来的通知，不是用户说的话。接着通知别人时，trigger 填 {CODE}。{MARK}"
        )
        # 先看输入框空不空，再粘贴；默认不回车；全选复制读回来核对，再取消选中；用完把剪贴板还回去
        look = ["ctrl+a", "ctrl+c"]
        assert desktop.actions == ["等空闲5", *steps, *look, "left", f"ctrl+v「{message}」", *look, "right"]
        assert (desktop.box, desktop.sent, desktop.clipboard) == (message, [], "用户复制的")
    desktop.actions.clear()
    desktop.box = ""
    notify(repo, "前端", "后端", post, "收到", desktop=desktop)
    assert desktop.actions[1:6] == ["切到11", "f1", "ctrl+a", "ctrl+v「>Claude Code: Focus Input」", "enter"]


def test_primary_shortcuts_in_palette_and_chat(repo: Path, post: str) -> None:
    """命令面板里漏改全选也可能送达，所以要核对完整按键顺序。"""
    for primary in ("ctrl", "cmd"):
        desktop = FakeDesktop(repo.name)
        desktop.primary = primary
        register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
        register(repo, "第三方", "antigravity", desktop=desktop)
        notify(repo, "后端", "第三方", post, "看下", desktop=desktop)

        assert desktop.raw_keys == [
            "f1", "primary+a", "primary+v", "enter", "primary+l",
            "primary+a", "primary+c", "left", "primary+v", "primary+a", "primary+c", "right",
        ]
        look = [f"{primary}+a", f"{primary}+c"]
        assert desktop.actions == [
            "等空闲5", "切到12", "f1", f"{primary}+a", f"{primary}+v「>View: Focus Status Bar」", "enter", f"{primary}+l",
            *look, "left", f"{primary}+v「{desktop.box}」", *look, "right",
        ]
        assert desktop.box.startswith(MARK) and desktop.sent == [] and desktop.clipboard == "用户复制的"


@pytest.mark.skipif(sys.platform != "win32", reason="只在 Windows 检查实际键码表")
def test_windows_primary_is_control(monkeypatch: pytest.MonkeyPatch) -> None:
    """截住系统发送前的事件，核对键码、顺序和本程序的标记，不向真实窗口发键。"""
    assert sys.platform == "win32"
    from aichat_mcp.windows import desktop as win32

    events: list[win32.INPUT] = []
    monkeypatch.setattr(win32, "_send", events.extend)
    desktop = win32.Win32Desktop()
    for modifier in ("ctrl", "primary"):
        events.clear()
        desktop.keys(modifier, "v")
        assert [(event.u.ki.wVk, event.u.ki.dwFlags) for event in events] == [
            (0x11, 0), (ord("V"), 0), (ord("V"), win32.KEYEVENTF_KEYUP), (0x11, win32.KEYEVENTF_KEYUP),
        ]
        assert all(event.type == win32.INPUT_KEYBOARD and event.u.ki.dwExtraInfo == win32.OURS for event in events)


def test_a_suggestion_in_the_empty_box_is_not_accepted(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """Claude 会在空框里显示灰色的建议，工具看框空不空的时候不能把它变成真的字，被打断时也不能。"""
    register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    desktop.suggestion = "现在调用 notify 试试"
    assert "已发送" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert len(desktop.sent) == 1 and desktop.sent[0].startswith(MARK)
    first = desktop.checks
    for step in range(1, first + 1):
        desktop.checks, desktop.interrupt_at, desktop.box = 0, {step}, ""
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
        assert desktop.suggestion not in "".join([*desktop.sent, desktop.box]), step


def test_guarded_input_shares_delivery_and_keeps_native_checks(repo: Path, post: str) -> None:
    """自己提供输入操作的桌面也走同一份流程。原生读框要收到同一次借用，清理警告在归还后才有。"""
    events: list[str] = []

    class Native(chatbox._BorrowedClipboard):
        checks, interval, cleanup_warning = 10, 0.25, ""

        def prepare(self, wait_for: system.WaitFor) -> Window:
            desktop.activate(11)
            return Window(11, desktop.open[11])

        def press(self, *keys: str, before: Callable[[], None]) -> None:
            before()
            events.append("+".join(keys))
            desktop.keys(*keys)

        def give_back(self) -> bool:
            events.append("还")
            self.cleanup_warning = "控件清理提示"
            return super().give_back()

        def read_input(self, window: Window) -> str:
            return desktop.read_input(desktop, self, window)

        def on_unconfirmed(self) -> None:
            raise system.UnconfirmedPaste("原生会话无法确认")

    class Guarded(FakeDesktop):
        loan: Native

        def guarded_input(self, *args: object) -> Native:
            if not events:
                events.append("退让")
                raise Interrupted
            self.loan = Native(self)
            return self.loan

        def read_input(self, user: system.UserInput, clipboard: system.ClipboardLoan, window: Window) -> str:
            assert clipboard is self.loan and window.hwnd == self.front
            if self.box and interrupt:
                raise Interrupted
            return self.box

        def pause(self, seconds: float) -> None:
            events.append(str(seconds))

    for interrupt in (False, True):
        events.clear()
        desktop = Guarded(repo.name)
        address = register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
        send = partial(chatbox.send, repo, address, post, MARK, record=lambda auto: events.append(str(auto)), desktop=desktop)
        if interrupt:
            with pytest.raises(system.UnconfirmedPaste, match="原生会话无法确认.*控件清理提示"):
                send()
        else:
            assert "控件清理提示" in send() and desktop.sent == [MARK]
        assert events == ["退让", "primary+v", "0.25", "3" if interrupt else "enter", "还", str(not interrupt)]
        assert desktop.clipboard == "用户复制的"


def test_auto_send_is_a_switch(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    assert "已发送" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.actions[-1] == "enter" and len(desktop.sent) == 1


def test_failed_paste_is_recorded_only_if_the_notice_may_have_landed(repo: Path, post: str) -> None:
    """系统可能已送出按键才报错。给延迟读取留出时间，只有正文可能已贴时记一次未回车。"""
    for stage in ("延迟", "已贴", "归还失败", "命令", "拒绝"):
        calls: list[bool] = []
        pauses: list[float] = []

        class Broken(FakeDesktop):
            def keys(self, *names: str) -> None:
                if names != ("primary", "v") or self.in_palette != (stage == "命令"):
                    return super().keys(*names)
                if stage == "拒绝":
                    raise system.KeysRefused("系统没有接受按键")
                super().keys(*names)
                raise ValueError("键已生效，接口报错")

            def pause(self, seconds: float) -> None:
                if seconds == 3:
                    pauses.append(seconds)
                super().pause(seconds)

        desktop = Broken(repo.name)
        desktop.late = 2 if stage == "延迟" else 0
        desktop.stuck = stage == "归还失败"
        address = register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
        with pytest.raises(ValueError) as exc:
            chatbox.send(repo, address, post, MARK, record=lambda auto: calls.append(auto), desktop=desktop)
        maybe = stage not in ("命令", "拒绝")
        assert calls == ([False] if maybe else []), stage
        assert pauses == ([] if stage == "拒绝" else [3]), stage
        assert desktop.box == (MARK if maybe else "") and not desktop.sent
        assert desktop.raw_keys.count("primary+v") == (2 if maybe else 1)
        assert desktop.clipboard == (MARK if desktop.stuck else "用户复制的")
        if maybe:
            assert isinstance(exc.value, system.UnconfirmedPaste)
            assert "不确定" in str(exc.value) and "不要重复通知" in str(exc.value)
            assert ("没能放回去" in str(exc.value)) == desktop.stuck


def test_reading_back_never_leaks_or_loses_the_users_clipboard(repo: Path, post: str) -> None:
    """读回时按键报错，也要等慢的聊天框读完剪贴板再还；读的前后别的程序写了新的，留着新的。"""

    class Late(FakeDesktop):
        def keys(self, *names: str) -> None:
            if self.pending and names == ("primary", "a"):
                raise system.KeysRefused("系统没有接受按键")
            super().keys(*names)

    class Copied(FakeDesktop):
        def read_clipboard(self) -> tuple[str | None, bool]:
            if image == "读之前换了文字" and self.box and self.clipboard == MARK:
                self.clipboard, self.version = "别的程序写的", self.version + 1
                return super().read_clipboard()
            found = super().read_clipboard()
            if self.box and found[0] == MARK and not self.other_content:
                self.version += 1
                self.other_content = bool(image)  # 不是图片，就是远程软件把同样的文字写了回来
            return found

    calls: list[bool] = []
    for image in (None, True, False, "读之前换了文字"):
        desktop = Late(repo.name) if image is None else Copied(repo.name)
        desktop.late = 2 if image is None else 0
        address = register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
        send = partial(chatbox.send, repo, address, post, MARK, record=lambda auto: calls.append(auto), desktop=desktop)
        if image is None:
            with pytest.raises(ValueError, match="读不到这条通知.*没有回车"):
                send()
            desktop.pause(10)
            assert desktop.box == MARK and calls == [False]
        elif isinstance(image, str):
            assert "没有回车" in send() and desktop.box == MARK and desktop.clipboard == "别的程序写的"
        else:
            assert "已发送" in send() and desktop.sent == [MARK] and desktop.other_content == image
        assert image or desktop.clipboard == "用户复制的", image


@pytest.mark.skipif(sys.platform != "win32", reason="只在 Windows 模拟 SendInput 的返回值")
def test_windows_releases_only_keys_still_down(monkeypatch: pytest.MonkeyPatch) -> None:
    """拦住所有系统调用。部分送出只补松键，连清理都失败时也不能把原按键当成已拒绝。"""
    assert sys.platform == "win32"
    from aichat_mcp.windows import desktop as win32

    ctrl, v = win32.VK["ctrl"], ord("V")
    sent: list[list[tuple[int, int]]] = []

    def simulate(count: int, items: list[win32.INPUT], size: int) -> int:
        sent.append([(item.u.ki.wVk, item.u.ki.dwFlags) for item in items])
        assert all(item.u.ki.dwExtraInfo == win32.OURS for item in items)
        return accepted if len(sent) == 1 else 0

    monkeypatch.setattr(win32.user32, "SendInput", simulate)
    for accepted, release in ((0, []), (1, [ctrl]), (2, [v, ctrl]), (3, [ctrl]), (4, [])):
        sent.clear()
        if accepted == 4:
            win32.Win32Desktop().keys("primary", "v")
        else:
            with pytest.raises(ValueError) as exc:
                win32.Win32Desktop().keys("primary", "v")
            assert isinstance(exc.value, system.KeysRefused) == (accepted == 0)
        assert len(sent[0]) == 4
        assert sent[1:] == ([[(key, win32.KEYEVENTF_KEYUP) for key in release]] if release else [])


def test_an_error_on_enter_is_not_called_unsent(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """回车可能已经生效，按键接口才报错：不能说没回车，也不能重来；剪贴板还不了也照样记账。"""
    register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    keys = desktop.keys

    def breaks(*names: str) -> None:
        typing = not desktop.in_palette
        keys(*names)
        if names == ("enter",) and typing:
            raise ValueError("发送按键失败")

    desktop.keys = breaks  # type: ignore[method-assign]
    for desktop.stuck in (False, True):
        desktop.box, desktop.clipboard = "", "用户复制的"
        with pytest.raises(ValueError, match="不确定") as error:
            notify(repo, "前端", "后端", post, "看下", desktop=desktop)
        assert "没有回车" not in str(error.value) and ("没能放回去" in str(error.value)) == desktop.stuck
        assert len(desktop.sent) == 1 and rounds.user_spoke(repo, "backend", CODE)
        desktop.sent.clear()
        (repo / ".collab" / "rounds.json").unlink()


def test_only_notices_nobody_had_to_send_are_counted(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """要用户按回车的不算自动通知；用户按了回车，就是介入过了。"""
    count = lambda: rounds._load(repo)["count"]  # noqa: E731
    register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert count() == 1
    notify(repo, "后端", "前端", post, "看下", desktop=desktop, trigger=CODE)
    assert count() == 1  # 只粘贴，没有回车
    desktop.box = ""
    notify(repo, "前端", "后端", post, "看下", desktop=desktop, trigger=CODE)
    assert count() == 1  # 前端能接着做，说明用户按过回车，所以从头数
    desktop.interrupt_at = {desktop.checks + 13}  # 刚粘贴完用户就动了：不回车
    assert "没有回车" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert count() == 0


def test_only_sends_when_the_box_holds_nothing_else(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    # 用户有没写完的草稿，哪怕只是一堆空格：一个字不动，也不留在选中状态，剪贴板还给用户，不算通知过
    for draft in ("写了一半", " " * 50, "\n\n"):
        desktop.box = draft
        with pytest.raises(ValueError, match="后端的输入框里已经有内容"):
            notify(repo, "前端", "后端", post, "看下", desktop=desktop)
        assert desktop.box == draft and not desktop.selected and desktop.clipboard == "用户复制的"
    # 光标在代码或聊天记录里，命令也没能放回来：全选复制会带出一大段，不能往那里贴
    desktop.box, desktop.focused, desktop.refocuses, desktop.page = "", False, False, "整段对话" * 1000
    with pytest.raises(ValueError, match="光标不在输入框里"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert MARK not in "".join(desktop.actions) and desktop.clipboard == "用户复制的"
    assert rounds._load(repo)["notices"] == {}
    # 什么都读不到：要说没送到
    desktop.page = ""
    with pytest.raises(ValueError, match="没进输入框"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.sent == [] and desktop.clipboard == "用户复制的"


def test_a_slow_box_never_gets_the_users_clipboard(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """聊天框按下粘贴后很久才读剪贴板：读到的也得是通知，不能是已经还给用户的内容。"""
    register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    for late, arrives in ((1.5, True), (4, True), (7, False)):
        desktop.late, desktop.box, desktop.clipboard = late, "", "用户复制的两万字"
        desktop.actions.clear()
        if arrives:
            assert "已发送" in notify(repo, "前端", "后端", post, "看下", desktop=desktop), late
            assert desktop.sent[-1].startswith(MARK) and desktop.sent[-1].endswith(MARK)
        else:  # 太慢了就说没送到，但晚到的那次贴进去的仍是通知
            with pytest.raises(ValueError, match="读不到"):
                notify(repo, "前端", "后端", post, "看下", desktop=desktop)
            assert desktop.box.startswith(MARK) and "两万字" not in desktop.box
        assert desktop.clipboard == "用户复制的两万字" and sum(a.startswith(f"ctrl+v「{MARK}") for a in desktop.actions) == 1
    # 贴完马上失焦或者用户动了：也要等它读完再还剪贴板
    for lost in ("steal_at", "interrupt_at"):
        desktop.late, desktop.box, desktop.clipboard, desktop.front, desktop.pauses = 2, "", "用户复制的两万字", 13, 0
        setattr(desktop, lost, 16 if lost == "steal_at" else {desktop.checks + 14})
        assert "没有回车" in notify(repo, "前端", "后端", post, "看下", desktop=desktop), lost
        desktop.pause(10)
        assert desktop.box.startswith(MARK) and desktop.clipboard == "用户复制的两万字", (lost, desktop.box)
        desktop.steal_at, desktop.interrupt_at = 0, set()
    # 核对时光标跑到聊天记录里，复制到了别的：通知要放回去，晚到的那次不能贴进聊天记录
    desktop.late, desktop.box, desktop.page = 3, "", "整段对话"

    def leaves() -> None:
        desktop.focused = False

    desktop.on_paste = leaves
    with pytest.raises(ValueError, match="读不到"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert not desktop.focused
    assert desktop.box.startswith(MARK) and desktop.clipboard == "用户复制的两万字"
    assert rounds.user_spoke(repo, "backend", CODE)  # 用户看到后自己按回车，对方能凭编号接着通知
    desktop.on_paste = lambda: None
    desktop.focused = True
    # 等的时候剪贴板被别的程序换掉：不抢回来，也不回车
    desktop.late, desktop.box, desktop.pauses = 3, "", 0
    desktop.copy_at = 28  # 第二次核对之前
    assert "没有回车" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.clipboard == "用户中途复制的"


def test_typing_right_after_the_paste_is_not_sent(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    desktop._paste = lambda: setattr(desktop, "box", desktop.clipboard + "用户紧接着打的字")  # type: ignore[method-assign]
    assert "还有别的内容" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.sent == [] and desktop.box.endswith("打的字")


def test_user_activity_and_clipboard_are_respected(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    # 粘贴前用户动了：整轮重来，只粘贴一次
    desktop.interrupt_at = {2}
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert [a for a in desktop.actions if a.startswith("等空闲")] == ["等空闲5", "等空闲5"]
    assert sum(a.startswith(f"ctrl+v「{MARK}") for a in desktop.actions) == 1
    # 期间用户复制了新内容：不拿旧内容盖掉
    desktop.user_copies_after_paste, desktop.box = True, ""
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.clipboard == "用户新复制的"
    # 剪贴板里的内容没法原样归还：说明原因，什么都不动
    desktop.unsafe = "是剪切的文件"
    desktop.actions.clear()
    with pytest.raises(ValueError, match="剪切的文件"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.actions == ["等空闲5"]


def test_whatever_was_copied_is_given_back(repo: Path, desktop: FakeDesktop, post: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """图片、文件也能送，送完放回去；远程软件把通知同步回来不算用户复制；放不回去要明说。"""
    register(repo, "第三方", "antigravity", window="server.py", auto_send=True, desktop=desktop)  # 它要跑命令，借两次剪贴板
    send = lambda: notify(repo, "后端", "第三方", post, "看下", desktop=desktop)  # noqa: E731

    def reset() -> None:
        desktop.clipboard, desktop.other_content, desktop.box = "一张图", True, ""
        desktop.in_palette = desktop.selected = False

    reset()
    assert "已发送" in send() and (desktop.clipboard, desktop.other_content) == ("一张图", True)
    # 同步回来的只是我们刚放的文字（换行写法可能变）：照常核对、发送、归还
    synced = []

    def comes_back() -> None:
        synced.append(desktop.clipboard)
        desktop.clipboard, desktop.version = desktop.clipboard.replace("\r\n", "\n").replace("\n", "\r\n"), desktop.version + 1

    desktop.on_paste = comes_back
    reset()
    assert "已发送" in send() and (desktop.clipboard, desktop.other_content) == ("一张图", True)
    assert len(synced) == 2 and synced[0].startswith(">")  # 命令和通知都同步过
    # 发完以后才同步回来
    desktop.on_paste, press = lambda: None, desktop.keys

    def late(*names: str) -> None:
        was_command = desktop.in_palette
        press(*names)
        if names == ("enter",) and not was_command:
            comes_back()

    desktop.keys = late  # type: ignore[method-assign]
    reset()
    assert "已发送" in send() and (desktop.clipboard, desktop.other_content, len(synced)) == ("一张图", True, 3)
    desktop.keys = press  # type: ignore[method-assign]
    # 多了一个字就是用户的；带图片的也是用户的
    for text, image in (("通知和别的", False), (None, True)):
        reset()

        def user_copies(text: str | None = text, image: bool = image) -> None:
            if not desktop.in_palette:
                desktop.clipboard, desktop.other_content = desktop.clipboard if text is None else text, image
                desktop.version += 1

        desktop.on_paste = user_copies
        assert "没有回车" in send()
        assert desktop.other_content is image and desktop.clipboard != "一张图"
    # 放不回去：送到了也要告诉用户；没送到的，两件事都要说
    desktop.on_paste, desktop.stuck = lambda: None, True
    monkeypatch.setattr("aichat_mcp.chatbox.GIVE_BACK", 2)
    reset()
    assert all(part in send() for part in ("已发送", "没能放回去"))
    reset()
    desktop.box = "写了一半"
    with pytest.raises(ValueError, match="已经有内容.*没能放回去"):
        send()
    assert desktop.box == "写了一半"


def test_any_step_can_be_interrupted(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """每一步都轮流出状况：用户动了、焦点被抢走、剪贴板被改。用步骤最多的 Antigravity 来试。"""
    register(repo, "第三方", "antigravity", window="server.py", auto_send=True, desktop=desktop)
    send = lambda: notify(repo, "后端", "第三方", post, "看下", desktop=desktop)  # noqa: E731
    send()
    checks, pauses = desktop.checks, desktop.pauses
    assert checks >= 9 and pauses >= 7

    def reset() -> None:
        desktop.clipboard, desktop.box, desktop.in_palette, desktop.selected = "用户复制的", "", False, False
        desktop.copy_touches = False
        desktop.checks, desktop.pauses, desktop.interrupt_at, desktop.steal_at, desktop.copy_at = 0, 0, set(), 0, 0
        desktop.sent.clear()
        desktop.actions.clear()

    def pasted() -> int:
        return sum(a.startswith(f"ctrl+v「{MARK}") for a in desktop.actions)

    outcomes = []
    for step in range(1, checks + 1):  # 粘贴前被打断就重来，粘贴后被打断就不回车；都只粘一次
        reset()
        desktop.interrupt_at = {step}
        outcomes.append("已发送" in send())
        assert (pasted(), len(desktop.sent)) == (1, outcomes[-1]), step
        assert desktop.clipboard == "用户复制的" and not desktop.selected, step
    assert outcomes == [True] * (checks - 3) + [False] * 3
    for step in range(1, pauses + 1):
        reset()
        desktop.steal_at = step
        try:
            result = send()
        except ValueError as error:
            assert "焦点" in str(error) and pasted() == 0, step
        else:
            assert "没有回车" in result and pasted() == 1, step
        assert desktop.stray == [] == desktop.sent and desktop.clipboard == "用户复制的", step
    unsure = 0
    for step, touches in ((step, touches) for step in range(1, pauses + 1) for touches in (True, False)):
        reset()
        desktop.copy_at, desktop.copy_touches = step, touches
        try:
            send()
        except ValueError as error:
            assert "已经有内容" in str(error) and pasted() == 0, step
        if desktop.before_copy == "ctrl+c" and not touches:
            unsure += 1  # 工具刚按过 Ctrl+C，用户又没动键鼠：分不清是谁复制的，只保证不发错
            assert all(text.startswith(MARK) and text.endswith(MARK) for text in desktop.sent), step
        else:
            assert (pasted(), desktop.clipboard) == (1, "用户中途复制的"), (step, touches)
    assert unsure < pauses / 1.5
    # 读回时用户刚好截了图（截图工具不一定经过键鼠）：不能拿旧内容盖掉图片
    reset()
    desktop.copy_at, desktop.copy_image = pauses, True
    assert "没有回车" in send()
    assert desktop.other_content and desktop.sent == [] and not desktop.selected


def test_a_failed_write_or_a_late_copy_never_loses_the_clipboard(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    send = lambda: notify(repo, "前端", "后端", post, "看下", desktop=desktop)  # noqa: E731
    write, restore = desktop.write_clipboard, desktop.restore_clipboard

    def emptied(*_: object) -> int:
        """清空了，却没写进去；只坏这一次。"""
        desktop.write_clipboard, desktop.restore_clipboard = write, restore  # type: ignore[method-assign]
        desktop.clipboard, desktop.version = "", desktop.version + 1
        raise Emptied("写不进去", desktop.version)

    desktop.write_clipboard = emptied  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="写不进去"):
        send()
    assert desktop.clipboard == "用户复制的" and not any(a.startswith("ctrl+v") for a in desktop.actions)

    def busy(*_: object) -> None:
        desktop.restore_clipboard = restore  # type: ignore[method-assign]
        raise ValueError("剪贴板被占用")

    def copies() -> None:
        desktop.on_restore = lambda: None
        desktop.write_clipboard("用户刚复制的")

    # 归还写到一半失败；归还前用户复制了新的；第一次没还成，第二次等的时候用户才复制
    for first, late, expected in (
        (emptied, False, "用户复制的"), (restore, True, "用户刚复制的"), (busy, True, "用户刚复制的"), (emptied, True, "用户刚复制的"),
    ):
        desktop.box, desktop.clipboard = "", "用户复制的"
        desktop.restore_clipboard = first  # type: ignore[method-assign]
        desktop.on_restore = copies if late else lambda: None
        result = send()
        assert desktop.clipboard == expected and "没能" not in result, (first, late, desktop.clipboard, result)

    # 写通知前等的时候用户复制了新的：先让开，再来一轮，最后还的是新的
    def copies_before_writing() -> None:
        desktop.on_write = lambda: None
        desktop.write_clipboard("用户刚复制的")

    desktop.box, desktop.clipboard, desktop.on_restore = "", "用户复制的", lambda: None
    desktop.on_write = copies_before_writing
    assert "已粘贴" in send() and desktop.clipboard == "用户刚复制的" and desktop.box.count(MARK) == 2

    # 远程软件在这时把我们自己的文字写回来，不算用户复制，接着送，不用重来
    register(repo, "前端", "codex", desktop=desktop)
    desktop.box, desktop.clipboard = "", "用户复制的"
    writes = iter((False, True))  # 第一次写的是命令，第二次才是通知

    def comes_back() -> None:
        if next(writes, False):
            desktop.version += 1

    desktop.on_write = comes_back
    desktop.actions.clear()
    assert "已粘贴" in notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert desktop.actions.count("f1") == 1 and desktop.clipboard == "用户复制的"

    # 写回来以后，再写的那次又等到用户复制了新的：照样让开重来
    desktop.box, writes = "", iter((None, comes_back, copies_before_writing))

    def then_the_user_copies() -> None:
        if step := next(writes, None):
            desktop.version += 1
            if step is copies_before_writing:
                desktop.clipboard = "用户刚复制的"

    desktop.on_write = then_the_user_copies
    assert "已粘贴" in notify(repo, "后端", "前端", post, "看下", desktop=desktop) and desktop.clipboard == "用户刚复制的"

    # 粘贴以后剪贴板出错，没法接着核对：说明没核对上，照样记下编号，用户按了回车对方能接着通知
    desktop.box, desktop.clipboard, desktop.on_write = "", "用户复制的", lambda: None
    read = desktop.read_clipboard

    def fails_after_paste() -> tuple[str | None, bool]:
        if desktop.box:
            desktop.read_clipboard = read  # type: ignore[method-assign]
            raise ValueError("剪贴板被占用")
        return read()

    desktop.read_clipboard = fails_after_paste  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="读不到这条通知.*没有回车"):
        notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert desktop.box.startswith(MARK) and desktop.clipboard == "用户复制的" and rounds.user_spoke(repo, "frontend", CODE)

    # 一直占着就如实说没还成，哪怕已经清空了
    desktop.box, desktop.clipboard = "", "用户复制的"
    desktop.restore_clipboard = emptied  # type: ignore[method-assign]
    desktop.on_restore = lambda: busy()
    assert "没能" in send() and desktop.clipboard == ""


@pytest.mark.parametrize("clicked", [False, True], ids=["focus-stolen", "user-click"])
def test_focus_is_rechecked_after_reading_a_clipboard_echo(repo: Path, post: str, clicked: bool) -> None:
    """核实同文回写时切走前台。失焦就停，用户点击则等空闲后重新定位，两种情况都不向别处发键。"""
    moved = False
    recorded: list[bool] = []

    class Echo(FakeDesktop):
        def write_clipboard(self, text: str, version: int | None = None) -> int:
            written = super().write_clipboard(text, version)
            if text == MARK and not moved:
                self.version += 1  # 远程软件写回同一段正文，迫使粘贴前重新读板
            return written

        def read_clipboard(self) -> tuple[str | None, bool]:
            nonlocal moved
            if self.clipboard == MARK and not moved:
                moved = True
                self.front, self.touched = 13, clicked
            return super().read_clipboard()

    desktop = Echo(repo.name)
    address = register(repo, "后端", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    send = partial(chatbox.send, repo, address, post, MARK, record=lambda auto: recorded.append(auto), desktop=desktop)
    if clicked:
        assert "已发送" in send()
    else:
        with pytest.raises(system.LostFocus):
            send()
    assert moved and not desktop.stray and not desktop.box
    assert desktop.actions.count("等空闲5") == (2 if clicked else 1)
    assert desktop.sent == ([MARK] if clicked else []) and recorded == ([True] if clicked else [])
    assert desktop.clipboard == "用户复制的"


def test_gives_up_when_clipboard_keeps_changing(repo: Path, desktop: FakeDesktop, post: str, monkeypatch: pytest.MonkeyPatch) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    monkeypatch.setattr("aichat_mcp.chatbox.MAX_WAIT", 0.05)
    desktop.clipboard_version = lambda: desktop.checks  # type: ignore[method-assign]  # 每一步都在变
    assert "排队" in notify(repo, "前端", "后端", post, "看下", desktop=desktop) and desktop.sent == []


def test_restarted_window_is_not_confused_with_a_sidebar(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    # 侧栏建联时，正好把后端的独立窗口当成了主窗口：认出来以后换回主窗口
    addresses = load_addresses(repo)
    _save(repo, replace(addresses["frontend"], hwnd=11))
    notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert desktop.actions[1] == "切到12" and load_addresses(repo)["frontend"].hwnd == 12
    desktop.box = ""
    # 独立窗口关掉了，主窗口的标题碰巧和它一样
    desktop.open[12] = desktop.open.pop(11)
    with pytest.raises(ValueError, match="重新建联"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)


def test_window_is_checked_before_pasting(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    title = desktop.open.pop(11)
    # 重启后句柄变了：独立窗口每次按原标题找，登记不动
    desktop.open[21] = title
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.front == 21 and load_addresses(repo)["backend"].hwnd == 11
    # 独立窗口切成了代码文件：不能粘进去
    desktop.open[21] = f"contracts.py - {repo.name} - {VS}"
    desktop.actions.clear()
    with pytest.raises(ValueError, match="重新建联"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    # 侧栏所在的主窗口标题随文件变，不影响；换成别的项目才拦下
    desktop.box = ""
    desktop.open[12] = f"另一个文件.py - {repo.name} - {VS}"
    assert "已粘贴" in notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    desktop.open[12] = f"另一个文件.py - 其他项目 - {VS}"
    del desktop.open[21]
    desktop.actions.clear()
    with pytest.raises(ValueError, match="重新建联"):
        notify(repo, "后端", "前端", post, "看下", desktop=desktop)
    assert desktop.actions == []


def test_window_is_checked_again_after_switching(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """切过去以后才变的情况：焦点被抢走，或者活动标签变成了代码文件。"""
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    switch = desktop.activate

    def stolen(hwnd: int) -> None:
        switch(13)

    def changed(hwnd: int) -> None:
        switch(hwnd)
        desktop.open[hwnd] = f"contracts.py - {repo.name} - {VS}"

    for behaviour, message in ((stolen, "焦点"), (changed, "contracts.py")):
        desktop.activate = behaviour  # type: ignore[method-assign]
        with pytest.raises(ValueError, match=message):
            notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert not any(a.startswith("ctrl+v") for a in desktop.actions) and desktop.clipboard == "用户复制的"


def test_notify_needs_a_finished_post_and_an_address(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", method="window", window="写工具", desktop=desktop)
    pending = new_post(repo, "前端", "半截", "提议", topic="half", anchor="half")
    made = new_post(repo, "前端", "没要后端做什么", "提议", topic="other", anchor="other")
    path = repo / made.where.split("#")[0]
    path.write_text(path.read_text(encoding="utf-8").replace(made.placeholder, "**下一步**\n\n- 前端、第三方：看"), encoding="utf-8")
    cases = [
        (("前端", "后端", "half", "看下"), "还没写完"),
        (("前端", "后端", "没有这帖", "看下"), "找不到"),
        (("前端", "后端", "other", "看下"), "- 后端："),  # 没说要后端做什么，就不用通知；报错里给出该怎么写
        (("后端", "前端", post, "看下"), "还没建联"),
        (("后端", "后端", post, "看下"), "自己"),
        (("前端", "后端", post, "  "), "摘要"),
        (("前端", "后端", post, "长" * 301), "300"),
    ]
    for arguments, message in cases:
        with pytest.raises(ValueError, match=message):
            notify(repo, *arguments, desktop=desktop)
    assert desktop.actions == [] and pending.where.endswith("#half")
    # 发信方自己没建联也能发，但要提醒对方没法回信
    assert "你自己还没建联" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert "回信给" not in "".join(desktop.actions)
