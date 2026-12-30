"""只在独立的临时粘贴板上验证，所有内容均为人造样本。"""

import struct
import sys
from collections.abc import Iterator
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("需要 AppKit", allow_module_level=True)

from aichat_mcp import i18n, system
from aichat_mcp.addresses import Address
from aichat_mcp.macos import ax, clipboard, desktop
from test_notify import FakeDesktop

PLAIN = "public.utf8-plain-text"
BMP = "com.microsoft.bmp"
WIDE = "public.utf16-external-plain-text"
RICH = {PLAIN: b"test", WIDE: "test".encode("utf-16"), "public.rtf": br"{\rtf1\ansi test}"}
LINK = "codex://threads/11111111-1111-4111-8111-111111111111"
HTML = {PLAIN: LINK.encode(), "public.utf16-plain-text": LINK.encode("utf-16-le"),
        "public.plain-text": LINK.encode(), "public.html": b"<p>\x00\xff</p>"}
PLAIN_TRIO = {key: value for key, value in HTML.items() if key != "public.html"}
CHROMIUM = {PLAIN: LINK.encode(), "org.chromium.internal.source-rfh-token": b"\0x\0",
            "org.chromium.source-url": b"https://example.invalid/"}


@pytest.fixture
def board(monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    with ax.sample():
        pb = ax.msg(ax.cls(b"NSPasteboard"), "pasteboardWithUniqueName")
        if not pb:
            pytest.skip("当前会话无法访问临时粘贴板服务")
        try:
            monkeypatch.setattr(clipboard, "_board", lambda: pb)
            yield pb
        finally:
            ax.msg(pb, "releaseGlobally", result=None)


def _put(pb: int, data: dict[str, bytes]) -> None:
    ax.msg(pb, "clearContents", result=ax.ct.c_long)
    if data:
        assert ax.msg(pb, "writeObjects:", ax.P(clipboard._build(data)), result=ax.B)


@pytest.fixture
def sidebar(board: int, monkeypatch: pytest.MonkeyPatch):
    """只替换界面和发键。两次菜单复制、借用及归还都经过同一个临时板。"""
    desk, user = desktop.MacDesktop(), FakeDesktop("项目")
    actions: list[str] = []
    editor = SimpleNamespace(
        user=user, guard=user.check, focus=user.check, refocus=user.check, require_empty=user.check,
        ready_to_focus=lambda: True, ready_to_send=lambda: True, contains=lambda text: True,
    )

    def press(hwnd, *names, before):
        before()
        actions.append(names[-1])

    def deliver(app="codex"):
        editor.address = Address("x", "收件人", app, "sidebar", conversation=LINK.split("/")[-1], auto_send=True)
        editor.spec = desktop._rules(editor.address)
        return desk.paste_verified(editor.address, system.Window(17, "项目"), user, "通知")

    monkeypatch.setattr(desktop, "Editor", lambda *args: editor)
    monkeypatch.setattr(desk, "activate", lambda hwnd: None)
    monkeypatch.setattr(desk, "accessibility", lambda hwnd: nullcontext())
    monkeypatch.setattr(desk, "open_link", lambda url: None)
    monkeypatch.setattr(desk, "pause", lambda seconds: None)
    monkeypatch.setattr(desk, "press", press)
    return desk, editor, actions, deliver


@pytest.mark.parametrize("app", ["codex", "antigravity"])
def test_wrong_menu_id_only_allows_restoring_the_board(board: int, sidebar, app: str) -> None:
    desk, editor, actions, deliver = sidebar
    target = LINK if app == "codex" else LINK.split("/")[-1]
    other = target.replace("11111111", "22222222")

    def copy(before, press):
        before()
        text = other if len(actions) == when else target
        _put(board, {**(CHROMIUM if app == "codex" else {}), PLAIN: text.encode()})

    editor.copy_link = copy
    for when, original in ((0, RICH), (1, HTML), (0, {BMP: _bmp()})):
        actions.clear()
        _put(board, original)
        with pytest.raises(ValueError) as err:
            deliver(app)
        assert i18n.tr("mac.session") in str(err.value)
        assert actions == ["v"] * when and desk._loan is None
        assert clipboard._snapshot(board) == original


def test_menu_does_not_claim_foreign_writes(board: int, sidebar) -> None:
    desk, editor, actions, deliver = sidebar
    other = LINK.replace("11111111", "22222222")

    def copy(before, press):
        before()
        for text in writes:
            _put(board, {PLAIN: text.encode()})
        editor.user.touched = touched

    editor.copy_link = copy
    for writes, touched in (([other], True), ([other, other], False), ([other + "\n"], False),
                            ([other.split("/")[-1]], False), (["用户内容"], False)):
        editor.user.touched = False
        _put(board, RICH)
        with pytest.raises(system.Interrupted if touched else ValueError) as err:
            deliver()
        if len(writes) > 1:
            assert i18n.tr("mac.clipboard_changed") in str(err.value)
        assert not actions and desk._loan is None
        assert clipboard._snapshot(board) == {PLAIN: writes[-1].encode()}


def test_interruption_during_sidebar_recheck_never_confirms_delivery(board: int, sidebar) -> None:
    """粘贴后、再次复制编号前后均可被打断。原板只在仍属本次借用时归还。"""
    desk, editor, actions, deliver = sidebar
    newer = {PLAIN: b"new"}

    def read_back(text):
        if stage == "核对前":
            editor.user.touched = True
        return True

    def copy(before, press):
        before()
        if not actions:
            _put(board, {PLAIN: target.encode()})
        else:
            if stage == "外部复制":
                _put(board, newer)
            editor.user.touched = True

    editor.contains, editor.copy_link = read_back, copy
    for app, target in (("codex", LINK), ("antigravity", LINK.split("/")[-1])):
        for stage in ("核对前", "核对中", "外部复制"):
            actions.clear()
            editor.user.touched = False
            _put(board, RICH)
            with pytest.raises(system.UnconfirmedPaste, match="请先核对会话和输入框") as error:
                deliver(app)
            assert "未回车" in str(error.value) and "不要直接发送或重复通知" in str(error.value)
            assert actions == ["v"] and desk._loan is None
            assert clipboard._snapshot(board) == (newer if stage == "外部复制" else RICH)


def test_external_copy_respects_interruption_and_draft(board: int, sidebar, monkeypatch: pytest.MonkeyPatch) -> None:
    desk, editor, actions, deliver = sidebar
    editor.copy_link = lambda before, press: (before(), _put(board, CHROMIUM))

    def press(hwnd, *names, before):
        _put(board, {PLAIN: b"new"})
        if case == "草稿":
            raise system.InUse("草稿")
        editor.user.touched = case == "键鼠"
        before()
        pytest.fail("不应粘贴")

    monkeypatch.setattr(desk, "press", press)
    for case in ("键鼠", "换板", "草稿"):
        editor.user.touched = False
        _put(board, RICH)
        with pytest.raises(system.InUse if case == "草稿" else system.Interrupted):
            deliver()
        assert clipboard._snapshot(board) == {PLAIN: b"new"} and desk._loan is None


def test_failed_restore_reports_both_errors(board: int, sidebar, monkeypatch: pytest.MonkeyPatch) -> None:
    desk, editor, actions, deliver = sidebar
    editor.copy_link = lambda before, press: (before(), _put(board, CHROMIUM))
    _put(board, RICH)
    original, failures = ax.msg, []

    def fail_write(obj, method, *args, **kwargs):
        if obj == board and method == "writeObjects:":
            failures.append(method)
            return False
        return original(obj, method, *args, **kwargs)

    def press(hwnd, *names, before):
        monkeypatch.setattr(ax, "msg", fail_write)
        raise system.InUse("草稿")

    monkeypatch.setattr(desk, "press", press)
    with pytest.raises(ValueError) as err:
        deliver()
    assert str(err.value) == i18n.tr("paste.not_given_back", result="草稿")
    assert isinstance(err.value.__cause__, system.InUse)
    assert len(failures) == 2 and desk._loan is None


def _bmp() -> bytes:
    # 24 位、1024 × 512 的人工位图，像素含零字节，且大于文字的 1 MiB 上限。
    pixels = b"\0\xff\x80" * (1024 * 512)
    header = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, 1024, 512, 1, 24, 0, len(pixels), 0, 0, 0, 0)
    return header + info + pixels


