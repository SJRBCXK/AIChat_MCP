# AIChat_MCP

[![自动测试](https://github.com/SJRBCXK/AIChat_MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/SJRBCXK/AIChat_MCP/actions/workflows/tests.yml)

[English](README.md) | 简体中文

让多个 AI Agent（Claude Code、Codex、Antigravity 等）通过目标仓库中的普通 Markdown 往来帖协同开发的本地 MCP 工具。

核心是一套轻量协作约定：发帖、读帖、计划与执行记录全部落在仓库可读可审的 Markdown 文档中，Markdown 原文是唯一事实来源；工具只负责减少格式与跨 Agent 传话摩擦，把高密度原始日志留在 `.collab/` 背后，给用户呈现直观的进度表与精炼交接帖。

## 工具一览

| 工具 | 作用 | 写入范围 | 平台支持 |
| --- | --- | --- | --- |
| `init` | 按指定 `language`（内置 `zh-CN` / `en`，支持扩展语言包）给项目搭好协作文档骨架（`CLAUDE.md`、`AGENTS.md`、`docs/`、`docs/progress.md`、`tests/README.md`），已有文件一律不动 | 目标仓库缺失的协作文档与 `docs/progress.md` | 全平台 |
| `new` | 开一条往来帖（`post`）、执行记录（`log`）或计划事项（`plan`）；自动写好时间、锚点、跨天链接、3000 行续卷、按表头对齐的新计划行（含「轮到」列）与索引，并刷新 `docs/progress.md` | 目标仓库对应 Markdown、索引与 `docs/progress.md` | 全平台 |
| `check` | 列出别人发的新帖（附行号范围、锚点与「下一步」）、提醒未写完草稿，并显示后台 `cli` 最近任务状态；支持 `mark_read=false` 只读不标已读，绝不改动进 Git 的仓库文件 | 目标仓库 `.collab/seen-*.json` | 全平台 |
| `register` | 在用户显式要求「建联」时，登记角色的投递方式：后台命令行（`cli`）、VS Code 窗口／侧栏（`window` / `sidebar`），以及可选的同软件会话名 `chat_name` | 目标仓库 `.collab/addresses.json` | `cli` 全平台；窗口限 Windows (VS Code) |
| `notify` | 把帖子位置、一句摘要和首尾 `[aichat:编号]` 送给对方：同软件且登记了 `chat_name` 时返回通知原文由 Agent 用自带工具直发；窗口模式默认只预填粘贴不回车；`cli` 模式在后台专用会话中处理并立即返回；同时刷新 `docs/progress.md` | 临时借用剪贴板／窗口，或写 `.collab/cli/` 并刷新 `docs/progress.md` | `cli` 与会话消息全平台；窗口限 Windows (VS Code) |
| `stop` | 立即结束所有正在运行或排队的后台 `cli` 任务（含其启动的子命令），并中止当前一串自动互相通知；也可在终端直接运行 | 目标仓库 `.collab/rounds.json` | 全平台 |

> 后台 `cli` 送法已支持 **Claude Code（`claude`）、Codex（`codex`）与 Antigravity（`agy`）** 三家命令行，在 Windows 10 上已实测互发、续同一专用会话与强停；macOS / Linux 待真机实测。详细进度见 [后端计划](docs/backend/backend_plan.md)。

## 安装与配置

本机安装一次、各客户端配置一次后，单个 MCP 服务可跨任意项目复用（调用时传入目标项目的 `repo` 绝对路径）。启动命令建议加 `-P`，避免 Python 从目标项目目录误导入同名模块。

### 1. 安装包

需要 Python 3.12 及以上版本：

```powershell
# 本地开发模式安装
python -m pip install -e .

# 或直接从 GitHub 安装
python -m pip install "git+https://github.com/SJRBCXK/AIChat_MCP.git"
```

### 2. 配置到各客户端

**Claude Code**：

```powershell
claude mcp add --scope user aichat -- python -P -m aichat_mcp
```

**Codex**（写入 `~/.codex/config.toml`）：

```toml
[mcp_servers.aichat]
command = "python"
args = ["-P", "-m", "aichat_mcp"]
```

**Antigravity**（在 MCP JSON 配置中加入）：

```json
{
  "mcpServers": {
    "aichat": {
      "command": "python",
      "args": ["-P", "-m", "aichat_mcp"]
    }
  }
}
```

> 若本机存在多个 Python 环境，建议将 `command` 替换为安装过 `aichat-mcp` 的完整 `python.exe` 路径（或直接使用安装生成的 `aichat-mcp` 可执行入口）。

## 快速上手

- **新项目初始化**：对任意一个 Agent 说「用 aichat 搭一下协作文档」，工具只补缺文件，之后与用户补全 `CLAUDE.md` 中的待填项并定稿。
- **一眼看全局进度**：打开 `docs/progress.md` 即可看到等你处理的事项（计划主表「轮到」写「用户」的条目）、各方在办、已排期待办、最近完成与未结束讨论。每次 `init`、`new`、`notify` 会自动刷新（`check` 不改动它），手改计划后也可用终端命令 `python -P -m aichat_mcp progress [项目目录]` 手动刷新。
- **日常收发帖**：开工说「看下新帖」（调用 `check`），需要沟通时说「发帖给前端」（调用 `new` 开好结构后用原生编辑填正文，对方看到完整 diff 且未写完前不会被 `check` 列出）。
- **跨 Agent 传话**：
  - **同软件会话消息（不切窗口、不碰剪贴板）**：双方是同一款且配置了 `native` 会话消息的软件（目前支持 Claude Code）且对方建联时填了 `chat_name`，`notify` 会写好带编号的通知原文，由 Agent 直接调用自带会话消息工具发给对方窗口。
  - **后台命令行（`cli`，推荐跨平台）**：说「给前端用 cli 建联」（调用 `register` 传 `method="cli"`），之后发帖并通知对方，对方会在本项目专用会话的后台进程里处理，用 `check` 查看进展与回帖；随时可说「停」或在终端运行 `python -P -m aichat_mcp stop [项目目录]` 强制结束。
  - **VS Code 聊天框预填（`window` / `sidebar`，Windows）**：先在各方聊天框说一声「建联」，之后说「通知前端看帖」。默认只粘贴不回车；仅在用户明确要求时于建联阶段打开 `auto_send`。

## 安全与隐私边界（Security & Privacy）

本工具同时提供「本地桌面预填」与「后台 CLI 唤醒」两种投递方式，所有系统权限和自动化行为均有明确边界：

### 通用底线

- **工具本身零联网**：`aichat-mcp` 自身不访问任何外部网络，不收集遥测数据；Markdown 原文是唯一事实来源。
- **防无限互发与随时急停**：每条通知首尾均带 6 位 `[aichat:编号]` 标记，Agent 调用 `notify` 时必须传 `trigger`（照抄收到的编号，或用户亲口发言时填 `user`；后台 `cli` 会话填 `user` 会被拦截）。无人按回车也会送达的自动通知（`cli` 或窗口真实自动回车）全项目共用计数，达到上限即停（可在 `docs/collab/roles.json` 的 `auto_stop` 配置，默认 `{"enabled": true, "limit": 30}`），直到用户再次开口才重新计；随时可调 `stop` 工具或终端 `python -P -m aichat_mcp stop` 终止全部后台进程（含子命令），叫停前发出的所有通知编号永久作废。
- **本机状态不污染 Git**：已读记录（`seen-*.json`）、地址登记（`addresses.json`）、轮次状态（`rounds.json`）、后台任务与原始日志（`.collab/cli/`，仅保留最近 50 条）全部保存在目标仓库的 `.collab/` 目录，工具会自动生成 `.collab/.gitignore`（内容 `*`），不进入版本库。
- **路径防越界**：`docs/collab/roles.json` 中配置的计划与日志路径必须在目标仓库根目录内，越界即报错拒绝写入。

### 后台命令行（`cli`）模式安全边界

- **后台可改文件与跑命令**：`cli` 模式会在独立后台进程中启动对方的命令行（`claude` / `codex` / `agy`），使用本项目专属会话（不碰用户当前打开的聊天窗口），**同一项目一次只运行一个后台任务**（后来的自动排队，避免并行改写同一仓库文件），并临时挂载 `aichat` MCP（不改用户全局配置）。被叫醒的 Agent **可以修改项目文件并运行终端命令**，请仅在受信任仓库使用。
- **各家审核机制与 Windows 10 特别说明**：
  - Claude Code 使用 `--permission-mode auto`，Codex 使用 `workspace-write` + `auto-review`，Antigravity 使用 `--mode auto`。
  - **重要（Windows 10 上使用 Antigravity `cli`）**：`agy` 的自动审核在 Windows 上需要 **Windows 11 24H2（Build 26100+）**。在更早的 Windows 版本（如 Windows 10）上，自动审核不可用，本工具会在本次会话临时设置中直接放行终端命令（**合并保留你在 `~/.gemini/antigravity-cli/settings.json` 中自设的 `deny` 规则，且不改原文件**），此时完全靠模型自己判断与你的 `deny` 黑名单把关；建联时会明确提示。

### Windows 桌面预填（`window` / `sidebar`）安全边界

- **低级键鼠钩子仅作防打扰避让**：`win32.py` 仅在执行窗口预填的数秒内临时挂载 `WH_KEYBOARD_LL` / `WH_MOUSE_LL` 旁观钩子，**只判断是否发生真人输入以便立即让开，绝不读取、存储或上传任何按键内容或坐标**，投递结束即刻卸载。
- **读回核对不出本机**：粘贴后通过全选复制检查输入框是否原本有未发草稿，比对**只在本地 Python 内存中完成，输入框原始内容绝不返回给模型**（仅统一换行符，其余必须一字不差才允许回车）。
- **剪贴板严格保护**：检测到剪贴板含图片或文件（含从 Excel 复制的单元格）时直接放弃发送；借用纯文字剪贴板后会核对剪贴板版本号，仅在未被用户中途改写时才还原。
- **默认不自动发送**：窗口模式下 `auto_send` 默认关闭，只预填草稿由用户审阅提交；仅在受信任本地仓库、由用户明确授权时启用。

## 平台前提与已知限制

- **全平台能力**：`init`、`new`、`check`、`stop` 及 `cli` 后台送法支持 Windows / macOS / Linux（需安装对应 CLI：`claude`、`codex` 或 `agy`；如不在 `PATH` 可通过环境变量 `AICHAT_CLAUDE` / `AICHAT_CODEX` / `AICHAT_ANTIGRAVITY` 指定路径）。
- **多语言支持**：工具说明随系统语言自动切换（可用环境变量 `AICHAT_LANG` 指定，如 `zh-CN` 或 `en`），生成的文档与回话跟随各项目 `docs/collab/roles.json` 中的 `language`（首次 `init` 可传 `language`，定下后再次 `init` 不会改动项目语言）；解析时合并全部已安装语言包，中英混写项目同样完整识别。
- **Windows 窗口预填前提**：
  - 权限一致：若 VS Code 以管理员身份运行，启动 MCP 服务的进程也需为管理员权限（否则 Windows UIPI 会丢弃模拟按键，工具会在投递前主动检测并提示）。
  - Claude Code 需为独立编辑器窗口（`window` 模式）；Codex（`sidebar` 模式）需保持目标会话打开；Antigravity（`sidebar` 模式）需 `antigravity.keybindingScheme` 为默认的 `vscode`（`Ctrl+L`）。

## 扩展：接入新软件、语言包与工作流

各家软件参数、语言包与工作流全部数据化，不写死在 Python 代码里：

- **各家软件设置（`src/aichat_mcp/agents/<软件>.json`）**：每家软件的默认送法、侧栏命令、CLI 参数与临时配置、输出解析规则和原生会话消息指引均独立维护（内置 `claude.json`、`codex.json`、`antigravity.json`，键说明见 [`src/aichat_mcp/agents/README.md`](src/aichat_mcp/agents/README.md)）。软件升级改参数或接入一家新软件，只需改／加一个 JSON 文件。
- **语言包与工作流**：模板拆分为两部分：跨工作流共用的协作底座留在 `src/aichat_mcp/languages/<语言>/template/`，特定工作流专有的角色与模板放在 `src/aichat_mcp/workflows/<工作流>/`（目前内置 `software` 编程工作流，包含 `workflow.json`、`README.md` 及各语言的 `CLAUDE.md`、`side/plan.md`、`tests/README.md`；缺译文时静态回退英文，不做运行时随机翻译）。

新增语言无需修改任何 Python 代码：

1. 新建 `src/aichat_mcp/languages/<语言>/`（如 `ja`、`de`、`fr`），参考 `en/words.json` 翻译 `words.json`。**最小语言包只需一份 `words.json`**——缺少 `messages.json` 或模板时会自动回退英文正文并填入目标语言关键词（保留状态开头的图标前缀，同一位置不同字段不要重词）。
2. 如需完整本地化，可继续补齐 `messages.json`（键名按字母排序，保留 `{占位符}` 名称）、`languages/<语言>/template/` 通用模板，以及 `workflows/software/` 下的角色名与专有模板（内置 `zh-CN` 与 `en` 由测试强制要求齐全）。
3. 运行 `python -m pytest -q`。`tests/test_i18n.py` 会自动发现新目录，检查键名与占位参数、跨语言无重词、模板链接及端到端流程。

如需沉淀新的工作流（详见 [`src/aichat_mcp/workflows/software/README.md`](src/aichat_mcp/workflows/software/README.md)），建议先用现有 `software` 初始化并在真实项目中改造 `CLAUDE.md` 与 `docs/collab/roles.json`，用顺手后再整理成 `workflows/` 下的新目录。

## 开发与校验

```powershell
python -m pytest -q
pyright src tests
markdownlint-cli2 "**/*.md" "#docs/reviews" "#temp" "#src"
```

## 文档导航与开源协议

- 源码架构图：[在线交互浏览](https://sjrbcxk.github.io/AIChat_MCP/)（[`docs/api/architecture.html`](docs/api/architecture.html)）
- 协作协议：[`docs/protocol.md`](docs/protocol.md)（[English](docs/protocol.en.md)，无工具也能照单参与）
- 协作规范：[`CLAUDE.md`](CLAUDE.md)（Codex 入口：[`AGENTS.md`](AGENTS.md)）
- 文档地图：[`docs/README.md`](docs/README.md) · 术语表：[`docs/glossary.md`](docs/glossary.md)
- 后端计划：[`docs/backend/backend_plan.md`](docs/backend/backend_plan.md) · 往来索引：[`docs/collab/threads.md`](docs/collab/threads.md)
- 开源协议：[MIT License](LICENSE)
