"""国际化与语言包管理模块：从 ``languages/<语言>/`` 加载工具文案、文档关键词与通用模板。

- ``messages.json``：工具说明、回话与报错文案，通过 ``tr`` 读取；
- ``words.json``：写入与解析 Markdown 文档使用的关键词表，写入取首项（``word``），解析合并全语言历史词条（``pattern`` / ``every``）；
- ``template/``：跨工作流通用模板底座（工作流专有模板位于 ``workflows/<工作流>/<语言>/``）。

新增语言仅需添加目录与 ``words.json``，缺失资源自动回退至英文；当前语言通过 ``ContextVar`` 绑定单次调用上下文，
确保同一服务进程并发服务多语言仓库时互不干扰。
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
    """按语言标识匹配已安装语言包（支持 ``zh_CN.UTF-8`` 等格式，优先精确匹配，其次按主语言前缀匹配）。"""
    wanted = name.partition(".")[0].replace("_", "-").lower()
    for same in (lambda pack: pack == wanted, lambda pack: pack.partition("-")[0] == wanted.partition("-")[0]):
        if found := next((pack for pack in languages() if same(pack.lower())), None):
            return found
    return None


@cache
def system_language() -> str:
    """检测运行环境默认语言（优先读取环境变量 ``AICHAT_LANG``，未匹配时回退英文）。"""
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
    """按当前语言获取工具文案并执行格式化，缺失时回退至默认英文包。"""
    text = _pack(current(), "messages.json").get(key) or _pack(FALLBACK, "messages.json")[key]
    return text.format(**values)


def join(items: Iterable[object]) -> str:
    return tr("list.separator").join(map(str, items))


def word(key: str, /, **values: object) -> str:
    """获取当前语言写入文档所用的首选关键词并格式化，缺失时回退英文。"""
    options = _pack(current(), "words.json").get(key) or _pack(FALLBACK, "words.json")[key]
    return options[0].format(**values)


def every(key: str, /, **values: object) -> list[str]:
    """合并全部已安装语言包中对应键的所有新旧词条，用于跨语言兼容解析。"""
    return [option.format(**values) for name in languages() for option in _pack(name, "words.json").get(key, [])]


@cache
def pattern(key: str, /) -> str:
    """构建对应关键词表的非捕获正则分组，按长度降序排列防止短词前缀误截断。"""
    return "(?:" + "|".join(re.escape(option) for option in sorted(set(every(key)), key=len, reverse=True)) + ")"


@cache
def label(key: str, /) -> re.Pattern[str]:
    """构建匹配加粗段落标签（如 ``**下一步**``、``**Next step:**``）的正则表达式。"""
    return re.compile(rf"\*\*\s*{pattern(key)}\s*[:：]?\s*\*\*\s*[:：]?\s*", re.IGNORECASE)
