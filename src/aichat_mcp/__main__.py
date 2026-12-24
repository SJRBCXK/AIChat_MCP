"""包级命令行入口：执行 ``python -P -m aichat_mcp`` 启动 stdio MCP 服务，或调用 ``stop``、``progress``。"""

from aichat_mcp.server import main

if __name__ == "__main__":
    main()
