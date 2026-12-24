"""底层基础设施模块：负责项目角色配置加载、安全文件读写与跨进程独占写入锁。"""

import functools
import json
import os
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Concatenate

from aichat_mcp import i18n

THREADS = "docs/collab/threads"
THREADS_INDEX = "docs/collab/threads.md"
ROLES_FILE = "docs/collab/roles.json"
ROLES_VERSION = 1


@dataclass(frozen=True)
class Role:
    """协作角色定义，对应 ``docs/collab/roles.json`` 中的单个条目。

    ``plan`` 与 ``log`` 均为相对项目根目录的路径，多个角色可指向同一路径；
    二者为空字符串表示该角色不维护独立计划与执行记录（如仅负责审查归档的第三方）。
    """

    name: str
    agent: str
    plan: str = ""
    log: str = ""
    prefix: str = ""


def dump_roles(roles: list[Role], language: str) -> str:
    """``roles.json`` 的内容：格式版本、项目语言和角色。"""
    data = {"version": ROLES_VERSION, "language": language, "roles": [asdict(role) for role in roles]}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _load_roles(repo: Path) -> dict | None:
    """读 ``roles.json``；没有就返回 ``None``。最早的格式只有一个角色列表，当时只有中文。"""
    path = repo / ROLES_FILE
    if not path.exists():
        return None
    try:
        data = json.loads(read_text(path))
    except ValueError:
        data = None
    if isinstance(data, list):
        return {"version": 0, "language": "zh-CN", "roles": data}
    version = data.get("version", 0) if isinstance(data, dict) else None
    if isinstance(version, int) and version > ROLES_VERSION:
        raise ValueError(i18n.tr("project.version", file=ROLES_FILE, version=version, known=ROLES_VERSION))
    if not isinstance(data, dict) or not isinstance(version, int) or not isinstance(data.get("roles"), list):
        raise ValueError(i18n.tr("project.broken", file=ROLES_FILE))
    return data


def project_language(repo: Path) -> str:
    """项目用哪种语言；还没有 ``roles.json`` 时，用当前语言。"""
    data = _load_roles(repo)
    if data is None:
        return i18n.current()
    name = data.get("language", "zh-CN")
    if found := i18n.find_language(name):
        return found
    raise ValueError(
        i18n.tr("project.no_pack", file=ROLES_FILE, language=name, known=i18n.join(i18n.languages()))
    )


def in_project_language[R: (Path, str), **P, T](
    function: Callable[Concatenate[R, P], T],
) -> Callable[Concatenate[R, P], T]:
    """装饰器：第一个参数是项目目录的函数，说话和写文档都用那个项目的语言。"""

    @functools.wraps(function)
    def wrapped(repo: R, *args: P.args, **kwargs: P.kwargs) -> T:
        with i18n.speaking(project_language(Path(repo))):
            return function(repo, *args, **kwargs)

    return wrapped


def read_roles(repo: Path) -> list[Role]:
    """读 ``docs/collab/roles.json`` 里的全部角色，并校验计划／日志路径不得越出项目根目录。"""
    data = _load_roles(repo)
    if data is None:
        raise ValueError(i18n.tr("project.not_set_up", repo=repo, file=ROLES_FILE))
    try:
        roles = [Role(**item) for item in data["roles"]]
    except TypeError:  # 不是对象，或者字段多了、少了
        raise ValueError(i18n.tr("project.broken", file=ROLES_FILE)) from None
    for role in roles:
        for relative in filter(None, (role.plan, role.log)):
            if not (repo / relative).resolve().is_relative_to(repo.resolve()):
                raise ValueError(i18n.tr("project.outside", file=ROLES_FILE, name=role.name, path=relative))
    return roles


def find_role(repo: Path, name: str) -> Role:
    """按角色名查找配置。"""
    roles = read_roles(repo)
    for role in roles:
        if role.name == name:
            return role
    raise ValueError(i18n.tr("project.no_role", name=name, known=i18n.join(role.name for role in roles)))


def read_text(path: Path) -> str:
    """以 UTF-8（自动剥离 BOM）读取文本，并统一归一化为 ``\\n`` 换行。"""
    return _retry(lambda: path.read_text(encoding="utf-8-sig"))


def _retry[T](action: Callable[[], T]) -> T:
    """在遭遇并发访问 ``PermissionError`` 时执行短暂重试（最多 20 次，约 1 秒）。"""
    for _ in range(20):
        try:
            return action()
        except PermissionError:
            time.sleep(0.05)
    return action()


def write_text(path: Path, text: str) -> None:
    """原子覆盖写入文本文件，完整保留原文件的换行风格（CRLF/LF）与 UTF-8 BOM。

    采用「进程+线程唯一临时文件 → 原子替换」策略，防止写入中断导致文件截断。
    """
    old = _retry(path.read_bytes) if path.exists() else b""
    data = text.replace("\n", "\r\n") if b"\r\n" in old else text
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp{os.getpid()}-{threading.get_ident()}")
    temp.write_bytes((b"\xef\xbb\xbf" if old.startswith(b"\xef\xbb\xbf") else b"") + data.encode("utf-8"))
    try:
        _retry(lambda: temp.replace(path))
    finally:
        temp.unlink(missing_ok=True)


def state_folder(repo: Path) -> Path:
    """确保并返回目标仓库的本机状态目录 ``.collab/``，自动写入 ``.gitignore`` 阻止其进入 Git。"""
    folder = repo / ".collab"
    folder.mkdir(exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    return folder


@contextmanager
def write_lock(repo: Path, timeout: float = 10) -> Generator[None]:
    """基于 ``.collab/write.lock`` 的跨进程独占文件锁，串行化多 Agent 对同一项目的写操作。

    超过 60 秒未释放的锁文件视为异常退出残留并自动清理；超过 ``timeout`` 秒未获锁则抛出 ``ValueError``。
    """
    path = state_folder(repo) / "write.lock"
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):  # Windows 下并发删除瞬间可能触发 PermissionError
            try:
                if time.time() - path.stat().st_mtime > 60:  # 超过 60 秒视为异常退出残留锁
                    path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            except PermissionError:
                pass
            if time.monotonic() > deadline:
                raise ValueError(i18n.tr("project.busy", seconds=f"{timeout:g}")) from None
            time.sleep(0.05)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)
