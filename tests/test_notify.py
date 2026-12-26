"""register、notify：登记回信地址，把通知送进对方聊天框。全程用假桌面，不碰真实窗口和剪贴板。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import partial
from pathlib import Path

import pytest

from aichat_mcp import delivery, rounds
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.records import new_post
from aichat_mcp.system import Interrupted, Window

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
        self.front, self.actions = 13, []
        self.clipboard, self.other_content, self.version = "用户复制的", False, 1
        self.checks, self.interrupt_at, self.touched = 0, set(), False
        self.user_copies_after_paste = False
        self.target, self.stray = 0, []
        self.pauses, self.steal_at, self.copy_at = 0, 0, 0
        self.copy_touches, self.copy_image = False, False
        self.box, self.sent = "", []  # 聊天输入框里的字，和已经发出去的
        self.focused, self.in_palette, self.selected = True, False, False

    def windows(self) -> list[Window]:
        return [Window(hwnd, title) for hwnd, title in self.open.items()]

    def check_privilege(self, hwnd: int) -> None: ...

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

    def foreground(self) -> int:
        return self.front

    def keys(self, *names: str) -> None:
        if self.front != self.target:
            self.stray.append(names)  # 按到别的窗口上了
        self.actions.append("+".join(names) + (f"「{self.clipboard}」" if names == ("ctrl", "v") else ""))
        if names == ("f1",):
            self.in_palette = True
        elif names == ("enter",) and self.in_palette:
            self.in_palette = False
        elif self.in_palette or not self.focused:
            return
        elif names == ("ctrl", "a"):
            self.selected = True
        elif names == ("ctrl", "c") and self.selected and self.box:
            # Claude 的输入框复制出来是 \r\n
            self.clipboard, self.version = self.box.replace("\n", "\r\n"), self.version + 1
        elif names == ("right",):
            self.selected = False
        elif names == ("ctrl", "v"):
            self.box = self.clipboard if self.selected else self.box + self.clipboard
            if self.user_copies_after_paste:
                self.clipboard, self.version = "用户新复制的", self.version + 1
        elif names == ("enter",):
            self.sent.append(self.box)
            self.box = ""

    def read_clipboard(self) -> tuple[str | None, bool]:
        return None if self.other_content else self.clipboard, self.other_content

    def write_clipboard(self, text: str | None) -> int:
        self.clipboard, self.version, self.other_content = text or "", self.version + 1, False
        return self.version

    def clipboard_version(self) -> int:
        return self.version

    def pause(self, seconds: float) -> None:
        self.pauses += 1
        if self.pauses == self.steal_at:
            self.front = 13
        if self.pauses == self.copy_at:
            self.touched, self.other_content = self.copy_touches, self.copy_image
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

    address = register(repo, "后端", "claude", window="写工具", desktop=desktop)
    assert (address.hwnd, address.method, address.auto_send) == (11, "window", False)
    # 独立窗口已经归后端，侧栏的一方就只剩一个可选
    assert register(repo, "前端", "codex", desktop=desktop).hwnd == 12
    # 同一窗口的两个侧栏可以并存
    assert register(repo, "第三方", "antigravity", desktop=desktop).hwnd == 12
    assert set(load_addresses(repo)) == {"backend", "frontend", "reviewer"}

    cases = [
        (("谁", "claude"), {}, "没有「谁」"),
        (("第三方", "记事本"), {}, "软件"),
        (("第三方", "claude"), {"window": "server.py"}, "已经登记"),
        (("第三方", "claude"), {"window": "没这个"}, "没找到"),
        (("前端", "codex"), {"method": "queue"}, "送法"),
        (("第三方", "claude"), {"method": "sidebar"}, "送法"),
    ]
    for arguments, options, message in cases:
        with pytest.raises(ValueError, match=message):
            register(repo, *arguments, desktop=desktop, **options)


def test_each_app_is_focused_its_own_way(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", window="写工具", desktop=desktop)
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
        # 默认只粘贴，不回车；全选复制读回来核对，再取消选中；用完把剪贴板还回去
        assert desktop.actions == ["等空闲3", *steps, f"ctrl+v「{message}」", "ctrl+a", "ctrl+c", "right"]
        assert (desktop.box, desktop.sent, desktop.clipboard) == (message, [], "用户复制的")
    desktop.actions.clear()
    notify(repo, "前端", "后端", post, "收到", desktop=desktop)
    assert desktop.actions[1] == "切到11" and "f1" not in desktop.actions


def test_auto_send_is_a_switch(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", window="写工具", auto_send=True, desktop=desktop)
    assert "已发送" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.actions[-1] == "enter" and len(desktop.sent) == 1


def test_only_notices_nobody_had_to_send_are_counted(repo: Path, desktop: FakeDesktop, post: str) -> None:
    """要用户按回车的不算自动通知；用户按了回车，就是介入过了。"""
    count = lambda: rounds._load(repo)["count"]  # noqa: E731
    register(repo, "后端", "claude", window="写工具", auto_send=True, desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert count() == 1
    notify(repo, "后端", "前端", post, "看下", desktop=desktop, trigger=CODE)
    assert count() == 1  # 只粘贴，没有回车
    desktop.box = ""
    notify(repo, "前端", "后端", post, "看下", desktop=desktop, trigger=CODE)
    assert count() == 1  # 前端能接着做，说明用户按过回车，所以从头数
    desktop.box = "用户的草稿"
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert count() == 0  # 本来会自动回车，但框里有草稿，没发出去


def test_only_sends_when_the_box_holds_nothing_else(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", window="写工具", auto_send=True, desktop=desktop)
    # 用户有没写完的草稿，哪怕只是一堆空格：不回车，草稿和通知都留着，也不留在选中状态
    for draft in ("写了一半", " " * 50, "\n\n"):
        desktop.box = draft
        assert "原来就有内容" in notify(repo, "前端", "后端", post, "看下", desktop=desktop)
        assert desktop.box.startswith(f"{draft}{MARK} 【前端") and not desktop.selected
    # 光标不在输入框里：什么都读不到，要说没送到
    desktop.box, desktop.focused = "", False
    with pytest.raises(ValueError, match="没进输入框"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.sent == [] and desktop.clipboard == "用户复制的"


def test_user_activity_and_clipboard_are_respected(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", window="写工具", desktop=desktop)
    # 粘贴前用户动了：整轮重来，只粘贴一次
    desktop.interrupt_at = {2}
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert [a for a in desktop.actions if a.startswith("等空闲")] == ["等空闲3", "等空闲5"]
    assert sum(a.startswith("ctrl+v") for a in desktop.actions) == 1
    # 期间用户复制了新内容：不拿旧内容盖掉
    desktop.user_copies_after_paste, desktop.box = True, ""
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.clipboard == "用户新复制的"
    # 剪贴板里是图片：不动
    desktop.other_content = True
    desktop.actions.clear()
    with pytest.raises(ValueError, match="图片或文件"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert desktop.actions == ["等空闲3"]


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
    for step in range(1, pauses + 1):
        reset()
        # 最后一步之前刚按过 Ctrl+C，只能靠键鼠动过来认出是用户复制的
        desktop.copy_at, desktop.copy_touches = step, step == pauses
        send()
        assert (pasted(), desktop.clipboard) == (1, "用户中途复制的"), step
    # 读回时用户刚好截了图（截图工具不一定经过键鼠）：不能拿旧内容盖掉图片
    reset()
    desktop.copy_at, desktop.copy_image = pauses, True
    with pytest.raises(ValueError, match="读不到"):
        send()
    assert desktop.other_content and desktop.sent == [] and not desktop.selected


def test_gives_up_when_clipboard_keeps_changing(repo: Path, desktop: FakeDesktop, post: str, monkeypatch: pytest.MonkeyPatch) -> None:
    register(repo, "后端", "claude", window="写工具", desktop=desktop)
    monkeypatch.setattr("aichat_mcp.vscode.MAX_WAIT", 0.05)
    desktop.clipboard_version = lambda: desktop.checks  # type: ignore[method-assign]  # 每一步都在变
    with pytest.raises(ValueError, match="没有送"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)


def test_restarted_window_is_not_confused_with_a_sidebar(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", window="写工具", desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    # 独立窗口关掉了，主窗口的标题碰巧和它一样
    desktop.open[12] = desktop.open.pop(11)
    with pytest.raises(ValueError, match="重新建联"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)


def test_window_is_checked_before_pasting(repo: Path, desktop: FakeDesktop, post: str) -> None:
    register(repo, "后端", "claude", window="写工具", desktop=desktop)
    register(repo, "前端", "codex", desktop=desktop)
    title = desktop.open.pop(11)
    # 重启后句柄变了：独立窗口按原标题找回，并更新登记
    desktop.open[21] = title
    notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    assert load_addresses(repo)["backend"].hwnd == 21
    # 独立窗口切成了代码文件：不能粘进去
    desktop.open[21] = f"contracts.py - {repo.name} - {VS}"
    desktop.actions.clear()
    with pytest.raises(ValueError, match="重新建联"):
        notify(repo, "前端", "后端", post, "看下", desktop=desktop)
    # 侧栏所在的主窗口标题随文件变，不影响；换成别的项目才拦下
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
    register(repo, "后端", "claude", window="写工具", desktop=desktop)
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
    register(repo, "后端", "claude", window="写工具", desktop=desktop)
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
