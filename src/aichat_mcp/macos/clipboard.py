"""借用一项可原样归还的文字或 BMP 图片，外部改动后不再写入。"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from aichat_mcp import i18n
from aichat_mcp.macos import ax

_UTF8 = "public.utf8-plain-text"
_WIDE = "public.utf16-external-plain-text"
_TEXT = {_UTF8: "utf-8", _WIDE: "utf-16", "public.utf16-plain-text": "utf-16-le", "NSStringPboardType": "utf-8"}
_RICH = {_UTF8, _WIDE, "public.rtf"}
_CHROMIUM = {_UTF8, "org.chromium.internal.source-rfh-token", "org.chromium.source-url"}
_PLAIN_TRIO = {_UTF8, "public.utf16-plain-text", "public.plain-text"}
_HTML_PAIR = {_UTF8, "public.html"}
_HTML = _PLAIN_TRIO | {"public.html"}
_LIMIT = 1024 * 1024  # 文字及其附带格式每种至多 1 MiB
_BMP = "com.microsoft.bmp"
_BMP_LIMIT = 64 * 1024 * 1024  # 足够容纳 5K 32 位截图，并为 AppKit 临时板和复核副本留出内存
type _Data = dict[str, bytes]


class _ExternalChange(ValueError):
    """借用期间有了新版本，保留新内容，无需归还。"""


def _menu_result(raw: bytes, template: str) -> bool:
    """只接受当前菜单的完整格式。即便格式正确，也不代表命中了登记会话。"""
    prefix, field, suffix = template.partition("{{conversation}}")
    if not field or len(raw) != len(prefix.encode()) + 36 + len(suffix.encode()):
        return False
    try:
        key = raw.decode().removeprefix(prefix).removesuffix(suffix)
        return str(UUID(key)) == key and raw == (prefix + key + suffix).encode()
    except ValueError:
        return False


def _board() -> int:
    pb = ax.msg(ax.cls(b"NSPasteboard"), "generalPasteboard")
    if not pb:
        raise ValueError(i18n.tr("mac.clipboard"))
    return pb


@contextmanager
def _private() -> Iterator[int]:
    pb = ax.msg(ax.cls(b"NSPasteboard"), "pasteboardWithUniqueName")
    if not pb:
        raise ValueError(i18n.tr("mac.clipboard"))
    try:
        yield pb
    finally:
        ax.msg(pb, "clearContents", result=ax.ct.c_long)
        ax.msg(pb, "releaseGlobally", result=None)


def _version(pb: int) -> int:
    return ax.msg(pb, "changeCount", result=ax.ct.c_long)


def _snapshot(pb: int, *, mode: Literal["backup", "text", "link"] = "backup") -> _Data | None:
    """先核对全部类型，再取原始字节。空板为 {}，未授权的内容为 None。"""
    listed = ax.msg(pb, "pasteboardItems")
    if not listed:
        raise ValueError(i18n.tr("mac.clipboard"))
    if ax.msg(listed, "count", result=ax.U) > 1:
        return None
    data = {}
    for item in ax.items(listed):
        types = ax.msg(item, "types")
        if not types or not 1 <= ax.msg(types, "count", result=ax.U) <= len(_TEXT):
            return None
        names = {ax.decoded(t): t for t in ax.items(types)}
        limit = _LIMIT
        if mode == "backup" and names.keys() == {_BMP}:
            limit = _BMP_LIMIT
        elif mode == "link" and names.keys() not in ({_UTF8}, _CHROMIUM):
            return None
        elif names.keys() in (_PLAIN_TRIO, _HTML_PAIR, _HTML):
            if mode != "backup":  # 只按原格式和字节归还，不解析 HTML，也不作为输入框文字或菜单复制结果。
                return None
        elif names.keys() not in (_RICH, _CHROMIUM) and not names.keys() <= _TEXT.keys():
            return None
        for name, ref in names.items():
            if mode == "link" and name != _UTF8:  # 核对复制结果时不读取 Chromium 的来源信息
                continue
            blob = ax.msg(item, "dataForType:", ax.P(ref))
            if not blob:
                raise ValueError(i18n.tr("mac.clipboard"))
            size = ax.msg(blob, "length", result=ax.U)
            if size > limit:
                return None
            start = ax.msg(blob, "bytes")
            if size and not start:
                raise ValueError(i18n.tr("mac.clipboard"))
            data[name] = ax.ct.string_at(start, size) if size else b""
    return data


def _stable(pb: int, *, mode: Literal["backup", "text"] = "backup") -> tuple[_Data | None, int]:
    before = _version(pb)
    data = _snapshot(pb, mode=mode)
    if _version(pb) != before:
        raise ValueError(i18n.tr("mac.clipboard_changed"))
    return data, before


def _build(data: _Data) -> int:
    """所有对象在清空之前备好，保留原来的类型、顺序及零长度数据。"""
    item = ax.msg(ax.msg(ax.cls(b"NSPasteboardItem"), "new"), "autorelease")
    for name, raw in data.items():
        blob = ax.msg(ax.cls(b"NSData"), "dataWithBytes:length:", ax.S(raw), ax.U(len(raw)))
        if not blob or not ax.msg(item, "setData:forType:", ax.P(blob), ax.string(name), result=ax.B):
            raise ValueError(i18n.tr("mac.clipboard_restore"))
    objects = ax.msg(ax.cls(b"NSArray"), "arrayWithObject:", ax.P(item))
    if not objects:
        raise ValueError(i18n.tr("mac.clipboard_restore"))
    return objects


@dataclass(repr=False)
class _Loan:
    original: _Data
    version: int
    current: _Data | None = None  # 尚未借用时不必回写
    copied: bool = False
    restore_only: bool = False

    def check(self, pb: int) -> None:
        expected = self.original if self.current is None else self.current
        mode = "link" if self.copied else "backup"
        data = _snapshot(pb, mode=mode) if _version(pb) == self.version else None
        if _version(pb) != self.version:
            raise _ExternalChange(i18n.tr("mac.clipboard_changed"))
        if data != expected:
            raise ValueError(i18n.tr("mac.clipboard_changed"))

    def replace(self, pb: int, data: _Data) -> None:
        items = _build(data) if data else None
        self.check(pb)
        # NSPasteboardContentsCurrentHostOnly，避免写入操作把原文再次同步到其他设备。
        stamp = ax.msg(pb, "prepareForNewContentsWithOptions:", ax.U(1), result=ax.ct.c_long)
        if stamp != self.version + 1 or _version(pb) != stamp:
            raise ValueError(i18n.tr("mac.clipboard_changed"))
        self.version, self.current = stamp, {}  # 写入失败时，仍可在这个空板版本上重试恢复
        self.copied = False
        if items and not ax.msg(pb, "writeObjects:", ax.P(items), result=ax.B):
            raise ValueError(i18n.tr("mac.clipboard_restore"))
        self.current = data
        self.check(pb)


class Clipboard:
    _loan: _Loan | None = None

    def clipboard_version(self) -> int:
        with ax.sample():
            return _version(_board())

    def read_clipboard(self) -> tuple[str | None, bool]:
        with ax.sample():
            data, _ = _stable(_board(), mode="text")
            if not data:
                return None, data is None
            for name, encoding in _TEXT.items():
                if name in data:
                    try:
                        return data[name].decode(encoding), False
                    except UnicodeError:
                        break
            return None, True

    def save_clipboard(self) -> tuple[_Loan, int]:
        with ax.sample():
            pb = _board()
            data, before = _stable(pb)
            if data is None:
                raise ValueError(i18n.tr("mac.clipboard"))
            loan = _Loan(data, before)
            with _private() as test:
                _Loan({}, _version(test)).replace(test, data)
            loan.check(pb)
            self._loan = loan
            return loan, before

    def confirm_copy(
        self, before: int, expected: str | tuple[str, ...], *, template: str = "", check: Callable[[], None] | None = None,
    ) -> bool:
        """只认领一次菜单复制。错会话只许归还，用户打断、额外复制或未知格式都不认领。"""
        loan = self._loan
        if loan is None or loan.restore_only or before != loan.version:
            return False
        with ax.sample():
            pb = _board()
            if _version(pb) != before + 1:
                return False
            data = _snapshot(pb, mode="link")
            choices = (expected,) if isinstance(expected, str) else expected
            if not data or _UTF8 not in data:
                return False
            matches = data[_UTF8] in (s.encode() for s in choices if s)
            if not matches and (not check or not _menu_result(data[_UTF8], template)):
                return False
            if check:
                check()
            if _version(pb) != before + 1:
                return False
            loan.current, loan.version, loan.copied = data, before + 1, True
            loan.restore_only = not matches
            return matches

    def write_clipboard(self, text: str, version: int | None = None) -> int:  # 版本由 _Loan 自己核对
        loan = self._loan
        raw = text.encode()
        if loan is None or loan.restore_only or len(raw) > _LIMIT:
            raise ValueError(i18n.tr("mac.clipboard"))
        with ax.sample():
            loan.replace(_board(), {_UTF8: raw})
            return loan.version

    def restore_clipboard(self, saved: _Loan, version: int | None = None) -> None:  # 版本由 _Loan 自己核对
        if saved is not self._loan or self._loan is None:
            raise ValueError(i18n.tr("mac.clipboard_changed"))
        with ax.sample():
            pb = _board()
            if saved.current is None:
                saved.check(pb)
            else:
                saved.replace(pb, saved.original)
            self._loan = None
