"""对话标识解析与深链拼装模块：建联时自动识别调用方对话编号，投递时生成重连链接。

客户端标识、编号提取来源、本地存储路径与协议链接模板均声明在 ``agents/<软件>.json`` 中，本模块仅执行规则解析与校验。
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from fnmatch import fnmatchcase
from itertools import takewhile
from pathlib import Path
from typing import Any

from aichat_mcp import apps, rounds


@dataclass(frozen=True)
class Caller:
    """当前 MCP 工具调用方的上下文元数据快照。"""

    client: str  # MCP 客户端上报的名称
    meta: Mapping[str, Any]  # 本次调用附带的请求元信息
    env: Mapping[str, str]  # 本服务进程的环境变量视图


def current(app: str, place: dict[str, Any], caller: Caller | None, chat_name: str = "") -> str:
    """解析当前调用方对应的本地对话编号；无法确认或本机不存在对应会话文件时返回空字符串。

    若客户端标识与目标软件不匹配（替其他角色代登记），则不采集编号以免误绑自身对话；
    若客户端经共享进程转发而未携带编号，则按 ``chat_name`` 查询唯一运行中会话。
    """
    if caller is None or "open" not in place or not is_from(app, caller):
        return ""
    if relayed(app, place, caller):
        named = running(place, chat_name)
        found = named[0] if len(named) == 1 else ""
    elif any(_look_up(caller, where) != value for where, value in place.get("made_in", {}).items()):
        return ""
    else:
        found = given(app, caller)
    return found if exists(app, found) else ""


def relayed(app: str, place: dict[str, Any], caller: Caller) -> bool:
    """判断当前调用是否经宿主共享 MCP 进程转发（未携带对话编号且目标位置配置了 ``running`` 反查规则）。"""
    return "running" in place and is_from(app, caller) and not given(app, caller)


def given(app: str, caller: Caller) -> str:
    """提取客户端本次传入的原始对话编号（未经存在性校验）；未传入时返回空字符串。"""
    return _look_up(caller, apps.setting(app, "conversation.id", ""))


def running(place: dict[str, Any], chat_name: str) -> list[str]:
    """扫描宿主记录的活跃会话文件，返回标题匹配 ``chat_name`` 的唯一去重对话编号列表。"""
    files, wanted, id = (place["running"][key] for key in ("files", "match", "id"))
    wanted = apps.fill(wanted, {"chat": chat_name})
    found = {}
    for path in Path.home().glob(files):
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):  # 正在写，或者对话刚结束
            continue
        if all(" ".join(str(apps.look_up(saved, key)).split()) == value for key, value in wanted.items()):
            found[str(apps.look_up(saved, id))] = path
    return list(found)


def is_from(app: str, caller: Caller) -> bool:
    """判断调用是否来自 ``app`` 自身的桌面／IDE 窗口会话（后台 CLI 会话除外）。"""
    return bool(rule(app, caller.client)) and rounds.BACKGROUND not in caller.env


def rule(app: str, client: str) -> str:
    """返回 ``client`` 命中的第一条 ``agents/<app>.json`` 客户端匹配规则；均未命中时返回空字符串。"""
    return next((name for name in apps.setting(app, "client", []) if fnmatchcase(client, name)), "")


def folder(app: str) -> str:
    """返回对话存储路径在用户目录下的静态前缀目录（遇通配符或占位符即截断）；无本地存储时返回空字符串。"""
    parts = apps.setting(app, "conversation.saved", "").split("/")
    return "/".join(takewhile(lambda part: not set(part) & set("*{"), parts))


def exists(app: str, conversation: str) -> bool:
    """校验对话编号格式（仅允许字母、数字、``-`` 与 ``_``，防路径与链接注入）并检查本机是否存在对应会话文件。"""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", conversation):
        return False
    pattern = apps.fill(apps.setting(app, "conversation.saved"), {"conversation": conversation})
    return any(Path.home().glob(pattern))


def link(place: dict[str, Any], conversation: str) -> str:
    """根据位置配置中的 ``open`` 模板拼装目标对话的深链 URI。"""
    return apps.fill(place["open"], {"conversation": conversation})


def from_url(place: dict[str, Any], url: str) -> str:
    """严格按 ``linked.url`` 整串正则校验云端对话网址并提取编号；不匹配时返回空字符串。"""
    before, after = place["linked"]["url"].split("{{conversation}}")
    found = re.fullmatch(rf"{re.escape(before)}([A-Za-z0-9_-]+){re.escape(after)}/?(?:[?#].*)?", url.strip())
    return found[1] if found else ""


def _look_up(caller: Caller, where: str) -> str:
    """按前缀解析取值来源：``meta:<key>`` 取自调用元信息，``env:<key>`` 取自环境变量。"""
    kind, _, name = where.partition(":")
    return str((caller.meta if kind == "meta" else caller.env).get(name) or "")
