"""macOS 窗口与辅助功能。所有借用的原生引用都在本线程的 sample 内使用。"""

import ctypes as ct
import os
import re
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from functools import cache
from typing import Any
from urllib.parse import urlsplit

from aichat_mcp import apps, hosts, i18n
from aichat_mcp.system import Seen, Window

P, B, I, U, S = ct.c_void_p, ct.c_bool, ct.c_int32, ct.c_ulong, ct.c_char_p


def framework(name: str) -> ct.CDLL:
    return ct.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")


@cache
def bind(lib: ct.CDLL, name: str, result: Any, *args: Any) -> Any:
    """按签名分别绑定，避免多个线程改写同一个 objc_msgSend 的参数和返回类型。"""
    return ct.CFUNCTYPE(result, *args)((name, lib))


cf, ax, kit = map(framework, ("CoreFoundation", "ApplicationServices", "AppKit"))
objc = ct.CDLL("/usr/lib/libobjc.A.dylib")
cls, _sel = bind(objc, "objc_getClass", P, S), bind(objc, "sel_registerName", P, S)
release = bind(cf, "CFRelease", None, P)
equal = bind(cf, "CFEqual", B, P, P)
typeid = bind(cf, "CFGetTypeID", U, P)
array, text, boolean, url = (bind(cf, "CF" + t + "GetTypeID", U)() for t in ("Array", "String", "Boolean", "URL"))
_get_bool = bind(cf, "CFBooleanGetValue", B, P)
urlstring = bind(cf, "CFURLGetString", P, P)
element = bind(ax, "AXUIElementGetTypeID", U)()
_copy = bind(ax, "AXUIElementCopyAttributeValue", I, P, P, ct.POINTER(P))
settable = bind(ax, "AXUIElementIsAttributeSettable", I, P, P, ct.POINTER(B))
change = bind(ax, "AXUIElementSetAttributeValue", I, P, P, P)
action = bind(ax, "AXUIElementPerformAction", I, P, P)
_get_pid = bind(ax, "AXUIElementGetPid", I, P, ct.POINTER(I))
_trusted = bind(ax, "AXIsProcessTrusted", B)
_application = bind(ax, "AXUIElementCreateApplication", P, I)
_cg = framework("CoreGraphics")
_window_info = bind(_cg, "CGWindowListCopyWindowInfo", P, ct.c_uint32, ct.c_uint32)
_owner_key = P.in_dll(_cg, "kCGWindowOwnerPID")
_true, _false = P.in_dll(cf, "kCFBooleanTrue"), P.in_dll(cf, "kCFBooleanFalse")
_proc = ct.CDLL("/usr/lib/libproc.dylib")
_pidinfo = bind(_proc, "proc_pidinfo", I, I, I, ct.c_uint64, P, I)
_pidpath = bind(_proc, "proc_pidpath", I, I, P, ct.c_uint32)


def msg(obj: Any, method: str, *args: Any, result: Any = P) -> Any:
    """按实际参数类型调用。指针及整数参数均须显式传入对应 ctypes 类型。"""
    func = bind(objc, "objc_msgSend", result, P, P, *map(type, args))
    return func(obj, _sel(method.encode()), *args)


def string(s: str) -> ct.c_void_p:
    data = s.encode()
    obj = msg(msg(cls(b"NSString"), "alloc"), "initWithBytes:length:encoding:", S(data), U(len(data)), U(4))
    return P(msg(obj, "autorelease"))


def decoded(s: Any) -> str:
    if not s:
        return ""
    size = msg(s, "lengthOfBytesUsingEncoding:", U(4), result=U)
    data = msg(s, "UTF8String")
    return ct.string_at(data, size).decode() if data else ""


def items(a: Any) -> list[Any]:
    return [msg(a, "objectAtIndex:", U(i)) for i in range(msg(a, "count", result=U))] if a else []


