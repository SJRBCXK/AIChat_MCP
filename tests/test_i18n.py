"""语言包：各语言的键和参数一致，和代码对得上；每种语言都能完整用一遍；读的时候各种语言都认。"""

import ast
import json
import re
import shutil
import string
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_scaffold import count_working_links

from aichat_mcp import i18n, progress, records, scaffold, server
from aichat_mcp.posts import read_posts

SOURCE = i18n.FOLDER.parent
BUILT_IN = ("en", "zh-CN")  # 这两种必须齐全；后加的语言可以缺，缺的用英文
READ_TOGETHER = [("post.topic", "post.content", "post.impact", "post.next"), ("index.open", "index.closed", "index.days"), records.COLUMNS, records.TYPES]


def pack(language: str, name: str) -> dict:
    return json.loads((i18n.FOLDER / language / name).read_text(encoding="utf-8"))


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def templates(language: str) -> dict[str, str]:
    """一种语言自己写了的模板，``{相对路径: 内容}``。"""
    folders = [i18n.FOLDER / language / "template", *(flow / language for flow in scaffold.WORKFLOWS.iterdir())]
    return {
        f"{folder.parent.name}:{path.relative_to(folder).as_posix()}".removeprefix(f"{language}:"): path.read_text(encoding="utf-8")
        for folder in folders for path in folder.rglob("*") if path.is_file()
    }


def role_names(language: str) -> list[str]:
    return [role["name"].get(language, role["name"]["en"]) for role in scaffold.default_roles().values()]


def nodes() -> Iterator[tuple[str, ast.AST]]:
    for path in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            yield f"{path.relative_to(SOURCE)}:{getattr(node, 'lineno', 0)}", node


def test_messages_match_the_code() -> None:
    """代码用到的句子内置语言都有，没有没人用的，参数也一致。"""
    used: dict[str, set[str]] = {}
    for where, node in nodes():
        if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "tr":
            key = node.args[0]
            assert isinstance(key, ast.Constant), f"{where} 的键要直接写出来，才查得到"
            assert used.setdefault(str(key.value), values := {str(k.arg) for k in node.keywords}) == values, where
    for language in i18n.languages():
        messages = i18n._pack(language, "messages.json")
        assert list(messages) == sorted(messages), language
        assert language not in BUILT_IN or set(messages) == set(used), language
        assert {key: fields(text) for key, text in messages.items()} == {key: used[key] for key in messages}, language


