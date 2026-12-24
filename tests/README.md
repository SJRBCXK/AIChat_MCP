# 测试说明

> 不用逐行读测试代码，就能知道测试保证了什么。约定见根目录 [`CLAUDE.md`](../CLAUDE.md#8-测试与验证) 第 8 节。

| 测试文件 | 被测模块 | 保证的行为 |
| --- | --- | --- |
| [`test_scaffold.py`](test_scaffold.py) | `scaffold`、`template/` | 每一方有自己的文件夹；生成的链接和锚点都有效；已有文件不动；参数不对时什么都不写 |
| [`test_records.py`](test_records.py) | `records` | 帖子的时间、主题号、跨天链接和索引；接没有锚点的老帖；超过 3000 行续卷并保持换行方式；记录进自己的文件夹；计划编号接着排；输入不对时什么都不写 |
| [`test_posts.py`](test_posts.py) | `posts` | 认得手写标题的几种写法；每帖只列一次；没写完的不显示；各方已读互不影响 |
| [`test_notify.py`](test_notify.py) | `addresses`、`delivery`、`vscode` | 找到几个窗口时让用户选；三个软件各按自己的方式聚焦；默认不回车；框里有草稿或读不回原文时不回车；每一步都可能遇到用户动了、焦点被抢或剪贴板被改，都能让开或停下，剪贴板用完还原；没写完的帖子不通知。用假桌面，不碰真实窗口 |
| [`test_server.py`](test_server.py) | `server` | 用真实子进程走通 MCP 握手和工具调用，出错时返回原因 |

`win32.py`、`codex.py` 没有自动测试，靠真实桌面验收。

命令：`python -m pytest -q`，`pyright src tests`。
