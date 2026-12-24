"""VS Code 桌面预填投递模块（``window`` / ``sidebar`` 模式）。

安全护栏：
1. 空闲避让：等待用户停止键鼠操作后才执行切窗与剪贴板操作；粘贴前检测到真人输入即退让重试，
   粘贴完成后不再重试，防止重复粘贴；
2. 焦点与标题核验：每次按键前校验无真人打断且前台窗口为目标句柄；独立窗口模式额外核对窗口标题；
3. 本机读回核对：粘贴后通过全选复制在本地内存逐字比对（仅归一化换行符，原文不回传模型），
   确认框内无残留草稿且开启 ``auto_send`` 时才执行回车；
4. 剪贴板保护：检测到图片或文件时立即放弃；借用纯文字剪贴板后仅在序列号未变时还原。
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from aichat_mcp import i18n
from aichat_mcp.addresses import Address
from aichat_mcp.system import Desktop, Interrupted, UserInput, Window

IDLE, IDLE_AGAIN = 3, 5  # 首次空闲等待阈值与被打断后的退让等待阈值（秒）
MAX_WAIT = 45  # 单次投递总等待上限（秒），避免超出 MCP 客户端工具调用超时


@dataclass(frozen=True)
class Focus:
    """VS Code 侧栏聚焦策略：先经命令面板执行 ``command``，再按需发送后续组合键 ``then``。"""

    command: str
    then: tuple[str, ...] = ()


SIDEBARS = {
    "codex": Focus("Codex: Open Codex Sidebar"),
    # Antigravity 的 Ctrl+L 为切换开关（已聚焦时会关闭面板）：先将焦点移至状态栏确保离开侧栏，再按 Ctrl+L 必为聚焦输入框。
    # 依赖扩展设置 antigravity.keybindingScheme 为默认值 vscode（切换为 agy 方案时快捷键变为 Ctrl+I）。
    "antigravity": Focus("View: Focus Status Bar", ("ctrl", "l")),
}


class _LostFocus(ValueError):
    pass


def deliver(desktop: Desktop, address: Address, window: Window, text: str) -> str:
    """在跨进程互斥与键鼠避让护栏下，将通知文本预填至目标 VS Code 聊天框并按需读回核对后发送。"""
    deadline = time.monotonic() + MAX_WAIT
    with desktop.exclusive(MAX_WAIT) as user:
        idle = IDLE
        while True:
            user.wait_idle(idle, deadline)
            if time.monotonic() > deadline:
                raise ValueError(i18n.tr("paste.interrupted"))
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
    """粘贴后执行本机读回核对，并在开启 ``auto_send`` 且内容严格一致时回车发送；本阶段不再向外抛出 ``Interrupted``。"""
    pasted = i18n.tr("paste.pasted", name=address.name)
    advice = i18n.tr("paste.advice")
    desktop.pause(0.5)  # 等对方读完剪贴板
    try:
        found = _read_back(desktop, user, clipboard, window).replace("\r\n", "\n")  # 各家只有换行写法不同
        if text not in found:
            user.check()  # 用户刚好在操作时，读到的不算数
            raise ValueError(i18n.tr("paste.not_found", name=address.name))
        if found != text:
            return i18n.tr("paste.not_empty", pasted=pasted, advice=advice)
        if not address.auto_send:
            return i18n.tr("paste.result", pasted=pasted, advice=advice)
        _press(desktop, user, window, "enter")
    except (Interrupted, _LostFocus):
        return i18n.tr("paste.user_busy", pasted=pasted, advice=advice)
    return i18n.tr("paste.sent", name=address.name)


def _read_back(desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, window: Window) -> str:
    """通过 ``Ctrl+A`` / ``Ctrl+C`` 读取目标输入框文本供本机内存比对（不传给模型），结束后取消选中状态。"""
    _press(desktop, user, window, "ctrl", "a")
    try:
        desktop.pause(0.1)
        clipboard.check()
        _press(desktop, user, window, "ctrl", "c")
        for _ in range(10):  # 轮询等待 VS Code Webview 完成异步剪贴板写入
            desktop.pause(0.05)
            if clipboard.changed:
                return clipboard.take(user)
        return ""
    finally:
        # 必须解除全选状态，防止用户后续敲键覆盖正文；即便期间挪动过鼠标也需执行
        if desktop.foreground() == window.hwnd:
            desktop.keys("right")


class _BorrowedClipboard:
    """基于序列版本号的剪贴板安全借用封装：自动备份与按需还原，不覆盖用户中途复制的新内容。"""

    def __init__(self, desktop: Desktop) -> None:
        self._desktop = desktop
        self._saved, is_other = desktop.read_clipboard()
        if is_other:
            raise ValueError(i18n.tr("paste.other_clipboard"))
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
        """读取本程序触发 ``Ctrl+C`` 写入的文本；若期间发生真人操作或写入了非文字格式，则保留现状不覆盖。"""
        text, is_other = self._desktop.read_clipboard()
        if not user.interrupted and not is_other:
            self._version = self._desktop.clipboard_version()
        return text or ""

    def give_back(self) -> None:
        if self._borrowed and not self.changed:
            self._desktop.write_clipboard(self._saved)


def _run_command(
    desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, window: Window, command: str
) -> None:
    """经由 VS Code 命令面板（``F1``）执行指定命令，避免依赖自定义快捷键并借剪贴板绕开中文输入法干扰。"""
    _press(desktop, user, window, "f1")
    desktop.pause(0.4)
    _press(desktop, user, window, "ctrl", "a")
    clipboard.put(">" + command)
    _press(desktop, user, window, "ctrl", "v")
    desktop.pause(0.5)
    _press(desktop, user, window, "enter")
    desktop.pause(0.8)


def _press(desktop: Desktop, user: UserInput, window: Window, *names: str) -> None:
    """受护栏保护的按键发送：发送前严格核验无真人输入且目标窗口仍位于前台。"""
    user.check()
    if desktop.foreground() != window.hwnd:
        raise _LostFocus(i18n.tr("paste.lost_focus"))
    desktop.keys(*names)


def _confirm_title(desktop: Desktop, address: Address, window: Window) -> None:
    title = next((w.title for w in desktop.windows() if w.hwnd == window.hwnd), "")
    if address.method == "window" and title != window.title:
        raise ValueError(i18n.tr("paste.tab_changed", name=address.name, title=title))
