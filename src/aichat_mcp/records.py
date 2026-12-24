"""new：开一条帖子、执行记录或计划事项。

时间、锚点、链接、续卷和索引由这里写好，正文位置留一行占位，由 Agent 用自己的编辑工具
换成正文，用户照样能看到 diff。
"""

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aichat_mcp.posts import Post, placeholder, read_posts
from aichat_mcp.project import THREADS, THREADS_INDEX, Role, find_role, read_text, write_lock, write_text

MAX_LINES = 3000


@dataclass(frozen=True)
class Record:
    where: str  # 文件#锚点
    placeholder: str
    reminders: tuple[str, ...] = ()


def new_post(
    repo: Path, role: str, title: str, kind: str, *,
    topic: str = "", reply_to: str = "", anchor: str = "", now: datetime | None = None,
) -> Record:
    """在当天的往来帖末尾开一帖。``reply_to`` 是上一帖的锚点，给了就沿用它的主题号。"""
    now = now or datetime.now()
    find_role(repo, role)
    _one_line(title, kind, topic, anchor)
    if not kind:
        raise ValueError("帖子要写类型 type，如 提议、回复、确认、通知、交付、复验、结项")
    with write_lock(repo):
        posts = read_posts(repo)
        previous = _find(posts, reply_to) if reply_to else None
        if previous and previous.topic:
            topic = previous.topic
        elif not topic:
            raise ValueError("要给主题号 topic（简短英文，如 export），或者用 reply_to 指明接哪一帖")
        elif not re.match(r"\d{4}-\d{2}-\d{2}-", topic) and not any(post.topic == topic for post in posts):
            topic = f"{now:%Y-%m-%d}-{topic}"
        used = {post.anchor for post in posts if post.anchor}
        if anchor in used:
            raise ValueError(f"锚点「{anchor}」已经有了，换一个")
        short_topic = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", topic)
        anchor = _free_anchor(used, anchor or f"{short_topic}-{now:%H%M%S}")

        path, text = _day_file(repo / THREADS, now, f"# {now:%Y-%m-%d} 往来\n\n格式见 `CLAUDE.md`。\n")
        is_new_file = not path.exists()
        subject = f"**主题** `{topic}`" + (f"，接 {_link(previous, path)}。" if previous else "，首帖。")
        text = text.rstrip("\n") + (
            f'\n\n<a id="{anchor}"></a>\n\n### {now:%Y-%m-%d %H:%M:%S} · {title} · {role} · {kind}\n\n'
            f"{subject}\n\n{placeholder(anchor)}\n"
        )

        index_rows = []
        if not any(post.topic == topic for post in posts):
            link = f"[{role} · {kind}](threads/{path.name}#{anchor})"
            index_rows.append(("进行中的主题", f"| `{topic}` | {_cell(title)} | 讨论中 | {link} |", f"`{topic}`"))
        if is_new_file:
            row = f"| {path.stem} | [`threads/{path.name}`](threads/{path.name}) | {_cell(title)} |"
            index_rows.append(("按天的文件", row, f"(threads/{path.name})"))
        index, reminders = _with_rows(repo / THREADS_INDEX, index_rows)
        _write_all({path: text} | index)
    return Record(f"{THREADS}/{path.name}#{anchor}", placeholder(anchor), reminders)


def new_log(repo: Path, role: str, title: str, *, anchor: str = "", now: datetime | None = None) -> Record:
    """在自己文件夹的当天执行记录末尾开一节。"""
    now = now or datetime.now()
    side = _side(repo, role)
    _one_line(title, anchor)
    with write_lock(repo):
        folder = repo / side.log
        path, text = _day_file(folder, now, f"# {now:%Y-%m-%d} {role}执行记录\n")
        is_new_file = not path.exists()
        anchor = _free_anchor(_anchors(text), anchor or f"log-{now:%H%M%S}")
        text = text.rstrip("\n") + (
            f'\n\n<a id="{anchor}"></a>\n\n## {now:%Y-%m-%d %H:%M:%S} · {title}\n\n{placeholder(anchor)}\n'
        )
        row = (None, f"| {path.stem} | [{path.name}]({path.name}) | {_cell(title)} |", f"({path.name})")
        index, reminders = _with_rows(folder / "README.md", [row] if is_new_file else [])
        _write_all({path: text} | index)
    return Record(f"{side.log}/{path.name}#{anchor}", placeholder(anchor), reminders)


