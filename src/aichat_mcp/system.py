"""桌面系统原语抽象层：定义窗口管理、键鼠监听与剪贴板操作的平台无关协议。

Windows 实现位于 ``windows/``，Mac 实现位于 ``macos/``。单元测试通过内存替身实现本协议，以在不触碰真实桌面与剪贴板的前提下
覆盖全部安全护栏分支。
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from aichat_mcp import i18n

if TYPE_CHECKING:
    from aichat_mcp.addresses import Address


SYSTEMS = {"win32": "aichat_mcp.windows.desktop.Win32Desktop", "darwin": "aichat_mcp.macos.desktop.MacDesktop"}


class Interrupted(Exception):
    """投递途中检测到真人键鼠输入，用于中止本轮尝试并退让重试。"""


class LostFocus(ValueError):
    """前台已离开目标窗口，不能再往那里发键。"""


class Busy(ValueError):
    """用户持续操作或桌面互斥锁被占用；尚未改动目标窗口，可转入后台排队等待空闲。"""


class InUse(ValueError):
    """目标输入框当前存在未发送文本，已中止粘贴以保护用户草稿。"""


class Unkeepable(ValueError):
    """系统剪贴板包含无法无损备份或涉密的内容，已中止借用。"""


class Emptied(ValueError):
    """剪贴板已清空，新内容却没写全。原来的内容已经不在，按 ``version`` 认出剩下的这块板，照样要归还。"""

    def __init__(self, message: str, version: int) -> None:
        super().__init__(message)
        self.version = version


class KeysRefused(ValueError):
    """系统明确没有接收任何按键。"""


class PasteKeyError(ValueError):
    """发出粘贴键时出错，无法排除已经粘贴。准备操作不算正文投递。"""


class UnconfirmedPaste(ValueError):
    """正文可能已粘贴，无法确认结果。记作未回车且禁止重试。"""


@dataclass(frozen=True)
class Window:
    """聊天框所在的顶层窗口。"""

    hwnd: int  # 窗口句柄（重启后可能变化，由 addresses.locate 核验）
    title: str  # 窗口标题，用于按项目名匹配与独立窗口防切换核对


@dataclass(frozen=True)
class Seen:
    """自检枚举到的单个顶层窗口脱敏摘要（不含窗口标题原文，防止隐私泄露）。"""

    version: str  # 可执行文件版本号，读取失败时为空字符串
    kind: str  # 顶层窗口类名
    shown: bool  # 窗口是否可见（最小化至托盘时为 False）
    titled: bool  # 窗口是否具备非空标题
    right_kind: bool  # 类名是否匹配 hosts/ 配置
    right_title: bool  # 标题是否匹配 hosts/ 关键标识


class UserInput(Protocol):
    """真人键鼠输入监听接口（仅检测活动事件以实现防打扰避让，不记录按键内容或坐标）。"""

    @property
    def interrupted(self) -> bool:
        """自上次空闲等待完成后，期间是否发生过真人键鼠输入。"""
        ...

    def wait_idle(self, seconds: float, deadline: float) -> None:
        """等待用户停手 ``seconds`` 秒且未按住修饰键；超过 ``deadline`` 抛 ``Busy``。"""
        ...

    def check(self) -> None:
        """每小步前调用：期间用户动过就抛 ``Interrupted``。"""
        ...


class ClipboardLoan(Protocol):
    """同一轮投递共用的剪贴板借用。操作方可以读写，但备份和归还只由流程负责。"""

    @property
    def changed(self) -> bool: ...

    def check(self) -> None: ...

    def put(self, text: str) -> None: ...

    def take(self, user: UserInput) -> str: ...


@dataclass(frozen=True)
class ActivitySample:
    """触发层的报告：系统只报告状态，怎么等、什么时候让开由 ``idle.py`` 定。活动记号只比较相等性，不包含输入内容。"""

    stamp: object
    idle_seconds: float | None  # 无可靠的历史空闲时间时，从开始观察算起
    held: bool = False
    reachable: bool = True
    locked: bool = False


class Desktop(Protocol):
    """桌面投递依赖的最小系统原语集合。"""

    def windows(self, host: str) -> list[Window]:
        """只读列出宿主 ``host`` 当前可见的窗口，不切换焦点。"""
        ...

    def inspect(self, host: str) -> list[Seen]:
        """自检用：``host`` 的程序开着的所有窗口，没显示的、和设置对不上的也算；没在运行就是空的。"""
        ...

    def opens(self, scheme: str) -> bool:
        """自检用：有没有软件接 ``scheme`` 开头的链接。只查登记，不打开。"""
        ...

    def launched_by(self) -> list[str]:
        """一层层启动本工具的程序的路径，近的在前；中间有谁已经退出，就到那里为止。"""
        ...

    def check_privilege(self, hwnd: int) -> None:
        """检查当前进程与目标窗口权限是否匹配（防 UIPI 静默丢弃按键），不匹配抛 ``ValueError``。"""
        ...

    def activity(self) -> object:
        """用户最近一次操作的记号，变了就是动过。只看一眼，不装监听；远程软件的操作不一定看得到。"""
        ...

    def reachable(self) -> bool:
        """现在能不能切窗口、按键。全屏放映、玩游戏、弹着管理员确认时不行。"""
        ...

    def locked(self) -> bool:
        """是不是锁屏了。锁屏就不送了，解锁以后也不再送。"""
        ...

    def exclusive(self, timeout: float) -> AbstractContextManager[UserInput]:
        """获取跨进程桌面互斥锁并启动真人输入监听，确保同一时刻仅执行单次桌面投递；一直拿不到时抛 ``Busy``。"""
        ...

    def activate(self, hwnd: int) -> None:
        """还原最小化窗口并切到前台；切失败时抛 ``ValueError``。"""
        ...

    def open_link(self, url: str) -> None:
        """用系统默认的方式打开链接，马上返回；没有软件认这种链接时抛 ``ValueError``。"""
        ...

    def foreground(self) -> int:
        """返回当前前台窗口句柄。"""
        ...

    def keys(self, *names: str) -> None:
        """按顺序按下并倒序松开一组按键，键名用小写。

        ``primary`` 表示编辑快捷键的主修饰键（Windows 为 Ctrl，macOS 为 Command）。
        例如 ``keys('primary', 'v')`` 表示粘贴。显式的 ``ctrl`` 始终表示 Control。
        """
        ...

    def read_clipboard(self) -> tuple[str | None, bool]:
        """读取剪贴板，返回 ``(纯文本, 是否包含图片或文件等非文字内容)``。"""
        ...

    def save_clipboard(self) -> tuple[Any, int]:
        """把剪贴板里的内容备份到内存，返回 ``(备份, 备份时的版本号)``；没法原样归还的抛 ``ValueError`` 说明原因，不去动它。"""
        ...

    def restore_clipboard(self, saved: Any, version: int | None = None) -> None:
        """把备份放回去；放不进去时抛 ``ValueError``，可以拿同一份备份再试。

        给了 ``version`` 时，占住剪贴板以后再核对一次：对不上说明有了新内容，不动它，抛 ``ValueError``。
        Mac 不看这个参数，用备份里自己记的版本核对。清空了却没写全的抛 ``Emptied``。
        """
        ...

    def write_clipboard(self, text: str, version: int | None = None) -> int:
        """写入纯文本到剪贴板，返回写入后的剪贴板序列版本号。``version`` 和 ``Emptied`` 同 ``restore_clipboard``。"""
        ...

    def clipboard_version(self) -> int:
        """返回系统剪贴板当前序列版本号，用于判断中途是否被用户或外部程序改写。"""
        ...

    def pause(self, seconds: float) -> None:
        """短暂等待界面响应或焦点落定。"""
        ...


@runtime_checkable
class InputReader(Protocol):
    """可直接读控件的桌面。只返回本机核对用的文字；读不了或无法确认控件时抛错，不能当作空框。"""

    def read_input(self, user: UserInput, clipboard: ClipboardLoan, window: Window) -> str: ...


@runtime_checkable
class GuardedInput(ClipboardLoan, Protocol):
    """原生控件和剪贴板共用一次借用。发键前在平台的最后核验点回调公共流程。"""

    @property
    def cleanup_warning(self) -> str: ...

    def prepare(self) -> Window: ...
    def press(self, *keys: str, before: Callable[[], None]) -> None: ...
    def give_back(self) -> bool: ...
    def unconfirmed(self) -> UnconfirmedPaste: ...


@runtime_checkable
class GuardedDesktop(InputReader, Protocol):
    """显式选择受保护的输入操作。只实现读框能力的桌面仍走原来的流程。"""

    def guarded_input(
        self, repo: Path, address: Address, window: Window, user: UserInput, text: str,
    ) -> InputSession | GuardedInput:
        """新实现直接返回 InputSession。迁移期原来的 GuardedInput 由适配层转换。"""
        ...


WaitFor = Callable[[Window, str, Callable[[str], bool]], str]


class ReturnableClipboard(ClipboardLoan, Protocol):
    """一次借用只归还一次。"""

    def give_back(self) -> bool: ...


@runtime_checkable
class InputSession(Protocol):
    """一轮投递使用的输入操作。准备和按键由平台执行，重试、核验、归还和记账顺序由流程决定。"""

    checks: int
    interval: float
    linger_on_error: bool

    @property
    def cleanup_warning(self) -> str: ...

    def prepare(self, wait_for: WaitFor) -> Window:
        """返回实际收件窗口。需要按名搜索时用同一次借用和等待回调。"""
        ...

    def read_input(self, window: Window) -> str: ...
    def put(self, text: str) -> None: ...

    def press(self, *keys: str, before: Callable[[], None]) -> None:
        """粘贴前用 before 核对登记。回车前若还要操作菜单或控件，操作结束后也要再核对。

        粘贴键可能已经生效时抛 UnconfirmedPaste，不能再让开重贴。
        """
        ...

    def give_back(self) -> bool: ...

    def on_unconfirmed(self) -> None:
        """已粘贴但最终核验失败。需要平台专属提示时抛 UnconfirmedPaste，否则沿用公共提示。"""
        ...


def _check_focus(desktop: Desktop, user: UserInput, window: Window) -> None:
    user.check()
    if desktop.foreground() != window.hwnd:
        raise LostFocus(i18n.tr("paste.lost_focus"))


def press(desktop: Desktop, user: UserInput, window: Window, *names: str) -> None:
    """每次发送按键前先确认用户没有接手，前台仍是预期窗口。"""
    _check_focus(desktop, user, window)
    desktop.keys(*names)


LINGER = 3  # 粘贴可能已经发出，留几秒给异步读取剪贴板的输入框


def paste(
    desktop: Desktop, user: UserInput, clipboard: ClipboardLoan, window: Window, *, before: Callable[[], None] | None = None,
) -> None:
    """先完成可能等待的剪贴板读取，再核对目标、真人输入和前台，最后只比版本号。"""
    for _ in range(2):
        clipboard.check()  # 同文回写需要打开剪贴板，等待期间可能已经切窗
        if before is not None:
            before()  # 窗口没变也可能换了对话
        _check_focus(desktop, user, window)
        if not clipboard.changed:  # 只读序列号，不打开剪贴板
            break
    else:
        raise Interrupted  # 连续变化就退回空闲等待，不能在这里无限重查
    try:
        desktop.keys("primary", "v")
    except KeysRefused:
        raise
    except (ValueError, OSError) as error:
        desktop.pause(LINGER)
        raise PasteKeyError(i18n.tr("paste.setup_failed")) from error


def read_input(desktop: Desktop, user: UserInput, clipboard: ClipboardLoan, window: Window) -> str:
    """读当前输入框。Windows 和原有假桌面仍走全选复制；控件读取一旦选定，失败也不再按键。"""
    if isinstance(desktop, InputReader):
        _check_focus(desktop, user, window)
        return desktop.read_input(user, clipboard, window)

    from aichat_mcp.windows.input import read_input as read_by_copy

    return read_by_copy(desktop, user, clipboard, window)


def current() -> Desktop | None:
    """按当前平台延迟加载桌面实现；未支持桌面自动化的系统返回 ``None``（文档与 CLI 通道仍可用）。"""
    if sys.platform not in SYSTEMS:
        return None
    module, _, name = SYSTEMS[sys.platform].rpartition(".")
    return getattr(import_module(module), name)()
