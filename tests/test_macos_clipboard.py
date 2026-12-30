"""只在独立的临时粘贴板上验证，所有内容均为人造样本。"""

import struct
import sys
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("需要 AppKit", allow_module_level=True)

from aichat_mcp import adapter, addresses, chatbox, i18n, system
from aichat_mcp.addresses import Address
from aichat_mcp.macos import ax, clipboard, desktop
from test_macos_paste import send_once  # noqa: F401  # 夹具
from test_notify import FakeDesktop

PLAIN = "public.utf8-plain-text"
BMP = "com.microsoft.bmp"
WIDE = "public.utf16-external-plain-text"
RICH = {PLAIN: b"test", WIDE: "test".encode("utf-16"), "public.rtf": br"{\rtf1\ansi test}"}
LINK = "codex://threads/11111111-1111-4111-8111-111111111111"
HTML = {PLAIN: LINK.encode(), "public.utf16-plain-text": LINK.encode("utf-16-le"),
        "public.plain-text": LINK.encode(), "public.html": b"<p>\x00\xff</p>"}
HTML_PAIR = {PLAIN: LINK.encode(), "public.html": HTML["public.html"]}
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
def sidebar(board: int, monkeypatch: pytest.MonkeyPatch, send_once):  # noqa: F811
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
        return send_once(desk, user, editor.address)

    monkeypatch.setattr(desktop, "Editor", lambda *args: editor)
    monkeypatch.setattr(desk, "activate", lambda hwnd: None)
    monkeypatch.setattr(desk, "accessibility", lambda hwnd: nullcontext())
    monkeypatch.setattr(desk, "open_link", lambda url: None)
    monkeypatch.setattr(desk, "pause", lambda seconds: None)
    monkeypatch.setattr(desk, "press", press)
    return desk, editor, actions, deliver


@pytest.fixture
def delivery(repo: Path, board: int, sidebar, monkeypatch: pytest.MonkeyPatch):
    """走公共投递入口，原生剪贴板仅连接独立临时板。窗口、控件和按键全用替身。"""
    desk, editor, actions, _ = sidebar
    user = editor.user
    user.open = {31: f"main.py — {repo.name}", 41: f"会话 — {repo.name}"}
    editor.contains = lambda text: user.box == text
    log: list[bool] = []

    def bind(app: str, *, auto: bool = True) -> Address:
        popup = app == "claude"
        ident, name = {"claude": ("backend", "后端"), "codex": ("frontend", "前端"), "antigravity": ("reviewer", "第三方")}[app]
        address = Address(ident, name, app, "window" if popup else "sidebar", 11 if popup else 12,
                          user.open[41 if popup else 31], auto_send=auto, conversation=LINK.split("/")[-1])
        addresses._save(repo, address)
        return address

    def make_editor(attr, window, address, watcher, spec, project):
        assert project == repo.name and watcher is user
        editor.window, editor.address, editor.spec = window, address, spec
        return editor

    def copy(before, press):
        before()
        actions.append("复制")
        _put(board, CHROMIUM if editor.address.app == "codex" else {PLAIN: LINK.split("/")[-1].encode()})

    def press(hwnd, *keys, before):
        assert hwnd == user.front == editor.window.hwnd
        before()
        actions.append(keys[-1])
        if keys == ("primary", "v"):
            assert not user.box and desk.read_clipboard()[0] == "通知"
            user.box = "通知"
        else:
            assert keys == ("enter",) and user.box == "通知"

    def send(address, *, original=RICH):
        def record(*, auto):
            assert desk._loan is None
            log.append(auto)

        user.box = ""
        log.clear()
        actions.clear()
        user.actions.clear()
        _put(board, original)
        return chatbox.send(repo, address, "模拟", "通知", desktop=desk, record=record)

    editor.copy_link = copy
    monkeypatch.setattr("aichat_mcp.conversations.exists", lambda *args: True)
    monkeypatch.setattr(desktop, "Editor", make_editor)
    for method in ("windows", "check_privilege", "exclusive", "activate", "open_link", "foreground"):
        monkeypatch.setattr(desk, method, getattr(user, method))
    monkeypatch.setattr(desk, "press", press)
    monkeypatch.setattr(desk, "keys", lambda *args: pytest.fail("不能改走全选复制或未受保护的发键"))
    return SimpleNamespace(desk=desk, user=user, editor=editor, bind=bind, send=send, log=log, actions=actions)


