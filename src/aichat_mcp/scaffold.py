"""项目脚手架初始化模块（``init``）：按内置模板补全协作文档骨架，严守不覆盖已有文件原则。

模板分两处：各种工作流共用的在 ``languages/<语言>/template/``，某种工作流专有的在 ``workflows/<工作流>/<语言>/``。
"""

import json
import re
from datetime import datetime
from pathlib import Path

from aichat_mcp import i18n
from aichat_mcp.project import ROLES_FILE, THREADS, Role, dump_roles, project_language, read_roles, read_text, write_lock, write_text

WORKFLOWS = Path(__file__).parent / "workflows"
WORKFLOW = "software"  # 目前只有这一种，有第二种时再让 init 选
RESERVED = {"collab", "reviews"}


def default_roles() -> dict[str, dict]:
    """读取当前工作流的默认角色定义映射（``{id: {name, agent, duty, folder}}``，含各语言本地化文案）。"""
    return json.loads((WORKFLOWS / WORKFLOW / "workflow.json").read_text(encoding="utf-8"))["roles"]


def init_project(
    repo: Path,
    name: str,
    given: list[dict[str, str]] | None = None,
    *,
    language: str = "",
) -> tuple[list[str], list[str]]:
    """在目标仓库初始化协作文档骨架，仅补齐缺失文件。

    ``given`` 一方一条，几方都行，各项的意思和不写时怎么办见 ``_new_role``；不传就用工作流默认的几方。
    项目已经有 ``roles.json`` 时以它为准，再传 ``given`` 会报错；里面新加的角色会补上计划和记录。
    ``language`` 是语言包的名字，不写就用这台电脑的语言；项目已经定过语言时以 ``roles.json`` 为准。

    Returns:
        二元组 ``(created, kept)``，分别为本次新建与已存在且保留未动的相对路径列表。
    """
    chosen = i18n.find_language(language) if language else i18n.current()
    if chosen is None:
        raise ValueError(i18n.tr("init.no_pack", language=language, known=i18n.join(i18n.languages())))
    with i18n.speaking(chosen), i18n.speaking(project_language(repo)):
        if (repo / ROLES_FILE).exists():
            if given:
                raise ValueError(i18n.tr("init.already", file=ROLES_FILE))
            roles = read_roles(repo)
            _check_new_files(repo, roles)
            return _init(repo, name, roles, {})
        given = given or [{"name": in_current_language(default["name"]), "agent": default["agent"]} for default in default_roles().values()]
        roles = [_new_role(item) for item in given]
        _check_different(roles)
        duties = {role.id: item.get("duty", "") for role, item in zip(roles, given)}
        return _init(repo, name, roles, duties)


def _new_role(given: dict[str, str]) -> Role:
    """校验并构造新项目的单个角色：``name`` 与 ``agent`` 必填，命中默认角色时自动补全 ``folder`` 与 ``id``。

    ``folder`` 显式为空表示不建独立计划和记录；缺省 ``prefix`` 取文件夹首字母大写，缺省 ``id`` 取小写文件夹名。
    """
    for key in ("name", "agent"):
        if not given[key].strip() or re.search(r"[|·\n]", given[key]):  # 要写进表格和帖子标题
            raise ValueError(i18n.tr("init.bad_text", key=key, text=given[key]))
    name = given["name"].strip()
    key, default = _default_for(name, given.get("id", ""))
    folder = given.get("folder", default.get("folder"))
    if folder is None:
        raise ValueError(i18n.tr("init.no_folder", name=name))
    if folder and (not re.fullmatch(r"[A-Za-z][\w-]*", folder, re.ASCII) or folder.lower() in RESERVED):
        raise ValueError(i18n.tr("init.bad_folder", folder=folder))
    id = given.get("id") or key or folder.lower()
    if not re.fullmatch(r"[A-Za-z][\w-]*", id, re.ASCII):  # 要用在文件名里
        raise ValueError(i18n.tr("init.bad_id", name=name, id=id))
    if not folder:
        return Role(id, name, given["agent"].strip())
    prefix = given.get("prefix") or folder[0].upper()
    if not re.fullmatch(r"[A-Z]+", prefix):
        raise ValueError(i18n.tr("init.bad_prefix", prefix=prefix))
    return Role(id, name, given["agent"].strip(), f"docs/{folder}/{folder}_plan.md", f"docs/{folder}/{folder}_log", prefix)


def _default_for(name: str, id: str) -> tuple[str, dict]:
    """按角色 ``id`` 或各语言名称匹配工作流默认角色，返回 ``(默认 id, 配置)``；未命中返回空。"""
    for key, default in default_roles().items():
        if key == id or name.casefold() in {key, *(text.casefold() for text in default["name"].values())}:
            return key, default
    return "", {}


def _check_different(roles: list[Role]) -> None:
    """校验角色列表的显示名、``id``、计划目录（不区分大小写）与编号前缀互不冲突。"""
    for number, other in enumerate(roles):
        for one in roles[:number]:
            if one.plan and one.plan.casefold() == other.plan.casefold():
                raise ValueError(i18n.tr("init.same_folder", one=one.name, other=other.name))
            if one.plan and one.prefix == other.prefix:
                raise ValueError(i18n.tr("init.same_prefix", one=one.name, other=other.name, value=other.prefix))
            for value in (other.name, other.id):
                if value.casefold() in (one.name.casefold(), one.id.casefold()):
                    raise ValueError(i18n.tr("init.same_role", one=one.name, other=other.name, value=value))


def in_current_language(texts: dict[str, str]) -> str:
    """从多语言字典中选择当前语言文本，缺失时回退至默认英文。"""
    return texts.get(i18n.current()) or texts[i18n.FALLBACK]


