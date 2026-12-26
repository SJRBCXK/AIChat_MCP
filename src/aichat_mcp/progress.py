"""总览进度表生成模块：汇总各方计划主表与进行中往来主题，生成 ``docs/progress.md``。

本模块仅只读解析计划与往来帖，生成的总览页带有 ``<!-- aichat:generated -->`` 标记且可随时重建；
「等你处理」严格依据计划主表中的「轮到」列判定，不从帖子正文推断，避免口头答复后产生过期误报。
"""

import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from aichat_mcp import i18n
from aichat_mcp.posts import Post, read_posts
from aichat_mcp.project import THREADS_INDEX, in_project_language, read_roles, read_text, write_lock, write_text
from aichat_mcp.records import cell, column_keys, section, split_row

FILE = "docs/progress.md"
MARK = "<!-- aichat:generated -->"  # 有这个标记才是工具生成的，没有就是用户自己的文件
RECENT = 5
STATUSES = {"⬜": "todo", "💬": "talking", "🔨": "doing", "👀": "review", "⏸": "paused", "✅": "done", "✖": "dropped"}


@dataclass(frozen=True)
class Item:
    """从计划主表解析出的单条事项视图。"""

    number: str  # 带详情锚点链接的事项编号
    title: str
    turn: str  # 当前待办方（「轮到」列为空时回退至负责方）
    status: str  # STATUSES 归一化状态码，未识别时为空字符串
    status_text: str
    order: float  # 排期序号，未排期时为无穷大
    finished: str
    progress: str


def refresh(repo: Path) -> str:
    """按最新计划与往来索引刷新进度表（内容未变时跳过写入）；成功返回空字符串，失败返回原因说明。"""
    try:
        return _refresh(repo)
    except (ValueError, OSError) as error:
        return i18n.tr("progress.failed", file=FILE, reason=error)


@in_project_language
def _refresh(repo: Path) -> str:
    path = repo / FILE
    read_roles(repo)  # 先确认是协作项目再加锁，走错目录时不留下 .collab/
    with write_lock(repo):
        old = read_text(path) if path.exists() else None
        if old is not None and not old.startswith(MARK):
            return i18n.tr("progress.not_ours", file=FILE)
        text = _page(repo)
        if text != old:
            write_text(path, text)
    return ""


def _page(repo: Path) -> str:
    items, notes = _items(repo)
    unknown = [item.number for item in items if not item.status]
    if unknown:
        notes.append(i18n.tr("progress.unknown", items=i18n.join(unknown)))
    alive = sorted((item for item in items if item.status in ("todo", "talking", "doing", "review")), key=lambda item: item.order)
    users = {name.casefold() for name in i18n.every("role.user")}
    yours = [item for item in alive if item.turn.casefold() in users]
    others = [item for item in alive if item not in yours]
    todo, busy = [item for item in others if item.status == "todo"], [item for item in others if item.status != "todo"]
    paused, done, dropped = ([item for item in items if item.status == status] for status in ("paused", "done", "dropped"))
    # 按文字排：只有月日、查不到年份的不去猜，「12-24」自然排在「2026-12-24」后面。同一天的，表里靠后的算新的
    done = sorted(reversed(done), key=lambda item: item.finished, reverse=True)
    summary = i18n.tr(
        "progress.summary", yours=len(yours), busy=len(busy), todo=len(todo), paused=len(paused), done=len(done)
    )
    if dropped:
        summary += i18n.tr("progress.dropped", count=len(dropped))
    number, title = i18n.word("plan.id"), i18n.word("plan.item")
    turn, status, current = i18n.word("plan.turn"), i18n.word("plan.status"), i18n.word("plan.progress")
    parts = [
        f"{MARK}\n\n# {i18n.tr('progress.title')}\n\n> {i18n.tr('progress.intro')}\n\n{summary}",
        *(["\n".join(f"- {note}" for note in notes)] if notes else []),
        _table(i18n.tr("progress.yours"), [number, title, i18n.tr("progress.action")],
               [[item.number, item.title, item.progress] for item in yours]),
        _table(i18n.tr("progress.busy"), [number, title, turn, status, current],
               [[item.number, item.title, item.turn, item.status_text, item.progress] for item in busy]),
        _table(i18n.tr("progress.planned"), [number, title, turn], [[item.number, item.title, item.turn] for item in todo if item.order < float("inf")]),
        _table(i18n.tr("progress.paused"), [number, title, current], [[item.number, item.title, item.progress] for item in paused]),
        _table(i18n.tr("progress.recent"), [number, title, i18n.word("plan.finished")],
               [[item.number, item.title, item.finished or "—"] for item in done[:RECENT]]),
        _table(i18n.tr("progress.topics"), [i18n.word("post.topic"), i18n.tr("progress.last_post"), i18n.tr("progress.date")], _topics(repo)),
    ]
    return "\n\n".join(parts) + "\n"