def test_mac_session_is_direct_and_reads_only_its_own_window(repo: Path, board: int, delivery) -> None:
    """公共入口直接使用本轮原生对象。失焦或借用不匹配时不能访问输入框。"""
    d = delivery
    popup = d.bind("claude")
    window = addresses.locate(repo, popup, d.desk)
    box = adapter.begin_input(repo, d.desk, d.user, popup, window, "通知", borrow=lambda _: pytest.fail("不能重复借板"))
    try:
        assert isinstance(box, desktop._Input)
        assert (box.checks, box.interval, box.linger_on_error) == (10, .25, True)
        assert box.prepare(lambda *_: pytest.fail("弹窗不用搜索")) == window
        assert box.read_input(window) == ""
        d.editor.require_empty = lambda: pytest.fail("不得读取其他窗口或借用的控件")
        with pytest.raises(ValueError):
            box.read_input(replace(window, title="其他对话"))
        with pytest.raises(ValueError):
            d.desk.read_input(FakeDesktop(repo.name), box, window)
        with pytest.raises(ValueError):
            desktop.MacDesktop().read_input(d.user, box, window)
        d.user.front = 31
        with pytest.raises(system.LostFocus):
            box.read_input(window)
        d.user.touched = True
        with pytest.raises(system.Interrupted):
            box.read_input(window)
    finally:
        assert box.give_back()
    assert not hasattr(d.desk, "paste_verified") and not d.actions


@pytest.mark.parametrize("original", [RICH, HTML_PAIR])
def test_mac_common_delivery_only_remembers_the_verified_window(repo: Path, board: int, delivery, original: dict[str, bytes]) -> None:
    d = delivery
    popup = d.bind("claude")
    d.send(popup, original=original)
    assert d.actions == ["v", "enter"] and d.log == [True] and d.user.front == 41
    assert addresses.load_addresses(repo)[popup.id] == popup and clipboard._snapshot(board) == original
    assert not any(step.startswith("打开") for step in d.user.actions)
    for app in ("codex", "antigravity"):
        for auto in (False, True):
            target = d.bind(app, auto=auto)
            d.send(target, original=original)
            assert d.user.front == 31 and d.log == [auto] and clipboard._snapshot(board) == original
            assert d.actions == ["复制", "v"] + (["复制", "enter"] if auto else [])
            assert addresses.load_addresses(repo)[target.id] == replace(target, hwnd=31)

    # 主窗恰好显示原弹窗标题，另一扇只是文件弹窗。侧栏链接切回的才是主窗。
    target = d.bind("codex")
    d.user.open = {41: f"notes.md — {repo.name}", 31: popup.title}
    d.user.on_link = lambda: setattr(d.user, "front", 31)
    d.send(target, original=original)
    assert "切到41" in d.user.actions and d.editor.window.hwnd == 31 and d.log == [True]
    assert addresses.load_addresses(repo)[target.id] == replace(target, hwnd=31, title=popup.title)


