"""macOS 的 VS Code 主窗口。各平台都用临时项目和假桌面，不碰真实会话。"""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from aichat_mcp import adapter, apps, chatbox, doctor, hosts, rounds, system
from aichat_mcp.addresses import Address, load_addresses, register
from aichat_mcp.delivery import notify
from test_conversations import CALLERS, LINKS, ME, home  # noqa: F401  # 夹具
from test_notify import FakeDesktop, finished_post


def test_project_and_heading_use_the_same_title_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """项目在末尾，前面的文件名或对话名里也可能有项目名和分隔符。"""
    for platform, title, project, heading in (
        ("darwin", "main.py — 项目", "项目", "main.py"),
        ("darwin", "项目 — 方案 - 二 — 项目 (工作区)", "项目", "项目 — 方案 - 二"),
        ("darwin", "方案 — 项目 (Workspace) — Visual Studio Code", "项目", "方案"),
        ("darwin", "方案 — 甲 — 乙 — Visual Studio Code - Insiders", "甲 — 乙", "方案"),
        ("darwin", "项目 — Visual Studio Code", "项目", ""),
        ("darwin", "项目 — 其他项目", "项目", None),
        ("darwin", "甲 — 项目 — 其他项目 — Visual Studio Code", "项目", None),
        ("darwin", "甲 - 项目 - 乙 — 其他项目", "项目", None),
        ("darwin", "main.py — 项目2", "项目", None),
        ("darwin", "main.py - 项目 - Visual Studio Code", "项目", "main.py"),
        ("win32", "main.py — 项目", "项目", None),
        ("win32", "甲 — 乙 - 项目 - Visual Studio Code [管理员]", "项目", "甲 — 乙"),
    ):
        monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform=platform))
        assert hosts.shows("vscode", title, project) == (heading is not None), (platform, title)
        assert hosts.heading("vscode", title, project) == (title if heading is None else heading), (platform, title)


def test_three_extensions_share_the_mac_main_window(repo: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """三家共用主窗口，重开后编号变化。另一个项目的标签名恰好与本项目同名。"""
    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="darwin"))
    desktop = FakeDesktop(repo.name)
    desktop.primary = "cmd"
    tab = f"方案 — 二 — {repo.name}"
    other = f"{repo.name} — 别的项目"
    desktop.open = {11: other, 12: tab}
    post = finished_post(repo, "mac-main")
    routes = (
        ("前端", "后端", "claude", "tab", "方案 — 二"),
        ("后端", "前端", "codex", "sidebar", ""),
        ("前端", "第三方", "antigravity", "sidebar", ""),
    )
    # 即使有一个窗口正好在前台，也不能替用户从两个同项目窗口里猜。
    desktop.open[13] = f"main.py — {repo.name}"
    desktop.front = 12
    for _, name, app, method, chat in routes:
        with pytest.raises(ValueError) as error:
            register(repo, name, app, method=method, caller=CALLERS[app], chat_name=chat, desktop=desktop)
        assert tab in str(error.value) and desktop.open[13] in str(error.value) and other not in str(error.value)
    assert not load_addresses(repo) and not desktop.actions

    del desktop.open[13]
    for _, name, app, method, chat in routes:
        address = register(repo, name, app, method=method, caller=CALLERS[app], chat_name=chat, desktop=desktop)
        assert (address.hwnd, address.title, address.conversation) == (12, tab, ME)

    def show_tab() -> None:
        desktop.open[22] = tab

    for sender, name, app, method, _ in routes:
        desktop.open = {21: other, 22: f"main.py — {repo.name}"}
        desktop.on_link = show_tab if method == "tab" else lambda: None
        desktop.actions.clear()
        desktop.box = ""
        result = notify(repo, sender, name, post, "核对主窗口", trigger="user", desktop=desktop)
        assert "已粘贴" in result and f"【{sender} → {name}】核对主窗口" in desktop.box
        assert desktop.actions[1:3] == ["切到22", f"打开{LINKS[app]}"]
        assert desktop.actions.count("f1") == 1  # 三家都靠命令把光标放进输入框
        assert ("cmd+l" in desktop.actions) == (app == "antigravity")
        assert desktop.actions.count(f"cmd+v「{desktop.box}」") == 1
        assert desktop.sent == desktop.stray == [] and desktop.clipboard == "用户复制的"
    assert {a.app: a.hwnd for a in load_addresses(repo).values()} == {"claude": 22, "codex": 22, "antigravity": 22}


# 以下只拼装脱敏的辅助功能样本，不连接窗口服务。
TARGET = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
MAIN = "vscode-file://vscode-app/Code/out/vs/code/electron-browser/workbench/workbench.html"


