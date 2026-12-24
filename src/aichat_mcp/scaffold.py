"""项目脚手架初始化模块（``init``）：按内置模板补全协作文档骨架，严守不覆盖已有文件原则。

模板分两处：各种工作流共用的在 ``languages/<语言>/template/``，某种工作流专有的在 ``workflows/<工作流>/<语言>/``。
"""

import json
import re
from datetime import datetime
from pathlib import Path

from aichat_mcp import i18n
from aichat_mcp.project import ROLES_FILE, THREADS, Role, dump_roles, project_language, write_lock, write_text

WORKFLOWS = Path(__file__).parent / "workflows"
WORKFLOW = "software"  # 目前只有这一种，有第二种时再让 init 选
RESERVED = {"collab", "reviews"}


def default_roles() -> dict[str, dict]:
    """工作流默认的角色：``{键: {name, agent, folder, prefix}}``，``folder`` 为空表示没有自己的计划和记录。"""
    return json.loads((WORKFLOWS / WORKFLOW / "workflow.json").read_text(encoding="utf-8"))["roles"]


def init_project(
    repo: Path,
    name: str,
    *,
    backend: str = "",
    frontend: str = "",
    reviewer: str = "",
    backend_folder: str = "",
    frontend_folder: str = "",
    backend_prefix: str = "",
    frontend_prefix: str = "",
    language: str = "",
) -> tuple[list[str], list[str]]:
    """在目标仓库初始化协作文档骨架，仅补齐缺失文件。

    角色的几个参数不写时，用工作流的默认值。
    ``language`` 是语言包的名字，不写就用这台电脑的语言；项目已经定过语言时以 ``roles.json`` 为准。

    Returns:
        二元组 ``(created, kept)``，分别为本次新建与已存在且保留未动的相对路径列表。
    """
    chosen = i18n.find_language(language) if language else i18n.current()
    if chosen is None:
        raise ValueError(i18n.tr("init.no_pack", language=language, known=i18n.join(i18n.languages())))
    given = {
        "backend": {"agent": backend, "folder": backend_folder, "prefix": backend_prefix},
        "frontend": {"agent": frontend, "folder": frontend_folder, "prefix": frontend_prefix},
        "reviewer": {"agent": reviewer},
    }
    with i18n.speaking(chosen), i18n.speaking(project_language(repo)):
        return _init(repo, name, {
            key: _role(default | {field: value for field, value in given[key].items() if value})
            for key, default in default_roles().items()
        })


def _role(settings: dict) -> Role:
    names, folder, prefix = settings["name"], settings["folder"], settings["prefix"]
    name = names.get(i18n.current()) or names[i18n.FALLBACK]
    if not folder:
        return Role(name, settings["agent"])
    if not re.fullmatch(r"[A-Za-z][\w-]*", folder) or folder.lower() in RESERVED:
        raise ValueError(i18n.tr("init.bad_folder", folder=folder))
    if not re.fullmatch(r"[A-Z]+", prefix):
        raise ValueError(i18n.tr("init.bad_prefix", prefix=prefix))
    return Role(name, settings["agent"], f"docs/{folder}/{folder}_plan.md", f"docs/{folder}/{folder}_log", prefix)


def _init(repo: Path, name: str, roles: dict[str, Role]) -> tuple[list[str], list[str]]:
    sides = [role for role in roles.values() if role.plan]
    if any(len(set(used)) < len(sides) for used in ([s.plan.lower() for s in sides], [s.prefix for s in sides])):
        raise ValueError(i18n.tr("init.same"))
    files = _build(name, roles)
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


def _templates() -> dict[str, Path]:
    """``{相对路径: 模板文件}``。后面的盖过前面的：缺译文时用英文，工作流有同名文件时用工作流的。"""
    languages = (i18n.FALLBACK, i18n.current())
    folders = [i18n.FOLDER / language / "template" for language in languages]
    folders += [WORKFLOWS / WORKFLOW / language for language in languages]
    return {
        path.relative_to(folder).as_posix(): path
        for folder in folders for path in sorted(folder.rglob("*")) if path.is_file()
    }


def _build(name: str, roles: dict[str, Role]) -> dict[str, str]:
    """基于模板渲染全部目标文件，返回 ``{相对路径: 文件内容}`` 映射。"""
    now = datetime.now()
    templates = _templates()
    sides = [role for role in roles.values() if role.plan]
    values = {
        "project": name,
        "date": f"{now:%Y-%m-%d}",
        "time": f"{now:%m-%d %H:%M}",
        "document_rows": "\n".join(_document_rows(templates["side/document_rows.md"], side) for side in sides),
    }
    for key, role in roles.items():
        values |= {key: role.agent, f"{key}_mark": _reply_mark(role.agent)}
        if role.plan:
            values[f"{key}_folder"] = f"{Path(role.plan).parent.as_posix()}/"
    files = {ROLES_FILE: dump_roles(list(roles.values()), i18n.current())}
    for relative, path in templates.items():
        if not relative.startswith("side/"):
            # 模板源文件名不带前导点，避免其在本仓库执行检查时误生效
            target = "." + relative if relative == "markdownlint.jsonc" else relative
            files[target] = _fill(path, values)
    for side in sides:
        own = values | {
            "side": side.name,
            "prefix": side.prefix,
            "anchor": side.prefix.lower(),
            "plan": Path(side.plan).name,
            "log": Path(side.log).name,
        }
        files[side.plan] = _fill(templates["side/plan.md"], own)
        files[f"{side.log}/README.md"] = _fill(templates["side/log.md"], own)
    return files


def _document_rows(path: Path, side: Role) -> str:
    links = {"plan_link": side.plan.removeprefix("docs/"), "log_link": side.log.removeprefix("docs/"), "side": side.name}
    return _fill(path, links).rstrip("\n")


def _reply_mark(agent: str) -> str:
    """生成正式审查回复文件名的代理后缀（Codex 按历史惯例映射为 ``gpt``）。"""
    mark = re.sub(r"\W+", "_", agent.lower()).strip("_")
    return "gpt" if mark == "codex" else mark


def _fill(path: Path, values: dict[str, str]) -> str:
    """填好模板里的占位：``{{word:键}}`` 从 ``words.json`` 取，和代码认的是同一个词；其余从 ``values`` 取。"""
    def fill(match: re.Match[str]) -> str:
        kind, _, key = match[1].rpartition(":")
        return i18n.word(key) if kind == "word" else values[key]

    return re.sub(r"\{\{(.+?)\}\}", fill, path.read_text(encoding="utf-8"))
