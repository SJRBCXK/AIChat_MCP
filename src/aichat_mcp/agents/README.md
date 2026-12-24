# 各家 Agent 软件的设置

> 一家软件一个 `<软件>.json`，代码用 [`apps.py`](../apps.py) 按键取，如 `setting("codex", "cli.program")`。软件更新改了参数、工具名或输出格式，只改这里；加一家就加一个文件，都不用改代码。

## 最近核对过的版本

| 文件 | 核对过的版本 | 核对了什么 | 日期 |
| --- | --- | --- | --- |
| [`claude.json`](claude.json) | 命令行 2.1.231；VS Code 扩展 2.1.358 | 后台处理；会话消息能叫醒空闲的窗口 | 2026-12-25 |
| [`codex.json`](codex.json) | 命令行 0.180.0-alpha.5.1（扩展自带） | 后台处理；侧栏 | 2026-12-25 |
| [`antigravity.json`](antigravity.json) | 命令行 1.6.4 | 后台处理；侧栏 | 2026-12-25 |

改完要真机试一次，再更新这张表。自动测试用的是假程序，查不出软件自己的变化。

## 有哪些键

| 键 | 意思 |
| --- | --- |
| `methods` | 支持哪些送法，第一个是默认的：`window` 独立窗口、`sidebar` 侧栏、`cli` 后台 |
| `reply_mark` | 审查回复的文件名后缀，不写就用软件名 |
| `sidebar` | 怎么把光标放进侧栏的输入框：先在命令面板执行 `command`，再按 `then` 里的组合键 |
| `native` | 软件自带的会话消息，没有就不写。`find` 告诉 Agent 怎么查自己的会话名，`send` 告诉它用什么工具发，`{{chat}}` 是对方的会话名 |
| `cli.program`、`cli.places` | 命令行叫什么；`PATH` 里没有时到用户文件夹的哪些位置找，靠前的优先 |
| `cli.hidden_env` | 启动时要去掉的环境变量，可以用 `*`。不去掉，新会话会以为自己是外层会话的一部分 |
| `cli.files` | 启动前写进项目 `.collab/cli/` 的临时配置。有 `based_on` 时，先取用户自己设置文件里的同名几项，再把 `content` 加上去，用户的文件不动 |
| `cli.without_review` | Windows 版本低于 `windows_build_below` 时没有自动审核，`files` 里的内容会加进临时配置 |
| `cli.choose_session_id` | 第一次启动时由我们定会话编号；不写就从输出里读 |
| `cli.first`、`cli.again` | 第一次启动的参数，和接着同一会话的参数 |
| `cli.input` | 从标准输入送进去的内容；写成对象时会转成一行 JSON |
| `cli.output` | 怎么读输出。每行一个 JSON，用第一条对得上 `when` 的规则：`session` 是会话编号，`said` 是回话或出错原因（取第一个有内容的），`failed` 是算不算失败。`*` 表示有这一项就行 |

## 占位

| 写法 | 换成什么 |
| --- | --- |
| `{{text}}`、`{{session}}`、`{{repo}}` | 通知、会话编号、项目文件夹 |
| `{{python}}`、`{{arguments}}`、`{{environment}}` | 启动 `aichat` 要用的程序、参数和环境变量 |
| `{{tool}}` | 上面三样合成的 MCP 配置 |
| `{{path:agy/settings.json}}` | `.collab/cli/` 里的路径 |
| `{{posix:repo}}`、`{{toml:python}}` | 写成正斜杠的路径；写成 TOML |

## 容易踩的坑

- **Antigravity 侧栏**：`Ctrl+L` 是开关，光标已经在侧栏时会把它关掉，所以先把焦点移到状态栏。扩展设置 `antigravity.keybindingScheme` 要用默认的 `vscode`，换成 `agy` 后快捷键是 `Ctrl+I`。
- **Antigravity 命令行**：只读工作区或全局的 MCP 配置，所以用 `--add-dir` 挂上临时文件夹，不动项目和用户的全局配置。`--no-server` 让它的子进程留在同一棵进程树里，叫停时才能一起结束。
- **Codex 命令行**：`.cmd` 会弄乱双引号，所以 TOML 优先用单引号。
- **Claude 会话消息**：重开窗口后会话名会变，要重新建联。两个窗口的权限模式不同时，消息可能要用户点同意才送到；对方正忙时会怎样还没试过。
