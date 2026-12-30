"""各家自己的桌面软件：认出是从哪个软件里建联，把通知送进它的窗口。全程用假桌面。"""

import json
import os
import sys
from functools import partial
from pathlib import Path

import pytest

from aichat_mcp import hosts, native, rounds
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.conversations import Caller
from aichat_mcp.delivery import notify
from test_apps import fresh_settings, post  # noqa: F401  # 夹具
from test_conversations import CALLERS, LINKS, ME, SAVED, desktop, home  # noqa: F401  # 夹具
from test_notify import FakeDesktop

LINK, AWAY = f"codex://threads/{ME}", "codex://threads/new"
IN_CODEX = ["codex.exe", "ChatGPT.exe", "ChatGPT.exe", "explorer.exe"]
IN_VSCODE = ["codex.exe", "Code.exe", "Code.exe", "explorer.exe"]
STORE = r"C:\Program Files\WindowsApps\AnthropicPBC.Claude_19_x64\app\Claude.exe"
BUNDLED = r"C:\Users\me\AppData\Roaming\Claude\claude-code\2.1\claude.exe"
PLUGIN = r"c:\Users\me\.vscode\extensions\anthropic.claude-code\resources\native-binary\claude.exe"
IN_CLAUDE = Caller("claude-code", {}, {"CLAUDE_CODE_SESSION_ID": ME, "CLAUDE_CODE_ENTRYPOINT": "claude-desktop"})
RESUME = f"claude://resume?session={ME}"


@pytest.fixture
def codex(repo: Path, desktop: FakeDesktop):  # noqa: F811
    desktop.apps = {"chatgpt": {51: "ChatGPT"}}
    desktop.launchers = IN_CODEX
    return partial(register, repo, "前端", "codex", caller=CALLERS["codex"], auto_send=True, desktop=desktop)


def test_the_app_that_started_us_decides_the_place(repo: Path, desktop: FakeDesktop, codex) -> None:  # noqa: F811
    """插件和桌面版报的名字、编号都一样，只有看是谁启动的才分得清。"""
    address = codex()
    assert (address.method, address.host, address.hwnd, address.conversation) == ("desktop", "chatgpt", 51, ME)
    desktop.launchers = IN_VSCODE
    assert codex(window="server.py").method == "sidebar"
    # 从 VS Code 的终端里打开的桌面软件：近的那个才是
    desktop.launchers = [*IN_CODEX[:2], *IN_VSCODE[1:]]
    assert codex().method == "desktop"
    # 说了要登记在哪，就按说的来
    assert codex(method="sidebar", window="server.py").method == "sidebar"
    # 找不到是谁启动的：不猜，请用户说
    desktop.launchers = ["codex.exe", "explorer.exe"]
    before = load_addresses(repo)
    with pytest.raises(ValueError, match="(?s)sidebar.*desktop"):
        codex()
    assert load_addresses(repo) == before
    # 替别人登记时，启动自己的是谁不算数
    desktop.launchers = IN_CODEX
    assert register(repo, "前端", "codex", caller=CALLERS["claude"], window="server.py", desktop=desktop).method == "sidebar"
    # 从一个没有它的位置的软件里启动的，也不猜
    desktop.launchers = ["codex.exe", "Antigravity.exe"]
    with pytest.raises(ValueError, match="(?s)sidebar.*desktop"):
        codex()


def test_a_desktop_app_has_one_window_for_all_projects(repo: Path, desktop: FakeDesktop, codex) -> None:  # noqa: F811
    desktop.apps = {}
    with pytest.raises(ValueError, match="没找到 ChatGPT 的窗口"):
        codex()
    desktop.apps = {"chatgpt": {51: "ChatGPT", 52: "ChatGPT"}}
    with pytest.raises(ValueError, match="(?s)51.*52"):
        codex()
    assert codex(window="52").hwnd == 52
    # 没有对话编号就没法切过去，也不知道光标在哪
    with pytest.raises(ValueError, match="没认出是哪个对话"):
        codex(caller=None, method="desktop", window="52")


