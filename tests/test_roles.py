"""角色：数量和名字不限，每个长期窗口就是一个角色。"""

import json
from pathlib import Path

import pytest

from aichat_mcp import server
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.delivery import notify
from aichat_mcp.posts import check, drafts
from aichat_mcp.project import find_role
from aichat_mcp.records import new_log, new_plan_item, new_post
from aichat_mcp.scaffold import init_project

ROLES = "docs/collab/roles.json"


def change_roles(repo: Path, *added: dict, **renamed: str) -> None:
    """往 roles.json 里加角色，或按 id 改名。"""
    data = json.loads((repo / ROLES).read_text(encoding="utf-8"))
    for role in data["roles"]:
        role["name"] = renamed.get(role["id"], role["name"])
    data["roles"] += added
    (repo / ROLES).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def side(id: str, name: str, prefix: str, **others: str) -> dict:
    return {
        "id": id, "name": name, "agent": "Claude", "prefix": prefix,
        "plan": f"docs/{id}/{id}_plan.md", "log": f"docs/{id}/{id}_log", **others,
    }


def write_post(repo: Path, role: str, author: str = "") -> str:
    """发一帖并填好正文；``author`` 是手写时可能用的别的署名。"""
    made = new_post(repo, role, "试验", "提议", topic="try")
    file, anchor = made.where.split("#")
    text = (repo / file).read_text(encoding="utf-8").replace(made.placeholder, "**下一步**\n\n- 后端、前端、第三方：看")
    if author:
        head, _, tail = text.rpartition(f"· {role} ·")
        text = f"{head}· {author} ·{tail}"
    (repo / file).write_text(text, encoding="utf-8")
    return anchor


def write_and_read(repo: Path, role: str) -> str:
    file = new_post(repo, role, "用 id 发的", "提议", topic="try").where.split("#")[0]
    return next(line for line in (repo / file).read_text(encoding="utf-8").splitlines() if "用 id 发的" in line)


def authors(repo: Path, role: str) -> list[str]:
    return [post.author for post in check(repo, role, mark_read=False)]


def test_init_fills_in_added_roles(repo: Path) -> None:
    change_roles(repo, side("qa", "测试", "Q"), {"id": "docs", "name": "文档", "agent": "Claude"})
    told = server.init(str(repo), "示例")
    created, _ = init_project(repo, "示例")
    assert created == [] and "docs/qa/qa_plan.md" in told and "docs/qa/qa_log/README.md" in told
    assert not (repo / "docs/backend").exists()  # 以 roles.json 为准，不再按默认的文件夹名建一套
    # CLAUDE.md 和文档地图不自动改，但要说清楚补什么
    assert "测试、文档" in told and "(qa/qa_plan.md)" in told
    new_plan_item(repo, "测试", "补用例")
    new_log(repo, "qa", "补用例")
    assert "测试维护" in (repo / "docs/qa/qa_plan.md").read_text(encoding="utf-8")

    row = "\n".join(line for line in told.splitlines() if line.startswith("| [`qa/"))
    for file, text in (("docs/README.md", row), ("CLAUDE.md", "| **测试** | Claude |\n| 文档 | Claude |")):
        path = repo / file
        path.write_text(path.read_text(encoding="utf-8") + f"\n{text}\n", encoding="utf-8")
    again = server.init(str(repo), "示例")
    assert "测试、文档" not in again and "(qa/qa_plan.md)" not in again


def test_init_can_start_from_roles_the_user_wrote(tmp_path: Path) -> None:
    (tmp_path / ROLES).parent.mkdir(parents=True)
    roles = [side("core", "核心", "C"), side("qa", "测试", "Q")]
    (tmp_path / ROLES).write_text(json.dumps({"version": 1, "language": "zh-CN", "roles": roles}), encoding="utf-8")
    init_project(tmp_path, "示例")
    plans = {path.name for path in tmp_path.glob("docs/*/*_plan.md")}
    assert plans == {"core_plan.md", "qa_plan.md"}
    write_post(tmp_path, "核心")
    assert authors(tmp_path, "测试") == ["核心"]


def test_bad_roles_are_explained(repo: Path) -> None:
    original = (repo / ROLES).read_text(encoding="utf-8")
    before = {path for path in repo.rglob("*") if ".collab" not in path.parts}
    cases = [
        (side("backend", "测试", "Q"), "backend"),  # id 重复
        (side("qa", "后端", "Q"), "后端"),  # 名字重复
        (side("后端", "测试", "Q"), "后端"),  # 用了别人的名字当 id
        (side("a/b", "测试", "Q"), "a/b"),
        (side("qa", "测试", "L"), "L"),  # 编号前缀和后端的一样
        (side("qa", "测试", "q1"), "q1"),
        (side("qa", "测试", "Q", log=""), "测试"),
        (side("qa", "测试", "Q", plan="qa_plan.md"), "测试"),
    ]
    for role, message in cases:
        change_roles(repo, role)
        with pytest.raises(ValueError, match=message):
            init_project(repo, "示例")
        (repo / ROLES).write_text(original, encoding="utf-8")
    assert {path for path in repo.rglob("*") if ".collab" not in path.parts} == before


def test_posts_belong_to_the_right_role(repo: Path) -> None:
    change_roles(repo, side("qa", "后端-测试", "Q"), side("dev", "Dev", "V"))
    write_post(repo, "后端-测试")
    write_post(repo, "第三方", "第三方（代用户定稿）")
    write_post(repo, "Dev", "DevOps")
    assert "DevOps" in authors(repo, "Dev")  # 认不出是谁的照样列出来
    assert authors(repo, "后端") == ["后端-测试", "第三方（代用户定稿）", "DevOps"]
    assert authors(repo, "后端-测试") == ["第三方（代用户定稿）", "DevOps"]
    assert authors(repo, "第三方") == ["后端-测试", "DevOps"]
    new_post(repo, "后端-测试", "没写完", "提议", topic="try")
    assert drafts(repo, "后端") == [] and len(drafts(repo, "后端-测试")) == 1
    # 名字里有空格的，也不能被短的那个认领；用 id 发帖，署名还是显示名
    change_roles(repo, side("ui", "后端 界面", "U"))
    write_post(repo, "后端 界面")
    assert authors(repo, "后端")[-1] == "后端 界面" and "后端 界面" not in authors(repo, "ui")
    assert "· 后端-测试 ·" in write_and_read(repo, "qa")


def test_local_state_survives_a_new_name(repo: Path) -> None:
    write_post(repo, "前端")
    assert len(check(repo, "后端")) == 1
    register(repo, "后端", "claude", method="cli")
    change_roles(repo, backend="核心")
    assert find_role(repo, "backend").name == "核心"
    assert check(repo, "核心") == [] and set(load_addresses(repo)) == {"backend"}
    assert load_addresses(repo)["backend"].name == "核心"
    with pytest.raises(ValueError, match="前端.*没登记|前端.*还没"):
        notify(repo, "核心", "前端", write_post(repo, "核心"), "看下", trigger="user")


def test_projects_without_ids_keep_working(repo: Path) -> None:
    data = json.loads((repo / ROLES).read_text(encoding="utf-8"))
    for role in data["roles"]:
        del role["id"]
    data["roles"] = [data["roles"][0] | {"name": f"后端-{number}"} for number in (1, 2)] + data["roles"][1:]
    (repo / ROLES).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    register(repo, "后端-1", "claude", method="cli")
    check(repo, "后端-1")
    assert set(load_addresses(repo)) == {"后端-1"} and (repo / ".collab/seen-后端-1.json").exists()
