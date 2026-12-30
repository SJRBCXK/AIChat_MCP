"""各家自己的桌面软件：认出是从哪个软件里建联，把通知送进它的窗口。全程用假桌面。"""

import json
import os
import sys
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from aichat_mcp import adapter, chatbox, hosts, native, rounds
from aichat_mcp.addresses import _save, load_addresses, register
from aichat_mcp.conversations import Caller
from aichat_mcp.delivery import notify
from aichat_mcp.system import ClipboardLoan, UserInput, Window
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


class SearchDesktop(FakeDesktop):
    """带搜索框的桌面软件：只有一行，粘贴会去掉换行；回车打开搜到的对话。"""

    def __init__(self, project: str) -> None:
        super().__init__(project)
        self.query: str | None = None  # 搜索框里的字，没打开是 None
        self.chats = ["AIChat Tool Test Conversa...", "别的对话"]  # 从上往下，搜到的第一个会被打开
        self.search_works = True

    def keys(self, *names: str) -> None:
        if names == ("primary", "k") and self.search_works:
            self.query = ""
        elif self.query is None:
            return super().keys(*names)
        elif names == ("primary", "v"):
            self.query += self.clipboard.replace("\n", "")
        elif names == ("primary", "c") and self.query:
            self.clipboard, self.version = self.query, self.version + 1
        elif names == ("escape",):
            self.query = None
        elif names == ("enter",):
            if found := next((chat for chat in self.chats if self.query in chat), None):
                self.apps["antigravity"][self.front], self.query = found, None
        self.actions.append("搜索:" + "+".join(names))


