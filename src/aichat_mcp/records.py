"""协作文档记录生成模块（``new``）：负责往来帖、按日执行记录与计划主表事项的骨架落盘。

设计原则：统一由工具负责时间戳、锚点去重、跨天相对链接、3000 行自动续卷与索引更新，
正文位置保留单行占位文本，交由 Agent 使用原生编辑工具替换，以保留完整的 IDE diff。
"""

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aichat_mcp import i18n
from aichat_mcp.posts import Post, placeholder, read_posts
from aichat_mcp.project import THREADS, THREADS_INDEX, Role, find_role, in_project_language, read_text, write_lock, write_text

MAX_LINES = 3000
TYPES = (
    "type.proposal", "type.reply", "type.confirmation", "type.notice", "type.delivery", "type.passed", "type.changes", "type.closing",
)
COLUMNS = (
    "plan.id", "plan.raised", "plan.item", "plan.owner", "plan.turn", "plan.status", "plan.order", "plan.finished",
    "plan.progress", "plan.source",
)


@dataclass(frozen=True)
class Record:
    """``new`` 写入骨架后的定位返回值，指引 Agent 用原生编辑替换占位行。"""

    where: str  # 相对路径#锚点
    placeholder: str  # 待替换为正文的整行占位文本
    reminders: tuple[str, ...] = ()  # 索引缺失或结构对不上时的温和提示


@in_project_language
def new_post(
    repo: Path, role: str, title: str, kind: str, *,
    topic: str = "", reply_to: str = "", anchor: str = "", now: datetime | None = None,
) -> Record:
    """在当天的往来帖末尾开一帖（超 3000 行自动续卷），并同步登记主题与按日索引。

    加 ``write_lock`` 后先在内存中算清帖子内容与索引更新，校验全部通过后再整份原子落盘；
    ``reply_to`` 给上一帖锚点时自动沿用其主题号并生成跨天相对链接。
    角色写了 ``machine`` 时，写进那台电脑自己的文件，锚点也带上它，合并后不会撞名。
    """
    now = now or datetime.now()
    side = find_role(repo, role)
    role = side.name
    _one_line(title, kind, topic, anchor)
    kind = _type(kind)
    with write_lock(repo):
        posts = read_posts(repo)
        previous = _find(posts, reply_to) if reply_to else None
        if previous and previous.topic:
            topic = previous.topic
        elif not topic:
            raise ValueError(i18n.tr("record.no_topic"))
        elif not re.match(r"\d{4}-\d{2}-\d{2}-", topic) and not any(post.topic == topic for post in posts):
            topic = f"{now:%Y-%m-%d}-{topic}"
        used = {post.anchor for post in posts if post.anchor}
        ending = f"-{side.machine}" if side.machine else ""
        if anchor and anchor.removesuffix(ending) + ending in used:
            raise ValueError(i18n.tr("record.anchor_taken", anchor=anchor))
        short_topic = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", topic)
        anchor = _free_anchor(used, (anchor or f"{short_topic}-{now:%H%M%S}").removesuffix(ending) + ending)

        path, text = _day_file(repo / THREADS, now, _title("post.day_title", now) + f"\n{i18n.word('post.day_note')}\n", ending)
        is_new_file = not path.exists()
        subject = f"**{i18n.word('post.topic')}** `{topic}`" + (
            i18n.word("post.follows", link=_link(previous, path)) if previous else i18n.word("post.is_first")
        )
        text = text.rstrip("\n") + (
            f'\n\n<a id="{anchor}"></a>\n\n### {now:%Y-%m-%d %H:%M:%S} · {title} · {role} · {kind}\n\n'
            f"{subject}\n\n{placeholder(anchor)}\n"
        )

        index_rows = []
        if not any(post.topic == topic for post in posts):
            link = f"[{role} · {kind}](threads/{path.name}#{anchor})"
            row = f"| `{topic}` | {cell(title)} | {i18n.word('index.discussing')} | {link} |"
            index_rows.append(("index.open", row, f"`{topic}`"))
        if is_new_file:
            row = f"| {path.stem} | [`threads/{path.name}`](threads/{path.name}) | {cell(title)} |"
            index_rows.append(("index.days", row, f"(threads/{path.name})"))
        index, reminders = _with_rows(repo / THREADS_INDEX, index_rows)
        _write_all({path: text} | index)
    return Record(f"{THREADS}/{path.name}#{anchor}", placeholder(anchor), reminders)


