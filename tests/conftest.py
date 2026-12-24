"""共用夹具。"""

import os
from pathlib import Path

import pytest

from aichat_mcp.scaffold import init_project

os.environ["AICHAT_LANG"] = "zh-CN"  # 测试结果不能跟着电脑的语言变；子进程也会继承


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """一个刚搭好协作文档的项目，后端和前端的文件夹叫 kernel、gui。"""
    init_project(tmp_path, "示例", backend_folder="kernel", frontend_folder="gui", backend_prefix="L", frontend_prefix="D")
    return tmp_path
