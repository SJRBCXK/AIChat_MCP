"""窗口宿主配置加载与匹配模块：读取 ``hosts/<宿主>.json`` 并解析窗口识别、启动链与标题规则。

各宿主窗口类名、程序路径与标题格式变更时仅需调整配置；具体切窗与按键原语由平台实现层承担。
完整键定义见 ``hosts/README.md``。
"""

import json
import sys
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path
from typing import Any

from aichat_mcp import apps

FOLDER = Path(__file__).parent / "hosts"


@cache
def _pack(host: str) -> dict:
    return json.loads((FOLDER / f"{host}.json").read_text(encoding="utf-8"))


def setting(host: str, key: str) -> Any:
    return apps.look_up(_pack(host), key)


def name(host: str) -> str:
    """返回面向用户的宿主显示名称。"""
    return setting(host, "name")


def names() -> list[str]:
    return sorted(path.stem for path in FOLDER.glob("*.json"))


def bundles(host: str) -> list[str]:
    """返回当前操作系统下该宿主的应用包名称列表（如 macOS ``.app``）；未配置时返回空列表。"""
    return setting(host, f"apps.{sys.platform}") or []


def extensions(host: str, id: str) -> str:
    """返回宿主扩展 ``id`` 在用户目录下的安装路径通配模式（``*`` 匹配版本号）；不支持扩展时返回空字符串。"""
    return apps.fill(setting(host, "extensions") or "", {"id": id})


def shows(host: str, title: str, project: str) -> bool:
    """判断窗口标题是否归属指定项目。项目名须匹配完整分段（允许携带工作区后缀，多语言后缀均识别）。"""
    if not names_project(host):
        return True
    return not _names(host, project).isdisjoint(title.split(setting(host, "title.separator")))


def names_project(host: str) -> bool:
    """判断宿主窗口标题是否包含项目名（独立桌面软件通常不包含，跨项目共用窗口）。"""
    return apps.look_up(_pack(host), "title").get("shows_project", True)


def launcher(programs: list[str]) -> str:
    """根据由近及远的父进程路径链识别启动本服务的宿主标识；均未命中时返回空字符串。"""
    return next((host for program in programs for host in names() if runs(host, program)), "")


def runs(host: str, program: str) -> bool:
    """判断进程路径 ``program`` 是否匹配宿主可执行文件规则；传入完整路径可避免与同名 CLI 混淆。"""
    path = "/" + program.replace("\\", "/").lower()
    return any(
        fnmatchcase(path, f"*/{wanted.lower()}")
        for window in setting(host, "windows").values() for wanted in window.get("program", [])
    )


def heading(host: str, title: str, project: str) -> str:
    """从窗口标题提取当前标签名或对话名（位于首页时返回空字符串）；自末尾剥离项目名与宿主名以兼容标题内含分隔符。"""
    separator = setting(host, "title.separator")
    if not names_project(host):
        return "" if title == name(host) else title.removesuffix(separator + name(host)) if separator else title
    parts = title.split(separator)
    last = max((i for i, part in enumerate(parts) if part in _names(host, project)), default=len(parts))
    return separator.join(parts[:last])


def _names(host: str, project: str) -> set[str]:
    return {project, *(project + suffix for suffix in setting(host, "title.after_project"))}
