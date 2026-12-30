"""按对话编号自动重连：建联时记下编号，通知时先用链接切回那个对话。全程用假桌面和假的用户文件夹。"""

import asyncio
import json
from dataclasses import replace
from functools import partial
from pathlib import Path

import pytest
from mcp import Client
from mcp.types import Implementation

from aichat_mcp import adapter, addresses, apps, conversations, hosts, rounds, server, system
from aichat_mcp.addresses import _save, holder, load_addresses, locate, register, remember, seek
from aichat_mcp.conversations import Caller
from aichat_mcp.delivery import notify
from aichat_mcp.system import Window
from test_apps import post  # noqa: F401  # 夹具
from test_notify import FakeDesktop

ME = "f758eb2a-e77d-47f6"
SAVED = {
    "claude": f".claude/projects/g--项目/{ME}.jsonl",
    "codex": f".codex/sessions/2026/12/26/rollout-2026-12-26T14-{ME}.jsonl",
    "antigravity": f".gemini/antigravity/conversations/{ME}.db",
}
CALLERS = {
    "claude": Caller("claude-code", {}, {"CLAUDE_CODE_SESSION_ID": ME, "CLAUDE_CODE_ENTRYPOINT": "claude-vscode"}),
    "codex": Caller("codex-mcp-client", {"threadId": ME}, {}),
    "antigravity": Caller("antigravity-client", {"antigravity.google/conversation_id": ME}, {}),
}
LINKS = {
    "claude": f"vscode://anthropic.claude-code/open?session={ME}",
    "codex": f"vscode://openai.chatgpt/local/{ME}",
    "antigravity": f"vscode://google.google-antigravity/open-conversation?cascadeId={ME}",
}


@pytest.fixture(autouse=True)
def home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """三家的对话都存在这个假的用户文件夹里。"""
    folder = tmp_path_factory.mktemp("home")
    monkeypatch.setattr(Path, "home", lambda: folder)
    for saved in SAVED.values():
        (folder / saved).parent.mkdir(parents=True)
        (folder / saved).touch()
    return folder


@pytest.fixture
def desktop(repo: Path) -> FakeDesktop:
    return FakeDesktop(repo.name)


def test_target_checks_all_claims_after_enumerating_windows(repo: Path, desktop: FakeDesktop, monkeypatch: pytest.MonkeyPatch) -> None:
    """窗口枚举期间重新建联；旧登记也可能恰好让侧栏和独占角色指向同一编号。"""
    own = register(repo, "后端", "claude", method="window", window="11", caller=CALLERS["claude"], desktop=desktop)
    side = register(repo, "前端", "codex", method="sidebar", window="12", caller=CALLERS["codex"], desktop=desktop)
    other = replace(own, id="reviewer", name="第三方", hwnd=22)
    desktop.open = {22: own.title}
    windows = desktop.windows

    def rebind(host: str) -> list[Window]:
        result = windows(host)
        _save(repo, other)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(desktop, "windows", rebind)
        assert adapter.target_window(repo, desktop, side, 22) is None

    _save(repo, replace(side, hwnd=22))
    assert holder(repo, own, 22) == other
    snapshots = []

    def read(path: Path):
        snapshots.append(path)
        return load_addresses(path)

    monkeypatch.setattr(addresses, "load_addresses", read)
    assert adapter.target_window(repo, desktop, own, 22) is None
    assert snapshots == [repo]
    snapshots.clear()
    desktop.open[12] = side.title
    assert adapter.target_window(repo, desktop, side, 12) == Window(12, side.title)
    assert snapshots == [repo]


def test_each_app_tells_which_conversation_is_calling(home: Path) -> None:
    for app, caller in CALLERS.items():
        place = next(iter(apps.setting(app, "places").values()))
        current = lambda **change: conversations.current(app, place, Caller(**(vars(caller) | change)))  # noqa: B023, E731
        assert current() == ME, app
        assert conversations.link(place, ME) == LINKS[app]
        assert current(client="别的软件") == ""  # 替别的角色登记，不能把自己的对话记成它的
        assert current(env=dict(caller.env) | {rounds.BACKGROUND: "1"}) == ""  # 后台会话不在窗口里
        assert conversations.current(app, {"channel": "background"}, caller) == ""  # 打不开对话的位置，记了没用
        for strange in ("*", f"{ME[:6]}*", "../x", f"{ME}&x=1", ""):  # 编号会拼进路径和链接
            swap = lambda box: {key: strange if value == ME else value for key, value in box.items()}  # noqa: B023, E731
            assert current(meta=swap(caller.meta), env=swap(caller.env)) == "", (app, strange)
        (home / SAVED[app]).unlink()
        assert current() == "", app
    (home / SAVED["claude"]).touch()
    window = apps.setting("claude", "places.window")
    # 命令行里的对话也存在同一个文件夹，但插件打不开
    in_terminal = Caller("claude-code", {}, {"CLAUDE_CODE_SESSION_ID": ME, "CLAUDE_CODE_ENTRYPOINT": "cli"})
    assert conversations.current("claude", window, in_terminal) == ""