@in_project_language
def new_log(repo: Path, role: str, title: str, *, anchor: str = "", now: datetime | None = None) -> Record:
    """在指定角色对应的当日执行记录文件末尾追加一节骨架，并按需登记至目录索引。"""
    now = now or datetime.now()
    side = _side(repo, role)
    _one_line(title, anchor)
    with write_lock(repo):
        folder = repo / side.log
        path, text = _day_file(folder, now, _title("log.day_title", now, role=side.name))
        is_new_file = not path.exists()
        anchor = _free_anchor(_anchors(text), anchor or f"log-{now:%H%M%S}")
        text = text.rstrip("\n") + (
            f'\n\n<a id="{anchor}"></a>\n\n## {now:%Y-%m-%d %H:%M:%S} · {title}\n\n{placeholder(anchor)}\n'
        )
        row = (None, f"| {path.stem} | [{path.name}]({path.name}) | {cell(title)} |", f"({path.name})")
        index, reminders = _with_rows(folder / "README.md", [row] if is_new_file else [])
        _write_all({path: text} | index)
    return Record(f"{side.log}/{path.name}#{anchor}", placeholder(anchor), reminders)


@in_project_language
def new_plan_item(repo: Path, role: str, title: str, *, now: datetime | None = None) -> Record:
    """在指定角色的计划主表末尾追加新事项（自动顺延稳定编号），并在「详情」一节预留锚点区块。"""
    now = now or datetime.now()
    side = _side(repo, role)
    _one_line(title)
    with write_lock(repo):
        path = repo / side.plan
        if not path.exists():
            raise ValueError(i18n.tr("record.no_plan", file=side.plan))
        lines = read_text(path).splitlines()
        table_head = re.compile(rf"\|\s*{i18n.pattern('plan.id')}\s*\|", re.IGNORECASE)
        head = next((i for i, line in enumerate(lines) if table_head.match(line)), None)
        if head is None:
            raise ValueError(i18n.tr("record.no_table", file=side.plan, column=i18n.word("plan.id")))
        last = head
        while last + 1 < len(lines) and lines[last + 1].startswith("|"):
            last += 1
        cells = [line.split("|")[1] for line in lines[head + 1 : last + 1]]
        used = [int(n) for cell in cells for n in re.findall(rf"\b{side.prefix}(\d+)", cell)]
        number = f"{side.prefix}{max(used, default=0) + 1:02d}"
        anchor = _free_anchor(_anchors("\n".join(lines)), number.lower())
        todo, link = i18n.word("plan.todo"), i18n.word("plan.details_link")
        values = {
            "plan.id": number, "plan.raised": f"{now:%m-%d %H:%M}", "plan.item": cell(title), "plan.owner": side.name,
            "plan.turn": side.name, "plan.status": todo, "plan.source": f"[{link}](#{anchor})",
        }
        row = f"| {' | '.join(values.get(key, '—') for key in column_keys(lines[head]))} |"

        # 标题要整行对上，免得把「架构详情」这样的别的节当成它
        heading = re.compile(rf"## (?:\d+\.\s*)?{i18n.pattern('plan.details')}\s*$", re.IGNORECASE)
        detail = next((i for i, line in enumerate(lines) if heading.match(line)), None)
        if detail is None:
            raise ValueError(i18n.tr("record.no_details", file=side.plan, section=i18n.word("plan.details")))
        end = next((i for i in range(detail + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        while not lines[end - 1].strip() or ANCHOR_LINE.match(lines[end - 1]) or lines[end - 1].strip() == "---":
            end -= 1
        section = ["", f'<a id="{anchor}"></a>', "", f"### {number} · {title}", "", placeholder(anchor)]
        # 按行号倒序插入，确保后段改动不影响前段行号索引
        for position, block in sorted([(last + 1, [row]), (end, section)], reverse=True):
            lines[position:position] = block
        write_text(path, "\n".join(lines) + "\n")
    return Record(f"{side.plan}#{anchor}", placeholder(anchor))


def _title(key: str, now: datetime, **values: str) -> str:
    return f"# {i18n.word(key, date=f'{now:%Y-%m-%d}', **values)}\n"


ANCHOR_LINE = re.compile(r'^<a id="[^"]+"></a>\s*$')


def _side(repo: Path, role: str) -> Role:
    side = find_role(repo, role)
    if not side.plan or not side.log:
        raise ValueError(i18n.tr("record.no_own_files", role=side.name))
    return side


def _day_file(folder: Path, now: datetime, header: str, ending: str = "") -> tuple[Path, str]:
    """解析当日目标写入文件与现有文本，``ending`` 接在日期后面；当前卷超过 3000 行时自动递增续卷号（``-2``、``-3``）。"""
    volume = 1
    while True:
        path = folder / (f"{now:%Y-%m-%d}{ending}" + (".md" if volume == 1 else f"-{volume}.md"))
        if not path.exists():
            return path, header
        text = read_text(path)
        if len(text.splitlines()) <= MAX_LINES:
            return path, text
        volume += 1


def _find(posts: list[Post], reference: str) -> Post:
    file, _, anchor = reference.rpartition("#")
    if not anchor:
        raise ValueError(i18n.tr("record.reply_no_anchor", reference=reference))
    for post in reversed(posts):
        if post.anchor == anchor and Path(post.file).name == (Path(file).name or Path(post.file).name):
            return post
    raise ValueError(i18n.tr("record.no_post", anchor=reference))


def _link(post: Post, path: Path) -> str:
    parts = re.split(r"\s*·\s+", post.title)
    file = "" if Path(post.file).name == path.name else Path(post.file).name
    label = " · ".join(parts[2:]).replace("[", "\\[").replace("]", "\\]")
    return f"[{label or i18n.word('post.previous')}]({file}#{post.anchor})"


def _write_all(files: dict[Path, str]) -> None:
    """批量原子写入内存已计算完毕的文件集合，确保前序校验失败时零写入。"""
    for path, text in files.items():
        write_text(path, text)


def _with_rows(index: Path, rows: list[tuple[str | None, str, str]]) -> tuple[dict[Path, str], tuple[str, ...]]:
    """在内存中向索引表格末尾追加新行，返回 ``(待写入文件映射, 无法自动定位时的手工提醒)``。

    每条规则为 ``(目标节标题在 words.json 里的键, 完整表格行, 幂等去重标记)``；结构不匹配时保守跳过并输出提醒，避免破坏手写内容。
    """
    if not rows:
        return {}, ()
    if not index.exists():
        return {}, (i18n.tr("record.no_index", file=index.name, rows=i18n.tr("list.rows").join(row for _, row, _ in rows)),)
    lines, reminders = read_text(index).splitlines(), []
    for title, row, mark in rows:
        begin, end = section(lines, title)
        if any(mark in line for line in lines[begin:end]):
            continue
        table = [i for i in range(begin, end) if lines[i].startswith("|")]
        if len(table) < 2:
            reminders.append(i18n.tr("record.no_index_table", file=index.name, row=row))
        elif set(lines[table[-1]]) <= set("| —"):
            lines[table[-1]] = row  # 空表的占位行
        else:
            lines.insert(table[-1] + 1, row)
    return {index: "\n".join(lines) + "\n"}, tuple(reminders)


def section(lines: list[str], key: str | None) -> tuple[int, int]:
    if key is None:
        return 0, len(lines)
    heading = re.compile(rf"## {i18n.pattern(key)}\s*$", re.IGNORECASE)
    begin = next((i for i, line in enumerate(lines) if heading.match(line.strip())), len(lines))
    end = next((i for i in range(begin + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return begin, end


def _anchors(text: str) -> set[str]:
    return set(re.findall(r'id="([^"]+)"', text))


def _free_anchor(used: set[str], anchor: str) -> str:
    """校验锚点合法性并在冲突时追加递增序号，防止同秒多帖撞名。"""
    if re.search(r'[\s"#<>()]', anchor):
        raise ValueError(i18n.tr("record.bad_anchor", anchor=anchor))
    candidate, number = anchor, 2
    while candidate in used:
        candidate, number = f"{anchor}-{number}", number + 1
    return candidate


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def split_row(line: str) -> list[str]:
    """拆开表格的一行，``\\|`` 不算分隔。"""
    return [part.strip() for part in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def column_keys(head: str) -> list[str]:
    """计划主表的表头各是哪个词（``words.json`` 里的键），各种语言都认；不认识的列为空。"""
    names = {name.casefold(): key for key in COLUMNS for name in i18n.every(key)}
    return [names.get(name.casefold(), "") for name in split_row(head)]


def post_types() -> str:
    """能用的帖子类型，按项目的语言写。"""
    return i18n.join(i18n.word(key) for key in TYPES)


def _type(given: str) -> str:
    """帖子类型只有几种，近义写法和别的语言都认，写进帖子时统一，读的人才好对照。"""
    for key in TYPES:
        if given.strip().casefold() in {option.casefold() for option in i18n.every(key)}:
            return i18n.word(key)
    raise ValueError(i18n.tr("record.bad_type", type=given, known=post_types()))


def _one_line(title: str, *others: str) -> None:
    if not title.strip():
        raise ValueError(i18n.tr("record.no_title"))
    if any("\n" in text or "\r" in text for text in (title, *others)):
        raise ValueError(i18n.tr("record.one_line"))
