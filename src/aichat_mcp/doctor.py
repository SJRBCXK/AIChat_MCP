"""只读环境自检模块（``doctor``）：诊断运行环境、宿主窗口、客户端配置与项目登记状态。

安全与隐私约束：
- 严格零写入：不切窗、不粘贴、不启动外部进程，不创建 ``.collab/`` 或任何锁文件；
- 白名单输出：不泄露窗口标题、对话名、网址、对话编号、项目名、角色名、本地路径与异常原文；
- 异常隔离：单项检查出错仅记录错误类型（JSON 解析错误附行号），不阻断其余诊断项；需关注项以 ``(!)`` 标注。

MCP 工具与终端命令共用本模块，且模块及依赖链不得导入 ``mcp``，确保未安装依赖时终端自检亦可独立运行。
"""

import io
import plistlib
import platform
import sys
import time
from collections.abc import Callable, Iterator
from importlib import metadata
from json import JSONDecodeError
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from aichat_mcp import __version__, apps, chatbox, cli, conversations, hosts, i18n, jobs, native, rounds, router, system, waiting
from aichat_mcp.addresses import Address, load_addresses, seek
from aichat_mcp.conversations import Caller
from aichat_mcp.project import ROLES_FILE, project_language, read_roles
from aichat_mcp.system import Desktop

type Lines = Iterator[tuple[bool, str]]  # (是否标注告警 (!), 输出文本)

PACKAGE = Path(__file__).parent
STARTED = time.time()  # 进程启动时间，用于检测磁盘代码或配置是否新于运行中进程
LOCK_STUCK = 10  # 写入锁滞留告警阈值（秒）
RECENT = 24 * 3600  # 统计异常中断任务的回溯时间窗（秒）
LONGEST = 80  # 未识别名称的单行截断上限（字符）


def main() -> None:
    """终端入口：``python -m aichat_mcp doctor [项目目录]``；未指定目录时仅当当前目录为协作项目才检查登记。"""
    if isinstance(sys.stdout, io.TextIOWrapper):  # 英文系统的管道写不了中文，换成转义，不能因此报错退出
        sys.stdout.reconfigure(errors="backslashreplace")
    given = sys.argv[2:3]
    repo = Path(*given).resolve()
    if given and not repo.is_dir():
        sys.exit(i18n.tr("server.bad_repo", path=repo))
    print(report(repo if given or (repo / ROLES_FILE).exists() else None, desktop=system.current()))


def report(repo: Path | None, *, caller: Caller | None = None, desktop: Desktop | None = None) -> str:
    """执行分段只读自检并生成可公开粘贴的诊断报告；``repo`` 为空跳过登记检查，``caller`` 仅 MCP 调用传入。"""
    with i18n.speaking(_language(repo)):
        sections: list[tuple[str, list[tuple[str, Callable[[], Lines]]]]] = [
            ("", [("aichat", lambda: _tool(caller)), (i18n.tr("doctor.the_system"), lambda: _system(repo, desktop))]),
            (i18n.tr("doctor.hosts"), [
                (f"hosts/{host}.json", lambda host=host: _host(host, repo, desktop)) for host in hosts.names()
            ]),
            (i18n.tr("doctor.apps"), [(f"agents/{app}.json", lambda app=app: _app(app, desktop)) for app in apps.names()]),
        ]
        if caller:
            sections.append((i18n.tr("doctor.caller"), [(i18n.tr("doctor.caller"), lambda: _caller(caller, desktop))]))
        if repo:
            sections.append((i18n.tr("doctor.roles"), [(f"{ROLES_FILE}, .collab/addresses.json", lambda: _roles(repo, desktop))]))
        found = [(title, [line for label, check in checks for line in _safely(label, check)]) for title, checks in sections]
        count = sum(alert for _, lines in found for alert, _ in lines)
        text = [i18n.tr("doctor.some", count=count) if count else i18n.tr("doctor.fine")]
        for title, lines in found:
            text += ["", *([title, ""] if title else []), *(f"- {'(!) ' if alert else ''}{line}" for alert, line in lines)]
        return "\n".join(text)


