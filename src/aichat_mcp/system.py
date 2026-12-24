"""窗口、按键、剪贴板这些系统操作的约定。真实实现在 ``win32.py``，测试里换成假桌面。"""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol


class Interrupted(Exception):
    """用户动了键盘或鼠标。"""


@dataclass(frozen=True)
class Window:
    hwnd: int
    title: str


class UserInput(Protocol):
    """盯着真人的键鼠输入。"""

    @property
    def interrupted(self) -> bool: ...
    def wait_idle(self, seconds: float, deadline: float) -> None: ...
    def check(self) -> None:
        """用户动过就抛 ``Interrupted``。"""
        ...


class Desktop(Protocol):
    def windows(self) -> list[Window]: ...
    def check_privilege(self, hwnd: int) -> None: ...
    def exclusive(self, timeout: float) -> AbstractContextManager[UserInput]:
        """同一时刻只让一次投递动桌面。"""
        ...
    def activate(self, hwnd: int) -> None: ...
    def foreground(self) -> int: ...
    def keys(self, *names: str) -> None: ...
    def read_clipboard(self) -> tuple[str | None, bool]:
        """返回（文字，是不是图片或文件）。"""
        ...
    def write_clipboard(self, text: str | None) -> int:
        """写入后返回剪贴板的版本号。"""
        ...
    def clipboard_version(self) -> int: ...
    def pause(self, seconds: float) -> None: ...
