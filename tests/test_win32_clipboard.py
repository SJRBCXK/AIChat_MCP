"""真的读写 Windows 剪贴板：备份、换成通知、归还。

全程在单独的窗口站里做，它有自己的剪贴板，碰不到用户的。子进程先确认自己进了隔离区，才导入会用剪贴板的代码。
"""

import ctypes
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

if sys.platform != "win32":
    pytest.skip("只有 Windows 有这个剪贴板", allow_module_level=True)

NO_STATION = 77
DIB = struct.pack("<IiiHHIIiiII", 40, 3, 2, 1, 32, 0, 24, 0, 0, 0, 0) + bytes(range(24))
FILES = struct.pack("<IiiII", 20, 0, 0, 0, 1) + "C:\\a.txt\0D:\\很大的文件.iso\0\0".encode("utf-16-le")
COPY, CUT, COPY_OR_LINK = (struct.pack("<I", effect) for effect in (1, 2, 5))


def text(words: str) -> bytes:
    return (words + "\0").encode("utf-16-le")


GIVEN_BACK = {
    "空的": [],
    "文字": [(13, text("用户复制的\r\n第二行"))],
    "带格式的文字": [("HTML Format", b"<b>x</b>"), ("Rich Text Format", b"{\\rtf1 x}"), (13, text("x")), ("某个软件自己的格式", b"\0\1\2")],
    "图片": [("PNG", b"\x89PNG"), (8, DIB)],
    "复制的文件": [(15, FILES), ("Preferred DropEffect", COPY_OR_LINK), ("Shell IDList Array", b"\1\0")],
    "只有自己格式的内容": [("画图软件的对象", b"abc")],
    "Word 的文字": [("Embed Source", b"doc"), ("Object Descriptor", b"d"), ("HTML Format", b"<p>x"), (13, text("x"))],
    "记账用的格式不算内容": [("DataObject", b"\0" * 8), ("Ole Private Data", b"\0" * 8)],
}
LEFT_ALONE = {
    "剪切的文件": ([(15, FILES), ("Preferred DropEffect", CUT)], "剪切"),
    "没有路径的文件": ([("FileGroupDescriptorW", b"\1"), ("FileContents", b"x")], "没有路径"),
    "Excel 单元格": ([("Biff12", b"x"), (13, text("1")), (8, DIB)], "Excel"),
    "Excel 自己也标了不要记录": ([("Biff12", b"x"), (13, text("1")), ("ExcludeClipboardContentFromMonitorProcessing", b"\0")], "Excel"),
    "只带文字的 Excel 单元格": ([("XML Spreadsheet", b"x"), (13, text("1"))], "Excel"),
    "嵌入的对象带图片": ([("Embed Source", b"x"), (8, DIB)], "Excel"),
    "嵌入的对象没有文字": ([("Link Source", b"x")], "Excel"),
    "密码": ([(13, text("hunter2")), ("ExcludeClipboardContentFromMonitorProcessing", b"\0")], "密码"),
    "不让进历史的": ([(13, text("hunter2")), ("CanIncludeInClipboardHistory", struct.pack("<I", 0))], "密码"),
    "太大": ([(13, text("长" * 600))], "太大"),
    "程序私有的句柄": ([(0x0200, b"x"), (8, DIB)], "还原不了"),
}


def test_the_real_clipboard_is_given_back() -> None:
    result = subprocess.run([sys.executable, "-X", "utf8", __file__], capture_output=True, encoding="utf-8", timeout=60)
    if result.returncode == NO_STATION:
        pytest.skip("这里建不了单独的窗口站")
    assert result.returncode == 0, result.stdout + result.stderr


