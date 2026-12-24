# AIChat_MCP

让几个 Agent（Claude Code、Codex、Antigravity 等）靠项目里的 Markdown 往来帖协作的 MCP 工具，做法来自 PlotLib。

核心是一套约定：怎么发帖、读帖、记录和规划项目，全都落在普通的 Markdown 文档里。工具只是省事，怎么通知对方、怎么调用模型是外围，可以慢慢补。

| 工具 | 作用 |
| --- | --- |
| `init` | 给项目搭好协作文档。已有的文件不动 |
| `new` | 开一条帖子、执行记录或计划事项。时间、锚点、链接和索引自动写好，只填正文 |
| `check` | 看别人发了哪些自己还没看过的帖子 |
| `register` | 登记自己的聊天框在哪个窗口，也就是回信地址。只在用户说「建联」时用 |
| `notify` | 把帖子位置和一句摘要送进对方的聊天框，自动带上回信地址。默认只粘贴，不回车 |

`register` 和 `notify` 只支持 Windows 上的 VS Code，粘贴和自动回车已在真实桌面试通，验收还没做完，见[后端计划](docs/backend/backend_plan.md#b03)。

## 安装

需要 Python 3.14。在本目录安装一次，每个软件各配一次，之后所有项目通用：

```powershell
python -m pip install -e .
claude mcp add --scope user aichat -- python -m aichat_mcp
```

Codex 写进 `~/.codex/config.toml`：

```toml
[mcp_servers.aichat]
command = "python"
args = ["-m", "aichat_mcp"]
```

Antigravity 在它的 MCP 设置里填同样的 `command` 和 `args`。

## 怎么用

- 新项目：对任意一个 Agent 说「用 aichat 搭一下协作文档」。
- 平时：说「看下新帖」或「发帖给前端」。
- 自动传话：先到每个聊天框说一声「建联」，之后说「发帖并通知前端」。想让消息自动发出去，建联时说「打开自动发送」；对方输入框里有没写完的字时不会发。

协作规矩见 [`CLAUDE.md`](CLAUDE.md)，文档地图见 [`docs/README.md`](docs/README.md)。
