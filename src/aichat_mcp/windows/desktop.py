"""Windows 桌面系统原语实现（基于标准库 ``ctypes``，零第三方依赖）：窗口、按键和桌面锁。

用户动没动、锁屏了没有在触发层 ``activity.py``，剪贴板在 ``clipboard.py``。
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from ctypes import wintypes as w
from functools import cache

from aichat_mcp import hosts, i18n
from aichat_mcp.system import Busy, KeysRefused, Seen, Window

assert sys.platform == "win32"  # 放在下面几行前面，按别的系统检查类型时才不会往里看

from aichat_mcp.windows import activity
from aichat_mcp.windows.activity import OURS, InputWatcher
from aichat_mcp.windows.clipboard import Clipboard

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# ---- Win32 函数签名（64 位下句柄不能按默认的 int 截断） ----
user32.GetForegroundWindow.restype = w.HWND
user32.IsIconic.argtypes = [w.HWND]
user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.BringWindowToTop.argtypes = [w.HWND]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.GetWindowThreadProcessId.restype = w.DWORD
user32.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]
user32.GetWindowTextLengthW.argtypes = [w.HWND]
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [w.HWND]
kernel32.GetCurrentThreadId.restype = w.DWORD
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
kernel32.CreateMutexW.restype = w.HANDLE
kernel32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
kernel32.WaitForSingleObject.restype = w.DWORD
kernel32.ReleaseMutex.argtypes = [w.HANDLE]
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
kernel32.OpenProcess.restype = w.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
kernel32.GetProcessTimes.argtypes = [w.HANDLE, *[ctypes.POINTER(w.FILETIME)] * 4]
kernel32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE

advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
advapi32.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD,
                                         ctypes.POINTER(w.DWORD)]

version = ctypes.WinDLL('version')
version.GetFileVersionInfoSizeW.argtypes = [w.LPCWSTR, ctypes.POINTER(w.DWORD)]
version.GetFileVersionInfoSizeW.restype = w.DWORD
version.GetFileVersionInfoW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p]
version.VerQueryValueW.argtypes = [ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.UINT)]

SW_RESTORE = 9
VK = {"shift": 0x10, "ctrl": 0x11, "alt": 0x12, "win": 0x5B, "right_win": 0x5C, "enter": 0x0D, "backspace": 0x08, "escape": 0x1B, "f1": 0x70, "left": 0x25, "right": 0x27}
VK["primary"] = VK["ctrl"]
EXTENDED = {VK["left"], VK["right"]}  # 不标明的话，可能被当成小键盘上的键
MUTEX_NAME = "Local\\AIChatDelivery"
WAIT_OBJECT_0, WAIT_ABANDONED = 0x00, 0x80
ASSOCF_IS_PROTOCOL, ASSOCSTR_FRIENDLYAPPNAME = 0x1000, 4
PROCESS_QUERY_LIMITED_INFORMATION, TOKEN_QUERY, TOKEN_ELEVATION = 0x1000, 0x0008, 20

TH32CS_SNAPPROCESS = 0x0002

ULONG_PTR = ctypes.c_size_t


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', w.DWORD), ('cntUsage', w.DWORD), ('th32ProcessID', w.DWORD), ('th32DefaultHeapID', ULONG_PTR),
                ('th32ModuleID', w.DWORD), ('cntThreads', w.DWORD), ('th32ParentProcessID', w.DWORD),
                ('pcPriClassBase', w.LONG), ('dwFlags', w.DWORD), ('szExeFile', w.WCHAR * 260)]


kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [('dx', w.LONG), ('dy', w.LONG), ('mouseData', w.DWORD),
                ('dwFlags', w.DWORD), ('time', w.DWORD), ('dwExtraInfo', ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', w.WORD), ('wScan', w.WORD), ('dwFlags', w.DWORD),
                ('time', w.DWORD), ('dwExtraInfo', ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [('uMsg', w.DWORD), ('wParamL', w.WORD), ('wParamH', w.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [('mi', MOUSEINPUT), ('ki', KEYBDINPUT), ('hi', HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [('type', w.DWORD), ('u', _INPUTUNION)]


user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = w.UINT

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x0001, 0x0001, 0x0002


class Win32Desktop(Clipboard):
    """``system.Desktop`` 协议的 Windows Win32 API 实现。"""

    # ---- 窗口 ----

    def windows(self, host: str) -> list[Window]:
        """只读枚举当前桌面可见的 ``host`` 顶层窗口，不改变窗口焦点。怎么认写在 ``hosts/<宿主>.json`` 的 ``windows.win32``。"""
        kind_wanted, in_title = hosts.setting(host, "windows.win32.class"), hosts.setting(host, "windows.win32.title")
        found: list[Window] = []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def visit(hwnd: int, _: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                kind = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, kind, 256)
                title = _title(hwnd)
                if kind.value == kind_wanted and title and in_title in title and hosts.runs(host, _program(hwnd)):
                    found.append(Window(hwnd, title))
            return True

        user32.EnumWindows(visit, 0)
        return found

    def inspect(self, host: str) -> list[Seen]:
        kind_wanted, in_title = hosts.setting(host, "windows.win32.class"), hosts.setting(host, "windows.win32.title")
        found: list[Seen] = []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def visit(hwnd: int, _: int) -> bool:
            if hosts.runs(host, path := _program(hwnd)):
                kind = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, kind, 256)
                title = _title(hwnd)
                shown = bool(user32.IsWindowVisible(hwnd))
                found.append(Seen(_version(path), kind.value, shown, bool(title), kind.value == kind_wanted, in_title in title))
            return True

        user32.EnumWindows(visit, 0)
        return found

    def opens(self, scheme: str) -> bool:
        size = w.DWORD(1024)
        name = ctypes.create_unicode_buffer(size.value)
        query = ctypes.WinDLL("shlwapi").AssocQueryStringW
        return query(ASSOCF_IS_PROTOCOL, ASSOCSTR_FRIENDLYAPPNAME, scheme, None, name, ctypes.byref(size)) == 0

    def open_link(self, url: str) -> None:
        try:
            os.startfile(url)
        except OSError as error:
            raise ValueError(i18n.tr("win32.no_link", url=url, reason=error)) from None

    def foreground(self) -> int:
        return user32.GetForegroundWindow() or 0

    def activate(self, hwnd: int) -> None:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        me = kernel32.GetCurrentThreadId()
        for _ in range(5):
            current = self.foreground()
            if current == hwnd:
                return
            other = user32.GetWindowThreadProcessId(current, None) if current else 0
            attached = bool(other) and other != me and bool(user32.AttachThreadInput(me, other, True))
            try:
                # 零位移的鼠标事件：让本进程成为最近一次输入的来源，系统才允许切前台
                _send([INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=MOUSEEVENTF_MOVE, dwExtraInfo=OURS)))])
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
            finally:
                if attached:
                    user32.AttachThreadInput(me, other, False)
            time.sleep(0.2)
        if self.foreground() != hwnd:
            raise ValueError(i18n.tr("win32.not_front"))

    def launched_by(self) -> list[str]:
        processes, pid = _processes(), os.getpid()
        names, seen, started = [], {pid}, _started(pid)
        while (pid := processes.get(pid, (0, ""))[0]) in processes and pid not in seen:
            born = _started(pid)
            if born and started and born > started:  # 上一级已经退出，编号被后来的程序用了
                break
            seen.add(pid)
            names.append(_path(pid) or processes[pid][1])
            started = born or started
        return names

    def check_privilege(self, hwnd: int) -> None:
        """校验当前进程与目标窗口的 UIPI 权限级别，防止低权限进程向管理员窗口发送按键被系统静默丢弃。"""
        if ctypes.WinDLL("shell32").IsUserAnAdmin():
            return
        pid = w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if _is_elevated(pid.value) is not False:
            raise ValueError(i18n.tr("win32.privilege"))

    def activity(self) -> object:
        return activity.activity()

    def reachable(self) -> bool:
        return activity._reachable()

    def locked(self) -> bool:
        return activity._locked()

    # ---- 按键 ----

    def keys(self, *names: str) -> None:
        codes = [VK.get(name) or ord(name.upper()) for name in names]
        _send([_key(code, 0) for code in codes] + [_key(code, KEYEVENTF_KEYUP) for code in reversed(codes)])

    def pause(self, seconds: float) -> None:
        time.sleep(seconds)

    @contextmanager
    def exclusive(self, timeout: float) -> Generator[InputWatcher]:
        """通过 Windows 命名互斥量串行化跨进程桌面投递，并在持有锁期间启动低级键鼠监听。"""
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            raise ValueError(i18n.tr("win32.mutex"))
        try:
            if kernel32.WaitForSingleObject(handle, int(timeout * 1000)) not in (WAIT_OBJECT_0, WAIT_ABANDONED):
                raise Busy(i18n.tr("win32.queue"))
            try:
                with InputWatcher() as watcher:
                    yield watcher
            finally:
                kernel32.ReleaseMutex(handle)
        finally:
            kernel32.CloseHandle(handle)

def _title(hwnd: int) -> str:
    size = user32.GetWindowTextLengthW(hwnd) + 1
    buffer = ctypes.create_unicode_buffer(size)
    user32.GetWindowTextW(hwnd, buffer, size)
    return buffer.value


def _program(hwnd: int) -> str:
    """窗口属于哪个程序，是完整路径；查不到是空的。"""
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return _path(pid.value)


def _path(pid: int) -> str:
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return ""
    try:
        path, size = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
        return path.value if kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(process)


@cache
def _version(path: str) -> str:
    """读取 Windows 可执行文件的 ``VS_FIXEDFILEINFO`` 四段版本号；读取失败返回空字符串。"""
    size = version.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size)
    if not size or not version.GetFileVersionInfoW(path, 0, size, data):
        return ""
    fixed, length = ctypes.c_void_p(), w.UINT()
    if not version.VerQueryValueW(data, "\\", ctypes.byref(fixed), ctypes.byref(length)):
        return ""
    high, low = ctypes.cast(fixed, ctypes.POINTER(w.DWORD))[2:4]  # VS_FIXEDFILEINFO 的 dwFileVersionMS 和 LS
    return ".".join(map(str, (high >> 16, high & 0xFFFF, low >> 16, low & 0xFFFF)))


def _processes() -> dict[int, tuple[int, str]]:
    """通过进程快照枚举当前进程表，返回 ``{pid: (ppid, 可执行文件名)}``。"""
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == w.HANDLE(-1).value:
        return {}
    try:
        entry, found = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W)), {}
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return found
    finally:
        kernel32.CloseHandle(snapshot)


def _started(pid: int) -> int | None:
    """读取进程创建时间戳（64 位 FILETIME），用于父进程链遍历时防御 PID 复用；无权限时返回 ``None``。"""
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return None
    try:
        created, *others = (w.FILETIME() for _ in range(4))
        ok = kernel32.GetProcessTimes(process, ctypes.byref(created), *map(ctypes.byref, others))
        return created.dwHighDateTime << 32 | created.dwLowDateTime if ok else None
    finally:
        kernel32.CloseHandle(process)


def _key(code: int, flags: int) -> INPUT:
    if code in EXTENDED:
        flags |= KEYEVENTF_EXTENDEDKEY
    return INPUT(type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(wVk=code, dwFlags=flags, dwExtraInfo=OURS)))


def _send(items: list[INPUT]) -> None:
    """单个鼠标事件，或一组按下、逆序松开的键盘事件。只补松键，不能重放按下。"""
    size = ctypes.sizeof(INPUT)
    count = len(items)
    sent = user32.SendInput(count, (INPUT * count)(*items), size)
    if sent == count:
        return
    if not sent:
        raise KeysRefused(i18n.tr("win32.keys_refused"))

    # 已送出的前缀里，按下阶段每个事件多按住一个键，松开阶段则少一个。
    # 数组末尾正好是它们对应的松键事件。清理失败也不改变原按键可能已生效的事实。
    held = min(sent, count - sent)
    while held:
        released = user32.SendInput(held, (INPUT * held)(*items[-held:]), size)
        if not released:
            break
        held -= released
    raise ValueError(i18n.tr("win32.keys_partial"))


def _is_elevated(pid: int) -> bool | None:
    """查询目标进程令牌是否具备管理员提权状态；无法访问进程令牌时返回 ``None``。"""
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return None
    try:
        token = w.HANDLE()
        if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
            return None
        try:
            elevated, size = w.DWORD(), w.DWORD()
            ok = advapi32.GetTokenInformation(
                token, TOKEN_ELEVATION, ctypes.byref(elevated), ctypes.sizeof(elevated), ctypes.byref(size)
            )
            return bool(elevated.value) if ok else None
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(process)