def test_mac_rejects_wake_windows_and_unrelated_link_targets(repo: Path, board: int, delivery) -> None:
    d = delivery
    popup, target = d.bind("claude"), d.bind("codex")
    for windows in ({31: popup.title, 41: popup.title}, {12: popup.title}, {11: target.title, 41: popup.title}):
        d.user.open = windows
        with pytest.raises(ValueError):
            d.send(popup)
        assert d.user.actions == ["等空闲5"] and not d.actions and not d.log
    for number, title in ((51, "main.py — 别处"), (11, popup.title)):
        d.user.open = {31: target.title, number: title}
        d.user.on_link = lambda: setattr(d.user, "front", number)
        with pytest.raises(ValueError):
            d.send(target)
        assert not d.actions and not d.log and clipboard._snapshot(board) == RICH
        assert addresses.load_addresses(repo)[target.id] == target


def test_mac_rechecks_registration_at_each_native_key(repo: Path, board: int, delivery, monkeypatch: pytest.MonkeyPatch) -> None:
    d = delivery
    press = d.desk.press

    def changed(hwnd, *keys, before):
        if keys[-1] == stage:
            addresses._save(repo, replace(target, auto_send=False))
        press(hwnd, *keys, before=before)

    monkeypatch.setattr(d.desk, "press", changed)
    def ready():
        if stage == "检查按钮时":
            addresses._save(repo, replace(target, auto_send=False))
        return True

    d.editor.ready_to_send = ready
    for app in ("claude", "codex", "antigravity"):
        for stage in ("v", "enter", "检查按钮时"):
            target = d.bind(app)
            with pytest.raises(system.UnconfirmedPaste if stage != "v" else ValueError) as error:
                d.send(target)
            if stage != "v":
                assert "请先核对会话" in str(error.value) and "未粘贴" not in str(error.value)
            assert d.log == ([False] if stage != "v" else [])
            assert d.actions.count("v") == int(stage != "v") and "enter" not in d.actions
            assert addresses.load_addresses(repo)[target.id] == replace(target, auto_send=False)
            assert d.desk._loan is None and clipboard._snapshot(board) == RICH


@pytest.mark.parametrize("stage", ["v", "enter"])
def test_mac_popup_rejects_late_sidebar_claim(repo: Path, board: int, delivery, monkeypatch: pytest.MonkeyPatch, stage: str) -> None:
    """弹窗换号后已通过本机检查，但在公共流程最后一次列窗时被侧栏登记。"""
    d = delivery
    popup, sidebar = d.bind("claude"), d.bind("codex")
    claimed = replace(sidebar, hwnd=41)
    press, target_window = d.desk.press, adapter.target_window

    def claim(host):
        windows = d.user.windows(host)
        addresses._save(repo, claimed)
        return windows

    def confirm(*args):
        with monkeypatch.context() as patch:
            patch.setattr(d.desk, "windows", claim)
            return target_window(*args)

    def at_key(hwnd, *keys, before):
        with monkeypatch.context() as patch:
            if keys[-1] == stage:
                patch.setattr(adapter, "target_window", confirm)
            press(hwnd, *keys, before=before)

    monkeypatch.setattr(d.desk, "press", at_key)
    with pytest.raises(system.UnconfirmedPaste if stage == "enter" else ValueError):
        d.send(popup, original=HTML_PAIR)
    assert d.actions == (["v"] if stage == "enter" else [])
    assert d.log == ([False] if stage == "enter" else [])
    assert addresses.load_addresses(repo) == {popup.id: popup, sidebar.id: claimed}
    assert d.desk._loan is None and clipboard._snapshot(board) == HTML_PAIR


def test_mac_retries_only_before_the_paste(board: int, delivery, monkeypatch: pytest.MonkeyPatch) -> None:
    d = delivery
    d.bind("claude")
    target = d.bind("codex")
    deadlines = []
    wait, press = d.user.wait_idle, d.desk.press

    def idle(seconds, deadline):
        deadlines.append(deadline)
        wait(seconds, deadline)
        d.user.touched = len(deadlines) == 1

    def interrupted(hwnd, *keys, before):
        press(hwnd, *keys, before=before)
        raise system.Interrupted

    monkeypatch.setattr(d.user, "wait_idle", idle)
    monkeypatch.setattr(d.desk, "press", interrupted)
    with pytest.raises(system.UnconfirmedPaste):
        d.send(target)
    assert len(deadlines) == 2 and deadlines[0] == deadlines[1]
    assert d.actions == ["复制", "v"] and d.log == [False] and clipboard._snapshot(board) == RICH


