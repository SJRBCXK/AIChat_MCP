"""macOS 原生绑定与窗口定位。只测内存对象，窗口、权限及链接均用替身。"""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("需要 macOS 系统框架", allow_module_level=True)

from aichat_mcp.macos import ax
from aichat_mcp.system import Interrupted


def test_mac_sample_owns_its_values() -> None:
    """内外两次采样独立释放，嵌套退出后，外面借到的对象仍然有效。"""
    with ax.sample() as attr:
        value = ax.string("窗口 — 中文")
        assert ax.typeid(value) == ax.text and attr(None, "AXTitle", ax.text) is None
        with ax.sample():
            assert ax.equal(value, ax.string("窗口 — 中文"))
        assert ax.decoded(value) == "窗口 — 中文"
        assert ax.decoded(ax.string("甲\x00乙")) == "甲\x00乙"
        assert ax.items(None) == []


def test_mac_links_are_limited_to_registered_templates() -> None:
    for link in (
        "vscode://anthropic.claude-code/open?session=test-1",
        "vscode://openai.chatgpt/local/thread-2",
        "vscode://google.google-antigravity/open-conversation?cascadeId=test_3",
    ):
        assert ax._link_host(link) == "vscode"
        for wrong in (link + "#more", link + "&command=open", link + "/file", link.replace("://", "://user@")):
            assert ax._link_host(wrong) is None
    for wrong in ("codex://threads/test-1", "file:///etc/test", "vscode://openai.chatgpt/local/"):
        assert ax._link_host(wrong) is None


def test_mac_windows_need_permission_and_registered_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = ax.Windows()
    monkeypatch.setattr(ax, "_trusted", lambda: False)
    monkeypatch.setattr(ax.i18n, "tr", lambda key: key)
    monkeypatch.setattr(ax, "_bundles", lambda host: ["test.bundle"] if host == "vscode" else [])
    assert desktop.windows("chatgpt") == [] and desktop.inspect("claude") == []
    assert desktop.foreground() == 0
    with pytest.raises(ValueError, match="mac.permission"):
        desktop.windows("vscode")
    with pytest.raises(ValueError, match="mac.permission"):
        desktop.check_privilege(1)


def test_mac_window_id_checks_both_owners(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ax, "pid", lambda obj: 7)
    monkeypatch.setattr(ax, "_number", lambda win: 99)
    monkeypatch.setattr(ax, "_owner", lambda attr, number: 7)
    with ax.sample() as attr:
        assert ax._handle(attr, "window", 7) == (7 << 32) | 99
        assert ax._handle(attr, "window", 8) == 0
        monkeypatch.setattr(ax, "_owner", lambda attr, number: 8)
        assert ax._handle(attr, "window", 7) == 0
        monkeypatch.setattr(ax, "_number", lambda win: 0)
        assert ax._handle(attr, "window", 7) == 0


def test_mac_foreground_uses_the_application_before_web_accessibility(monkeypatch: pytest.MonkeyPatch) -> None:
    """未开启网页树时，系统对象的 AXFocusedApplication 可能为空，程序仍能明确指出焦点窗口。"""
    desktop = ax.Windows()
    front = {7}
    monkeypatch.setattr(ax, "_trusted", lambda: True)
    monkeypatch.setattr(ax, "_applications", lambda bundles: [(7, None), (8, None)] if bundles else [])
    monkeypatch.setattr(ax, "_application", lambda process: process)
    monkeypatch.setattr(ax.Attributes, "own", lambda attr, ref: ref)
    monkeypatch.setattr(ax.Attributes, "__call__", lambda attr, root, key, kind: 99 if key == "AXFocusedWindow" else None)
    monkeypatch.setattr(ax, "flag", lambda attr, root, key: root in front and key == "AXFrontmost")
    monkeypatch.setattr(ax, "_handle", lambda attr, win, process: (process << 32) | win)
    assert desktop.foreground() == (7 << 32) | 99
    front.add(8)
    assert desktop.foreground() == 0
    front.clear()
    assert desktop.foreground() == 0


def test_mac_window_requires_unique_standard_window(monkeypatch: pytest.MonkeyPatch) -> None:
    hwnd = (7 << 32) | 99
    wins = ["a"]
    monkeypatch.setattr(ax, "_trusted", lambda: True)
    monkeypatch.setattr(ax, "_running", lambda process: process == 7)
    monkeypatch.setattr(ax, "_application", lambda process: None)
    monkeypatch.setattr(ax, "_windows", lambda attr, root: wins)
    monkeypatch.setattr(ax, "_handle", lambda attr, win, process: hwnd)
    with ax.sample() as attr:
        monkeypatch.setattr(ax.Attributes, "__call__", lambda *args: ax.string("AXStandardWindow"))
        assert ax.window(attr, hwnd)[1] == "a"
        wins.append("b")
        with pytest.raises(ValueError):
            ax.window(attr, hwnd)
        wins.clear()
        with pytest.raises(ValueError):
            ax.window(attr, hwnd)
        wins.append("a")
        monkeypatch.setattr(ax.Attributes, "__call__", lambda *args: ax.string("AXDialog"))
        with pytest.raises(ValueError):
            ax.window(attr, hwnd)


