"""跨平台后台命令行投递模块（``cli`` 通道）：以独立分离进程异步拉起目标 Agent CLI 处理通知。

架构与安全约束：
- 专用会话隔离：每个角色在每个目标仓库维护独立 CLI 会话，不干扰用户当前在 IDE 中打开的会话；
- 权限与审核：允许修改项目文件与执行命令，分别由 Claude ``auto``、Codex ``auto-review``、
  Antigravity ``auto`` 把关；低于 Windows 11 24H2 的系统上 Antigravity 无法启用自动审核，
  将在本次会话临时配置中放行终端命令并保留用户自定义的 ``deny`` 规则；
- 异步队列与防僵尸：每条通知持久化为 ``.collab/cli/*.json`` 任务及同名 ``.log`` 原始输出，
  由独立 worker（``python -P -m aichat_mcp.cli <job_path>``）按角色串行执行并周期刷新心跳。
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
from pathlib import Path

from aichat_mcp import i18n, rounds
from aichat_mcp.addresses import Address, load_addresses, save_session
from aichat_mcp.project import in_project_language, project_language, read_text, state_folder, write_text

LIMIT = 3600  # 单条后台任务的硬超时上限（秒），防止异常子进程永久驻留
POLL = 0.5  # 后台 worker 轮询子进程状态与刷新心跳的间隔（秒）
SILENT = 30  # 任务文件超过该时长（秒）无心跳更新即判定为进程异常退出，不再阻塞后续任务
KEEP = 50  # .collab/cli/ 目录保留的最近任务与原始日志数量上限
SOURCE = Path(__file__).parents[1]
# 需从子进程环境中剥离的上层 Agent 注入变量，防止新会话误继承父会话上下文
INHERITED = {
    "AI_AGENT", "CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_SESSION_ID", "CLAUDE_EFFORT", "CLAUDE_PID", "CODEX_THREAD_ID",
}  # 另在 _environment() 中按前缀统一过滤 ANTIGRAVITY_* 变量

WAITING, RUNNING, DONE, FAILED, STOPPED = "waiting", "running", "done", "failed", "stopped"


@dataclass(frozen=True)
class Job:
    """持久化在 ``.collab/cli/`` 中的单个后台命令行任务记录。"""

    to: str  # 目标接收角色标识
    post: str  # 关联往来帖锚点
    text: str  # 投递给目标 CLI 的完整唤醒提示文本
    chain: float  # 所属通知链的发起时间戳，用于响应全局叫停
    state: str = WAITING  # 当前任务状态（排队／处理中／完成／失败／已停止）
    began: str = ""  # 实际开始执行时间（MM-DD HH:MM）
    note: str = ""  # 执行摘要或失败原因（已截断，完整日志见同名 .log 文件）


def find(app: str) -> str:
    """定位指定客户端的 CLI 可执行文件路径。

    按以下优先级查找：环境变量 ``AICHAT_<APP>`` → 系统 ``PATH`` → 常见独立安装目录 → VS Code 扩展内置目录。
    """
    name = {"antigravity": "agy"}.get(app, app)
    if chosen := os.environ.get(f"AICHAT_{app.upper()}"):
        return chosen
    if found := shutil.which(name):
        return found
    # 兼容新安装 CLI 后，已运行的父进程尚未刷新系统 PATH 的场景
    places = {
        "claude": [".local/bin/claude*", ".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude*"],
        "codex": [".vscode/extensions/openai.chatgpt-*/bin/*/codex*"],
        "antigravity": [".local/bin/agy*", "AppData/Local/agy/bin/agy*", ".gemini/bin/agy*"],
    }[app]
    for place in places:  # 优先独立安装版本，其次回退至扩展内置二进制
        if files := [p for p in Path.home().glob(place) if p.stem == name and p.suffix in ("", ".exe")]:
            return str(max(files, key=lambda path: path.stat().st_mtime))
    raise ValueError(i18n.tr("cli.not_found", name=name, variable=f"AICHAT_{app.upper()}"))


def unreviewed(app: str) -> bool:
    """判断指定客户端在当前操作系统上是否无法启用自动安全审核（Windows < 11 24H2 的 Antigravity）。"""
    return app == "antigravity" and sys.platform == "win32" and sys.getwindowsversion().build < 26100


def deliver(repo: Path, address: Address, post: str, text: str, chain: float) -> str:
    """创建后台任务文件并异步启动独立 worker 进程，调用后立即返回不阻塞 MCP 工具。"""
    folder = state_folder(repo) / "cli"
    folder.mkdir(exist_ok=True)
    for old in sorted(folder.glob("*-*.json"))[:-KEEP]:
        old.with_suffix(".log").unlink(missing_ok=True)
        old.unlink(missing_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{address.name}.json"
    _save(path, Job(address.name, post, text, chain))
    _launch(path)
    return i18n.tr("cli.handed_over", name=address.name)


@in_project_language
def status(repo: Path) -> list[str]:
    """汇总各角色最近一条后台任务的执行状态，供 ``check`` 工具展示。"""
    latest = {}
    for path, job in _jobs(repo):
        latest[job.to] = (path, job)
    names = {
        WAITING: i18n.tr("cli.waiting"), RUNNING: i18n.tr("cli.running"), DONE: i18n.tr("cli.done"),
        FAILED: i18n.tr("cli.failed"), STOPPED: i18n.tr("cli.stopped"),
    }
    lines = []
    for path, job in latest.values():
        crashed = job.state in (WAITING, RUNNING) and not _alive(path)
        state = i18n.tr("cli.crashed") if crashed else names[job.state]
        line = i18n.tr("cli.line", name=job.to, began=job.began or i18n.tr("cli.just_now"), state=state, post=job.post)
        note = job.note if job.state != DONE or len(job.note) <= 60 else job.note[:60] + "…"  # 细节在它发的帖子里
        lines.append(i18n.tr("cli.line_note", line=line, note=note) if note else line)
    return lines


def active(repo: Path) -> list[str]:
    """返回当前处于排队或执行中且心跳存活的任务目标角色列表。"""
    return [job.to for path, job in _jobs(repo) if job.state in (WAITING, RUNNING) and _alive(path)]


def run(path: Path) -> None:
    """独立 worker 进程主流程：按角色串行排队、拉起目标 CLI、维护心跳与叫停监控并回写终态。"""
    repo = path.parents[2]
    with i18n.speaking(project_language(repo)):
        _run(repo, path)


def _run(repo: Path, path: Path) -> None:
    job = _load(path)
    while any(other < path and j.to == job.to and j.state in (WAITING, RUNNING) and _alive(other) for other, j in _jobs(repo)):
        if rounds.is_stopped(repo, job.chain):
            break
        path.touch()
        time.sleep(POLL)
    if rounds.is_stopped(repo, job.chain):
        _save(path, replace(job, state=STOPPED))
        return
    job = replace(job, state=RUNNING, began=f"{datetime.now():%m-%d %H:%M}")
    _save(path, job)
    try:
        state, note = _work(repo, path, job)
    except (ValueError, OSError, KeyError) as error:
        state, note = FAILED, str(error)
    _save(path, replace(job, state=state, note=" ".join(note.split())[:300]))


def _work(repo: Path, path: Path, job: Job) -> tuple[str, str]:
    address = load_addresses(repo).get(job.to)
    if address is None or address.method != "cli":
        return STOPPED, i18n.tr("cli.moved")
    session = address.session or (str(uuid.uuid4()) if address.app == "claude" else "")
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
            path.touch()
            if rounds.is_stopped(repo, job.chain):
                _kill(child)
                return STOPPED, ""
            if time.monotonic() > deadline:
                _kill(child)
                return FAILED, i18n.tr("cli.too_long", minutes=LIMIT // 60)
            time.sleep(POLL)
    found, said, failed = _read_log(log)
    if child.returncode or failed:
        hint = i18n.tr("cli.session_hint") if address.session else ""
        return FAILED, i18n.tr("cli.failed_note", reason=said or i18n.tr("cli.no_reason"), log=log.name) + hint
    if not address.session:
        save_session(repo, address, found or session)
    return DONE, said


def _environment() -> dict[str, str]:
    """构造隔离后的子进程环境变量，清除上层 Agent 注入变量以避免会话串扰。"""
    return {
        name: value for name, value in os.environ.items()
        if name not in INHERITED and not name.startswith("ANTIGRAVITY_")
    }


def _command(repo: Path, address: Address, session: str, text: str) -> tuple[list[str], str]:
    """构造目标 CLI 启动命令与标准输入载荷，并临时注入 ``aichat`` MCP 服务配置（不修改用户全局配置）。"""
    program = find(address.app)
    tool = {"command": sys.executable, "args": ["-P", "-m", "aichat_mcp"], "env": {"PYTHONPATH": str(SOURCE)}}
    folder = state_folder(repo) / "cli"
    if address.app == "claude":
        config = folder / "mcp.json"
        _write_json(config, {"mcpServers": {"aichat": tool}})
        return [
            program, "-p", "--mcp-config", str(config), "--permission-mode", "auto", "--output-format", "stream-json",
            "--verbose", "--resume" if address.session else "--session-id", session,
        ], text
    if address.app == "antigravity":
        # agy 仅读取工作区或全局 MCP 配置；通过 --add-dir 挂载 .collab/cli/agy/ 以避免污染目标项目
        extra = folder / "agy"
        _write_json(extra / ".agents/mcp_config.json", {"mcpServers": {"aichat": tool}})
        _write_json(extra / "settings.json", _antigravity_settings(repo, extra))
        # --no-server 使子命令归属当前进程树，确保调用 stop 时能够完整终止全部孙进程
        command = [
            program, "-p=", "--input-format", "stream-json", "--output-format", "stream-json", "--mode", "auto",
            "--no-server", "--add-dir", str(extra), "--settings", str(extra / "settings.json"),
        ]
        prompt = json.dumps({"event": "user", "message": {"content": text}}, ensure_ascii=False) + "\n"
        return command + (["--conversation", session] if session else []), prompt
    options = [
        "--json", "--skip-git-repo-check",
        "-c", f"mcp_servers.aichat.command={_toml(sys.executable)}",
        "-c", f"mcp_servers.aichat.args={tool['args']}",
        "-c", f"mcp_servers.aichat.env={{PYTHONPATH={_toml(str(SOURCE))}}}",
    ]
    if session:
        review = ["-c", "sandbox_mode='workspace-write'", "--approvals-reviewer", "auto-review"]
        return [program, "exec", "resume", *review, *options, session, "-"], text
    return [program, "exec", "--approve-for-me", *options, "-"], text


def _toml(text: str) -> str:
    """将字符串编码为 TOML 字面量；优先单引号以规避 Windows ``.cmd`` 包装器对双引号的解析异常。"""
    return f"'{text}'" if "'" not in text else json.dumps(text, ensure_ascii=False)


def _antigravity_settings(repo: Path, extra: Path) -> dict:
    """生成仅限本次会话的 Antigravity 临时配置，合并保留用户原有禁止规则与受信任工作区。"""
    path = Path.home() / ".gemini/antigravity-cli/settings.json"
    try:
        mine = json.loads(read_text(path)) if path.exists() else {}
    except ValueError:
        raise ValueError(i18n.tr("cli.settings_unreadable", path=path)) from None
    allow = ["mcp(aichat/*)", f"read_file({repo.as_posix()})", f"write_file({repo.as_posix()})"]
    if unreviewed("antigravity"):
        allow.append("command(*)")  # 低于 Win11 24H2 时无自动审核，非交互模式需显式放行命令
    rules = mine.get("permissions") or {}
    return {
        "permissions": rules | {"allow": [*(rules.get("allow") or []), *allow]},
        "trustedWorkspaces": [*(mine.get("trustedWorkspaces") or []), str(repo), str(extra)],
    }


def _write_json(path: Path, data: dict) -> None:
    """幂等写入共享 JSON 配置；内容未变化时跳过落盘，减少多角色并发读写冲突。"""
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or read_text(path) != text:
        write_text(path, text)


def _read_log(log: Path) -> tuple[str, str, bool]:
    """解析三家 CLI 的 JSON 事件流日志，提取 ``(会话 ID, 最终回复或错误摘要, 是否失败)``。"""
    session, said, failed, plain = "", "", False, ""
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            plain = line.strip() or plain
            continue
        if not isinstance(event, dict):
            continue
        session = event.get("thread_id") or session
        if event.get("type") == "result":  # Claude
            said, failed = event.get("result") or said, bool(event.get("is_error"))
        elif event.get("type") == "item.completed":  # Codex
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message":
                said = item.get("text", "")
        elif event.get("event") == "result" and isinstance(result := event.get("result"), dict):  # Antigravity
            session = result.get("conversation_id") or session
            failed = result.get("status") != "SUCCESS"
            said = str(result.get("error") or result.get("status")) if failed else result.get("response", "")
        elif event.get("type") == "turn.failed":
            error = event.get("error")
            said, failed = str(error.get("message") if isinstance(error, dict) else error), True
    return session, said or plain, failed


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
