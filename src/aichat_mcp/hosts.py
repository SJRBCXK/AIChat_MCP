"""窗口宿主配置加载与匹配模块：读取 ``hosts/<宿主>.json`` 并解析窗口识别、启动链与标题规则。

各宿主窗口类名、程序路径与标题格式变更时仅需调整配置；具体切窗与按键原语由平台实现层承担。
完整键定义见 ``hosts/README.md``。
"""

import json
import re
import sys
from dataclasses import dataclass
from enum import Enum, auto
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from aichat_mcp import apps
from aichat_mcp.system import Window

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
    return not names_project(host) or _project_heading(host, title, project) is not None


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
    if not names_project(host):
        separator = setting(host, "title.separator")
        return "" if title == name(host) else title.removesuffix(separator + name(host)) if separator else title
    found = _project_heading(host, title, project)
    return title if found is None else found


def _project_heading(host: str, title: str, project: str) -> str | None:
    """返回项目名前的标题。空串表示只有项目名，None 表示项目不匹配。"""
    names = _names(host, project)
    rule = setting(host, f"title.{sys.platform}")
    if rule and (separator := rule["separator"]) in title:
        # 只从末尾去掉已知的应用名和完整项目名。对话名里也可能有两种分隔符。
        prefix, _, last = title.rpartition(separator)
        if last in rule["app_names"]:
            title = prefix
        for name in names:
            if title == name:
                return ""
            if title.endswith(separator + name):
                return title.removesuffix(separator + name)
        return None

    # 保留原有格式，取最后一次出现的完整项目段。
    separator = setting(host, "title.separator")
    parts = title.split(separator)
    for i in reversed(range(len(parts))):
        if parts[i] in names:
            return separator.join(parts[:i])
    return None


def _names(host: str, project: str) -> set[str]:
    return {project, *(project + suffix for suffix in setting(host, "title.after_project"))}


@dataclass(frozen=True, kw_only=True)
class WindowTarget:
    """选窗所需的登记信息和操作能力。宿主不读取地址簿，也不需要对话编号。"""

    project: str
    host: str
    hwnd: int
    title: str
    own_window: bool
    titled: bool
    linked: bool  # 能用链接打开指定对话
    switchable: bool  # 能用链接或搜索切换对话
    can_focus: bool  # 有命令能把光标放进自己的输入框

    def matches(self, window: Window) -> bool:
        """独立窗口和没有链接的具名位置按完整标题找，其余按项目找。"""
        if self.own_window or self.titled and not self.linked:
            return window.title == self.title
        return shows(self.host, window.title, self.project)


@dataclass(frozen=True)
class WindowClaims:
    """其他角色按登记编号占用的窗口，以及重启后仅凭标题推测的占用。"""

    held: frozenset[int] = frozenset()
    guessed: frozenset[int] = frozenset()


class WindowReason(Enum):
    """选中窗口的依据，或无法选定的原因。"""

    REGISTERED = auto()  # 原登记仍可用
    UNIQUE = auto()  # 原编号失效，只有一个匹配的候选
    BORROWED = auto()  # 独立对话暂时回到了主窗口
    WAKE = auto()  # 只供打开链接或搜索，仍需确认最终窗口
    HELD = auto()
    GUESSED = auto()
    AMBIGUOUS = auto()
    MISSING = auto()


@dataclass(frozen=True)
class WindowChoice:
    """宿主只提供候选，实际收件窗口由投递流程核验。"""

    window: Window | None
    reason: WindowReason


def select_window(target: WindowTarget, windows: tuple[Window, ...], claims: WindowClaims) -> WindowChoice:
    """根据本次列出的宿主窗口选候选，不切换窗口，不更新登记。"""
    current = next((w for w in windows if w.hwnd == target.hwnd), None)
    if current and not target.own_window and current.hwnd in claims.held:
        current = None  # 别人的独立窗口不能给侧栏用，只有标题像的不能推翻原登记
    if current and target.matches(current):
        return WindowChoice(current, WindowReason.REGISTERED)

    here = [w for w in windows if shows(target.host, w.title, target.project)]
    only_main = len(here) == 1 and here[0].hwnd not in claims.held
    taken = claims.held | claims.guessed
    if only_main and not target.own_window and target.linked and target.can_focus:
        taken = claims.held  # 独立对话可能回到了主窗口，能聚焦自己侧栏时可放行标题推测

    # 原编号还在但标题变了，不能凭另一个同名窗口更换登记。
    matches = [] if current else [w for w in windows if target.matches(w)]
    available = [w for w in matches if w.hwnd not in taken]
    if len(available) == 1:
        reason = WindowReason.BORROWED if only_main and target.own_window else WindowReason.UNIQUE
        return WindowChoice(available[0], reason)

    if target.switchable and (target.titled or not names_project(target.host)):
        # 链接或搜索会切到对话所在的窗口，先到本项目的任一可用窗口。
        matches = here
        available = [w for w in here if target.own_window or w.hwnd not in taken]
        if available:
            return WindowChoice(current if current in available else available[0], WindowReason.WAKE)
    if available:
        return WindowChoice(None, WindowReason.AMBIGUOUS)
    if not matches:
        return WindowChoice(None, WindowReason.MISSING)
    if any(w.hwnd in claims.held for w in matches):
        return WindowChoice(None, WindowReason.HELD)
    return WindowChoice(None, WindowReason.GUESSED)


