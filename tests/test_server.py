"""用真实的子进程走一遍 MCP 握手和调用。"""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client

SRC = Path(__file__).parents[1] / "src"


def test_tools_over_stdio(tmp_path: Path) -> None:
    async def run() -> None:
        env = os.environ | {"PYTHONPATH": str(SRC)}
        # 工作目录故意不是项目目录
        params = StdioServerParameters(command=sys.executable, args=["-m", "aichat_mcp"], env=env, cwd=SRC)
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools} == {"init", "new", "check", "register", "notify"}

            async def call(tool: str, /, **arguments: str) -> str:
                result = await session.call_tool(tool, {"repo": str(tmp_path), **arguments})
                return " ".join(getattr(item, "text", "") for item in result.content)

            assert "docs/backend/backend_plan.md" in await call("init", name="示例")
            assert "（待写：" in await call("new", kind="帖子", role="后端", title="试验", type="提议", topic="try")
            assert "没有新帖" in await call("check", role="前端")
            assert "没写完" in await call("check", role="后端")
            # 出错时把原因说清楚，Agent 才知道怎么改
            assert "没有「谁」" in await call("check", role="谁")
            result = await session.call_tool("check", {"repo": "relative", "role": "后端"})
            assert "完整路径" in str(result.content)

    asyncio.run(run())