def _table(title: str, head: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return f"## {title}\n\n{i18n.tr('progress.none')}"
    return "\n".join([f"## {title}", "", *(f"| {' | '.join(row)} |" for row in (head, ["---"] * len(head), *rows))])


def _items(repo: Path) -> tuple[list[Item], list[str]]:
    """汇总全部角色计划中的事项列表及读取失败的提示列表（多角色共用同一计划时去重）。"""
    items, notes = [], []
    for plan in dict.fromkeys(role.plan for role in read_roles(repo) if role.plan):  # 几方共用一份时只读一次
        try:
            found = _read_plan(repo, plan)
        except (ValueError, OSError) as error:
            notes.append(i18n.tr("progress.unread", file=plan, reason=error))
        else:
            items += found
    return items, notes


def _read_plan(repo: Path, plan: str) -> list[Item]:
    if not (repo / plan).exists():
        raise ValueError(i18n.tr("record.no_plan", file=plan))
    text = read_text(repo / plan)
    items, keys, found_table = [], [], False
    for line in text.splitlines():
        if not line.startswith("|"):
            keys = []
        elif not keys:
            keys = column_keys(line)
            if not {"plan.id", "plan.status"} <= set(keys):
                keys = [""]  # 别的表格，整张跳过
            found_table = found_table or len(keys) > 1
        elif len(keys) > 1 and re.search(r"[^|\s:-]", line):
            values = dict(zip(keys, split_row(line)))
            if _clean(values["plan.id"]) not in ("", "—"):
                items.append(_item(plan, text, line, values))
    if not found_table:
        raise ValueError(i18n.tr("record.no_table", file=plan, column=i18n.word("plan.id")))
    return items


def _item(plan: str, text: str, line: str, values: dict[str, str]) -> Item:
    clean = {key: _clean(value) for key, value in values.items()}
    number, order, status = clean["plan.id"], clean.get("plan.order", ""), clean.get("plan.status", "")
    # 锚点可能写在编号里，也可能在详情一节
    inline = re.search(r'<a id="([^"]+)"', line)
    anchor = inline[1] if inline else number.lower()
    link = quote(posixpath.relpath(plan, posixpath.dirname(FILE)), safe="/")
    turn = clean.get("plan.turn", "")
    day = clean.get("plan.finished", "").strip("—")
    if re.fullmatch(r"\d\d-\d\d", day) and (full := re.search(rf"\d{{4}}-{day}", line)):
        day = full[0]
    return Item(
        number=f"[{number}]({link}#{anchor})" if f'id="{anchor}"' in text else f"[{number}]({link})",
        title=clean.get("plan.item") or "—",
        turn=turn if turn not in ("", "—") else clean.get("plan.owner") or "—",
        status=STATUSES.get(status[:1], ""),
        status_text=status,
        order=float(order) if re.fullmatch(r"\d+(\.\d+)?", order) else float("inf"),
        finished=day,
        progress=clean.get("plan.progress") or "—",
    )


def _topics(repo: Path) -> list[list[str]]:
    """汇总往来索引中仍在进行中的主题及其最后一帖链接与日期。"""
    index = repo / THREADS_INDEX
    lines = read_text(index).splitlines() if index.exists() else []
    begin, end = section(lines, "index.open")
    last: dict[str, tuple[int, Post]] = {post.topic: (place, post) for place, post in enumerate(read_posts(repo))}
    rows = []
    for line in lines[begin:end]:
        cells = split_row(line) if line.startswith("|") else []
        topic = re.fullmatch(r"`([^`]+)`", cells[0]) if len(cells) > 1 else None
        if topic is None:
            continue
        place, post = last.get(topic[1], (-1, None))
        if post is None:
            rows.append((place, [_clean(cells[1]), "—", "—"]))
            continue
        date, *_ = title = re.split(r"\s*·\s+", post.title)
        who = cell(_clean(" · ".join(title[2:4]))).replace("[", "\\[").replace("]", "\\]") or "—"
        link = quote(posixpath.relpath(post.file, posixpath.dirname(FILE)), safe="/")
        rows.append((place, [_clean(cells[1]), f"[{who}]({link}{f'#{post.anchor}' if post.anchor else ''})", date[:10]]))
    return [row for _, row in sorted(rows, key=lambda entry: entry[0], reverse=True)]


def _clean(text: str) -> str:
    """剥离 Markdown 链接语法、HTML 锚点与换行标签，仅保留纯文本用于表格展示。"""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s*<br\s*/?>\s*", " ", re.sub(r"</?a\b[^>]*>", "", text)).strip()
