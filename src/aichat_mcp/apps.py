"""每家 Agent 软件自己的设置：一家一个 ``agents/<软件>.json``，这里按键取，如 ``setting("codex", "cli.program")``。

软件更新改了参数、工具名或输出格式，只改那个文件；加一家就加一个文件，都不用改代码。各个键的意思见 ``agents/README.md``。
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
    """按 ``cli.program`` 这样的键一层层往里找，没有就返回 ``None``。"""
    for part in key.split("."):
        data = data.get(part) if isinstance(data, dict) else None
    return data


def setting(app: str, key: str, default: Any = None) -> Any:
    found = look_up(_pack(app), key)
    return default if found is None else found


def wording(app: str, key: str, **values: object) -> str:
    """设置里给 Agent 看的话，按当前语言取，没有就用英文。"""
    texts = setting(app, key, {})
    return fill(texts.get(i18n.current()) or texts.get(i18n.FALLBACK, ""), values)


def fill(value: Any, values: dict[str, Any]) -> Any:
    """填好设置里的占位，列表和字典也一层层填。

    整个值就是一个 ``{{名字}}`` 时原样换成那个值，可以不是文字；``{{toml:名字}}`` 写成 TOML；``{{posix:名字}}`` 把路径写成正斜杠；
    ``{{path:相对路径}}`` 是临时配置文件夹 ``folder`` 里的路径。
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
    """写成 TOML。文字优先用单引号，因为 Windows 的 ``.cmd`` 会弄乱双引号。"""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}={toml(item)}" for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml, value)) + "]"
    return f"'{value}'" if "'" not in value else json.dumps(value, ensure_ascii=False)


def merge(mine: Any, ours: Any) -> Any:
    """把 ``ours`` 加进 ``mine``：字典逐项合并，列表接在后面，其余用 ``ours``。``mine`` 里别的内容都留着；两边类型对不上就报错。"""
    if isinstance(ours, dict | list) and not isinstance(mine, type(ours) | None):
        raise ValueError(mine)
    if isinstance(ours, dict):
        mine = mine or {}
        return mine | {key: merge(mine.get(key), item) for key, item in ours.items()}
    return [*(mine or []), *ours] if isinstance(ours, list) else ours