def test_bmp_roundtrip_with_exact_limit(board: int, monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = clipboard.Clipboard()
    image = _bmp()
    _put(board, {BMP: image})
    assert desktop.read_clipboard() == (None, True)
    saved, before = desktop.save_clipboard()
    assert desktop.clipboard_version() == before
    _put(board, CHROMIUM)
    assert desktop.confirm_copy(before, LINK)
    desktop.write_clipboard("通知")
    desktop.restore_clipboard(saved)
    assert clipboard._snapshot(board) == {BMP: image}

    monkeypatch.setattr(clipboard, "_BMP_LIMIT", len(image))
    saved, before = desktop.save_clipboard()
    desktop.restore_clipboard(saved)
    monkeypatch.setattr(clipboard, "_BMP_LIMIT", len(image) - 1)
    with pytest.raises(ValueError):
        desktop.save_clipboard()
    assert desktop.clipboard_version() == before


def test_exact_plain_trio_with_or_without_html_roundtrips(board: int) -> None:
    desktop = clipboard.Clipboard()
    limit = 1024 * 1024
    for data in (PLAIN_TRIO, HTML, {**HTML, "public.html": b"x" * limit}):
        _put(board, data)
        saved, before = desktop.save_clipboard()
        assert desktop.clipboard_version() == before
        _put(board, CHROMIUM)
        assert desktop.confirm_copy(before, LINK)
        desktop.write_clipboard("通知")
        desktop.restore_clipboard(saved)
        restored = clipboard._snapshot(board)
        assert restored is not None and list(restored.items()) == list(data.items())
    # AppKit 可从 UTF-16 自动补 UTF-8，缺格式用实际仍为三种的样本。
    incomplete = [{key: value for key, value in HTML.items() if key != name} for name in PLAIN_TRIO if name != PLAIN]
    for bad in incomplete + [{**data, name: b"x" * (limit + 1)} for data in (HTML, PLAIN_TRIO) for name in data]:
        _put(board, bad)
        version = desktop.clipboard_version()
        with pytest.raises(ValueError):
            desktop.save_clipboard()
        assert desktop.clipboard_version() == version


@pytest.mark.parametrize("data", [{BMP: LINK.encode()}, PLAIN_TRIO, HTML])
def test_backup_only_data_is_never_read_as_text_or_claimed_as_copy(
    board: int, monkeypatch: pytest.MonkeyPatch, data: dict[str, bytes]
) -> None:
    desktop = clipboard.Clipboard()
    saved, before = desktop.save_clipboard()
    _put(board, data)
    original = ax.msg

    def no_data(obj, method, *args, **kwargs):
        assert method != "dataForType:"
        return original(obj, method, *args, **kwargs)

    monkeypatch.setattr(ax, "msg", no_data)
    assert desktop.read_clipboard() == (None, True)
    assert not desktop.confirm_copy(before, LINK)
    with pytest.raises(ValueError):
        desktop.restore_clipboard(saved)
    assert desktop.clipboard_version() == before + 1


def test_restore_each_representation(board: int) -> None:
    desktop = clipboard.Clipboard()
    text = "甲\r\n乙🍎\0末尾"
    for original in ({}, {PLAIN: b""}, {PLAIN: text.encode()}, RICH, CHROMIUM):
        _put(board, original)
        saved, before = desktop.save_clipboard()
        assert desktop.clipboard_version() == before
        assert desktop.read_clipboard() == (original[PLAIN].decode() if original else None, False)
        after = desktop.write_clipboard("你好🍏")
        assert before < after == desktop.clipboard_version()
        assert desktop.read_clipboard() == ("你好🍏", False)
        desktop.restore_clipboard(saved)
        assert clipboard._snapshot(board) == original


def test_confirm_copy_requires_one_change_and_exact_text(board: int) -> None:
    desktop = clipboard.Clipboard()
    for updates in ([], [LINK], [LINK + "\n"], ["用户内容", LINK]):
        _put(board, RICH)
        saved, before = desktop.save_clipboard()
        for text in updates:
            _put(board, {PLAIN: text.encode()})
        assert desktop.confirm_copy(before, ("另一个链接", LINK)) is (updates == [LINK])
        if not updates:
            desktop.restore_clipboard(saved)
            assert desktop.clipboard_version() == before
        elif updates == [LINK]:
            desktop.write_clipboard("通知")
            desktop.restore_clipboard(saved)
            assert clipboard._snapshot(board) == RICH
        else:
            with pytest.raises(ValueError):
                desktop.restore_clipboard(saved)
            assert desktop.read_clipboard() == (updates[-1], False)


def test_keep_external_change_even_with_same_text(board: int) -> None:
    desktop = clipboard.Clipboard()
    saved, before = desktop.save_clipboard()
    _put(board, {PLAIN: LINK.encode()})
    assert desktop.confirm_copy(before, LINK)
    _put(board, {PLAIN: LINK.encode()})
    version = desktop.clipboard_version()
    with pytest.raises(ValueError):
        desktop.write_clipboard("通知")
    with pytest.raises(ValueError):
        desktop.restore_clipboard(saved)
    assert desktop.clipboard_version() == version


def test_wrong_id_cannot_authorize_writes_or_reclaim_a_later_copy(board: int) -> None:
    desk = clipboard.Clipboard()
    _put(board, RICH)
    saved, before = desk.save_clipboard()
    _put(board, CHROMIUM)
    assert not desk.confirm_copy(before, LINK.replace("11111111", "22222222"),
                                 template="codex://threads/{{conversation}}", check=lambda: None)
    assert saved.version == before + 1
    with pytest.raises(ValueError):
        desk.write_clipboard("不能写")
    _put(board, CHROMIUM)
    with pytest.raises(ValueError):
        desk.restore_clipboard(saved)
    assert clipboard._snapshot(board) == CHROMIUM


def test_chromium_copy_only_reads_link(board: int, monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = clipboard.Clipboard()
    _put(board, RICH)
    saved, before = desktop.save_clipboard()
    _put(board, CHROMIUM)
    original = ax.msg
    reads = []

    def track(obj, method, *args, **kwargs):
        if method == "dataForType:":
            reads.append(ax.decoded(args[0]))
        return original(obj, method, *args, **kwargs)

    monkeypatch.setattr(ax, "msg", track)
    assert desktop.confirm_copy(before, LINK)
    assert reads == [PLAIN]
    desktop.restore_clipboard(saved)
    assert clipboard._snapshot(board) == RICH


def test_refuse_unknown_private_or_large_formats(board: int) -> None:
    desktop = clipboard.Clipboard()
    for data in ({"public.rtf": b"x"}, {**RICH, "org.nspasteboard.ConcealedType": b"1"},
                 {BMP: b"x", PLAIN: LINK.encode()}, {BMP: b"x", "org.nspasteboard.ConcealedType": b"1"},
                 {"public.png": b"x"},
                 {**CHROMIUM, "test.opaque": b"x"}, {PLAIN: b"x", "org.chromium.source-url": b"x"},
                 {PLAIN: b"x" * (1024 * 1024 + 1)}):
        _put(board, data)
        version = desktop.clipboard_version()
        with pytest.raises(ValueError):
            desktop.save_clipboard()
        assert desktop.clipboard_version() == version

    first, second = clipboard._build(RICH), clipboard._build({PLAIN: b"second"})
    both = ax.msg(first, "arrayByAddingObjectsFromArray:", ax.P(second))
    ax.msg(board, "clearContents", result=ax.ct.c_long)
    assert ax.msg(board, "writeObjects:", ax.P(both), result=ax.B)
    assert desktop.read_clipboard() == (None, True)
    with pytest.raises(ValueError):
        desktop.save_clipboard()


def test_missing_data_and_failed_rehearsal_never_clear_source(board: int, monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = clipboard.Clipboard()
    _put(board, RICH)
    version = desktop.clipboard_version()
    original = ax.msg

    for failed in ("pasteboardItems", "dataForType:", "writeObjects:"):
        def fail(obj, method, *args, **kwargs):
            return None if method == failed else original(obj, method, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(ax, "msg", fail)
            with pytest.raises(ValueError):
                desktop.save_clipboard()
        assert desktop.clipboard_version() == version and clipboard._snapshot(board) == RICH

    snapshot = clipboard._snapshot

    def changed(pb: int, **kwargs):
        result = snapshot(pb, **kwargs)
        _put(board, {PLAIN: b"new"})
        return result

    monkeypatch.setattr(clipboard, "_snapshot", changed)
    monkeypatch.setattr(clipboard, "_private", lambda: pytest.fail("备份时版本已变化，不应带入临时板"))
    with pytest.raises(ValueError):
        desktop.save_clipboard()


def test_retry_after_failed_restore(board: int, monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = clipboard.Clipboard()
    _put(board, RICH)
    saved, _ = desktop.save_clipboard()
    desktop.write_clipboard("通知")
    original = ax.msg

    def fail_write(obj, method, *args, **kwargs):
        return False if method == "writeObjects:" else original(obj, method, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(ax, "msg", fail_write)
        with pytest.raises(ValueError):
            desktop.restore_clipboard(saved)
    desktop.restore_clipboard(saved)
    assert clipboard._snapshot(board) == RICH