def new_plan_item(repo: Path, role: str, title: str, *, now: datetime | None = None) -> Record:
    """在自己的计划主表末尾加一行，并在「详情」一节留好位置。"""
    now = now or datetime.now()
    side = _side(repo, role)
    _one_line(title)
    with write_lock(repo):
        path = repo / side.plan
        if not path.exists():
            raise ValueError(f"没有 {side.plan}")
        lines = read_text(path).splitlines()
        head = next((i for i, line in enumerate(lines) if re.match(r"\|\s*编号\s*\|", line)), None)
        if head is None:
            raise ValueError(f"{side.plan} 里没有以「编号」开头的主表")
        last = head
        while last + 1 < len(lines) and lines[last + 1].startswith("|"):
            last += 1
        cells = [line.split("|")[1] for line in lines[head + 1 : last + 1]]
        used = [int(n) for cell in cells for n in re.findall(rf"\b{side.prefix}(\d+)", cell)]
        number = f"{side.prefix}{max(used, default=0) + 1:02d}"
        anchor = _free_anchor(_anchors("\n".join(lines)), number.lower())
        row = f"| {number} | {now:%m-%d %H:%M} | {_cell(title)} | {role} | ⬜ 未开始 | — | — | — | [详情](#{anchor}) |"

        detail = next((i for i, line in enumerate(lines) if re.match(r"## .*详情", line)), None)
        if detail is None:
            raise ValueError(f"{side.plan} 里没有「详情」一节")
        end = next((i for i in range(detail + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        while not lines[end - 1].strip() or ANCHOR_LINE.match(lines[end - 1]) or lines[end - 1].strip() == "---":
            end -= 1
        section = ["", f'<a id="{anchor}"></a>', "", f"### {number} · {title}", "", placeholder(anchor)]
        # 先插靠后的，前面的行号才不会变
        for position, block in sorted([(last + 1, [row]), (end, section)], reverse=True):
            lines[position:position] = block
        write_text(path, "\n".join(lines) + "\n")
    return Record(f"{side.plan}#{anchor}", placeholder(anchor))


ANCHOR_LINE = re.compile(r'^<a id="[^"]+"></a>\s*$')


def _side(repo: Path, role: str) -> Role:
    side = find_role(repo, role)
    if not side.plan or not side.log:
        raise ValueError(f"{role}没有自己的计划和执行记录，审查材料放 docs/reviews/，往来用帖子")
    return side


def _day_file(folder: Path, now: datetime, header: str) -> tuple[Path, str]:
    """当天要写的文件和现有内容。超过 3000 行就换下一卷。"""
    volume = 1
    while True:
        path = folder / (f"{now:%Y-%m-%d}.md" if volume == 1 else f"{now:%Y-%m-%d}-{volume}.md")
        if not path.exists():
            return path, header
        text = read_text(path)
        if len(text.splitlines()) <= MAX_LINES:
            return path, text
        volume += 1


def _find(posts: list[Post], reference: str) -> Post:
    file, _, anchor = reference.rpartition("#")
    if not anchor:
        raise ValueError(f"reply_to「{reference}」里没有锚点")
    for post in reversed(posts):
        if post.anchor == anchor and Path(post.file).name == (Path(file).name or Path(post.file).name):
            return post
    raise ValueError(f"找不到锚点是「{reference}」的帖子")


def _link(post: Post, path: Path) -> str:
    parts = re.split(r"\s*·\s+", post.title)
    file = "" if Path(post.file).name == path.name else Path(post.file).name
    label = " · ".join(parts[2:]).replace("[", "\\[").replace("]", "\\]")
    return f"[{label or '上一帖'}]({file}#{post.anchor})"


def _write_all(files: dict[Path, str]) -> None:
    """全部内容都算好以后才走到这里，前面出错就一个文件都不写。"""
    for path, text in files.items():
        write_text(path, text)


def _with_rows(index: Path, rows: list[tuple[str | None, str, str]]) -> tuple[dict[Path, str], tuple[str, ...]]:
    """算出表格末尾加了行的索引，不落盘。返回（要写的文件，提醒）。

    每行是（哪一节，整行，已登记时会出现的文字）。对不上的不硬改，用提醒告诉 Agent。
    """
    if not rows:
        return {}, ()
    if not index.exists():
        return {}, (f"没有索引 {index.name}，请手动登记：{'；'.join(row for _, row, _ in rows)}",)
    lines, reminders = read_text(index).splitlines(), []
    for section, row, mark in rows:
        begin, end = _section(lines, section)
        if any(mark in line for line in lines[begin:end]):
            continue
        table = [i for i in range(begin, end) if lines[i].startswith("|")]
        if len(table) < 2:
            reminders.append(f"{index.name} 里没找到要登记的表格，请手动加上：{row}")
        elif set(lines[table[-1]]) <= set("| —"):
            lines[table[-1]] = row  # 空表的占位行
        else:
            lines.insert(table[-1] + 1, row)
    return {index: "\n".join(lines) + "\n"}, tuple(reminders)


def _section(lines: list[str], title: str | None) -> tuple[int, int]:
    if title is None:
        return 0, len(lines)
    begin = next((i for i, line in enumerate(lines) if line.strip() == f"## {title}"), len(lines))
    end = next((i for i in range(begin + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return begin, end


def _anchors(text: str) -> set[str]:
    return set(re.findall(r'id="([^"]+)"', text))


def _free_anchor(used: set[str], anchor: str) -> str:
    """重名时加序号：同一秒里可能开出两条。"""
    if re.search(r'[\s"#<>()]', anchor):
        raise ValueError(f"锚点「{anchor}」里不能有空格、引号、# 或括号")
    candidate, number = anchor, 2
    while candidate in used:
        candidate, number = f"{anchor}-{number}", number + 1
    return candidate


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _one_line(title: str, *others: str) -> None:
    if not title.strip():
        raise ValueError("标题不能为空")
    if any("\n" in text or "\r" in text for text in (title, *others)):
        raise ValueError("标题、类型、主题号和锚点都只能写一行")
