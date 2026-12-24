"""register：登记回信地址，也就是某一方的聊天框在哪个窗口、怎么送进去。只存在本机。"""

import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path

from aichat_mcp.system import Desktop, Window
from aichat_mcp.project import find_role, state_folder, write_lock, write_text


# 每个软件的聊天框可以在哪，第一个是默认：window 拖成了独立窗口，sidebar 在主窗口侧栏
METHODS = {
    "claude": ("window",),
    "codex": ("sidebar", "window"),
    "antigravity": ("sidebar", "window"),
}


@dataclass(frozen=True)
class Address:
    name: str  # 角色名；同一方有第二个会话时写成「后端-2」
    app: str
    method: str  # window 或 sidebar
    hwnd: int
    title: str
    session: str = ""
    auto_send: bool = False
    registered_at: str = ""


def load_addresses(repo: Path) -> dict[str, Address]:
    path = repo / ".collab/addresses.json"
    if not path.exists():
        return {}
    return {name: Address(**item) for name, item in json.loads(path.read_text(encoding="utf-8")).items()}


def _save(repo: Path, address: Address) -> None:
    with write_lock(repo):
        data = {name: asdict(item) for name, item in load_addresses(repo).items()} | {address.name: asdict(address)}
        write_text(state_folder(repo) / "addresses.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def register(
    repo: Path, name: str, app: str, *,
    window: str = "", session: str = "", method: str = "", auto_send: bool = False, desktop: Desktop,
) -> Address:
    """按项目名找窗口。只有一个就登记，有几个就报出来让用户选，不猜当前前台窗口。"""
    find_role(repo, re.sub(r"-\d+$", "", name))
    app = app.lower()
    if app not in METHODS:
        raise ValueError(f"不认识的软件「{app}」，可用的是：{'、'.join(METHODS)}")
    method = method or METHODS[app][0]
    if method not in METHODS[app]:
        raise ValueError(f"{app} 的送法只能是 {' 或 '.join(METHODS[app])}，不是「{method}」")

    others = [item for item in load_addresses(repo).values() if item.name != name]
    found = [w for w in desktop.windows() if in_project(w.title, repo)]
    if window:
        found = [w for w in found if window in w.title or window == str(w.hwnd)]
        taken = next((o for o in others for w in found if o.hwnd == w.hwnd and "window" in (o.method, method)), None)
        if len(found) == 1 and taken:
            raise ValueError(f"这个窗口已经登记给{taken.name}了，独立窗口不能和别人共用")
    else:
        # 独立窗口只归一方，别人就不用再考虑它
        found = [w for w in found if w.hwnd not in _taken(others, method)]
    if not found:
        raise ValueError(f"没找到标题里有「{window or repo.name}」的可用 VS Code 窗口，请用户确认窗口开着")
    if len(found) > 1:
        titles = "\n".join(f"- {w.hwnd}：{w.title}" for w in found)
        raise ValueError(f"有几个窗口都像，请问用户{name}的聊天框在哪个，再把编号或标题里的字传给 window：\n{titles}")

    now = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    address = Address(name, app, method, found[0].hwnd, found[0].title, session, auto_send, now)
    _save(repo, address)
    return address


def in_project(title: str, repo: Path) -> bool:
    """标题形如「文件 - 项目 - Visual Studio Code」，项目一段要完全一致。"""
    return repo.name in [re.sub(r" \((?:工作区|Workspace)\)$", "", part) for part in title.split(" - ")]


def locate(repo: Path, address: Address, desktop: Desktop) -> Window:
    """找到地址对应的窗口。重启后句柄会变，就重新找；找不准就请用户重新建联。"""
    windows = desktop.windows()
    current = next((w for w in windows if w.hwnd == address.hwnd), None)
    if current and _still_right(repo, address, current):
        return current
    if current is None:
        others = [item for item in load_addresses(repo).values() if item.name != address.name]
        taken = _taken(others, address.method)
        again = [w for w in windows if w.hwnd not in taken and _still_right(repo, address, w)]
        if len(again) == 1:
            _save(repo, replace(address, hwnd=again[0].hwnd, title=again[0].title))
            return again[0]
    raise ValueError(f"{address.name}登记的窗口对不上了（登记时是「{address.title}」），请让用户在那边重新建联")


def _taken(others: list[Address], method: str) -> set[int]:
    """不能再用的窗口：独立窗口只归一方，侧栏之间可以共用。"""
    return {other.hwnd for other in others if "window" in (other.method, method)}


def _still_right(repo: Path, address: Address, window: Window) -> bool:
    if address.method == "window":  # 标题变了，活动标签可能已经是代码文件
        return window.title == address.title
    return in_project(window.title, repo)
