"""用 Codex 自带的 ``codex queue`` 往已有会话排一条消息，不用切窗口。

属于命令行送法，暂时没有接上，也没有实测。
"""

import shutil
import subprocess
from pathlib import Path


def find_codex() -> str:
    """先找 PATH，再找 VS Code 扩展里带的那份，有几个版本时用最新的。"""
    if found := shutil.which("codex"):
        return found
    bundled = (Path.home() / ".vscode/extensions").glob("openai.chatgpt-*/bin/*/codex.exe")
    newest = max(bundled, key=lambda path: path.stat().st_mtime, default=None)
    if newest is None:
        raise ValueError("没找到 codex 命令")
    return str(newest)


def queue_message(session: str, text: str, repo: Path) -> None:
    command = [find_codex(), "queue", "--thread", session, "--message", text]
    try:
        # stdin 是 MCP 的通信管道，不能让子进程继承
        done = subprocess.run(
            command, cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
            text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise ValueError("codex queue 30 秒没有返回，不确定有没有送到，请用户看一眼那边") from None
    if done.returncode:
        raise ValueError(f"codex queue 没有成功：{(done.stderr or done.stdout).strip()[:300]}")
