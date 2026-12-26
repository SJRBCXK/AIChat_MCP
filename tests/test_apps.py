"""各家软件的设置：都在 agents/ 里，代码不写死；同一款软件之间可以直接发会话消息。"""

import ast
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from aichat_mcp import apps, cli, i18n, rounds, server
from aichat_mcp.addresses import load_addresses, register
from aichat_mcp.delivery import notify
from aichat_mcp.records import new_post

KEYS = {"methods", "reply_mark", "sidebar", "native", "cli"}
CLI_KEYS = {
    "program", "places", "hidden_env", "files", "without_review", "choose_session_id", "first", "again", "input", "output",
}


@pytest.fixture
def post(repo: Path) -> str:
    made = new_post(repo, "后端", "导出", "交付", topic="export", anchor="export")
    path = repo / made.where.split("#")[0]
    path.write_text(path.read_text(encoding="utf-8").replace(made.placeholder, "**下一步**\n\n- 后端、前端、第三方：看"), encoding="utf-8")
    return "export"


def use_folder(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    monkeypatch.setattr(apps, "FOLDER", folder)
    apps.names.cache_clear()
    apps._pack.cache_clear()


@pytest.fixture(autouse=True)
def fresh_settings():
    yield
    apps.names.cache_clear()
    apps._pack.cache_clear()


def test_settings_are_complete() -> None:
    assert set(apps.names()) == {"antigravity", "claude", "codex"}
    for app in apps.names():
        settings = apps._pack(app)
        assert set(settings) <= KEYS and set(settings["cli"]) <= CLI_KEYS, app  # 键写错了不能悄悄不起作用
        assert set(settings["methods"]) <= {"window", "sidebar", "cli"}
        assert ("sidebar" in settings["methods"]) == ("sidebar" in settings), app
        for texts in settings.get("native", {}).values():
            assert set(texts) == set(i18n.languages()), app
        assert "native" not in settings or "「甲」" in apps.wording(app, "native.send", chat="「甲」")
    with i18n.speaking("en"):
        assert server._describe_register().isascii()  # 英文说明里不能混进中文标点


def test_code_knows_no_particular_agent() -> None:
    """哪家软件叫什么、用什么工具，只能写在 agents/ 里；说明文字和注释不管。"""
    special = re.compile(r"claude|codex|antigravity|\bagy\b|gemini|SendMessage|ListAgents", re.IGNORECASE)
    for path in apps.FOLDER.parent.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                assert not special.search(node.value.replace("CLAUDE.md", "")), f"{path.name}:{node.lineno}"
    for language in i18n.languages():
        for key, text in i18n._pack(language, "messages.json").items():
            assert not re.search("SendMessage|ListAgents", text), (language, key)


def test_a_new_agent_needs_no_code(repo: Path, post: str, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path_factory.mktemp("agents")
    program = folder / "new.py"
    program.write_text(
        "import json, sys\ntext = sys.stdin.buffer.read().decode('utf-8')\n"
        "print(json.dumps({'done': {'id': 'S-1', 'text': ' '.join(sys.argv[1:]) + '|' + text[-15:]}}))", encoding="utf-8",
    )
    (folder / "newbie.json").write_text(json.dumps({"methods": ["cli"], "cli": {
        "program": "newbie", "first": [str(program), "--new"], "again": [str(program), "--go-on", "{{session}}"], "input": "{{text}}",
        "output": [{"when": {"done.id": "*"}, "session": "done.id", "said": ["done.text"]}],
    }}), encoding="utf-8")
    use_folder(monkeypatch, folder)
    monkeypatch.setenv("AICHAT_NEWBIE", sys.executable)
    monkeypatch.setattr(cli, "_launch", cli.run)
    assert "newbie cli" in server._describe_register()
    register(repo, "前端", "newbie")
    for expected in ("--new|", "--go-on S-1|"):
        notify(repo, "后端", "前端", post, "看下", trigger="user")
        *_, (_, job) = cli._jobs(repo)
        assert (job.state, job.note.startswith(expected)) == (cli.DONE, True), job.note


def test_same_app_can_chat_directly(repo: Path, post: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "_launch", lambda path: None)
    monkeypatch.setattr(cli, "find", lambda app: app)
    register(repo, "后端", "claude", method="cli", chat_name="写工具 a1")
    assert "测试 b2" in server.register(str(repo), "第三方", "claude", method="cli", chat_name=" 测试 b2 ")
    register(repo, "前端", "codex", method="cli")
    jobs = lambda: len(list(cli._jobs(repo)))  # noqa: E731

    told = notify(repo, "后端", "第三方", post, "看下", trigger="user")
    how, text, _ = f"{told}\n".split("\n-----\n")
    code = list(rounds._load(repo)["notices"])[-1]
    assert "还没有发" in how and "测试 b2" in how and jobs() == 0
    assert text.startswith(rounds.mark(code)) and text.endswith(rounds.mark(code)) and "后台命令行" not in text
    # 对方照样能凭编号接着通知，次数也照样算
    assert "写工具 a1" in notify(repo, "第三方", "后端", post, "好了", trigger=code)
    assert rounds._load(repo)["count"] == 2

    # 换一款软件、后台会话、对方没有登记会话名，都走原来的送法
    notify(repo, "前端", "后端", post, "看下", trigger="user")
    assert jobs() == 1
    with monkeypatch.context() as patch:
        patch.setenv(rounds.BACKGROUND, "1")
        notify(repo, "第三方", "后端", post, "看下", trigger=code)
    assert jobs() == 2
    register(repo, "第三方", "claude", method="cli")
    notify(repo, "后端", "第三方", post, "看下", trigger="user")
    assert jobs() == 3
    with pytest.raises(ValueError, match="chat_name"):
        register(repo, "前端", "codex", method="cli", chat_name="x")

    # 软件去掉了这个功能：从设置里删掉 native，就回到原来的送法
    register(repo, "第三方", "claude", method="cli", chat_name="测试 b2")
    folder = repo.parent / "agents"
    shutil.copytree(apps.FOLDER, folder)
    settings = json.loads((folder / "claude.json").read_text(encoding="utf-8"))
    del settings["native"]
    (folder / "claude.json").write_text(json.dumps(settings), encoding="utf-8")
    use_folder(monkeypatch, folder)
    notify(repo, "后端", "第三方", post, "看下", trigger="user")
    assert jobs() == 4 and load_addresses(repo)["reviewer"].chat_name == "测试 b2"
