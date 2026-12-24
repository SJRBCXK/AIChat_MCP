"""把一段文字送进 VS Code 里的聊天框。

护栏：等用户停手才动；粘贴前用户一动就整轮重来，粘贴后就不再重来，免得粘两次；每次按键前都核对前台窗口，
对不上就停；粘贴后把输入框读回来核对，和原文一样才允许回车；剪贴板里是图片或文件就不动它，用完还原，
用户新复制的内容不覆盖；默认只粘贴不回车。
"""

import re
import time
from dataclasses import dataclass

from aichat_mcp.addresses import Address
from aichat_mcp.system import Desktop, Interrupted, UserInput, Window

IDLE, IDLE_AGAIN = 3, 5  # 用户停手几秒才动；被打断后要多等一会儿
MAX_WAIT = 45  # 总共最多等多久。太长的话，有些软件会先判定工具超时


@dataclass(frozen=True)
class Focus:
    """怎么把光标送进侧栏的输入框：先从命令面板运行 ``command``，再按 ``then``。"""

    command: str
    then: tuple[str, ...] = ()


SIDEBARS = {
    "codex": Focus("Codex: Open Codex Sidebar"),
    # 它的 Ctrl+L 是开关：已聚焦时按会关掉面板。先把焦点移到状态栏，再按就一定是聚焦输入框。
    # 前提是扩展设置 antigravity.keybindingScheme 为默认的 vscode；改成 agy 后这个键变成 Ctrl+I
    "antigravity": Focus("View: Focus Status Bar", ("ctrl", "l")),
}


class _LostFocus(ValueError):
    pass


def deliver(desktop: Desktop, address: Address, window: Window, text: str) -> str:
    deadline = time.monotonic() + MAX_WAIT
    with desktop.exclusive(MAX_WAIT) as user:
        idle = IDLE
        while True:
            user.wait_idle(idle, deadline)
            if time.monotonic() > deadline:
                raise ValueError("一直被打断，没有送。请让用户方便时转告，或稍后再通知")
            # 每一轮都在用户停手后才读剪贴板：等待期间用户可能复制了新内容
            clipboard = _BorrowedClipboard(desktop)
            try:
                _paste(desktop, user, clipboard, address, window, text)
                return _check_and_send(desktop, user, clipboard, address, window, text)
            except Interrupted:  # 只会来自粘贴之前
                idle = IDLE_AGAIN
            finally:
                clipboard.give_back()


def _paste(
    desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, address: Address, window: Window, text: str
) -> None:
    user.check()
    desktop.activate(window.hwnd)
    desktop.pause(0.3)
    if address.method == "sidebar":  # 独立窗口激活后，光标自己会回到输入框
        focus = SIDEBARS[address.app]
        _run_command(desktop, user, clipboard, window, focus.command)
        if focus.then:
            _press(desktop, user, window, *focus.then)
            desktop.pause(0.8)
    user.check()
    _confirm_title(desktop, address, window)
    clipboard.put(text)
    _press(desktop, user, window, "ctrl", "v")


def _check_and_send(
    desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, address: Address, window: Window, text: str
) -> str:
    """已经粘贴了：核对输入框，能回车就回车。从这里起不抛 ``Interrupted``。"""
    pasted = f"已粘贴到{address.name}的聊天框"
    advice = "没有回车，请用户看一眼再发。不要重复通知"
    desktop.pause(0.5)  # 等对方读完剪贴板
    try:
        found, expected = _squeeze(_read_back(desktop, user, clipboard, window)), _squeeze(text)
        if expected not in found:
            user.check()  # 用户刚好在操作时，读到的不算数
            raise ValueError(
                f"粘贴后在{address.name}的聊天框里读不到这条通知，可能没进输入框，没有回车。请用户看一眼，不要重复通知"
            )
        if found != expected:
            return f"{pasted}，但框里原来就有字，{advice}"
        if not address.auto_send:
            return f"{pasted}，{advice}"
        _press(desktop, user, window, "enter")
    except Interrupted, _LostFocus:
        return f"{pasted}；用户刚好在操作，{advice}"
    return f"已发送给{address.name}"


def _read_back(desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, window: Window) -> str:
    """全选复制，读出输入框里的字；什么都没复制到就返回空。只在本机比对，不经过模型。"""
    _press(desktop, user, window, "ctrl", "a")
    try:
        desktop.pause(0.1)
        clipboard.check()
        _press(desktop, user, window, "ctrl", "c")
        for _ in range(10):  # VS Code 要绕一圈才真正复制，等剪贴板变了再取消选中
            desktop.pause(0.05)
            if clipboard.changed:
                return clipboard.take(user)
        return ""
    finally:
        # 不能留在选中状态，否则用户一打字就把内容盖掉了
        if desktop.foreground() == window.hwnd:
            desktop.keys("right")


def _squeeze(text: str) -> str:
    """去掉空白再比：有的输入框复制出来会多空行。"""
    return re.sub(r"[\s\u200b\ufeff]+", "", text)


class _BorrowedClipboard:
    """借用剪贴板，用完还原。中途用户自己复制过东西，就不再动它。"""

    def __init__(self, desktop: Desktop) -> None:
        self._desktop = desktop
        self._saved, is_other = desktop.read_clipboard()
        if is_other:
            raise ValueError("剪贴板里是图片或文件（从 Excel 复制的单元格也带图片），送消息会冲掉它，所以没有送")
        self._version = desktop.clipboard_version()
        self._borrowed = False

    @property
    def changed(self) -> bool:
        return self._desktop.clipboard_version() != self._version

    def check(self) -> None:
        if self.changed:
            raise Interrupted

    def put(self, text: str) -> None:
        self.check()
        self._version = self._desktop.write_clipboard(text)
        self._borrowed = True

    def take(self, user: UserInput) -> str:
        """取走我们按 Ctrl+C 复制到的字。用户刚好在操作时，可能是用户复制的，就留着不还原。"""
        text, _ = self._desktop.read_clipboard()
        if not user.interrupted:
            self._version = self._desktop.clipboard_version()
        return text or ""

    def give_back(self) -> None:
        if self._borrowed and not self.changed:
            self._desktop.write_clipboard(self._saved)


def _run_command(
    desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, window: Window, command: str
) -> None:
    """从命令面板运行命令，不依赖各人自己绑的快捷键。粘贴命令名是为了避开中文输入法。"""
    _press(desktop, user, window, "f1")
    desktop.pause(0.4)
    _press(desktop, user, window, "ctrl", "a")
    clipboard.put(">" + command)
    _press(desktop, user, window, "ctrl", "v")
    desktop.pause(0.5)
    _press(desktop, user, window, "enter")
    desktop.pause(0.8)


def _press(desktop: Desktop, user: UserInput, window: Window, *names: str) -> None:
    """按键前先确认用户没动、前台还是目标窗口，免得按到别的地方。"""
    user.check()
    if desktop.foreground() != window.hwnd:
        raise _LostFocus("焦点被别的窗口拿走了，没有粘贴")
    desktop.keys(*names)


def _confirm_title(desktop: Desktop, address: Address, window: Window) -> None:
    title = next((w.title for w in desktop.windows() if w.hwnd == window.hwnd), "")
    if address.method == "window" and title != window.title:
        raise ValueError(f"{address.name}的窗口切到了「{title}」，没有粘贴，请重新建联")
