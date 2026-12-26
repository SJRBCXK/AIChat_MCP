"""Agent 软件配置加载与模板插值模块：按点分路径读取 ``agents/<软件>.json``。

软件升级调整参数、工具名或输出格式，或新增 Agent 适配时，仅需维护对应 JSON 配置，无需改动 Python 代码；
完整键定义见 ``agents/README.md``。
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from aichat_mcp import i18n

FOLDER = Path(__file__).parent / "agents"


@cache
def names() -> tuple[str, ...]:
    return tuple(sorted(path.stem for path in FOLDER.glob("*.json")))


@cache
def _pack(app: str) -> dict:
    return json.loads((FOLDER / f"{app}.json").read_text(encoding="utf-8")) if app in names() else {}


def look_up(data: object, key: str) -> Any:
    """按点分键路径（如 ``cli.program``）逐层查找字典值；路径不存在或中途非字典时返回 ``None``。"""
    for part in key.split("."):
        data = data.get(part) if isinstance(data, dict) else None
    return data


def setting(app: str, key: str, default: Any = None) -> Any:
    found = look_up(_pack(app), key)
    return default if found is None else found


def wording(app: str, key: str, **values: object) -> str:
    """读取配置中面向 Agent 的多语言提示文本，优先使用当前语言，缺失时回退英文并执行占位插值。"""
    texts = setting(app, key, {})
    return fill(texts.get(i18n.current()) or texts.get(i18n.FALLBACK, ""), values)


def fill(value: Any, values: dict[str, Any]) -> Any:
    """递归填充配置结构中的模板占位符（支持字典、列表与字符串）。

    整值为单个 ``{{name}}`` 时保留原始值类型；``{{toml:name}}`` 序列化为 TOML；``{{posix:name}}`` 转为 POSIX 路径；
    ``{{path:rel}}`` 解析为临时配置目录 ``folder`` 下的完整路径。
    """
    if isinstance(value, dict):
        return {key: fill(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [fill(item, values) for item in value]
    if not isinstance(value, str):
        return value
    if whole := re.fullmatch(r"\{\{(\w+)\}\}", value):
        return values[whole[1]]

    def text(match: re.Match[str]) -> str:
        kind, _, name = match[1].rpartition(":")
        if kind == "path":
            return str(values["folder"] / name)
        if kind == "posix":
            return Path(values[name]).as_posix()
        return toml(values[name]) if kind == "toml" else str(values[name])

    return re.sub(r"\{\{(.+?)\}\}", text, value)


def toml(value: Any) -> str:
    """将配置值序列化为 TOML 字面量；字符串优先使用单引号以规避 Windows ``.cmd`` 对双引号的转义问题。"""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}={toml(item)}" for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml, value)) + "]"
    return f"'{value}'" if "'" not in value else json.dumps(value, ensure_ascii=False)


def merge(mine: Any, ours: Any) -> Any:
    """将 ``ours`` 递归合入 ``mine``：字典按键合并、列表顺次追加、其余类型由 ``ours`` 覆盖；容器类型冲突时抛出 ``ValueError``。"""
    if isinstance(ours, dict | list) and not isinstance(mine, type(ours) | None):
        raise ValueError(mine)
    if isinstance(ours, dict):
        mine = mine or {}
        return mine | {key: merge(mine.get(key), item) for key, item in ours.items()}
    return [*(mine or []), *ours] if isinstance(ours, list) else ours