def _safely(label: str, check: Callable[[], Lines]) -> Lines:
    """异常隔离包装：仅输出异常类名（JSON 语法错误附行号），避免透传可能包含本地路径或标题的错误原文。"""
    try:
        yield from check()
    except Exception as error:
        line = f":{error.lineno}" if isinstance(error, JSONDecodeError) else ""  # 设置文件写坏了，说清第几行
        yield True, i18n.tr("doctor.failed", what=label, error=type(error).__name__ + line)


def _language(repo: Path | None) -> str:
    try:
        return project_language(repo) if repo else i18n.current()
    except (ValueError, OSError):  # 后面查到登记时会说
        return i18n.current()


# ---- 本工具和系统 ----


def _tool(caller: Caller | None) -> Lines:
    try:
        sdk = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        sdk = i18n.tr("doctor.none")
    installed = {"site-packages", "dist-packages"} & set(PACKAGE.parts)
    yield False, i18n.tr(
        "doctor.tool", version=__version__, python=platform.python_version(), sdk=sdk,
        source=i18n.tr("doctor.installed") if installed else i18n.tr("doctor.from_source"),
    )
    changed = max(path.stat().st_mtime for kind in ("*.py", "*.json") for path in PACKAGE.rglob(kind))
    if caller and changed > STARTED:  # 终端里每次都是新启动的，不用提
        yield True, i18n.tr("doctor.stale")


def _system(repo: Path | None, desktop: Desktop | None) -> Lines:
    yield False, i18n.tr("doctor.system", system=platform.platform(), machine=platform.machine())
    computer = i18n.system_language()
    yield False, i18n.tr("doctor.languages", computer=computer, project=i18n.current()) if repo else i18n.tr("doctor.language", computer=computer)
    if desktop is None:
        yield False, i18n.tr("doctor.no_desktop")
    elif desktop.locked():
        yield True, i18n.tr("doctor.locked")
    elif not desktop.reachable():
        yield True, i18n.tr("doctor.unreachable")
    else:
        yield False, i18n.tr("doctor.reachable")


# ---- 窗口和软件 ----


def _host(host: str, repo: Path | None, desktop: Desktop | None) -> Lines:
    name, file = hosts.name(host), f"hosts/{host}.json"
    if desktop is None or (getattr(desktop, "platform", "") == "darwin" and not hosts.setting(host, "windows.darwin")):
        if hosts.bundles(host):
            packages = _packages(host)
            for version, personal, _ in packages:
                where = i18n.tr("doctor.personal") if personal else i18n.tr("doctor.shared")
                yield False, i18n.tr("doctor.bundle", name=f"{name} {version}", where=where)
            if not packages:
                yield False, i18n.tr("doctor.no_bundle", name=name, wanted=i18n.join(hosts.bundles(host)), file=file)
        return
    try:
        seen, windows = desktop.inspect(host), desktop.windows(host)
    except ValueError as error:
        if str(error) != i18n.tr("mac.permission"):
            raise
        yield True, f"{name} · {i18n.tr('mac.permission')}"
        return
    name = " ".join([name, *sorted({item.version for item in seen if item.version})])
    if windows:
        here = ""
        if repo and hosts.names_project(host):
            here = i18n.tr("doctor.here", count=sum(hosts.shows(host, window.title, repo.name) for window in windows))
        yield False, i18n.tr("doctor.windows", name=name, count=len(windows)) + here
        if not all(_allowed(desktop, window.hwnd) for window in windows):
            yield True, i18n.tr("doctor.privilege", name=name)
    elif not seen:
        yield False, i18n.tr("doctor.not_running", name=name, file=file)
    elif shown := [item for item in seen if item.shown and item.titled]:
        for kind in dict.fromkeys(item.kind for item in shown if not item.right_kind):
            yield True, i18n.tr("doctor.wrong_kind", name=name, kind=kind[:LONGEST], file=file)
        if any(item.right_kind for item in shown):  # 类名对，那就是标题不对
            yield True, i18n.tr("doctor.wrong_title", name=name, file=file)
    else:
        yield False, i18n.tr("doctor.hidden", name=name)


def _allowed(desktop: Desktop, hwnd: int) -> bool:
    try:
        desktop.check_privilege(hwnd)
    except ValueError:
        return False
    return True


