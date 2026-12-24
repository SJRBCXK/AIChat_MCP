"""各模块共用的底层：读写文件、写入锁、项目里有哪些角色。"""

import json
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

THREADS = "docs/collab/threads"
THREADS_INDEX = "docs/collab/threads.md"
ROLES_FILE = "docs/collab/roles.json"


@dataclass(frozen=True)
class Role:
    """协作的一方。路径都相对项目根目录，以 ``roles.json`` 里写的为准，几方可以共用一份。

    ``plan``、``log`` 为空表示没有自己的计划和记录（第三方用 ``docs/reviews/``）。
    """

    name: str
    agent: str
    plan: str = ""
    log: str = ""
    prefix: str = ""


def dump_roles(roles: list[Role]) -> str:
    return json.dumps([asdict(role) for role in roles], ensure_ascii=False, indent=2) + "\n"


def find_role(repo: Path, name: str) -> Role:
    path = repo / ROLES_FILE
    if not path.exists():
        raise ValueError(f"{repo} 还没有 {ROLES_FILE}，先用 init 补上，已有的文件不会动")
    roles = [Role(**item) for item in json.loads(path.read_text(encoding="utf-8"))]
    for role in roles:
        if role.name == name:
            return role
    raise ValueError(f"没有「{name}」这个角色，可用的是：{'、'.join(role.name for role in roles)}")


def read_text(path: Path) -> str:
    """读成统一的 ``\\n`` 换行。"""
    return path.read_text(encoding="utf-8-sig")


def write_text(path: Path, text: str) -> None:
    """整份写入：先写临时文件再替换，中途出错不会留下半截文件。沿用原文件的换行方式和 BOM。"""
    old = path.read_bytes() if path.exists() else b""
    data = text.replace("\n", "\r\n") if b"\r\n" in old else text
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp{os.getpid()}-{threading.get_ident()}")
    temp.write_bytes((b"\xef\xbb\xbf" if old.startswith(b"\xef\xbb\xbf") else b"") + data.encode("utf-8"))
    temp.replace(path)


def state_folder(repo: Path) -> Path:
    """本机状态放在 ``.collab/``，文件夹自带忽略规则，不进 Git。"""
    folder = repo / ".collab"
    folder.mkdir(exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    return folder


@contextmanager
def write_lock(repo: Path, timeout: float = 10) -> Iterator[None]:
    """几个 Agent 各开一个服务进程，同时写同一份文件时排队。"""
    path = state_folder(repo) / "write.lock"
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):  # Windows 上锁文件正被删除时报后一种
            try:
                if time.time() - path.stat().st_mtime > 60:  # 上次异常退出留下的
                    path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            except PermissionError:
                pass
            if time.monotonic() > deadline:
                raise ValueError(f"另一个 Agent 一直在写，{timeout:g} 秒内没等到，请稍后再试") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)
