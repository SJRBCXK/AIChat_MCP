"""init：搭协作文档。"""

import re
from pathlib import Path

import pytest

from aichat_mcp import progress, server
from aichat_mcp.project import read_roles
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
    assert "`docs/kernel/`" in rules and "待填：第三方的代码目录" in rules and "`docs/reviewer/`" not in rules


def test_any_number_of_sides(tmp_path: Path) -> None:
    """几方都行，一次建全；没写的照规矩补上，建完说清楚建了哪几方。"""
    several = [
        {"name": "后端", "agent": "Claude", "folder": "Claude"},
        {"name": "前端", "agent": "Codex", "folder": "GPT"},
        {"name": "第三方", "agent": "Antigravity", "folder": "AGY"},
        {"name": "测试", "agent": "Claude", "folder": "QA", "duty": "写测试 | 跑测试"},
        {"name": "文档", "agent": "Codex", "folder": "", "id": "docs"},
    ]
    for count, expected in (
        (0, ["backend B docs/backend", "frontend F docs/frontend", "reviewer R docs/reviewer"]),
        (1, ["backend C docs/Claude"]),
        (2, ["backend C docs/Claude", "frontend G docs/GPT"]),
        (5, ["backend C docs/Claude", "frontend G docs/GPT", "reviewer A docs/AGY", "qa Q docs/QA", "docs  "]),
    ):
        repo = tmp_path / str(count)
        repo.mkdir()
        told = server.init(str(repo), "示例", [server.NewRole(**role) for role in several[:count]])
        roles = read_roles(repo)
        assert [f"{r.id} {r.prefix} {r.plan.rpartition('/')[0]}" for r in roles] == expected
        rules = (repo / "CLAUDE.md").read_text(encoding="utf-8")
        for role in roles:
            assert f"- {role.name}：{role.agent}" in told  # 传错了参数，看这里就知道
            assert f"\n- **{role.name}**：" in rules and rules.count(f"\n| **{role.name}** | {role.agent} |") == 1
            if role.plan:
                assert f"| {role.prefix}01 |" in (repo / role.plan).read_text(encoding="utf-8")
                assert (repo / role.log / "README.md").exists() and f"| `{role.plan.rpartition('/')[0]}/` | {role.name} |" in rules
        assert f"· {roles[0].name} · 提议" in rules and f"\n- {roles[-1].name}：要处理的工作" in rules
        assert count_working_links(repo) > 25 and "没有写到" not in server.init(str(repo), "示例")
        assert "后端" in rules or count == 0 or roles[0].name != "后端"
        for absent in {"前端", "第三方"} - {role.name for role in roles}:
            assert absent not in rules, (count, absent)
        for line in rules.splitlines():  # 负责什么里带竖线，表格也不能乱
            if line.startswith("| **"):
                assert len(re.findall(r"(?<!\\)\|", line)) == 4, line
    assert "核心逻辑" in rules and "写测试 \\| 跑测试" in rules and "| `` |" not in rules and "| **文档** | Codex | 待填" in rules


def test_default_sides_can_be_described_partly(tmp_path: Path) -> None:
    """名字或 id 对得上默认的几方，没写的就用默认的；没有文件夹的可以有好几方。"""
    server.init(str(tmp_path), "示例", [
        server.NewRole(name="前端", agent="Claude"), server.NewRole(name="核心", agent="Codex", id="backend"),
        server.NewRole(name="审查一", agent="Claude", folder="", id="one"), server.NewRole(name="审查二", agent="Codex", folder="", id="two"),
    ])
    assert [f"{role.id} {role.agent} {role.plan}" for role in read_roles(tmp_path)] == [
        "frontend Claude docs/frontend/frontend_plan.md", "backend Codex docs/backend/backend_plan.md", "one Claude ", "two Codex ",
    ]
    rules = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "| **核心** | Codex | 核心逻辑" in rules and "| **审查一** | Claude | 待填：负责什么 |" in rules


def test_roles_of_an_existing_project_are_not_changed(repo: Path) -> None:
    before = (repo / "docs/collab/roles.json").read_bytes()
    with pytest.raises(ValueError, match="roles.json"):  # 不能装作建好了
        init_project(repo, "示例", [{"name": "测试", "agent": "Claude", "folder": "qa"}])
    assert (repo / "docs/collab/roles.json").read_bytes() == before and not (repo / "docs/qa").exists()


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
    backend, tester = {"name": "后端", "agent": "Claude"}, {"name": "测试", "agent": "Claude", "folder": "qa"}
    cases = [
        ([backend, tester | {"folder": "Backend", "prefix": "Q"}], "后端.*测试.*文件夹"),  # Windows 上是同一个文件夹
        ([backend, tester | {"prefix": "B"}], "后端.*测试.*前缀.*B"),
        ([backend | {"folder": "Claude"}, tester | {"folder": "Codex"}], "后端.*测试.*前缀.*C"),  # 都没写，首字母撞了
        ([backend, tester | {"name": "后端"}], "后端.*后端"),
        ([backend, tester | {"id": "Backend"}], "后端.*测试"),
        ([tester | {"id": "QA", "folder": "x"}, tester | {"name": "质检"}], "测试.*质检"),
        ([tester, tester | {"id": "other", "folder": "x"}], "测试.*测试"),
        ([backend, tester | {"id": "后端"}], "id"),
        ([tester | {"id": "a b"}], "id"),
        ([{"name": "测试", "agent": "Claude"}], "测试.*folder"),
        ([tester | {"folder": ""}], "测试.*id"),
        ([tester | {"folder": "../外面"}], "文件夹名"),
        ([tester | {"folder": "collab"}], "文件夹名"),
        ([tester | {"prefix": "后1"}], "编号前缀"),
        ([tester | {"name": " "}], "name"),
        ([tester | {"agent": ""}], "agent"),
        ([tester | {"name": "测 · 试"}], "name"),  # 帖子标题用它分段
        ([tester | {"agent": "a|b"}], "agent"),
    ]
    for roles, message in cases:
        with pytest.raises(ValueError, match=message):
            init_project(tmp_path, "示例", roles)
    for wrong in ({"dir": "qa"}, {"description": "写测试"}):  # 键写错了要说，不能悄悄不起作用
        with pytest.raises(ValueError, match=next(iter(wrong))):
            server.NewRole(name="测试", agent="Claude", **wrong)
    assert list(tmp_path.iterdir()) == []
