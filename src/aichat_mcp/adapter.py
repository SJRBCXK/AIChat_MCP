"""按操作方式切换会话和聚焦输入框。只处理本轮桌面交互，不写登记、不记投递次数。"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

from aichat_mcp import addresses, hosts, i18n, system
from aichat_mcp.addresses import Address
from aichat_mcp.system import ClipboardLoan, Desktop, Interrupted, LostFocus, UserInput, Window

LEAVE = 3  # 标题看不出走没走时，等几个 0.5 秒
SETTLE, TRIES = 2.5, 10  # 打开链接后先等多久（秒），再查几次有没有切到，每次隔 0.5 秒


# Mac 端迁移期间保留原导入名，避免平台实现反向依赖新流程。
GuardedInput = system.GuardedInput
GuardedDesktop = system.GuardedDesktop
WaitFor = system.WaitFor


@runtime_checkable
class _VerifiedPaste(Protocol):
    """可直接核对控件的桌面独立处理剪贴板。返回读回、归还和实际回车结果，粘贴后不能再重试。"""

    def paste_verified(
        self, address: Address, window: Window, user: UserInput, text: str, *, project: str,
    ) -> tuple[bool, bool, bool]: ...


def legacy_paste(desktop: Desktop) -> _VerifiedPaste | None:
    """过渡期只给尚未接入原生核验的旧桌面使用，不能在新流程失败后回退。"""
    if isinstance(desktop, GuardedDesktop):
        return None
    return desktop if isinstance(desktop, _VerifiedPaste) else None


class _NativeInput:
    """把现有原生控件接口接到公共流程，原生读框仍要看到它创建的那份借用。"""

    checks, interval = 10, 0.25
    linger_on_error = True

    def __init__(self, desktop: Desktop, user: UserInput, controls: GuardedInput) -> None:
        self.desktop, self.user, self.controls = desktop, user, controls

    def prepare(self, wait_for: WaitFor) -> Window:
        return self.controls.prepare()

    def read_input(self, window: Window) -> str:
        return system.read_input(self.desktop, self.user, self.controls, window)

    def put(self, text: str) -> None:
        self.controls.put(text)

    def press(self, *keys: str, before: Callable[[], None]) -> None:
        self.controls.press(*keys, before=before)

    def give_back(self) -> bool:
        return self.controls.give_back()

    @property
    def cleanup_warning(self) -> str:
        return self.controls.cleanup_warning

    def on_unconfirmed(self) -> None:
        raise self.controls.unconfirmed()


def begin_input(
    repo: Path, desktop: Desktop, user: UserInput, address: Address, window: Window | None, text: str,
    *, borrow: Callable[[Desktop], system.ReturnableClipboard],
) -> system.InputSession:
    """每轮只选一次输入方式，等用户停手后才借剪贴板。"""
    if isinstance(desktop, GuardedDesktop):
        if not window:
            raise ValueError(i18n.tr("mac.unsupported"))
        controls = desktop.guarded_input(repo, address, window, user, text)
        if isinstance(controls, system.InputSession):
            return controls
        return _NativeInput(desktop, user, controls)

    from aichat_mcp.windows.input import KeyboardInput

    clipboard = borrow(desktop)

    def select(wait_for: WaitFor) -> Window:
        return prepare(repo, desktop, user, clipboard, address, window, wait_for=wait_for)

    return KeyboardInput(desktop, user, clipboard, address.name, select)


def registered(address: Address) -> str:
    """按宿主和平台能力说明建联结果及限制。"""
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
    if address.search:
        return text + i18n.tr("register.by_name", host=hosts.name(address.host)) + i18n.tr("register.renamed")
    if address.titled and not address.own_window:
        return text + i18n.tr("register.keep_open", host=hosts.name(address.host)) + i18n.tr("register.renamed")
    return text + i18n.tr("register.no_conversation") + ("" if address.own_window else i18n.tr("register.sidebar"))


def put_away(desktop: Desktop, address: Address) -> bool:
    """判断无项目名区分的桌面软件窗口是否已全部收起至托盘（需通过协议链接唤醒）。"""
    return address.switchable and not hosts.names_project(address.host) and not desktop.windows(address.host)


def prepare(
    repo: Path, desktop: Desktop, user: UserInput, clipboard: ClipboardLoan, address: Address, window: Window | None,
    *, wait_for: WaitFor,
) -> Window:
    """按登记的位置切到对话、放好光标，返回实际窗口。搜索词和通知共用一份剪贴板和等待规则。"""
    window = window or _bring_out(desktop, user, address)
    user.check()
    desktop.activate(window.hwnd)
    desktop.pause(0.3)
    if address.conversation:
        window = _open_conversation(desktop, user, address, window, repo=repo)
    elif address.search:
        _search_conversation(desktop, user, clipboard, address, window, wait_for)
    focus(desktop, user, clipboard, address, window)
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


def _search_conversation(
    desktop: Desktop, user: UserInput, clipboard: ClipboardLoan, address: Address, window: Window,
    wait_for: WaitFor,
) -> None:
    """没有链接的软件，用它的搜索框按名字切到登记的对话；本来就显示着就不搜。

    搜索框没打开的话，光标还在当前对话的输入框里，这时按回车会把对话名发出去。所以贴名字时带一个换行：
    搜索框只有一行，会去掉它，输入框会保留。读回来正好是名字，才按回车。
    """
    title = lambda: _title(desktop, address, window)  # noqa: E731
    if (before := title()) == address.title:
        return
    name, host = address.title.rstrip(".…").strip(), hosts.name(address.host)  # 太长的标题会截断，末尾是省略号
    not_found = i18n.tr("paste.search_not_found", name=address.name, host=host, title=address.title)
    if not name:
        raise ValueError(not_found)
    not_open = i18n.tr("paste.search_not_open", name=address.name, host=host, title=address.title)

    def check_title() -> None:
        if title() != before:  # 软件自己换了对话，那边的草稿不能动
            raise ValueError(not_open)

    def press(*names: str) -> None:
        check_title()
        system.press(desktop, user, window, *names)

    def in_the_box() -> bool:
        """光标还在搜索框里。软件可能正好在读的时候换了对话，所以读完再看标题。"""
        return system.read_input(desktop, user, clipboard, window) == name and title() == before

    press(*address.search["keys"])
    desktop.pause(0.8)
    if system.read_input(desktop, user, clipboard, window):  # 刚打开的搜索框是空的，有字就是草稿
        raise ValueError(not_open)
    clipboard.put(name + "\n")
    system.paste(desktop, user, clipboard, window, before=check_title)
    try:
        found = wait_for(window, name + "\n", lambda text: text in (name, name + "\n"))
        if found == name + "\n":  # 贴进了输入框，原来是空的，清掉不会动到用户的字；用删除键，不碰剪贴板
            press("primary", "a")
            press("backspace")
        if found != name:
            raise ValueError(not_open)
        desktop.pause(0.7)  # 等它搜完
        if not in_the_box():
            raise ValueError(not_open)
        press("enter")
        for _ in range(TRIES):
            desktop.pause(0.5)
            user.check()
            if title() == address.title:
                return
        # 标题没变、读到的还是名字，才是还在搜索框里：关掉，一直开着的话下次再按组合键，光标也回不来
        if title() == before and in_the_box():
            press("escape")
    except (Interrupted, LostFocus) as error:  # 已经贴过，不能让开重来再贴一次
        raise ValueError(not_open) from error
    raise ValueError(not_found)


def focus(desktop: Desktop, user: UserInput, clipboard: ClipboardLoan, address: Address, window: Window) -> None:
    """按位置设置依次运行聚焦命令和快捷键。命令面板的回车不代表发送通知。"""
    if command := address.place.get("command"):  # 没写的，窗口激活后光标自己会回到输入框
        confirm_title(desktop, address, window)  # 显示着代码文件时，有的命令会把选中的代码带进输入框
        _run_command(desktop, user, clipboard, address, window, command)
    if then := address.place.get("then"):
        system.press(desktop, user, window, *then)
        desktop.pause(0.8)


def _touch_main_window(repo: Path, desktop: Desktop, user: UserInput, address: Address, window: Window) -> Window:
    """让链接开在这个项目里：软件把它交给最后用过的主窗口，单独拖出来的窗口不算，不先切一下可能开到别的项目。

    从外面分不出哪个是主窗口，所以这个项目别的窗口都切一遍。返回最后停留的窗口。
    """
    others = [w for w in desktop.windows(address.host) if w.hwnd != window.hwnd and hosts.shows(address.host, w.title, repo.name)]
    if not address.own_window:
        # 侧栏换号时，让只靠标题猜作独立窗口的那扇留在最后，从那里开链接。
        others.sort(key=lambda w: addresses.holder(repo, address, w.hwnd) is None)
    for other in others:
        user.check()
        desktop.activate(other.hwnd)
        desktop.pause(0.3)
    return others[-1] if others else window


def target_window(repo: Path, desktop: Desktop, address: Address, hwnd: int) -> Window | None:
    """核对实际窗口。原生控件路径只认独立弹窗，原有链接路径允许独立对话暂时回到主窗。"""
    found = next((w for w in desktop.windows(address.host) if w.hwnd == hwnd), None)
    if not found or not hosts.shows(address.host, found.title, repo.name) or (address.titled and found.title != address.title):
        return None
    # 枚举窗口期间也可能重新建联。收件人和占用必须来自枚举后的同一份登记。
    snapshot = addresses.load_addresses(repo)
    owner = addresses.holder(repo, address, hwnd, snapshot)
    # 侧栏之间可以共享，holder 此时返回 None。独立弹窗则要拦住最后一次列窗期间新增的侧栏占用。
    if owner and (owner.own_window or isinstance(desktop, GuardedDesktop)):
        return None
    current = snapshot.get(address.id)
    if current is None or not address.same_recipient(current):
        return None
    # 没有链接或搜索时，旧登记只能靠窗口定位。允许上一轮补记实际落点，不能继续投到已改绑的旧窗口。
    if not address.switchable and current.hwnd not in (address.hwnd, hwnd):
        return None
    return found


def _follow_main_link(repo: Path, desktop: Desktop, user: UserInput, address: Address, candidate: Window, other: Window) -> Window:
    """侧栏换号且同项目有多扇窗时，只接受链接实际切到的主窗。第一次已经在主窗上，就换个起点再试一次。"""
    for start in (other, candidate):  # 已经停在 other，只有第一次没切窗才换起点
        if start == candidate:
            if not target_window(repo, desktop, address, candidate.hwnd):
                break
            user.check()
            desktop.activate(start.hwnd)
            desktop.pause(0.3)
        user.check()
        if desktop.foreground() != start.hwnd or not any(
            w.hwnd == start.hwnd and hosts.shows(address.host, w.title, repo.name) for w in desktop.windows(address.host)
        ):
            raise LostFocus(i18n.tr("paste.lost_focus"))
        desktop.open_link(address.link)
        desktop.pause(SETTLE)
        for _ in range(TRIES):
            user.check()
            front = desktop.foreground()
            if front != start.hwnd:
                actual = target_window(repo, desktop, address, front)
                if actual is None:
                    raise ValueError(i18n.tr("paste.not_opened", name=address.name, host=hosts.name(address.host)))
                desktop.check_privilege(actual.hwnd)
                return actual
            desktop.pause(0.5)
    raise ValueError(i18n.tr("paste.not_opened", name=address.name, host=hosts.name(address.host)))


def _open_conversation(desktop: Desktop, user: UserInput, address: Address, window: Window, *, repo: Path) -> Window:
    """通过协议链接切回并聚焦目标对话，返回其最终所在窗口。

    标题与对话名绑定的位置按标题确认。侧栏换号且主窗不明时，以链接实际落点为准。
    其他位置确认窗口未切换。即便目标已显示也重新触发链接，让光标落回输入框。
    """
    if address.own_window:
        _touch_main_window(repo, desktop, user, address, window)
    elif window.hwnd != address.hwnd and not address.titled and hosts.names_project(address.host):
        other = _touch_main_window(repo, desktop, user, address, window)
        if other.hwnd != window.hwnd:
            return _follow_main_link(repo, desktop, user, address, window, other)

    def shown() -> Window | None:
        matches = [w for w in desktop.windows(address.host) if w.title == address.title]
        if not address.titled:  # 离开桌面应用当前页面时只需知道是否显示
            return matches[0] if matches else None
        for w in matches:
            if w.hwnd == address.hwnd:
                return target_window(repo, desktop, address, w.hwnd)
        available = [w for w in matches if target_window(repo, desktop, address, w.hwnd)]
        return available[0] if len(available) == 1 else None

    if (leave := address.place.get("leave")) and shown():  # 先离开再切回来，光标才会进输入框
        user.check()
        desktop.open_link(leave)
        for _ in range(TRIES if address.titled else LEAVE):  # 标题看不出走没走的，等一会儿就当走了
            desktop.pause(0.5)
            user.check()
            if not shown():
                break
    user.check()
    desktop.open_link(address.link)
    desktop.pause(SETTLE)
    for _ in range(TRIES):
        user.check()
        if address.titled:
            if found := shown():
                if found.hwnd != window.hwnd:
                    desktop.check_privilege(found.hwnd)
                desktop.activate(found.hwnd)
                desktop.pause(0.3)
                return found
        elif desktop.foreground() == window.hwnd:
            if actual := target_window(repo, desktop, address, window.hwnd):
                return actual
            break
        desktop.pause(0.5)
    raise ValueError(i18n.tr("paste.not_opened", name=address.name, host=hosts.name(address.host)))


def _run_command(
    desktop: Desktop, user: UserInput, clipboard: ClipboardLoan, address: Address, window: Window, command: str
) -> None:
    """经由命令面板（``F1``）执行指定命令，避免依赖自定义快捷键并借剪贴板绕开中文输入法干扰。"""
    system.press(desktop, user, window, "f1")
    desktop.pause(0.4)
    system.press(desktop, user, window, "primary", "a")
    clipboard.put(">" + command)
    system.paste(desktop, user, clipboard, window, before=lambda: confirm_title(desktop, address, window))
    desktop.pause(0.5)
    system.press(desktop, user, window, "enter")
    desktop.pause(0.8)


def _title(desktop: Desktop, address: Address, window: Window) -> str:
    return next((w.title for w in desktop.windows(address.host) if w.hwnd == window.hwnd), "")


def confirm_title(desktop: Desktop, address: Address, window: Window) -> None:
    title = _title(desktop, address, window)
    if address.titled and title != address.title:
        raise ValueError(i18n.tr("paste.tab_changed", name=address.name, title=title))
