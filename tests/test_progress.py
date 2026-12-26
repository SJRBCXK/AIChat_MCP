"""进度表：从各方计划和往来帖汇总成给用户看的一页。"""

import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
from test_scaffold import count_working_links

from aichat_mcp import progress, server
from aichat_mcp.records import new_plan_item, new_post

NOW = datetime(2026, 12, 24, 12, 21, 10)
OLD_HEAD = "| 编号 | 提出 | 事项 | 负责方 | 状态 | 排期 | 完成日期 | 进度／下一步 | 详情／依据 |"
NEW_HEAD = OLD_HEAD.replace("负责方 |", "负责方 | 轮到 |")


def write_plan(repo: Path, side: str, head: str, *rows: str) -> None:
    table = "\n".join([head, "|" + " --- |" * (head.count("|") - 1), *rows])
    (repo / f"docs/{side}/{side}_plan.md").write_text(f"# 计划\n\n{table}\n\n## 4. 详情\n", encoding="utf-8")


def page(repo: Path) -> dict[str, str]:
    """刷新后按节拆开，``""`` 是开头。"""
    assert progress.refresh(repo) == ""
    first, *others = re.split(r"^## ", (repo / progress.FILE).read_text(encoding="utf-8"), flags=re.M)
    return {"": first} | {title: body for title, _, body in (part.partition("\n") for part in others)}


def numbers(section: str) -> list[str]:
    return re.findall(r"^\| \[?([A-Z]\d+)", section, re.M)


def test_items_are_grouped_by_whose_turn_it_is(repo: Path) -> None:
    write_plan(
        repo, "kernel", NEW_HEAD,
        '| <a id="l01"></a>L01 | 12-01 | 甲 \\| 乙 | 后端 | 用户 | 👀 待验收 | 2 | — | [代码](x.md#a)已改<br>待验收 | — |',
        "| L02 | 12-01 | 二 | 后端 | User | 💬 讨论中 | 1.5 | — | 定方案 | — |",
        "| L03 | 12-01 | 三 | 后端 | 前端 | 🔨 进行中 | — | — | — | — |",
        "| L04 | 12-01 | 四 | 后端 | — | ⬜ 未开始 | 9 | — | — | — |",
        "| L05 | 12-01 | 五 | 后端 | 用户 | ⏸ 暂停 | — | — | 等有机器 | — |",
        "| L06 | 12-01 | 六 | 后端 | 用户 | ✖ 取消 | — | — | — | — |",
        "| L07 | 12-01 | 七 | 后端 | 用户 | 做了一半 | — | — | — | — |",
    )
    # 旧计划没有「轮到」这一列，当成轮到负责方
    write_plan(repo, "gui", OLD_HEAD, "| D01 | 12-01 | 旧 | 前后端 | 👀 待验收 | 3 | — | — | — |",
               "| D02 | 12-01 | 没排期 | 前端 | ⬜ 未开始 | — | — | — | — |")
    found = page(repo)
    assert "**等你 2 件** · 各方在办 2 件 · 没开始 2 件 · 暂停 1 件 · 做完 0 件 · 取消 1 件" in found[""]
    assert "L07" in found[""]  # 认不出状态的要说出来，不能悄悄漏掉
    assert numbers(found["等你处理"]) == ["L02", "L01"]
    assert "| [L01](kernel/kernel_plan.md#l01) | 甲 \\| 乙 | 代码已改 待验收 |" in found["等你处理"]
    assert numbers(found["各方在办"]) == ["D01", "L03"] and "| 前后端 |" in found["各方在办"]
    assert numbers(found["暂停的"]) == ["L05"] and "| 五 | 等有机器 |" in found["暂停的"]  # 只写件数，用户不知道是哪几件、在等什么
    assert list(found) == ["", "等你处理", "各方在办", "接下来", "暂停的", "最近做完", "没结束的讨论"]
    assert numbers(found["接下来"]) == ["L04"] and "| 四 | 后端 |" in found["接下来"]


def test_recent_items_never_guess_a_year(repo: Path) -> None:
    rows = [("L01", "12-20", "—"), ("L02", "2026-12-02", "—"), ("L03", "12-20", "[记录](log/2025-12-20.md#a)"),
            ("L04", "2026-12-24", "—"), ("L05", "2026-12-23", "—"), ("L06", "12-21", "[别的](log/2026-12-01.md)")]
    write_plan(repo, "kernel", NEW_HEAD, *(f"| {n} | — | 事 | 后端 | — | ✅ 完成 | — | {day} | — | {link} |" for n, day, link in rows))
    recent = page(repo)["最近做完"]
    assert numbers(recent) == ["L04", "L05", "L02", "L03", "L06"] and "2025-12-20" in recent


