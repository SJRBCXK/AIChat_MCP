"""桌面系统原语抽象层：定义窗口管理、键鼠监听与剪贴板操作的平台无关协议。

Windows 实现位于 ``win32.py``，Mac 实现位于 ``macos/``。单元测试通过内存替身实现本协议，以在不触碰真实桌面与剪贴板的前提下
覆盖全部安全护栏分支。
"""

import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from importlib import import_module
from math import isfinite
from typing import Any, Protocol


SYSTEMS = {"win32": "aichat_mcp.win32.Win32Desktop", "darwin": "aichat_mcp.macos.desktop.MacDesktop"}


class Interrupted(Exception):
    """投递途中检测到真人键鼠输入，用于中止本轮尝试并退让重试。"""


class Busy(ValueError):
    """用户持续操作或桌面互斥锁被占用；尚未改动目标窗口，可转入后台排队等待空闲。"""


class InUse(ValueError):
    """目标输入框当前存在未发送文本，已中止粘贴以保护用户草稿。"""


class Unkeepable(ValueError):
    """系统剪贴板包含无法无损备份或涉密的内容，已中止借用。"""


class UnconfirmedPaste(ValueError):
    """粘贴键已按下，无法再次确认收件会话。记作未回车且禁止重试。"""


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


@dataclass(frozen=True)
class ActivitySample:
    """系统只报告状态。活动记号只比较相等性，不包含输入内容。"""

    stamp: object
    idle_seconds: float | None  # 无可靠的历史空闲时间时，从开始观察算起
    held: bool = False
    reachable: bool = True
    locked: bool = False


class IdleWatcher:
    """拿到桌面锁以后共用的等候与打断规则。排队和重试仍由调用方负责。"""

    WATCH = 1.0  # 启动监听后至少观察一秒，避免只凭系统报告的历史时长立即切窗
    POLL = 0.2
    IDLE_JITTER = 0.001  # 允许系统空闲时长有一毫秒的取整误差

    def __init__(self, sample: Callable[[], ActivitySample], *, clock: Callable[[], float],
                 pause: Callable[[float], None], locked_message: str, busy_message: str):
        self._sample, self._clock, self._pause = sample, clock, pause
        self._locked_message, self._busy_message = locked_message, busy_message
        self._started = self._quiet_since = clock()
        self._previous: ActivitySample | None = None
        self._armed = False

    def _idle_dropped(self, before: float | None, age: float | None, now: float) -> bool:
        if age is None:
            return before is not None  # 一直没有历史时长时仍可按本地观察计时。
        if not isfinite(age) or age < 0:
            return True
        # 首次恢复可靠读数时，核对本轮已观察的时长。连续采样只比较回落，允许读数暂时不变。
        baseline = before if before is not None and isfinite(before) and before >= 0 else now - self._quiet_since
        return age + self.IDLE_JITTER < baseline

    def _observe(self) -> tuple[ActivitySample, float]:
        state = self._sample()
        now = self._clock()
        age = state.idle_seconds
        if self._previous is None:
            self._quiet_since = now - (age if age is not None and isfinite(age) and age >= 0 else 0)
        elif state.stamp != self._previous.stamp or self._idle_dropped(self._previous.idle_seconds, age, now):
            # 远程事件可能只改变记号，连发可能只重置空闲时长。放行后也要同时核对。
            self._quiet_since = now
            self._armed = False
        self._previous = state
        if state.held:  # 按住期间不能累计空闲，即使平台没有报告对应的计数变化。
            self._quiet_since = now
        if state.held or not state.reachable or state.locked:
            self._armed = False
        return state, now

    @property
    def interrupted(self) -> bool:
        self._observe()
        return not self._armed

    def check(self) -> None:
        state, _ = self._observe()
        if state.locked:
            raise ValueError(self._locked_message)
        if not self._armed:
            raise Interrupted

    def wait_idle(self, seconds: float, deadline: float) -> None:
        self._armed = False
        while True:
            state, now = self._observe()
            if state.locked:
                raise ValueError(self._locked_message)
            enough = now >= max(self._started + self.WATCH, self._quiet_since + seconds)
            # 有的事件（如键盘连发）不增加计数，仍须核对当前空闲时长。
            age = state.idle_seconds
            if (now <= deadline and enough and state.reachable and not state.held
                    and (age is None or isfinite(age) and age >= seconds)):
                self._armed = True
                return
            if now >= deadline:
                raise Busy(self._busy_message)
            self._pause(min(self.POLL, deadline - now))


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

    def restore_clipboard(self, saved: Any) -> None:
        """把备份放回去；放不进去时抛 ``ValueError``，可以拿同一份备份再试。"""
        ...

    def write_clipboard(self, text: str) -> int:
        """写入纯文本到剪贴板，返回写入后的剪贴板序列版本号。"""
        ...

    def clipboard_version(self) -> int:
        """返回系统剪贴板当前序列版本号，用于判断中途是否被用户或外部程序改写。"""
        ...

    def pause(self, seconds: float) -> None:
        """短暂等待界面响应或焦点落定。"""
        ...


def current() -> Desktop | None:
    """按当前平台延迟加载桌面实现；未支持桌面自动化的系统返回 ``None``（文档与 CLI 通道仍可用）。"""
    if sys.platform not in SYSTEMS:
        return None
    module, _, name = SYSTEMS[sys.platform].rpartition(".")
    return getattr(import_module(module), name)()
