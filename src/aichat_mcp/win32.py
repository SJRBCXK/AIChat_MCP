"""Windows 桌面系统原语实现（基于标准库 ``ctypes``，零第三方依赖）。

安全边界：低级键鼠钩子（``WH_KEYBOARD_LL`` / ``WH_MOUSE_LL``）仅在单次桌面预填的数秒内挂载，
仅用于检测是否存在真人输入活动以便立即避让，绝不读取、存储或上传任何按键键值或鼠标坐标，
退出上下文时即刻卸载。
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from ctypes import wintypes as w

from aichat_mcp import i18n
from aichat_mcp.system import Interrupted, Window

assert sys.platform == "win32"

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# ---- Win32 函数签名（64 位下句柄不能按默认的 int 截断） ----
user32.GetForegroundWindow.restype = w.HWND
user32.IsWindow.argtypes = [w.HWND]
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

advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
advapi32.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD,
                                         ctypes.POINTER(w.DWORD)]

user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
user32.CreateWindowExW.restype = w.HWND
user32.DestroyWindow.argtypes = [w.HWND]
user32.GetClipboardSequenceNumber.restype = w.DWORD

CF_UNICODETEXT = 13
CF_BITMAP, CF_DIB, CF_HDROP, CF_DIBV5 = 2, 8, 15, 17  # 图片和文件
GMEM_MOVEABLE = 0x0002
SW_RESTORE = 9
HWND_MESSAGE = -3
VK = {"shift": 0x10, "ctrl": 0x11, "alt": 0x12, "win": 0x5B, "right_win": 0x5C, "enter": 0x0D, "f1": 0x70, "right": 0x27}
EXTENDED = {VK["right"]}  # 不标明的话，可能被当成小键盘上的键
MODIFIERS = ("shift", "ctrl", "alt", "win", "right_win")
MUTEX_NAME = "Local\\AIChatDelivery"
WAIT_OBJECT_0, WAIT_ABANDONED = 0x00, 0x80
PROCESS_QUERY_LIMITED_INFORMATION, TOKEN_QUERY, TOKEN_ELEVATION = 0x1000, 0x0008, 20

ULONG_PTR = ctypes.c_size_t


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

    def windows(self) -> list[Window]:
        """只读枚举当前桌面可见的 VS Code 顶层窗口，不改变窗口焦点。"""
        found: list[Window] = []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def visit(hwnd: int, _: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                kind = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, kind, 256)
                title = _title(hwnd)
                if kind.value == "Chrome_WidgetWin_1" and "Visual Studio Code" in title:
                    found.append(Window(hwnd, title))
            return True

        user32.EnumWindows(visit, 0)
        return found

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
                _send([INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(dwFlags=MOUSEEVENTF_MOVE)))])
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
            finally:
                if attached:
                    user32.AttachThreadInput(me, other, False)
            time.sleep(0.2)
        if self.foreground() != hwnd:
            raise ValueError(i18n.tr("win32.not_front"))

    def check_privilege(self, hwnd: int) -> None:
        """校验当前进程与目标窗口的 UIPI 权限级别，防止低权限进程向管理员窗口发送按键被系统静默丢弃。"""
        if ctypes.WinDLL("shell32").IsUserAnAdmin():
            return
        pid = w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if _is_elevated(pid.value) is not False:
            raise ValueError(i18n.tr("win32.privilege"))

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
                raise ValueError(i18n.tr("win32.queue"))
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

    def write_clipboard(self, text: str | None) -> int:
        """写入 Unicode 纯文本至系统剪贴板（``None`` 表示清空），返回更新后的剪贴板序列号。"""
        handle = None if text is None else _global_text(text)
        try:
            with _open_clipboard():
                user32.EmptyClipboard()
                if handle is not None:
                    if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                        raise ValueError(i18n.tr("win32.write_clipboard"))
                    handle = None  # 写成功后内存归系统管
        finally:
            if handle is not None:
                kernel32.GlobalFree(handle)
        return self.clipboard_version()


class InputWatcher:
    """基于后台消息循环线程的低级键鼠旁观监听器，用于区分真人输入与本程序注入事件。

    通过 ``LLKHF_INJECTED`` / ``LLMHF_INJECTED`` 标志过滤本程序 ``SendInput`` 产生的事件；
    检测到真人输入时仅更新打断状态与时间戳，不读取具体键值或坐标，亦不拦截系统事件流。
    """

    def __init__(self) -> None:
        self._last_real = time.monotonic() - _idle_seconds()
        self.interrupted = False
        self._thread_id = 0
        self._ready = threading.Event()
        self._ok = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> InputWatcher:
        self._thread.start()
        if not self._ready.wait(3) or not self._ok:
            raise ValueError(i18n.tr("win32.no_hook"))
        return self

    def __exit__(self, *_: object) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(2)

    def wait_idle(self, seconds: float, deadline: float) -> None:
        while time.monotonic() - self._last_real < seconds or _modifiers_held():
            if time.monotonic() > deadline:
                raise ValueError(i18n.tr("win32.user_active"))
            time.sleep(0.2)
        self.interrupted = False

    def check(self) -> None:
        if self.interrupted:
            raise Interrupted

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def watch(struct: type[ctypes.Structure], injected: int):
            def callback(code: int, wparam: int, lparam: int) -> int:
                if code >= 0 and not ctypes.cast(lparam, ctypes.POINTER(struct)).contents.flags & injected:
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


def _key(code: int, flags: int) -> INPUT:
    if code in EXTENDED:
        flags |= KEYEVENTF_EXTENDEDKEY
    return INPUT(type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(wVk=code, dwFlags=flags)))


def _send(items: list[INPUT]) -> None:
    if user32.SendInput(len(items), (INPUT * len(items))(*items), ctypes.sizeof(INPUT)) != len(items):
        raise ValueError(i18n.tr("win32.keys_refused"))


def _idle_seconds() -> float:
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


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


def _global_text(text: str) -> int:
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
    pointer = kernel32.GlobalLock(handle) if handle else None
    if not pointer:
        if handle:
            kernel32.GlobalFree(handle)
        raise ValueError(i18n.tr("win32.write_clipboard"))
    ctypes.memmove(pointer, data, size)
    kernel32.GlobalUnlock(handle)
    return handle