def test_the_tool_records_the_calling_conversation(repo: Path, desktop: FakeDesktop, monkeypatch: pytest.MonkeyPatch) -> None:
    """走一遍真的 MCP 调用：编号由软件附带，不用模型填，参数表里也看不到。"""
    monkeypatch.setattr(system, "current", lambda: desktop)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", ME)
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "claude-vscode")
    monkeypatch.delenv(rounds.BACKGROUND, raising=False)

    async def ask(client: str, meta: dict, **arguments: str) -> str:
        async with Client(server.create_server(), client_info=Implementation(name=client, version="1")) as session:
            tool = next(tool for tool in (await session.list_tools()).tools if tool.name == "register")
            assert "ctx" not in tool.input_schema["properties"]
            result = await session.call_tool("register", {"repo": str(repo), **arguments}, meta=meta)  # type: ignore[arg-type]
            return " ".join(getattr(item, "text", "") for item in result.content)

    told = asyncio.run(ask("claude-code", {}, name="后端", app="claude", method="window", window="写工具"))
    assert "重启后" in told and "请提醒用户" not in told
    assert "不用重新建联" in asyncio.run(ask("codex-mcp-client", {"threadId": ME}, name="前端", app="codex"))
    # 替别的角色登记：照旧登记，但说明没记下对话
    told = asyncio.run(ask("claude-code", {}, name="第三方", app="antigravity"))
    assert "没有记下" in told and "请提醒用户" in told
    found = load_addresses(repo)
    assert [found[id].conversation for id in ("backend", "frontend", "reviewer")] == [ME, ME, ""]


def test_one_conversation_is_one_role(repo: Path, desktop: FakeDesktop) -> None:
    register(repo, "前端", "codex", window="server.py", caller=CALLERS["codex"], desktop=desktop)
    before = load_addresses(repo)
    with pytest.raises(ValueError, match="已经登记给前端"):
        register(repo, "第三方", "codex", window="server.py", caller=CALLERS["codex"], desktop=desktop)
    assert load_addresses(repo) == before
    assert register(repo, "前端", "codex", window="server.py", caller=CALLERS["codex"], desktop=desktop).conversation == ME  # 自己再登记一次没关系


