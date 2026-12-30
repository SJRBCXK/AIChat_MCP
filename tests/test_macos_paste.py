"""Mac 侧的会话与输入框保护。只使用内存样本。"""

import sys
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from aichat_mcp import addresses, chatbox, system
from aichat_mcp.addresses import Address
from aichat_mcp.system import Window

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="需要 macOS 系统框架")
TARGET = "11111111-1111-4111-8111-111111111111"


def test_missing_editor_value_is_not_an_empty_input(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from aichat_mcp.macos import webview

    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    editor = webview.Editor(Mock(return_value=None), Window(7, "项目"), Address("x", "前端", "codex", "sidebar"), Mock(), {})
    monkeypatch.setattr(editor, "check", lambda: None)
    with pytest.raises(ValueError):
        editor.contains("通知")


def test_guard_allows_tab_changes_only_in_the_same_sidebar_project(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from aichat_mcp.macos import ax, webview
    from test_notify import FakeDesktop

    project = "示例 — 工程"
    old = "● test.py — " + project
    user = FakeDesktop(project)
    win = Window(17, old)
    monkeypatch.setattr(ax, "window", lambda attr, hwnd: (7, 8))
    monkeypatch.setattr(ax, "flag", lambda attr, obj, name: name == "AXFrontmost")
    monkeypatch.setattr(ax, "equal", lambda a, b: a == b)
    monkeypatch.setattr(ax, "items", lambda sheets: [])
    monkeypatch.setattr(webview.Editor, "_text", lambda self, obj, key: title)
    for app, method in (("codex", "sidebar"), ("antigravity", "sidebar"), ("claude", "window")):
        address = Address("x", "前端", app, method, title=old, conversation=TARGET)
        editor = webview.Editor(Mock(return_value=8), win, address, user, {}, project)
        for title in ("test.py — " + project, "另一个 — " + project + " (Workspace) — Visual Studio Code"):
            if method == "sidebar":
                editor.guard()
            else:
                with pytest.raises(ValueError):
                    editor.guard()
        for title in ("test.py — 工程", old + "副本", old + " — 另一个工程", ""):
            with pytest.raises(ValueError):
                editor.guard()
        title = old
        editor.guard()
        if method == "sidebar":
            editor.project = "工程"
            editor.window = Window(17, "a — 工程")
            title = "项目 - 工程 - 别的项目"
            with pytest.raises(ValueError):
                editor.guard()


def test_mac_target_and_copy_tied_to_registered_place() -> None:
    from aichat_mcp.macos.desktop import _rules

    address = Address("x", "前端", "codex", "sidebar", conversation=TARGET)
    assert _rules(address)["copy"]["menu"][0] == "聊天操作"
    assert _rules(replace(address, app="claude", method="window"))["session_query"] == "session"
    assert _rules(replace(address, app="antigravity"))["local_path"] == "/c/"
    for other in (replace(address, conversation=""), replace(address, conversation=TARGET+"/../bad"),
                  replace(address, method="desktop"), replace(address, method="window"), replace(address, chat_url="https://example.com"),
                  replace(address, app="claude", method="tab"), replace(address, app="antigravity", method="window")):
        with pytest.raises(ValueError):
            _rules(other)


def test_only_a_structurally_empty_editor_allows_paste() -> None:
    from aichat_mcp.macos.webview import empty_editor

    for length, value, paragraph, codex, expected in [
        (0, "", False, False, True), (None, "", False, False, False), (0, None, False, False, False),
        (1, "\n", True, True, True), (1, "\n", False, True, False), (1, "\n", True, False, False),
        (1, " ", True, True, False), (1, "甲", True, True, False), (2, "\n\n", True, True, False),
    ]:
        assert empty_editor(length, value, paragraph, codex) is expected


def test_antigravity_restarted_editor_requires_one_empty_paragraph_and_disabled_send(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from aichat_mcp.macos import desktop, webview
    from aichat_mcp.system import InUse

    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    a = Address("x", "第三方", "antigravity", "sidebar", conversation=TARGET)
    attr = Mock(side_effect=lambda obj, key, kind: values.get(key) if obj == "框" else children)
    editor = webview.Editor(attr, Window(7, "项目"), a, Mock(), desktop._rules(a))
    editor.item = "框"
    monkeypatch.setattr(editor, "check", lambda: None)
    monkeypatch.setattr(editor, "_send_enabled", lambda: enabled)
    monkeypatch.setattr(editor, "_text", lambda obj, key: obj)
    monkeypatch.setattr(webview.ax, "msg", lambda num, *args, **kwargs: num)
    monkeypatch.setattr(webview.ax, "items", lambda items: items)
    monkeypatch.setattr(webview.ax, "string", lambda s: s)
    monkeypatch.setattr(webview.ax, "equal", lambda a, b: a == b)
    for value, nodes, children, enabled, allowed in (
        ("\n", ["AXGroup"], [], False, True), ("\n", ["AXGroup"], [], True, False),
        ("\n", ["AXGroup"], ["AXStaticText"], False, False), ("\n", [], [], False, False),
        ("\n", ["AXGroup", "AXGroup"], [], False, False), (" ", ["AXGroup"], [], False, False),
    ):
        values = {"AXValue": value, "AXNumberOfCharacters": len(value), "AXChildren": nodes}
        if allowed:
            editor.require_empty()
        else:
            with pytest.raises(InUse):
                editor.require_empty()


def test_draft_attachments_block_paste_and_enter_even_without_a_send_button(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from aichat_mcp.macos import desktop, webview
    from aichat_mcp.system import InUse

    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    for app, label in (("codex", "移除“示例.png”"), ("codex", "Remove example.txt"),
                       ("codex", "移除粘贴的文本附件"), ("antigravity", "Remove attachment")):
        address = Address("x", "前端", app, "sidebar", conversation=TARGET)
        editor = webview.Editor(Mock(), Window(7, "项目"), address, Mock(), desktop._rules(address))
        monkeypatch.setattr(editor, "_walk", lambda win: iter([("附件", "AXButton", False)]))
        monkeypatch.setattr(editor, "_text", lambda obj, key: label if key == "AXDescription" else "")
        monkeypatch.setattr(editor, "check", lambda: pytest.fail("已有附件，不能继续"))
        for action in (editor.require_empty, editor.ready_to_send):
            with pytest.raises(InUse):
                action()


@pytest.fixture
def send_once(repo: Path, monkeypatch: pytest.MonkeyPatch):
    """用临时登记走公共流程。粘贴前让开时让第二次等候超时，便于查验第一次的副作用。"""
    monkeypatch.setattr("aichat_mcp.conversations.exists", lambda *args: True)

    def send(desk, user, address: Address, records: list[bool] | None = None):
        target = replace(address, id="backend", name="后端", hwnd=17, title=f"会话 — {repo.name}")
        addresses._save(repo, target)
        user.open = {target.hwnd: target.title}
        user.apps[target.host] = user.open
        user.front = target.hwnd
        waited = False

        def idle(seconds, deadline):
            nonlocal waited
            if waited:
                raise system.Busy("已退让")
            waited = True
            user.touched = False

        def record(*, auto):
            if records is not None:
                records.append(auto)

        with monkeypatch.context() as patch:
            for name in ("windows", "check_privilege", "exclusive", "foreground"):
                patch.setattr(desk, name, getattr(user, name))
            patch.setattr(user, "wait_idle", idle)
            patch.setattr(desk, "keys", lambda *args: pytest.fail("不能退回键盘流程"))
            return chatbox.send(repo, target, "模拟", "通知", desktop=desk, record=record)

    return send


def test_mac_rejects_an_unsupported_place_before_activation(send_once) -> None:
    from aichat_mcp.macos.desktop import MacDesktop
    from test_notify import FakeDesktop

    class NeverActivate(MacDesktop):
        def activate(self, hwnd: int) -> None:
            pytest.fail("不能切窗")

    with pytest.raises(ValueError, match="Mac 暂不能投递"):
        send_once(NeverActivate(), FakeDesktop("项目"), Address("a", "前端", "codex", "desktop"))


@pytest.mark.parametrize("case", ["备份失败", "备份时操作", "等窗口时换板", "读空框时操作"])
def test_mac_preflight_stops_before_touching_the_desktop_or_clipboard(monkeypatch: pytest.MonkeyPatch, case: str, send_once) -> None:
    from aichat_mcp.macos import desktop
    from aichat_mcp.system import Unkeepable
    from test_notify import FakeDesktop

    d = desktop.MacDesktop()
    user = FakeDesktop("项目")
    address = Address("x", "后端", "claude", "window", title="会话", conversation=TARGET)
    actions: list[str] = []

    def save():
        actions.append("备份")
        if case == "备份失败":
            raise ValueError("无法归还")
        user.touched = case == "备份时操作"
        d._loan = desktop._Loan({}, user.version)
        return d._loan, user.version

    def wait(seconds):
        if case == "等窗口时换板":
            user.write_clipboard("新的内容")

    def empty():
        if case == "读空框时操作":
            user.touched = True

    monkeypatch.setattr(d, "save_clipboard", save)
    monkeypatch.setattr(d, "clipboard_version", user.clipboard_version)
    monkeypatch.setattr(d, "activate", lambda hwnd: actions.append("切窗"))
    monkeypatch.setattr(d, "accessibility", lambda hwnd: nullcontext())
    monkeypatch.setattr(d, "pause", wait)
    monkeypatch.setattr(d, "write_clipboard", lambda text: pytest.fail("不能写入"))
    monkeypatch.setattr(d, "restore_clipboard", lambda saved: pytest.fail("尚未借用，不应回写"))
    monkeypatch.setattr(desktop, "Editor", lambda *args: SimpleNamespace(
        guard=user.check, focus=lambda: actions.append("聚焦"), require_empty=empty,
    ))
    with pytest.raises(Unkeepable if case == "备份失败" else system.Busy):
        send_once(d, user, address)
    assert actions == {"等窗口时换板": ["备份", "切窗"], "读空框时操作": ["备份", "切窗", "聚焦"]}.get(case, ["备份"])
    if case == "等窗口时换板":
        assert user.clipboard == "新的内容"
    assert d._loan is None


def test_mac_clipboard_and_focus_are_rechecked_at_the_key(monkeypatch: pytest.MonkeyPatch, send_once) -> None:
    """在发键的最后时刻换焦、换板，以及发键之后的打断。"""
    from aichat_mcp.macos import desktop
    from aichat_mcp.system import InUse, Interrupted
    from test_notify import FakeDesktop

    address = Address("x", "前端", "codex", "sidebar", conversation=TARGET)
    user = FakeDesktop("项目")
    calls: list[str] = []
    d = desktop.MacDesktop()
    monkeypatch.setattr(d, "activate", lambda hwnd: None)
    monkeypatch.setattr(d, "open_link", lambda url: None)
    monkeypatch.setattr(d, "accessibility", lambda hwnd: nullcontext())
    monkeypatch.setattr(d, "pause", lambda seconds: None)
    monkeypatch.setattr(d, "save_clipboard", lambda: ("原样", 1))
    monkeypatch.setattr(d, "confirm_copy", lambda before, expected, **kw: before == 1 and expected.endswith(TARGET))
    monkeypatch.setattr(d, "write_clipboard", user.write_clipboard)
    monkeypatch.setattr(d, "restore_clipboard", lambda saved: calls.append(saved))
    monkeypatch.setattr(d, "clipboard_version", user.clipboard_version)

    def empty() -> None:
        if case == "草稿" or case == "换焦" and calls:
            raise InUse()

    def press(hwnd, *names, before):
        calls.append("预检")
        if case == "换板":
            user.version += 1
        before()
        calls.append("按下")
        if case == "中断":
            raise Interrupted

    monkeypatch.setattr(d, "press", press)
    monkeypatch.setattr(desktop, "Editor", lambda *args: SimpleNamespace(
        focus=lambda: None, guard=lambda: None, refocus=lambda: None, require_empty=empty,
        copy_link=lambda *args: user.write_clipboard("深度链接"),
        contains=lambda text: case == "成功", address=address, spec=desktop._rules(address), user=user,
    ))
    for case in ("草稿", "换焦", "换板", "中断", "未见", "成功"):
        calls.clear()
        user.version = 1
        records: list[bool] = []
        if case in ("草稿", "换焦", "换板"):
            with pytest.raises(system.Busy if case == "换板" else InUse):
                send_once(d, user, address, records)
            assert calls == ([] if case == "草稿" else ["预检", "原样"])
            assert not records
        else:
            if case == "成功":
                assert "已粘贴" in send_once(d, user, address, records)
            else:
                with pytest.raises(system.UnconfirmedPaste if case == "中断" else ValueError, match="不要.*重复"):
                    send_once(d, user, address, records)
            assert calls == ["预检", "按下", "原样"] and records == [False]


def test_verified_enter_requires_the_final_readback_and_never_retries(monkeypatch: pytest.MonkeyPatch, send_once) -> None:
    from aichat_mcp.macos import desktop
    from aichat_mcp.system import Interrupted
    from test_notify import FakeDesktop

    d = desktop.MacDesktop()
    a = Address("x", "后端", "claude", "window", title="会话", conversation=TARGET, auto_send=True)
    user = FakeDesktop("项目")
    actions: list[str] = []
    monkeypatch.setattr(d, "activate", lambda hwnd: None)
    monkeypatch.setattr(d, "accessibility", lambda hwnd: nullcontext())
    monkeypatch.setattr(d, "pause", lambda seconds: None)
    monkeypatch.setattr(d, "open_link", lambda link: pytest.fail("弹窗已按标题和编号定位，不应另开主窗口"))
    monkeypatch.setattr(d, "save_clipboard", lambda: ("原样", 1))
    monkeypatch.setattr(d, "write_clipboard", user.write_clipboard)
    monkeypatch.setattr(d, "restore_clipboard", lambda saved: actions.append(saved))
    monkeypatch.setattr(d, "clipboard_version", user.clipboard_version)

    def enter(hwnd, *names, before):
        assert hwnd == 17
        before()
        if names == ("primary", "v"):
            actions.append("粘贴")
            return
        assert names == ("enter",)
        actions.append("回车")
        if case == "回车后打断":
            raise Interrupted

    def matches(text):
        assert text == "通知"
        actions.append("读回")
        return case != "改稿" or actions.count("读回") == 1

    monkeypatch.setattr(d, "press", enter)
    monkeypatch.setattr(desktop, "Editor", lambda *args: SimpleNamespace(
        focus=lambda: None, guard=lambda: None, require_empty=lambda: None, ready_to_send=lambda: case != "禁用",
        contains=matches,
    ))
    for case in ("改稿", "禁用", "只预填", "成功", "回车后打断"):
        actions.clear()
        user.version = 1
        records: list[bool] = []
        target = replace(a, auto_send=case != "只预填")
        if case in ("改稿", "禁用", "回车后打断"):
            with pytest.raises(system.UnconfirmedPaste, match="不确定发出去" if case == "回车后打断" else "未回车"):
                send_once(d, user, target, records)
        else:
            assert ("已发送" in send_once(d, user, target, records)) == (case == "成功")
        assert actions.count("粘贴") == 1 and actions.count("回车") == int(case in ("成功", "回车后打断"))
        assert actions[-1] == "原样" and records == [case == "成功"]


def test_empty_placeholder_requires_the_same_static_child_and_disabled_button() -> None:
    from aichat_mcp.macos.webview import empty_placeholder
    for known, child, enabled in ((True, True, False), (False, True, False), (True, False, False), (True, True, None), (True, True, True)):
        assert empty_placeholder(known, child, enabled) == (known and child and enabled is False)


@pytest.mark.parametrize("case", ["读取焦点", "核对复制"])
def test_mac_movement_during_ax_queries_prevents_focus_or_copy(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    from unittest.mock import Mock

    from aichat_mcp.macos import desktop, webview
    from aichat_mcp.system import Interrupted
    from test_notify import FakeDesktop

    user = FakeDesktop("项目")
    address = Address("x", "前端", "codex", "sidebar", conversation=TARGET)
    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    editor = webview.Editor(Mock(), Window(7, "项目"), address, user, desktop._rules(address))
    editor.item = "输入框"
    actions = []

    def interrupt() -> None:
        user.touched = True

    def current() -> str:
        interrupt()
        return "原控件"

    monkeypatch.setattr(editor, "guard", user.check)
    monkeypatch.setattr(editor, "check", user.check)
    monkeypatch.setattr(editor, "_current", current)
    monkeypatch.setattr(editor, "_menu", lambda level, *args: level)
    monkeypatch.setattr(webview.time, "sleep", lambda n: None)
    monkeypatch.setattr(webview.ax, "string", lambda s: s)
    monkeypatch.setattr(webview.ax, "equal", lambda a, b: a == b)
    monkeypatch.setattr(webview.ax, "change", lambda *args: actions.append("切焦点"))
    monkeypatch.setattr(webview.ax, "action", lambda obj, key: actions.append(obj))
    with pytest.raises(Interrupted):
        if case == "读取焦点":
            editor.refocus()
        else:
            editor.copy_link(interrupt, lambda *args: pytest.fail("不能按键"))
    assert actions == ([] if case == "读取焦点" else [0, 1])


def test_submenu_and_navigation_keys_stay_in_our_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from aichat_mcp.macos import desktop, webview

    address = Address("x", "第三方", "antigravity", "sidebar", conversation=TARGET)
    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    attr = Mock(side_effect=lambda obj, *args: parents.get(obj))
    editor = webview.Editor(attr, Window(7, "项目"), address, Mock(), desktop._rules(address))
    editor.page = "内页"
    roles = {"主菜单": "AXMenu", "子菜单": "AXMenu", "其他": "AXMenu", "More actions": "AXPopUpButton",
             "Copy": "AXMenuItem", "Conversation ID": "AXMenuItem"}
    parents = {"Copy": "主菜单", "Conversation ID": "子菜单"}
    steps: list[str] = []

    def walk(page):
        yield "More actions", "AXPopUpButton", False
        if "More actions" in steps:
            yield "主菜单", "AXMenu", False
            yield "Copy", "AXMenuItem", True
        if "right" in steps:
            yield "子菜单", "AXMenu", False
            yield "Conversation ID", "AXMenuItem", True

    def press(key, before):
        if case == "失焦":
            parents["Copy"] = "其他"
        before()
        steps.append(key)

    monkeypatch.setattr(editor, "guard", lambda: None)
    monkeypatch.setattr(editor, "_walk", walk)
    monkeypatch.setattr(editor, "_current", lambda: "Copy" if steps[-1] == "Copy" else "其他")
    monkeypatch.setattr(editor, "_text", lambda obj, key: roles.get(obj, "") if key == "AXRole" else obj)
    monkeypatch.setattr(webview.time, "sleep", lambda n: None)
    monkeypatch.setattr(webview.ax, "string", lambda s: s)
    monkeypatch.setattr(webview.ax, "flag", lambda attr, obj, key: key != "AXExpanded")
    monkeypatch.setattr(webview.ax, "equal", lambda a, b: a == b)
    monkeypatch.setattr(webview.ax, "action", lambda obj, key: steps.append(obj))
    for case in ("通过", "失焦", "层级错"):
        steps.clear()
        parents.update({"Copy": "主菜单", "Conversation ID": "主菜单" if case == "层级错" else "子菜单"})
        if case == "通过":
            editor.copy_link(lambda: steps.append("核对"), press)
            assert steps == ["More actions", "Copy", "right", "核对", "Conversation ID"]
        else:
            with pytest.raises(ValueError):
                editor.copy_link(lambda: pytest.fail("不能复制"), press)
            assert steps == ["More actions", "Copy"] + (["right"] if case == "层级错" else [])


def test_focus_filters_wrong_sessions_before_refocusing(monkeypatch: pytest.MonkeyPatch) -> None:
    """有编号冲突的侧栏、无编号且无复制命令的弹窗都不能获得焦点。"""
    from unittest.mock import Mock

    from aichat_mcp import hosts
    from aichat_mcp.macos import webview

    evidence = hosts.WebviewEvidence
    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    address = Address("x", "前端", "antigravity", "sidebar", conversation=TARGET)
    editor = webview.Editor(Mock(), Window(7, "项目"), address, Mock(), {})
    moved = []
    view = hosts.WebviewFocus(False, True, True, "AXTextArea", "", frozenset(), (), ())
    monkeypatch.setattr(editor, "guard", lambda: None)
    monkeypatch.setattr(editor, "_walk", lambda win: iter([("输入框", "AXTextArea", False)]))
    monkeypatch.setattr(editor, "_view", lambda obj: (view, "内页"))
    monkeypatch.setattr(editor, "refocus", lambda: moved.append(editor.item))
    monkeypatch.setattr(webview.ax, "flag", lambda *args: True)
    monkeypatch.setattr(hosts, "webview_evidence", lambda place, target, focus: result if focus.focused else evidence.UNCONFIRMED)
    for result, copy, allowed in (
        (evidence.DIFFERENT_ID, True, False), (evidence.INPUT_ONLY, False, False),
        (evidence.UNCONFIRMED, True, False), (evidence.INPUT_ONLY, True, True), (evidence.MATCHING_ID, False, True),
    ):
        moved.clear()
        editor.spec = {"copy": copy}
        if allowed:
            editor.focus()
            assert moved == ["输入框"]
        else:
            with pytest.raises(ValueError):
                editor.focus()
            assert not moved


def test_sidebar_waits_for_the_registered_page_before_focusing(monkeypatch: pytest.MonkeyPatch, send_once) -> None:
    """首页也有输入框。切页、菜单或焦点迟到时只能重读，不能先聚焦再试一次。"""
    from aichat_mcp.macos import desktop, webview
    from test_macos import OTHER, _focus
    from test_notify import FakeDesktop

    desk, user = desktop.MacDesktop(), FakeDesktop("项目")
    address = Address("x", "收件人", "antigravity", "sidebar", conversation=TARGET)
    events: list[str] = []
    clock = SimpleNamespace(now=0.)
    frame = "http://127.0.0.1:8080/"

    def pause(seconds):
        clock.now += seconds
        if clock.now > 2.5:
            if case == "换板":
                user.version += 1
            if case == "用户接手":
                user.touched = True

    def walk(self, root):
        if root == "窗口":
            if case == "迟到" and clock.now < 2.8 or case in ("用户接手", "换板"):
                return
            yield "框", "AXTextArea", False
            if case == "重复":
                yield "框2", "AXTextArea", False
        else:
            assert root == "内页"
            if case != "迟到" or clock.now >= 3.4:
                yield "Send message", "AXButton", False
            if case != "迟到" or clock.now >= 3.8:
                yield "More actions", "AXPopUpButton", False

    def view(self, item):
        path = "c/" + (OTHER if case == "错号" else TARGET)
        if case == "停在首页" or (case == "迟到" and clock.now < 3.1) or (case == "聚焦时退回首页" and self.item):
            path = ""
        return _focus("google.google-antigravity", local=frame + path), "内页"

    class ReachedCopy(Exception):
        pass

    def copy(*args):
        events.append("复制")
        raise ReachedCopy

    monkeypatch.setattr(desk, "activate", lambda hwnd: None)
    monkeypatch.setattr(desk, "accessibility", lambda hwnd: nullcontext())
    monkeypatch.setattr(desk, "open_link", lambda link: events.append("打开"))
    monkeypatch.setattr(desk, "pause", pause)
    monkeypatch.setattr(desktop, "monotonic", lambda: clock.now)
    monkeypatch.setattr(desk, "save_clipboard", lambda: (None, user.version))
    monkeypatch.setattr(desk, "clipboard_version", user.clipboard_version)
    monkeypatch.setattr(desk, "restore_clipboard", lambda saved: None)
    monkeypatch.setattr(desk, "_verify_copy", copy)
    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    monkeypatch.setattr(webview.ax, "flag", lambda attr, obj, key: obj != "Send message")
    monkeypatch.setattr(webview.Editor, "guard", lambda self: user.check())
    monkeypatch.setattr(webview.Editor, "_walk", walk)
    monkeypatch.setattr(webview.Editor, "_view", view)
    monkeypatch.setattr(webview.Editor, "_text", lambda self, obj, key: "Message input" if obj.startswith("框") else obj)
    monkeypatch.setattr(webview.Editor, "_current", lambda self: None if case == "迟到" and clock.now < 4 else "框")
    def focus(self):
        events.append("聚焦")
        self.check()

    monkeypatch.setattr(webview.Editor, "refocus", focus)
    monkeypatch.setattr(webview.Editor, "require_empty", lambda self: events.append("空框"))
    for case in ("迟到", "停在首页", "重复", "错号", "用户接手", "换板", "聚焦时退回首页"):
        events.clear()
        clock.now, user.touched = 0., False
        expected = ReachedCopy if case == "迟到" else system.Busy if case in ("用户接手", "换板") else ValueError
        with pytest.raises(expected) as error:
            send_once(desk, user, address)
        if case == "迟到":
            assert events == ["打开", "聚焦", "空框", "复制"] and 4 <= clock.now < 6
        elif case == "聚焦时退回首页":
            assert events == ["打开", "聚焦"]
        else:
            assert events == ["打开"]
            if case == "停在首页":
                assert "就绪" in str(error.value) and 3 < clock.now <= 7
            elif case in ("重复", "错号"):
                assert clock.now == 2.5


def test_claude_rechecks_the_unique_session_button(monkeypatch: pytest.MonkeyPatch) -> None:
    """旧按钮可保持启用，但脱离当前内页、被替换或不再唯一时必须中止。"""
    from unittest.mock import Mock

    from aichat_mcp import hosts
    from aichat_mcp.macos import webview

    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    address = Address("x", "前端", "claude", "window", conversation=TARGET)
    spec = {"session_button": "会话", "send_button": "发送"}
    children = {"窗口": ["内页"], "内页": ["标题栏", "输入框", "发送"], "标题栏": ["标题"]}
    roles = {"窗口": "AXWindow", "内页": "AXWebArea", "标题栏": "AXGroup", "输入框": "AXTextArea"}
    parents = {"标题": "标题栏", "标题栏": "内页"}
    attr = Mock(side_effect=lambda obj, key, kind: parents.get(obj) if key == "AXParent" else children.get(obj, []))
    editor = webview.Editor(attr, Window(7, "项目"), address, Mock(), spec)
    view = hosts.WebviewFocus(True, True, True, "AXTextArea", "", frozenset(), (), ())
    monkeypatch.setattr(editor, "guard", lambda: None)
    monkeypatch.setattr(editor, "_current", lambda: "输入框")
    monkeypatch.setattr(editor, "_view", lambda obj: (view, "内页"))
    monkeypatch.setattr(editor, "_text", lambda obj, key: roles.get(obj, "AXButton") if key == "AXRole" else obj)
    monkeypatch.setattr(editor, "_classes", lambda obj: {"会话"} if obj in {"标题", "新标题"} else set())
    monkeypatch.setattr(webview.ax, "items", lambda values: values)
    monkeypatch.setattr(webview.ax, "equal", lambda a, b: a == b)
    monkeypatch.setattr(webview.ax, "flag", lambda *args: True)
    monkeypatch.setattr(hosts, "webview_evidence", lambda *args: hosts.WebviewEvidence.MATCHING_ID)
    editor.focus()
    walk = Mock(wraps=editor._walk)
    monkeypatch.setattr(editor, "_walk", walk)
    editor.check()
    assert not walk.called  # 轮询输入框时不应反复扫描整页。
    assert editor.ready_to_send()
    assert walk.call_count == 1
    roles["标题"] = "AXGroup"
    with pytest.raises(ValueError):
        editor.check()
    roles["标题"] = "AXButton"
    for siblings in ([], ["新标题"], ["标题", "新标题"]):
        children["标题栏"] = siblings
        with pytest.raises(ValueError):
            editor.check()
    children["标题栏"] = ["标题"]
    parents["标题栏"] = "别页"
    with pytest.raises(ValueError):
        editor.check()
    parents["标题栏"] = "内页"
    children["内页"].append("新标题")
    with pytest.raises(ValueError):
        editor.ready_to_send()


@pytest.mark.parametrize("app", ["codex", "antigravity"])
def test_sidebar_rechecks_the_current_id_after_paste(monkeypatch: pytest.MonkeyPatch, app: str, send_once) -> None:
    from aichat_mcp import i18n
    from aichat_mcp.macos import desktop
    from aichat_mcp.system import Interrupted, UnconfirmedPaste
    from test_notify import FakeDesktop

    d = desktop.MacDesktop()
    a = Address("x", "收件人", app, "sidebar", conversation=TARGET, auto_send=True)
    user = FakeDesktop("项目")
    log: list[str] = []
    monkeypatch.setattr(d, "activate", lambda hwnd: None)
    monkeypatch.setattr(d, "accessibility", lambda hwnd: nullcontext())
    monkeypatch.setattr(d, "pause", lambda seconds: None)
    monkeypatch.setattr(d, "open_link", lambda link: None)
    monkeypatch.setattr(d, "save_clipboard", lambda: ("原样", 1))
    monkeypatch.setattr(d, "write_clipboard", lambda text: 3)
    monkeypatch.setattr(d, "restore_clipboard", lambda saved: log.append(saved))
    monkeypatch.setattr(d, "clipboard_version", lambda: version)

    def copy(before, press):
        nonlocal version
        before()
        log.append("复制")
        version += 1

    def confirm(before, expected, **kw):
        assert expected == ("codex://threads/" if app == "codex" else "") + TARGET
        return before + 1 == version and (before == 1 or case != "换会话")

    def press(hwnd, *names, before):
        nonlocal version
        if names == ("primary", "v"):
            version = 3
        elif case == "回车前打断":
            raise Interrupted
        elif case == "回车前失焦":
            raise ValueError(i18n.tr("paste.lost_focus"))
        before()
        log.append(names[-1])
        if names == ("enter",) and case == "回车后打断":
            raise Interrupted

    monkeypatch.setattr(d, "confirm_copy", confirm)
    monkeypatch.setattr(d, "press", press)
    monkeypatch.setattr(desktop, "Editor", lambda *args: SimpleNamespace(
        focus=lambda: None, guard=lambda: None, refocus=lambda: None, require_empty=lambda: None,
        ready_to_focus=lambda: True, ready_to_send=lambda: True,
        contains=lambda text: case != "末次读回不符" or log.count("复制") == 1,
        copy_link=copy, address=a, spec=desktop._rules(a), user=user,
    ))
    for case in ("换会话", "回车前打断", "末次读回不符", "回车前失焦", "回车后打断", "成功"):
        log.clear()
        version = 1
        entered = case in ("回车后打断", "成功")
        records: list[bool] = []
        if case == "成功":
            assert "已发送" in send_once(d, user, a, records)
        else:
            with pytest.raises(UnconfirmedPaste, match="不确定发出去" if entered else "请先核对会话") as error:
                send_once(d, user, a, records)
            assert "没有粘贴" not in str(error.value)
        assert log == ["复制", "v", "复制", *(["enter"] if entered else []), "原样"]
        assert records == [case == "成功"]


def test_attachment_guards_follow_css_prefixes_and_chinese_remove(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from aichat_mcp.macos import desktop, webview
    from aichat_mcp.system import InUse

    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    monkeypatch.setattr(webview.ax, "equal", lambda a, b: a == b)
    monkeypatch.setattr(webview.ax, "flag", lambda *args: True)
    for app, method, role, name, label in (
        ("claude", "window", "AXGroup", "selectionChip_gGYT1w", ""),
        ("claude", "window", "AXGroup", "selectionChip_X", ""),
        ("claude", "window", "AXGroup", "attachedFilesContainer_Y", ""),
        ("claude", "window", "AXButton", "removeButton_Z", ""),
        ("antigravity", "sidebar", "AXButton", "", "移除附件"),
    ):
        address = Address("x", "前端", app, method, conversation=TARGET)
        spec = desktop._rules(address)
        editor = webview.Editor(Mock(), Window(7, "项目"), address, Mock(), spec)
        editor.session_button = "标题"
        nodes = [("标题", "AXButton", False), ("发送", "AXButton", False), ("附件", role, False)]
        classes = {"标题": {spec.get("session_button")}, "附件": {"selectionChipIcon_X", "other_removeButton_X"}}
        labels = {"发送": "Send message"}
        monkeypatch.setattr(editor, "_walk", lambda win: iter(nodes))
        monkeypatch.setattr(editor, "_classes", lambda obj: classes.get(obj, set()))
        monkeypatch.setattr(editor, "_text", lambda obj, key: labels.get(obj, "") if key == "AXTitle" else "")
        monkeypatch.setattr(editor, "check", lambda: pytest.fail("已有附件，不能继续"))
        assert editor.ready_to_send()  # 相近的类名不应误拦截。
        labels["附件"] = label
        classes["附件"] = {name}
        for action in (editor.require_empty, editor.ready_to_send):
            with pytest.raises(InUse):
                action()


def test_webview_walk_checks_the_last_node_and_rejects_overflow(monkeypatch: pytest.MonkeyPatch) -> None:
    """根、历史容器和待检查的按钮都占名额。最后一个节点仍可能是附件。"""
    from unittest.mock import Mock

    from aichat_mcp.macos import desktop, webview
    from aichat_mcp.system import InUse

    monkeypatch.setattr(webview.ax, "window", lambda *args: ("根", "窗口"))
    monkeypatch.setattr(webview.ax, "items", lambda items: items)
    address = Address("x", "前端", "codex", "sidebar", conversation=TARGET)
    children = {"内页": ["历史", "按钮"], "历史": ["消息"] * 4497}
    attr = Mock(side_effect=lambda obj, key, kind: children.get(obj, []))
    editor = webview.Editor(attr, Window(7, "项目"), address, Mock(), desktop._rules(address))
    editor.page = "内页"
    seen: list[str] = []

    def text(obj: str, key: str) -> str:
        if key == "AXRole":
            seen.append(obj)
            return {"内页": "AXWebArea", "历史": "AXGroup", "消息": "AXStaticText"}.get(obj, "AXButton")
        return "移除附件" if obj == "附件" else ""

    monkeypatch.setattr(editor, "_text", text)
    assert editor.ready_to_send() and len(seen) == 4500
    children["历史"][-1] = "附件"
    with pytest.raises(InUse):
        editor.ready_to_send()
    children["历史"].append("消息")
    seen.clear()
    with pytest.raises(ValueError):
        editor.ready_to_send()
    assert seen == ["内页", "历史"]
