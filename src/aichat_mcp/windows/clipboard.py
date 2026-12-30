"""借用 Windows 剪贴板：备份到内存、写入通知、按原来的格式和顺序归还。还不了的内容不去动它。"""

from __future__ import annotations

import ctypes
import sys
import time
import weakref
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from ctypes import wintypes as w
from dataclasses import dataclass
from typing import Any

from aichat_mcp import i18n
from aichat_mcp.system import Emptied

assert sys.platform == "win32"

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# ---- Win32 函数签名（64 位下句柄不能按默认的 int 截断） ----
user32.OpenClipboard.argtypes = [w.HWND]
user32.GetClipboardData.argtypes = [w.UINT]
user32.GetClipboardData.restype = w.HANDLE
user32.SetClipboardData.argtypes = [w.UINT, w.HANDLE]
user32.SetClipboardData.restype = w.HANDLE
user32.IsClipboardFormatAvailable.argtypes = [w.UINT]
kernel32.GlobalAlloc.argtypes = [w.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = w.HGLOBAL
kernel32.GlobalLock.argtypes = [w.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [w.HGLOBAL]
kernel32.GlobalFree.argtypes = [w.HGLOBAL]
kernel32.GlobalSize.argtypes = [w.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalFlags.argtypes = [w.HGLOBAL]
kernel32.GlobalFlags.restype = w.UINT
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
HWND_MESSAGE = -3


class Clipboard:
    """``system.Desktop`` 里剪贴板的部分，由 ``Win32Desktop`` 继承。"""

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
                    try:
                        saved.append((kind, _Bitmap(handle)))
                    except ValueError:  # 句柄失效了；同一张图还有别的格式时，系统会用那份转出位图
                        continue
                elif kernel32.GlobalFlags(handle) == GMEM_INVALID_HANDLE:
                    incomplete = True
                else:
                    total += kernel32.GlobalSize(handle)
                    if total > LARGEST:
                        raise ValueError(i18n.tr("clipboard.too_large", size=LARGEST // 1024 // 1024))
                    data = _bytes_of(handle)
                    if data or kind not in PICTURES:  # 没读到的图片不留空的，免得还回去一张坏图
                        saved.append((kind, data))
            # 列出了图片格式，不等于给得出内容；一份都没拿到就不能借，否则图片会丢
            if PICTURES & set(kinds) and not PICTURES & {kind for kind, _ in saved}:
                raise ValueError(i18n.tr("win32.read_clipboard"))
            if incomplete and CF_UNICODETEXT not in kinds:  # 有文字的，还了文字和格式就够用
                raise ValueError(i18n.tr("clipboard.incomplete"))
            return saved, self.clipboard_version()  # 读的时候原来的程序可能才交出内容，版本会变，所以读完再记

    def restore_clipboard(self, saved: Any, version: int | None = None) -> None:
        _fill_clipboard(saved, version)

    def write_clipboard(self, text: str, version: int | None = None) -> int:
        """写入纯文本，并标明不要记进剪贴板历史、不要同步到云端。返回更新后的剪贴板序列号。"""
        marks = [(kind, bytes(4)) for name in (SECRET, HISTORY, CLOUD, OUR_NOTICE) for kind in _named(name)]
        return _fill_clipboard([(CF_UNICODETEXT, (text + "\0").encode("utf-16-le", "surrogatepass")), *marks], version)


@dataclass
class _Opened:
    version: int = 0  # 关上以后，我们写的那份的版本号


@contextmanager
def _open_clipboard() -> Generator[_Opened]:
    """创建临时隐藏消息窗口（``HWND_MESSAGE``）作为剪贴板所有者打开系统剪贴板。

    按 Win32 API 规范，调用 ``EmptyClipboard`` 后若 ``OpenClipboard`` 未绑定有效所有者窗口句柄，
    后续 ``SetClipboardData`` 可能失败；本上下文确保句柄生命周期内安全开关并销毁临时窗口。

    写入的版本号关上时还可能变，要关上再读；可别人也可能正好在这时换掉内容，所以还要看主人是不是我们。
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
        opened = _Opened()
        try:
            yield opened
        finally:
            inside = user32.GetClipboardSequenceNumber()
            user32.CloseClipboard()
            closed = user32.GetClipboardSequenceNumber()
            ours = user32.GetClipboardOwner() == owner and user32.GetClipboardSequenceNumber() == closed
            opened.version = closed if ours else inside  # 已经被换掉的，留着旧版本号，一比就知道变了
    finally:
        user32.DestroyWindow(owner)


class _Bitmap:
    """剪贴板 ``CF_BITMAP`` 的深拷贝句柄封装，借助 ``weakref.finalize`` 自动释放 GDI 对象。"""

    def __init__(self, handle: int) -> None:
        self._handle = _copy_bitmap(handle, LR_CREATEDIBSECTION)
        weakref.finalize(self, gdi32.DeleteObject, self._handle)

    def copy(self) -> int:
        """复制一份新 ``HBITMAP`` 句柄用于移交系统剪贴板，保留自身副本以支持归还重试。

        移交的必须是普通位图：DIB section 的画面在本进程的内存里，别的进程拿到的是失效的句柄。
        """
        return _copy_bitmap(self._handle, 0)


def _copy_bitmap(handle: int, flags: int) -> int:
    copied = user32.CopyImage(handle, IMAGE_BITMAP, 0, 0, flags)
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


def _fill_clipboard(items: Iterable[tuple[int, bytes | _Bitmap]], version: int | None = None) -> int:
    """清空剪贴板并按序写入各格式数据，返回写好后的版本号；给了 ``version`` 就在占住以后先核对，等的时候可能有了新内容。

    写入成功的句柄移交系统托管，失败路径自动释放剩余句柄防泄漏。
    """
    ours: list[tuple[int, int]] = []
    try:
        for kind, data in items:
            ours.append((kind, data.copy() if isinstance(data, _Bitmap) else _global_bytes(data)))
        with _open_clipboard() as opened:
            if version is not None and user32.GetClipboardSequenceNumber() != version:
                raise ValueError(i18n.tr("win32.write_clipboard"))
            if not user32.EmptyClipboard():  # 没清掉，原来的内容还在
                raise ValueError(i18n.tr("win32.write_clipboard"))
            while ours and user32.SetClipboardData(*ours[0]):
                ours.pop(0)
            if ours:
                user32.EmptyClipboard()  # 只写进一半的也清掉；清不掉也没关系，按剩下那一半的版本号照样能还
        if ours:
            raise Emptied(i18n.tr("win32.write_clipboard"), opened.version)
        return opened.version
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
