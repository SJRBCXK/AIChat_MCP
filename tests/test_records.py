"""new：开帖子、执行记录和计划事项。"""

import re
from datetime import datetime
from pathlib import Path

import pytest

from aichat_mcp import progress
from aichat_mcp.posts import read_posts
from aichat_mcp.records import new_log, new_plan_item, new_post

NOW = datetime(2026, 12, 24, 12, 21, 10)


def read(repo: Path, relative: str) -> str:
    return (repo / relative).read_text(encoding="utf-8")


def test_post_has_time_links_and_index(repo: Path) -> None:
    first = new_post(repo, "前端", "导出交互", "提议", topic="export", anchor="export-proposal", now=NOW)
    assert first.where == "docs/collab/threads/2026-12-24.md#export-proposal"
    reply = new_post(repo, "后端", "导出交互", "交付", reply_to="export-proposal", now=NOW.replace(day=25))
    text = read(repo, "docs/collab/threads/2026-12-25.md")
    assert text.startswith("# 2026-12-25 往来\n")
    assert "\n### 2026-12-25 12:21:10 · 导出交互 · 后端 · 交付\n" in text
    # 主题号沿用首帖的，跨天链接带文件名
    assert "**主题** `2026-12-24-export`，接 [前端 · 提议](2026-12-24.md#export-proposal)。" in text
    assert text.count(reply.placeholder) == 1 and text.endswith(reply.placeholder + "\n")

    index = read(repo, "docs/collab/threads.md")
    assert index.count("`2026-12-24-export`") == 1  # 回复不重复登记主题
    assert index.index("| 2026-12-24 |") < index.index("| 2026-12-25 |")
    assert "| — |" not in index.split("## 按天的文件")[1]
    assert "| — |" in index.split("## 已结束的主题")[1].split("## 按天的文件")[0]


def test_follows_old_posts_without_anchor(repo: Path) -> None:
    """接入老项目：以前手写的帖子没有锚点，主题号照样能沿用，也不重复登记。"""
    old = "# 2026-12-24\n\n### 2026-12-24 · 甲 · 前端 · 提议\n\n**主题** `2026-12-01-old`\n"
    (repo / "docs/collab/threads/2026-12-24.md").write_text(old, encoding="utf-8")
    new_post(repo, "后端", "甲", "回复", topic="2026-12-01-old", now=NOW)
    assert read_posts(repo)[-1].topic == "2026-12-01-old"
    assert "2026-12-01-old" not in read(repo, "docs/collab/threads.md")


def test_post_goes_to_a_new_volume_after_3000_lines(repo: Path) -> None:
    day = repo / "docs/collab/threads/2026-12-24.md"
    day.write_bytes(b"\r\n".join([b"# 2026-12-24"] + [b"x"] * 2990) + b"\r\n")
    assert new_post(repo, "后端", "甲", "通知", topic="a", now=NOW).where.startswith("docs/collab/threads/2026-12-24.md#")
    assert b"\n" not in day.read_bytes().replace(b"\r\n", b"")  # 保持原来的换行方式
    day.write_bytes(day.read_bytes() + b"x\r\n" * 10)
    for _ in range(2):
        post = new_post(repo, "后端", "乙", "通知", topic="b", now=NOW)
        assert post.where.startswith("docs/collab/threads/2026-12-24-2.md#")
    assert read(repo, "docs/collab/threads.md").count("2026-12-24-2.md)") == 1


def test_log_goes_to_own_folder(repo: Path) -> None:
    for role, folder in (("后端", "kernel"), ("前端", "gui")):
        for title in ("第一件", "第二件"):
            log = new_log(repo, role, title, now=NOW)
        text = read(repo, f"docs/{folder}/{folder}_log/2026-12-24.md")
        assert text.count("\n## 2026-12-24 12:21:10 · ") == 2 and log.placeholder in text
        assert read(repo, f"docs/{folder}/{folder}_log/README.md").count("[2026-12-24.md](2026-12-24.md)") == 1


def test_sides_can_share_one_plan(repo: Path) -> None:
    """路径以 roles.json 为准：小项目可以几方共用一份计划和记录。"""
    path = repo / "docs/collab/roles.json"
    text = path.read_text(encoding="utf-8")
    text = text.replace("docs/gui/gui_plan.md", "docs/kernel/kernel_plan.md").replace("docs/gui/gui_log", "docs/kernel/kernel_log")
    path.write_text(text.replace('"D"', '"L"'), encoding="utf-8")
    assert new_plan_item(repo, "后端", "甲", now=NOW).where.endswith("#l02")
    assert new_plan_item(repo, "前端", "乙", now=NOW).where == "docs/kernel/kernel_plan.md#l03"
    assert new_log(repo, "前端", "乙", now=NOW).where.startswith("docs/kernel/kernel_log/2026-12-24.md#")
    assert progress.refresh(repo) == ""
    assert "没开始 3 件" in read(repo, progress.FILE)  # 进度表不重复算


