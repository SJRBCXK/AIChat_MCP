"""往来帖解析与未读查询模块（``check``）：从 Markdown 原文提取结构化帖子并按角色追踪已读状态。"""

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from aichat_mcp import i18n
from aichat_mcp.project import THREADS, Role, find_role, in_project_language, read_roles, read_text, write_lock, write_text

HEADING = re.compile(r"^### \d{4}-\d{2}-\d{2}(?: \d{2}:\d{2}(?::\d{2})?)?\s*·\s")
ANCHOR = re.compile(r'^<a id="([^"]+)"></a>\s*$')
FIRST_TIME = 10


@dataclass(frozen=True)
class Post:
    """从往来帖 Markdown 中解析出的一条帖子元数据（只读投影）。"""

    file: str  # 相对项目根目录的 POSIX 路径，如 docs/collab/threads/2026-12-24.md
    title: str  # 去掉前缀 ### 与尾部 {#...} 后的标题正文
    author: str  # 标题第三段署名，如 后端、前端、第三方
    anchor: str  # 显式锚点（优先标题上方 <a id="...">，其次标题尾 {#...}）
    topic: str  # 从正文 **主题** 行提取的主题号
    start: int  # 1-based 起始行号（每次扫描实时计算）
    end: int  # 1-based 结束行号（不含末尾空行、分隔线及下一帖锚点）
    next_step: str  # 从 **下一步** 起截取的待办提示
    pending: bool  # 用 new 开了帖、整行占位尚未替换为正文
    repeat: int  # 同一文件里第几次出现这个标题（用于区分同日重名帖）

    @property
    def key(self) -> str:
        """稳定的跨扫描标识：不依赖易变的行号或内容指纹，防止格式化旧帖引发误报。"""
        return f"{Path(self.file).name}|{self.title}|{self.repeat}"

    @property
    def where(self) -> str:
        """供 Agent 精准定位读取的 ``文件:起止行号`` 字符串。"""
        return f"{self.file}:{self.start}-{self.end}"


def placeholder(anchor: str) -> str:
    """生成与指定锚点绑定的单行待写占位，供 ``new`` 写入与 ``check`` 识别未写完草稿。"""
    return i18n.word("post.pending", anchor=anchor)


def thread_files(repo: Path) -> list[Path]:
    """按日期、电脑与续卷号升序枚举目标仓库中的全部往来帖文件。"""
    return [path for *_, path in sorted(_thread_files(repo))]