def test_a_notice_reaches_the_desktop_app(repo: Path, desktop: FakeDesktop, codex, post: str) -> None:  # noqa: F811
    codex()
    send = lambda: notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)  # noqa: E731
    desktop.actions.clear()
    checked: list[int] = []
    desktop.check_privilege = checked.append  # type: ignore[method-assign]
    assert "已发送" in send() and desktop.actions[:4] == ["等空闲5", "切到51", f"打开{AWAY}", f"打开{LINK}"] and checked == [51]
    assert "f1" not in desktop.actions and not any("codex/local" in action for action in desktop.actions)
    # 输入框里有字：停下
    desktop.box = "写了一半"
    with pytest.raises(ValueError, match="已经有内容"):
        send()
    desktop.box = ""
    # 重启后编号变了，开着两个窗口也没关系，链接会切过去
    desktop.apps["chatgpt"] = {61: "ChatGPT", 62: "ChatGPT"}
    assert "已发送" in send() and desktop.front == 61
    # 收在托盘里：先等用户停手，再用链接叫出来，权限也要重新看
    desktop.apps["chatgpt"] = {}
    checked.clear()

    def comes_out() -> None:
        desktop.apps["chatgpt"] = {71: "ChatGPT"}
        desktop.front = desktop.target = 71

    desktop.on_link = comes_out
    desktop.actions.clear()
    assert "已发送" in send() and desktop.actions[:3] == ["等空闲5", f"打开{LINK}", "切到71"] and checked == [71]
    # 等用户停手的时候，用户把它收进了托盘：重新叫出来
    wait = desktop.wait_idle

    def put_away(seconds: float, deadline: float) -> None:
        wait(seconds, deadline)
        desktop.apps["chatgpt"] = {}

    desktop.wait_idle = put_away  # type: ignore[method-assign]
    desktop.actions.clear()
    assert "已发送" in send() and desktop.actions[:3] == ["等空闲5", f"打开{LINK}", "切到71"]
    desktop.wait_idle = wait  # type: ignore[method-assign]
    # 叫不出来：说明原因，什么都不按
    desktop.apps["chatgpt"], desktop.on_link = {}, lambda: None
    desktop.actions.clear()
    with pytest.raises(ValueError, match="没能打开前端登记的对话.*ChatGPT"):
        send()
    assert desktop.actions == ["等空闲5", f"打开{LINK}"] and desktop.clipboard == "用户复制的"
    # VS Code 不这样叫：链接可能把对话开到别的项目里
    codex(method="sidebar", window="server.py")
    desktop.open = {}
    desktop.actions.clear()
    with pytest.raises(ValueError, match="对不上"):
        send()
    assert desktop.actions == []


def test_a_sign_in_page_never_gets_an_enter(repo: Path, desktop: FakeDesktop, codex, post: str) -> None:  # noqa: F811
    """登录过期时，链接会停在登录页，那里也有空的输入框。单行的框存不住换行，读回来对不上，就不会按回车。"""
    codex()
    desktop._paste = lambda: setattr(desktop, "box", desktop.clipboard.replace("\n", ""))  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="读不到"):
        notify(repo, "后端", "前端", post, "看下", trigger="user", desktop=desktop)
    assert desktop.sent == [] and rounds._load(repo)["count"] == 0


