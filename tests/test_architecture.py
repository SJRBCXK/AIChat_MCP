"""源码架构图 docs/api/architecture.html 是手工维护的：代码改了名字、加了模块，图没跟着改就报错。说明和箭头对不对查不了，靠人看。"""

import ast
import re
from pathlib import Path

from aichat_mcp import apps, i18n

PAGE = Path(__file__).parents[1] / "docs/api/architecture.html"


def problems(page: str) -> list[str]:
    folder = i18n.FOLDER.parent
    files = [(path.stem, path) for path in folder.glob("*.py") if not path.stem.startswith("__")]
    files += [(path.parent.name, path) for path in folder.glob("*/*.py")]  # windows/、macos/ 各画成一个框
    source: dict[str, set[str]] = {}
    for module, path in files:
        source.setdefault(module, set()).update(
            node.name for node in ast.parse(path.read_text(encoding="utf-8")).body if isinstance(node, ast.FunctionDef | ast.ClassDef)
        )
    # 图里每个模块占一行：` posts:{c:1,…,m:[['check','…'],…]},`；server 单独画，写法不同
    drawn = dict(re.findall(r"^ (\w+):\{c:\d.*?,m:\[(.*)\]\},$", page, re.MULTILINE)) | dict(
        re.findall(r"^ wide\('(server)',.*?inner\((.*)$", page, re.MULTILINE)
    )
    drawn.pop("data", None)  # 随包数据，不是模块
    named = {(module, name) for module, body in drawn.items() for name in re.findall(r"\['(\w+)','", body)}
    # 步骤、高亮和时序图里写的 posts.check 这样的名字；addresses.json 这类是文件名，cli.program 这类是 agents/ 里的键
    written = re.findall(r"(?<![.\w])([a-z]\w*)\.(\w+)", page)
    written = [pair for pair in written if all(apps.setting(app, ".".join(pair)) is None for app in apps.names())]
    named |= {(module, name) for module, name in written if module in source and name not in ("py", "json", "md")}
    return [
        *(f"图上没有模块 {module}" for module in source.keys() - drawn.keys()),
        *(f"源码里没有 {module}.{name}" for module, name in named if name not in source.get(module, ())),
    ]


def test_architecture_page_matches_the_code() -> None:
    page = PAGE.read_text(encoding="utf-8")
    assert problems(page) == []
    # 确认真的查得出来：方法改名、步骤里写错、少画一个模块
    for old, new in (("['drafts'", "['draft'"), ("`posts.drafts`", "`posts.draft`"), ("['create_server'", "['create'"), ("\n posts:{", "\n post:{")):
        assert old in page and problems(page.replace(old, new)), old
