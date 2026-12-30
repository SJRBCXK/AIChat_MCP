"""VS Code 的辅助功能树。只检查控件、网页标记、空框和刚粘贴的通知。"""

import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

from aichat_mcp import hosts, i18n
from aichat_mcp.addresses import Address
from aichat_mcp.macos import ax
from aichat_mcp.system import InUse, UserInput, Window

_number = ax.bind(ax.cf, "CFNumberGetTypeID", ax.U)()
_true = ax.P.in_dll(ax.cf, "kCFBooleanTrue")


def empty_editor(length: int | None, value: str | None, paragraph: bool, line_break: bool) -> bool:
    """两个侧栏的空段落都可能表现为单个换行。用户自己敲出的空行不能按空段落算。"""
    return (length == 0 and value == "") or (line_break and paragraph and length == 1 and value == "\n")


def empty_placeholder(known: bool, child_matches: bool, send_enabled: bool | None) -> bool:
    """空白草稿也可能禁用发送键。还需核对空态的静态提示和结构。"""
    return known and child_matches and send_enabled is False


def _require(ok: object) -> None:
    if not ok:
        raise ValueError(i18n.tr("mac.session"))


class Editor:
    """所有原生引用限于调用方的 ax.sample 生命周期，菜单只在当前输入框的内页中查找。"""

    def __init__(self, attr: ax.Attributes, window: Window, address: Address, user: UserInput, spec: dict, project: str = ""):
        self.attr, self.window, self.address, self.user, self.spec = attr, window, address, user, spec
        self.project = project
        self.root, self.win = ax.window(attr, window.hwnd)
        self.item: Any = None
        self.page: Any = None
        self.session_button: Any = None
        self.sample: hosts.WebviewFocus | None = None

    def _text(self, obj: Any, key: str) -> str:
        return ax.decoded(self.attr(obj, key, ax.text))

    def _classes(self, obj: Any) -> frozenset[str]:
        return frozenset(ax.decoded(x) for x in ax.items(self.attr(obj, "AXDOMClassList", ax.array)) if ax.typeid(x) == ax.text)

    def _current(self) -> Any:
        return self.attr(self.root, "AXFocusedUIElement", ax.element)

    def _same_title(self, title: str) -> bool:
        # 侧栏的主标题可能随文件保存或切换变化。项目名由调用方提供，不能从标题反推。
        if self.address.titled or self.address.own_window or not self.project:
            return title == self.window.title
        host = self.address.host
        if title != self.window.title and title != self.project:
            # 旧式短横线标题允许项目段在中间，不能据此放宽换页后的核对。
            separator = hosts.setting(host, "title.darwin.separator")
            if not separator or separator not in title:
                return False
        return (hosts.names_project(host) and hosts.shows(host, self.window.title, self.project)
                and hosts.shows(host, title, self.project))

    def guard(self) -> None:
        self.user.check()
        win = self.attr(self.root, "AXFocusedWindow", ax.element)
        if (not win or not ax.equal(win, self.win) or not ax.flag(self.attr, self.root, "AXFrontmost")
                or not self._same_title(self._text(win, "AXTitle")) or ax.flag(self.attr, win, "AXModal")
                or ax.items(self.attr(win, "AXSheets", ax.array))):
            raise ValueError(i18n.tr("paste.lost_focus"))

    def _view(self, item: Any) -> tuple[hosts.WebviewFocus, Any]:
        role = self._text(item, "AXRole")
        _require(role == "AXTextArea" and ax.flag(self.attr, item, "AXEnabled"))
        pages, ancestors, page = [], [], None
        obj = item
        for _ in range(64):
            obj = self.attr(obj, "AXParent", ax.element)
            if not obj or ax.equal(obj, self.win):
                break
            ancestors.extend((self._text(obj, "AXDOMIdentifier"), self._text(obj, "AXIdentifier"), *self._classes(obj)))
            if self._text(obj, "AXRole") == "AXWebArea":
                page = page or obj
                url = self.attr(obj, "AXURL", ax.url)
                pages.append(ax.decoded(ax.urlstring(url)) if url else self._text(obj, "AXURL"))
        current = self._current()
        label = self._text(item, "AXDescription") or self._text(item, "AXTitle")
        return hosts.WebviewFocus(
            focused=bool(current and ax.equal(current, item) and ax.flag(self.attr, item, "AXFocused")),
            enabled=True, same_window=bool(obj and ax.equal(obj, self.win)), role=role, label=label,
            classes=self._classes(item), ancestors=tuple(ancestors), pages=tuple(pages),
        ), page

    def _candidate(self, view: hosts.WebviewFocus) -> hosts.WebviewEvidence | None:
        evidence = hosts.webview_evidence(self.address.place, self.address.conversation, view)
        if self.spec.get("nested_frame"):
            _require(evidence is not hosts.WebviewEvidence.DIFFERENT_ID)
        # 缺少编号时只允许用复制命令另行确认，明确不符的会话连焦点也不能切过去。
        if evidence is hosts.WebviewEvidence.MATCHING_ID or (evidence is hosts.WebviewEvidence.INPUT_ONLY and self.spec.get("copy")):
            return evidence
        return None

    def _check_session_button(self, marker: str) -> None:
        """空白页可残留旧网址。标题按钮必须仍在当前内页、唯一且启用。"""
        if self.session_button is None:
            buttons = [obj for obj, role, _ in self._walk(self.page)
                       if role == "AXButton" and marker in self._classes(obj)]
            _require(len(buttons) == 1)
            self.session_button = buttons[0]
        # 读回轮询只核对标题栏和父链。粘贴及回车前复用发送按钮的遍历核对整页唯一性。
        parent = self.attr(self.session_button, "AXParent", ax.element)
        _require(parent)
        siblings = [obj for obj in ax.items(self.attr(parent, "AXChildren", ax.array))
                    if self._text(obj, "AXRole") == "AXButton" and marker in self._classes(obj)]
        _require(len(siblings) == 1 and ax.equal(siblings[0], self.session_button))
        _require(ax.flag(self.attr, self.session_button, "AXEnabled") is True)
        for _ in range(64):
            if ax.equal(parent, self.page):
                return
            role = self._text(parent, "AXRole")
            _require(role and role != "AXWebArea")
            parent = self.attr(parent, "AXParent", ax.element)
            _require(parent)
        _require(False)

    def check(self) -> None:
        """每次重新核对身份、焦点和两层网页，切换中或旧控件失效均中止。"""
        self.guard()
        view, page = self._view(self.item)
        evidence = self._candidate(view)
        _require(page and evidence)
        if self.spec.get("nested_frame"):
            _require(evidence is hosts.WebviewEvidence.MATCHING_ID)
        if self.sample:
            _require(view == self.sample and ax.equal(page, self.page))
        self.sample, self.page = view, page
        if marker := self.spec.get("session_button"):
            self._check_session_button(marker)
        self.user.check()

    def _walk(self, start: Any) -> Iterator[tuple[Any, str, bool]]:
        queue = deque([(start, False)])
        remaining = 4500 - len(queue)  # 入队就计数，不能只检查部分控件就判定输入框或按钮唯一。
        while queue:
            obj, menu = queue.popleft()
            role = self._text(obj, "AXRole")
            yield obj, role, menu
            if role in {"AXStaticText", "AXTextArea", "AXTextField", "AXImage", "AXHeading", "AXButton",
                        "AXLink", "AXMenuItem", "AXPopUpButton", "AXRadioButton", "AXCheckBox"}:
                continue
            if start is self.page and role == "AXWebArea" and obj is not start:
                continue
            children = ax.items(self.attr(obj, "AXChildren", ax.array))
            _require(len(children) <= remaining)
            remaining -= len(children)
            queue.extend((child, menu or role == "AXMenu") for child in children)

    def _find_input(self) -> tuple[Any, Any, hosts.WebviewEvidence] | None:
        self.guard()
        # 链接有时只把对应插件带到前台。此时只定位唯一匹配的可见输入框。
        items = []
        for obj, role, _ in self._walk(self.win):
            if role != "AXTextArea" or not ax.flag(self.attr, obj, "AXEnabled"):
                continue
            if self.spec.get("class") and self.spec["class"] not in self._classes(obj):
                continue
            if self.spec.get("label") and self.spec["label"] not in (self._text(obj, "AXDescription"), self._text(obj, "AXTitle")):
                continue
            view, page = self._view(obj)
            # 这里只挑选候选项，真正操作前必须读回实际焦点。
            evidence = self._candidate(replace(view, focused=True))
            if page and evidence:
                items.append((obj, page, evidence))
        _require(len(items) <= 1)
        return items[0] if items else None

    def ready_to_focus(self) -> bool:
        """嵌套侧栏的首页也有输入框。只读检查目标内页，不在过渡页上聚焦或打开菜单。"""
        found = self._find_input()
        if not found or found[2] is not hosts.WebviewEvidence.MATCHING_ID or not self._current():
            return False
        self.page = found[1]
        if self._send_enabled(loading=True) is None:
            return False
        return bool(self._menu(0, self.spec["copy"]["menu"], [], loading=True))

    def focus(self) -> None:
        found = self._find_input()
        if not found:
            raise ValueError(i18n.tr("mac.session"))
        if self.spec.get("nested_frame"):
            _require(found[2] is hosts.WebviewEvidence.MATCHING_ID)
        self.item = found[0]
        self.refocus()

    def refocus(self) -> None:
        self.guard()
        current = self._current()
        _require(current)
        if not ax.equal(current, self.item):
            self.user.check()  # 查询焦点期间用户可能已经接手。
            _require(not ax.change(self.item, ax.string("AXFocused"), _true))
            time.sleep(0.25)
        self.check()

    def _send_enabled(self, *, loading: bool = False) -> bool | None:
        label = self.spec.get("send_button")
        attachments = tuple(self.spec.get("attachments", ()))
        remove = tuple(self.spec.get("attachment_actions", ()))
        marker = self.spec.get("session_button")
        titles = []
        buttons = []
        for obj, role, _ in self._walk(self.page):
            if (attachments and role in ("AXGroup", "AXButton")) or (marker and role == "AXButton"):
                classes = self._classes(obj)
                if attachments and any(cls.startswith(attachments) for cls in classes):
                    raise InUse(i18n.tr("paste.in_use", name=self.address.name))
                if role == "AXButton" and marker in classes:
                    titles.append(obj)
            if role == "AXButton":
                names = self._text(obj, "AXTitle"), self._text(obj, "AXDescription")
                if remove and any(name.startswith(remove) for name in names):
                    raise InUse(i18n.tr("paste.in_use", name=self.address.name))
                if label and label in names:
                    buttons.append(obj)
        if marker:
            _require(self.session_button and len(titles) == 1 and ax.equal(titles[0], self.session_button))
        if not label or (loading and not buttons):
            return None
        _require(len(buttons) == 1)
        return ax.flag(self.attr, buttons[0], "AXEnabled")

    def ready_to_send(self) -> bool:
        enabled = self._send_enabled()  # 即使没有固定的发送按钮，也不能连同用户的附件发出。
        return not self.spec.get("send_button") or enabled is True

    def require_empty(self) -> None:
        enabled = self._send_enabled()
        self.check()
        length = self.attr(self.item, "AXNumberOfCharacters", _number)
        count = ax.msg(length, "integerValue", result=ax.ct.c_long) if length else None
        # 先按长度排除草稿，再比较空值、空段落或已知的占位提示。
        hints = [s for s in self.spec.get("placeholder", []) if len(s) == count]
        raw = self.attr(self.item, "AXValue", ax.text) if count in (0, 1) or hints else None
        value = next((s for s in ("", "\n") if raw and ax.equal(raw, ax.string(s))), None)
        children = ax.items(self.attr(self.item, "AXChildren", ax.array))
        paragraph = (len(children) == 1 and self._text(children[0], "AXRole") == "AXGroup"
                     and not ax.items(self.attr(children[0], "AXChildren", ax.array)))
        if (not children or paragraph) and empty_editor(count, value, paragraph, bool(self.spec.get("empty_paragraph"))):
            if not self.spec.get("send_button") or enabled is False:
                return
        if hints and raw and len(children) == 1 and self._text(children[0], "AXRole") == "AXGroup":
            nodes = ax.items(self.attr(children[0], "AXChildren", ax.array))
            if len(nodes) == 1 and self._text(nodes[0], "AXRole") == "AXStaticText":
                hint = self.attr(nodes[0], "AXValue", ax.text)
                known = any(ax.equal(raw, ax.string(s)) for s in hints)
                if empty_placeholder(known, bool(hint and ax.equal(raw, hint)), enabled):
                    return
        raise InUse(i18n.tr("paste.in_use", name=self.address.name))

    def contains(self, text: str) -> bool:
        self.check()
        value = self.attr(self.item, "AXValue", ax.text)
        _require(value)  # 控件不可读时不能推断为空框，也不能回退到全选复制。
        return bool(ax.equal(value, ax.string(text)))

    def _parent_menu(self, obj: Any) -> Any:
        for _ in range(16):
            if not obj or ax.equal(obj, self.page):
                break
            if self._text(obj, "AXRole") == "AXMenu":
                return obj
            obj = self.attr(obj, "AXParent", ax.element)
        return None

    def _menu(self, level: int, labels: list[str], opened: list[Any], *, loading: bool = False) -> Any:
        candidates, menus = [], []
        for obj, role, inside in self._walk(self.page):
            if role == "AXMenu":
                menus.append(obj)
            if role != ("AXMenuItem" if level else "AXPopUpButton") or inside != bool(level):
                continue
            if not any(self._text(obj, key) in labels for key in ("AXDescription", "AXTitle")):
                continue
            if level == 1 and not (ax.flag(self.attr, obj, "AXHasPopup") and ax.flag(self.attr, obj, "AXExpanded") is False):
                continue
            candidates.append(obj)
        _require(len(menus) == level and len(candidates) <= 1)
        if not candidates or not ax.flag(self.attr, candidates[0], "AXEnabled"):
            if loading:
                return None
            raise ValueError(i18n.tr("mac.session"))
        if level:
            new = [menu for menu in menus if not any(ax.equal(menu, old) for old in opened)]
            parent = self._parent_menu(candidates[0])
            _require(parent and len(new) == 1 and ax.equal(parent, new[0]))
            opened.append(parent)
        return candidates[0]

    def copy_link(self, before: Callable[[], None], press: Callable[[str, Callable[[], None]], None]) -> None:
        """按角色、层级、唯一文案定位，不使用坐标或菜单序号。"""
        opened: list[Any] = []

        def ours(cur: Any) -> bool:
            parent = self._parent_menu(cur)
            return bool(parent and any(ax.equal(parent, menu) for menu in opened))

        def check_focus() -> None:
            self.guard()
            focused = self._current()
            _require(focused and ax.equal(focused, cur) and ours(focused))
            self.user.check()

        try:
            for level, key in enumerate(("menu", "submenu", "item")):
                item = self._menu(level, self.spec["copy"][key], opened)
                self.guard()
                if level == 2:
                    before()
                self.user.check()
                _require(not ax.action(item, ax.string("AXPress")))
                time.sleep(0.35)
                if level == 1 and self.spec["copy"].get("expand_with_arrow") and ax.flag(self.attr, item, "AXExpanded") is False:
                    cur = self._current()
                    _require(cur and ax.equal(cur, item) and self._text(cur, "AXRole") == "AXMenuItem")
                    press("right", check_focus)
                    time.sleep(0.4)
        finally:
            for _ in opened:
                cur = self._current()
                if self._text(cur, "AXRole") not in {"AXMenu", "AXMenuItem"} or not ours(cur):
                    break
                press("escape", check_focus)
                time.sleep(0.2)
