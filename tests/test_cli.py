"""cli 送法：在后台启动命令行。用假的命令行程序，真的起进程，不联网、不花用量。"""

import json
import os
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from aichat_mcp import apps, cli, jobs, rounds, server
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.delivery import notify
from aichat_mcp.project import find_role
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
    path.write_text(path.read_text(encoding="utf-8").replace(made.placeholder, "**下一步**\n\n- 后端、前端、第三方：看"), encoding="utf-8")
    return repo


def wait(condition: Callable[[], object], seconds: float = 20) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "等太久了"
        time.sleep(0.05)


def calls(repo: Path) -> list[tuple[list[str], str]]:
    path = repo / "calls.txt"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def last_code(repo: Path) -> str:
    """最近一条通知的编号。"""
    return list(json.loads((repo / ".collab/rounds.json").read_text(encoding="utf-8"))["notices"])[-1]


def set_auto_stop(repo: Path, **settings: object) -> None:
    path = repo / "docs/collab/roles.json"
    data = json.loads(path.read_text(encoding="utf-8")) | {"auto_stop": settings}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def finished(repo: Path) -> bool:
    return not cli.active(repo)


def test_second_notice_continues_the_same_session(project: Path) -> None:
    for name, sender in (("后端", "第三方"), ("前端", "第三方"), ("第三方", "后端")):
        (project / "calls.txt").unlink(missing_ok=True)
        begun = time.monotonic()
        assert "后台" in notify(project, sender, name, "export", "第一条", trigger="user")
        notify(project, sender, name, "export", "第二条", trigger="user")
        assert time.monotonic() - begun < 5  # 不等对方做完
        wait(lambda: finished(project))
        (first, text), (second, later) = calls(project)
        # 同一角色一条一条按顺序来；第一次新开会话，第二次接着它
        assert "第一条" in text and "第二条" in later and f"你是{name}" in text
        session = load_addresses(project)[find_role(project, name).id].session
        assert session and session in second and {"resume", "--resume", "--conversation"} & set(second)
        assert not {"resume", "--resume", "--conversation"} & set(first)
    assert any("后端" in line and "完成" in line and "做完了" in line for line in cli.status(project))
    # 说得太长只留开头，截断的记号每种语言都合适
    path = max((project / ".collab/cli").glob("*-reviewer.json"))
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"note": "x" * 90}), encoding="utf-8")
    assert any(line.endswith("x…") for line in cli.status(project))


def test_failure_is_reported_with_reason(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for sender, name in (("第三方", "后端"), ("后端", "第三方")):
        notify(project, sender, name, "export", "BAD", trigger="user")
        wait(lambda: finished(project))
        line = next(line for line in cli.status(project) if line.startswith(name))
        assert "失败" in line and "额度用完" in line and ".log" in line
        assert load_addresses(project)[find_role(project, name).id].session == ""  # 没成功的会话不留着
    # 没装命令行时马上报错，不留到后台
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("AICHAT_CODEX")
    before = (project / ".collab/rounds.json").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="没找到 codex"):
        notify(project, "第三方", "前端", "export", "看下", trigger="user")
    assert (project / ".collab/rounds.json").read_text(encoding="utf-8") == before  # 没送出去的不算次数


def test_stop_ends_running_and_waiting_jobs(project: Path) -> None:
    notify(project, "第三方", "后端", "export", "SLOW", trigger="user")
    notify(project, "第三方", "前端", "export", "排在后面", trigger="user")  # 整个项目一次只跑一个
    old = last_code(project)
    beat = project / "beat.txt"
    wait(beat.exists)
    rounds.stop(project)
    wait(lambda: finished(project))
    size = beat.stat().st_size
    time.sleep(0.5)
    assert beat.stat().st_size == size  # 它启动的命令也结束了
    assert len(calls(project)) == 1 and all("已停止" in line for line in cli.status(project))
    # 被叫停的一方不能再自动往下发，用户开口才行
    with pytest.raises(ValueError, match="叫停"):
        notify(project, "前端", "后端", "export", "接着做", trigger=old)
    assert "后台" in notify(project, "后端", "前端", "export", "接着做", trigger="user")
    with pytest.raises(ValueError, match="叫停"):
        notify(project, "前端", "后端", "export", "接着做", trigger=old)  # 叫停之前的通知一直作废
    wait(lambda: finished(project))