def _check_new_files(repo: Path, roles: list[Role]) -> None:
    """校验手工编辑 ``roles.json`` 后待补建计划／记录的角色路径规范与前缀唯一性；已有文件保持兼容不干预。"""
    for role in roles:
        if not (role.plan or role.log) or all((repo / file).exists() for file in (role.plan, role.log) if file):
            continue
        shape = re.fullmatch(r"(docs/[^/]+)/[^/]+\.md\n\1/[^/]+", f"{role.plan}\n{role.log}")  # 模板里的链接照这个位置写
        if not shape:
            raise ValueError(i18n.tr("init.bad_paths", name=role.name))
        if not re.fullmatch(r"[A-Z]+", role.prefix):
            raise ValueError(i18n.tr("init.bad_prefix", prefix=role.prefix))
        if other := next((other for other in roles if role.prefix == other.prefix and role.plan != other.plan), None):
            raise ValueError(i18n.tr("init.same_prefix", one=other.name, other=role.name, value=role.prefix))


def missing_rows(repo: Path) -> list[str]:
    """检查新增角色在 ``CLAUDE.md`` 与 ``docs/README.md`` 中缺失的分工与文档索引行，生成手工补齐提示（不自动修改用户定稿文件）。"""
    def read(file: str) -> str:
        return read_text(repo / file) if (repo / file).exists() else ""

    roles, rules, index = read_roles(repo), read("CLAUDE.md"), read("docs/README.md")
    unknown = [role.name for role in roles if not re.search(rf"\|\s*\**{re.escape(role.name)}\**\s*\|", rules)]
    rows = [
        row for role in roles if role.plan and role.log
        for row in _document_rows(_templates()["side/document_rows.md"], role).splitlines()
        if row.split("|")[1].strip() not in index
    ]
    lines = [i18n.tr("init.add_roles", names=i18n.join(unknown))] if unknown else []
    return lines + ([i18n.tr("init.add_rows"), *dict.fromkeys(rows)] if rows else [])


def _init(repo: Path, name: str, roles: list[Role], duties: dict[str, str]) -> tuple[list[str], list[str]]:
    """``duties`` 是 ``{角色 id: 负责什么}``，只写进 ``CLAUDE.md``，免得两处不一致。"""
    files = _build(name, roles, duties)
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
    """收集并按优先级合并模板映射（通用英文 → 通用目标语言 → 工作流英文 → 工作流目标语言，后者覆盖前者）。"""
    languages = (i18n.FALLBACK, i18n.current())
    folders = [i18n.FOLDER / language / "template" for language in languages]
    folders += [WORKFLOWS / WORKFLOW / language for language in languages]
    return {
        path.relative_to(folder).as_posix(): path
        for folder in folders for path in sorted(folder.rglob("*")) if path.is_file()
    }


def _build(name: str, roles: list[Role], duties: dict[str, str]) -> dict[str, str]:
    """基于模板渲染全部目标文件，返回 ``{相对路径: 文件内容}`` 映射。"""
    now = datetime.now()
    templates = _templates()
    sides = [role for role in roles if role.plan and role.log]
    folders = {role.id: f"{Path(role.plan).parent.as_posix()}/" for role in sides}
    values = {
        "project": name,
        "date": f"{now:%Y-%m-%d}",
        "time": f"{now:%m-%d %H:%M}",
        "document_rows": "\n".join(_document_rows(templates["side/document_rows.md"], side) for side in sides),
        "sides": i18n.join(role.name for role in roles),
        "folders": i18n.join(f"{role.name} `{folders[role.id]}`" for role in sides) or "—",
        "first": roles[0].name,
        "first_id": roles[0].id,
        "last": roles[-1].name,
    }
    each = [
        {"side": role.name, "agent": role.agent, "duty": _duty(role, duties), "folder": folders.get(role.id, "")}
        for role in roles
    ]
    files = {ROLES_FILE: dump_roles(roles, i18n.current())}
    for relative, path in templates.items():
        if not relative.startswith("side/"):
            # 模板源文件名不带前导点，避免其在本仓库执行检查时误生效
            target = "." + relative if relative == "markdownlint.jsonc" else relative
            files[target] = _fill(path, values, each)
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


def _duty(role: Role, duties: dict[str, str]) -> str:
    """分工表里「做什么」那一格：用户说的，没说就用默认的，再没有就留着待填。"""
    said = " ".join(duties.get(role.id, "").split()) or in_current_language(_default_for(role.name, role.id)[1].get("duty", {i18n.FALLBACK: ""}))
    return said.replace("|", "\\|") or i18n.word("init.to_fill")


def _fill(path: Path, values: dict[str, str], each: list[dict[str, str]] | None = None) -> str:
    """渲染模板中的占位符（``{{word:<key>}}`` 读取 ``words.json`` 首词，其余读取 ``values``）与按角色展开行。

    ``{{each:role}}`` 对全部角色逐行展开，``{{each:folder}}`` 仅对拥有独立目录的角色展开。
    """
    def fill(text: str, values: dict[str, str]) -> str:
        def one(match: re.Match[str]) -> str:
            kind, _, key = match[1].rpartition(":")
            return i18n.word(key) if kind == "word" else values[key]

        return re.sub(r"\{\{(.+?)\}\}", one, text)

    def repeat(match: re.Match[str]) -> str:
        return "".join(fill(match[2], values | side) for side in each or [] if match[1] == "role" or side["folder"])

    text = re.sub(r"^\{\{each:(role|folder)\}\}(.*\n)", repeat, path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    return fill(text, values)
