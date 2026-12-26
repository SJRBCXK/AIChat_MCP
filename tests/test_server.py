"""用真实的子进程走一遍 MCP 握手和调用。"""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client

import aichat_mcp

SRC = Path(aichat_mcp.__file__).parents[1]  # 子进程跟测试用同一份：源码里的，或装好的


def test_tools_over_stdio(tmp_path: Path) -> None:
    async def run() -> None:
        env = os.environ | {"PYTHONPATH": str(SRC)}
        # 工作目录故意不是项目目录
        params = StdioServerParameters(command=sys.executable, args=["-m", "aichat_mcp"], env=env, cwd=SRC)
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
            await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            assert set(tools) == {"init", "new", "check", "register", "notify", "stop", "doctor"}
            # 能登记的位置照 agents/ 列出来，Agent 不用猜
            assert set(tools["register"].input_schema["properties"]["method"]["enum"]) == {"", "window", "tab", "sidebar", "desktop", "cli"}
            # 客户端靠标注决定哪些工具要用户点头：只有 notify 会动别的软件
            notes = {name: tool.annotations for name, tool in tools.items()}
            assert {name for name, note in notes.items() if note and note.destructive_hint} == {"notify"}
            assert {name for name, note in notes.items() if note and note.open_world_hint} == {"notify"}
            assert {name for name, note in notes.items() if note and note.read_only_hint} == {"doctor"}

            async def call(tool: str, /, **arguments: str) -> str:
                result = await session.call_tool(tool, {"repo": str(tmp_path), **arguments})
                return " ".join(getattr(item, "text", "") for item in result.content)

            assert "docs/backend/backend_plan.md" in await call("init", name="示例")
            assert "（待写：" in await call("new", kind="post", role="后端", title="试验", type="提议", topic="try")
            assert "没有新帖" in await call("check", role="前端")
            assert "没写完" in await call("check", role="后端")
            # 自检能看到是哪个客户端在调用；认不出的写原文，并提醒先看一眼
            seen = await call("doctor")
            assert "「mcp」" in seen and "个人信息" in seen and "角色 1：还没有建联" in seen
            # 出错时把原因说清楚，Agent 才知道怎么改
            assert "没有「谁」" in await call("check", role="谁")
            result = await session.call_tool("check", {"repo": "relative", "role": "后端"})
            assert "完整路径" in str(result.content)

    asyncio.run(run())
