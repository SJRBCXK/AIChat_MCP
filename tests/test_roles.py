"""角色：数量和名字不限，每个长期窗口就是一个角色。"""

import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from aichat_mcp import server
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.delivery import notify
from aichat_mcp.posts import check, drafts, read_posts, thread_files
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


def test_each_computer_writes_its_own_files(repo: Path) -> None:
    """两台电脑各写各的，除了往来索引没有同名文件要合并；合到一起后，读的时候按时间排。"""
    def snapshot(place: Path) -> dict[str, bytes]:
        return {path.relative_to(place).as_posix(): path.read_bytes() for path in (place / "docs").rglob("*") if path.is_file()}

    change_roles(repo, side("gui-mac", "前端-Mac", "FM", machine="mac"))
    init_project(repo, "示例")
    mac = repo / "mac"
    shutil.copytree(repo / "docs", mac / "docs")
    before, where = snapshot(repo), []
    for minute, place, role, anchor in ((0, repo, "前端", "same"), (1, mac, "前端-Mac", "same"), (2, repo, "后端", ""), (3, mac, "前端-Mac", "")):
        now = datetime(2026, 12, 29, 12, minute)
        where.append(new_post(place, role, f"第{minute}帖", "通知", topic="t", anchor=anchor, now=now).where.rpartition("/")[2])
        new_log(place, role, "记录", now=now)
        new_plan_item(place, role, "事项", now=now)
    # 两边起了一样的锚点也分得清
    assert where == ["2026-12-29.md#same", "2026-12-29-mac.md#same-mac", "2026-12-29.md#t-120200", "2026-12-29-mac.md#t-120300-mac"]
    here, there = ({file for file, data in snapshot(place).items() if before.get(file) != data} for place in (repo, mac))
    assert here & there == {"docs/collab/threads.md"}
    for file in there - here:  # 合并就是把那边的文件拿过来
        (repo / file).write_bytes((mac / file).read_bytes())
    assert [post.title.split(" · ")[1] for post in read_posts(repo)] == ["第0帖", "第1帖", "第2帖", "第3帖"]
    reply = new_post(repo, "后端", "回", "回复", reply_to="same-mac", now=datetime(2026, 12, 29, 13))
    assert "[前端-Mac · 通知](2026-12-29-mac.md#same-mac)" in (repo / reply.where.split("#")[0]).read_text(encoding="utf-8")
    assert len(drafts(repo, "前端-Mac")) == 2 and len(drafts(repo, "前端")) == 1  # 不会把「前端-Mac」的算成「前端」的


def test_another_computer_cannot_be_notified(repo: Path) -> None:
    """对方在另一台电脑上：说明送不到、那边怎么看到，不提建联。两台电脑之间哪个方向都一样。"""
    change_roles(repo, side("gui-mac", "前端-Mac", "FM", machine="mac"), side("lib-mac", "后端-Mac", "LM", machine="mac"))
    made = new_post(repo, "后端", "试", "通知", topic="t", anchor="t")
    path = repo / made.where.split("#")[0]
    path.write_text(path.read_text(encoding="utf-8").replace(made.placeholder, "**下一步**\n\n- 后端、前端-Mac、后端-Mac：看"), encoding="utf-8")
    for sender, to, message in (("后端", "前端-Mac", "另一台电脑"), ("前端-Mac", "后端", "另一台电脑"), ("后端-Mac", "前端-Mac", "还没建联")):
        with pytest.raises(ValueError, match=message):
            notify(repo, sender, to, "t", "看下", trigger="user")


def test_the_computer_name_is_used_in_file_names(repo: Path) -> None:
    original = (repo / ROLES).read_bytes()
    for bad in ("Mac", "2", "my-mac", "a b", "../x"):  # 数字开头会和续卷混在一起
        change_roles(repo, side("x", "甲", "X", machine=bad))
        with pytest.raises(ValueError, match="machine"):
            find_role(repo, "后端")
        (repo / ROLES).write_bytes(original)
    names = ["2026-12-28-mac.md", "2026-12-29.md", "2026-12-29-2.md", "2026-12-29-10.md", "2026-12-29-mac.md", "2026-12-29-mac-2.md"]
    for name in reversed([*names, "2026-12-29-Mac.txt", "2026-12-29-my-mac.md"]):
        (repo / "docs/collab/threads" / name).write_text("", encoding="utf-8")
    assert [path.name for path in thread_files(repo)] == names
    assert "machine" not in original.decode()  # 用不到的项目里不出现
