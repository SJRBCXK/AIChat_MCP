"""Windows 桌面系统原语实现（基于标准库 ``ctypes``，零第三方依赖）。

安全边界：低级键鼠钩子（``WH_KEYBOARD_LL`` / ``WH_MOUSE_LL``）仅在单次桌面预填的数秒内挂载，
仅用于检测是否存在真人输入活动以便立即避让，绝不读取、存储或上传任何按键键值或鼠标坐标，
退出上下文时即刻卸载。
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
import weakref
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from ctypes import wintypes as w
from functools import cache
from typing import Any

from aichat_mcp import hosts, i18n
from aichat_mcp.system import Busy, Interrupted, Seen, Window

assert sys.platform == "win32"

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# ---- Win32 函数签名（64 位下句柄不能按默认的 int 截断） ----
user32.GetForegroundWindow.restype = w.HWND
user32.IsWindow.argtypes = [w.HWND]
user32.OpenInputDesktop.argtypes = [w.DWORD, w.BOOL, w.DWORD]
user32.OpenInputDesktop.restype = w.HANDLE
user32.CloseDesktop.argtypes = [w.HANDLE]
user32.GetUserObjectInformationW.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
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
user32.OpenClipboard.argtypes = [w.HWND]
user32.GetClipboardData.argtypes = [w.UINT]
user32.GetClipboardData.restype = w.HANDLE
user32.SetClipboardData.argtypes = [w.UINT, w.HANDLE]
user32.SetClipboardData.restype = w.HANDLE
user32.IsClipboardFormatAvailable.argtypes = [w.UINT]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
kernel32.GlobalAlloc.argtypes = [w.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = w.HGLOBAL
kernel32.GlobalLock.argtypes = [w.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [w.HGLOBAL]
kernel32.GlobalFree.argtypes = [w.HGLOBAL]
kernel32.GetTickCount.restype = w.DWORD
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

user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
user32.CreateWindowExW.restype = w.HWND
user32.DestroyWindow.argtypes = [w.HWND]
user32.GetClipboardSequenceNumber.restype = w.DWORD
user32.EnumClipboardFormats.argtypes = [w.UINT]
user32.EnumClipboardFormats.restype = w.UINT
user32.RegisterClipboardFormatW.argtypes = [w.LPCWSTR]
user32.RegisterClipboardFormatW.restype = w.UINT
user32.GetClipboardOwner.restype = w.HWND
user32.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.c_void_p]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.CopyImage.argtypes = [w.HANDLE, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
user32.CopyImage.restype = w.HANDLE
kernel32.GlobalSize.argtypes = [w.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalFlags.argtypes = [w.HGLOBAL]
kernel32.GlobalFlags.restype = w.UINT
version = ctypes.WinDLL('version')
version.GetFileVersionInfoSizeW.argtypes = [w.LPCWSTR, ctypes.POINTER(w.DWORD)]
version.GetFileVersionInfoSizeW.restype = w.DWORD
version.GetFileVersionInfoW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p]
version.VerQueryValueW.argtypes = [ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.UINT)]
gdi32 = ctypes.WinDLL('gdi32')
gdi32.DeleteObject.argtypes = [w.HANDLE]

CF_UNICODETEXT = 13
CF_BITMAP, CF_DIB, CF_HDROP, CF_DIBV5 = 2, 8, 15, 17  # 图片和文件；复制文件时只有路径，没有内容
PICTURES = {CF_BITMAP, CF_DIB, CF_DIBV5}
# 系统定义的格式里，只有这些是一整块内存，能按字节复制；别的是句柄，或者里面藏着句柄
PLAIN = {1, 6, 7, CF_DIB, CF_UNICODETEXT, CF_HDROP, 16, CF_DIBV5}
CF_PALETTE, FIRST_NAMED = 9, 0xC000  # 从 FIRST_NAMED 起是各软件按名字登记的格式
# 下面都是格式名。这些是系统记账用的，归还时会重新生成
BOOKKEEPING = ("DataObject", "Ole Private Data")
NO_PATH = ("FileGroupDescriptorW", "FileGroupDescriptor", "FileContents")  # 内容要等粘贴时才向原来的程序要
DROP_EFFECT, MOVE = "Preferred DropEffect", 2
EMBEDDED = ("Embed Source", "Link Source", "Object Descriptor", "Link Source Descriptor")
CELLS = ("Biff12", "XML Spreadsheet")
SECRET, HISTORY, CLOUD = "ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"
OUR_NOTICE = "AIChat Notice"
LARGEST = 200 * 1024 * 1024  # 最多备份多少字节
OWNER_WAIT = 500  # 等剪贴板的主人回应多久（毫秒）
IMAGE_BITMAP, LR_CREATEDIBSECTION = 0, 0x2000
WM_NULL, SMTO_ABORTIFHUNG, ERROR_TIMEOUT = 0, 0x0002, 1460
GMEM_MOVEABLE, GMEM_ZEROINIT, GMEM_INVALID_HANDLE = 0x0002, 0x0040, 0x8000
SW_RESTORE = 9
HWND_MESSAGE = -3
VK = {"shift": 0x10, "ctrl": 0x11, "alt": 0x12, "win": 0x5B, "right_win": 0x5C, "enter": 0x0D, "f1": 0x70, "left": 0x25, "right": 0x27}
VK["primary"] = VK["ctrl"]
EXTENDED = {VK["left"], VK["right"]}  # 不标明的话，可能被当成小键盘上的键
MODIFIERS = ("shift", "ctrl", "alt", "win", "right_win")
MUTEX_NAME = "Local\\AIChatDelivery"
OURS = 0x41494348  # 自己发出的键鼠事件都带这个记号；远程软件发的也算「模拟」，靠它才分得清
DESKTOP_READOBJECTS, UOI_NAME = 1, 2
LOCKED, AWAY = 1, {2, 3, 4}  # 锁屏或屏保；全屏、全屏游戏、演示模式。商店版软件在前台时是 7，那种能送
WATCH = 1.0  # 挂上钩子后至少看多久（秒）才算用户停手，有的远程软件不计入系统的空闲时间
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


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [('cbSize', w.UINT), ('dwTime', w.DWORD)]


LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
WH_KEYBOARD_LL, WH_MOUSE_LL, WM_QUIT = 13, 14, 0x0012
# 注入标记：本脚本 SendInput 发出的事件带这些位，真人输入不带。
LLKHF_INJECTED, LLKHF_LOWER_IL_INJECTED = 0x10, 0x02
LLMHF_INJECTED, LLMHF_LOWER_IL_INJECTED = 0x01, 0x02


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [('vkCode', w.DWORD), ('scanCode', w.DWORD), ('flags', w.DWORD),
                ('time', w.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [('pt', w.POINT), ('mouseData', w.DWORD), ('flags', w.DWORD),
                ('time', w.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD]
user32.SetWindowsHookExW.restype = w.HHOOK
user32.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [w.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
user32.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.GetModuleHandleW.restype = w.HMODULE


class Win32Desktop:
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
        point = w.POINT()  # 有的远程软件不计入系统的空闲时间，但光标会动
        user32.GetCursorPos(ctypes.byref(point))
        return _last_input(), point.x, point.y

    def reachable(self) -> bool:
        return _reachable()

    def locked(self) -> bool:
        return _locked()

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

    # ---- 剪贴板 ----

    def clipboard_version(self) -> int:
        return user32.GetClipboardSequenceNumber()

    def read_clipboard(self) -> tuple[str | None, bool]:
        with _open_clipboard():
            # 图片、文件可能和文字同时存在，只还原文字会把它们弄丢
            if any(user32.IsClipboardFormatAvailable(kind) for kind in (CF_BITMAP, CF_DIB, CF_HDROP, CF_DIBV5)):
                return None, True
            if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                return None, user32.CountClipboardFormats() > 0
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            pointer = kernel32.GlobalLock(handle) if handle else None
            if not pointer:
                raise ValueError(i18n.tr("win32.read_clipboard"))
            try:
                return ctypes.wstring_at(pointer), False
            finally:
                kernel32.GlobalUnlock(handle)

    def save_clipboard(self) -> tuple[Any, int]:
        """按原来的顺序复制一份到本进程的内存，不写硬盘；还不了的先看格式名就停下，不去读内容。"""
        _check_owner()
        with _open_clipboard():
            kinds = _formats()
            if _named(OUR_NOTICE) & set(kinds):  # 上次没能放回去，剩下的是我们自己的通知
                return [], self.clipboard_version()
            _refuse_fragile(set(kinds))
            skip = _named(*BOOKKEEPING, *NO_PATH) | {CF_PALETTE}
            saved: list[tuple[int, bytes | _Bitmap]] = []
            total, incomplete = 0, False
            for kind in kinds:
                if kind in skip:
                    continue
                if kind < FIRST_NAMED and kind not in PLAIN | {CF_BITMAP}:
                    incomplete = True
                    continue
                handle = user32.GetClipboardData(kind)
                if not handle:
                    continue  # 原来的程序给不出来，别人也一样读不到
                if kind == CF_BITMAP:
                    saved.append((kind, _Bitmap(handle)))
                elif kernel32.GlobalFlags(handle) == GMEM_INVALID_HANDLE:
                    incomplete = True
                else:
                    total += kernel32.GlobalSize(handle)
                    if total > LARGEST:
                        raise ValueError(i18n.tr("clipboard.too_large", size=LARGEST // 1024 // 1024))
                    saved.append((kind, _bytes_of(handle)))
            if incomplete and CF_UNICODETEXT not in kinds:  # 有文字的，还了文字和格式就够用
                raise ValueError(i18n.tr("clipboard.incomplete"))
            return saved, self.clipboard_version()  # 读的时候原来的程序可能才交出内容，版本会变，所以读完再记

    def restore_clipboard(self, saved: Any) -> None:
        _fill_clipboard(saved)

    def write_clipboard(self, text: str) -> int:
        """写入纯文本，并标明不要记进剪贴板历史、不要同步到云端。返回更新后的剪贴板序列号。"""
        marks = [(kind, bytes(4)) for name in (SECRET, HISTORY, CLOUD, OUR_NOTICE) for kind in _named(name)]
        _fill_clipboard([(CF_UNICODETEXT, (text + "\0").encode("utf-16-le", "surrogatepass")), *marks])
        return self.clipboard_version()


class InputWatcher:
    """基于后台消息循环线程的低级键鼠旁观监听器，用于区分真人输入与本程序注入事件。

    只过滤带 ``OURS`` 记号的模拟事件，那是本程序 ``SendInput`` 产生的；远程控制软件的键鼠也是模拟的，算真人；
    检测到真人输入时仅更新打断状态与时间戳，不读取具体键值或坐标，亦不拦截系统事件流。
    """

    def __init__(self) -> None:
        self._last_real = time.monotonic() - _idle_seconds()
        self.interrupted = False
        self._thread_id = 0
        self._since = 0.0  # 从什么时候开始看的
        self._ready = threading.Event()
        self._ok = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> InputWatcher:
        self._thread.start()
        if not self._ready.wait(3) or not self._ok:
            raise ValueError(i18n.tr("win32.no_hook"))
        self._since = time.monotonic()
        return self

    def __exit__(self, *_: object) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(2)

    def wait_idle(self, seconds: float, deadline: float) -> None:
        while time.monotonic() - max(self._last_real, self._since + WATCH - seconds) < seconds or _modifiers_held() or not _reachable():
            if _locked():
                raise ValueError(i18n.tr("win32.locked"))
            if time.monotonic() > deadline:
                raise Busy(i18n.tr("win32.user_active"))
            time.sleep(0.2)
        self.interrupted = False

    def check(self) -> None:
        if self.interrupted:
            raise Interrupted

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def watch(struct: type[ctypes.Structure], injected: int):
            def callback(code: int, wparam: int, lparam: int) -> int:
                if code >= 0:
                    event = ctypes.cast(lparam, ctypes.POINTER(struct)).contents
                    if not (event.flags & injected and event.dwExtraInfo == OURS):
                        self._last_real = time.monotonic()
                        self.interrupted = True
                return user32.CallNextHookEx(None, code, wparam, lparam)

            return HOOKPROC(callback)

        # 留住引用，免得回调被回收
        on_key = watch(KBDLLHOOKSTRUCT, LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED)
        on_mouse = watch(MSLLHOOKSTRUCT, LLMHF_INJECTED | LLMHF_LOWER_IL_INJECTED)
        module = kernel32.GetModuleHandleW(None)
        hooks = [
            user32.SetWindowsHookExW(WH_KEYBOARD_LL, on_key, module, 0),
            user32.SetWindowsHookExW(WH_MOUSE_LL, on_mouse, module, 0),
        ]
        self._ok = all(hooks)
        self._ready.set()
        try:
            message = w.MSG()
            while self._ok and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass  # 低级钩子靠本线程的消息循环驱动
        finally:
            for hook in filter(None, hooks):
                user32.UnhookWindowsHookEx(hook)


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
    if user32.SendInput(len(items), (INPUT * len(items))(*items), ctypes.sizeof(INPUT)) != len(items):
        raise ValueError(i18n.tr("win32.keys_refused"))


def _last_input() -> int:
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    return info.dwTime


def _idle_seconds() -> float:
    return ((kernel32.GetTickCount() - _last_input()) & 0xFFFFFFFF) / 1000


def _reachable() -> bool:
    """检测当前交互桌面是否可安全切窗与按键（排除锁屏、屏保、UAC 安全桌面、全屏演示与全屏游戏）。"""
    desk = user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    if not desk:
        return False
    name = ctypes.create_unicode_buffer(64)
    user32.GetUserObjectInformationW(desk, UOI_NAME, name, ctypes.sizeof(name), None)
    user32.CloseDesktop(desk)
    return name.value == "Default" and _user_state() not in {LOCKED, *AWAY}


def _locked() -> bool:
    return _user_state() == LOCKED


def _user_state() -> int:
    """查询 Windows ``SHQueryUserNotificationState`` 桌面通知状态；调用失败返回 0。"""
    state = ctypes.c_int()
    failed = ctypes.WinDLL("shell32").SHQueryUserNotificationState(ctypes.byref(state))
    return 0 if failed else state.value


def _modifiers_held() -> bool:
    return any(user32.GetAsyncKeyState(VK[name]) & 0x8000 for name in MODIFIERS)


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


@contextmanager
def _open_clipboard() -> Generator[None]:
    """创建临时隐藏消息窗口（``HWND_MESSAGE``）作为剪贴板所有者打开系统剪贴板。

    按 Win32 API 规范，调用 ``EmptyClipboard`` 后若 ``OpenClipboard`` 未绑定有效所有者窗口句柄，
    后续 ``SetClipboardData`` 可能失败；本上下文确保句柄生命周期内安全开关并销毁临时窗口。
    """
    owner = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
    if not owner:
        raise ValueError(i18n.tr("win32.open_clipboard"))
    try:
        for _ in range(20):
            if user32.OpenClipboard(owner):
                break
            time.sleep(0.05)
        else:
            raise ValueError(i18n.tr("win32.clipboard_busy"))
        try:
            yield
        finally:
            user32.CloseClipboard()
    finally:
        user32.DestroyWindow(owner)


class _Bitmap:
    """剪贴板 ``CF_BITMAP`` 的深拷贝句柄封装，借助 ``weakref.finalize`` 自动释放 GDI 对象。"""

    def __init__(self, handle: int) -> None:
        self._handle = _copy_bitmap(handle)
        weakref.finalize(self, gdi32.DeleteObject, self._handle)

    def copy(self) -> int:
        """复制一份新 ``HBITMAP`` 句柄用于移交系统剪贴板，保留自身副本以支持归还重试。"""
        return _copy_bitmap(self._handle)


def _copy_bitmap(handle: int) -> int:
    copied = user32.CopyImage(handle, IMAGE_BITMAP, 0, 0, LR_CREATEDIBSECTION)
    if not copied:
        raise ValueError(i18n.tr("win32.read_clipboard"))
    return copied


def _formats() -> list[int]:
    """按放入顺序枚举当前已打开剪贴板中的所有格式编号（不触发延迟渲染数据读取）。"""
    kinds, kind = [], 0
    while kind := user32.EnumClipboardFormats(kind):
        kinds.append(kind)
    return kinds


def _named(*names: str) -> set[int]:
    return {user32.RegisterClipboardFormatW(name) for name in names}


def _bytes_of(handle: int) -> bytes:
    size = kernel32.GlobalSize(handle)
    pointer = kernel32.GlobalLock(handle) if size else None
    if not pointer:
        return b""
    try:
        return ctypes.string_at(pointer, size)
    finally:
        kernel32.GlobalUnlock(handle)


def _refuse_fragile(kinds: set[int]) -> None:
    """拦截无法无损还原或涉密的剪贴板内容（无路径虚拟文件、剪切文件、电子表格／嵌入对象、密码／禁历史标记）。"""

    def number(name: str, default: int) -> int:
        [kind] = _named(name)
        handle = user32.GetClipboardData(kind) if kind in kinds else None
        return int.from_bytes(_bytes_of(handle)[:4], "little") if handle else default

    if CF_HDROP not in kinds and kinds & _named(*NO_PATH):
        raise ValueError(i18n.tr("clipboard.no_path"))
    if number(DROP_EFFECT, 0) & MOVE:
        raise ValueError(i18n.tr("clipboard.cut"))
    embedded = kinds & _named(*EMBEDDED) and (kinds & PICTURES or CF_UNICODETEXT not in kinds)  # Word 的文字也带嵌入标志，那种能还
    if embedded or kinds & _named(*CELLS):
        raise ValueError(i18n.tr("clipboard.embedded"))
    if kinds & _named(SECRET) or number(HISTORY, 1) == 0:  # Excel 也会加这个标记，所以最后才看，免得说错原因
        raise ValueError(i18n.tr("clipboard.secret"))


def _check_owner() -> None:
    """向当前剪贴板所有者发送 ``WM_NULL`` 超时探活，避免在延迟渲染源无响应时读取阻塞。"""
    owner = user32.GetClipboardOwner()
    ctypes.set_last_error(0)
    if owner and not user32.SendMessageTimeoutW(owner, WM_NULL, 0, 0, SMTO_ABORTIFHUNG, OWNER_WAIT, None):
        if ctypes.get_last_error() in (0, ERROR_TIMEOUT):  # 别的错误是没权限问，不等于卡住
            raise ValueError(i18n.tr("clipboard.owner_stuck"))


def _fill_clipboard(items: Iterable[tuple[int, bytes | _Bitmap]]) -> None:
    """清空剪贴板并按序写入各格式数据；写入成功的句柄移交系统托管，失败路径自动释放剩余句柄防泄漏。"""
    ours: list[tuple[int, int]] = []
    try:
        for kind, data in items:
            ours.append((kind, data.copy() if isinstance(data, _Bitmap) else _global_bytes(data)))
        with _open_clipboard():
            user32.EmptyClipboard()
            while ours:
                if not user32.SetClipboardData(*ours[0]):
                    raise ValueError(i18n.tr("win32.write_clipboard"))
                ours.pop(0)
    finally:
        for kind, handle in ours:
            (gdi32.DeleteObject if kind == CF_BITMAP else kernel32.GlobalFree)(handle)


def _global_bytes(data: bytes) -> int:
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, max(1, len(data)))
    pointer = kernel32.GlobalLock(handle) if handle else None
    if not pointer:
        if handle:
            kernel32.GlobalFree(handle)
        raise ValueError(i18n.tr("win32.write_clipboard"))
    ctypes.memmove(pointer, data, len(data))
    kernel32.GlobalUnlock(handle)
    return handle