def test_mac_notify_records_enter_once(repo: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """按实际回车结果记账。已粘贴时无论读回、回车或归还是否成功都不再尝试。"""
    class Input(chatbox._BorrowedClipboard):
        checks, interval, linger_on_error = 10, 0.25, True
        cleanup_warning = ""

        def prepare(self, wait_for: system.WaitFor) -> system.Window:
            desktop.activate(12)
            return system.Window(12, desktop.open[12])

        def read_input(self, window: system.Window) -> str:
            return system.read_input(desktop, desktop, self, window)

        def press(self, *keys: str, before: Callable[[], None]) -> None:
            before()
            if keys == ("enter",):
                assert auto
                if case == "回车前打断":
                    raise system.Interrupted
            desktop.keys(*keys)

        def on_unconfirmed(self) -> None:
            raise system.UnconfirmedPaste("会话已变，不要重复通知")

    class Verified(FakeDesktop):
        def guarded_input(
            self, root: Path, address: Address, window: system.Window, user: system.UserInput, text: str,
        ) -> system.InputSession:
            assert root == repo and window.hwnd == 12 and address.conversation == ME and user is self
            return Input(self)

        def read_input(self, user: system.UserInput, clipboard: system.ClipboardLoan, window: system.Window) -> str:
            if self.box and case == "失焦且归还失败":
                self.front = 13  # 读到了正文，但最终核验时已经不在目标窗口。
            return "" if case == "无法读回" else self.box

    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="darwin"))
    for index, case in enumerate(("只预填", "成功", "回车后归还失败", "回车前打断", "无法读回", "失焦且归还失败")):
        auto = case != "只预填"
        entered = case in ("成功", "回车后归还失败")
        desktop = Verified(repo.name)
        desktop.open = {12: "test.py — " + repo.name}
        desktop.stuck = case in ("回车后归还失败", "失焦且归还失败")
        register(repo, "前端", "codex", method="sidebar", auto_send=auto, caller=CALLERS["codex"], desktop=desktop)
        post = finished_post(repo, f"verified-{index}")
        if case in ("无法读回", "失焦且归还失败"):
            with pytest.raises(ValueError, match="会话已变.*没能放回去" if desktop.stuck else "读不到.*不要重复"):
                notify(repo, "后端", "前端", post, "实测", trigger="user", desktop=desktop)
        else:
            result = notify(repo, "后端", "前端", post, "实测", trigger="user", desktop=desktop)
            assert ("已发送给前端" in result) == entered
            assert ("已粘贴" in result and "没有回车" in result) == (not entered)
            assert ("没能放回去" in result) == desktop.stuck
        state = rounds._load(repo)
        assert state["count"] == int(entered) and len(state["notices"]) == index + 1
        assert next(reversed(state["notices"].values()))["auto"] is entered
        assert desktop.actions.count("等空闲5") == 1 and not desktop.stray
        assert desktop.raw_keys == ["primary+v"] + (["enter"] if entered else [])
        assert len(desktop.sent) == int(entered) and "【后端 → 前端】实测" in (desktop.sent[0] if entered else desktop.box)


def test_mac_desktop_has_vscode_configuration() -> None:
    assert system.SYSTEMS.get("darwin") == "aichat_mcp.macos.desktop.MacDesktop"
    for suffix in ("", " - Insiders"):
        bundle = f"Visual Studio Code{suffix}.app/Contents/MacOS"
        for program in ("Code" + suffix, "Electron"):
            path = f"/Applications/{bundle}/{program}"
            assert hosts.launcher(["codex", "Code Helper (Plugin)", path]) == "vscode"
            assert hosts.launcher([f"/tmp/Other.app/Contents/MacOS/{program}", "/usr/local/bin/code"]) == ""
            assert hosts.launcher([path + " Helper", f"/tmp/Other{bundle}/{program}"]) == ""
        assert hosts.launcher([f"/tmp/{bundle}/" + ("Code" if suffix else "Code - Insiders")]) == ""
    assert hosts.setting("vscode", "windows.darwin.webview.extensions")["openai.chatgpt"]["copy"]["link"] == "codex://threads/{{conversation}}"


