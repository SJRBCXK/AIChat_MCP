"""Windows 触发层：报告用户什么时候动过、有没有键按着、能不能切窗口、锁屏了没有。

只报告，不判断：停手多久才送、什么时候让开都在 ``idle.py``，Mac 对应的是 ``macos/activity.py``。
安全边界：低级键鼠钩子（``WH_KEYBOARD_LL`` / ``WH_MOUSE_LL``）仅在单次桌面预填的数秒内挂载，
仅用于检测是否存在真人输入活动以便立即避让，绝不读取、存储或上传任何按键键值或鼠标坐标，
退出上下文时即刻卸载。
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes as w

from aichat_mcp import i18n
from aichat_mcp.idle import IdleWatcher
from aichat_mcp.system import ActivitySample

assert sys.platform == "win32"

# ---- 触发条件 ----
OURS = 0x41494348  # 自己发出的键鼠事件都带这个记号；远程软件发的也算「模拟」，靠它才分得清
MODIFIERS = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # Shift、Ctrl、Alt、左右 Win，按着就不算停手
DESKTOP = "Default"  # 平常的桌面；弹着管理员确认（UAC）时是另一个
LOCKED, AWAY = 1, {2, 3, 4}  # 锁屏或屏保；全屏、全屏游戏、演示模式。商店版软件在前台时是 7，那种能送

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# ---- Win32 函数签名（64 位下句柄不能按默认的 int 截断） ----
user32.OpenInputDesktop.argtypes = [w.DWORD, w.BOOL, w.DWORD]
user32.OpenInputDesktop.restype = w.HANDLE
user32.CloseDesktop.argtypes = [w.HANDLE]
user32.GetUserObjectInformationW.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
kernel32.GetTickCount.restype = w.DWORD
kernel32.GetCurrentThreadId.restype = w.DWORD
DESKTOP_READOBJECTS, UOI_NAME = 1, 2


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


class InputWatcher(IdleWatcher):
    """基于后台消息循环线程的低级键鼠旁观监听器，用于区分真人输入与本程序注入事件。只管报告，等停手和让开的规则在 ``idle.py``。

    只过滤带 ``OURS`` 记号的模拟事件，那是本程序 ``SendInput`` 产生的；远程控制软件的键鼠也是模拟的，算真人；
    检测到真人输入时仅更新时间戳，不读取具体键值或坐标，亦不拦截系统事件流。
    """

    def __init__(self) -> None:
        self._last_real = time.monotonic() - _idle_seconds()
        super().__init__(self._look, clock=time.monotonic, pause=time.sleep,
                         locked_message=i18n.tr("win32.locked"), busy_message=i18n.tr("win32.user_active"))
        self._thread_id = 0
        self._ready = threading.Event()
        self._ok = self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> InputWatcher:
        self._thread.start()
        if not self._ready.wait(3) or not self._ok:
            self.__exit__()  # 晚一点才挂上的话，也马上卸掉
            raise ValueError(i18n.tr("win32.no_hook"))
        self._started = time.monotonic()  # 钩子挂好才算开始看
        return self

    def __exit__(self, *_: object) -> None:
        self._closed = True
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(2)

    def _look(self) -> ActivitySample:
        """空闲时长从钩子看到的真人操作算起：系统的空闲时间会被我们自己按的键清零。"""
        held, reachable, locked = _modifiers_held(), _reachable(), _locked()
        last = self._last_real  # 放在最后读，查上面几样时用户动了也算
        idle = time.monotonic() - last
        return ActivitySample(last, idle, held=held, reachable=reachable, locked=locked)

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def watch(struct: type[ctypes.Structure], injected: int):
            def callback(code: int, wparam: int, lparam: int) -> int:
                if code >= 0:
                    event = ctypes.cast(lparam, ctypes.POINTER(struct)).contents
                    if not (event.flags & injected and event.dwExtraInfo == OURS):
                        self._last_real = time.monotonic()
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
            while self._ok and not self._closed and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass  # 低级钩子靠本线程的消息循环驱动
        finally:
            for hook in filter(None, hooks):
                user32.UnhookWindowsHookEx(hook)


def activity() -> object:
    """排队时看用户动没动：不挂监听，看系统记的最后一次操作和光标在哪。"""
    point = w.POINT()  # 有的远程软件不计入系统的空闲时间，但光标会动
    user32.GetCursorPos(ctypes.byref(point))
    return _last_input(), point.x, point.y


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
    return name.value == DESKTOP and _user_state() not in {LOCKED, *AWAY}


def _locked() -> bool:
    return _user_state() == LOCKED


def _user_state() -> int:
    """查询 Windows ``SHQueryUserNotificationState`` 桌面通知状态；调用失败返回 0。"""
    state = ctypes.c_int()
    failed = ctypes.WinDLL("shell32").SHQueryUserNotificationState(ctypes.byref(state))
    return 0 if failed else state.value


def _modifiers_held() -> bool:
    return any(user32.GetAsyncKeyState(code) & 0x8000 for code in MODIFIERS)
