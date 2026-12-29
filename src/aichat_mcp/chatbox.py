"""聊天框投递模块（``chatbox`` 通道）：切到对方的窗口，把通知粘贴进输入框。

安全护栏：
0. 贴之前先看输入框：全选复制一次，什么都没复制到才贴，不动用户的草稿，也不会贴进代码文件；
1. 空闲避让：等待用户停止键鼠操作后才执行切窗与剪贴板操作；粘贴前检测到真人输入即退让重试，
   粘贴完成后不再重试，防止重复粘贴；
2. 焦点与标题核验：每次按键前校验无真人打断且前台窗口为目标句柄；独立窗口模式额外核对窗口标题；
3. 本机读回核对：粘贴后通过全选复制在本地内存逐字比对（仅归一化换行符，原文不回传模型），
   确认框内无残留草稿且开启 ``auto_send`` 时才执行回车；
4. 剪贴板保护：先把原来的内容整份存进内存，送完归还；没法原样归还的就不送。用户中途复制了新内容就留新的，远程软件把
   我们刚放的文字同步回来不算。聊天框可能过一会儿才来读剪贴板，所以没核对上之前剪贴板里一直是通知，免得它读到已经还给用户的内容。
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

from aichat_mcp import hosts, i18n
from aichat_mcp.addresses import Address, locate
from aichat_mcp.system import Busy, Desktop, InUse, Interrupted, UnconfirmedPaste, Unkeepable, UserInput, Window

CHANNEL = "chatbox"  # agents/ 里的位置用这个名字指到这里
IDLE = 5  # 用户停手多久才算停手（秒）；想词时常会停 3 秒，太短会抢走窗口
MAX_WAIT = 40  # 单次投递总等待上限（秒），避免超出 MCP 客户端工具调用超时；等不到就排队
AGAIN_WAIT = 8  # 排队轮到时最多等多久（秒）：已经看过用户停手了，不行就让开，不占着桌面
CHECKS, LINGER = 5, 3  # 粘贴后最多核对几次；都没读到时，再等多久（秒）才还剪贴板
GIVE_BACK = 2  # 归还剪贴板最多试几次，每次遇到被占用会等 1 秒
LEAVE = 3  # 标题看不出走没走时，等几个 0.5 秒
SETTLE, TRIES = 2.5, 10  # 打开链接后先等多久（秒），再查几次有没有切到，每次隔 0.5 秒


class _LostFocus(ValueError):
    pass


class _NotSeen(ValueError):
    """粘贴过，但读不到；通知可能晚一点才进输入框。"""


@runtime_checkable
class _VerifiedPaste(Protocol):
    """可直接核对控件的桌面独立处理剪贴板。返回读回、归还和实际回车结果，粘贴后不能再重试。"""

    def paste_verified(
        self, address: Address, window: Window, user: UserInput, text: str, *, project: str,
    ) -> tuple[bool, bool, bool]: ...


def registered(address: Address) -> str:
    text = i18n.tr(
        "register.done_window", name=address.name, app=address.app, method=address.method, title=address.title,
        switch=i18n.tr("register.on") if address.auto_send else i18n.tr("register.off"), time=address.registered_at,
    )
    if sys.platform == "darwin":
        from aichat_mcp.macos import paste_rules

        if not paste_rules(address):
            text += i18n.tr("mac.remembered") if address.conversation else i18n.tr("register.no_conversation")
            if not address.conversation and not address.own_window:
                text += i18n.tr("mac.identify")
            return text + " " + i18n.tr("mac.unsupported")
        if address.own_window:
            return text + i18n.tr("mac.popup") + i18n.tr("register.renamed")
    if address.conversation:
        text += i18n.tr("register.conversation")
        if address.titled:
            return text + i18n.tr("register.renamed")
        return text if hosts.names_project(address.host) else text + i18n.tr("register.unchecked", host=hosts.name(address.host))
    if address.titled and not address.own_window:
        return text + i18n.tr("register.keep_open", host=hosts.name(address.host)) + i18n.tr("register.renamed")
    return text + i18n.tr("register.no_conversation") + ("" if address.own_window else i18n.tr("register.sidebar"))


def send(
    repo: Path, address: Address, post: str, text: str, *, record: Callable[..., None], desktop: Desktop | None, wait: float | None = None
) -> str:
    """定位目标窗口并在安全护栏下粘贴投递；按实际是否自动回车记账，等待超 ``wait`` 秒（默认 ``MAX_WAIT``）抛出 ``Busy``。"""
    if desktop is None:
        raise ValueError(i18n.tr("notify.window_needs_windows", to=address.name))
    if address.missing:
        raise ValueError(i18n.tr("paste.no_conversation", name=address.name))  # 还去开的话，软件会给一个新对话
    window = None if put_away(desktop, address) else locate(repo, address, desktop)
    if window:
        desktop.check_privilege(window.hwnd)
    try:
        entered, result = _deliver(desktop, address, window, text, MAX_WAIT if wait is None else wait, project=repo.name)
    except (_NotSeen, UnconfirmedPaste):
        record(auto=False)  # 用户之后看到了再按回车，对方照样能凭编号接着通知
        raise
    record(auto=entered)
    return result


def put_away(desktop: Desktop, address: Address) -> bool:
    """判断无项目名区分的桌面软件窗口是否已全部收起至托盘（需通过协议链接唤醒）。"""
    return bool(address.conversation) and not hosts.names_project(address.host) and not desktop.windows(address.host)


def _deliver(
    desktop: Desktop, address: Address, window: Window | None, text: str, wait: float, *, project: str,
) -> tuple[bool, str]:
    """在跨进程互斥与键鼠避让护栏下，将通知文本预填至目标聊天框并按需读回核对后发送。返回按没按回车，和给 Agent 的说明。"""
    deadline = time.monotonic() + wait
    with desktop.exclusive(wait) as user:
        while True:
            user.wait_idle(IDLE, deadline)
            if time.monotonic() > deadline:
                raise Busy(i18n.tr("paste.interrupted"))
            if isinstance(desktop, _VerifiedPaste):
                if not window:
                    raise ValueError(i18n.tr("mac.unsupported"))
                try:
                    seen, restored, entered = desktop.paste_verified(address, window, user, text, project=project)
                except Interrupted:  # 仅允许在按下粘贴键之前让开重试
                    continue
                if entered:
                    result = i18n.tr("paste.sent", name=address.name)
                elif seen:
                    result = i18n.tr("paste.result", pasted=i18n.tr("paste.pasted", name=address.name), advice=i18n.tr("paste.advice"))
                else:
                    result = i18n.tr("paste.not_found", name=address.name)
                if not restored:
                    result = i18n.tr("paste.not_given_back", result=result)
                if not seen and not entered:
                    raise _NotSeen(result)
                return entered, result
            # 每一轮都在用户停手后才读剪贴板：等待期间用户可能复制了新内容
            clipboard = _BorrowedClipboard(desktop)
            try:
                # 等用户停手的这段时间里，窗口也可能被收起来
                current = _bring_out(desktop, user, address) if window is None or put_away(desktop, address) else window
                current = _paste(desktop, user, clipboard, address, current, text)
                entered, result = _check_and_send(desktop, user, clipboard, address, current, text)
            except Interrupted:  # 只会来自粘贴之前
                if not clipboard.give_back():  # 再来一轮，会把剪贴板里剩的当成用户的
                    raise ValueError(i18n.tr("paste.not_given_back", result=i18n.tr("paste.interrupted"))) from None
            except ValueError as error:
                if clipboard.give_back():
                    raise
                kind = _NotSeen if isinstance(error, _NotSeen) else ValueError  # 剪贴板里剩的是我们的，不能再来一次
                raise kind(i18n.tr("paste.not_given_back", result=error)) from error
            except BaseException:
                clipboard.give_back()
                raise
            else:
                return entered, result if clipboard.give_back() else i18n.tr("paste.not_given_back", result=result)


def _paste(
    desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, address: Address, window: Window, text: str
) -> Window:
    """粘贴进输入框，返回粘贴到的窗口：打开对话时可能会换到另一个窗口。"""
    user.check()
    desktop.activate(window.hwnd)
    desktop.pause(0.3)
    if address.conversation:
        window = _open_conversation(desktop, user, address, window)
    if command := address.place.get("command"):  # 没写的，窗口激活后光标自己会回到输入框
        _run_command(desktop, user, clipboard, window, command)
    if then := address.place.get("then"):
        _press(desktop, user, window, *then)
        desktop.pause(0.8)
    user.check()
    _confirm_title(desktop, address, window)
    in_use = _read_back(desktop, user, clipboard, window)
    user.check()  # 用户刚好在操作时，读到的不算数
    if in_use:
        raise InUse(i18n.tr("paste.in_use", name=address.name))
    clipboard.put(text)
    _press(desktop, user, window, "primary", "v")
    return window


def _bring_out(desktop: Desktop, user: UserInput, address: Address) -> Window:
    """在用户空闲后通过协议链接唤醒收起至托盘的桌面窗口，避免抢夺前台焦点。"""
    user.check()
    desktop.open_link(address.link)
    desktop.pause(SETTLE)
    for _ in range(TRIES):
        user.check()
        if windows := desktop.windows(address.host):
            desktop.check_privilege(windows[0].hwnd)
            return windows[0]
        desktop.pause(0.5)
    raise ValueError(i18n.tr("paste.not_out", name=address.name, host=hosts.name(address.host)))


def _open_conversation(desktop: Desktop, user: UserInput, address: Address, window: Window) -> Window:
    """通过协议链接切回并聚焦目标对话，返回其最终所在窗口。

    标题与对话名绑定的位置按标题确认目标窗口（兼容软件将其打开至同项目另一窗口或主窗口短暂前置）；
    其余位置确认窗口未切换。即便当前已显示目标对话也重新触发链接，确保重启或失焦后光标落回输入框。
    """
    shown = lambda: next((w for w in desktop.windows(address.host) if w.title == address.title), None)  # noqa: E731
    if (leave := address.place.get("leave")) and shown():  # 先离开再切回来，光标才会进输入框
        desktop.open_link(leave)
        for _ in range(TRIES if address.titled else LEAVE):  # 标题看不出走没走的，等一会儿就当走了
            desktop.pause(0.5)
            user.check()
            if not shown():
                break
    desktop.open_link(address.link)
    desktop.pause(SETTLE)
    for _ in range(TRIES):
        user.check()
        if address.titled:
            if found := shown():
                desktop.activate(found.hwnd)
                desktop.pause(0.3)
                return found
        elif desktop.foreground() == window.hwnd:
            return window
        desktop.pause(0.5)
    raise ValueError(i18n.tr("paste.not_opened", name=address.name, host=hosts.name(address.host)))


def _check_and_send(
    desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, address: Address, window: Window, text: str
) -> tuple[bool, str]:
    """粘贴后执行本机读回核对，并在开启 ``auto_send`` 且内容严格一致时回车发送；本阶段不再向外抛出 ``Interrupted``。"""
    pasted = i18n.tr("paste.pasted", name=address.name)
    advice = i18n.tr("paste.advice")
    try:
        for _ in range(CHECKS):
            desktop.pause(0.5)  # 等对方读完剪贴板
            found = _read_back(desktop, user, clipboard, window).replace("\r\n", "\n")  # 各家只有换行写法不同
            if text in found:
                break
            if found:  # 核对时复制到了别的，放回通知，它晚点来读也不会贴错；是用户复制的就不抢回来
                clipboard.put(text)
        else:
            desktop.pause(LINGER)
            raise _NotSeen(i18n.tr("paste.not_found", name=address.name))
        if found != text:
            return False, i18n.tr("paste.not_empty", pasted=pasted, advice=advice)
        if not address.auto_send:
            return False, i18n.tr("paste.result", pasted=pasted, advice=advice)
        _press(desktop, user, window, "enter")
    except (Interrupted, _LostFocus):
        return False, i18n.tr("paste.user_busy", pasted=pasted, advice=advice)
    return True, i18n.tr("paste.sent", name=address.name)


def _read_back(desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, window: Window) -> str:
    """全选并复制输入框文本，供本机比对（不传给模型），结束后取消选中状态。"""
    _press(desktop, user, window, "primary", "a")
    found = ""
    try:
        desktop.pause(0.1)
        clipboard.check()
        _press(desktop, user, window, "primary", "c")
        for _ in range(10):  # 轮询等待聊天框完成异步剪贴板写入
            desktop.pause(0.05)
            if clipboard.changed:
                found = clipboard.take(user)
                break
        return found
    finally:
        # 必须解除全选状态，防止用户后续敲键覆盖正文；即便期间挪动过鼠标也需执行。
        # 空框里可能有灰色的建议，按右方向键等于接受它，所以没读到字时按左
        if desktop.foreground() == window.hwnd:
            desktop.keys("right" if found else "left")


class _BorrowedClipboard:
    """基于序列版本号的剪贴板安全借用封装：自动备份与按需还原，不覆盖用户中途复制的新内容。"""

    def __init__(self, desktop: Desktop) -> None:
        self._desktop = desktop
        try:
            self._saved, self._version = desktop.save_clipboard()
        except ValueError as error:
            raise Unkeepable(str(error)) from error
        self._borrowed = False
        self._last: str | None = None  # 我们最后放进去或复制出来的文字

    @property
    def changed(self) -> bool:
        return self._desktop.clipboard_version() != self._version

    def check(self) -> None:
        if self.changed and not self._came_back():
            raise Interrupted

    def _came_back(self) -> bool:
        """版本变了，但内容就是我们最后那段文字：远程软件同步过去又写了回来，不是用户复制的。"""
        if self._last is None:
            return False
        version = self._desktop.clipboard_version()
        text, _ = self._desktop.read_clipboard()  # 是图片或文件时没有文字
        if text is None or text.replace("\r\n", "\n") != self._last.replace("\r\n", "\n"):
            return False
        self._version = version
        return True

    def put(self, text: str) -> None:
        self.check()
        self._version = self._desktop.write_clipboard(text)
        self._borrowed, self._last = True, text

    def take(self, user: UserInput) -> str:
        """读取本程序触发复制后写入的文本。若期间发生真人操作或写入了非文字格式，则保留现状不覆盖。"""
        text, is_other = self._desktop.read_clipboard()
        if not user.interrupted and not is_other:
            self._version = self._desktop.clipboard_version()
            self._borrowed, self._last = True, text  # 用户原来的内容已经被换掉，要还
        return text or ""

    def give_back(self) -> bool:
        """归还原来的内容。没借过，或者用户已经复制了新的，都不用还；想还却放不回去时返回 ``False``。"""
        for _ in range(GIVE_BACK):
            try:
                if not self._borrowed or self.changed and not self._came_back():
                    return True
                self._desktop.restore_clipboard(self._saved)
                return True
            except ValueError:  # 被别的程序占着
                continue
        return False


def _run_command(
    desktop: Desktop, user: UserInput, clipboard: _BorrowedClipboard, window: Window, command: str
) -> None:
    """经由命令面板（``F1``）执行指定命令，避免依赖自定义快捷键并借剪贴板绕开中文输入法干扰。"""
    _press(desktop, user, window, "f1")
    desktop.pause(0.4)
    _press(desktop, user, window, "primary", "a")
    clipboard.put(">" + command)
    _press(desktop, user, window, "primary", "v")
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
    title = next((w.title for w in desktop.windows(address.host) if w.hwnd == window.hwnd), "")
    if address.titled and title != address.title:
        raise ValueError(i18n.tr("paste.tab_changed", name=address.name, title=title))
