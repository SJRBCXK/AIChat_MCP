"""读往来帖，以及 check：看别人发了哪些我没看过的帖子。"""

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from aichat_mcp.project import THREADS, find_role, read_text, write_lock, write_text

HEADING = re.compile(r"^### \d{4}-\d{2}-\d{2}(?: \d{2}:\d{2}(?::\d{2})?)?\s*·\s")
ANCHOR = re.compile(r'^<a id="([^"]+)"></a>\s*$')
FIRST_TIME = 10


@dataclass(frozen=True)
class Post:
    file: str
    title: str
    author: str
    anchor: str
    topic: str
    start: int
    end: int
    next_step: str
    pending: bool  # 用 new 开了帖，正文还没写
    repeat: int  # 同一文件里第几次出现这个标题

    @property
    def key(self) -> str:
        return f"{Path(self.file).name}|{self.title}|{self.repeat}"

    @property
    def where(self) -> str:
        return f"{self.file}:{self.start}-{self.end}"


def placeholder(anchor: str) -> str:
    return f"（待写：{anchor}）"


def thread_files(repo: Path) -> list[Path]:
    """按日期和卷号排好的往来帖文件。"""
    files = [p for p in (repo / THREADS).glob("*.md") if re.fullmatch(r"\d{4}-\d{2}-\d{2}(-\d+)?", p.stem)]
    return sorted(files, key=lambda p: [int(part) for part in p.stem.split("-")])


def read_posts(repo: Path) -> list[Post]:
    """按时间顺序读出全部帖子。"""
    return [post for path in thread_files(repo) for post in _posts_in(path, path.relative_to(repo).as_posix())]


def _posts_in(path: Path, file: str) -> list[Post]:
    lines = read_text(path).splitlines()
    starts, in_code = [], False
    for number, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_code = not in_code
        elif not in_code and HEADING.match(line):
            starts.append(number)

    posts, repeats = [], Counter()
    for start, limit in zip(starts, [*starts[1:], len(lines)]):
        end = limit
        # 帖子末尾的空行、分隔线，还有属于下一帖的锚点，都不算这一帖
        while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].strip() == "---" or (limit < len(lines) and ANCHOR.match(lines[end - 1]))):
            end -= 1
        title = lines[start][4:].strip()
        inline = re.search(r"\s*\{#([^}]+)\}$", title)
        if inline:
            title = title[: inline.start()]
        repeats[title] += 1
        parts = re.split(r"\s*·\s+", title)  # 「（D05）· 前端」这种点前没空格的也要认
        body = lines[start + 1 : end]
        anchor = _anchor_above(lines, start) or (inline[1] if inline else "")
        topic = next((m[1] for line in body if (m := re.match(r"\*\*主题\*\*\s*`([^`]+)`", line))), "")
        posts.append(Post(
            file=file, title=title, author=parts[2] if len(parts) > 2 else "", anchor=anchor, topic=topic,
            start=start + 1, end=end, next_step=_next_step(body),
            pending=bool(anchor) and placeholder(anchor) in body, repeat=repeats[title],
        ))
    return posts


def _anchor_above(lines: list[str], start: int) -> str:
    for line in reversed(lines[:start]):
        if line.strip():
            match = ANCHOR.match(line)
            return match[1] if match else ""
    return ""


def _next_step(body: list[str]) -> str:
    for number, line in enumerate(body):
        if line.startswith("**下一步**"):
            return "\n".join(x for x in body[number:] if x.strip())
    return ""


def drafts(repo: Path, role: str) -> list[Post]:
    """``role`` 用 new 开了头、正文还没写的帖子。"""
    return [post for post in read_posts(repo) if post.pending and post.author.startswith(role)]


def check(repo: Path, role: str, *, mark_read: bool = True) -> list[Post]:
    """别人发的、``role`` 还没看过的帖子。第一次用时只给最近 10 帖，更早的算看过。"""
    find_role(repo, role)
    posts = [post for post in read_posts(repo) if not post.pending]
    # 作者认不出来也照样列出，宁可多看不漏
    others = [post for post in posts if not post.author.startswith(role)]
    path = repo / ".collab" / f"seen-{role}.json"
    if path.exists():
        seen = set(json.loads(path.read_text(encoding="utf-8")))
        new = [post for post in others if post.key not in seen]
    else:
        new = others[-FIRST_TIME:]
    if mark_read:
        with write_lock(repo):
            write_text(path, json.dumps([post.key for post in posts], ensure_ascii=False, indent=0) + "\n")
    return new
