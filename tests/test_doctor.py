"""自检：说得对、不泄露隐私、什么都不写、没装 mcp 也能跑。全程用假桌面和假的用户文件夹。"""

import json
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

import pytest

import aichat_mcp
from aichat_mcp import cli, conversations, doctor, hosts, i18n, jobs, rounds, waiting
from aichat_mcp.addresses import register
from aichat_mcp.conversations import Caller
from aichat_mcp.doctor import report
from aichat_mcp.system import Seen
from test_conversations import CALLERS, ME, desktop, home  # noqa: F401  # 夹具
from test_desktop_apps import IN_CLAUDE, STORE
from test_notify import FakeDesktop

URL = "https://claude.ai/chat/0f0f-secret"


def lines(text: str, start: str) -> list[str]:
    """``start`` 开头的几行，带着有没有标 ``(!)``。"""
    return [line for line in text.splitlines() if line.removeprefix("- ").removeprefix("(!) ").startswith(start)]


def snapshot(folder: Path) -> dict[str, tuple[int, bytes]]:
    return {str(path): (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else b"") for path in folder.rglob("*")}


def test_it_says_why_a_window_is_not_recognized(repo: Path, desktop: FakeDesktop, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    window = lambda **change: Seen(**({  # noqa: E731
        "version": "1.2", "kind": "主窗口", "shown": True, "titled": True, "right_kind": True, "right_title": True
    } | change))
    behind = window(shown=False, kind="后台")
    for seen, alert, reason in (
        ([], False, "没在运行"),
        ([behind, window(titled=False)], False, "收在托盘"),
        ([behind, window(kind="新类名", right_kind=False)], True, "类名是 新类名"),
        ([behind, window(right_title=False)], True, "标题里没有"),
    ):
        desktop.others["claude"] = seen
        (line,) = lines(report(None, desktop=desktop), "Claude")
        assert reason in line and ("(!)" in line, "1.2" in line) == (alert, bool(seen)), line
        assert alert is False or "hosts/claude.json" in line
    # 认出来的：几个，其中几个是这个项目的；桌面软件的标题里没有项目名，就不说
    text = report(repo, desktop=desktop)
    assert lines(text, "VS Code") == ["- VS Code 1.2：认出 3 个窗口，其中 2 个开着这个项目"]
    desktop.apps["claude"] = {51: "x — Claude"}
    assert lines(report(repo, desktop=desktop), "Claude") == ["- Claude 1.2：认出 1 个窗口"]

    def refuse(hwnd: int) -> None:
        if hwnd == 51:
            raise ValueError

    monkeypatch.setattr(desktop, "check_privilege", refuse)
    assert ["管理员" in line for line in lines(report(repo, desktop=desktop), "Claude")] == [False, True]
    assert len(lines(report(repo, desktop=desktop), "VS Code")) == 1


def test_it_shows_how_each_app_is_found(home: Path, desktop: FakeDesktop, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(cli.shutil, "which", lambda name: str(home / name) if name == "codex" else None)
    (home / "codex").touch()
    app = lambda name: lines(report(None, desktop=desktop), name + "：")  # noqa: E731
    assert "PATH" in app("codex")[0] and "没找到命令行" in app("claude")[0] and "插件 没有" in app("claude")[0]
    program = home / ".vscode/extensions/anthropic.claude-code-2.1.9-x64/resources/native-binary/claude"
    program.parent.mkdir(parents=True)
    program.touch()
    (line,) = app("claude")
    assert "~/.vscode/extensions/anthropic.claude-code-*/resources" in line and "插件 2.1.9-x64" in line
    assert "对话存在 ~/.claude/projects；" in line and "vscode://、claude:// 有软件接" in line
    assert "vscode://、antigravity:// 有软件接" in app("antigravity")[0]  # 只用来叫出窗口的链接也查
    desktop.unknown_links = {"claude"}
    assert ["claude://" in line for line in app("claude")] == [False, True]
    # 环境变量指错了
    monkeypatch.setenv("AICHAT_CLAUDE", str(home / "没有这个"))
    text = report(None, desktop=desktop)
    assert "(!) 环境变量 AICHAT_CLAUDE" in text and "没有这个" not in text


def test_it_shows_who_is_calling(home: Path, desktop: FakeDesktop) -> None:  # noqa: F811
    def ask(caller: Caller, *launchers: str) -> str:
        desktop.launchers = list(launchers)
        return report(None, caller=caller, desktop=desktop).split("**谁在调用**")[1]

    assert "认得出" in (text := ask(CALLERS["codex"], "codex.exe", "Code.exe")) and "从 VS Code 里" in text and "(!)" not in text
    # 桌面版转了一手：规则后面是用户自己起的名字，不能写
    text = ask(Caller("local-agent-mode-张三的工具", {}, {}), STORE)
    assert "local-agent-mode-*" in text and "张三" not in text and "chat_name" in text and "(!)" not in text
    for caller, reason in (
        (Caller("codex-mcp-client", {}, {}), "meta:threadId 是空的"),
        (Caller("codex-mcp-client", {"threadId": "别处的"}, {}), "~/.codex/sessions 里没有"),
        (Caller("claude-code", {}, {"CLAUDE_CODE_SESSION_ID": ME, "CLAUDE_CODE_ENTRYPOINT": "cli"}), "made_in"),
    ):
        assert "(!)" in (text := ask(caller, "Code.exe")) and reason in text and ME not in text and "别处的" not in text
    assert "认得出" in ask(IN_CLAUDE, STORE)
    assert "认得出" not in ask(CALLERS["codex"], "Antigravity.exe")  # 从一个没有它的位置的软件里启动的，切不回去
    # 不认识的软件：名字写原文但提醒先看，太长就截断；附带的信息只写有哪几项；启动它的只写程序名
    text = ask(Caller("新软件\n" + "x" * 200, {"chatId": "秘密"}, {}), r"C:\Users\张三\new.exe", "explorer.exe")
    assert "「新软件 xxx" in text and "x" * 80 not in text and "个人信息" in text and "chatId" in text and "new.exe、explorer.exe" in text
    assert "秘密" not in text and "张三" not in text
    assert "后台" in ask(Caller("claude-code", {}, {rounds.BACKGROUND: "1"}), STORE)
    # 终端里没有调用方，这一段就没有
    assert "谁在调用" not in report(None, desktop=desktop)


def test_nothing_private_gets_out_and_nothing_is_written(repo: Path, home: Path, desktop: FakeDesktop) -> None:  # noqa: F811
    desktop.apps = {"claude": {51: "机密对话 — Claude"}, "antigravity": {61: "机密任务"}}
    desktop.launchers = [STORE]
    register(repo, "后端", "claude", method="desktop", chat_name="机密对话", chat_url=URL, desktop=desktop)
    register(repo, "前端", "codex", caller=CALLERS["codex"], method="sidebar", window="server.py", auto_send=True, desktop=desktop)
    desktop.open = {99: desktop.open[12]}  # 窗口编号变了：平时会顺手更新登记，自检不能
    before = snapshot(repo), snapshot(home)
    text = report(repo, caller=CALLERS["claude"], desktop=desktop)
    assert (snapshot(repo), snapshot(home)) == before
    assert not {part for part in ("机密", "server.py", repo.name, str(home), home.name, ME, "secret", "后端", "前端") if part in text}, text
    assert lines(text, "角色 1") == ["- 角色 1：登记在 claude desktop，走 chatbox 通道，只粘贴，窗口找得到"]
    assert lines(text, "角色 2") == ["- 角色 2：登记在 codex sidebar，走 chatbox 通道，自动回车，窗口找得到"]
    assert lines(text, "角色 3") == ["- 角色 3：还没有建联"]
    # 报错的原文里有路径，只写类型
    (repo / ".collab/addresses.json").write_text("{\n坏了", encoding="utf-8")
    text = report(repo, desktop=desktop)
    assert "addresses.json：没查成（JSONDecodeError:2）" in text and repo.name not in text and "Claude 1.2" in text
    # 还没搭好的项目，也不会顺手建文件夹
    (empty := home / "空项目").mkdir()
    assert "init" in report(empty, desktop=desktop) and list(empty.iterdir()) == []


def test_it_finds_broken_registrations(repo: Path, home: Path, desktop: FakeDesktop) -> None:  # noqa: F811
    desktop.apps, desktop.launchers = {"claude": {51: "甲 — Claude"}}, [STORE]
    register(repo, "后端", "claude", method="desktop", chat_name="甲", chat_url=URL, desktop=desktop)
    register(repo, "前端", "codex", caller=CALLERS["codex"], method="sidebar", window="server.py", desktop=desktop)
    register(repo, "第三方", "claude", method="cli", chat_name="乙")

    def role(number: int, system: FakeDesktop | None = desktop) -> list[str]:
        return lines(report(repo, desktop=system), f"角色 {number}")

    assert "background" in role(3)[0] and "会话消息" in role(3)[0] and "回车" not in role(3)[0]
    desktop.apps = {}
    assert "用链接叫出来" in role(1)[0] and "(!)" not in role(1)[0]
    desktop.open = {}
    assert "(!)" in role(2)[0] and "窗口找不到了" in role(2)[0]
    for path in home.rglob("*.jsonl"):
        path.unlink()
    assert "对话在本机找不到了" in role(2)[1] and len(role(1)) == 1  # 云端的看不出来，不能说找不到
    # 这个系统还不能切窗口
    assert "(!)" in role(1, None)[0] and "cli" in role(1, None)[0] and "(!)" not in role(3, None)[0]
    path = repo / ".collab/addresses.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"sidebar"', '"没了"'), encoding="utf-8")
    assert "重新建联" in role(2)[0]


def test_it_mentions_what_is_stuck_only_when_something_is(repo: Path, desktop: FakeDesktop, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    problems = lambda: [line for line in report(repo, desktop=desktop).splitlines() if line.startswith("- (!)")]  # noqa: E731
    assert problems() == [] and "没发现问题" in report(repo, desktop=desktop)
    rounds.record(repo, "abc234", "frontend", auto=True, by_user=True)
    cli.QUEUE.save(job := repo / ".collab/cli/1-1.json", jobs.Job("frontend", "a", "b", 1))
    waiting.QUEUE.save(notice := repo / ".collab/waiting/1-1.json", waiting.Notice("frontend", "a", "b", 1, sender="backend", code="abc234"))
    lock = repo / ".collab/write.lock"
    lock.touch()
    assert problems() == []
    old = time.time() - jobs.SILENT - 1
    for path in (job, notice, lock):
        os.utime(path, (old, old))
    roles = repo / "docs/collab/roles.json"
    roles.write_text(roles.read_text(encoding="utf-8").replace('"limit": 30', '"limit": 1'), encoding="utf-8")
    found = problems()
    assert ["次数满了" in found[0], "写入锁 31 秒" in found[1], "2 个任务" in found[2], len(found)] == [True, True, True, 3], found
    lock.unlink()
    rounds.stop(repo)
    assert any("叫停" in line for line in problems())
    rounds.record(repo, "abc235", "frontend", auto=True, by_user=True)  # 之后用户又开了口
    assert not any("叫停" in line for line in problems())
    for path in (job, notice):
        os.utime(path, (old - doctor.RECENT, old - doctor.RECENT))
    assert not any("任务" in line for line in problems())
    monkeypatch.setattr(desktop, "reachable", lambda: False)
    assert any("不能切窗口" in line for line in problems())
    monkeypatch.setattr(desktop, "locked", lambda: True)
    assert any("锁屏" in line for line in problems()) and not any("不能切窗口" in line for line in problems())


def test_it_notices_that_the_running_code_is_old(desktop: FakeDesktop, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    stale = lambda caller: "跑的还是旧的" in report(None, caller=caller, desktop=desktop)  # noqa: E731
    monkeypatch.setattr(doctor, "PACKAGE", package := tmp_path / "aichat_mcp")
    code, setting = package / "a.py", package / "agents/b.json"
    setting.parent.mkdir(parents=True)
    for changed in (code, setting):  # 设置读过一次就记住了，只改它也要重启
        for path in (code, setting):
            path.touch()
            os.utime(path, (doctor.STARTED - 9, doctor.STARTED - 9))
        assert not stale(CALLERS["codex"])
        os.utime(changed, (doctor.STARTED + 1, doctor.STARTED + 1))
        assert stale(CALLERS["codex"]) and not stale(None)  # 终端里每次都是新启动的


def test_mac_apps_are_read_from_their_packages(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(hosts, "bundles", lambda host: ["测试 Claude.app"] if host == "claude" else ["测试没装.app"] if host == "vscode" else [])
    about = home / "Applications/测试 Claude.app/Contents/Info.plist"
    about.parent.mkdir(parents=True)
    about.write_bytes(plistlib.dumps({"CFBundleShortVersionString": "3.4", "CFBundleURLTypes": [{"CFBundleURLSchemes": ["claude"]}]}))
    text = report(None)
    assert "不能切窗口粘贴" in text and "- Claude 3.4：已安装，在用户自己的应用程序文件夹" in text and home.name not in text
    assert "没有 测试没装.app" in text and "claude:// 有软件接" in text and "没有软件接 vscode://" in text
    # 别的系统没写软件包叫什么，就不说有没有
    monkeypatch.setattr(hosts, "bundles", lambda host: [])
    text = report(None)
    assert "软件接" not in text and "Claude" not in text


def test_it_runs_without_mcp(repo: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    """Mac 上可以只拷源码过去，不联网装东西。"""
    blocked = tmp_path_factory.mktemp("blocked")
    for name in ("mcp", "pydantic"):
        (blocked / f"{name}.py").write_text("raise ImportError('没装')", encoding="utf-8")
    source = Path(aichat_mcp.__file__).parents[1]
    env = os.environ | {"PYTHONPATH": os.pathsep.join([str(blocked), str(source)]), "PYTHONIOENCODING": "utf-8"}
    run = lambda *arguments: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "aichat_mcp", "doctor", *arguments], env=env, cwd=blocked, capture_output=True, encoding="utf-8", timeout=60
    )
    done = run(str(repo))
    assert done.returncode == 0 and "角色 3：还没有建联" in done.stdout, done.stderr
    assert repo.name not in done.stdout and Path.home().name not in done.stdout
    assert "登记" not in run().stdout  # 当前文件夹不是项目
    assert run(str(blocked / "没有")).returncode == 1


def test_english_output_is_plain(repo: Path, desktop: FakeDesktop) -> None:  # noqa: F811
    """英文系统的终端不一定写得出别的字。"""
    roles = repo / "docs/collab/roles.json"
    roles.write_text(json.dumps(json.loads(roles.read_text(encoding="utf-8")) | {"language": "en"}), encoding="utf-8")
    text = report(repo, caller=Caller("new", {}, {}), desktop=desktop)
    assert text.isascii() and "Role 1: not registered yet" in text and conversations.rule("claude", "new") == ""
    assert all(message.isascii() for key, message in i18n._pack("en", "messages.json").items() if key.startswith(("doctor.", "tool.doctor")))