def test_open_topics_show_the_last_post(repo: Path) -> None:
    new_post(repo, "后端", "导出 | 写盘", "提议", topic="export", anchor="one", now=NOW)
    new_post(repo, "后端", "别的", "提议", topic="other", anchor="two", now=NOW.replace(hour=13))
    last = repo / new_post(repo, "前端", "换了标题", "回复", reply_to="one", anchor="three", now=NOW.replace(day=25)).where.split("#")[0]
    last.write_text(last.read_text(encoding="utf-8").replace("前端 · 回复", "前端 · 回复 [草稿]"), encoding="utf-8")  # 手写的类型
    topics = page(repo)["没结束的讨论"]
    assert "| 导出 \\| 写盘 | [前端 · 回复 \\[草稿\\]](collab/threads/2026-12-25.md#three) | 2026-12-25 |" in topics
    assert topics.index("导出") < topics.index("别的")  # 最近的在前
    index = repo / "docs/collab/threads.md"
    lines = [line for line in index.read_text(encoding="utf-8").splitlines() if "-export`" not in line]
    index.write_text("\n".join(lines), encoding="utf-8")
    assert "导出" not in page(repo)["没结束的讨论"]


def test_tools_keep_it_up_to_date_but_reading_does_not(tmp_path: Path) -> None:
    for language, role, heading in (("zh-CN", "后端", "## 各方在办"), ("en", "Backend", "## In progress")):
        (repo := tmp_path / language).mkdir()
        assert progress.FILE in server.init(str(repo), "Demo", language=language)
        file = repo / progress.FILE
        assert heading in file.read_text(encoding="utf-8")
        count_working_links(repo)
        before = file.stat().st_mtime_ns
        assert progress.refresh(repo) == "" and file.stat().st_mtime_ns == before  # 没变化就不写
        file.unlink()
        server.check(str(repo), role)
        assert not file.exists()
        server.new(str(repo), "plan", role, "Export")
        assert "| Export |" not in file.read_text(encoding="utf-8")  # 没排期的只算数
        plan = next(repo.glob("docs/backend/*_plan.md"))
        plan.write_text(plan.read_text(encoding="utf-8").replace("⬜", "🔨"), encoding="utf-8")
        server.new(str(repo), "log", role, "Export")
        assert "| Export |" in file.read_text(encoding="utf-8")


def test_other_peoples_file_and_bad_plans(repo: Path) -> None:
    file = repo / progress.FILE
    file.write_text("# 我自己写的\n", encoding="utf-8")
    text = server.new(str(repo), "log", "后端", "甲")
    assert "已开好" in text and "不是工具生成的" in text
    assert file.read_text(encoding="utf-8") == "# 我自己写的\n"
    file.unlink()
    # 一份计划读不了，别的照样汇总，页面上写明是哪份
    (repo / "docs/kernel/kernel_plan.md").unlink()
    found = page(repo)
    assert "kernel_plan.md" in found[""] and "没开始 1 件" in found[""]
    (repo / "docs/collab/roles.json").write_text('{"version": 1, "roles": [{"name": "后端", "多写的": 1}]}', encoding="utf-8")
    assert "roles.json" in progress.refresh(repo)
    with pytest.raises(ValueError, match="roles.json"):
        server.check(str(repo), "后端")


def test_new_item_fits_the_table_it_finds(repo: Path) -> None:
    """有没有「轮到」这一列、列的顺序怎样，都按表头填。"""
    for head, row in (
        (OLD_HEAD, "| L01 | 12-24 12:21 | 甲 | 后端 | ⬜ 未开始 | — | — | — | [详情](#l01) |"),
        (NEW_HEAD, "| L01 | 12-24 12:21 | 甲 | 后端 | 后端 | ⬜ 未开始 | — | — | — | [详情](#l01) |"),
        ("| ID | Status | 自己加的 | Item |", "| L01 | ⬜ 未开始 | — | 甲 |"),
    ):
        write_plan(repo, "kernel", head)
        new_plan_item(repo, "后端", "甲", now=NOW)
        assert row in (repo / "docs/kernel/kernel_plan.md").read_text(encoding="utf-8").splitlines()


def test_user_can_refresh_from_a_terminal(repo: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    command = [sys.executable, "-m", "aichat_mcp", "progress"]
    # 英文系统的编码写不了中文，也不能崩
    env = os.environ | {"PYTHONPATH": str(Path(progress.__file__).parents[1]), "PYTHONIOENCODING": "cp1252"}
    done = subprocess.run([*command, str(repo)], env=env, capture_output=True, timeout=60, check=True)
    assert b"docs/progress.md" in done.stdout and (repo / progress.FILE).exists()
    # 走错目录：报错、退出码不为 0，也不留下东西
    empty = tmp_path_factory.mktemp("empty")
    done = subprocess.run([*command, str(empty)], env=env, capture_output=True, timeout=60)
    assert done.returncode == 1 and b"roles.json" in done.stderr and list(empty.iterdir()) == []