def _thread_files(repo: Path) -> list[tuple[str, str, int, Path]]:
    """``(日期, 电脑, 第几卷, 文件)``，文件名如 ``2026-12-29.md``、``2026-12-29-2.md``、``2026-12-29-mac.md``、``2026-12-29-mac-2.md``。"""
    names = ((path, re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:-([a-z][a-z0-9]*))?(?:-(\d+))?", path.stem)) for path in (repo / THREADS).glob("*.md"))
    return [(name[1], name[2] or "", int(name[3] or 1), path) for path, name in names if name]


def read_posts(repo: Path) -> list[Post]:
    """按时间先后顺序解析并返回目标仓库中的全部往来帖。

    几台电脑同一天的帖子分在几个文件里，按标题里的时间排在一起；同一台电脑的保持文件里的顺序，没写时间的跟着上一帖。
    """
    found, latest = [], {}
    for day, machine, _, path in sorted(_thread_files(repo)):
        for post in _posts_in(path, path.relative_to(repo).as_posix()):
            time = re.match(rf"{day} (\d\d:\d\d(:\d\d)?)", post.title)
            latest[day, machine] = max(latest.get((day, machine), ""), time[1] if time else "")
            found.append((day, latest[day, machine], post))
    return [post for *_, post in sorted(found, key=lambda item: item[:2])]


def _posts_in(path: Path, file: str) -> list[Post]:
    lines = read_text(path).splitlines()
    starts, in_code = [], False
    for number, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_code = not in_code
        elif not in_code and HEADING.match(line):
            starts.append(number)

    posts, repeats = [], Counter()
    topic_line = re.compile(i18n.label("post.topic").pattern + "`([^`]+)`", re.IGNORECASE)
    for start, limit in zip(starts, [*starts[1:], len(lines)]):
        end = limit
        # 剥离帖子末尾的空行、分隔线以及归属下一帖的锚点标记
        while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].strip() == "---" or (limit < len(lines) and ANCHOR.match(lines[end - 1]))):
            end -= 1
        title = lines[start][4:].strip()
        inline = re.search(r"\s*\{#([^}]+)\}$", title)
        if inline:
            title = title[: inline.start()]
        repeats[title] += 1
        parts = re.split(r"\s*·\s+", title)  # 兼容中点前无空格的标题写法，如「（D05）· 前端」
        body = lines[start + 1 : end]
        anchor = _anchor_above(lines, start) or (inline[1] if inline else "")
        topic = next((m[1] for line in body if (m := topic_line.match(line))), "")
        posts.append(Post(
            file=file, title=title, author=parts[2] if len(parts) > 2 else "", anchor=anchor, topic=topic,
            start=start + 1, end=end, next_step=_next_step(body),
            pending=bool(anchor) and any(line in body for line in i18n.every("post.pending", anchor=anchor)), repeat=repeats[title],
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
        if i18n.label("post.next").match(line):
            return "\n".join(x for x in body[number:] if x.strip())
    return ""


def _writer(roles: list[Role], author: str) -> Role | None:
    """这个署名是哪个角色：能对上几个就取最长的，所以「后端」不会认领「后端-测试」的帖子。

    名字后面只能接括号、空格这类分隔，兼容「第三方（代用户定稿）」，又不会把「DevOps」当成「Dev」。
    """
    found = [
        (len(name), role) for role in roles for name in (role.name, role.id)
        if re.match(rf"{re.escape(name)}(?![\w-])", author)
    ]
    return max(found, key=lambda pair: pair[0])[1] if found else None


def asks(roles: list[Role], next_step: str, role: Role) -> bool:
    """「下一步」里有没有写要 ``role`` 做事：一行一个角色，如「- 第三方：复验」，合写「后端、第三方（有空时）：」也认。

    冒号前只能是角色名，免得把「第三方 暂无：见上」当成要它做事。名字从长的开始认，名字里有分隔符的也不会被拆开。
    """
    names = "|".join(re.escape(name) for name in sorted({name for r in roles for name in (r.name, r.id)}, key=len, reverse=True))
    between = r"(?:\s*[、，,/／&和]\s*|\s+and\s+)"
    for line in next_step.splitlines():
        if label := i18n.label("post.next").match(line):
            line = line[label.end():]
        line = re.sub(r"^[\s+-]*(\d+[.)]\s*)?", "", re.sub(r"[*`]", "", line))
        if head := re.match(r"((?:[^:：（(]|[（(][^）)]*[）)])+)[:：]", line):
            plain = re.sub(rf"({names})|\s*[（(][^）)]*[）)]", lambda found: found[1] or "", head[1], flags=re.IGNORECASE)  # 去掉括号说明
            asked = re.findall(rf"(?:^|{between})({names})(?=$|{between})", plain.strip(), re.IGNORECASE)
            if {name.casefold() for name in asked} & {role.name.casefold(), role.id.casefold()}:
                return True
    return False


def drafts(repo: Path, role: str) -> list[Post]:
    """查询指定角色已通过 ``new`` 创建骨架、但尚未替换占位的草稿帖子。"""
    me, roles = find_role(repo, role), read_roles(repo)
    return [post for post in read_posts(repo) if post.pending and _writer(roles, post.author) == me]


@in_project_language
def has_read(repo: Path, role_id: str, anchor: str) -> bool:
    """这一方用 ``check`` 看过这篇帖子没有。"""
    path = repo / ".collab" / f"seen-{role_id}.json"
    seen = set(json.loads(read_text(path))) if path.exists() else set()
    return any(post.anchor == anchor and post.key in seen for post in read_posts(repo))


def check(repo: Path, role: str, *, mark_read: bool = True) -> list[Post]:
    """查询其他角色发布且指定角色尚未阅读的往来帖。

    首次查询且本地无已读记录时，默认返回其他角色最近 10 条帖子，更早记录视作已读；
    传入 ``mark_read=False`` 可执行只读预览，不更新 ``.collab/seen-<id>.json``。
    """
    me, roles = find_role(repo, role), read_roles(repo)
    posts = [post for post in read_posts(repo) if not post.pending]
    # 无法识别署名的帖子同样保留列出，避免遗漏手工帖
    others = [post for post in posts if _writer(roles, post.author) != me]
    path = repo / ".collab" / f"seen-{me.id}.json"
    if path.exists():
        seen = set(json.loads(read_text(path)))
        new = [post for post in others if post.key not in seen]
    else:
        new = others[-FIRST_TIME:]
    if mark_read:
        with write_lock(repo):
            write_text(path, json.dumps([post.key for post in posts], ensure_ascii=False, indent=0) + "\n")
    return new
