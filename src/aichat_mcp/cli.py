"""跨平台后台命令行投递模块（``background`` 通道）：以独立分离进程异步拉起目标 Agent CLI 处理通知。

架构与安全约束：
- 专用会话隔离：每个角色在每个目标仓库维护独立 CLI 会话，不干扰用户当前在 IDE 中打开的会话；
- 权限与审核：允许改项目文件、跑命令，由各家自带的自动审核把关；系统太旧、审核用不了时直接放行，并保留用户自己的禁止规则；
- 各家不同的参数、配置和输出格式都在 ``agents/<软件>.json``，这里不写死；
- 异步队列：每条通知是 ``.collab/cli/`` 里的一个任务，由 ``jobs`` 排队和启动后台进程，原始输出存在同名 ``.log``；
  大家共用一个文件夹，同时跑会互相覆盖，所以整个项目一次只跑一个。
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from fnmatch import fnmatchcase
from pathlib import Path

from aichat_mcp import apps, i18n, jobs, rounds
from aichat_mcp.addresses import Address, load_addresses, save_session
from aichat_mcp.jobs import DONE, FAILED, POLL, RUNNING, SOURCE, STOPPED, WAITING, Job
from aichat_mcp.project import in_project_language, read_text, state_folder, write_text
from aichat_mcp.system import Desktop

CHANNEL = "background"  # agents/ 里的位置用这个名字指到这里
LIMIT = 3600  # 单条后台任务的硬超时上限（秒），防止异常子进程永久驻留
QUEUE = jobs.Queue("cli", lambda path: jobs.launch(path, "aichat_mcp.cli"), Job)


def find(app: str) -> str:
    """解析并返回目标软件 CLI 可执行文件路径。"""
    return search(app)[0]


def search(app: str) -> tuple[str, str]:
    """按环境变量 ``AICHAT_<软件>``、系统 ``PATH`` 及 ``cli.places`` 顺序查找 CLI，返回 ``(可执行路径, 来源标签)``。"""
    name = apps.setting(app, "cli.program")
    if chosen := os.environ.get(f"AICHAT_{app.upper()}"):
        return chosen, f"AICHAT_{app.upper()}"
    if found := shutil.which(name):
        return found, "PATH"
    # 刚装好命令行时，已经开着的软件还看不到新的 PATH，所以再找一遍；靠前的位置优先
    for place in apps.setting(app, "cli.places", []):
        if files := [p for p in Path.home().glob(place) if p.stem == name and p.suffix in ("", ".exe")]:
            return str(max(files, key=lambda path: path.stat().st_mtime)), f"~/{place}"
    raise ValueError(i18n.tr("cli.not_found", name=name, variable=f"AICHAT_{app.upper()}"))


def unreviewed(app: str) -> bool:
    """判断当前 Windows 构建号是否低于该软件 CLI 自动审核功能的最低要求。"""
    needed = apps.setting(app, "cli.without_review.windows_build_below", 0)
    return sys.platform == "win32" and sys.getwindowsversion().build < needed


def registered(address: Address) -> str:
    review = i18n.tr("register.unreviewed") if unreviewed(address.app) else i18n.tr("register.reviewed")
    return i18n.tr("register.done_cli", name=address.name, app=address.app, time=address.registered_at, review=review)


def send(
    repo: Path, address: Address, post: str, text: str, *, record: Callable[..., None], desktop: Desktop | None
) -> str:
    """创建后台任务文件并异步启动独立 worker 进程，调用后立即返回不阻塞 MCP 工具。"""
    find(address.app)  # 没装命令行就在这里报错，不算次数
    sent = time.time()
    record(auto=True)
    QUEUE.add(repo, Job(address.id, post, text, sent))
    return i18n.tr("cli.handed_over", name=address.name)


@in_project_language
def status(repo: Path) -> list[str]:
    """汇总各角色最近一条后台任务的执行状态，供 ``check`` 工具展示。"""
    latest, addresses = {}, load_addresses(repo)
    for path, job in QUEUE.jobs(repo):
        latest[job.to] = (path, job)
    names = {
        WAITING: i18n.tr("cli.waiting"), RUNNING: i18n.tr("cli.running"), DONE: i18n.tr("cli.done"),
        FAILED: i18n.tr("cli.failed"), STOPPED: i18n.tr("cli.stopped"),
    }
    lines = []
    for path, job in latest.values():
        name = addresses[job.to].name if job.to in addresses else job.to
        crashed = job.state in (WAITING, RUNNING) and not jobs.alive(path)
        state = i18n.tr("cli.crashed") if crashed else names[job.state]
        line = i18n.tr("cli.line", name=name, began=job.began or i18n.tr("cli.just_now"), state=state, post=job.post)
        note = job.note if job.state != DONE or len(job.note) <= 60 else job.note[:60] + "…"  # 细节在它发的帖子里
        lines.append(i18n.tr("cli.line_note", line=line, note=note) if note else line)
    return lines


def active(repo: Path) -> list[str]:
    """返回当前存在排队中或运行中后台 CLI 任务的角色显示名列表。"""
    return QUEUE.active(repo)


def run(path: Path) -> None:
    """独立后台 worker 进程入口，消费指定任务文件及其后续排队任务。"""
    QUEUE.run(path, _work)


def _work(repo: Path, path: Path, job: Job) -> tuple[str, str]:
    address = load_addresses(repo).get(job.to)
    if address is None or address.place.get("channel") != CHANNEL:
        return STOPPED, i18n.tr("cli.moved")
    session = address.session or (str(uuid.uuid4()) if apps.setting(address.app, "cli.choose_session_id") else "")
    log = path.with_suffix(".log")
    command, prompt = _command(repo, address, session, job.text)
    with log.open("wb") as output:
        child = subprocess.Popen(
            command, cwd=repo, env=_environment(), stdin=subprocess.PIPE, stdout=output,
            stderr=subprocess.STDOUT, start_new_session=os.name != "nt",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert child.stdin
        try:
            with child.stdin:
                child.stdin.write(prompt.encode("utf-8"))
        except OSError:
            pass  # 它一启动就退出了，原因在日志里
        deadline = time.monotonic() + LIMIT
        while child.poll() is None:
            QUEUE.beat(repo, path)
            if rounds.is_stopped(repo, job.sent):
                _kill(child)
                return STOPPED, ""
            if time.monotonic() > deadline:
                _kill(child)
                return FAILED, i18n.tr("cli.too_long", minutes=LIMIT // 60)
            time.sleep(POLL)
    found, said, failed = _read_log(log, address.app)
    if child.returncode or failed:
        hint = i18n.tr("cli.session_hint") if address.session else ""
        return FAILED, i18n.tr("cli.failed_note", reason=said or i18n.tr("cli.no_reason"), log=log.name) + hint
    if not address.session:
        save_session(repo, address, found or session)
    return DONE, said


def _environment() -> dict[str, str]:
    """构造隔离的 CLI 子进程环境变量：剥离外层 Agent 嵌套标记并注入 ``AICHAT_BACKGROUND=1``。"""
    hidden = [pattern for app in apps.names() for pattern in apps.setting(app, "cli.hidden_env", [])]
    return {
        name: value for name, value in os.environ.items() if not any(fnmatchcase(name, pattern) for pattern in hidden)
    } | {rounds.BACKGROUND: "1"}


def _command(repo: Path, address: Address, session: str, text: str) -> tuple[list[str], str]:
    """按软件配置生成临时 MCP 配置文件并拼装 CLI 启动参数与标准输入，不修改用户全局配置。"""
    settings = apps.setting(address.app, "cli")
    arguments, environment = ["-P", "-m", "aichat_mcp"], {"PYTHONPATH": str(SOURCE), rounds.BACKGROUND: "1"}
    values = {
        "text": text, "session": session, "repo": str(repo), "folder": state_folder(repo) / "cli",
        "python": sys.executable, "arguments": arguments, "environment": environment,
        "tool": {"command": sys.executable, "args": arguments, "env": environment},
    }
    files = settings.get("files", {})
    if unreviewed(address.app):
        files = apps.merge(files, settings["without_review"]["files"])
    for name, file in files.items():
        _write_json(values["folder"] / name, _with_mine(file.get("based_on"), apps.fill(file["content"], values)))
    given = apps.fill(settings["input"], values)
    return (
        [find(address.app), *apps.fill(settings["again" if address.session else "first"], values)],
        given if isinstance(given, str) else json.dumps(given, ensure_ascii=False) + "\n",
    )


def _with_mine(based_on: str | None, content: dict) -> dict:
    """按需将用户本机配置文件中的同名字段合入临时配置（保留用户原文件只读不动）。"""
    if not based_on:
        return content
    path = Path.home() / based_on
    try:
        mine = json.loads(read_text(path)) if path.exists() else {}
        if not isinstance(mine, dict):
            raise ValueError(path)
        return {key: apps.merge(mine.get(key), item) for key, item in content.items()}
    except ValueError:
        raise ValueError(i18n.tr("cli.settings_unreadable", path=path)) from None


def _write_json(path: Path, data: dict) -> None:
    """内容发生变化时才原子落盘，减少多角色并发启动时的磁盘写入竞争。"""
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or read_text(path) != text:
        write_text(path, text)


def _read_log(log: Path, app: str) -> tuple[str, str, bool]:
    """按 ``cli.output`` 规则逐行解析 JSON Lines 日志，提取 ``(会话 ID, 最终摘要或错误原因, 是否失败)``。"""
    session, said, failed, plain = "", "", False, ""
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            plain = line.strip() or plain
            continue
        rule = next((rule for rule in apps.setting(app, "cli.output", []) if _matches(event, rule["when"])), {})
        session = apps.look_up(event, rule.get("session", "")) or session
        said = next((str(found) for key in rule.get("said", []) if (found := apps.look_up(event, key))), said)
        failed = rule.get("failed", failed)
    return session, said or plain, failed


def _matches(event: object, when: dict) -> bool:
    """校验日志事件是否满足 ``when`` 中的全部键值条件（``*`` 表示有这一项就行，空文字也算）。"""
    found = {key: apps.look_up(event, key) for key in when}
    return all(found[key] is not None if value == "*" else found[key] == value for key, value in when.items())


def _kill(child: subprocess.Popen) -> None:
    """强制终止 CLI 子进程及其派生出的整棵子进程树，最多等待 10 秒回收句柄。"""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    else:
        with suppress(ProcessLookupError):  # 进程在发送信号前已自行退出
            os.killpg(child.pid, signal.SIGKILL)
    with suppress(subprocess.TimeoutExpired):
        child.wait(10)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