def _packages(host: str) -> list[tuple[str, bool, set[str]]]:
    """扫描应用程序目录中的宿主应用包（目前用于 macOS ``.app``），返回 ``(版本号, 是否个人目录, 支持的协议列表)``。"""
    found = []
    for name in hosts.bundles(host):
        for folder, personal in ((Path("/Applications"), False), (Path.home() / "Applications", True)):
            about = folder / name / "Contents/Info.plist"
            if about.exists():
                info = plistlib.loads(about.read_bytes())
                schemes = {scheme for kind in info.get("CFBundleURLTypes", []) for scheme in kind.get("CFBundleURLSchemes", [])}
                found.append((str(info.get("CFBundleShortVersionString", "")), personal, schemes))
    return found


def _app(app: str, desktop: Desktop | None) -> Lines:
    parts, lost = [], ""
    if apps.setting(app, "cli"):
        try:
            program, source = cli.search(app)
        except ValueError:
            parts.append(i18n.tr("doctor.no_cli"))
        else:
            parts.append(i18n.tr("doctor.cli", source=source))
            lost = "" if Path(program).exists() else source  # 只有用户自己指的可能不存在
            if cli.unreviewed(app):
                parts.append(i18n.tr("doctor.unreviewed"))
    if saved := conversations.folder(app):
        there = (Path.home() / saved).is_dir()
        parts.append(i18n.tr("doctor.saved", folder=f"~/{saved}") if there else i18n.tr("doctor.not_saved", folder=f"~/{saved}"))
    places = apps.setting(app, "places", {}).values()
    links = [(place.get("host", ""), link) for place in places for link in _links(place)]
    for host, id in dict.fromkeys((host, urlsplit(link).netloc) for host, link in links):
        if pattern := hosts.extensions(host, id):
            versions = sorted(path.name[len(id) + 1:] for path in Path.home().glob(pattern))
            parts.append(i18n.tr("doctor.plugin", host=hosts.name(host), version=i18n.join(versions) or i18n.tr("doctor.none")))
    schemes = {scheme: _opens(scheme, desktop) for scheme in dict.fromkeys(urlsplit(link).scheme for _, link in links)}
    if good := [f"{scheme}://" for scheme, answer in schemes.items() if answer]:
        parts.append(i18n.tr("doctor.opens", schemes=i18n.join(good)))
    yield False, i18n.tr("doctor.app", app=app, parts=i18n.tr("list.rows").join(parts))
    if lost:
        yield True, i18n.tr("doctor.lost_cli", source=lost)
    for scheme in [scheme for scheme, answer in schemes.items() if answer is False]:
        yield False, i18n.tr("doctor.no_link", app=app, scheme=f"{scheme}://")


def _links(place: dict) -> list[str]:
    """收集位置配置中声明的原始协议链接模板（不含实际对话编号）。"""
    found = place.get("open"), place.get("leave"), place.get("linked", {}).get("open"), place.get("search", {}).get("wake")
    return [link for link in found if link]


def _opens(scheme: str, desktop: Desktop | None) -> bool | None:
    """检查系统是否已注册 ``scheme`` 协议处理器；当前平台无法检测时返回 ``None``。"""
    if desktop:
        return desktop.opens(scheme)
    bundled = [host for host in hosts.names() if hosts.bundles(host)]
    return any(scheme in schemes for host in bundled for *_, schemes in _packages(host)) if bundled else None


# ---- 谁在调用 ----