def test_claude_on_the_desktop_can_be_checked_by_its_title(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    desktop.apps, desktop.launchers = {"claude": {81: "写工具 — 第二版 — Claude"}}, [BUNDLED, STORE, "explorer.exe"]
    claude = partial(register, repo, "后端", "claude", caller=IN_CLAUDE, auto_send=True, desktop=desktop)
    address = claude(chat_name="写工具 — 第二版")
    assert (address.method, address.hwnd, address.conversation) == ("desktop", 81, ME)
    send = lambda: notify(repo, "前端", "后端", post, "看下", trigger="user", desktop=desktop)  # noqa: E731

    def shows(title: str) -> None:
        desktop.on_link = lambda: desktop.apps["claude"].update({81: title})
        desktop.actions.clear()

    # 正看着别的对话：切回来再贴
    desktop.apps["claude"][81] = "别的对话 — Claude"
    shows(address.title)
    assert "已发送" in send() and desktop.actions[:3] == ["等空闲5", "切到81", f"打开{RESUME}"]
    # 本来就显示着时，再开链接不管光标在哪：先离开，再切回来
    away = "claude://claude.ai/new?surface=chat"

    def turns() -> None:
        desktop.apps["claude"][81] = "Claude" if desktop.actions[-1] == f"打开{away}" else address.title

    desktop.on_link = turns
    desktop.actions.clear()
    before = desktop.pauses
    assert "已发送" in send() and desktop.actions[:4] == ["等空闲5", "切到81", f"打开{away}", f"打开{RESUME}"]
    assert desktop.pauses - before < 20  # 标题一变就接着做，不等满
    # 登录过期，停在登录页：标题对不上，一个键都不按
    desktop.apps["claude"][81] = "Claude"
    shows("Claude")
    with pytest.raises(ValueError, match="没能切到后端登记的对话"):
        send()
    assert not any("ctrl" in action for action in desktop.actions)
    # 登记时停在首页或者别的对话
    for title, name in (("Claude", ""), ("Claude", "写工具"), ("别的对话 — Claude", "写工具")):
        desktop.apps["claude"][81] = title
        with pytest.raises(ValueError, match="请用户点回|请用户打开"):
            claude(chat_name=name)
    # 插件里的对话不能登记到桌面版：桌面版会另外导入一份，变成两个对话
    desktop.apps["claude"][81] = address.title
    with pytest.raises(ValueError, match="没认出是哪个对话"):
        claude(caller=CALLERS["claude"], method="desktop")
    # 命令行、插件和桌面版的程序都叫 claude.exe，要看装在哪
    assert hosts.launcher([PLUGIN, r"C:\VS Code\Code.exe"]) == "vscode" and hosts.launcher([BUNDLED]) == ""
    assert hosts.launcher([r"C:\Users\me\AppData\Local\AnthropicClaude\app-1.2.3\claude.exe"]) == "claude"


def test_claude_on_the_desktop_relays_calls_without_the_conversation(repo: Path, desktop: FakeDesktop, home: Path) -> None:  # noqa: F811
    """装在桌面版设置里的 aichat 由所有对话共用：客户端名变了，对话编号也没带，按对话名到正在运行的对话里查。"""
    desktop.apps, desktop.launchers = {"claude": {81: "写工具 — Claude"}}, [STORE, "explorer.exe"]
    claude = partial(register, repo, "后端", "claude", caller=Caller("local-agent-mode-我的aichat", {}, {}), desktop=desktop)
    sessions = home / ".claude/sessions"
    sessions.mkdir(parents=True)

    def running(pid: int, **change: str) -> None:
        saved = {"sessionId": ME, "name": "写工具", "entrypoint": "claude-desktop", "status": "busy"} | change
        (sessions / f"{pid}.json").write_text(json.dumps(saved), encoding="utf-8")

    def refused(match: str, chat_name: str = "") -> None:
        with pytest.raises(ValueError, match=match) as caught:
            claude(chat_name=chat_name)
        assert "VS Code" not in str(caught.value) and load_addresses(repo) == {}

    # 云端的普通对话：查不到名字，或者本机没有这个对话
    refused("ListAgents")
    refused("没找到「写工具」", chat_name="写工具")
    # 插件里的、没在忙的、别的名字的，都不是正在调用的这个
    running(1, entrypoint="claude-vscode")
    running(2, status="idle")
    running(3, name="写工具 2")
    (sessions / "4.json").write_text("{写了一半", encoding="utf-8")
    (sessions / "5.json").write_text("[]", encoding="utf-8")
    refused("没找到「写工具」", chat_name="写工具")
    running(6, name="写工具 ")  # 软件记的名字可能多个空格
    address = claude(chat_name=" 写工具 ")
    assert (address.method, address.hwnd, address.conversation) == ("desktop", 81, ME)
    # 同一个对话记了两份没关系，两个对话同名就分不清
    running(7)
    assert claude(chat_name="写工具").conversation == ME
    (repo / ".collab/addresses.json").unlink()
    running(8, sessionId="another-chat")
    refused("2 个.*改个名", chat_name="写工具")
    (sessions / "8.json").unlink()
    # 窗口里显示的是别的对话、对话没存在本机：不登记
    desktop.apps["claude"][81] = "别的对话 — Claude"
    refused("请用户点回", chat_name="写工具")
    desktop.apps["claude"][81] = "写工具 — Claude"
    (home / SAVED["claude"]).unlink()
    refused("没认出是哪个对话", chat_name="写工具")


def test_a_chat_in_the_cloud_registers_with_its_own_address(repo: Path, desktop: FakeDesktop, home: Path, post: str) -> None:  # noqa: F811
    """Claude 的普通对话在云端，本机查不到，由它自己查好网址填进来；以后用网页那种链接切回去。"""
    desktop.apps, desktop.launchers = {"claude": {81: "聊方案 — Claude"}}, [STORE, "explorer.exe"]
    url = f"https://claude.ai/chat/{ME}"
    chat = partial(
        register, repo, "后端", "claude", caller=Caller("local-agent-mode-aichat", {}, {}), auto_send=True, desktop=desktop
    )
    # 网址不对、没给标题、窗口里显示的是别的对话：都不登记，并说清楚怎么办
    for given, match in (
        ({}, "(?s)ListAgents.*read_conversation"),
        ({"chat_name": "聊方案"}, "read_conversation"),
        ({"chat_url": url}, "chat_name"),
        ({"chat_url": url, "chat_name": "别的对话"}, "请用户点回"),
        *(({"chat_url": wrong, "chat_name": "聊方案"}, "网址不对.*https://claude.ai/chat/") for wrong in (
            ME, f"https://claude.ai/project/{ME}", f"https://claude.ai.evil.com/chat/{ME}", f"{url}/../../x", "https://claude.ai/chat/",
            f"https://claude.ai/chat/{ME}&prompt=x", f"https://claudeXai/chat/{ME}",
        )),
    ):
        with pytest.raises(ValueError, match=match):
            chat(**given)  # type: ignore[arg-type]
        assert load_addresses(repo) == {}, given
    # 别的位置、别的软件用不上网址
    with pytest.raises(ValueError, match="chat_url 不用填"):
        chat(chat_url=url, chat_name="聊方案", method="tab", window="server.py")
    with pytest.raises(ValueError, match="chat_url 不用填"):
        register(repo, "前端", "codex", chat_url=url, method="sidebar", window="server.py", desktop=desktop)
    address = chat(chat_url=f" {url}?from=share#top ", chat_name="聊方案")
    assert (address.method, address.conversation, address.chat_url) == ("desktop", ME, url)
    # 不用看本机有没有存这个对话；切回去用的是网页那种链接
    (home / SAVED["claude"]).unlink()
    desktop.apps["claude"][81] = "Claude"
    desktop.on_link = lambda: desktop.apps["claude"].update({81: address.title})
    desktop.actions.clear()
    assert "已发送" in notify(repo, "前端", "后端", post, "看下", trigger="user", desktop=desktop)
    assert desktop.actions[:3] == ["等空闲5", "切到81", f"打开claude://claude.ai/chat/{ME}"]
    # 它没有会话消息可用：别的 Claude 不能那样发给它，它也不能那样发给别的 Claude
    register(repo, "第三方", "claude", method="cli", chat_name="审查", desktop=desktop)
    found = load_addresses(repo)
    assert not native.available(found["reviewer"], found["backend"]) and not native.available(found["backend"], found["reviewer"])
    # 同一个对话不能再登记给别人；改在代码页里登记，网址就不留了
    with pytest.raises(ValueError, match="已经登记给后端"):
        register(
            repo, "前端", "claude", chat_url=url, chat_name="聊方案", caller=Caller("local-agent-mode-aichat", {}, {}), desktop=desktop
        )
    (home / SAVED["claude"]).touch()
    assert chat(caller=IN_CLAUDE).chat_url == ""


def test_antigravity_on_the_desktop_only_checks_the_title(repo: Path, desktop: FakeDesktop, post: str) -> None:  # noqa: F811
    """它没有能切到旧对话的链接，标题又只有截短的对话名：换了对话就停下，窗口都不切。"""
    title = "AIChat Tool Test Conversa..."
    desktop.apps, desktop.launchers = {"antigravity": {91: "Antigravity"}}, ["language_server.exe", "Antigravity.exe"]
    mine = partial(register, repo, "第三方", "antigravity", caller=CALLERS["antigravity"], auto_send=True, desktop=desktop)
    with pytest.raises(ValueError, match="请用户打开"):  # 停在首页
        mine()
    desktop.apps["antigravity"][91] = title
    assert (mine().method, load_addresses(repo)["reviewer"].conversation) == ("desktop", "")
    send = lambda: notify(repo, "后端", "第三方", post, "看下", trigger="user", desktop=desktop)  # noqa: E731
    desktop.actions.clear()
    assert "已发送" in send() and desktop.actions[:3] == ["等空闲5", "切到91", "ctrl+l"]
    assert desktop.raw_keys[0] == "primary+l"  # Mac 上要按 Command
    for windows in ({91: "别的对话"}, {92: "别的对话"}, {}):
        desktop.apps["antigravity"] = dict(windows)
        desktop.actions.clear()
        with pytest.raises(ValueError, match="请用户切回「AIChat Tool Test Conversa...」"):
            send()
        assert desktop.actions == []
    # 重启后编号变了，对话还开着
    desktop.apps["antigravity"] = {93: title}
    assert "已发送" in send() and load_addresses(repo)["reviewer"].hwnd == 93
    # 切过去的时候才换掉的
    switch = desktop.activate

    def changed(hwnd: int) -> None:
        switch(hwnd)
        desktop.apps["antigravity"][hwnd] = "乙对话"

    desktop.activate = changed  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="切到了「乙对话」"):
        send()
    assert desktop.box == ""


