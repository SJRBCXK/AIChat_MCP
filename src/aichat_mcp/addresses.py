"""回信地址管理模块（``register``）：负责各角色窗口与 CLI 端点的本地持久化与定位校验。

所有地址均保存在目标仓库的 ``.collab/addresses.json`` 中，不进入版本控制。
"""

import json
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from aichat_mcp import apps, conversations, hosts, i18n
from aichat_mcp.system import Desktop, Window
from aichat_mcp.project import find_role, in_project_language, read_roles, read_text, state_folder, write_lock, write_text


@dataclass(frozen=True)
class Address:
    """一个角色在本机的回信地址。"""

    id: str  # 角色的 id
    name: str  # 角色现在的显示名，读的时候照 roles.json 更新
    app: str  # 哪家软件，即 agents/ 里的文件名
    method: str  # 登记在哪个位置，即这款软件 places 里的名字
    hwnd: int = 0  # 目标窗口句柄（不用窗口的为 0）
    title: str = ""  # 建联时的窗口标题，用于独立窗口防切标签核对
    auto_send: bool = False  # 窗口模式下是否在读回核对一致后自动回车
    registered_at: str = ""  # 建联时间戳（YYYY-MM-DD HH:MM:SS）
    session: str = ""  # 后台命令行的专用会话 ID，首次执行成功后自动持久化
    chat_name: str = ""  # 它开着的会话叫什么，同一款软件之间可以直接发会话消息
    conversation: str = ""  # 对话编号，通知时先切回这个对话；没拿到是空的
    chat_url: str = ""  # 对话的网址，只有在云端运行、本机没有存的对话才有

    def same_recipient(self, other: "Address") -> bool:
        """本轮收件目标和回车授权是否仍相同。前一条通知可能刚更新了窗口编号和侧栏所在窗口的文件标题。"""
        return (
            self.id == other.id and self.app == other.app and self.method == other.method
            and self.conversation == other.conversation and self.chat_name == other.chat_name and self.chat_url == other.chat_url
            and self.auto_send == other.auto_send and (not self.titled or self.title == other.title)
        )

    @property
    def place(self) -> dict[str, Any]:
        """这个位置的设置：走哪条通道、在哪个宿主里等。设置里已经没有时是空的。"""
        return apps.setting(self.app, "places", {}).get(self.method, {})

    @property
    def host(self) -> str:
        """聊天框在哪个软件的窗口里；不用窗口的是空的。"""
        return self.place.get("host", "")

    @property
    def own_window(self) -> bool:
        """这个对话是不是独占一个窗口，不能和别人共用。"""
        return bool(self.place.get("own_window"))

    @property
    def titled(self) -> bool:
        """切到这个对话后，窗口标题是不是就是对话名，能拿来核对。"""
        return bool(self.place.get("titled"))

    @property
    def search(self) -> dict[str, Any]:
        """没有链接能切到这个对话时，怎么按名字搜：打开搜索框的组合键，和把窗口叫出来的链接。"""
        return {} if self.conversation else self.place.get("search", {})

    @property
    def switchable(self) -> bool:
        """现在显示着别的对话也没关系，能自己切过去。"""
        return bool(self.conversation or self.search)

    @property
    def link(self) -> str:
        """切回这个对话的链接，云端的对话和本机的不是一种；要靠搜索的，只能把窗口叫出来。"""
        if self.search:
            return self.search["wake"]
        return conversations.link(self.place["linked"] if self.chat_url else self.place, self.conversation)

    @property
    def missing(self) -> bool:
        """记下的对话在本机是不是已经找不到了。云端的看不出来，切过去再核对标题。"""
        return bool(self.conversation) and not self.chat_url and not conversations.exists(self.app, self.conversation)


def load_addresses(repo: Path) -> dict[str, Address]:
    """读取 ``.collab/addresses.json`` 并返回 ``{角色 id: Address}``；自动忽略未知字段以兼容跨版本升级，过滤已移除角色。"""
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
        _write(repo, address)