def isolate() -> None:
    """进到自己的窗口站。进不去就退出，绝不在用户的剪贴板上试。"""
    assert sys.platform == "win32"
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowStationW.restype = user32.CreateDesktopW.restype = user32.GetProcessWindowStation.restype = w.HANDLE
    user32.CreateWindowStationW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID]
    user32.CreateDesktopW.argtypes = [w.LPCWSTR, w.LPVOID, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID]
    user32.SetProcessWindowStation.argtypes = user32.SetThreadDesktop.argtypes = [w.HANDLE]
    user32.GetUserObjectInformationW.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPVOID]
    name = f"AIChatTest{time.time_ns()}"
    station = user32.CreateWindowStationW(name, 0, 0x37F, None)
    if not station or not user32.SetProcessWindowStation(station):
        sys.exit(NO_STATION)
    desktop = user32.CreateDesktopW("test", None, None, 0, 0x1FF, None)
    if not desktop or not user32.SetThreadDesktop(desktop):
        sys.exit(NO_STATION)
    here = ctypes.create_unicode_buffer(256)
    user32.GetUserObjectInformationW(user32.GetProcessWindowStation(), 2, here, 512, None)
    if here.value != name:
        sys.exit(NO_STATION)
    isolate.desktop = desktop  # type: ignore[attr-defined]
    isolate.name = name  # type: ignore[attr-defined]


def another_process(name: str) -> None:
    """换一个 aichat 进程来备份：进到同一个窗口站，说出备份到的格式和画面。"""
    assert sys.platform == "win32"
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.OpenWindowStationW.restype = user32.OpenDesktopW.restype = w.HANDLE
    user32.OpenWindowStationW.argtypes = [w.LPCWSTR, w.BOOL, w.DWORD]
    user32.OpenDesktopW.argtypes = [w.LPCWSTR, w.DWORD, w.BOOL, w.DWORD]
    user32.SetProcessWindowStation.argtypes = user32.SetThreadDesktop.argtypes = [w.HANDLE]
    station = user32.OpenWindowStationW(name, False, 0x37F)
    if not station or not user32.SetProcessWindowStation(station) or not user32.SetThreadDesktop(user32.OpenDesktopW("test", 0, False, 0x1FF)):
        sys.exit("进不去同一个窗口站")
    from aichat_mcp.windows.desktop import Win32Desktop

    try:
        saved, _ = Win32Desktop().save_clipboard()
    except ValueError as error:
        print("停下", error)
        return
    gdi32, bits = ctypes.WinDLL("gdi32"), ctypes.create_string_buffer(4096)
    for kind, data in saved:
        size = gdi32.GetBitmapBits(ctypes.c_void_p(data.copy()), 4096, bits) if kind == 2 else 0
        print(kind, bits.raw[:size].hex())


