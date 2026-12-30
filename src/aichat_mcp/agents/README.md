# 各家 Agent 软件的设置

> 一家软件一个 `<软件>.json`，代码用 [`apps.py`](../apps.py) 按键取，如 `setting("codex", "cli.program")`。软件更新改了参数、工具名或输出格式，只改这里；加一家就加一个文件，都不用改代码。

## 最近核对过的版本

| 文件 | 核对过的版本 | 核对了什么 | 日期 |
| --- | --- | --- | --- |
| [`claude.json`](claude.json) | 命令行 2.1.231；VS Code 扩展 2.1.358 | 后台处理；会话消息能叫醒空闲的窗口 | 2026-12-25 |
| [`claude.json`](claude.json) | 桌面版 19.56994.1 | 代码页建联和收通知；普通对话的链接和 `read_conversation` | 2026-12-26 |
| [`codex.json`](codex.json) | 命令行 0.180.0-alpha.5.1（扩展自带） | 后台处理；侧栏；出错时的输出 | 2026-12-26 |
| [`antigravity.json`](antigravity.json) | 命令行 1.6.4 | 后台处理；侧栏 | 2026-12-25 |

改完要真机试一次，再更新这张表。自动测试用的是假程序，查不出软件自己的变化。

## 有哪些键

| 键 | 意思 |
| --- | --- |
| `places` | 这款软件能登记在哪些位置，没说登记在哪时，按本工具是谁启动的来挑，认不出又不止一种软件就请用户说；替别人登记时用第一个。现在用的名字是 `tab` 主窗口里的标签页、`window` 独立窗口、`sidebar` 侧栏、`desktop` 自己的桌面软件、`cli` 后台，已经登记的地址靠名字对上，不要随便改。每个位置怎么写见[下面](#位置怎么写) |
| `client` | 这款软件的 MCP 客户端报什么名字，可以有几个，可以用 `*`。都对不上，说明是在替别的角色登记，就不记对话编号 |
| `conversation.id` | 对话编号从哪拿：`env:名字` 是环境变量，`meta:名字` 是每次调用附带的信息 |
| `conversation.saved` | 对话存在用户文件夹的哪里，可以用 `*`。找不到就不打开，因为软件会给一个新对话，通知就发错了 |
| `native` | 软件自带的会话消息，没有就不写。`find` 告诉 Agent 怎么查自己的会话名，`send` 告诉它用什么工具发，`{{chat}}` 是对方的会话名 |
| `cli.program`、`cli.places` | 命令行叫什么；`PATH` 里没有时到用户文件夹的哪些位置找，靠前的优先。这个 `places` 是找程序的路径，和上面的不是一回事 |
| `cli.hidden_env` | 启动时要去掉的环境变量，可以用 `*`。不去掉，新会话会以为自己是外层会话的一部分 |
| `cli.files` | 启动前写进项目 `.collab/cli/` 的临时配置。有 `based_on` 时，先取用户自己设置文件里的同名几项，再把 `content` 加上去，用户的文件不动 |
| `cli.without_review` | Windows 版本低于 `windows_build_below` 时没有自动审核，`files` 里的内容会加进临时配置 |
| `cli.choose_session_id` | 第一次启动时由我们定会话编号；不写就从输出里读 |
| `cli.first`、`cli.again` | 第一次启动的参数，和接着同一会话的参数 |
| `cli.input` | 从标准输入送进去的内容；写成对象时会转成一行 JSON |
| `cli.output` | 怎么读输出。每行一个 JSON，用第一条对得上 `when` 的规则：`session` 是会话编号，`said` 是回话或出错原因（取第一个有内容的），`failed` 是算不算失败。`*` 表示有这一项就行 |

## 位置怎么写

```json
"places": {
  "sidebar": {
    "channel": "chatbox", "host": "vscode",
    "command": "View: Focus Status Bar", "then": ["primary", "l"],
    "open": "vscode://google.google-antigravity/open-conversation?cascadeId={{conversation}}"
  },
  "window": {"channel": "chatbox", "host": "vscode", "own_window": true, "titled": true},
  "cli": {"channel": "background"}
}
```

| 键 | 意思 |
| --- | --- |
| `channel` | 走哪条通道，名字登记在 [`router.py`](../router.py)：`chatbox` 粘贴进聊天框，`background` 后台命令行 |
| `host` | 聊天框在哪个软件的窗口里，是 [`hosts/`](../hosts/README.md) 里的文件名。写了就要在建联时找窗口，不用窗口的不写 |
| `own_window` | 一个对话独占一个窗口，不能和别人共用。标签页和侧栏不写 |
| `titled` | 切到这个对话后，窗口标题就是对话名，对不上就不送。侧栏不写，因为标题看不出是哪个对话。写了 `titled`、没写 `own_window` 的可以共用窗口：有 `open` 的必须有对话编号，每次都先用链接切过去；有 `search` 的按名字搜；都没有的切不过去，标题对不上就请用户自己切回来 |
| `command`、`then` | 怎么把光标放进输入框：先在命令面板执行 `command`，再按 `then` 里的组合键，`primary` 在 Windows 上是 Ctrl、在 Mac 上是 Command，写 `ctrl` 就一直是 Control。切过去光标一定在输入框的才不写。没写 `command`、又不独占窗口的，必须有对话编号，靠链接把光标带过去 |
| `open` | 打开指定对话的链接。登记时记下了对话编号，就先用它切回那个对话 |
| `search` | 没有 `open`、但有搜索框的软件：`keys` 是打开搜索框的组合键，`wake` 是把窗口叫出来的链接。标题不是登记的对话时，搜名字切过去。只能用在 `titled` 的位置，因为切过去以后只有标题能核对；重名的对话分不出来 |
| `leave` | 对话已经显示着时，再开 `open` 不会把光标带回输入框的软件才写：先打开这个链接离开，再切回来 |
| `made_in` | 对话要在哪建的才打得开，写法和 `conversation.id` 一样。Claude 的命令行、插件和桌面版的对话存在一起，插件打不开命令行的，桌面版会把别处的另外导入一份 |
| `running` | 软件转了一手、没带 `conversation.id` 时，按对话名到哪里查编号：`files` 是软件记正在运行的对话的文件，`match` 是要对上的几项，`{{chat}}` 是对话名，`id` 是编号那一项。正好查到一个才登记。没写就查不了 |
| `linked` | 在云端运行、本机没有存的对话怎么登记：`find` 告诉 Agent 怎么查自己的网址和标题，填进 `chat_url`、`chat_name`；`url` 是网址的样子，要整个对得上；`open` 是切回去的链接，代替上面的 `open`。只能用在 `titled` 的位置，因为切过去以后只有标题能核对 |

## 占位

| 写法 | 换成什么 |
| --- | --- |
| `{{conversation}}` | 对话编号，只用在 `conversation.saved`、`open` 和 `linked.url` |
| `{{chat}}` | 对话名，只用在 `running` 和 `native.send` |
| `{{text}}`、`{{session}}`、`{{repo}}` | 通知、会话编号、项目文件夹 |
| `{{python}}`、`{{arguments}}`、`{{environment}}` | 启动 `aichat` 要用的程序、参数和环境变量 |
| `{{tool}}` | 上面三样合成的 MCP 配置 |
| `{{path:agy/settings.json}}` | `.collab/cli/` 里的路径 |
| `{{posix:repo}}`、`{{toml:python}}` | 写成正斜杠的路径；写成 TOML |

## 容易踩的坑

- **VS Code 的独立窗口**：链接只交给最后用过的主窗口，单独拖出来的窗口不算。所以 `own_window` 的位置开链接前，会先切一下这个项目别的窗口。
- **Claude 插件**：对话已经开着时，链接只把标签翻到前面。光标原来停在某条消息或按钮上的，会留在那里，全选复制到的是整段聊天，所以再执行一次 `Claude Code: Focus Input`。
- **Antigravity 桌面版**：没有打开指定对话的链接，`antigravity://open` 只会把窗口叫出来、停在首页，所以靠 `Ctrl+K` 搜名字。搜索框只有一行，粘贴会去掉换行，聊天框会保留，工具靠这个确认没有贴错地方。它连聊天内容一起搜，最近用过的排前面，名字太普通时第一个可能是别的对话。搜索框开着、光标又不在里面时，再按 `Ctrl+K` 也没用，所以没搜到要用 `Esc` 关掉。
- **Antigravity 侧栏**：`Ctrl+L`（Mac 上是 `Cmd+L`，还没真机试过）是开关，光标已经在侧栏时会把它关掉，所以先把焦点移到状态栏。扩展设置 `antigravity.keybindingScheme` 要用默认的 `vscode`，换成 `agy` 后快捷键是 `Ctrl+I`。
- **Antigravity 命令行**：只读工作区或全局的 MCP 配置，所以用 `--add-dir` 挂上临时文件夹，不动项目和用户的全局配置。`--no-server` 让它的子进程留在同一棵进程树里，叫停时才能一起结束。
- **Codex 命令行**：`.cmd` 会弄乱双引号，所以 TOML 优先用单引号。帮助里说 `-c` 已弃用，但临时接 MCP 没有别的参数能替代，12-26 核对时还能用、没有警告。
- **Claude 桌面版**：装在桌面版设置里的 `aichat` 由所有对话共用，客户端名是 `local-agent-mode-` 加设置里起的名字，调用时不带对话编号，也没有环境变量，代码页里自己另装的同名 `aichat` 会被它盖住。云端的普通对话走的也是它，不在 `.claude/sessions/` 里，要它自己用 `read_conversation` 查网址；`recent_chats` 列出来的不含当前对话。它没有 `ListAgents` 和 `SendMessage`，所以登记时不留会话名。
- **加新软件**：`linked` 现在只有同时写了 `native` 的 Claude 在用。没有 `native` 的软件要用它，得先改 `addresses.register`，不然填 `chat_name` 会被拦下；只写 `running`、不写 `linked` 也没有试过。
- **Claude 会话消息**：重开窗口后会话名会变，要重新建联。两个窗口的权限模式不同时，消息可能要用户点同意才送到；对方正忙时会怎样还没试过。