def test_mac_doctor_requires_the_registered_popup_or_a_unique_replacement(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """独立弹窗不走打开链接的流程，不能把兜底用的同项目窗口当成找到了。"""
    class Mac(FakeDesktop):
        platform = "darwin"

    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="darwin"))
    desktop = Mac(repo.name)
    title, main = f"旧会话 — {repo.name}", f"main.py — {repo.name}"
    address = Address("a", "后端", "claude", "window", hwnd=11, title=title, conversation=TARGET)
    for windows, found in (
        ({11: title, 12: main}, True), ({12: main, 13: title}, True),
        ({12: main}, False), ({11: f"新标题 — {repo.name}", 12: main}, False),
        ({13: title, 14: title, 12: main}, False), ({}, False),
    ):
        desktop.open = windows
        alert, line = next(doctor._role(repo, "角色 1", address, desktop))
        assert alert is not found and ("窗口找得到" if found else "窗口找不到") in line
        assert title not in line and main not in line
    assert not desktop.actions and not load_addresses(repo)

    # Windows 仍可先到项目主窗口再打开会话链接。
    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="win32"))
    windows_desktop = FakeDesktop(repo.name)
    windows_desktop.open.pop(address.hwnd)
    alert, line = next(doctor._role(repo, "角色 1", address, windows_desktop))
    assert not alert and "窗口找得到" in line


def test_mac_reports_real_paste_capabilities(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Mac(FakeDesktop):
        platform = "darwin"

    desktop = Mac(repo.name)
    addr = Address("a", "前端", "codex", "sidebar", hwnd=12, title=desktop.open[12], auto_send=True, conversation=TARGET)
    monkeypatch.setattr(adapter, "sys", SimpleNamespace(platform="darwin"))
    for target in (addr, replace(addr, app="antigravity"), replace(addr, app="claude", method="window")):
        for auto in (False, True):
            current = replace(target, auto_send=auto)
            told = chatbox.registered(current)
            assert ("自动发送开" if auto else "自动发送关") in told and "Mac 暂不能投递" not in told
            if current.own_window:
                assert "先切回" not in told and "弹窗" in told and "标题" in told and "编号" in told
            alert, line = next(doctor._role(repo, "角色 1", current, desktop))
            assert not alert and ("自动回车" if auto else "只粘贴") in line
    for missing in (replace(addr, conversation=""), replace(addr, method="window"), replace(addr, app="claude", method="tab")):
        told = chatbox.registered(missing)
        assert "Mac 暂不能投递" in told and "通知会先切回" not in told and "通知会进侧栏" not in told
        alert, line = next(doctor._role(repo, "角色 1", missing, desktop))
        assert alert and "Mac 暂不能投递" in line
        assert all(term in told and term in line for term in ("侧栏", "独立弹窗", "本地会话编号"))
    monkeypatch.setattr(adapter, "sys", SimpleNamespace(platform="win32"))
    assert "自动发送开" in chatbox.registered(addr)


def _focus(extension: str, *, query: str = "", local: str = "", outer: str = MAIN) -> hosts.WebviewFocus:
    frame = f"vscode-webview://origin/index.html?id=panel-1&extensionId={extension}"
    if local:
        frame += "&purpose=webviewView"
    return hosts.WebviewFocus(
        focused=True, enabled=True, same_window=True, role="AXTextArea",
        label="" if extension == "openai.chatgpt" else "Message input",
        classes=frozenset({"ProseMirror"}) if extension == "openai.chatgpt" else frozenset(),
        ancestors=(("jetski-frame",) if local else ()) + ("active-frame", "webview", "monaco-workbench"),
        pages=((local,) if local else ()) + (frame + query, frame, outer),
    )


def test_mac_webview_evidence_separates_the_input_from_the_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """扩展标识、网页容器编号和会话编号各有用途，空白页与其他会话也能有输入框。"""
    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="darwin"))
    evidence = hosts.WebviewEvidence
    local = "http://127.0.0.1:38080/c/"
    for app, method, focus, expected in (
        ("codex", "sidebar", _focus("openai.chatgpt", query="&session=" + TARGET), evidence.INPUT_ONLY),
        ("claude", "tab", _focus("Anthropic.claude-code"), evidence.INPUT_ONLY),
        ("claude", "tab", _focus("Anthropic.claude-code", query="&session=" + OTHER), evidence.DIFFERENT_ID),
        ("claude", "window", _focus("anthropic.claude-code", query="&session=" + TARGET, outer="about:blank"), evidence.MATCHING_ID),
        ("antigravity", "sidebar", _focus("google.google-antigravity", local=local[:-2]), evidence.INPUT_ONLY),
        ("antigravity", "sidebar", _focus("google.google-antigravity", local=local + TARGET + "?x=1#private"), evidence.MATCHING_ID),
        ("antigravity", "sidebar", _focus("google.google-antigravity", local=local + OTHER + "?id=" + TARGET), evidence.DIFFERENT_ID),
    ):
        place = apps.setting(app, "places." + method)
        result = hosts.webview_evidence(place, TARGET, focus)
        assert result is expected, (app, method)
        assert all(secret not in repr((focus, result)) for secret in (TARGET, OTHER, "private", "origin"))


