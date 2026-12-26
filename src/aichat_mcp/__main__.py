"""包级命令行入口：执行 ``python -P -m aichat_mcp`` 启动 stdio MCP 服务，或调用 ``doctor``、``stop``、``progress``。"""

import sys

if sys.version_info < (3, 12):  # 版本太旧时后面的语法读不了，先说清楚
    sys.exit("AIChat 需要 Python 3.12 或更新的版本 / AIChat needs Python 3.12 or newer")

if __name__ == "__main__":
    if sys.argv[1:2] == ["doctor"]:  # 自检不能要求先装好 mcp
        from aichat_mcp.doctor import main
    else:
        from aichat_mcp.server import main
    main()