def test_mac_user_activity_stops_activation_after_restore(monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = ax.Windows()
    steps = []

    def check() -> None:
        if steps:
            raise Interrupted

    monkeypatch.setattr(desktop, "_watcher", SimpleNamespace(check=check), raising=False)
    monkeypatch.setattr(desktop, "window", lambda attr, hwnd: ("root", "window"))
    monkeypatch.setattr(desktop, "foreground", lambda: 0)
    monkeypatch.setattr(ax, "flag", lambda *args: True)
    monkeypatch.setattr(ax, "change", lambda *args: steps.append("restore"))
    monkeypatch.setattr(ax, "action", lambda *args: steps.append("raise"))
    monkeypatch.setattr(ax.time, "sleep", lambda seconds: None)
    with pytest.raises(Interrupted):
        desktop.activate(1)
    assert steps == ["restore"]


def test_mac_accessibility_releases_only_our_request(monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = ax.Windows()
    changes = []
    waits: list[float] = []
    monkeypatch.setattr(desktop, "window", lambda attr, hwnd: ("root", "window"))
    monkeypatch.setattr(ax, "_needs_accessibility", lambda attr, root, win: True)
    monkeypatch.setattr(ax, "_set_accessibility", lambda root, value: changes.append(value))
    monkeypatch.setattr(ax.time, "sleep", waits.append)
    with pytest.raises(RuntimeError):
        with desktop.accessibility(1):
            assert changes == [True]
            raise RuntimeError
    assert changes == [True, False]
    assert sum(waits) == pytest.approx(3)
    waits.clear()
    monkeypatch.setattr(ax, "_needs_accessibility", lambda attr, root, win: False)
    with desktop.accessibility(1):
        assert changes == [True, False]
    assert changes == [True, False] and not waits


def test_mac_accessibility_yields_to_user_even_if_release_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """等网页树时应在下一轮采样就退让。宿主退出导致撤回失败，也不能覆盖打断。"""
    desktop = ax.Windows()
    changes: list[bool] = []
    waits: list[float] = []

    def check() -> None:
        if sum(waits) >= 0.8:
            raise Interrupted

    def change(root: str, enabled: bool) -> None:
        changes.append(enabled)
        if not enabled:
            raise ValueError("撤回失败")

    monkeypatch.setattr(desktop, "window", lambda attr, hwnd: ("root", "window"))
    monkeypatch.setattr(desktop, "_watcher", SimpleNamespace(check=check), raising=False)
    monkeypatch.setattr(ax, "_needs_accessibility", lambda attr, root, win: True)
    monkeypatch.setattr(ax, "_set_accessibility", change)
    monkeypatch.setattr(ax.time, "sleep", waits.append)
    with pytest.raises(Interrupted):
        with desktop.accessibility(1):
            pytest.fail("用户已操作，不能继续投递")
    assert changes == [True, False]
    assert sum(waits) <= 1 and max(waits) <= 0.2

    monkeypatch.setattr(desktop, "_watcher", None)
    with pytest.raises(ValueError, match="撤回失败"):
        with desktop.accessibility(1):
            pass
    assert changes == [True, False, True, False]


def test_mac_link_checks_default_handler_and_foreground(monkeypatch: pytest.MonkeyPatch) -> None:
    link = "vscode://openai.chatgpt/local/thread-1"
    opened = []
    desktop = ax.Windows()
    monkeypatch.setattr(ax, "_handler", lambda link: (9, "other.bundle"))
    monkeypatch.setattr(ax, "_open", lambda uri: opened.append(uri) or True)
    monkeypatch.setattr(ax, "_bundle", lambda app: "com.microsoft.VSCode")
    monkeypatch.setattr(ax, "_running", lambda process: 1)
    monkeypatch.setattr(desktop, "foreground", lambda: 1 << 32 | 2)
    assert not desktop.opens("vscode")
    with pytest.raises(ValueError):
        desktop.open_link(link)
    monkeypatch.setattr(ax, "_handler", lambda link: (9, "com.microsoft.VSCodeInsiders"))
    assert desktop.opens("vscode")
    with pytest.raises(ValueError):
        desktop.open_link(link)
    assert opened == []
    monkeypatch.setattr(ax, "_handler", lambda link: (9, "com.microsoft.VSCode"))
    desktop.open_link(link)
    assert opened == [9]


def test_mac_launcher_stops_at_changed_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ax.os, "getpid", lambda: 77)
    parents = iter([42, 42, 45, 1])
    monkeypatch.setattr(ax, "_parent", lambda process: next(parents))
    monkeypatch.setattr(ax, "_program", lambda process: f"app-{process}")
    assert ax.Windows().launched_by() == ["app-42"]
