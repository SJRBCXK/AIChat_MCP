"""init：给项目搭好协作文档。已有的文件一律不动，只补缺的。"""

import re
from datetime import datetime
from pathlib import Path

from aichat_mcp.project import ROLES_FILE, THREADS, Role, dump_roles, write_lock, write_text

TEMPLATE = Path(__file__).parent / "template"
RESERVED = {"collab", "reviews"}


def init_project(
    repo: Path,
    name: str,
    *,
    backend: str = "Claude",
    frontend: str = "Codex",
    reviewer: str = "Antigravity",
    backend_folder: str = "backend",
    frontend_folder: str = "frontend",
    backend_prefix: str = "B",
    frontend_prefix: str = "F",
) -> tuple[list[str], list[str]]:
    """返回（新建的文件，原来就有、没动的文件）。"""
    for folder in (backend_folder, frontend_folder):
        if not re.fullmatch(r"[A-Za-z][\w-]*", folder) or folder.lower() in RESERVED:
            raise ValueError(f"文件夹名「{folder}」不能用：要以英文字母开头，不含斜杠，也不能是 collab、reviews")
    for prefix in (backend_prefix, frontend_prefix):
        if not re.fullmatch(r"[A-Z]+", prefix):
            raise ValueError(f"编号前缀「{prefix}」不能用：只能是大写英文字母")
    if backend_folder.lower() == frontend_folder.lower() or backend_prefix == frontend_prefix:
        raise ValueError("后端和前端的文件夹、编号前缀都不能相同")

    sides = [
        _side("后端", backend, backend_folder, backend_prefix),
        _side("前端", frontend, frontend_folder, frontend_prefix),
    ]
    files = _build(name, sides, Role("第三方", reviewer))
    if not any((repo / THREADS).glob("*.md")):
        files[f"{THREADS}/.gitkeep"] = ""  # Git 不记录空文件夹
    created, kept = [], []
    if all((repo / relative).exists() for relative in files):
        return created, sorted(files)
    with write_lock(repo):
        for relative, text in files.items():
            if (repo / relative).exists():
                kept.append(relative)
            else:
                write_text(repo / relative, text)
                created.append(relative)
    return sorted(created), sorted(kept)


def _side(name: str, agent: str, folder: str, prefix: str) -> Role:
    return Role(name, agent, f"docs/{folder}/{folder}_plan.md", f"docs/{folder}/{folder}_log", prefix)


def _build(name: str, sides: list[Role], reviewer: Role) -> dict[str, str]:
    """算出全部文件：{相对路径: 内容}。"""
    now = datetime.now()
    backend, frontend = sides
    values = {
        "项目名": name,
        "日期": f"{now:%Y-%m-%d}",
        "时间": f"{now:%m-%d %H:%M}",
        "后端": backend.agent,
        "前端": frontend.agent,
        "第三方": reviewer.agent,
        "后端目录": f"{Path(backend.plan).parent.as_posix()}/",
        "前端目录": f"{Path(frontend.plan).parent.as_posix()}/",
        "后端标记": _reply_mark(backend.agent),
        "前端标记": _reply_mark(frontend.agent),
        "文档行": "\n".join(_document_rows(side) for side in sides),
    }
    files = {ROLES_FILE: dump_roles([*sides, reviewer])}
    for path in sorted(TEMPLATE.rglob("*")):
        relative = path.relative_to(TEMPLATE).as_posix()
        if path.is_file() and not relative.startswith("side/"):
            # 模板里不带点，免得这份配置在本仓库里生效
            target = "." + relative if relative == "markdownlint.jsonc" else relative
            files[target] = _fill(path, values)
    for side in sides:
        own = values | {
            "方": side.name,
            "前缀": side.prefix,
            "锚点": side.prefix.lower(),
            "计划": Path(side.plan).name,
            "记录": Path(side.log).name,
        }
        files[side.plan] = _fill(TEMPLATE / "side/plan.md", own)
        files[f"{side.log}/README.md"] = _fill(TEMPLATE / "side/log.md", own)
    return files


def _document_rows(side: Role) -> str:
    plan, log = side.plan.removeprefix("docs/"), side.log.removeprefix("docs/")
    return (
        f"| [`{plan}`]({plan}) | 所有参与者 | {side.name}的计划：主表、架构、未完成事项的详情 | 现状 | 事项、排期或状态变了 |\n"
        f"| [`{log}/`]({log}/README.md) | 所有参与者 | {side.name}的按日执行记录 | 记录 | 每做完一步 |"
    )


def _reply_mark(agent: str) -> str:
    """正式回复的文件名后缀。Codex 沿用 PlotLib 的叫法 gpt。"""
    mark = re.sub(r"\W+", "_", agent.lower()).strip("_")
    return "gpt" if mark == "codex" else mark


def _fill(path: Path, values: dict[str, str]) -> str:
    return re.sub(r"\{\{(.+?)\}\}", lambda match: values[match[1]], path.read_text(encoding="utf-8"))
