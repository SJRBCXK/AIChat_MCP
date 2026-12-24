"""跨平台后台命令行投递模块（``cli`` 通道）：以独立分离进程异步拉起目标 Agent CLI 处理通知。

架构与安全约束：
- 专用会话隔离：每个角色在每个目标仓库维护独立 CLI 会话，不干扰用户当前在 IDE 中打开的会话；
- 权限与审核：允许改项目文件、跑命令，由各家自带的自动审核把关；系统太旧、审核用不了时直接放行，并保留用户自己的禁止规则；
- 各家不同的参数、配置和输出格式都在 ``agents/<软件>.json``，这里不写死；
- 异步队列与防僵尸：每条通知持久化为 ``.collab/cli/*.json`` 任务及同名 ``.log`` 原始输出，
  由独立 worker（``python -P -m aichat_mcp.cli <job_path>``）执行并周期刷新心跳，整个项目一次只跑一个。
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path

from aichat_mcp import apps, i18n, rounds
from aichat_mcp.addresses import Address, load_addresses, save_session
from aichat_mcp.project import in_project_language, project_language, read_roles, read_text, state_folder, write_lock, write_text

LIMIT = 3600  # 单条后台任务的硬超时上限（秒），防止异常子进程永久驻留
POLL = 0.5  # 后台 worker 轮询子进程状态与刷新心跳的间隔（秒）
SILENT = 30  # 任务文件超过该时长（秒）无心跳更新即判定为进程异常退出，不再阻塞后续任务
KEEP = 50  # .collab/cli/ 目录保留的最近任务与原始日志数量上限
SOURCE = Path(__file__).parents[1]

WAITING, RUNNING, DONE, FAILED, STOPPED = "waiting", "running", "done", "failed", "stopped"


@dataclass(frozen=True)
class Job:
    """持久化在 ``.collab/cli/`` 中的单个后台命令行任务记录。"""

    to: str  # 接收方的角色 id
    post: str  # 关联往来帖锚点
    text: str  # 投递给目标 CLI 的完整唤醒提示文本
    sent: float  # 通知送出的时间，叫停时用来判断要不要结束
    state: str = WAITING  # 当前任务状态（排队／处理中／完成／失败／已停止）
    began: str = ""  # 实际开始执行时间（MM-DD HH:MM）
    note: str = ""  # 执行摘要或失败原因（已截断，完整日志见同名 .log 文件）


def find(app: str) -> str:
    """找命令行程序：环境变量 ``AICHAT_<软件>``、系统 ``PATH``，再到 ``cli.places`` 列的安装位置。"""
    name = apps.setting(app, "cli.program")
    if chosen := os.environ.get(f"AICHAT_{app.upper()}"):
        return chosen
    if found := shutil.which(name):
        return found
    # 刚装好命令行时，已经开着的软件还看不到新的 PATH，所以再找一遍；靠前的位置优先
    for place in apps.setting(app, "cli.places", []):
        if files := [p for p in Path.home().glob(place) if p.stem == name and p.suffix in ("", ".exe")]:
            return str(max(files, key=lambda path: path.stat().st_mtime))
    raise ValueError(i18n.tr("cli.not_found", name=name, variable=f"AICHAT_{app.upper()}"))


def unreviewed(app: str) -> bool:
    """这台电脑的 Windows 版本太旧，这家软件的自动审核用不了。"""
    needed = apps.setting(app, "cli.without_review.windows_build_below", 0)
    return sys.platform == "win32" and sys.getwindowsversion().build < needed


def deliver(repo: Path, address: Address, post: str, text: str, sent: float) -> str:
    """创建后台任务文件并异步启动独立 worker 进程，调用后立即返回不阻塞 MCP 工具。"""
    folder = state_folder(repo) / "cli"
    folder.mkdir(exist_ok=True)
    for old in sorted(folder.glob("*-*.json"))[:-KEEP]:
        old.with_suffix(".log").unlink(missing_ok=True)
        old.unlink(missing_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{address.id}.json"
    _save(path, Job(address.id, post, text, sent))
    _launch(path)
    return i18n.tr("cli.handed_over", name=address.name)


@in_project_language
def status(repo: Path) -> list[str]:
    """汇总各角色最近一条后台任务的执行状态，供 ``check`` 工具展示。"""
    latest, addresses = {}, load_addresses(repo)
    for path, job in _jobs(repo):
        latest[job.to] = (path, job)
    names = {
        WAITING: i18n.tr("cli.waiting"), RUNNING: i18n.tr("cli.running"), DONE: i18n.tr("cli.done"),
        FAILED: i18n.tr("cli.failed"), STOPPED: i18n.tr("cli.stopped"),
    }
    lines = []
    for path, job in latest.values():
        name = addresses[job.to].name if job.to in addresses else job.to
        crashed = job.state in (WAITING, RUNNING) and not _alive(path)
        state = i18n.tr("cli.crashed") if crashed else names[job.state]
        line = i18n.tr("cli.line", name=name, began=job.began or i18n.tr("cli.just_now"), state=state, post=job.post)
        note = job.note if job.state != DONE or len(job.note) <= 60 else job.note[:60] + "…"  # 细节在它发的帖子里
        lines.append(i18n.tr("cli.line_note", line=line, note=note) if note else line)
    return lines


def active(repo: Path) -> list[str]:
    """返回当前处于排队或执行中且心跳存活的任务目标角色列表。"""
    busy = {job.to for path, job in _jobs(repo) if job.state in (WAITING, RUNNING) and _alive(path)}
    return [role.name for role in read_roles(repo) if role.id in busy] if busy else []


def run(path: Path) -> None:
    """后台进程的主流程：轮到自己时跑对方的命令行，做完接着做排在后面的。

    后面的任务本来各有自己的进程，但 Codex 退出时会带走它启动的，所以不能只靠它们；谁先认领归谁做。
    """
    repo = path.parents[2]
    with i18n.speaking(project_language(repo)):
        following: Path | None = path
        while following and _run(repo, following):
            following = next((p for p, job in _jobs(repo) if p > following and job.state == WAITING), None)


def _run(repo: Path, path: Path) -> bool:
    """做一个任务；已经被别的进程认领时返回 ``False``。"""
    while not _claim(repo, path):
        if _load(path).state != WAITING:
            return False
        path.touch()
        time.sleep(POLL)
    job = _load(path)
    if job.state == STOPPED:
        return True
    try:
        state, note = _work(repo, path, job)
    except (ValueError, OSError, KeyError) as error:
        state, note = FAILED, str(error)
    _save(path, replace(job, state=state, note=" ".join(note.split())[:300]))
    return True


def _claim(repo: Path, path: Path) -> bool:
    """轮到这个任务时把它改成处理中，已经叫停就改成停止；还没轮到，或被别的进程认领了，返回 ``False``。"""
    def busy() -> bool:
        # 大家共用一个文件夹，同时跑会互相覆盖，所以整个项目一次只跑一个；后来的也可能已经先跑了
        return any(
            other != path and (job.state == RUNNING or (job.state == WAITING and other < path)) and _alive(other)
            for other, job in _jobs(repo)
        )

    if busy() and not rounds.is_stopped(repo, _load(path).sent):
        return False  # 先不加锁看一眼，免得排队时老占着锁
    with write_lock(repo):  # 查和改要在同一把锁里，不然两个进程会同时觉得轮到自己
        job = _load(path)
        stopped = rounds.is_stopped(repo, job.sent)
        if job.state != WAITING or (busy() and not stopped):
            return False
        _save(path, replace(job, state=STOPPED) if stopped else replace(job, state=RUNNING, began=f"{datetime.now():%m-%d %H:%M}"))
        return True


def _beat(repo: Path, path: Path) -> None:
    """报平安。排在后面的做完会接手，所以一起报，不然会被当成意外退出、让更晚的插队。"""
    path.touch()
    for other, job in _jobs(repo):
        if other > path and job.state == WAITING:
            with suppress(FileNotFoundError):
                os.utime(other)


def _work(repo: Path, path: Path, job: Job) -> tuple[str, str]:
    address = load_addresses(repo).get(job.to)
    if address is None or address.method != "cli":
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
            _beat(repo, path)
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
    """后台命令行用的环境变量：去掉外层 Agent 留下的，免得新会话以为自己是它的子会话。"""
    hidden = [pattern for app in apps.names() for pattern in apps.setting(app, "cli.hidden_env", [])]
    return {
        name: value for name, value in os.environ.items() if not any(fnmatchcase(name, pattern) for pattern in hidden)
    } | {rounds.BACKGROUND: "1"}


def _command(repo: Path, address: Address, session: str, text: str) -> tuple[list[str], str]:
    """照这家软件的设置，写好临时配置，拼出启动命令和标准输入。只给这次会话接上 ``aichat``，不改用户的全局配置。"""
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
    """临时配置要带上用户自己的规则时，从他的设置文件里取同名的几项，合在一起；用户的文件不动。"""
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
    """内容没变就不写，免得几个角色同时读写时冲突。"""
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or read_text(path) != text:
        write_text(path, text)


def _read_log(log: Path, app: str) -> tuple[str, str, bool]:
    """从命令行的输出里取 ``(会话编号, 最后的回话或出错原因, 是否失败)``。每行一个 JSON，用 ``cli.output`` 里第一条对得上的规则。"""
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
    """``when`` 里的每一项都对得上；值写 ``*`` 表示有这一项就行。"""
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


def _launch(path: Path) -> None:
    """以脱离父会话的方式启动后台 worker 进程，确保调用方 MCP 进程退出后任务仍继续完成。"""
    command = [sys.executable, "-P", "-m", "aichat_mcp.cli", str(path)]
    options: dict = {
        "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
        "env": os.environ | {"PYTHONPATH": str(SOURCE)},
    }
    if os.name != "nt":
        subprocess.Popen(command, start_new_session=True, **options)
        return
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **options)
    except PermissionError:  # 宿主 Job 对象禁止脱离时降级为新进程组启动
        subprocess.Popen(command, creationflags=flags, **options)


def _jobs(repo: Path) -> Iterator[tuple[Path, Job]]:
    """按文件命名时间先后遍历 ``.collab/cli/`` 中的全部任务文件。"""
    for path in sorted((repo / ".collab/cli").glob("*-*.json")):
        try:
            yield path, _load(path)
        except FileNotFoundError:  # 刚好被清理掉
            continue


def _alive(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime < SILENT
    except FileNotFoundError:
        return False


def _load(path: Path) -> Job:
    return Job(**json.loads(read_text(path)))


def _save(path: Path, job: Job) -> None:
    write_text(path, json.dumps(asdict(job), ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