def check() -> None:
    assert sys.platform == "win32"
    isolate()
    from aichat_mcp.chatbox import _BorrowedClipboard
    from aichat_mcp.system import Emptied
    from aichat_mcp.windows import clipboard as win32
    from aichat_mcp.windows.desktop import Win32Desktop

    user32, gdi32, desktop = win32.user32, ctypes.WinDLL("gdi32"), Win32Desktop()
    gdi32.CreateBitmap.restype = ctypes.c_void_p
    number = lambda kind: kind if isinstance(kind, int) else user32.RegisterClipboardFormatW(kind)  # noqa: E731

    def put(items: list) -> None:
        with win32._open_clipboard():
            user32.EmptyClipboard()
            for kind, data in items:
                assert user32.SetClipboardData(number(kind), win32._global_bytes(data)), kind

    def pixels_of(bitmap: int) -> bytes:
        bits = ctypes.create_string_buffer(4096)
        size = gdi32.GetBitmapBits(ctypes.c_void_p(bitmap), 4096, bits)
        return bits.raw[:size]

    def look() -> list[tuple[int, bytes]]:
        """现在有哪些格式、什么顺序、什么内容。"""
        with win32._open_clipboard():
            return [(kind, (pixels_of if kind == 2 else win32._bytes_of)(user32.GetClipboardData(kind))) for kind in win32._formats()]

    ignored = {number("DataObject"), number("Ole Private Data")}
    for name, items in GIVEN_BACK.items():
        put(items)
        before = [item for item in look() if item[0] not in ignored]
        saved, version = desktop.save_clipboard()
        assert version == desktop.clipboard_version(), name
        assert desktop.write_clipboard("通知") == desktop.clipboard_version() and desktop.read_clipboard() == ("通知", False), name
        # 通知带着「不要记进历史」的标记
        assert (number("CanIncludeInClipboardHistory"), bytes(4)) in look(), name
        desktop.restore_clipboard(saved)
        after = look()
        assert after == before, (name, before, after)

    # 只有位图句柄的截图：别的格式是系统转出来的，顺序和画面都不能变
    pixels = bytes(range(0, 240, 10)) + bytes(range(24))
    with win32._open_clipboard():
        user32.EmptyClipboard()
        assert user32.SetClipboardData(2, gdi32.CreateBitmap(4, 3, 1, 32, pixels))
    before = look()
    saved, _ = desktop.save_clipboard()
    desktop.write_clipboard("通知")
    desktop.restore_clipboard(saved)
    desktop.restore_clipboard(saved)  # 第一次没放好可以再放一次
    assert before[0] == (2, pixels) and look() == before, (before, look())

    def seen_by_another() -> list[str]:
        command = [sys.executable, "-X", "utf8", __file__, isolate.name]  # type: ignore[attr-defined]
        result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout.splitlines()

    # 每家软件各开一个 aichat：这个还回去的图片，下一个也要读得到
    assert f"2 {pixels.hex()}" in seen_by_another()
    # 位图句柄已经失效，同一张图还有别的格式：用那份，不能说读不了
    with win32._open_clipboard():
        user32.EmptyClipboard()
        assert user32.SetClipboardData(2, win32._copy_bitmap(gdi32.CreateBitmap(4, 3, 1, 32, pixels), win32.LR_CREATEDIBSECTION))
        assert user32.SetClipboardData(8, win32._global_bytes(DIB))
    assert [line.split()[0] for line in seen_by_another()][:1] == ["8"]
    # 只剩失效的位图：系统仍会列出别的图片格式，但给不出内容，不能当成备份好了
    with win32._open_clipboard():
        user32.EmptyClipboard()
        assert user32.SetClipboardData(2, win32._copy_bitmap(gdi32.CreateBitmap(4, 3, 1, 32, pixels), win32.LR_CREATEDIBSECTION))
    assert seen_by_another() == ["停下 读剪贴板失败，没有送"]
    # 图片拿到了句柄却读不出内容，也一样
    put([(8, DIB)])
    before, version = look(), desktop.clipboard_version()
    with mock.patch.object(win32, "_bytes_of", return_value=b""), mock.patch.object(win32, "_copy_bitmap", side_effect=ValueError):
        try:
            desktop.save_clipboard()
        except ValueError as error:
            assert "读剪贴板失败" in str(error), str(error)
        else:
            raise AssertionError("图片没读到内容，没有停下")
    assert look() == before and desktop.clipboard_version() == version

    win32.LARGEST = 1000
    for name, (items, reason) in LEFT_ALONE.items():
        put(items)
        before, version = look(), desktop.clipboard_version()
        try:
            desktop.save_clipboard()
        except ValueError as error:
            assert reason in str(error), (name, str(error))
        else:
            raise AssertionError(f"{name}：没有停下")
        assert look() == before and desktop.clipboard_version() == version, name

    # 清空以后没写进去：交代空板的版本，原来的内容还能还；占住以后发现有了新内容，不覆盖
    put([(13, text("用户的")), ("HTML Format", b"<b>x</b>")])
    before = look()
    saved, _ = desktop.save_clipboard()
    for broken in (lambda: desktop.write_clipboard("通知"), lambda: desktop.restore_clipboard(saved)):
        done = iter([True, False])  # 第一种格式写进去了，第二种没有
        with mock.patch.object(win32, "user32", mock.Mock(wraps=user32)) as failing:
            failing.SetClipboardData.side_effect = lambda *args, done=done: next(done) and user32.SetClipboardData(*args)
            try:
                broken()
            except Emptied as error:
                assert look() == [] and error.version == desktop.clipboard_version()
            else:
                raise AssertionError("没写进去，没有说")
        version = desktop.clipboard_version()
        desktop.restore_clipboard(saved, version)
        assert look() == before
        put([(13, text("用户新复制的"))])
        for covers in (lambda: desktop.restore_clipboard(saved, version), lambda: desktop.write_clipboard("通知", version)):
            try:
                covers()
            except ValueError:
                assert desktop.read_clipboard() == ("用户新复制的", False)
            else:
                raise AssertionError("盖掉了新内容")

    # 清空失败也要说：一开始就清不掉的，原来的内容没动；写到一半清不掉的，按剩下那一半的版本照样能还
    put([(13, text("用户的"))])
    before, version = look(), desktop.clipboard_version()
    for items in ([], saved):  # 备份是空的时候没有东西要写，更不能当成还好了
        with mock.patch.object(win32, "user32", mock.Mock(wraps=user32)) as failing:
            failing.EmptyClipboard.side_effect = lambda: 0
            try:
                desktop.restore_clipboard(items, version)
            except Emptied:
                raise AssertionError("没清掉，却说清空了") from None
            except ValueError:
                assert look() == before and desktop.clipboard_version() == version
            else:
                raise AssertionError("没清掉，没有说")
    done, cleared = iter([True, False]), iter([True, False])
    with mock.patch.object(win32, "user32", mock.Mock(wraps=user32)) as failing:
        failing.SetClipboardData.side_effect = lambda *args: next(done) and user32.SetClipboardData(*args)
        failing.EmptyClipboard.side_effect = lambda: next(cleared) and user32.EmptyClipboard()
        try:
            desktop.write_clipboard("通知")
        except Emptied as error:
            left = error.version
        else:
            raise AssertionError("没写进去，没有说")
    assert look() != [] and left == desktop.clipboard_version()
    desktop.restore_clipboard(saved, left)
    assert [kind for kind, _ in look()][:1] == [13] and desktop.read_clipboard() == ("用户的", False)

    # 刚写完、一关上剪贴板，用户就复制了新的：不能当成是我们写的，归还时留着新的。写到一半又清不掉的也一样
    for fails in (False, True):
        put([(13, text("用户的"))])
        clip = _BorrowedClipboard(desktop)
        done, cleared, copies = iter([True, not fails] + [True] * 9), iter([True, False]), iter([True])

        def close() -> int:
            closed = user32.CloseClipboard()
            if next(copies, False):
                put([(13, text("用户刚复制的"))])
            return closed

        with mock.patch.object(win32, "user32", mock.Mock(wraps=user32)) as slow:
            slow.CloseClipboard.side_effect = close
            slow.SetClipboardData.side_effect = lambda *args: next(done) and user32.SetClipboardData(*args)
            slow.EmptyClipboard.side_effect = lambda: next(cleared, True) and user32.EmptyClipboard()
            try:
                clip.put("通知")
            except Emptied:
                assert fails
            else:
                assert not fails
        assert clip.give_back() and desktop.read_clipboard() == ("用户刚复制的", False), fails

    # 上次没能放回去，剪贴板里剩的是我们自己的通知：不当成密码，也不用还
    desktop.write_clipboard("上次的通知")
    saved, _ = desktop.save_clipboard()
    desktop.restore_clipboard(saved)
    assert look() == []

    # 答应给内容的程序卡住了：很快停下，不跟着等
    ready, over = threading.Event(), threading.Event()

    def stuck_program() -> None:
        user32.SetThreadDesktop(isolate.desktop)  # type: ignore[attr-defined]
        window = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, win32.HWND_MESSAGE, None, None, None)
        assert user32.OpenClipboard(window)
        user32.EmptyClipboard()
        user32.SetClipboardData(13, None)
        user32.CloseClipboard()
        ready.set()
        over.wait(10)

    program = threading.Thread(target=stuck_program, daemon=True)
    program.start()
    assert ready.wait(5)
    started = time.monotonic()
    try:
        desktop.save_clipboard()
    except ValueError as error:
        assert "没有响应" in str(error)
    else:
        raise AssertionError("卡住的程序没有认出来")
    assert time.monotonic() - started < 2
    over.set()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    if len(sys.argv) > 1:
        another_process(sys.argv[1])
        sys.exit()
    check()
