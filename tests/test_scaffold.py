"""init：搭协作文档。"""

import re
from pathlib import Path

import pytest

from aichat_mcp import progress
from aichat_mcp.scaffold import init_project


def slug(title: str) -> str:
    title = re.sub(r"[`*]", "", title).strip().lower()
    return re.sub(r"[^\w\- ]", "", title).replace(" ", "-")


def test_each_side_has_its_own_folder(repo: Path) -> None:
    files = {p.relative_to(repo).as_posix() for p in repo.rglob("*") if p.is_file() and ".collab" not in p.parts}
    assert files == {
        ".markdownlint.jsonc", "AGENTS.md", "CLAUDE.md", "tests/README.md",
        "docs/README.md", "docs/glossary.md",
        "docs/kernel/kernel_plan.md", "docs/kernel/kernel_log/README.md",
        "docs/gui/gui_plan.md", "docs/gui/gui_log/README.md",
        "docs/collab/threads.md", "docs/collab/roles.json", "docs/collab/threads/.gitkeep",
        "docs/reviews/README.md",
    }
    plan = (repo / "docs/kernel/kernel_plan.md").read_text(encoding="utf-8")
    assert "| L01 |" in plan and "后端维护" in plan
    rules = (repo / "CLAUDE.md").read_text(encoding="utf-8")
    assert "_claude_reply.md" in rules and "_gpt_reply.md" in rules


def test_links_and_anchors_resolve(repo: Path) -> None:
    progress.refresh(repo)
    assert count_working_links(repo) > 30


def count_working_links(repo: Path) -> int:
    """每个本地链接和锚点都要有效；返回查了几个。"""
    checked = 0
    for file in repo.rglob("*.md"):
        text = file.read_text(encoding="utf-8")
        assert "{{" not in text, file
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        for link in re.findall(r"\]\(([^)]+)\)", text):
            path, _, anchor = link.partition("#")
            target = file.parent / path if path else file
            assert target.exists(), (file, link)
            if anchor:
                body = target.read_text(encoding="utf-8")
                headings = [slug(h) for h in re.findall(r"^#+ (.+)$", body, flags=re.M)]
                assert f'id="{anchor}"' in body or anchor in headings, (file, link)
            checked += 1
    return checked


def test_existing_files_are_never_touched(tmp_path: Path) -> None:
    (tmp_path / "CLAUDE.md").write_text("我自己的规矩", encoding="utf-8")
    created, kept = init_project(tmp_path, "示例")
    assert kept == ["CLAUDE.md"] and "AGENTS.md" in created
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == "我自己的规矩"
    created, kept = init_project(tmp_path, "换个名字")
    assert created == [] and "docs/README.md" in kept


def test_bad_arguments_write_nothing(tmp_path: Path) -> None:
    cases = [
        ({"backend_folder": "same", "frontend_folder": "same"}, "不能相同"),
        ({"backend_prefix": "X", "frontend_prefix": "X"}, "不能相同"),
        ({"backend_folder": "../外面"}, "文件夹名"),
        ({"backend_folder": "collab"}, "文件夹名"),
        ({"backend_prefix": "后1"}, "编号前缀"),
    ]
    for arguments, message in cases:
        with pytest.raises(ValueError, match=message):
            init_project(tmp_path, "示例", **arguments)
    assert list(tmp_path.iterdir()) == []
