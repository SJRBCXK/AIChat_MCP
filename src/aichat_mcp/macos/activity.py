"""Mac 触发层：采样硬件及登录会话的活动，只报告，不判断；另提供跨进程互斥和定向发键。

停手多久才送、什么时候让开都在 ``idle.py``，Windows 对应的是 ``windows/activity.py``。
"""

from __future__ import annotations

import ctypes as ct
import math
import os
import stat
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

from aichat_mcp import i18n
from aichat_mcp.idle import IdleWatcher
from aichat_mcp.macos import ax
from aichat_mcp.system import ActivitySample, Busy, UserInput

_cg = ax.framework("CoreGraphics")
_session = ax.bind(_cg, "CGSessionCopyCurrentDictionary", ax.P)
_get = ax.bind(ax.cf, "CFDictionaryGetValue", ax.P, ax.P, ax.P)
_bool = ax.bind(ax.cf, "CFBooleanGetValue", ax.B, ax.P)
_counter = ax.bind(_cg, "CGEventSourceCounterForEventType", ct.c_uint32, ax.I, ct.c_uint32)
_elapsed = ax.bind(_cg, "CGEventSourceSecondsSinceLastEventType", ct.c_double, ax.I, ct.c_uint32)
_flags = ax.bind(_cg, "CGEventSourceFlagsState", ct.c_uint64, ax.I)
_button = ax.bind(_cg, "CGEventSourceButtonState", ax.B, ax.I, ct.c_uint32)
_preflight = ax.bind(_cg, "CGPreflightPostEventAccess", ax.B)
_event = ax.bind(_cg, "CGEventCreateKeyboardEvent", ax.P, ax.P, ct.c_uint16, ax.B)
_set_flags = ax.bind(_cg, "CGEventSetFlags", None, ax.P, ct.c_uint64)
_post = ax.bind(_cg, "CGEventPostToPid", None, ax.I, ax.P)

# ---- 触发条件 ----
_SOURCES = (1, 0)  # kCGEventSourceStateHIDSystemState 和 kCGEventSourceStateCombinedSessionState
_ANY = 0xffffffff  # kCGAnyInputEventType
_EVENTS = (1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 22, 23, 24, 25, 26, 27)  # 鼠标、键盘、滚动及绘图板
_TIMERS = (*_EVENTS, 14, 29)  # 分项时钟另查系统功能键及手势
_COMMAND = 1 << 20
_MODIFIERS = (1 << 17) | (1 << 18) | (1 << 19) | _COMMAND | (1 << 23)  # Shift、Control、Option、Command、Fn

# ---- 定向发键 ----
_SHORTCUTS = {("primary", "v"): (9, _COMMAND), ("escape",): (53, 0), ("right",): (124, 0), ("enter",): (0x24, 0)}


def _lock_directory() -> Path:
    # _CS_DARWIN_USER_TEMP_DIR 是系统为本用户选择的私有目录，不随各客户端的 TMPDIR 改变。
    path = os.confstr(65537) if sys.platform == "darwin" else None
    if not path or not os.path.isabs(path):
        raise ValueError(i18n.tr("mac.locked"))
    return Path(path)