@dataclass(frozen=True, repr=False)
class WebviewFocus:
    """一次焦点采样。祖先标记和网页地址从输入框向外排列，原地址可能含隐私信息。"""

    focused: bool
    enabled: bool
    same_window: bool
    role: str
    label: str
    classes: frozenset[str]
    ancestors: tuple[str, ...]
    pages: tuple[str, ...]


class WebviewEvidence(Enum):
    """仅供诊断。切到空白页时上次的会话参数仍可能存在，任何结果都不能单独授权投递。"""

    UNCONFIRMED = auto()  # 控件、窗口或网页结构不符，或标记有歧义
    INPUT_ONLY = auto()   # 能识别输入框，缺少可用的会话编号
    DIFFERENT_ID = auto()
    MATCHING_ID = auto()


_UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def webview_evidence(place: dict, conversation: str, focus: WebviewFocus | None) -> WebviewEvidence:
    """核对已选项目窗口内的扩展输入框和会话标记。不读桌面，也不返回原编号或网址。"""
    unknown = WebviewEvidence.UNCONFIRMED
    if not focus or not (focus.focused and focus.enabled and focus.same_window) or not _UUID.fullmatch(conversation):
        return unknown
    host = place.get("host")
    rules = setting(host, f"windows.{sys.platform}.webview") if host in names() else None
    if not rules or focus.role != rules.get("role"):
        return unknown
    try:
        extension = urlsplit(place.get("open", "")).netloc.lower()
        spec = rules["extensions"].get(extension)
        if not spec or not _matches_input(focus, rules, spec):
            return unknown
        inside, outside, root = focus.pages[-3:]
        if place.get("own_window"):
            if root != spec.get("auxiliary"):
                return unknown
        else:
            page, main = urlsplit(_base_url(root)), rules["workbench"]
            if page.scheme != main["scheme"] or page.netloc != main["host"] or not page.path.endswith(main["suffix"]):
                return unknown

        # 两层同源网页都标明扩展和容器。容器编号会跨会话复用。
        frame = rules["frame"]
        parent = _webview_frame(outside, frame, extension, spec.get("purpose"))
        child = _webview_frame(inside, frame, extension, spec.get("purpose"))
        if not parent or not child or parent[:2] != child[:2]:
            return unknown
        if spec.get("nested_frame"):
            candidate = _local_session(focus.pages[0], spec["local_path"])
            if candidate is None:
                return WebviewEvidence.INPUT_ONLY
        elif key := spec.get("session_query"):
            if key in parent[2]:
                return unknown
            if key not in child[2]:
                return WebviewEvidence.INPUT_ONLY
            candidate, = child[2][key]
        else:
            return WebviewEvidence.INPUT_ONLY
    except (KeyError, ValueError):  # 缺配置、网址不合法或同一参数给出多个值
        return unknown
    if not _UUID.fullmatch(candidate):
        return unknown
    return WebviewEvidence.MATCHING_ID if candidate == conversation else WebviewEvidence.DIFFERENT_ID


def _matches_input(focus: WebviewFocus, rules: dict, spec: dict) -> bool:
    """控件本身和从内到外的祖先都要符合。允许中间出现无关的布局容器。"""
    if not (spec.get("class") or spec.get("label")):
        return False
    if "class" in spec and spec["class"] not in focus.classes:
        return False
    if "label" in spec and focus.label != spec["label"]:
        return False
    nested = spec.get("nested_frame")
    required = ([nested] if nested else []) + rules["ancestors"]
    path = iter(focus.ancestors)
    if not all(mark in path for mark in required) or len(focus.pages) != (4 if nested else 3):
        return False
    return all(page and not re.search(r"[\x00-\x20\x7f]", page) for page in focus.pages)


def _base_url(url: str) -> str:
    """避免 urlsplit 的缓存保留查询参数和片段。"""
    return url.partition("#")[0].partition("?")[0]


def _local_session(url: str, prefix: str) -> str | None:
    """仅接受回环服务的会话路径。首页没有会话，其他非预期页面不能确认。"""
    page = urlsplit(_base_url(url))
    if (page.scheme not in {"http", "https"} or page.hostname not in {"localhost", "127.0.0.1", "::1"}
            or page.username is not None or not page.port):
        raise ValueError
    if page.path == "/":
        return None
    if not page.path.startswith(prefix):
        raise ValueError
    return page.path.removeprefix(prefix)


def _webview_frame(url: str, rule: dict, extension: str, purpose: str | None) -> tuple[str, str, dict[str, list[str]]] | None:
    """核对单层扩展网页，扩展标识和容器编号必须各有且仅有一个。"""
    page = urlsplit(_base_url(url))
    if page.scheme != rule["scheme"] or page.path != rule["path"] or not re.fullmatch(r"[a-zA-Z0-9-]+", page.netloc):
        return None
    raw = url.partition("#")[0].partition("?")[2]
    query = parse_qs(raw, keep_blank_values=True, max_num_fields=80, errors="strict")
    owner, = query[rule["extension"]]
    container, = query[rule["container"]]
    if not owner.isascii() or owner.lower() != extension or not re.fullmatch(r"[a-zA-Z0-9_-]+", container):
        return None
    if purpose and query.get("purpose") != [purpose]:
        return None
    return page.netloc, container, query