class Attributes:
    """跟踪本次采样中由 Create/Copy 获得的引用。"""

    def __init__(self, stack: ExitStack):
        self._stack = stack

    def own(self, ref: Any) -> Any:
        if ref:
            self._stack.callback(release, ref)
        return ref

    def __call__(self, obj: Any, name: str, kind: int) -> Any:
        ref = P()
        if obj and _copy(obj, string(name), ct.byref(ref)) == 0 and self.own(ref) and typeid(ref) == kind:
            return ref
        return None


@contextmanager
def sample() -> Iterator[Attributes]:
    with ExitStack() as stack:
        pool = msg(cls(b"NSAutoreleasePool"), "new")
        stack.callback(msg, pool, "drain", result=None)
        yield Attributes(stack)


def flag(attr: Attributes, item: Any, name: str) -> bool | None:
    value = attr(item, name, boolean)
    return _get_bool(value) if value else None


def pid(obj: Any) -> int:
    result = I()
    return result.value if obj and _get_pid(obj, ct.byref(result)) == 0 else 0


def _bundles(host: str) -> list[str]:
    return (hosts.setting(host, "windows.darwin.bundle") or []) if host in hosts.names() else []


def _workspace() -> Any:
    return msg(cls(b"NSWorkspace"), "sharedWorkspace")


def _bundle(app: Any) -> str:
    return decoded(msg(app, "bundleIdentifier"))


def _running(process: int) -> Any:
    if not 0 < process < 2**31:
        return None
    app = msg(cls(b"NSRunningApplication"), "runningApplicationWithProcessIdentifier:", I(process))
    bundle = _bundle(app)
    return app if any(bundle in _bundles(host) for host in hosts.names()) else None


def _applications(bundles: list[str]) -> Iterator[tuple[int, Any]]:
    for identifier in bundles:
        running = msg(cls(b"NSRunningApplication"), "runningApplicationsWithBundleIdentifier:", string(identifier))
        for app in items(running):
            yield msg(app, "processIdentifier", result=I), app


def _number(win: Any) -> int:
    # Electron 窗口不公开 AXWindowNumber。私有符号不可用时拒绝按标题或顺序猜测。
    if not hasattr(ax, "_AXUIElementGetWindow"):
        return 0
    query = bind(ax, "_AXUIElementGetWindow", I, P, ct.POINTER(ct.c_uint32))
    number = ct.c_uint32()
    return number.value if query(win, ct.byref(number)) == 0 else 0


def _owner(attr: Attributes, number: int) -> int:
    found = items(attr.own(_window_info(1 << 3, number)))  # kCGWindowListOptionIncludingWindow
    return msg(msg(found[0], "objectForKey:", _owner_key), "intValue", result=I) if len(found) == 1 else 0


def _handle(attr: Attributes, win: Any, process: int) -> int:
    """句柄由进程号和系统窗口号组合。AX 与窗口服务须同时确认归属。"""
    if process > 0 and pid(win) == process and (number := _number(win)) and _owner(attr, number) == process:
        return (process << 32) | number
    return 0


def _require_access() -> None:
    if not _trusted():
        raise ValueError(i18n.tr("mac.permission"))


def _windows(attr: Attributes, root: Any) -> list[Any]:
    wins = attr(root, "AXWindows", array)
    if not wins:
        raise ValueError(i18n.tr("mac.window"))
    return items(wins)


def window(attr: Attributes, hwnd: int) -> tuple[Any, Any]:
    """每次从原进程重新取得唯一的窗口，不缓存跨采样的指针。"""
    _require_access()
    process = hwnd >> 32
    if _running(process):
        root = attr.own(_application(process))
        found = [win for win in _windows(attr, root) if _handle(attr, win, process) == hwnd]
        if len(found) == 1 and decoded(attr(found[0], "AXSubrole", text)) == "AXStandardWindow":
            return root, found[0]
    raise ValueError(i18n.tr("mac.window"))