def _open_lock() -> int:
    """不同仓库、不同客户端共用同一把锁。不删除锁文件，以免另一进程锁住不同的 inode。"""
    if sys.platform != "darwin":
        raise NotImplementedError
    directory = os.open(_lock_directory(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError(i18n.tr("mac.locked"))
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        return os.open("aichat-mcp-desktop.lock", flags, 0o600, dir_fd=directory)
    finally:
        os.close(directory)


class _Watcher(IdleWatcher):
    """同一线程持有桌面锁并发键。空闲及打断判定交给平台无关的等候器。"""

    def __init__(self, desktop: Activity) -> None:
        self.owner = threading.current_thread()
        self.posted: float | None = None
        self._observed_post: float | None = None
        super().__init__(desktop.sample_activity, clock=monotonic, pause=desktop.pause,
                         locked_message=i18n.tr("mac.locked"), busy_message=i18n.tr("paste.interrupted"))

    def wait_idle(self, seconds: float, deadline: float) -> None:
        self.posted = self._observed_post = None
        super().wait_idle(seconds, deadline)

    def matches_post(self, totals: list[tuple[float, float]]) -> bool:
        # 连续发键时总时钟可能仍停在前一次已确认的键。两路必须共同指向同一次发键。
        for sent in (self.posted, self._observed_post):
            if sent is not None and all(age >= 0 and abs(now - age - sent) <= .001 for age, now in totals):
                self._observed_post = sent
                return True
        return False


def _held() -> bool:
    return any(_flags(source) & _MODIFIERS or any(_button(source, i) for i in range(5)) for source in _SOURCES)


class Activity:
    _watcher: _Watcher | None = None

    if TYPE_CHECKING:
        def foreground(self) -> int: ...  # 由 ax.Windows 提供

    def activity(self) -> tuple[int, ...]:
        return tuple(_counter(source, kind) for source in _SOURCES for kind in _EVENTS)

    def queue_activity(self) -> ActivitySample:
        """一次采样共用同一份锁屏和按住状态。排队不抵扣排队前的空闲时间。"""
        locked, held = self.locked(), _held()
        return ActivitySample(self.activity(), None, held=held, reachable=not (locked or held), locked=locked)

    def sample_activity(self) -> ActivitySample:
        # 事件计数不含按键自动连发。两种来源均提供可靠时长时，取最近一次操作。
        totals = [(_elapsed(source, _ANY), monotonic()) for source in _SOURCES]
        ages = [age for age, _ in totals]
        # macOS 14 上发给单一进程的键会异步重置两路总时钟，不重置分项时钟。
        # 仅匹配本轮定向发键时改查各类事件，计数和按住状态仍照常检查。
        if self._watcher and self._watcher.matches_post(totals):
            ages = [_elapsed(source, kind) for source in _SOURCES for kind in _TIMERS]
        idle = min(ages) if all(math.isfinite(age) and age >= 0 for age in ages) else None
        return replace(self.queue_activity(), idle_seconds=idle)

    def locked(self) -> bool:
        """切换用户、未完成登录、窗口服务不可用，均终止本次投递。"""
        with ax.sample() as attr:
            session = attr.own(_session())
            if not session:
                return True
            for key in ("kCGSSessionOnConsoleKey", "kCGSessionLoginDoneKey"):
                flag = _get(session, ax.string(key))
                if not flag or ax.typeid(flag) != ax.boolean or not _bool(flag):
                    return True
            # macOS 14 在未锁屏时可省去此标志。出现未知类型时不放行。
            locked = _get(session, ax.string("CGSSessionScreenIsLocked"))
            return bool(locked and (ax.typeid(locked) != ax.boolean or _bool(locked)))

    def _require_session(self) -> None:
        if self.locked():
            raise ValueError(i18n.tr("mac.locked"))

    def reachable(self) -> bool:
        return not self.locked() and not _held()

    @contextmanager
    def exclusive(self, timeout: float) -> Iterator[UserInput]:
        if sys.platform != "darwin":
            raise NotImplementedError
        import fcntl

        deadline = monotonic() + timeout
        self._require_session()
        try:
            fd = _open_lock()
        except OSError as error:
            raise ValueError(i18n.tr("mac.locked")) from error
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError(i18n.tr("mac.locked"))
            while True:
                self._require_session()
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise Busy(i18n.tr("paste.interrupted")) from None
                    self.pause(min(remaining, 0.1))
                except OSError as error:
                    raise ValueError(i18n.tr("mac.locked")) from error
            self._watcher = _Watcher(self)
            try:
                yield self._watcher
            finally:
                self._watcher = None
        finally:
            os.close(fd)  # 关闭最后一个描述符即释放 flock

    def pause(self, seconds: float) -> None:
        time.sleep(seconds)

    def keys(self, *names: str) -> None:
        self.press(self.foreground(), *names)

    def press(self, hwnd: int, *names: str, before: Callable[[], None] | None = None) -> None:
        """只向目标进程发一对事件。回车和展开子菜单须传入末次核对，失败时回调抛出异常。"""
        user = self._watcher
        if names not in _SHORTCUTS or not user or user.owner is not threading.current_thread():
            raise ValueError(i18n.tr("mac.keys"))
        if names in {("enter",), ("right",)} and not callable(before):
            raise ValueError(i18n.tr("mac.keys"))
        user.check()
        if not hwnd or self.foreground() != hwnd:
            raise ValueError(i18n.tr("mac.window"))
        if not _preflight():
            raise ValueError(i18n.tr("mac.keys"))
        code, flags = _SHORTCUTS[names]
        with ax.sample() as attr:
            events = [attr.own(_event(None, code, down)) for down in (True, False)]
            if not all(events):
                raise ValueError(i18n.tr("mac.keys"))
            for event in events:
                _set_flags(event, flags)
            root, win = ax.window(attr, hwnd)
            pid = ax.pid(root)
            focused = attr(root, "AXFocusedWindow", ax.element)
            if pid <= 0 or not focused or not ax.equal(win, focused) or ax.flag(attr, root, "AXFrontmost") is not True:
                raise ValueError(i18n.tr("mac.window"))
            user.check()
            if before is not None:
                before()
            try:
                _post(pid, events[0])
            finally:
                _post(pid, events[1])  # 按下后即使被打断，也只向原进程松开一次。
                user.posted = monotonic()
