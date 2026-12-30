"""通知路由层：按登记的位置挑通道。加通道、加位置都不用改 notify，挑好以后不会偷偷换。"""

import ast
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from aichat_mcp import addresses, apps, chatbox, cli, jobs, rounds, router, server, system
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.delivery import notify
from test_apps import fresh_settings, post, use_folder  # noqa: F401  # 夹具
from test_notify import FakeDesktop


def test_a_new_channel_needs_no_change_in_notify(
    repo: Path, post: str, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    """一条新通道加一份配置就能登记、能送，不需要桌面。"""
    folder = tmp_path_factory.mktemp("agents")
    (folder / "pigeon.json").write_text(json.dumps({"places": {"roof": {"channel": "pigeon", "colour": "white"}}}), encoding="utf-8")
    use_folder(monkeypatch, folder)
    sent = []

    def send(repo: Path, address: addresses.Address, post: str, text: str, *, record, desktop) -> str:
        assert rounds._load(repo)["count"] == len(sent)  # 什么时候算次数由通道定，路由和 notify 不会替它先记
        record(auto=True)
        sent.append((address.place["colour"], post, text))
        return "放飞了"

    pigeon = router.Channel(send, lambda address: f"{address.name}住在{address.method}", background=True)
    monkeypatch.setitem(router.CHANNELS, "pigeon", pigeon)
    assert server.register(str(repo), "前端", "pigeon") == "前端住在roof"
    assert "放飞了" in notify(repo, "后端", "前端", post, "看下", trigger="user")
    [(colour, about, text)] = sent
    assert (colour, about) == ("white", post) and "【后端 → 前端】看下" in text and "后台命令行叫醒" in text
    assert rounds._load(repo)["count"] == 1


def test_a_blocked_channel_is_never_swapped(repo: Path, post: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """登记的那条送不了就停下说明，不改走别的，也不算次数。"""
    desktop = FakeDesktop(repo.name)
    launched = []
    monkeypatch.setattr(jobs, "launch", lambda path, _: launched.append(path))
    monkeypatch.setattr(cli, "find", lambda app: app)
    register(repo, "前端", "codex", window="server.py", auto_send=True, desktop=desktop)
    with pytest.raises(ValueError, match="只支持 Windows"):
        notify(repo, "后端", "前端", post, "看下", trigger="user")
    desktop.focused = False  # 已经开始送，中途失败也不换
    with pytest.raises(ValueError, match="没进输入框"):
        notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert rounds._load(repo)["count"] == 0 and len(rounds._load(repo)["notices"]) == 1  # 贴过了，编号要记，次数不算
    desktop.open = {}
    with pytest.raises(ValueError, match="重新建联"):
        notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert launched == [] and len(rounds._load(repo)["notices"]) == 1

    def missing(app: str) -> str:
        raise ValueError("没装")

    monkeypatch.setattr(cli, "find", missing)
    desktop.open = {11: f"写工具 - {repo.name}"}
    desktop.actions.clear()
    assert register(repo, "前端", "codex", method="cli").auto_send  # 没有输入框，不用等谁按回车
    with pytest.raises(ValueError, match="没装"):
        notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert desktop.actions == launched == [] and len(rounds._load(repo)["notices"]) == 1

    # 设置里去掉了这个位置，或者写了没有的通道：请用户重新建联，不猜
    folder = repo / "settings"
    shutil.copytree(apps.FOLDER, folder)
    settings = json.loads((folder / "codex.json").read_text(encoding="utf-8"))
    for places in ({"window": settings["places"]["window"]}, {"cli": {"channel": "没有的"}}):
        (folder / "codex.json").write_text(json.dumps(settings | {"places": places}), encoding="utf-8")
        use_folder(monkeypatch, folder)
        with pytest.raises(ValueError, match="前端.*重新建联"):
            notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert desktop.actions == launched == []


def test_places_are_told_apart_by_their_settings(repo: Path, post: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """位置叫什么都行：独不独占窗口、要不要先找输入框，只看设置里怎么写。对方是另一款软件时，查的是对方的设置。"""
    folder = repo / "settings"
    folder.mkdir()
    own = {"channel": "chatbox", "host": "vscode", "own_window": True, "titled": True}
    shared = {"channel": "chatbox", "host": "vscode", "command": "找输入框", "then": ["ctrl", "l"]}
    (folder / "one.json").write_text(json.dumps({"places": {"here": own}}), encoding="utf-8")
    (folder / "two.json").write_text(json.dumps({"places": {"here": shared}}), encoding="utf-8")
    use_folder(monkeypatch, folder)
    desktop = FakeDesktop(repo.name)
    desktop.primary = "cmd"  # 设置里写明 ctrl 的，在 Mac 上也还是 Control
    register(repo, "后端", "one", window="写工具", desktop=desktop)
    assert register(repo, "前端", "two", desktop=desktop).hwnd == 12  # 后端独占的窗口不用考虑
    monkeypatch.setattr(system, "current", lambda: desktop)
    assert "请提醒用户" in server.register(str(repo), "第三方", "two")  # 不独占的可以共用，但会进当时开着的那个对话
    assert load_addresses(repo)["reviewer"].hwnd == 12
    assert "请提醒用户" not in server.register(str(repo), "后端", "one", window="写工具")
    with pytest.raises(ValueError, match="已经登记"):
        register(repo, "第三方", "one", window="server.py", desktop=desktop)
    notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert "cmd+v「>找输入框」" in desktop.actions and "ctrl+l" in desktop.actions
    switch = desktop.activate

    def changed(hwnd: int) -> None:
        switch(hwnd)
        desktop.open[hwnd] = f"别的文件.py - {repo.name}"

    desktop.activate, desktop.box = changed, ""  # type: ignore[method-assign]
    assert "已粘贴" in notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)  # 共用的窗口，标题变了不要紧
    desktop.activate = switch  # type: ignore[method-assign]
    desktop.actions.clear()
    desktop.box = ""
    notify(repo, "前端", "后端", post, "看下", trigger="user", desktop=desktop)
    assert "f1" not in desktop.actions


def test_a_new_system_is_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """加一个系统只要登记一行；没登记的系统没有桌面，不报错。"""
    monkeypatch.setattr(system, "SYSTEMS", {sys.platform: "types.SimpleNamespace"})
    assert isinstance(system.current(), SimpleNamespace)
    monkeypatch.setattr(system, "SYSTEMS", {})
    assert system.current() is None


def test_code_does_not_branch_on_place_names() -> None:
    """window、tab、sidebar、desktop、cli 是 agents/ 里起的名字，代码不能拿它们来判断。"""
    names = {name for app in apps.names() for name in apps.setting(app, "places")}
    assert {"window", "tab", "sidebar", "desktop", "cli"} <= names
    for path in apps.FOLDER.parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Compare | ast.Subscript | ast.match_case):
                used = {part.value for part in ast.walk(node) if isinstance(part, ast.Constant) and isinstance(part.value, str)}
                assert not used & names, f"{path.name}:{getattr(node, 'lineno', '')}"


def test_every_place_has_a_channel() -> None:
    for app in apps.names():
        for name, place in apps.setting(app, "places").items():
            assert set(place) <= {"channel", "host", "own_window", "titled", "command", "then", "open", "leave", "made_in", "running", "linked",
                                  "search"}, (app, name)
            assert place["channel"] in router.CHANNELS, (app, name)
            if linked := place.get("linked"):  # 云端的对话只能靠标题核对
                assert set(linked) == {"url", "open", "find"} and place["titled"], (app, name)
                assert all(linked[key].count("{{conversation}}") == 1 for key in ("url", "open")), (app, name)
            if search := place.get("search"):  # 按名字搜到的，只能靠标题核对
                assert set(search) == {"keys", "wake"} and place["titled"] and "open" not in place, (app, name)
            if running := place.get("running"):  # 不核对名字就会认错对话
                assert set(running) == {"files", "id", "match"} and "{{chat}}" in running["match"].values(), (app, name)
            assert ("host" in place) == (router.CHANNELS[place["channel"]].send is chatbox.send), (app, name)  # 有宿主才要找窗口
            # 标题看不出是哪个对话、也没写怎么找输入框的，只能靠链接把光标带过去
            assert {"command", "open", "then"} & set(place) or place["channel"] == cli.CHANNEL, (app, name)
            assert "titled" in place or "own_window" not in place, (app, name)  # 独占的窗口标题就是对话名