@pytest.mark.parametrize("newer", [{PLAIN: b"external"}, HTML_PAIR])
def test_mac_prefill_cannot_refresh_after_external_copy(repo: Path, board: int, delivery, newer: dict[str, bytes]) -> None:
    d = delivery
    d.bind("claude")
    target = d.bind("codex", auto=False)

    def read(text):
        _put(board, newer)
        return d.user.box == text

    d.editor.contains = read
    with pytest.raises(system.UnconfirmedPaste):
        d.send(target)
    assert d.actions == ["复制", "v"] and d.log == [False] and clipboard._snapshot(board) == newer
    assert addresses.load_addresses(repo)[target.id] == target


def test_mac_cleanup_errors_preserve_delivery_and_clipboard(board: int, delivery, monkeypatch: pytest.MonkeyPatch) -> None:
    d = delivery
    d.bind("claude")

    @contextmanager
    def flaky(hwnd):
        try:
            yield
        finally:
            raise ValueError("撤回失败")

    monkeypatch.setattr(d.desk, "accessibility", flaky)
    for changed in (False, True):
        target = d.bind("codex")

        def copy(before, press):
            before()
            d.actions.append("复制")
            token = LINK.replace("11111111", "22222222") if changed and "v" in d.actions else LINK
            _put(board, {PLAIN: token.encode()})

        d.editor.copy_link = copy
        if changed:
            with pytest.raises(system.UnconfirmedPaste, match="请先核对会话") as error:
                d.send(target)
            result = str(error.value)
        else:
            result = d.send(target)
            assert "已发送" in result
        assert "辅助功能" in result and d.log == [not changed]
        assert d.actions == ["复制", "v", "复制"] + ([] if changed else ["enter"])
        assert clipboard._snapshot(board) == RICH

    def cannot_restore(*args):
        raise OSError

    changed = False
    monkeypatch.setattr(d.desk, "restore_clipboard", cannot_restore)
    result = d.send(d.bind("codex"))
    assert "已发送" in result and "辅助功能" in result and "没能放回去" in result
    assert d.actions == ["复制", "v", "复制", "enter"] and d.log == [True]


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
    for when, original in ((0, RICH), (1, HTML), (0, HTML_PAIR), (1, HTML_PAIR), (0, {BMP: _bmp()})):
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
        with pytest.raises(system.Busy if touched else ValueError) as err:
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
        with pytest.raises(system.InUse if case == "草稿" else system.Busy):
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


def test_backup_only_text_formats_roundtrip(board: int) -> None:
    desktop = clipboard.Clipboard()
    limit = 1024 * 1024
    for data in (PLAIN_TRIO, HTML, {**HTML, "public.html": b"x" * limit}, HTML_PAIR,
                 {"public.html": b"", PLAIN: "例子\r\n🍎".encode()}, {"public.html": b"x" * limit, PLAIN: b"y" * limit}):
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
    for bad in incomplete + [{**data, name: b"x" * (limit + 1)} for data in (HTML, PLAIN_TRIO, HTML_PAIR) for name in data]:
        _put(board, bad)
        version = desktop.clipboard_version()
        with pytest.raises(ValueError):
            desktop.save_clipboard()
        assert desktop.clipboard_version() == version


@pytest.mark.parametrize("data", [{BMP: LINK.encode()}, PLAIN_TRIO, HTML, HTML_PAIR])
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
                 {"public.html": b"<p>x</p>"}, {**HTML_PAIR, "org.nspasteboard.ConcealedType": b"1"},
                 {**HTML_PAIR, "test.opaque": b"x"},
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
