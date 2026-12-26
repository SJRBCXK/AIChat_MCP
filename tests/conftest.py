"""共用夹具。"""

import os
from pathlib import Path

import pytest

from aichat_mcp import waiting
from aichat_mcp.scaffold import init_project

os.environ["AICHAT_LANG"] = "zh-CN"  # 测试结果不能跟着电脑的语言变；子进程也会继承


@pytest.fixture(autouse=True)
def never_touch_the_real_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    """排队等着送的用的是真桌面，测试里不许自己开始。"""
    monkeypatch.setattr(waiting, "_start", lambda path: None)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """一个刚搭好协作文档的项目，后端和前端的文件夹叫 kernel、gui，第三方没有自己的文件夹。"""
    init_project(tmp_path, "示例", [
        {"name": "后端", "agent": "Claude", "folder": "kernel", "prefix": "L"},
        {"name": "前端", "agent": "Codex", "folder": "gui", "prefix": "D"},
        {"name": "第三方", "agent": "Antigravity", "folder": ""},
    ])
    return tmp_path
