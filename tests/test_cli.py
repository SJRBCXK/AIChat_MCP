"""cli 送法：在后台启动命令行。用假的命令行程序，真的起进程，不联网、不花用量。"""

import json
import os
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from aichat_mcp import cli, rounds, server
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.delivery import notify
from aichat_mcp.records import new_post

# 假程序把收到的参数和通知记到 calls.txt，再照三家的格式输出。通知里有 SLOW 就一直不结束，有 BAD 就报错
FAKE = '''
import json, pathlib, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")  # 三家命令行都输出 UTF-8，不跟着系统的编码变
text = sys.stdin.buffer.read().decode("utf-8")
agy = "--input-format" in sys.argv
if agy:
    text = json.loads(text)["message"]["content"]
with open("calls.txt", "a", encoding="utf-8") as calls:
    calls.write(json.dumps([sys.argv[1:], text], ensure_ascii=False) + "\\n")
if "SLOW" in text:
    # 孙进程不断写文件，用来确认叫停时连它一起结束
    beat = "import time\\nwhile True: open('beat.txt', 'a').write('.'); time.sleep(0.05)"
    subprocess.Popen([sys.executable, "-c", beat]).wait()
print("一行不是 JSON 的提示")
if agy:
    result = {"status": "ERROR", "error": "额度用完"} if "BAD" in text else {"status": "SUCCESS", "response": "做完了"}
    print(json.dumps({"event": "result", "result": {"conversation_id": "talk-1"} | result}))
elif "-p" in sys.argv:
    print(json.dumps({"type": "result", "result": "额度用完" if "BAD" in text else "做完了", "is_error": "BAD" in text}))
else:
    print(json.dumps({"type": "thread.started", "thread_id": "thread-1"}))
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "做完了"}}))
'''


@pytest.fixture
def project(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    program = repo.parent / "fake.py"
    program.write_text(FAKE, encoding="utf-8")
    if os.name == "nt":
        launcher = repo.parent / "fake.cmd"
        launcher.write_text(f'@"{sys.executable}" "{program}" %*\n', encoding="mbcs")
    else:
        launcher = repo.parent / "fake.sh"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{program}" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
    for variable in ("HOME", "USERPROFILE"):  # 不读真实用户的设置，后台进程也一样
        monkeypatch.setenv(variable, str(repo.parent))
    for name, app in (("后端", "claude"), ("前端", "codex"), ("第三方", "antigravity")):
        monkeypatch.setenv(f"AICHAT_{app.upper()}", str(launcher))
        register(repo, name, app, method="cli")
    made = new_post(repo, "后端", "导出", "交付", topic="export", anchor="export", now=datetime(2026, 12, 24, 12))
    path = repo / made.where.split("#")[0]
    path.write_text(path.read_text(encoding="utf-8").replace(made.placeholder, "正文"), encoding="utf-8")
    return repo


def wait(condition: Callable[[], object], seconds: float = 20) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "等太久了"
        time.sleep(0.05)


def calls(repo: Path) -> list[tuple[list[str], str]]:
    path = repo / "calls.txt"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def finished(repo: Path) -> bool:
    return not cli.active(repo)


def test_second_notice_continues_the_same_session(project: Path) -> None:
    for name, sender in (("后端", "第三方"), ("前端", "第三方"), ("第三方", "后端")):
        (project / "calls.txt").unlink(missing_ok=True)
        begun = time.monotonic()
        assert "后台" in notify(project, sender, name, "export", "第一条", user_asked=True)
        notify(project, sender, name, "export", "第二条", user_asked=True)
        assert time.monotonic() - begun < 5  # 不等对方做完
        wait(lambda: finished(project))
        (first, text), (second, later) = calls(project)
        # 同一角色一条一条按顺序来；第一次新开会话，第二次接着它
        assert "第一条" in text and "第二条" in later and f"你是{name}" in text
        session = load_addresses(project)[name].session
        assert session and session in second and {"resume", "--resume", "--conversation"} & set(second)
        assert not {"resume", "--resume", "--conversation"} & set(first)
    assert any("后端" in line and "完成" in line and "做完了" in line for line in cli.status(project))
    # 说得太长只留开头，截断的记号每种语言都合适
    path = max((project / ".collab/cli").glob("*-第三方.json"))
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"note": "x" * 90}), encoding="utf-8")
    assert any(line.endswith("x…") for line in cli.status(project))


def test_failure_is_reported_with_reason(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for sender, name in (("第三方", "后端"), ("后端", "第三方")):
        notify(project, sender, name, "export", "BAD", user_asked=True)
        wait(lambda: finished(project))
        line = next(line for line in cli.status(project) if line.startswith(name))
        assert "失败" in line and "额度用完" in line and ".log" in line
        assert load_addresses(project)[name].session == ""  # 没成功的会话不留着
    # 没装命令行时马上报错，不留到后台
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("AICHAT_CODEX")
    before = (project / ".collab/rounds.json").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="没找到 codex"):
        notify(project, "第三方", "前端", "export", "看下", user_asked=True)
    assert (project / ".collab/rounds.json").read_text(encoding="utf-8") == before  # 没送出去的不算次数