def test_places_in_other_apps_do_not_mix(repo: Path, desktop: FakeDesktop) -> None:  # noqa: F811
    """桌面版的标题也能核对时，不能把它当成 VS Code 里的标签页。"""
    desktop.open = {11: f"a.py - {repo.name} - Visual Studio Code"}
    assert register(repo, "第三方", "antigravity", method="window", desktop=desktop).method == "window"


def test_windows_of_a_desktop_app_do_not_name_the_project() -> None:
    assert hosts.shows("chatgpt", "ChatGPT", "随便什么项目") and not hosts.shows("vscode", "ChatGPT", "随便什么项目")
    assert hosts.launcher(["CODEX.EXE", "chatgpt.exe"]) == "chatgpt" and hosts.launcher(["ChatGPT Classic.exe"]) == ""


@pytest.mark.skipif(sys.platform != "win32", reason="只有 Windows 这样查")
def test_finding_who_started_us(monkeypatch: pytest.MonkeyPatch) -> None:
    assert sys.platform == "win32"
    from aichat_mcp.windows import desktop as win32

    me = os.getpid()
    assert win32._processes()[me][1].lower().startswith("python") and Path(win32._path(me)).is_file()
    assert win32.Win32Desktop().launched_by()
    family = {me: (2, "python.exe"), 2: (3, "codex.exe"), 3: (4, "ChatGPT.exe"), 4: (2, "explorer.exe")}
    started = {me: 30, 2: 20, 3: 10, 4: 5}
    monkeypatch.setattr(win32, "_processes", lambda: family)
    monkeypatch.setattr(win32, "_started", lambda pid: started[pid])
    monkeypatch.setattr(win32, "_path", lambda pid: "")  # 看不到路径时用程序名
    assert win32.Win32Desktop().launched_by() == ["codex.exe", "ChatGPT.exe", "explorer.exe"]  # 绕成圈也会停
    monkeypatch.setattr(win32, "_path", lambda pid: STORE if pid == 3 else "")
    assert win32.Win32Desktop().launched_by() == ["codex.exe", STORE, "explorer.exe"]  # 看得到路径就用路径
    monkeypatch.setattr(win32, "_path", lambda pid: "")
    started[3] = 25  # 真正的上一级已经退出，编号给了后来的程序
    assert win32.Win32Desktop().launched_by() == ["codex.exe"]
    del family[3]
    assert win32.Win32Desktop().launched_by() == ["codex.exe"]
    family[3] = (4, "ChatGPT.exe")
    started.update({2: None, 3: 35})  # type: ignore[dict-item]  # 看不到启动时间的照样算，再上一级接着和前面的比
    assert win32.Win32Desktop().launched_by() == ["codex.exe"]
    started.update(dict.fromkeys(started, None))  # type: ignore[arg-type]
    assert win32.Win32Desktop().launched_by() == ["codex.exe", "ChatGPT.exe", "explorer.exe"]