def test_a_notice_goes_back_to_the_same_conversation(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    for name, app in (("前端", "codex"), ("第三方", "antigravity")):
        register(repo, name, app, window="server.py", caller=CALLERS[app], auto_send=True, desktop=desktop)
        desktop.actions.clear()
        assert "已发送" in notify(repo, "后端", name, post, "看下", trigger="user", desktop=desktop)
        # 先切到这个项目的窗口再开链接，不然会开到别的项目里；开完再把光标放进输入框
        assert desktop.actions[:4] == ["等空闲5", "切到12", f"打开{LINKS[app]}", "f1"], app
    # 旧登记没有编号，照旧送
    register(repo, "前端", "codex", window="server.py", desktop=desktop)
    desktop.actions.clear()
    notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert not any(action.startswith("打开") for action in desktop.actions)
    # 等它切换时用户动了：整轮重来，只粘贴一次
    desktop.box = ""
    register(repo, "前端", "codex", window="server.py", caller=CALLERS["codex"], auto_send=True, desktop=desktop)
    desktop.actions.clear()

    def user_leaves_once() -> None:
        if len([action for action in desktop.actions if action.startswith("打开")]) == 1:
            desktop.touched, desktop.front = True, 13

    desktop.on_link = user_leaves_once
    assert "已发送" in notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert sum(action.startswith("打开") for action in desktop.actions) == 2
    assert sum(action.startswith("ctrl+v「[aichat") for action in desktop.actions) == 1


def test_a_separate_window_is_found_by_its_conversation(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    register(repo, "后端", "claude", method="window", window="写工具", caller=CALLERS["claude"], auto_send=True, desktop=desktop)
    title = desktop.open[11]
    send = lambda: notify(repo, "前端", "后端", post, "看下", trigger="user", desktop=desktop)  # noqa: E731

    def arrives_in(hwnd: int, shown: str) -> None:
        def on_link() -> None:
            desktop.open[hwnd] = shown
            desktop.front = desktop.target = hwnd

        desktop.on_link = on_link

    # VS Code 把链接交给最后用过的主窗口，单独拖出来的窗口不算：先到这个项目的主窗口，免得开到别的项目里
    # 开链接只把标签翻到前面，主窗口会跟着跳出来，要再切回去；光标可能还停在某条消息上，全选会选中整段聊天，要用命令放进输入框
    def main_window_jumps_out() -> None:
        desktop.front = 12

    desktop.focused, desktop.page, desktop.on_link = False, "整段聊天记录", main_window_jumps_out
    assert "已发送" in send() and desktop.actions[1:5] == ["切到11", "切到12", f"打开{LINKS['claude']}", "切到11"]
    assert desktop.stray == [] and "切到13" not in desktop.actions
    assert desktop.clipboard == "用户复制的"
    desktop.actions.clear()
    # 窗口还在，只是活动标签换成了代码文件：还切到原来那个窗口
    desktop.open = {hwnd: f"{hwnd}.py - {repo.name} - Visual Studio Code" for hwnd in (10, 11, 14)}
    arrives_in(11, title)
    assert "已发送" in send() and desktop.actions[1] == "切到11"
    desktop.actions.clear()
    # 重启后编号变了、活动标签是代码文件：链接切回来，标题对上才粘贴
    desktop.open = {21: f"contracts.py - {repo.name} - Visual Studio Code"}
    arrives_in(21, title)
    assert "已发送" in send() and desktop.actions[1:3] == ["切到21", f"打开{LINKS['claude']}"]
    # 软件把对话开在这个项目的另一个窗口：跟过去
    desktop.open = {22: f"server.py - {repo.name} - Visual Studio Code", 23: f"x.py - {repo.name} - Visual Studio Code"}
    arrives_in(23, title)
    assert "已发送" in send() and desktop.front == 23
    # 对话切出来了，前台却停在主窗口：按标题找过去
    desktop.open = {22: f"server.py - {repo.name} - Visual Studio Code", 23: f"x.py - {repo.name} - Visual Studio Code"}

    def main_window_comes_first() -> None:
        desktop.open[23], desktop.front = title, 22

    desktop.on_link = main_window_comes_first
    assert "已发送" in send() and desktop.front == 23 and desktop.actions[-13].startswith("切到23")
    sent = len(desktop.sent)
    # 没切成（开了新对话、弹框挡着）或者切到了别的地方：停下，不粘贴
    for hwnd, shown in ((22, f"Claude Code - {repo.name} - Visual Studio Code"), (13, desktop.open[22])):
        desktop.open = {22: f"server.py - {repo.name} - Visual Studio Code"}
        desktop.actions.clear()
        arrives_in(hwnd, shown)
        with pytest.raises(ValueError, match="没能切到后端登记的对话"):
            send()
        assert not any("ctrl" in action for action in desktop.actions)
    # 这个项目一个窗口都没开
    desktop.open = {13: "别的 - 其他项目 - Visual Studio Code"}
    desktop.actions.clear()
    with pytest.raises(ValueError, match="重新建联"):
        send()
    assert desktop.actions == [] and len(desktop.sent) == sent


def test_a_chat_moved_back_into_the_main_window_does_not_lock_it(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    """Claude 登记成独立窗口，后来又回到主窗口当标签页：只剩一个窗口，那就是主窗口，侧栏照样送得到，Claude 自己也送得到。"""
    title = desktop.open[11]
    register(repo, "后端", "claude", method="window", window="写工具", caller=CALLERS["claude"], auto_send=True, desktop=desktop)
    for name, app in (("前端", "codex"), ("第三方", "antigravity")):
        register(repo, name, app, caller=CALLERS[app], auto_send=True, desktop=desktop)
    before, other = load_addresses(repo), desktop.open[13]

    def send(sender: str, name: str) -> int:
        desktop.actions.clear()
        assert "已发送" in notify(repo, sender, name, post, "看下", trigger="user", desktop=desktop), name
        assert "切到13" not in desktop.actions
        return int(desktop.actions[1].removeprefix("切到"))

    rounds_of = (("后端", "前端"), ("前端", "第三方"), ("第三方", "后端")), (("前端", "后端"), ("后端", "前端"), ("后端", "第三方"))
    for main in (12, 31):  # 直接拖回去的，主窗口还是那个；重启过的，编号也变了
        for order in rounds_of:  # 先通知谁都一样
            for address in before.values():
                _save(repo, address)
            desktop.open = {main: title, 13: other}
            assert [send(*pair) for pair in order] == [main] * 3, (main, order)
            # 又拖了出来，主窗口的编号不变：侧栏回主窗口，Claude 去它自己的窗口
            desktop.open = {main: f"server.py - {repo.name} - Visual Studio Code", 41: title, 13: other}
            assert [send("后端", "前端"), send("前端", "第三方"), send("第三方", "后端")] == [main, main, 41], (main, order)
            assert {a.name: a.hwnd for a in load_addresses(repo).values()} == {"后端": 11, "前端": main, "第三方": main}  # 独立窗口每次按标题找


def _shows(desktop: FakeDesktop, repo: Path, *windows: int) -> FakeDesktop:
    desktop.open = {hwnd: f"{hwnd}.py - {repo.name} - Visual Studio Code" for hwnd in windows}
    return desktop


def test_window_selection_explains_the_candidate_or_conflict() -> None:
    """只给宿主窗口列表和占用编号，区分原登记、重选、临时借用和无法确定的情况。"""
    chat = Window(12, "写工具 - 项目 - Visual Studio Code")
    file = Window(41, "笔记.md - 项目 - Visual Studio Code")
    side = hosts.WindowTarget(
        project="项目", host="vscode", hwnd=12, title=file.title, own_window=False,
        titled=False, linked=True, switchable=True, can_focus=True,
    )
    lost = replace(side, hwnd=11)
    own = replace(lost, own_window=True, titled=True, title=chat.title)
    free = hosts.WindowClaims()
    held = hosts.WindowClaims(held=frozenset({12}))
    guess = hosts.WindowClaims(guessed=frozenset({12}))
    why = hosts.WindowReason
    for target, windows, claims, expected, reason in (
        (side, (chat, file), guess, chat, why.REGISTERED),
        (lost, (chat, file), guess, file, why.UNIQUE),
        (lost, (chat,), guess, chat, why.UNIQUE),
        (replace(lost, can_focus=False), (chat,), guess, None, why.GUESSED),
        (side, (chat,), held, None, why.HELD),
        (lost, (chat, file), free, None, why.AMBIGUOUS),
        (lost, (), free, None, why.MISSING),
        (own, (chat,), free, chat, why.BORROWED),
        (own, (chat, file), free, chat, why.UNIQUE),
        (own, (file,), free, file, why.WAKE),
    ):
        assert hosts.select_window(target, windows, claims) == hosts.WindowChoice(expected, reason), reason


def test_a_guess_never_replaces_the_registered_main_window(repo: Path, desktop: FakeDesktop) -> None:
    """Claude 登记成独立窗口，两个侧栏在主窗口：标题像独立窗口只是猜测，编号对得上才是真的占着。"""
    chat, code, note = (f"{name} - {repo.name} - Visual Studio Code" for name in ("写工具", "a.py", "笔记.md"))
    desktop.open = {11: chat, 12: code}
    register(repo, "后端", "claude", window="11", method="window", caller=CALLERS["claude"], desktop=desktop)
    for name, app in (("前端", "codex"), ("第三方", "antigravity")):
        register(repo, name, app, window="12", caller=CALLERS[app], desktop=desktop)
    saved = load_addresses(repo)

    def found(role: str) -> int:
        window, _ = seek(repo, saved[role], desktop)
        return window.hwnd if window else 0

    for case, windows, sidebar in (
        ("正常两个窗口", {11: chat, 12: code}, 12),
        ("拖回主窗口，另有文件弹窗", {12: chat, 41: note}, 12),
        ("拖回主窗口，又看着别的文件", {12: code, 41: note}, 12),
        ("只列出独立窗口", {11: chat}, 0),
        ("独立窗口看着别的文件", {11: note}, 0),
        ("重启后编号都变了", {21: chat, 22: code}, 22),
        ("只剩主窗口，编号也变了", {31: chat}, 31),
        ("编号都变了，主窗口有两个可能", {22: code, 41: note}, 0),
    ):
        for items in (list(windows.items()), list(windows.items())[::-1]):
            desktop.open = dict(items)
            assert (found("frontend"), found("reviewer")) == (sidebar, sidebar), case
    # 自检也不能说只剩独立窗口时侧栏还找得到
    desktop.open = {11: chat}
    for role in ("frontend", "reviewer"):
        with pytest.raises(ValueError, match="重新建联"):
            locate(repo, saved[role], desktop)
    assert load_addresses(repo) == saved


def test_only_a_proven_window_is_remembered(repo: Path, desktop: FakeDesktop, monkeypatch: pytest.MonkeyPatch) -> None:
    """找窗口时只看不存；送到并核验过的才记下，不盖掉新的登记，不占别人的窗口，也不动别的字段。"""
    chat, code = (f"{name} - {repo.name} - Visual Studio Code" for name in ("写工具", "a.py"))
    desktop.open = {11: chat, 12: code}
    register(repo, "后端", "claude", window="11", method="window", caller=CALLERS["claude"], desktop=desktop)
    register(repo, "前端", "codex", window="12", caller=CALLERS["codex"], auto_send=True, desktop=desktop)
    register(repo, "第三方", "antigravity", window="12", caller=CALLERS["antigravity"], desktop=desktop)
    saved = load_addresses(repo)
    own, side, other = saved["backend"], saved["frontend"], saved["reviewer"]
    desktop.open = {21: chat, 22: code}
    assert (locate(repo, side, desktop).hwnd, locate(repo, own, desktop).hwnd) == (22, 21) and load_addresses(repo) == saved
    # 别人的独立窗口不能用，独立窗口也不能用侧栏所在的；侧栏之间可以共用
    assert [holder(repo, *pair) for pair in ((side, 11), (side, 12), (side, 22), (own, 12), (own, 11))] == [own, None, None, side, None]

    main = Window(22, code)
    assert not remember(repo, own, Window(21, chat)) and not remember(repo, side, Window(12, "别的标题"))  # 独立窗口不记；没换编号不用记
    assert not remember(repo, side, Window(11, chat)) and load_addresses(repo) == saved
    assert remember(repo, side, main) and load_addresses(repo) == saved | {"frontend": replace(side, hwnd=22, title=code)}
    # 拿着送之前的登记再来一次，或者期间关掉了自动回车、换了位置、取消了登记：都不覆盖
    for changed in (replace(side, hwnd=22, title=code), replace(side, auto_send=False), replace(side, method="cli", hwnd=0)):
        _save(repo, changed)
        assert not remember(repo, side, main) and load_addresses(repo)["frontend"] == changed
    # 标题是对话名的，留着登记时的名字，以后还要拿它核对
    tab = replace(own, method="tab", hwnd=12)
    _save(repo, tab)
    assert remember(repo, tab, main) and load_addresses(repo)["backend"] == replace(tab, hwnd=22)

    # 等写锁的时候才被别人占走的，也不记
    from aichat_mcp import addresses

    _save(repo, own)
    lock = addresses.write_lock

    def taken_meanwhile(folder: Path) -> object:
        monkeypatch.setattr(addresses, "write_lock", lock)
        _save(repo, replace(own, hwnd=22))
        return lock(folder)

    monkeypatch.setattr(addresses, "write_lock", taken_meanwhile)
    assert not remember(repo, other, main) and load_addresses(repo)["reviewer"] == other


def test_a_previous_delivery_can_remember_the_window_during_the_next(
    repo: Path, desktop: FakeDesktop, post: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """上一条通知刚放开桌面锁，下一条已选窗，上一条才把新编号和主窗口标题写回。"""
    original = register(repo, "前端", "codex", window="12", caller=CALLERS["codex"], auto_send=True, desktop=desktop)
    title = f"笔记.md - {repo.name} - Visual Studio Code"
    desktop.open = {22: title}
    save = desktop.save_clipboard

    def previous_finishes() -> tuple[object, int]:
        assert remember(repo, original, Window(22, title))
        return save()

    monkeypatch.setattr(desktop, "save_clipboard", previous_finishes)
    assert "已发送" in notify(repo, "后端", "前端", post, "下一条", trigger="user", desktop=desktop)
    assert desktop.front == 22 and len(desktop.sent) == 1 and desktop.clipboard == "用户复制的"
    assert load_addresses(repo)["frontend"] == replace(original, hwnd=22, title=title)


def test_a_sidebar_without_a_link_cannot_follow_a_new_registration_mid_paste(
    repo: Path, desktop: FakeDesktop, post: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """旧侧栏没有编号可开链接。已经选了 11，新登记指到另一扇 12，不能把它当成上一轮补记 11。"""
    original = register(repo, "前端", "codex", method="sidebar", window="11", auto_send=True, desktop=desktop)
    assert not original.switchable
    save = desktop.save_clipboard

    def relink() -> tuple[object, int]:
        register(repo, "前端", "codex", method="sidebar", window="12", auto_send=True, desktop=desktop)
        return save()

    monkeypatch.setattr(desktop, "save_clipboard", relink)
    with pytest.raises(ValueError, match="登记"):
        notify(repo, "后端", "前端", post, "旧窗口不可用", trigger="user", desktop=desktop)
    assert not desktop.sent and not desktop.box and desktop.clipboard == "用户复制的"
    assert load_addresses(repo)["frontend"].hwnd == 12


def test_a_restarted_sidebar_follows_only_a_proven_main_window(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    """主窗显示 Claude，也可能是 Claude 的独立窗。让链接实际切换前台，不能靠枚举顺序判断。"""
    own = register(repo, "后端", "claude", method="window", window="11", caller=CALLERS["claude"], desktop=desktop)
    side = register(repo, "前端", "codex", window="12", caller=CALLERS["codex"], desktop=desktop)
    windows = {31: own.title, 41: desktop.open[12], 13: desktop.open[13]}
    checked: list[int] = []
    desktop.check_privilege = checked.append  # type: ignore[method-assign]
    send = partial(notify, repo, "后端", "前端", post, "核对主窗口", trigger="user", desktop=desktop)

    def reset() -> None:
        _save(repo, own)
        _save(repo, side)
        desktop.box = ""
        desktop.actions.clear()
        checked.clear()

    for main in (31, 41):
        for order in (list(windows.items()), list(reversed(windows.items()))):
            reset()
            desktop.open = dict(order)
            starts: list[int] = []

            def follow() -> None:
                starts.append(desktop.front)
                assert load_addresses(repo)["frontend"] == side
                desktop.front = desktop.target = main

            desktop.on_link = follow
            assert "已粘贴" in send()
            assert starts == ([31, 41] if main == 31 else [31])
            assert desktop.actions.count("f1") == 1 and "切到13" not in desktop.actions
            assert main in checked and desktop.front == main and not desktop.stray
            assert desktop.box.startswith("[aichat:") and not desktop.sent
            assert load_addresses(repo)["frontend"] == replace(side, hwnd=main, title=windows[main])

    # 链接没反应、去了其他项目、前台刚被别人独占：不能运行聚焦命令，也不能写回候选编号。
    for result in ("没反应", "其他项目", "被占用", "重试前换了项目"):
        reset()
        desktop.open = dict(windows)

        def wrong() -> None:
            if result == "其他项目":
                desktop.front = 13
            if result == "被占用":
                _save(repo, replace(own, hwnd=31))
                desktop.front = 31
            if result == "重试前换了项目":
                desktop.open[41] = windows[13]

        desktop.on_link = wrong
        with pytest.raises(ValueError):
            send()
        assert "f1" not in desktop.actions and desktop.box == "" and load_addresses(repo)["frontend"] == side
        assert desktop.actions.count(f"打开{LINKS['codex']}") == (2 if result in ("没反应", "被占用") else 1)


def test_same_title_cannot_redirect_to_another_exclusive_window(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    """同项目的两个独立对话同名，不能跑到先枚举出来的另一个角色那里。"""
    title = desktop.open[11]
    desktop.open = {21: title, 11: title, 12: desktop.open[12]}
    register(repo, "后端", "claude", method="window", window="11", caller=CALLERS["claude"], desktop=desktop)
    register(repo, "前端", "codex", method="window", window="21", caller=CALLERS["codex"], desktop=desktop)
    desktop.on_link = lambda: setattr(desktop, "front", 11)
    assert "已粘贴" in notify(repo, "前端", "后端", post, "核对窗口", trigger="user", desktop=desktop)
    assert desktop.front == 11 and desktop.box.startswith("[aichat:")


def test_a_tab_shares_the_main_window(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    """Claude 开成主窗口里的标签页，两个侧栏在同一个窗口：都能登记，送之前先切到那个标签。"""
    title = f"写工具 - {repo.name} - Visual Studio Code"
    desktop.open = {11: title}
    claude = partial(register, repo, "后端", "claude", caller=CALLERS["claude"], auto_send=True, desktop=desktop)
    # 只有一个窗口，那就是主窗口：独占了，侧栏就没地方登记
    with pytest.raises(ValueError, match="只开着一个窗口.*method=tab"):
        claude(method="window")
    assert load_addresses(repo) == {}
    mine = claude(chat_name="写工具")
    assert (mine.method, mine.hwnd, mine.conversation) == ("tab", 11, ME)
    for name, app in (("前端", "codex"), ("第三方", "antigravity")):
        assert register(repo, name, app, caller=CALLERS[app], auto_send=True, desktop=desktop).hwnd == 11
    send = lambda: notify(repo, "前端", "后端", post, "看下", trigger="user", desktop=desktop)  # noqa: E731

    def shows(hwnd: int, text: str) -> None:
        def on_link() -> None:
            desktop.open[hwnd], desktop.front = text, hwnd

        desktop.on_link = on_link
        desktop.actions.clear()

    # 没有对话编号就切不回来，不能登记，哪怕能用命令放光标
    with pytest.raises(ValueError, match="没认出是哪个对话"):
        register(repo, "后端", "claude", method="tab", chat_name="写工具", desktop=desktop)
    # 标签本来就显示着，光标可能在侧栏里：照样开链接
    desktop.focused = False
    shows(11, title)
    assert "已发送" in send() and desktop.actions[1:3] == ["切到11", f"打开{LINKS['claude']}"]
    # 用户正在看别的文件；重启后换了编号，或者有两个窗口都像，也靠链接找回来
    for windows in ((11,), (21,), (31, 32)):
        desktop.open = {hwnd: f"{hwnd}.py - {repo.name} - Visual Studio Code" for hwnd in windows}
        shows(windows[-1], title)
        assert "已发送" in send() and desktop.front == windows[-1], windows
    # 登记的窗口其实是别人的独立窗口，主窗口又有两个：先到哪个主窗口都行，不能又回到那个独立窗口
    register(repo, "前端", "codex", method="window", window="41", caller=CALLERS["codex"], desktop=_shows(desktop, repo, 41, 42, 43))
    _save(repo, replace(load_addresses(repo)["backend"], hwnd=41))
    shows(42, title)
    assert "已发送" in send() and desktop.actions[1] == "切到42"
    register(repo, "前端", "codex", caller=CALLERS["codex"], auto_send=True, desktop=_shows(desktop, repo, 11))
    # 没切过去，不粘贴
    desktop.open = {11: f"a.py - {repo.name} - Visual Studio Code"}
    shows(11, desktop.open[11])
    with pytest.raises(ValueError, match="没能切到后端登记的对话"):
        send()
    assert not any("ctrl" in action for action in desktop.actions)


def test_registering_a_tab_is_careful(repo: Path, desktop: FakeDesktop) -> None:
    code, tab = f"a.py - {repo.name} - Visual Studio Code", f"写工具 - {repo.name} - Visual Studio Code"
    claude = partial(register, repo, "后端", "claude", caller=CALLERS["claude"], desktop=desktop)
    # 几个窗口：请用户指认，还要说清是标签页还是单独的窗口，只给窗口不够
    desktop.open = {11: tab, 12: code}
    for window in ("", "11"):
        with pytest.raises(ValueError, match="(?s)写工具.*method=tab.*method=window"):
            claude(window=window)
    assert claude(window="11", method="window").own_window and not claude(window="11", method="tab").own_window
    # 别人独占的窗口也算一个窗口：剩下的不能当成唯一的窗口
    desktop.open[12] = f"第三方的对话 - {repo.name} - Visual Studio Code"
    register(repo, "第三方", "claude", window="12", method="window", desktop=desktop)
    with pytest.raises(ValueError, match="method=tab"):
        claude()
    # 没有编号就没法切回去
    desktop.open = {11: tab}
    with pytest.raises(ValueError, match="没认出是哪个对话"):
        claude(caller=None)
    # 登记时用户点开了别的文件，记下的标题就是错的
    for shown, name, right in (
        ("a.py", "写工具", False), ("写工具.py", "写工具", False), ("写工具", "写工具", True), ("写工具  ", "写工具", True),
        ("给协作工具加上标签页登记…", "给协作工具加上标签页登记和剪贴板", True), ("给协作工具加上标签页登记…", "给别的工具加", False),
        ("甲 - 乙", "甲 - 乙", True), (f"{repo.name} - 说明", f"{repo.name} - 说明", True), ("…", "写工具", False),
    ):
        desktop.open = {11: f"{shown} - {repo.name} - Visual Studio Code"}
        if right:
            assert claude(chat_name=name).title == desktop.open[11]
        else:
            with pytest.raises(ValueError, match="请用户点回"):
                claude(chat_name=name)


def test_a_taken_window_says_who_took_it(repo: Path, desktop: FakeDesktop) -> None:
    """以前独占登记过主窗口的，侧栏登记时要说清是谁占着、怎么办。"""
    register(repo, "后端", "claude", window="11", method="window", desktop=desktop)
    del desktop.open[12]
    with pytest.raises(ValueError, match="后端登记成独占.*重新建联"):
        register(repo, "第三方", "antigravity", desktop=desktop)
    desktop.open = {12: f"a.py - {repo.name} - Visual Studio Code"}
    register(repo, "第三方", "antigravity", desktop=desktop)
    with pytest.raises(ValueError, match="已经登记给第三方"):  # 侧栏没有独占，不能说成独占
        register(repo, "前端", "codex", method="window", desktop=desktop)


def test_never_opens_a_conversation_that_is_gone(repo: Path, desktop: FakeDesktop, home: Path, post: str) -> None:  # noqa: F811
    """对话删了还去开，软件会给一个新的，通知就发错地方了。"""
    register(repo, "前端", "codex", window="server.py", caller=CALLERS["codex"], auto_send=True, desktop=desktop)
    (home / SAVED["codex"]).unlink()
    with pytest.raises(ValueError, match="前端登记的对话.*重新建联"):
        notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert desktop.actions == [] and rounds._load(repo)["notices"] == {}
    # 侧栏的窗口换了人：开链接也不能开到别的窗口去
    (home / SAVED["codex"]).touch()
    desktop.on_link = lambda: setattr(desktop, "front", 11)
    with pytest.raises(ValueError, match="没能切到"):
        notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert desktop.sent == []
    # 重启后有两个窗口都像：侧栏的标题看不出是哪个，不猜
    desktop.open = {hwnd: f"{hwnd}.py - {repo.name} - Visual Studio Code" for hwnd in (31, 32)}
    desktop.actions.clear()
    with pytest.raises(ValueError, match="对不上"):
        notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert desktop.actions == []


def test_a_new_host_needs_no_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """窗口怎么认、标题怎么写都在 hosts/ 里。"""
    for title, found in (
        ("a.py - 项目 - Visual Studio Code", True), ("a.py - 项目 (工作区) - Visual Studio Code", True),
        ("a.py - 项目 (Workspace) - Visual Studio Code", True), ("项目.py - 别的 - Visual Studio Code", False),
        ("a.py - 项目2 - Visual Studio Code", False),
    ):
        assert hosts.shows("vscode", title, "项目") is found, title
    (tmp_path / "newhost.json").write_text(json.dumps({"name": "新窗口", "title": {"separator": " | ", "after_project": []}}), encoding="utf-8")
    monkeypatch.setattr(hosts, "FOLDER", tmp_path)
    assert hosts.name("newhost") == "新窗口" and hosts.shows("newhost", "甲 | 项目", "项目")
    assert not hosts.shows("newhost", "甲 - 项目", "项目")


def test_places_that_open_conversations_are_complete() -> None:
    keys = {"name", "windows", "title", "apps"}
    for path in hosts.FOLDER.glob("*.json"):
        assert keys <= set(hosts._pack(path.stem)) <= keys | {"extensions"} and set(system.SYSTEMS) <= set(hosts.setting(path.stem, "windows")), path.name
    for app in apps.names():
        for name, place in apps.setting(app, "places").items():
            assert "host" not in place or (hosts.FOLDER / f"{place['host']}.json").exists(), (app, name)
            assert "host" not in place or {"open", "titled"} & set(place), (app, name)  # 切不过去的，至少要能核对
            if "open" in place:
                assert "{{conversation}}" in place["open"] and "{{conversation}}" in apps.setting(app, "conversation.saved")
                assert apps.setting(app, "client") and ".." not in apps.setting(app, "conversation.saved")
