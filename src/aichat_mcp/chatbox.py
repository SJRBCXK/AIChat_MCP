"""聊天框投递模块（``chatbox`` 通道）：切到对方的窗口，把通知粘贴进输入框。

安全护栏：
0. 贴之前先看输入框：读到空框才贴，不动用户的草稿，也不会贴进代码文件；
1. 空闲避让：等待用户停止键鼠操作后才执行切窗与剪贴板操作；粘贴前检测到真人输入即退让重试，
   粘贴完成后不再重试，防止重复粘贴；
2. 焦点与标题核验：每次按键前校验无真人打断且前台窗口为目标句柄；独立窗口模式额外核对窗口标题；
3. 本机读回核对：粘贴后读回内容，在本地内存逐字比对（仅归一化换行符，原文不回传模型），
   确认框内无残留草稿且开启 ``auto_send`` 时才执行回车；
4. 剪贴板保护：先把原来的内容整份存进内存，送完归还；没法原样归还的就不送。用户中途复制了新内容就留新的，远程软件把
   我们刚放的文字同步回来不算。聊天框可能过一会儿才来读剪贴板，所以没核对上之前剪贴板里一直是通知，免得它读到已经还给用户的内容。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Protocol, runtime_checkable

from aichat_mcp import adapter, addresses, i18n, system
from aichat_mcp.addresses import Address
from aichat_mcp.idle import AGAIN_WAIT, IDLE, MAX_WAIT
from aichat_mcp.system import Busy, Desktop, Emptied, InUse, Interrupted, LostFocus, UnconfirmedPaste, Unkeepable, UserInput, Window

CHANNEL = "chatbox"  # agents/ 里的位置用这个名字指到这里
CHECKS, LINGER = 5, 3  # 粘贴后最多核对几次；都没读到时，再等多久（秒）才还剪贴板
GIVE_BACK = 2  # 归还剪贴板最多试几次，每次遇到被占用会等 1 秒


class _NotSeen(ValueError):
    """粘贴过，但读不到；通知可能晚一点才进输入框。"""


@dataclass(frozen=True)
class _Delivery:
    """正文的回车和读回是两件事。只有完整读回、归属明确，才带回实际收件窗口。"""

    entered: bool
    message: str
    verified: Window | None = None


@runtime_checkable
class _VerifiedPaste(Protocol):
    """可直接核对控件的桌面独立处理剪贴板。返回读回、归还和实际回车结果，粘贴后不能再重试。"""

    def paste_verified(
        self, address: Address, window: Window, user: UserInput, text: str, *, project: str,
    ) -> tuple[bool, bool, bool]: ...


def registered(address: Address) -> str:
    """供建联入口使用的提示。"""
    return adapter.registered(address)


def send(
    repo: Path, address: Address, post: str, text: str, *, record: Callable[..., None], desktop: Desktop | None, wait: float | None = None
) -> str:
    """定位目标窗口并在安全护栏下粘贴投递；按实际是否自动回车记账，等待超 ``wait`` 秒（默认 ``MAX_WAIT``）抛出 ``Busy``。"""
    if desktop is None:
        raise ValueError(i18n.tr("notify.window_needs_windows", to=address.name))
    if address.missing:
        raise ValueError(i18n.tr("paste.no_conversation", name=address.name))  # 还去开的话，软件会给一个新对话
    if not put_away(desktop, address):
        addresses.locate(repo, address, desktop)  # 找不到就直接说明原因，不等用户停手，也不保存候选
    try:
        result = _deliver(repo, desktop, address, text, MAX_WAIT if wait is None else wait)
    except (_NotSeen, UnconfirmedPaste):
        record(auto=False)  # 用户之后看到了再按回车，对方照样能凭编号接着通知
        raise
    record(auto=result.entered)
    if result.verified is not None and not address.own_window and result.verified.hwnd != address.hwnd:
        try:
            addresses.remember(repo, address, result.verified)
        except (ValueError, OSError):  # 送达已经记账，更新窗口失败不能转入排队重发
            return i18n.tr("paste.not_remembered", result=result.message)
    return result.message


def put_away(desktop: Desktop, address: Address) -> bool:
    """判断无项目名区分的桌面软件窗口是否已全部收起至托盘（需通过协议链接唤醒）。"""
    return adapter.put_away(desktop, address)


def _recipient(repo: Path, original: Address) -> Address:
    """重读本轮收件目标。允许窗口换号和主窗口切换文件，不接手别的会话或回车授权。"""
    current = addresses.load_addresses(repo).get(original.id)
    if current is None or not original.same_recipient(current):
        raise ValueError(i18n.tr("paste.address_changed", name=original.name))
    return current


def _deliver(repo: Path, desktop: Desktop, original: Address, text: str, wait: float) -> _Delivery:
    """每次让开后重新核对登记、窗口与权限。整个等待过程共用同一截止时间。"""
    deadline = time.monotonic() + wait
    with desktop.exclusive(wait) as user:
        while True:
            user.wait_idle(IDLE, deadline)
            if time.monotonic() > deadline:
                raise Busy(i18n.tr("paste.interrupted"))
            address = _recipient(repo, original)
            if address.missing:
                raise ValueError(i18n.tr("paste.no_conversation", name=address.name))
            window = None if put_away(desktop, address) else addresses.locate(repo, address, desktop)
            if window:
                desktop.check_privilege(window.hwnd)
            if isinstance(desktop, adapter.GuardedDesktop):
                if not window:
                    raise ValueError(i18n.tr("mac.unsupported"))
                try:
                    clipboard = desktop.guarded_input(repo, address, window, user, text)
                except Interrupted:  # 刚等到空闲、还没借用时用户又接手了
                    continue
            elif isinstance(desktop, _VerifiedPaste):
                if not window:
                    raise ValueError(i18n.tr("mac.unsupported"))
                try:
                    seen, restored, entered = desktop.paste_verified(address, window, user, text, project=repo.name)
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
                return _Delivery(entered, result)  # 旧接口不提供最终窗口，不能据此刷新登记
            else:
                # 每一轮都在用户停手后才读剪贴板：等待期间用户可能复制了新内容
                clipboard = _BorrowedClipboard(desktop)
            try:
                current = _paste(desktop, user, clipboard, address, window, text, repo=repo)
                delivery = _check_and_send(desktop, user, clipboard, address, current, text, repo=repo)
            except Interrupted:  # 只会来自粘贴之前
                if warning := _give_back(clipboard, i18n.tr("paste.interrupted")):
                    raise ValueError(warning) from None
            except ValueError as error:
                if not (warning := _give_back(clipboard, str(error))):
                    raise
                kind = type(error) if isinstance(error, (_NotSeen, UnconfirmedPaste)) else ValueError  # 剪贴板里剩的是我们的，不能再来一次
                raise kind(warning) from error
            except BaseException:
                clipboard.give_back()
                raise
            else:
                if warning := _give_back(clipboard, delivery.message):
                    return replace(delivery, message=warning)
                return delivery


def _give_back(clipboard: _BorrowedClipboard | adapter.GuardedInput, result: str) -> str:
    """归还失败或控件清理失败时补充说明，保留已经发生的投递结果。"""
    restored = clipboard.give_back()
    cleanup = clipboard.cleanup_warning if isinstance(clipboard, adapter.GuardedInput) else ""
    if restored and not cleanup:
        return ""
    if not restored:
        result = i18n.tr("paste.not_given_back", result=result)
    return f"{result} {cleanup}" if cleanup else result


def _paste(
    desktop: Desktop, user: UserInput, clipboard: system.ClipboardLoan, address: Address, window: Window | None, text: str, *, repo: Path,
) -> Window:
    """粘贴进输入框，返回粘贴到的窗口：打开对话时可能会换到另一个窗口。"""
    window = adapter.prepare(
        repo, desktop, user, clipboard, address, window,
        wait_for=partial(_wait_for, desktop, user, clipboard),
    )
    user.check()
    adapter.confirm_title(desktop, address, window)
    in_use = system.read_input(desktop, user, clipboard, window)
    user.check()  # 用户刚好在操作时，读到的不算数
    if in_use:
        raise InUse(i18n.tr("paste.in_use", name=address.name))
    clipboard.put(text)
    adapter.confirm_title(desktop, address, window)  # 读输入框、等剪贴板的时候也可能换了对话

    def confirm() -> None:
        if adapter.target_window(repo, desktop, address, window.hwnd) is None:
            raise ValueError(i18n.tr("paste.address_changed", name=address.name))

    if isinstance(clipboard, adapter.GuardedInput):
        clipboard.press("primary", "v", before=confirm)
    else:
        confirm()
        system.press(desktop, user, window, "primary", "v")
    return window


def _wait_for(
    desktop: Desktop, user: UserInput, clipboard: system.ClipboardLoan, window: Window, text: str, arrived: Callable[[str], bool]
) -> str:
    """粘贴 ``text`` 以后多读几轮，返回读到的；一直没到就再等一会儿，返回空的。

    聊天框可能很晚才来读剪贴板，所以等的时候剪贴板里一直是 ``text``，免得它贴进去的是用户的内容。
    用户动了、焦点丢了也一样：马上不再按键，等一会儿才让调用方去还剪贴板。
    """
    try:
        checks, interval = (10, 0.25) if isinstance(clipboard, adapter.GuardedInput) else (CHECKS, 0.5)
        for _ in range(checks):
            desktop.pause(interval)  # 等对方读完剪贴板
            found = system.read_input(desktop, user, clipboard, window).replace("\r\n", "\n")  # 各家只有换行写法不同
            if arrived(found):
                return found
            if found:  # 核对时复制到了别的，放回去，它晚点来读也不会贴错；是用户复制的就不抢回来
                clipboard.put(text)
    except (Interrupted, LostFocus):
        desktop.pause(LINGER)
        raise
    except (ValueError, OSError):
        if isinstance(clipboard, adapter.GuardedInput):
            desktop.pause(LINGER)
        raise
    desktop.pause(LINGER)
    return ""


def _check_and_send(
    desktop: Desktop, user: UserInput, clipboard: system.ClipboardLoan, address: Address, window: Window, text: str, *, repo: Path,
) -> _Delivery:
    """粘贴后执行本机读回核对，并在开启 ``auto_send`` 且内容严格一致时回车发送；本阶段不再向外抛出 ``Interrupted``。"""
    pasted = i18n.tr("paste.pasted", name=address.name)
    advice = i18n.tr("paste.advice")
    try:
        found = _wait_for(desktop, user, clipboard, window, text, lambda found: text in found)
        if not found:
            raise _NotSeen(i18n.tr("paste.not_found", name=address.name))
        if found != text:
            return _Delivery(False, i18n.tr("paste.not_empty", pasted=pasted, advice=advice))
        verified = adapter.target_window(repo, desktop, address, window.hwnd)
        if not verified or user.interrupted or desktop.foreground() != window.hwnd:
            if isinstance(clipboard, adapter.GuardedInput):
                raise clipboard.unconfirmed()
            return _Delivery(False, i18n.tr("paste.result", pasted=pasted, advice=advice))
        if not address.auto_send:
            return _Delivery(False, i18n.tr("paste.result", pasted=pasted, advice=advice), verified)
    except (Interrupted, LostFocus) as error:
        if isinstance(clipboard, adapter.GuardedInput):
            raise clipboard.unconfirmed() from error
        return _Delivery(False, i18n.tr("paste.user_busy", pasted=pasted, advice=advice))
    except (_NotSeen, UnconfirmedPaste):
        raise
    except (ValueError, OSError) as error:  # 剪贴板或登记读不了；已经粘贴过，照样要记账，不能当成没送
        raise _NotSeen(i18n.tr("paste.not_found", name=address.name)) from error

    def confirm() -> None:
        nonlocal verified
        verified = adapter.target_window(repo, desktop, address, window.hwnd)
        if not verified:
            raise ValueError(i18n.tr("paste.address_changed", name=address.name))

    try:
        if isinstance(clipboard, adapter.GuardedInput):
            clipboard.press("enter", before=confirm)
        else:
            system.press(desktop, user, window, "enter")
    except UnconfirmedPaste:
        raise
    except (Interrupted, LostFocus):
        return _Delivery(False, i18n.tr("paste.user_busy", pasted=pasted, advice=advice))
    except ValueError as error:  # 按键可能已经生效，接口才报错
        raise UnconfirmedPaste(i18n.tr("paste.enter_failed", pasted=pasted)) from error
    return _Delivery(True, i18n.tr("paste.sent", name=address.name), verified)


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
        """放进我们的文字。等剪贴板时用户复制了新的，就抛 ``Interrupted`` 让开。"""
        self.check()
        try:
            self._version = self._write(text)
        except Emptied as error:
            self._emptied(error)
            raise
        self._borrowed, self._last = True, text

    def _write(self, text: str, *, again: bool = False) -> int:
        before = self._version
        try:
            return self._desktop.write_clipboard(text, before)
        except Emptied:
            raise
        except ValueError:
            self.check()
            if again or self._version == before:  # 版本没变，是真的写不进去
                raise
            return self._write(text, again=True)  # 只是远程软件把我们的文字写了回来，再写一次

    def _emptied(self, error: Emptied) -> None:
        """没写成，但原来的内容已经被我们清掉：记下剩下的这块板，归还时才不会当成用户新复制的。"""
        self._borrowed, self._version, self._last = True, error.version, None

    def _nothing_owed(self) -> bool:
        """没借过，或者用户已经复制了新的，都不用还。只看，不写。"""
        return not self._borrowed or self.changed and not self._came_back()

    def take(self, user: UserInput) -> str:
        """读取本程序触发复制后写入的文本。若期间发生真人操作或写入了非文字格式，则保留现状不覆盖。"""
        text, is_other = self._desktop.read_clipboard()
        if not user.interrupted and not is_other:
            self._version = self._desktop.clipboard_version()
            self._borrowed, self._last = True, text  # 用户原来的内容已经被换掉，要还
        return text or ""

    def give_back(self) -> bool:
        """归还原来的内容；不用还的也算还好了，想还却放不回去时返回 ``False``。"""
        for _ in range(GIVE_BACK):
            try:
                if self._nothing_owed():
                    return True
                self._desktop.restore_clipboard(self._saved, self._version)
                return True
            except Emptied as error:
                self._emptied(error)
            except ValueError:  # 被别的程序占着，或者等的时候有了新内容；回到开头再看一次
                continue
        try:
            return self._nothing_owed()  # 最后一次没还成，也可能是等的时候用户复制了新的
        except ValueError:
            return False
