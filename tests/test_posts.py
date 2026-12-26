"""check：看别人发的新帖。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest

from aichat_mcp.posts import asks, check, drafts, read_posts
from aichat_mcp.project import Role
from aichat_mcp.records import new_post


def titles(posts: list) -> list[str]:
    return [p.title.split(" · ")[1] if " · " in p.title else p.title for p in posts]


def test_next_step_names_who_has_to_act() -> None:
    roles = [Role(id, name, "Claude", "", "", "") for id, name in (("backend", "后端"), ("tests", "后端-测试"), ("reviewer", "第三方"), ("web", "前端"), ("app", "前端/移动端"))]
    cases = {
        "**下一步**\n- 第三方：复验 B12\n- 用户：看一眼": {"reviewer"},
        "**下一步**\n\n* **第三方**: 复验\n1. `backend`：改": {"reviewer", "backend"},
        "**下一步** 第三方：复验": {"reviewer"},
        "**Next step:** reviewer: verify": {"reviewer"},
        "**下一步**\n- 后端、第三方（有空时：看看）：都看": {"backend", "reviewer"},
        "**下一步**\n- 后端（先问用户、第三方）：改": {"backend"},
        "**下一步**\n- backend and reviewer: look": {"backend", "reviewer"},
        "**下一步**\n- 后端-测试：跑一遍": {"tests"},
        "**下一步**\n- 前端/移动端：接线": {"app"},
        "**下一步**\n- 后端：1) 改完请第三方：看": {"backend"},
        "**下一步**\n- 后端、前端/移动端：接线": {"backend", "app"},  # 名字里有分隔符，合写时也不能拆开
        "**下一步**\n- BACKEND AND 第三方 (soon), 运维：看": {"backend", "reviewer"},
        "**下一步**\n- 运维（问过用户、后端、第三方）：改": set(),
        # 名字前后有别的话，是在说这个角色，不是要它做事
        "**下一步**\n- 第三方 暂无：见上\n- Reviewer does not need to act: closed.\nbackend finished. Note: done\n- Wait for backend: soon": set(),
        "**下一步** 等第三方复验。": set(),
        "**下一步**\n- 无": set(),
        "": set(),
    }
    for text, wanted in cases.items():
        assert {role.id for role in roles if asks(roles, text, role)} == wanted, text


def test_reads_handwritten_headings(repo: Path) -> None:
    """PlotLib 里真实出现过的几种写法都要认得。"""
    (repo / "docs/collab/threads/2026-12-10.md").write_text(
        "# 2026-12-10 往来\n\n"
        "### 2026-12-10 · 正式导出（D05、L65）· 前端 · 接口确认\n\n### 1.1 正文里的小标题\n\n"
        "```markdown\n### 2026-12-10 · 例子 · 后端 · 提议\n```\n\n**下一步** 后端接线。\n\n"
        '<a id="audit"></a>\n\n'
        "### 2026-12-10 · 审查 · 第三方（代用户定稿）· 意见 {#mid-audit}\n\n正文\n",
        encoding="utf-8",
    )
    first, second = read_posts(repo)
    assert (first.author, second.author) == ("前端", "第三方（代用户定稿）")
    assert first.next_step == "**下一步** 后端接线。"
    assert first.where == "docs/collab/threads/2026-12-10.md:3-11"  # 不含下一帖的锚点
    assert second.anchor == "audit"


def test_same_role_can_check_at_the_same_time(repo: Path) -> None:
    new_post(repo, "前端", "甲", "提议", topic="a")
    with ThreadPoolExecutor(8) as pool:
        for done in [pool.submit(check, repo, "后端") for _ in range(80)]:
            done.result()
    assert not list((repo / ".collab").glob("*.tmp*"))


def test_check_lists_each_post_once(repo: Path) -> None:
    def post(role: str, title: str, day: int, finish: bool = True) -> tuple[Path, str]:
        made = new_post(repo, role, title, "提议", topic=title, now=datetime(2026, 12, day, 9))
        path = repo / made.where.split("#")[0]
        if finish:
            path.write_text(path.read_text(encoding="utf-8").replace(made.placeholder, "正文"), encoding="utf-8")
        return path, made.placeholder

    # 第一次用：不按日期截断，只给别人最近的 10 帖
    for number in range(12):
        post("前端", f"旧{number}", 1 + number // 6)
    post("后端", "自己的", 3)
    assert titles(check(repo, "后端", mark_read=False)) == [f"旧{n}" for n in range(2, 12)]
    assert len(check(repo, "后端")) == 10
    assert check(repo, "后端") == []

    # 没写完的不显示，写完再出现；各方的已读互不影响
    path, placeholder = post("第三方", "复验", 3, finish=False)
    assert check(repo, "后端") == []
    assert titles(drafts(repo, "第三方")) == ["复验"] and drafts(repo, "后端") == []
    path.write_text(path.read_text(encoding="utf-8").replace(placeholder, "通过"), encoding="utf-8")
    assert titles(check(repo, "后端")) == ["复验"]
    assert titles(check(repo, "前端")) == ["自己的", "复验"]
    # 本机状态不进 Git
    assert (repo / ".collab/.gitignore").read_text(encoding="utf-8").strip() == "*"

    with pytest.raises(ValueError, match="没有「运维」"):
        check(repo, "运维")