def test_mac_webview_evidence_rejects_ambiguous_or_unrelated_controls(monkeypatch: pytest.MonkeyPatch) -> None:
    """拒绝看似同名的输入框、混接的两层网页、重复参数和错误窗口。"""
    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="darwin"))
    place = apps.setting("claude", "places.tab")
    good = _focus("anthropic.claude-code", query="&session=" + TARGET)
    inner, panel, _ = good.pages
    assert hosts.webview_evidence(place, TARGET, good) is hosts.WebviewEvidence.MATCHING_ID
    bad = hosts.WebviewEvidence.UNCONFIRMED
    for sample in (
        None, replace(good, focused=False), replace(good, enabled=False), replace(good, same_window=False),
        replace(good, role="AXWebArea"), replace(good, label="Find in session"), replace(good, ancestors=()),
        replace(good, ancestors=("webview", "active-frame", "monaco-workbench")),
        replace(good, pages=(inner, panel, "about:blank")), replace(good, pages=(inner, panel)),
        replace(good, pages=(inner, panel, MAIN.replace("vscode-app", "other"))),
        _focus("google.google-antigravity", local="http://localhost:8080/c/" + TARGET),
        _focus("anthropic.claude-code.other", query="&session=" + TARGET),
    ):
        assert hosts.webview_evidence(place, TARGET, sample) is bad
    for invalid in (
        inner + "&session=" + TARGET, inner + "&session=", inner + "&extensionId=other",
        inner + "&id=panel-1", inner.replace("panel-1", "panel-2"), inner.replace("origin", "other"),
        inner.replace("origin", "user@origin"), inner.replace("origin", "[broken"),
        inner.replace("index.html", "fake.html"), inner.replace(TARGET, TARGET + "%00"), inner + "\n",
    ):
        assert hosts.webview_evidence(place, TARGET, replace(good, pages=(invalid, panel, MAIN))) is bad
    for target in ("", "bad/path", TARGET + "extra"):
        assert hosts.webview_evidence(place, target, good) is bad
    for container in ("%00", "%20", "%ff", "same%2Fother"):
        pages = tuple(page.replace("panel-1", container) for page in good.pages)
        assert hosts.webview_evidence(place, TARGET, replace(good, pages=pages)) is bad
    for url in ("http://localhost.example:80/c/", "http://user@localhost:80/c/", "http://localhost:bad/c/", "file:///c/"):
        sample = _focus("google.google-antigravity", local=url + TARGET)
        assert hosts.webview_evidence(apps.setting("antigravity", "places.sidebar"), TARGET, sample) is bad
    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="win32"))
    assert hosts.webview_evidence(place, TARGET, good) is bad


def test_incomplete_focus_rules_give_no_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="darwin"))
    rules = hosts.setting("vscode", "windows.darwin.webview")
    monkeypatch.delitem(rules, "role")
    sample = _focus("anthropic.claude-code", query="&session=" + TARGET)
    assert hosts.webview_evidence(apps.setting("claude", "places.tab"), TARGET, sample) is hosts.WebviewEvidence.UNCONFIRMED


def test_other_editors_and_unverified_windows_are_not_supported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hosts, "sys", SimpleNamespace(platform="darwin"))
    editor = _focus("openai.chatgpt")
    side = apps.setting("codex", "places.sidebar")
    unknown = hosts.WebviewEvidence.UNCONFIRMED
    for other in (
        replace(editor, classes=frozenset({"monaco-editor"})),
        replace(editor, classes=frozenset({"search-widget"})),
        replace(editor, role="AXTextField", classes=frozenset({"xterm-helper-textarea"})),
        replace(editor, pages=(MAIN,)),
    ):
        assert hosts.webview_evidence(side, TARGET, other) is unknown
    assert hosts.webview_evidence(apps.setting("codex", "places.window"), TARGET, _focus("openai.chatgpt", outer="about:blank")) is unknown
    local = _focus("google.google-antigravity", local="http://localhost:8080/c/" + TARGET)
    for other in (
        replace(local, ancestors=local.ancestors[1:]),
        replace(local, pages=tuple(p.replace("&purpose=webviewView", "") for p in local.pages)),
        replace(local, pages=(local.pages[0] + "/extra", *local.pages[1:])),
    ):
        assert hosts.webview_evidence(apps.setting("antigravity", "places.sidebar"), TARGET, other) is unknown