def test_stop_ends_running_and_waiting_jobs(project: Path) -> None:
    notify(project, "第三方", "后端", "export", "SLOW", user_asked=True)
    notify(project, "第三方", "后端", "export", "排在后面", user_asked=True)
    beat = project / "beat.txt"
    wait(beat.exists)
    rounds.stop(project)
    wait(lambda: finished(project))
    size = beat.stat().st_size
    time.sleep(0.5)
    assert beat.stat().st_size == size  # 它启动的命令也结束了
    assert len(calls(project)) == 1 and "已停止" in cli.status(project)[0]
    # 被叫停的一方不能再自动往下发，用户开口才行
    with pytest.raises(ValueError, match="叫停"):
        notify(project, "后端", "前端", "export", "接着做")
    assert "后台" in notify(project, "后端", "前端", "export", "接着做", user_asked=True)
    wait(lambda: finished(project))


def test_crashed_job_does_not_block_the_next(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(cli, "_launch", lambda path: None)  # 后台进程没起来，或者半路没了
        notify(project, "第三方", "后端", "export", "第一条", user_asked=True)
    (path,) = (project / ".collab/cli").glob("*-*.json")
    long_ago = time.time() - cli.SILENT - 1
    os.utime(path, (long_ago, long_ago))
    assert "意外退出" in cli.status(project)[0]
    notify(project, "第三方", "后端", "export", "第二条", user_asked=True)
    wait(lambda: finished(project))
    assert ["第二条" in text for _, text in calls(project)] == [True]


def test_job_is_cancelled_when_the_role_moves_to_a_window(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(cli, "_launch", lambda path: None)
        notify(project, "第三方", "后端", "export", "看下", user_asked=True)
    addresses = project / ".collab/addresses.json"
    addresses.write_text(addresses.read_text(encoding="utf-8").replace('"cli"', '"window"'), encoding="utf-8")
    (path,) = (project / ".collab/cli").glob("*-*.json")
    cli.run(path)
    assert "已停止" in cli.status(project)[0] and "改了送法" in cli.status(project)[0] and calls(project) == []


def test_odd_output_and_odd_paths(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    odd = ['{"event": "result", "result": "文字"}', '{"type": "item.completed"}', '{"type": "item.completed", "item": null}',
           '{"type": "turn.failed", "error": "额度用完"}', "[1]", "普通提示"]
    log.write_text("\n".join(odd), encoding="utf-8")
    assert cli._read_log(log) == ("", "额度用完", True)
    for path in (r"C:\Users\O'Brien\python.exe", r"C:\新 建\py.exe", "/home/o'b \"x\"/py"):
        assert tomllib.loads(f"a = {cli._toml(path)}")["a"] == path


def test_agent_environment_is_not_passed_on(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTIGRAVITY_CONVERSATION_ID", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"):
        monkeypatch.setenv(name, "外层会话")
    monkeypatch.setenv("CODEX_HOME", "用户自己设的")
    environment = cli._environment()
    assert "外层会话" not in environment.values() and environment["CODEX_HOME"] == "用户自己设的"


def test_user_is_told_when_nothing_reviews_commands(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for old, words in ((True, "直接放行终端命令"), (False, "审核")):
        monkeypatch.setattr(cli, "unreviewed", lambda app, old=old: old and app == "antigravity")
        assert words in server.register(str(project), "第三方", "antigravity", method="cli")
        assert "直接放行" not in server.register(str(project), "后端", "claude", method="cli")


def test_automatic_notices_stop_at_the_limit(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "_launch", lambda path: None)
    sender, to = "后端", "前端"
    notify(project, sender, to, "export", "开始", user_asked=True)
    for _ in range(rounds.MAX_ROUNDS - 1):
        sender, to = to, sender
        notify(project, sender, to, "export", "继续")
    with pytest.raises(ValueError, match="连续自动通知"):
        notify(project, to, sender, "export", "继续")
    notify(project, to, sender, "export", "继续", user_asked=True)  # 用户开口就重新数
    notify(project, sender, to, "export", "继续")


def test_only_cli_works_without_a_desktop(project: Path) -> None:
    with pytest.raises(ValueError, match="method=cli"):
        register(project, "后端-2", "claude")


def test_antigravity_keeps_the_users_own_rules(project: Path) -> None:
    """放行规则只加在这次会话里，用户自己设的禁止要留着，用户的设置文件也不能动。"""
    settings = Path.home() / ".gemini/antigravity-cli/settings.json"
    settings.parent.mkdir(parents=True)
    mine = json.dumps({"permissions": {"deny": ["command(rm)"], "allow": ["command(git)"]}, "trustedWorkspaces": ["/x"]})
    settings.write_text(mine, encoding="utf-8")
    notify(project, "后端", "第三方", "export", "看下", user_asked=True)
    wait(lambda: finished(project))
    used = json.loads((project / ".collab/cli/agy/settings.json").read_text(encoding="utf-8"))
    assert used["permissions"]["deny"] == ["command(rm)"] and "command(git)" in used["permissions"]["allow"]
    assert "mcp(aichat/*)" in used["permissions"]["allow"] and "/x" in used["trustedWorkspaces"]
    assert settings.read_text(encoding="utf-8") == mine


def test_stop_from_a_terminal(project: Path) -> None:
    env = os.environ | {"PYTHONPATH": str(cli.SOURCE), "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", "aichat_mcp", "stop"]
    done = subprocess.run(command, cwd=project, env=env, capture_output=True, encoding="utf-8", timeout=30)
    assert "已叫停" in done.stdout and rounds.is_stopped(project, time.time() - 1), done.stderr
