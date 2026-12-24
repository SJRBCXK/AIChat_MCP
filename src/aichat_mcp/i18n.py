"""语言包：工具说的话、写进文档的词、``init`` 用的模板，都按语言放在 ``languages/<语言>/`` 里。

- ``messages.json``：工具的回话、报错和工具说明，用 ``tr`` 取。
- ``words.json``：写进帖子和计划、以及从里面认的词。每个词是一个列表，写的时候用第一个（``word``），
  读的时候所有语言的所有写法都认（``pattern``、``every``）。想换说法，把新词加到最前面，旧文档照样认得。
- ``template/``：各种工作流共用的文档模板。某种工作流专有的模板在 ``workflows/<工作流>/<语言>/``。

加一种语言就是加一个文件夹，不用改代码；最少只要 ``words.json``，别的没有时用英文。一个服务会同时管几个项目，所以当前语言只在一次调用里有效
（``speaking``），不存成全局变量。
"""

import json
import locale
import os
import re
import sys
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).parent / "languages"
FALLBACK = "en"  # 语言包缺了某个词，或电脑的语言没有对应的语言包时用它
_current: ContextVar[str | None] = ContextVar("language", default=None)


@cache
def languages() -> tuple[str, ...]:
    return tuple(sorted(path.parent.name for path in FOLDER.glob("*/words.json")))


def find_language(name: str) -> str | None:
    """按名字找语言包：``zh_CN.UTF-8`` 这样的写法也认；没有完全一样的，就找同一种语言，如 ``en-GB`` 用 ``en``。"""
    wanted = name.partition(".")[0].replace("_", "-").lower()
    for same in (lambda pack: pack == wanted, lambda pack: pack.partition("-")[0] == wanted.partition("-")[0]):
        if found := next((pack for pack in languages() if same(pack.lower())), None):
            return found
    return None


@cache
def system_language() -> str:
    """这台电脑的语言。环境变量 ``AICHAT_LANG`` 可以指定。"""
    names = [os.environ.get(name, "") for name in ("AICHAT_LANG", "LC_ALL", "LC_MESSAGES", "LANG")]
    if sys.platform == "win32":
        import ctypes

        number = ctypes.WinDLL("kernel32").GetUserDefaultUILanguage()
        names.insert(1, locale.windows_locale.get(number, ""))  # 界面语言比终端里的 LANG 准
    return next((found for name in names if name and (found := find_language(name))), FALLBACK)


def current() -> str:
    return _current.get() or system_language()


@contextmanager
def speaking(language: str) -> Generator[None]:
    token = _current.set(language)
    try:
        yield
    finally:
        _current.reset(token)


@cache
def _pack(language: str, name: str) -> dict:
    path = FOLDER / language / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}  # 新语言可以先只翻译 words.json


def tr(key: str, /, **values: object) -> str:
    """工具说的一句话。"""
    text = _pack(current(), "messages.json").get(key) or _pack(FALLBACK, "messages.json")[key]
    return text.format(**values)


def join(items: Iterable[object]) -> str:
    return tr("list.separator").join(map(str, items))


def word(key: str, /, **values: object) -> str:
    """写进文档的词。"""
    options = _pack(current(), "words.json").get(key) or _pack(FALLBACK, "words.json")[key]
    return options[0].format(**values)


def every(key: str, /, **values: object) -> list[str]:
    """各种语言、新旧写法全算上。"""
    return [option.format(**values) for name in languages() for option in _pack(name, "words.json").get(key, [])]


@cache
def pattern(key: str, /) -> str:
    """认这个词用的正则片段。长的排前面，免得短的先对上。"""
    return "(?:" + "|".join(re.escape(option) for option in sorted(set(every(key)), key=len, reverse=True)) + ")"


@cache
def label(key: str, /) -> re.Pattern[str]:
    """认行首的加粗标签，如 ``**下一步**``、``**Next step:**``。"""
    return re.compile(rf"\*\*\s*{pattern(key)}\s*[:：]?\s*\*\*\s*[:：]?\s*", re.IGNORECASE)