def _enumerate(host: str) -> Iterator[tuple[Seen, Window]]:
    bundles = _bundles(host)
    if not bundles:
        return
    _require_access()
    with sample() as attr:
        for process, app in _applications(bundles):
            if process <= 0:
                raise ValueError(i18n.tr("mac.window"))
            root = attr.own(_application(process))
            location = msg(app, "bundleURL")
            bundle = msg(cls(b"NSBundle"), "bundleWithURL:", P(location)) if location else None
            short = msg(bundle, "objectForInfoDictionaryKey:", string("CFBundleShortVersionString"))
            version = decoded(short) if short and typeid(short) == text else ""
            visible = not msg(app, "isHidden", result=B)
            for win in _windows(attr, root):
                kind = decoded(attr(win, "AXSubrole", text))
                title = decoded(attr(win, "AXTitle", text))
                standard = kind == "AXStandardWindow"
                shown = visible and flag(attr, win, "AXMinimized") is False
                hwnd = _handle(attr, win, process) if standard else 0
                if standard and not hwnd:  # 不让残缺列表被当作唯一匹配
                    raise ValueError(i18n.tr("mac.window"))
                yield Seen(version, kind, shown, bool(title), standard, bool(title)), Window(hwnd, title)


def _needs_accessibility(attr: Attributes, root: Any, win: Any) -> bool:
    """已有焦点、网页树或读屏服务时保留用户状态。只核对角色，绝不读取正文。"""
    if flag(attr, root, "AXManualAccessibility") or attr(root, "AXFocusedUIElement", element):
        return False
    pending = [win]
    for _ in range(64):
        if not pending:
            break
        node = pending.pop(0)
        if decoded(attr(node, "AXRole", text)) == "AXWebArea":
            return False
        pending.extend(items(attr(node, "AXChildren", array)))
    writable = B()
    if (pending or msg(_workspace(), "isVoiceOverEnabled", result=B)
            or flag(attr, root, "AXManualAccessibility") is not False
            or settable(root, string("AXManualAccessibility"), ct.byref(writable)) or not writable.value):
        raise ValueError(i18n.tr("mac.accessibility"))
    return True


def _set_accessibility(root: Any, enabled: bool) -> None:
    if change(root, string("AXManualAccessibility"), _true if enabled else _false):
        raise ValueError(i18n.tr("mac.accessibility"))


def _link_host(link: str) -> str | None:
    """仅接受已配置扩展的会话模板，拒绝附加参数、转义字符或额外路径。"""
    for app in apps.names():
        for place in apps.setting(app, "places", {}).values():
            host = place.get("host")
            template = place.get("open", "")
            prefix, marker, suffix = template.partition("{{conversation}}")
            if not marker or host not in hosts.names():
                continue
            target = urlsplit(template)
            extensions = hosts.setting(host, "windows.darwin.webview.extensions") or {}
            if target.scheme == host and target.netloc in extensions:
                if re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_-]+" + re.escape(suffix), link):
                    return host
    return None


def _handler(link: str) -> tuple[Any, str]:
    uri = msg(cls(b"NSURL"), "URLWithString:", string(link))
    target = msg(_workspace(), "URLForApplicationToOpenURL:", P(uri)) if uri else None
    return uri, _bundle(msg(cls(b"NSBundle"), "bundleWithURL:", P(target))) if target else ""


def _open(uri: Any) -> bool:
    return msg(_workspace(), "openURL:", P(uri), result=B)


def _parent(process: int) -> int:
    # <sys/proc_info.h> 的 PROC_PIDT_SHORTBSDINFO，64 字节，头两个字段为 PID 和 PPID。
    info = (ct.c_uint32 * 16)()
    size = ct.sizeof(info)
    return info[1] if _pidinfo(process, 13, 0, info, size) == size and info[0] == process else 0


def _program(process: int) -> str:
    path = ct.create_string_buffer(4096)  # PROC_PIDPATHINFO_MAXSIZE
    return os.fsdecode(path.value) if _pidpath(process, path, len(path)) > 0 else ""