@pytest.mark.parametrize("stage", ["命令", "搜索", "正文", "远程回写"])
def test_clipboard_is_checked_at_the_paste_key(repo: Path, post: str, stage: str) -> None:  # noqa: F811
    """最后一次查前台时换板。三种粘贴都不能带出别的程序的文字，同文回写则不应重试。"""
    changed = False
    pasted: list[str] = []

    class Swap(SearchDesktop):
        def foreground(self) -> int:
            nonlocal changed
            target = {"命令": ">", "搜索": "Target\n"}.get(stage, "[aichat:")
            if not changed and self.clipboard.startswith(target):
                changed = True
                self.version += 1
                if stage != "远程回写":
                    self.clipboard = "外部内容"
            return super().foreground()

        def keys(self, *names: str) -> None:
            if names == ("primary", "v"):
                pasted.append(self.clipboard)
            super().keys(*names)

    desktop = Swap(repo.name)
    if stage == "搜索":
        desktop.apps = {"antigravity": {91: "Target"}}
        register(repo, "第三方", "antigravity", method="desktop", auto_send=True, desktop=desktop)
        desktop.apps["antigravity"][91], desktop.chats = "Other", ["Target"]
    else:
        register(repo, "第三方", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    result = notify(repo, "后端", "第三方", post, "核对剪贴板", trigger="user", desktop=desktop)
    assert changed and "外部内容" not in pasted and "已发送" in result
    assert len(desktop.sent) == 1 and "核对剪贴板" in desktop.sent[0]
    assert desktop.actions.count("等空闲5") == (1 if stage == "远程回写" else 2)
    assert desktop.clipboard == ("用户复制的" if stage == "远程回写" else "外部内容")


@pytest.mark.parametrize("stage", ["命令", "搜索", "正文"])
def test_same_window_cannot_change_conversation_during_clipboard_check(repo: Path, post: str, stage: str) -> None:  # noqa: F811
    """读板时句柄不变、对话变了。命令、搜索词和通知都不能贴进新对话。"""
    switched = False
    target = {"命令": ">", "搜索": "Target\n", "正文": "[aichat:"}[stage]

    class Switch(SearchDesktop):
        def write_clipboard(self, text: str, version: int | None = None) -> int:
            written = super().write_clipboard(text, version)
            if text.startswith(target):
                self.version += 1
            return written

        def read_clipboard(self) -> tuple[str | None, bool]:
            nonlocal switched
            if self.clipboard.startswith(target) and not switched:
                switched = True
                if stage == "搜索":
                    self.apps["antigravity"][91] = "新对话"
                else:
                    self.open[11] = self.open[11].replace("写工具", "新对话")
                self.in_palette, self.query, self.box = False, None, "草稿"
            return super().read_clipboard()

    desktop = Switch(repo.name)
    if stage == "搜索":
        desktop.apps = {"antigravity": {91: "Target"}}
        register(repo, "第三方", "antigravity", method="desktop", auto_send=True, desktop=desktop)
        desktop.apps["antigravity"][91] = "Other"
    else:
        register(repo, "第三方", "claude", method="window", window="写工具", auto_send=True, desktop=desktop)
    with pytest.raises(ValueError, match="登记|切到"):
        notify(repo, "后端", "第三方", post, "核对目标", trigger="user", desktop=desktop)
    assert switched and desktop.box == "草稿" and not desktop.sent
    assert desktop.clipboard == "用户复制的"


def test_search_and_message_use_the_same_input_reader(repo: Path, post: str) -> None:  # noqa: F811
    """能直接读控件时，搜索框、草稿检查和正文核验都不再全选复制，也不另借一次剪贴板。"""
    reads: list[tuple[ClipboardLoan, bool, str]] = []

    class Direct(SearchDesktop):
        def read_input(self, user: UserInput, clipboard: ClipboardLoan, window: Window) -> str:
            user.check()
            assert window.hwnd == self.foreground() == 91
            text = self.query if self.query is not None else self.box
            reads.append((clipboard, self.query is not None, text))
            return text

    desktop = Direct(repo.name)
    desktop.apps = {"antigravity": {91: "Target"}}
    register(repo, "第三方", "antigravity", method="desktop", auto_send=True, desktop=desktop)
    desktop.apps["antigravity"][91], desktop.chats = "Other", ["Target"]
    assert "已发送" in notify(repo, "后端", "第三方", post, "核对读回", trigger="user", desktop=desktop)
    assert len(desktop.sent) == 1 and desktop.clipboard == "用户复制的"
    assert [(query, text) for _, query, text in reads] == [
        (True, ""), (True, "Target"), (True, "Target"), (False, ""), (False, desktop.sent[0]),
    ]
    assert all(loan is reads[0][0] for loan, _, _ in reads)
    assert not {"primary+a", "primary+c"}.intersection(desktop.raw_keys)
    assert "搜索:primary+a" not in desktop.actions and "搜索:primary+c" not in desktop.actions


def test_antigravity_on_the_desktop_is_found_by_name(  # noqa: F811
    repo: Path, post: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """它没有能切到旧对话的链接，标题又只有截短的对话名：已经显示着就不搜，否则用搜索框切过去，标题对上才粘贴。"""
    title, desktop = "AIChat Tool Test Conversa...", SearchDesktop(repo.name)
    desktop.apps, desktop.launchers = {"antigravity": {91: "Antigravity"}}, ["language_server.exe", "Antigravity.exe"]
    mine = partial(register, repo, "第三方", "antigravity", caller=CALLERS["antigravity"], auto_send=True, desktop=desktop)
    with pytest.raises(ValueError, match="请用户打开"):  # 停在首页，不知道要登记哪个对话
        mine()
    desktop.apps["antigravity"][91] = title
    assert (mine().method, load_addresses(repo)["reviewer"].conversation) == ("desktop", "")
    for platform, told in (("darwin", "Mac 暂不能投递到这里"), ("win32", "重名")):  # 测试在三种系统上都跑，不能看本机是哪种
        monkeypatch.setattr(adapter, "sys", SimpleNamespace(platform=platform))
        assert told in chatbox.registered(load_addresses(repo)["reviewer"])
    send = lambda: notify(repo, "后端", "第三方", post, "看下", trigger="user", desktop=desktop)  # noqa: E731
    desktop.actions.clear()
    assert "已发送" in send() and desktop.actions[:3] == ["等空闲5", "切到91", "ctrl+l"]
    assert desktop.raw_keys[0] == "primary+l"  # Mac 上要按 Command

    def comes_out() -> None:
        desktop.apps["antigravity"] = {94: "Antigravity"}
        desktop.front = desktop.target = 94

    # 停在别的对话、停在首页、重启后换了编号、收在托盘里：都能自己切过去
    desktop.on_link = comes_out
    for windows, front in (({91: "别的对话"}, 91), ({91: "Antigravity"}, 91), ({92: "别的对话"}, 92), ({}, 94)):
        desktop.apps["antigravity"], desktop.clipboard = dict(windows), "用户复制的"
        desktop.actions.clear()
        sent = len(desktop.sent)
        assert "已发送" in send() and len(desktop.sent) == sent + 1 and desktop.apps["antigravity"][front] == title, windows
        assert ("打开antigravity://open" in desktop.actions) == (not windows) and "搜索:primary+k" in desktop.actions
        assert desktop.clipboard == "用户复制的" and desktop.query is None
    # 重启后编号变了，对话还开着：不用搜
    desktop.apps["antigravity"] = {93: title}
    desktop.actions.clear()
    assert "已发送" in send() and load_addresses(repo)["reviewer"].hwnd == 93 and not any("搜索" in a for a in desktop.actions)

    # 搜不到、搜到了别的：停下，不粘贴通知
    sent = len(desktop.sent)
    for chats in ([], ["AIChat Tool Test Conversa 另一个"]):
        desktop.chats, desktop.apps["antigravity"], desktop.query = chats, {93: "别的对话"}, None
        with pytest.raises(ValueError, match="搜索后未切到第三方登记的对话「AIChat Tool Test Conversa...」，未粘贴通知"):
            send()
        assert desktop.box == "" and len(desktop.sent) == sent and desktop.clipboard == "用户复制的"
        # 没搜到的要把搜索框关掉：一直开着的话，下次再按也拿不回光标；已经打开了别的对话就不按，免得打断它
        assert desktop.query is None and ("搜索:escape" in desktop.actions) == (not chats) and "escape" not in desktop.actions
        desktop.actions.clear()
    # 搜索框没打开，名字贴进了当前对话的输入框：清掉，绝不回车；框里有草稿的，一个字不动
    desktop.search_works, desktop.query = False, None
    for draft in ("", "写了一半"):
        desktop.apps["antigravity"], desktop.box = {93: "别的对话"}, draft
        desktop.actions.clear()
        with pytest.raises(ValueError, match="未能确认.*未粘贴通知"):
            send()
        assert desktop.box == draft and len(desktop.sent) == sent and "enter" not in desktop.actions, draft
        assert desktop.clipboard == "用户复制的"

    # 粘贴前用户换掉了对话
    desktop.search_works, desktop.box, desktop.apps["antigravity"] = True, "", {93: title}
    switch = desktop.activate

    def changed(hwnd: int) -> None:
        switch(hwnd)
        desktop.chats, desktop.apps["antigravity"][hwnd] = ["乙对话"], "乙对话"

    desktop.activate = changed  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="搜索后未切到"):
        send()
    assert desktop.box == ""


def test_searching_never_leaks_or_sends_the_wrong_text(repo: Path, post: str) -> None:  # noqa: F811
    """搜索框没拿到光标、聊天框又读得慢：贴进去的只能是对话名，清得掉就清掉；绝不回车，也不丢用户新复制的。"""
    title, desktop = "AIChat Tool Test Conversa...", SearchDesktop(repo.name)
    desktop.apps, desktop.launchers = {"antigravity": {91: title}}, ["Antigravity.exe"]
    register(repo, "第三方", "antigravity", caller=CALLERS["antigravity"], auto_send=True, desktop=desktop)
    send = lambda: notify(repo, "后端", "第三方", post, "看下", trigger="user", desktop=desktop)  # noqa: E731

    def fails(message: str, **state: object) -> None:
        desktop.apps["antigravity"], desktop.box, desktop.clipboard, desktop.query = {91: "别的对话"}, "", "用户复制的", None
        desktop.late = desktop.pending = desktop.copy_at = desktop.pauses = 0
        vars(desktop).update(state)
        desktop.actions.clear()
        with pytest.raises(ValueError, match=message):
            send()
        desktop.pause(10)  # 晚到的粘贴这时才读剪贴板
        assert desktop.sent == [] and "enter" not in desktop.actions, state

    for late in (0, 1.5, 2.0, 3.0, 7):
        fails("未粘贴通知", search_works=False, late=late)
        assert "用户复制的" not in desktop.box and desktop.clipboard == "用户复制的", (late, desktop.box)
        assert desktop.box == "" or late == 7, late  # 太慢的清不掉，提示里请用户看一眼
    # 清理前后别的程序复制了新内容：留着新的
    kept = 0
    for copy_at in range(3, 18):
        fails("未粘贴通知|打断", search_works=False, copy_at=copy_at, before_copy="")
        if desktop.before_copy and not desktop.before_copy.endswith("c"):  # 我们自己刚按过复制的那一瞬间，分不出是谁复制的
            assert desktop.clipboard == "用户中途复制的", (copy_at, desktop.before_copy)
            kept += 1
    assert kept >= 4  # 开框前、贴名字后、核对前、清理后
    # 贴了名字以后，任何时候失焦、用户动了键鼠：不再按键，不重贴，等它读完剪贴板才还
    for late, steal, interrupt in [(2.0, n, 0) for n in range(3, 22)] + [(late, 0, n) for late in (2.0, 5.0) for n in range(1, 22)]:
        desktop.front, desktop.interrupt_at = 13, {desktop.checks + interrupt} if interrupt else set()
        fails("未粘贴通知|焦点", search_works=False, late=late, steal_at=steal)
        state = late, steal, interrupt
        assert late == 5 or "用户复制的" not in desktop.box, (state, desktop.box)  # 比等的还慢就没办法了
        assert desktop.clipboard == "用户复制的" and sum(a.startswith("ctrl+v「AIChat Tool") for a in desktop.actions) <= 1, state
    desktop.interrupt_at, desktop.search_works = set(), True

    def once(chats: list[str]) -> None:
        """搜索框能打开的时候走一遍，成不成都行。"""
        desktop.apps["antigravity"], desktop.box, desktop.query, desktop.chats = {91: "别的对话"}, "", None, chats
        desktop.late = desktop.pending = desktop.pauses = desktop.steal_at = 0
        desktop.actions.clear()
        desktop.sent.clear()
        try:
            send()
        except ValueError:
            pass

    # 搜索框打开了，搜索途中被打断：也只贴一次名字
    for chats in ([title], []):
        for n in range(1, 40):
            desktop.interrupt_at = {desktop.checks + n}
            once(chats)
            assert desktop.actions.count("搜索:primary+v") <= 1 and len(desktop.sent) <= 1, (chats, n)
    desktop.interrupt_at = set()
    # 软件自己换了对话，窗口还是那个：不管在哪一刻，都不能动新对话里的草稿，也不能按回车、Esc
    pause, switched = desktop.pause, "自己切走的"

    def switches() -> None:
        desktop.apps["antigravity"][91], desktop.query, desktop.box = switched, None, "DRAFT"

    def at_pause(n: int) -> None:
        def paused(seconds: float) -> None:
            pause(seconds)
            if desktop.pauses == n:
                switches()

        desktop.pause = paused  # type: ignore[method-assign]

    def at_write(n: int) -> None:  # 等别的程序让出剪贴板的时候
        writes = iter(range(1, 99))
        desktop.on_write = lambda: switches() if next(writes) == n else None

    for chats in ([title], []):
        for when, moments in ((at_pause, range(2, 45)), (at_write, range(1, 4))):
            for n in moments:
                when(n)
                once(chats)
                state = chats, when.__name__, n
                assert not any("DRAFT" in text for text in desktop.sent) and "escape" not in desktop.actions, state
                assert desktop.apps["antigravity"][91] != switched or desktop.box == "DRAFT", (state, desktop.box)
            desktop.pause, desktop.on_write = pause, lambda: None  # type: ignore[method-assign]
    desktop.sent.clear()
    # 名字只有省略号，没东西可搜：一个键都不按
    _save(repo, replace(load_addresses(repo)["reviewer"], title="..."))
    fails("未粘贴通知", search_works=True)
    assert not any("ctrl" in a or "搜索" in a for a in desktop.actions)
    # 搜到了别的对话，那边的草稿正好是这个名字：不能按 Esc，免得打断它
    _save(repo, replace(load_addresses(repo)["reviewer"], title="Target"))
    desktop.chats = ["Target-other"]
    opened = desktop.keys

    def with_draft(*names: str) -> None:
        opened(*names)
        if names == ("enter",):
            desktop.box = "Target"

    desktop.keys = with_draft  # type: ignore[method-assign]
    fails("未粘贴通知", search_works=True)
    assert desktop.box == "Target" and not any("escape" in a for a in desktop.actions)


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
