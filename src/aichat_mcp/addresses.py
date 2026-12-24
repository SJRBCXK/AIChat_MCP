"""回信地址管理模块（``register``）：负责各角色窗口与 CLI 端点的本地持久化与定位校验。

所有地址均保存在目标仓库的 ``.collab/addresses.json`` 中，不进入版本控制。
"""

import json
import re
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from aichat_mcp import apps, i18n
from aichat_mcp.system import Desktop, Window
from aichat_mcp.project import find_role, in_project_language, read_roles, read_text, state_folder, write_lock, write_text


@dataclass(frozen=True)
class Address:
    """一个角色在本机的回信地址。"""

    id: str  # 角色的 id
    name: str  # 角色现在的显示名，读的时候照 roles.json 更新
    app: str  # 哪家软件，即 agents/ 里的文件名
    method: str  # 投递模式：window / sidebar / cli
    hwnd: int = 0  # 目标窗口句柄（cli 模式为 0）
    title: str = ""  # 建联时的窗口标题，用于独立窗口防切标签核对
    auto_send: bool = False  # 窗口模式下是否在读回核对一致后自动回车
    registered_at: str = ""  # 建联时间戳（YYYY-MM-DD HH:MM:SS）
    session: str = ""  # cli 模式专用会话 ID，首次执行成功后自动持久化
    chat_name: str = ""  # 它开着的会话叫什么，同一款软件之间可以直接发会话消息


def load_addresses(repo: Path) -> dict[str, Address]:
    """``{角色 id: 地址}``。不认识的字段忽略，升级后旧登记照样能读；角色已经删掉的不算。"""
    path = repo / ".collab/addresses.json"
    if not path.exists():
        return {}
    known = {field.name for field in fields(Address)}  # 忽略高版本或历史版本遗留字段
    saved = json.loads(read_text(path))
    found = {}
    for role in read_roles(repo):
        if role.id in saved:
            values: dict[str, Any] = {key: value for key, value in saved[role.id].items() if key in known}
            values.update(id=role.id, name=role.name)
            found[role.id] = Address(**values)
    return found


def _save(repo: Path, address: Address) -> None:
    with write_lock(repo):
        data = {id: asdict(item) for id, item in load_addresses(repo).items()} | {address.id: asdict(address)}
        write_text(state_folder(repo) / "addresses.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def save_session(repo: Path, address: Address, session: str) -> None:
    """持久化 ``cli`` 模式的专用会话 ID；若期间地址已被重新建联则跳过，避免覆盖新配置。"""
    if load_addresses(repo).get(address.id) == address:
        _save(repo, replace(address, session=session))


@in_project_language
def register(
    repo: Path, name: str, app: str, *,
    window: str = "", method: str = "", auto_send: bool = False, chat_name: str = "", desktop: Desktop | None = None,
) -> Address:
    """显式建联并登记角色回信地址。

    窗口模式按项目名筛选候选 VS Code 窗口：唯一匹配时直接登记，多窗口命中时列出供用户指定，
    绝不隐式猜测当前前台窗口；独立窗口（``window``）与其他角色互斥。
    """
    role = find_role(repo, name)
    app = app.lower()
    if app not in apps.names():
        raise ValueError(i18n.tr("register.bad_app", app=app, known=i18n.join(apps.names())))
    methods = apps.setting(app, "methods")
    method = method or methods[0]
    if method not in methods:
        raise ValueError(i18n.tr("register.bad_method", app=app, known=i18n.tr("list.or").join(methods), method=method))
    chat_name = " ".join(chat_name.split())
    if chat_name and not apps.setting(app, "native"):
        raise ValueError(i18n.tr("register.no_native", app=app))

    now = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    if method == "cli":
        address = Address(role.id, role.name, app, method, auto_send=True, registered_at=now, chat_name=chat_name)
        _save(repo, address)
        return address
    if desktop is None:
        raise ValueError(i18n.tr("register.windows_only"))

    others = [item for item in load_addresses(repo).values() if item.id != role.id]
    found = [w for w in desktop.windows() if in_project(w.title, repo)]
    if window:
        found = [w for w in found if window in w.title or window == str(w.hwnd)]
        taken = next((o for o in others for w in found if o.hwnd == w.hwnd and "window" in (o.method, method)), None)
        if len(found) == 1 and taken:
            raise ValueError(i18n.tr("register.window_taken", name=taken.name))
    else:
        # 独立窗口只归一方，别人就不用再考虑它
        found = [w for w in found if w.hwnd not in _taken(others, method)]
    if not found:
        raise ValueError(i18n.tr("register.no_window", text=window or repo.name))
    if len(found) > 1:
        titles = "\n".join(i18n.tr("register.window", number=w.hwnd, title=w.title) for w in found)
        raise ValueError(i18n.tr("register.many_windows", name=role.name, windows=titles))

    address = Address(
        role.id, role.name, app, method, found[0].hwnd, found[0].title, auto_send, now, chat_name=chat_name
    )
    _save(repo, address)
    return address


def in_project(title: str, repo: Path) -> bool:
    """校验 VS Code 窗口标题中的工作区／项目名段是否与目标仓库目录名完全匹配。"""
    suffix = re.compile(rf" \({i18n.pattern('window.workspace')}\)$")  # VS Code 的语言不一定和项目一样，所以都认
    return repo.name in [suffix.sub("", part) for part in title.split(" - ")]


@in_project_language
def locate(repo: Path, address: Address, desktop: Desktop) -> Window:
    """解析并校验地址对应的存活窗口；原句柄失效时尝试唯一重匹配并刷新缓存，歧义时要求重新建联。"""
    windows = desktop.windows()
    current = next((w for w in windows if w.hwnd == address.hwnd), None)
    if current and _still_right(repo, address, current):
        return current
    if current is None:
        others = [item for item in load_addresses(repo).values() if item.id != address.id]
        taken = _taken(others, address.method)
        again = [w for w in windows if w.hwnd not in taken and _still_right(repo, address, w)]
        if len(again) == 1:
            _save(repo, replace(address, hwnd=again[0].hwnd, title=again[0].title))
            return again[0]
    raise ValueError(i18n.tr("register.lost", name=address.name, title=address.title))


def _taken(others: list[Address], method: str) -> set[int]:
    """返回与当前投递模式冲突的已占用窗口句柄集合（独立窗口独占，侧栏之间可共享主窗口）。"""
    return {other.hwnd for other in others if "window" in (other.method, method)}


def _still_right(repo: Path, address: Address, window: Window) -> bool:
    if address.method == "window":  # 标题变了，活动标签可能已经是代码文件
        return window.title == address.title
    return in_project(window.title, repo)