def test_plan_item_continues_numbering(repo: Path) -> None:
    item = new_plan_item(repo, "后端", "导出 | 写盘", now=NOW)
    text = read(repo, "docs/kernel/kernel_plan.md")
    rows = [line for line in text.splitlines() if re.match(r"\| L\d+ \|", line)]
    assert item.where.endswith("kernel_plan.md#l02")
    assert rows[1] == "| L02 | 12-24 12:21 | 导出 \\| 写盘 | 后端 | 后端 | ⬜ 未开始 | — | — | — | [详情](#l02) |"
    # 表格连续，详情接在详情一节里
    lines = text.splitlines()
    assert lines.index(rows[1]) == lines.index(rows[0]) + 1
    assert text.index("## 4. 详情") < text.index('<a id="l02"></a>') < text.index(item.placeholder)


def test_post_types_are_written_the_same_way(repo: Path) -> None:
    """近义的写法和别的语言都认，写进帖子时统一。"""
    for given, written in (("交付", "交付"), ("复验（通过）", "复验通过"), ("退回", "复验待修"), (" changes requested ", "复验待修"), ("Closing", "结项")):
        new_post(repo, "第三方", "甲", given, topic="a", now=NOW)
        assert read_posts(repo)[-1].title.endswith(f" · 第三方 · {written}"), given


def test_wrong_input_is_rejected_without_writing(repo: Path) -> None:
    # 有一条没锚点的老帖，空锚点不能错配到它
    (repo / "docs/collab/threads/2026-12-24.md").write_text("### 2026-12-24 · 老帖 · 前端 · 提议\n", encoding="utf-8")
    new_post(repo, "前端", "甲", "提议", topic="a", anchor="used", now=NOW)
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    cases = [
        (lambda: new_post(repo, "运维", "甲", "回复", topic="a", now=NOW), "没有「运维」"),
        (lambda: new_post(repo, "后端", "甲", "回复", now=NOW), "topic"),
        (lambda: new_post(repo, "后端", "甲", "回复", reply_to="没有这帖", now=NOW), "找不到"),
        (lambda: new_post(repo, "后端", "甲", "回复", reply_to="2026-12-24.md#", now=NOW), "锚点"),
        (lambda: new_post(repo, "后端", "甲", "回复", topic="a", anchor="used", now=NOW), "已经有了"),
        (lambda: new_post(repo, "后端", "甲\n乙", "回复", topic="a", now=NOW), "一行"),
        (lambda: new_post(repo, "后端", "甲", "", topic="a", now=NOW), "复验通过、复验待修"),
        (lambda: new_post(repo, "后端", "甲", "复验", topic="a", now=NOW), "复验通过、复验待修"),  # 看不出通过没有
        (lambda: new_post(repo, "后端", "甲", "交付（第 2 步）", topic="a", now=NOW), "只能是"),
        (lambda: new_log(repo, "第三方", "复验", now=NOW), "reviews"),
    ]
    for action, message in cases:
        with pytest.raises(ValueError, match=message):
            action()
    # 索引读不出来时，帖子也不能先写进去
    index = repo / "docs/collab/threads.md"
    index.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError):
        new_post(repo, "后端", "甲", "提议", topic="b", now=NOW)
    index.write_bytes(before[index])
    after = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".collab" not in p.parts}
    assert after == {p: b for p, b in before.items() if ".collab" not in p.parts}
    assert len(read_posts(repo)) == 2


def test_roles_cannot_point_outside_the_project(repo: Path) -> None:
    """roles.json 可能来自别人的仓库，不能让工具写到项目外面。"""
    roles = repo / "docs/collab/roles.json"
    original = roles.read_text(encoding="utf-8")
    outside = repo.parent / "outside"
    for bad in ("../outside", "docs/../../outside", outside.as_posix(), "/outside"):
        for field, old in (("log", "docs/kernel/kernel_log"), ("plan", "docs/kernel/kernel_plan.md")):
            roles.write_text(original.replace(f'"{field}": "{old}"', f'"{field}": "{bad}"'), encoding="utf-8")
            with pytest.raises(ValueError, match="项目里面"):
                new_log(repo, "后端", "试验", now=NOW)
    assert not outside.exists()