def test_crashed_job_does_not_block_the_next(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(jobs, "launch", lambda *_: None)  # 后台进程没起来，或者半路没了
        notify(project, "第三方", "后端", "export", "第一条", trigger="user")
    (path,) = (project / ".collab/cli").glob("*-*.json")
    long_ago = time.time() - jobs.SILENT - 1
    os.utime(path, (long_ago, long_ago))
    assert "意外退出" in cli.status(project)[0]
    notify(project, "第三方", "后端", "export", "第二条", trigger="user")
    wait(lambda: finished(project))
    assert ["第二条" in text for _, text in calls(project)] == [True]


def test_next_job_does_not_depend_on_who_started_it(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Codex 退出时，会带走它启动的后台进程。排在后面的任务由前一个做完的进程接着做。"""
    with monkeypatch.context() as patch:
        patch.setattr(jobs, "launch", lambda *_: None)
        for name in ("后端", "前端", "后端"):
            notify(project, "第三方", name, "export", f"给{name}", trigger="user")
    first, *_ = sorted((project / ".collab/cli").glob("*-*.json"))
    jobs.launch(first, "aichat_mcp.cli")
    wait(lambda: finished(project))
    assert [f"你是{name}" in text for name, (_, text) in zip(("后端", "前端", "后端"), calls(project))] == [True] * 3


def test_only_one_job_runs_even_if_a_later_one_started_first(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(jobs, "launch", lambda *_: None)
        for text in ("SLOW", "没人管的", "后来的"):
            notify(project, "第三方", "后端", "export", text, trigger="user")
    slow, orphan, later = sorted((project / ".collab/cli").glob("*-*.json"))
    long_ago = time.time() - jobs.SILENT - 1
    os.utime(orphan, (long_ago, long_ago))
    # 后来的已经在跑，前面的被接手时也要等它
    cli.QUEUE.save(slow, replace(cli.QUEUE.load(slow), state=jobs.DONE))
    cli.QUEUE.save(later, replace(cli.QUEUE.load(later), state=jobs.RUNNING))
    jobs.launch(orphan, "aichat_mcp.cli")
    time.sleep(1.5)
    assert calls(project) == [] and cli.QUEUE.load(orphan).state == jobs.WAITING
    cli.QUEUE.save(later, replace(cli.QUEUE.load(later), state=jobs.DONE))
    wait(lambda: finished(project))
    assert ["没人管的" in text for _, text in calls(project)] == [True]
    # 前一个还在跑、会接着做它：显示排队，不是意外退出
    cli.QUEUE.save(slow, replace(cli.QUEUE.load(slow), state=jobs.WAITING))
    cli.QUEUE.save(orphan, replace(cli.QUEUE.load(orphan), state=jobs.WAITING))
    os.utime(orphan, (long_ago, long_ago))
    jobs.launch(slow, "aichat_mcp.cli")
    wait((project / "beat.txt").exists)
    wait(lambda: jobs.alive(orphan), 5)
    rounds.stop(project)
    wait(lambda: finished(project))
    assert [cli.QUEUE.load(path).state for path in (slow, orphan)] == [jobs.STOPPED] * 2


def test_job_is_cancelled_when_the_role_moves_to_a_window(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(jobs, "launch", lambda *_: None)
        notify(project, "第三方", "后端", "export", "看下", trigger="user")
    addresses = project / ".collab/addresses.json"
    addresses.write_text(addresses.read_text(encoding="utf-8").replace('"cli"', '"window"'), encoding="utf-8")
    (path,) = (project / ".collab/cli").glob("*-*.json")
    cli.run(path)
    assert "已停止" in cli.status(project)[0] and "改了送法" in cli.status(project)[0] and calls(project) == []


def test_odd_output_and_odd_paths(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    noise = ["[1]", "null", '{"event": "result", "result": "文字"}', '{"type": "item.completed"}', '{"type": "item.completed", "item": null}']
    cases = {
        "claude": [
            (['{"type": "result", "result": "好了", "is_error": false}'], ("", "好了", False)),
            (['{"type": "result", "result": "额度用完", "is_error": true}'], ("", "额度用完", True)),
        ],
        "codex": [
            (['{"type": "thread.started", "thread_id": "T1"}', '{"type": "item.completed", "item": {"type": "agent_message", "text": "好了"}}'],
             ("T1", "好了", False)),
            (['{"type": "turn.failed", "error": "额度用完"}'], ("", "额度用完", True)),
            # 还没开始就出错时只有这一条，算不算失败看退出码；断线重连也报这种，后面有回话就用回话
            (['{"type": "error", "message": "模型不可用"}'], ("", "模型不可用", False)),
            (['{"type": "error", "message": "正在重连 1/5"}', '{"type": "item.completed", "item": {"type": "agent_message", "text": "好了"}}'],
             ("", "好了", False)),
            (['{"type": "turn.failed", "error": {"message": "额度用完"}}'], ("", "额度用完", True)),
        ],
        "antigravity": [
            (['{"event": "result", "result": {"conversation_id": "C1", "status": "SUCCESS", "response": "好了"}}'], ("C1", "好了", False)),
            (['{"event": "result", "result": {"conversation_id": "C1", "status": "ERROR", "error": "额度用完"}}'], ("C1", "额度用完", True)),
            (['{"event": "result", "result": {"status": "CANCELLED"}}'], ("", "CANCELLED", True)),
        ],
    }
    for app, logs in cases.items():
        for lines, expected in logs:
            log.write_text("\n".join([*noise, *lines]), encoding="utf-8")
            assert cli._read_log(log, app) == expected, (app, lines)
        log.write_text("\n".join([*noise, "普通提示"]), encoding="utf-8")
        assert cli._read_log(log, app) == ("", "普通提示", False)  # 没有结果时，把最后一句普通输出告诉用户
    for path in (r"C:\Users\O'Brien\python.exe", r"C:\新 建\py.exe", "/home/o'b \"x\"/py"):
        assert tomllib.loads(f"a = {apps.toml(path)}")["a"] == path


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
    monkeypatch.setattr(jobs, "launch", lambda *_: None)
    set_auto_stop(project, limit=3)

    def relay(times: int) -> None:
        for number in range(times):
            sender, to = ("前端", "后端") if number % 2 == 0 else ("后端", "前端")
            notify(project, sender, to, "export", "继续", trigger=last_code(project))

    notify(project, "后端", "前端", "export", "开始", trigger="user")
    # 换别的角色、隔多久都接着数，只有用户开口才重新数
    monkeypatch.setattr(time, "time", lambda now=time.time(): now + 9 * 3600)
    relay(2)
    with pytest.raises(ValueError, match="自动通知了 3 次"):
        notify(project, "前端", "第三方", "export", "继续", trigger=last_code(project))
    notify(project, "第三方", "前端", "export", "继续", trigger="user")
    relay(2)
    with pytest.raises(ValueError, match="自动通知了 3 次"):
        relay(1)
    # 开关关掉就不自动停；写错了要说清楚，不能悄悄当成默认值
    set_auto_stop(project, enabled=False, limit=3)
    relay(1)
    for wrong in ({"limit": 0}, {"limit": True}, {"limit": "30"}, {"enabled": "false"}, {"limt": 5}):
        set_auto_stop(project, **wrong)
        with pytest.raises(ValueError, match="auto_stop"):
            notify(project, "后端", "前端", "export", "继续", trigger=last_code(project))


def test_who_started_is_checked(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "launch", lambda *_: None)
    notify(project, "后端", "前端", "export", "开始", trigger="user")
    code = last_code(project)
    text = json.loads(max((project / ".collab/cli").glob("*.json")).read_text(encoding="utf-8"))["text"]
    assert text.startswith(f"[aichat:{code}]") and text.endswith(f"[aichat:{code}]")
    # 编号要真送过，而且是送给自己的；不填也不行
    for sender, trigger in (("前端", "zzzzzz"), ("第三方", code), ("前端", ""), ("前端", "是用户说的")):
        with pytest.raises(ValueError, match="trigger"):
            notify(project, sender, "后端", "export", "继续", trigger=trigger)
    # 连着括号一起抄也认
    assert "后台" in notify(project, "前端", "后端", "export", "继续", trigger=f"[AIChat:{code.upper()}]")
    # 后台会话旁边没有用户，说是用户要求的不算
    tool = json.dumps(cli._command(project, load_addresses(project)["backend"], "", "x"))
    assert rounds.BACKGROUND in (project / ".collab/cli/mcp.json").read_text(encoding="utf-8") and tool
    monkeypatch.setenv(rounds.BACKGROUND, cli._environment()[rounds.BACKGROUND])
    with pytest.raises(ValueError, match="后台"):
        notify(project, "前端", "后端", "export", "继续", trigger="user")
    # 同一角色排了几条，叫停时只说一次
    notify(project, "前端", "后端", "export", "继续", trigger=code)
    assert server.stop(str(project)).count("后端") == 1


def test_only_cli_works_without_a_desktop(project: Path) -> None:
    with pytest.raises(ValueError, match="method=cli"):
        register(project, "后端", "claude")


def test_antigravity_keeps_the_users_own_rules(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """放行规则只加在这次会话里，用户自己设的禁止要留着，用户的设置文件也不能动。"""
    settings = Path.home() / ".gemini/antigravity-cli/settings.json"
    settings.parent.mkdir(parents=True)
    mine = json.dumps({"permissions": {"deny": ["command(rm)"], "allow": ["command(git)"]}, "trustedWorkspaces": ["/x"]})
    settings.write_text(mine, encoding="utf-8")
    notify(project, "后端", "第三方", "export", "看下", trigger="user")
    wait(lambda: finished(project))
    used = json.loads((project / ".collab/cli/agy/settings.json").read_text(encoding="utf-8"))
    assert used["permissions"]["deny"] == ["command(rm)"] and "command(git)" in used["permissions"]["allow"]
    assert "mcp(aichat/*)" in used["permissions"]["allow"] and "/x" in used["trustedWorkspaces"]
    assert settings.read_text(encoding="utf-8") == mine
    # 只有系统太旧、没有自动审核时，才直接放行命令
    for old in (True, False):
        monkeypatch.setattr(cli, "unreviewed", lambda app, old=old: old)
        cli._command(project, load_addresses(project)["reviewer"], "", "x")
        used = json.loads((project / ".collab/cli/agy/settings.json").read_text(encoding="utf-8"))
        assert ("command(*)" in used["permissions"]["allow"]) == old
    # 读不懂时说明原因，不能不管用户的禁止规则就启动，也不能崩掉
    for broken in ("{", "null", "[]", '{"permissions": ["command(rm)"]}', '{"trustedWorkspaces": "/x"}'):
        settings.write_text(broken, encoding="utf-8")
        with pytest.raises(ValueError, match="读不懂"):
            cli._command(project, load_addresses(project)["reviewer"], "", "x")


def test_stop_from_a_terminal(project: Path) -> None:
    env = os.environ | {"PYTHONPATH": str(jobs.SOURCE), "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", "aichat_mcp", "stop"]
    done = subprocess.run(command, cwd=project, env=env, capture_output=True, encoding="utf-8", timeout=30)
    assert "已叫停" in done.stdout and rounds.is_stopped(project, time.time() - 1), done.stderr
