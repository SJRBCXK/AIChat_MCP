"""通用本地任务队列模块：负责任务文件持久化、串行／按角色排队认领、心跳保活与独立后台进程拉起。

``cli`` 与 ``waiting`` 各自维护 ``.collab/`` 下的独立队列目录，互不阻塞；任务文件超过 ``SILENT`` 秒未刷新
即视为执行进程异常退出，不再阻塞后续任务。
"""

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path

from aichat_mcp import i18n, rounds
from aichat_mcp.project import project_language, read_roles, read_text, state_folder, write_lock, write_text

POLL = 0.5  # 轮询队列状态与叫停标记的间隔（秒）
SILENT = 30  # 心跳静默超时阈值（秒），超过即判定执行进程已异常退出
KEEP = 50  # 每条队列保留的最近任务文件上限
SOURCE = Path(__file__).parents[1]

WAITING, RUNNING, DONE, FAILED, STOPPED = "waiting", "running", "done", "failed", "stopped"


@dataclass(frozen=True)
class Job:
    """持久化至 JSON 文件的单个后台任务记录。"""

    to: str  # 接收方角色 id
    post: str  # 关联往来帖锚点
    text: str  # 通知正文
    sent: float  # 入队时间戳，用于与全局叫停时间比对
    state: str = WAITING  # 状态：waiting / running / done / failed / stopped
    began: str = ""  # 开始执行时间（MM-DD HH:MM）
    note: str = ""  # 完成摘要或失败原因


@dataclass(frozen=True)
class Queue[J: Job]:
    """基于本地目录的文件持久化任务队列。"""

    folder: str  # ``.collab/`` 下的子目录名
    start: Callable[[Path], None]  # 非阻塞任务启动器，调用后须立即返回
    kind: type[J]  # 任务反序列化目标数据类
    by_role: bool = False  # True 时按接收角色独立排队；False 时全项目全局串行

    def add(self, repo: Path, job: J) -> None:
        """写入新任务文件、按上限裁剪旧记录并触发执行器。"""
        folder = state_folder(repo) / self.folder
        folder.mkdir(exist_ok=True)
        for old in sorted(folder.glob("*-*.json"))[:-KEEP]:
            old.with_suffix(".log").unlink(missing_ok=True)
            old.unlink(missing_ok=True)
        path = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{job.to}.json"
        self.save(path, job)
        self.start(path)

    def jobs(self, repo: Path) -> Iterator[tuple[Path, J]]:
        """按文件名（时间先后）遍历队列中的所有任务文件。"""
        for path in sorted((repo / ".collab" / self.folder).glob("*-*.json")):
            try:
                yield path, self.load(path)
            except FileNotFoundError:  # 遍历期间可能已被裁剪清理
                continue

    def unfinished(self, repo: Path) -> list[tuple[Path, J]]:
        """返回仍处于排队或运行状态且心跳存活的任务列表。"""
        return [(path, job) for path, job in self.jobs(repo) if job.state in (WAITING, RUNNING) and alive(path)]

    def active(self, repo: Path) -> list[str]:
        """返回当前存在未完成存活任务的接收角色显示名列表。"""
        busy = {job.to for _, job in self.unfinished(repo)}
        return [role.name for role in read_roles(repo) if role.id in busy] if busy else []

    def run(self, path: Path, work: Callable[[Path, Path, J], tuple[str, str]]) -> None:
        """认领并执行指定任务；全项目串行模式下，完成后顺次接管排在后面的待执行任务。

        部分客户端退出时会连带终止其派生的后续 worker，因此在全局串行队列中由当前存活进程接力消费。
        """
        repo = path.parents[2]
        with i18n.speaking(project_language(repo)):
            following: Path | None = path
            while following and self._run(repo, following, work):
                following = next(self._behind(repo, following), None)

    def beat(self, repo: Path, path: Path) -> None:
        """更新当前任务及全局串行队列中后续等待任务的修改时间作为心跳，防止后续任务被误判失联。"""
        path.touch()
        for other in self._behind(repo, path):
            with suppress(FileNotFoundError):
                os.utime(other)

    @contextmanager
    def beating(self, repo: Path, path: Path) -> Generator[None]:
        """在耗时阻塞操作期间启动后台保活线程，定期刷新任务心跳。"""
        done = threading.Event()

        def keep() -> None:
            while not done.wait(SILENT / 6):
                with suppress(OSError):  # 并发写入瞬间忽略，待下一周期补刷
                    self.beat(repo, path)

        helper = threading.Thread(target=keep, daemon=True)
        helper.start()
        try:
            yield
        finally:
            done.set()
            helper.join()

    def load(self, path: Path) -> J:
        return self.kind(**json.loads(read_text(path)))

    def save(self, path: Path, job: J) -> None:
        write_text(path, json.dumps(asdict(job), ensure_ascii=False, indent=2) + "\n")

    def _behind(self, repo: Path, path: Path) -> Iterator[Path]:
        """返回全局串行队列中位于 ``path`` 之后的等待任务；按角色队列不跨进程接管。"""
        return (other for other, job in self.jobs(repo) if not self.by_role and other > path and job.state == WAITING)

    def _in_line(self, job: J, other: J) -> bool:
        return not self.by_role or job.to == other.to

    def _run(self, repo: Path, path: Path, work: Callable[[Path, Path, J], tuple[str, str]]) -> bool:
        """等待轮次并执行单个任务；若已被其他 worker 认领则返回 ``False``。"""
        while not self._claim(repo, path):
            if self.load(path).state != WAITING:
                return False
            path.touch()
            time.sleep(POLL)
        job = self.load(path)
        if job.state == STOPPED:
            return True
        try:
            state, note = work(repo, path, job)
        except (ValueError, OSError, KeyError) as error:
            state, note = FAILED, str(error)
        self.save(path, replace(job, state=state, note=" ".join(note.split())[:300]))
        return True

    def _claim(self, repo: Path, path: Path) -> bool:
        """在 ``write_lock`` 内原子检查队列顺序并认领任务（或标记已叫停）；尚未轮到或已被认领返回 ``False``。"""
        def busy() -> bool:
            # 后入队任务若已先行运行，同样须等待其结束
            mine = self.load(path)
            return any(
                other != path and (job.state == RUNNING or other < path) and self._in_line(job, mine)
                for other, job in self.unfinished(repo)
            )

        if busy() and not rounds.is_stopped(repo, self.load(path).sent):
            return False  # 无锁预检，避免排队轮询频繁争抢写锁
        with write_lock(repo):  # 锁内二次检查并落盘，防多进程同时认领
            job = self.load(path)
            stopped = rounds.is_stopped(repo, job.sent)
            if job.state != WAITING or (busy() and not stopped):
                return False
            self.save(
                path, replace(job, state=STOPPED) if stopped else replace(job, state=RUNNING, began=f"{datetime.now():%m-%d %H:%M}")
            )
            return True


def alive(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime < SILENT
    except FileNotFoundError:
        return False


def launch(path: Path, module: str) -> None:
    """以独立分离进程启动 ``module`` 执行指定任务；宿主软件退出后子进程仍可继续运行。"""
    command = [sys.executable, "-P", "-m", module, str(path)]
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
    except PermissionError:  # 宿主作业对象禁止脱离时，回退为随宿主生命周期运行
        subprocess.Popen(command, creationflags=flags, **options)