def _write(repo: Path, address: Address) -> None:
    """写进地址簿，调用前先拿到写锁。"""
    data = {id: asdict(item) for id, item in load_addresses(repo).items()} | {address.id: asdict(address)}
    write_text(state_folder(repo) / "addresses.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def save_session(repo: Path, address: Address, session: str) -> None:
    """持久化后台命令行的专用会话 ID；若期间地址已被重新建联则跳过，避免覆盖新配置。"""
    if load_addresses(repo).get(address.id) == address:
        _save(repo, replace(address, session=session))


@in_project_language
def register(
    repo: Path, name: str, app: str, *,
    window: str = "", method: str = "", auto_send: bool = False, chat_name: str = "", chat_url: str = "",
    caller: conversations.Caller | None = None, desktop: Desktop | None = None,
) -> Address:
    """显式建联并登记角色回信地址。

    位置写了宿主 ``host`` 就要找窗口，按项目名筛选：唯一匹配时直接登记，多窗口命中时列出供用户指定，
    绝不隐式猜测当前前台窗口；独占窗口的（``own_window``）与其他角色互斥。
    软件既能开成标签页又能单独开窗口时，项目只有一个窗口就是标签页，有几个就要用户说清是哪种。
    没给 ``method`` 就看本工具是从哪个软件里启动的，挑在那个软件里的位置。
    位置能用链接打开对话时，顺便记下 ``caller`` 是哪个对话；一个对话只归一个角色。
    在云端运行的对话认不出来，由它自己查好网址 ``chat_url`` 和标题 ``chat_name`` 填进来。
    """
    role = find_role(repo, name)
    app = app.lower()
    if app not in apps.names():
        raise ValueError(i18n.tr("register.bad_app", app=app, known=i18n.join(apps.names())))
    places = apps.setting(app, "places")
    chosen, method = method, method or _place_here(app, places, caller, desktop)
    if method not in places:
        raise ValueError(i18n.tr("register.bad_method", app=app, known=i18n.tr("list.or").join(places), method=method))
    chat_name = " ".join(chat_name.split())
    if chat_name and not apps.setting(app, "native"):
        raise ValueError(i18n.tr("register.no_native", app=app))

    if chat_url and "linked" not in places[method]:
        raise ValueError(i18n.tr("register.no_chat_url", app=app, method=method))

    now = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    address = Address(role.id, role.name, app, method, auto_send=auto_send, registered_at=now, chat_name=chat_name)
    if not address.host:  # 不经过聊天框，没有要不要按回车这回事
        address = replace(address, auto_send=True)
        _save(repo, address)
        return address
    if desktop is None:
        raise ValueError(i18n.tr("register.windows_only"))

    windows = desktop.windows(address.host)
    here = [w for w in windows if hosts.shows(address.host, w.title, repo.name)]
    beside = {name: place for name, place in places.items() if place.get("host") == address.host}  # 同一个软件里的几种位置
    own = next((name for name, place in beside.items() if place.get("own_window")), "")
    if own and (tab := next((name for name, place in beside.items() if place.get("titled") and not place.get("own_window")), "")):
        if not chosen and len(here) > 1:
            raise ValueError(_which_window(address, here) + i18n.tr("register.which_place", tab=tab, own=own))
        if address.own_window and len(here) == 1:  # 独占了主窗口，侧栏就没有地方登记
            raise ValueError(i18n.tr("register.only_window", tab=tab, host=hosts.name(address.host)))

    others = [item for item in load_addresses(repo).values() if item.id != role.id]
    if chat_url:
        conversation = _from_url(address, chat_url)
        # 只留网址：云端的对话没有会话消息可用，会话名留着，别人会以为能直接发给它
        address = replace(address, chat_name="", chat_url=conversations.link({"open": address.place["linked"]["url"]}, conversation))
    else:
        conversation = conversations.current(app, address.place, caller, chat_name)
    shared = address.titled and not address.own_window
    by_link = "open" in address.place and (shared or "command" not in address.place) and not address.own_window
    if by_link and not conversation:  # 没法用链接切回去，就不知道显示的是哪个对话、光标在哪
        if caller and conversations.relayed(app, address.place, caller):
            _explain_relayed(address)
        if own:
            raise ValueError(i18n.tr("register.tab_unknown", name=role.name, host=hosts.name(address.host)))
        raise ValueError(i18n.tr("register.chat_unknown", name=role.name, host=hosts.name(address.host)))
    if conversation:
        owner = next((o for o in others if (o.app, o.conversation) == (app, conversation)), None)
        if owner:
            raise ValueError(i18n.tr("register.conversation_taken", name=owner.name))
    held, guessed = _taken(others, address.own_window, windows)
    taken = guessed | held
    if window:
        found = [w for w in here if window in w.title or window == str(w.hwnd)]
        if len(found) == 1 and found[0].hwnd in taken:
            raise ValueError(i18n.tr("register.window_taken", name=taken[found[0].hwnd].name))
    else:
        # 独立窗口只归一方，别人就不用再考虑它
        found = [w for w in here if w.hwnd not in taken]
        if owners := {} if found else dict.fromkeys(taken[w.hwnd].name for w in here if taken[w.hwnd].own_window):
            raise ValueError(i18n.tr("register.all_taken", names=i18n.join(owners), host=hosts.name(address.host)))
        if here and not found:
            raise ValueError(i18n.tr("register.window_taken", name=taken[here[0].hwnd].name))
    if not here and not hosts.names_project(address.host):
        raise ValueError(i18n.tr("register.not_open", host=hosts.name(address.host)))
    if not found:
        raise ValueError(i18n.tr("register.no_window", text=window or repo.name, host=hosts.name(address.host)))
    if len(found) > 1:
        raise ValueError(_which_window(address, found))
    if shared:
        shown = hosts.heading(address.host, found[0].title, repo.name)
        if not shown:
            raise ValueError(i18n.tr("register.no_chat_shown", title=found[0].title, host=hosts.name(address.host)))
        if chat_name and not _same_name(shown, chat_name):  # 登记的这几秒里，用户点开了别的
            raise ValueError(i18n.tr("register.other_tab", shown=shown, chat=chat_name))

    address = replace(address, hwnd=found[0].hwnd, title=found[0].title, conversation=conversation)
    _save(repo, address)
    return address


@in_project_language
def locate(repo: Path, address: Address, desktop: Desktop) -> Window:
    """找到地址对应的窗口，不存盘；编号变了就按标题找，分不清时要求重新建联。

    返回的窗口编号和登记的不一样，说明是找来的，还没证实；送到并核验过，再用 ``remember`` 记下。
    """
    window, _ = seek(repo, address, desktop)
    if window:
        return window
    if address.titled and not address.own_window and not address.switchable:  # 切不过去，只能请用户自己切
        raise ValueError(i18n.tr("register.switched", name=address.name, title=address.title, host=hosts.name(address.host)))
    raise ValueError(i18n.tr("register.lost", name=address.name, title=address.title))


def seek(repo: Path, address: Address, desktop: Desktop) -> tuple[Window | None, Address]:
    """只读定位目标窗口（不落盘）：返回 ``(命中的窗口或 None, 建议刷新后的地址对象)``。"""
    windows = desktop.windows(address.host)
    others = [item for item in load_addresses(repo).values() if item.id != address.id]
    held, guessed = _taken(others, address.own_window, windows)
    target = hosts.WindowTarget(
        project=repo.name, host=address.host, hwnd=address.hwnd, title=address.title,
        own_window=address.own_window, titled=address.titled, linked=bool(address.conversation),
        switchable=address.switchable, can_focus=bool(address.place.get("command")),
    )
    claims = hosts.WindowClaims(frozenset(held), frozenset(guessed))
    choice = hosts.select_window(target, tuple(windows), claims)
    window = choice.window
    if window and choice.reason is hosts.WindowReason.UNIQUE:
        title = address.title if address.titled else window.title  # 对话名要留着核对，窗口现在可能显示着别的文件
        return window, replace(address, hwnd=window.hwnd, title=title)
    return window, address


def holder(repo: Path, address: Address, hwnd: int, snapshot: dict[str, Address] | None = None) -> Address | None:
    """窗口 ``hwnd`` 被谁占着，``address`` 不能用；没人占就是 ``None``。只认登记的编号，不看标题。"""
    current = load_addresses(repo) if snapshot is None else snapshot
    return _holder([item for item in current.values() if item.id != address.id], address.own_window, hwnd)


def remember(repo: Path, address: Address, window: Window) -> bool:
    """通知送到并核验过以后，记下实际用的窗口编号，返回有没有更新。``address`` 是送之前读到的登记。

    期间重新建联过、窗口已被别人占着的，不覆盖。独立窗口不更新编号，每次按标题找：它回到主窗口里时标题一样，
    记下来就会把主窗口当成它独占的。写锁一直拿不到时抛 ``ValueError``，通知已经送到，不能因此重发。
    """
    if address.own_window or window.hwnd == address.hwnd:
        return False
    with write_lock(repo):
        current = load_addresses(repo)
        if current.get(address.id) != address or holder(repo, address, window.hwnd, current):
            return False
        _write(repo, replace(address, hwnd=window.hwnd, title=address.title if address.titled else window.title))
    return True


def _place_here(app: str, places: dict, caller: conversations.Caller | None, desktop: Desktop | None) -> str:
    """在未显式传入 ``method`` 时按启动进程链推断默认登记位置；存在多个候选宿主且无法识别时抛出 ``ValueError`` 要求指定。"""
    default = next(iter(places))
    if caller is None or desktop is None or not conversations.is_from(app, caller):
        return default
    host = hosts.launcher(desktop.launched_by())
    here = [name for name, place in places.items() if host and place.get("host") == host]
    if here:
        return here[0]
    if len({place["host"] for place in places.values() if "host" in place}) > 1:
        options = i18n.tr("list.or").join(f"{name} ({hosts.name(place['host'])})" for name, place in places.items() if "host" in place)
        raise ValueError(i18n.tr("register.where", app=app, options=options))
    return default


def _from_url(address: Address, url: str) -> str:
    """校验云端对话网址并提取对话编号，同时要求提供对话标题以便后续窗口标题核对。"""
    linked = address.place["linked"]
    if not (found := conversations.from_url(address.place, url)):
        raise ValueError(i18n.tr("register.bad_chat_url", url=conversations.link({"open": linked["url"]}, "…")))
    if not address.chat_name:
        raise ValueError(i18n.tr("register.title_first", how=_find_url(address)))
    return found


def _find_url(address: Address) -> str:
    return apps.wording(address.app, f"places.{address.method}.linked.find")


def _explain_relayed(address: Address) -> None:
    """针对经宿主共享进程转发且未按 ``chat_name`` 唯一命中活跃会话的场景，给出精准的建联指引错误。"""
    host, chat = hosts.name(address.host), address.chat_name
    if not chat:
        raise ValueError(i18n.tr(
            "register.name_first", host=host, how=apps.wording(address.app, "native.find"), cloud=_find_url(address)
        ))
    count = len(conversations.running(address.place, chat))
    if not count:
        raise ValueError(i18n.tr("register.not_running", host=host, chat=chat, cloud=_find_url(address)))
    if count > 1:
        raise ValueError(i18n.tr("register.same_name", host=host, chat=chat, count=count))


def _which_window(address: Address, windows: list[Window]) -> str:
    titles = "\n".join(i18n.tr("register.window", number=w.hwnd, title=w.title) for w in windows)
    return i18n.tr("register.many_windows", name=address.name, windows=titles, host=hosts.name(address.host))


def _same_name(shown: str, chat_name: str) -> bool:
    """比对窗口标题提取的标签名与 ``chat_name``（兼容过长省略号截断及重名标签尾随空格）。"""
    shown = " ".join(shown.split())
    return shown == chat_name or len(shown) > 1 and shown.endswith("…") and chat_name.startswith(shown[:-1])


def _taken(others: list[Address], own_window: bool, windows: list[Window]) -> tuple[dict[int, Address], dict[int, Address]]:
    """哪些窗口是别人的，返回两份 ``{窗口句柄: 占用角色}``：编号对得上的，和只是标题像的。独占窗口全局互斥，侧栏可以共用主窗口。

    重启后编号会变，原来的独占窗口只能按标题猜。标题只说明窗口现在显示着什么：也可能是那个对话回到了主窗口里。
    """
    still_open = {window.hwnd for window in windows}
    held = {w.hwnd: other for w in windows if (other := _holder(others, own_window, w.hwnd))}
    guessed = {
        w.hwnd: other for w in windows for other in others
        if other.own_window and other.hwnd not in still_open and other.title == w.title
    }
    return held, guessed


def _holder(others: list[Address], own_window: bool, hwnd: int) -> Address | None:
    shared = None
    for other in others:
        if other.hwnd == hwnd:
            if other.own_window:  # 旧登记里同号的侧栏不能遮住真正的独占者。
                return other
            if own_window and shared is None:
                shared = other
    return shared