def test_words_match_the_code_and_each_other() -> None:
    texts = {str(node.value) for _, node in nodes() if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    first = pack(i18n.FALLBACK, "words.json")
    for language in i18n.languages():
        words = pack(language, "words.json")
        in_templates = {key for text in templates("en").values() for key in re.findall(r"\{\{word:(.+?)\}\}", text)}
        assert list(words) == sorted(words) and set(words) == set(first), language
        assert set(words) - texts - in_templates == set(), f"{language} 有没人用的词"
        for key, options in words.items():
            assert options and all(fields(option) == fields(first[key][0]) for option in options), (language, key)
        # 进度表靠开头的图标认状态，翻译时不能换
        marks = dict(zip(progress.STATUSES.values(), progress.STATUSES))
        assert all(option.startswith(mark) for name, mark in marks.items() for option in words[f"plan.{name}"]), language
    # 同一个位置上，一个词不能代表两个意思，否则换种语言就认错
    for keys in READ_TOGETHER:
        seen = Counter(option.casefold() for key in keys for option in {o.casefold() for o in i18n.every(key)})
        assert [option for option, count in seen.items() if count > 1] == []


def test_closing_posts_end_the_chain() -> None:
    """通知和工具说明都要写清哪些帖子读完不用再通知；说的类型名要和真的一样。"""
    for language in i18n.languages():
        with i18n.speaking(language):
            texts = [i18n.word("notice.closing"), i18n.word("notice.closing_cli", name="A"), i18n.tr("tool.notify"), i18n.tr("tool.instructions")]
            texts += [text for file, text in templates(language).items() if file.endswith("CLAUDE.md")]
            for text in texts:
                assert i18n.word("type.passed") in text and i18n.word("type.closing") in text, (language, text[:40])
            assert all(i18n.word(key) in texts[-1] for key in records.TYPES), language


def test_templates_have_the_same_shape() -> None:
    first = templates("en")
    for language in i18n.languages():
        own = templates(language)
        assert language not in BUILT_IN or set(own) == set(first), language
        for file, text in own.items():
            assert set(re.findall(r"\{\{.+?\}\}", text)) == set(re.findall(r"\{\{.+?\}\}", first[file])), (language, file)
    for role in scaffold.default_roles().values():
        assert set(BUILT_IN) <= set(role["name"])


def use_everything(repo: Path, language: str) -> None:
    """从建项目到读帖完整走一遍。"""
    path = str(repo)
    server.init(path, "Demo", language=language)
    backend, frontend, _ = role_names(language)
    assert count_working_links(repo) > 30
    with i18n.speaking(i18n.find_language(language) or ""):
        topic, next_step = map(i18n.word, ("post.topic", "post.next"))
        nothing_new = i18n.tr("check.none")
    first = server.new(path, "post", backend, "Export", "proposal", topic="export", anchor="export")
    log, plan = server.new(path, "log", backend, "Export"), server.new(path, "plan", backend, "Export")
    # 索引、主表和详情都找到了，不需要提醒手动登记
    assert all(len(text.splitlines()) == 2 for text in (first, log, plan)), (first, log, plan)
    assert nothing_new in server.check(path, frontend)  # 没写完的不给别人看
    (file,) = (repo / "docs/collab/threads").glob("*.md")
    with i18n.speaking(i18n.find_language(language) or ""):
        placeholder = i18n.word("post.pending", anchor="export")
    text = file.read_text(encoding="utf-8")
    assert text.count(placeholder) == 1 and f"**{topic}** `" in text
    file.write_text(text.replace(placeholder, f"**{next_step}** look at it"), encoding="utf-8")
    seen = server.check(path, frontend)
    assert "look at it" in seen and nothing_new not in seen
    server.new(path, "post", frontend, "Export", "回复", reply_to="export")
    posts = read_posts(repo)
    assert [post.author for post in posts] == [backend, frontend] and posts[0].topic == posts[1].topic != ""


def test_every_language_works_from_start_to_end(tmp_path: Path) -> None:
    assert set(i18n.languages()) >= {"zh-CN", "en"}
    for language in i18n.languages():
        (repo := tmp_path / language).mkdir()
        use_everything(repo, language)


def test_a_new_language_needs_no_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """最少只翻译 words.json 就能用，别的都用英文。"""
    folder = tmp_path / "languages"
    shutil.copytree(i18n.FOLDER, folder)
    (folder / "xx").mkdir()
    words = {key: [f"Ж{option}" for option in options] for key, options in pack("en", "words.json").items()}
    (folder / "xx/words.json").write_text(json.dumps(words), encoding="utf-8")
    cached = (i18n.languages, i18n.system_language, i18n._pack, i18n.pattern, i18n.label)
    with monkeypatch.context() as patch:
        patch.setattr(i18n, "FOLDER", folder)
        for function in cached:
            function.cache_clear()
        (repo := tmp_path / "project").mkdir()
        use_everything(repo, "xx")
        assert "Ж" in (repo / "docs/collab/threads.md").read_text(encoding="utf-8")
        assert "Before you start" in (repo / "AGENTS.md").read_text(encoding="utf-8")
    for function in cached:
        function.cache_clear()


def test_mixed_and_hand_written_posts_are_recognized(tmp_path: Path) -> None:
    server.init(str(tmp_path), "Demo", language="en")
    file = tmp_path / "docs/collab/threads/2026-12-24.md"
    bodies = [
        "**主题** `2026-12-24-a`，首帖。\n\n**下一步** go", "**Topic:** `2026-12-24-a`\n\n**Next steps:** go",
        "**topic**: `2026-12-24-a`\n\n**NEXT**: go", "**主题：**`2026-12-24-a`\n\n**下一步：** go",
    ]
    pending = ["（待写：p0）", "(TODO: p1)"]
    text = "# 2026-12-24\n"
    for number, body in enumerate([*bodies, *pending]):
        anchor = f"p{number - len(bodies)}" if body in pending else f"a{number}"
        text += f'\n<a id="{anchor}"></a>\n\n### 2026-12-24 09:00:0{number} · t · Backend · x\n\n{body}\n'
    file.write_text(text, encoding="utf-8")
    posts = read_posts(tmp_path)
    assert [post.topic for post in posts[:4]] == ["2026-12-24-a"] * 4
    assert all(post.next_step.endswith("go") for post in posts[:4])
    assert [post.pending for post in posts] == [False] * 4 + [True] * 2
    # 名字里带「详情」的别的节不能当成详情一节
    plan = tmp_path / "docs/backend/backend_plan.md"
    text = plan.read_text(encoding="utf-8").replace("## 2. How to work on an item", "## 2. Details of a step")
    plan.write_text(text.replace("## 3. Architecture", "## 3. Architecture details"), encoding="utf-8")
    server.new(str(tmp_path), "plan", "Backend", "New item")
    body = plan.read_text(encoding="utf-8")
    assert body.index("### B02 · New item") > body.index("## 4. Details")


def test_language_follows_the_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = {"zh_CN.UTF-8": "zh-CN", "zh-TW": "zh-CN", "en_GB": "en", "EN": "en", "xx": None, "": None, "C": None}
    assert {name: i18n.find_language(name) for name in names} == names
    repos = {language: tmp_path / language for language in ("zh-CN", "en")}
    for language, repo in repos.items():
        repo.mkdir()
        server.init(str(repo), "Demo", language=language)
    # 一个服务同时管两个项目，互不串
    expected = {"zh-CN": "没有新帖", "en": "No new posts"}
    roles = {"zh-CN": "后端", "en": "Backend"}
    with ThreadPoolExecutor(8) as pool:
        jobs = [(name, pool.submit(server.check, str(repos[name]), roles[name])) for name in list(repos) * 20]
        assert all(job.result() == expected[name] for name, job in jobs)
    server.check(str(repos["en"]), "Backend")
    assert i18n.current() == "zh-CN"  # 用完要还原成电脑的语言
    # 定过语言的项目，再 init 也不变
    (repos["en"] / "AGENTS.md").unlink()
    server.init(str(repos["en"]), "Demo", language="zh-CN")
    assert "Before you start" in (repos["en"] / "AGENTS.md").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="zh-CN"):
        server.init(str(tmp_path), "Demo", language="xx")

    path = repos["en"] / "docs/collab/roles.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert (data["version"], data["language"]) == (2, "en")
    # 最早的格式只有角色列表，当中文
    path.write_text(json.dumps(data["roles"]), encoding="utf-8")
    assert server.check(str(repos["en"]), "Backend") == "没有新帖"
    for change, message in (({"version": 3}, "升级"), ({"language": "xx"}, "语言包")):
        path.write_text(json.dumps(data | change), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            server.check(str(repos["en"]), "Backend")
    # 手改坏了要说清是哪个文件，不能只报一句代码错误
    for broken in ("null", "3", "{", '{"version": 1, "language": "en"}', '{"version": "1", "roles": []}'):
        path.write_text(broken, encoding="utf-8")
        with pytest.raises(ValueError, match="roles.json"):
            server.check(str(repos["en"]), "Backend")