def _caller(caller: Caller, desktop: Desktop | None) -> Lines:
    app = next((app for app in apps.names() if conversations.rule(app, caller.client)), "")
    if app:  # 规则里带 * 的，后面是用户自己起的名字，所以只写规则
        yield False, i18n.tr("doctor.client", app=app, rule=conversations.rule(app, caller.client))
    else:
        name = " ".join(caller.client.split())[:LONGEST] or i18n.tr("doctor.none")
        yield True, i18n.tr("doctor.unknown_client", name=name)
        yield False, i18n.tr("doctor.meta", keys=i18n.join(sorted(caller.meta)) or i18n.tr("doctor.none"))
    if rounds.BACKGROUND in caller.env:
        yield False, i18n.tr("doctor.background")
        return
    host = ""
    if desktop:
        programs = desktop.launched_by()
        host = hosts.launcher(programs)
        if host:
            yield False, i18n.tr("doctor.launched", name=hosts.name(host))
        else:  # 只写程序名，文件夹里有用户名
            yield True, i18n.tr("doctor.unknown_launcher", names=i18n.join(PureWindowsPath(program).name for program in programs))
    if not app:
        return
    places = [place for place in apps.setting(app, "places").values() if "open" in place and host in ("", place.get("host"))]
    if not places:
        return
    if any(conversations.current(app, place, caller) for place in places):
        yield False, i18n.tr("doctor.chat")
    elif any(conversations.relayed(app, place, caller) for place in places):
        yield False, i18n.tr("doctor.relayed")
    elif not (given := conversations.given(app, caller)):
        yield True, i18n.tr("doctor.no_chat", where=apps.setting(app, "conversation.id"))
    elif not conversations.exists(app, given):
        yield True, i18n.tr("doctor.chat_not_saved", folder=f"~/{conversations.folder(app)}")
    else:
        yield True, i18n.tr("doctor.made_elsewhere", file=f"agents/{app}.json")


# ---- 登记 ----


def _roles(repo: Path, desktop: Desktop | None) -> Lines:
    if not (repo / ROLES_FILE).exists():
        yield False, i18n.tr("doctor.not_set_up")
        return
    roles, saved = read_roles(repo), load_addresses(repo)
    for number, role in enumerate(roles, 1):
        name = i18n.tr("doctor.role", number=number)
        if address := saved.get(role.id):
            yield from _safely(name, lambda address=address, name=name: _role(repo, name, address, desktop))
        else:
            yield False, i18n.tr("doctor.unregistered", name=name)
    yield from _stuck(repo)


def _role(repo: Path, name: str, address: Address, desktop: Desktop | None) -> Lines:
    where = f"{address.app} {address.method}"
    channel = address.place.get("channel", "")
    if channel not in router.CHANNELS:
        yield True, i18n.tr("doctor.no_channel", name=name, where=where)
        return
    text = i18n.tr("doctor.registered", name=name, where=where, channel=channel)
    if native.available(address, address):
        text += i18n.tr("doctor.native")
    if not address.host:
        yield False, text
        return
    on_mac = getattr(desktop, "platform", "") == "darwin"
    if on_mac:
        from aichat_mcp.macos import paste_rules

        if not paste_rules(address):
            yield True, f"{text} · {i18n.tr('mac.unsupported')}"
            return
    text += i18n.tr("doctor.auto_send") if address.auto_send else i18n.tr("doctor.paste_only")
    if desktop is None:
        yield True, text + i18n.tr("doctor.no_window_here")
    elif chatbox.put_away(desktop, address):
        yield False, text + i18n.tr("doctor.put_away")
    else:
        window, matched = seek(repo, address, desktop)
        # Mac 独立弹窗不靠链接切回。仅认原窗口或唯一重匹配，不认同项目兜底窗口。
        found = window is not None
        if on_mac and address.own_window and window:
            found = window.title == address.title and window.hwnd == matched.hwnd
        yield not found, text + (i18n.tr("doctor.window_found") if found else i18n.tr("doctor.window_lost"))
    if address.missing:
        yield True, i18n.tr("doctor.chat_gone", name=name)


def _stuck(repo: Path) -> Lines:
    """仅在检测到阻塞状态（自动通知上限、叫停、滞留写锁或近期中断任务）时输出告警行。"""
    try:
        rounds.check_limit(repo)
    except ValueError:
        yield True, i18n.tr("doctor.limit")
    if rounds.waiting_for_user(repo):
        yield True, i18n.tr("doctor.stopped")
    lock = repo / ".collab/write.lock"
    if lock.exists() and (seconds := time.time() - lock.stat().st_mtime) > LOCK_STUCK:
        yield True, i18n.tr("doctor.lock", seconds=round(seconds))
    broken = sum(
        job.state in (jobs.WAITING, jobs.RUNNING) and not jobs.alive(path) and time.time() - path.stat().st_mtime < RECENT
        for queue in (cli.QUEUE, waiting.QUEUE) for path, job in queue.jobs(repo)
    )
    if broken:
        yield True, i18n.tr("doctor.broken_jobs", count=broken)