class Windows:
    """按宿主应用包和系统窗口号定位顶层窗口。"""

    window = staticmethod(window)

    def _check_user(self) -> None:
        if watcher := getattr(self, "_watcher", None):
            watcher.check()

    def windows(self, host: str) -> list[Window]:
        # 可还原的最小化窗口也参与定位，避免把同项目的另一个窗口误判为唯一。
        return [win for _, win in _enumerate(host) if win.hwnd and win.title]

    def inspect(self, host: str) -> list[Seen]:
        return [seen for seen, _ in _enumerate(host)]

    def launched_by(self) -> list[str]:
        child = os.getpid()
        result, seen = [], {child}
        while (parent := _parent(child)) > 1 and parent not in seen:
            path = _program(parent)
            if not path or _parent(child) != parent:  # 父进程已退出，不能再认复用此编号的程序
                break
            result.append(path)
            seen.add(parent)
            child = parent
        return result

    def opens(self, scheme: str) -> bool:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*", scheme):
            return False
        with sample():
            _, handler = _handler(f"{scheme}://probe")
            allowed = _bundles(scheme)
            return handler in allowed if allowed else bool(handler)

    def open_link(self, url: str) -> None:
        with sample():
            if host := _link_host(url):
                uri, handler = _handler(url)
                if handler in _bundles(host) and handler == _bundle(_running(self.foreground() >> 32)):
                    self._check_user()
                    if _open(uri):
                        return
        raise ValueError(i18n.tr("mac.link"))

    def check_privilege(self, hwnd: int) -> None:
        with sample() as attr:
            self.window(attr, hwnd)

    def foreground(self) -> int:
        if not _trusted():
            return 0
        # 未启用网页辅助功能时，系统对象可能没有 AXFocusedApplication。
        # 问已配置的应用本身，恰好一个报告在前台时才认它的焦点窗口。
        bundles = [name for host in hosts.names() for name in _bundles(host)]
        with sample() as attr:
            front = []
            for process, _ in _applications(bundles):
                if process > 0:
                    root = attr.own(_application(process))
                    if flag(attr, root, "AXFrontmost") is True:
                        front.append(_handle(attr, attr(root, "AXFocusedWindow", element), process))
            return front[0] if len(front) == 1 else 0

    def activate(self, hwnd: int) -> None:
        with sample() as attr:
            root, win = self.window(attr, hwnd)
            if self.foreground() == hwnd:
                return
            if flag(attr, win, "AXMinimized"):
                self._check_user()
                if change(win, string("AXMinimized"), _false):
                    raise ValueError(i18n.tr("mac.window"))
            if flag(attr, root, "AXFrontmost") is not True:
                app = _running(pid(root))
                self._check_user()
                if not app or not msg(app, "activateWithOptions:", U(2), result=B):
                    raise ValueError(i18n.tr("mac.window"))
            self._check_user()
            if action(win, string("AXRaise")):
                raise ValueError(i18n.tr("mac.window"))
        for _ in range(15):
            if self.foreground() == hwnd:
                return
            time.sleep(0.1)
        raise ValueError(i18n.tr("mac.window"))

    @contextmanager
    def accessibility(self, hwnd: int) -> Iterator[None]:
        with sample() as attr:
            root, win = self.window(attr, hwnd)
            requested = _needs_accessibility(attr, root, win)
            self._check_user()
            if not requested:
                yield
                return
            _set_accessibility(root, True)
            try:
                for _ in range(15):  # 等 Electron 重建网页树，三秒内也要及时退让
                    time.sleep(0.2)
                    self._check_user()
                yield
            except BaseException as error:
                # 宿主退出时撤回可能失败，仍由原异常决定是否让开重试。
                try:
                    _set_accessibility(root, False)
                except Exception as cleanup:
                    error.add_note(str(cleanup))
                raise
            else:
                _set_accessibility(root, False)
