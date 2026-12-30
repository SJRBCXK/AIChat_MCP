# 前后端往来（索引）

> 前端、后端（以及涉及两边的项目级事项）的讨论、通知、确认和交付。帖子格式和分工见根目录 [`CLAUDE.md`](../../CLAUDE.md#7-各方之间) 第 7 节。

## 怎么用

- **发帖**：追加到 `threads/YYYY-MM-DD.md` 末尾，日期按帖子标题里的日期。当天还没有文件时，由第一个发帖方新建，开头写 `# YYYY-MM-DD 前后端往来` 和一行「格式见 `CLAUDE.md` 第 7 节」，并在下面「按天的文件」加一行。
- **第三方审查**：前后端关于审查的讨论、排期、确认和交付也写在当天的帖子里。给第三方的正式回复放在 [审查归档目录](../reviews/README.md)，往来帖可链接报告和回复。
- **续卷**：单个文件超过 3000 行，当天后面的帖子写进 `YYYY-MM-DD-2.md`（再满就 `-3`），同样登记。
- **主题**：主题号跨天沿用。发起方发提议帖时在「进行中的主题」加一行；状态变了由发帖方顺手改；主题做完，发最后一帖的一方把这行挪到「已结束的主题」，补上结束日期和末帖链接。
- **开工时**：读本索引和最近一天的文件；追溯某个主题，从首帖链接进去。
- **旧帖**：12-26 以前的帖子格式不统一，只供查阅；新帖按 `CLAUDE.md` 第 7 节的格式，用 `new` 开。

## 进行中的主题

| 主题号 | 说明 | 状态 | 首帖 |
| --- | --- | --- | --- |
| `2026-12-26-mac-handover` | Mac 端九种登记位置和接手说明 | 暂停，等有合适的 Mac；[完整说明](../backend/backend_plan.md#b07)在后端计划 | [后端 · 通知](threads/2026-12-26.md#mac-handover) |
| `2026-12-29-role-machine` | 多台电脑一起开发：角色记下在哪台电脑，各写各的文件 | 讨论中 | [后端 · 提议](threads/2026-12-29.md#role-machine) |
| `2026-12-29-mac-vscode` | 先跑通 Mac 上的 VS Code 三家扩展，从项目标题识别开始 | [FM07 反向通知](threads/2026-12-29-mac.md#hello-echo-done-mac)已查收，[FM08 等候规则](threads/2026-12-29-mac.md#activity-policy-ready-mac)先接 Mac，待验远程操作和跨会话切换 | [前端-Mac · 提议](threads/2026-12-29-mac.md#vscode-title-mac) |
| `2026-12-29-mac-full-review` | 请第三方-Mac 独立核查全项目代码及 Mac VS Code 交付范围 | [FM09 复验通过](threads/2026-12-29-mac.md#mac-review-passed-mac)，[回执](threads/2026-12-29-mac.md#mac-review-notify-blocked-mac)已通过 check 查收 | [前端-Mac · 通知](threads/2026-12-29-mac.md#mac-review-request-mac) |
| `2026-12-29-roundtrip` | FM10 重启后验证 Codex 与 Antigravity 双向通知 | [两份回执均已收到](threads/2026-12-29-mac.md#reload-result-mac)，发往 Antigravity 的自动投递待排查 | [前端-Mac · 通知](threads/2026-12-29-mac.md#reload-ag-mac) |
| `2026-12-30-idle-loop` | 合入 win-idle 后 Mac 三端实发复测 | [首次预检和加载后三端实发通过](threads/2026-12-30-mac.md#mac-first-fixes-ready-mac)，待独立复验 | [前端-Mac · 通知](threads/2026-12-30-mac.md#idle-loop-start-mac) |

## 已结束的主题

| 主题号 | 说明 | 结束 | 首帖 | 末帖 |
| --- | --- | --- | --- | --- |
| `2026-12-04-collab-init-template` | 按 PlotLib 现行规范细化协作初始化模板（A07），本项目 `CLAUDE.md` 对齐九节 | 12-04 | [后端提议](threads/2026-12-04.md#2026-12-04--协作初始化模板--后端--提议请审前端相关条款) | [后端通知](threads/2026-12-04.md#2026-12-04--协作初始化模板--后端--通知本项目协作说明对齐九节本主题结束) |
| `2026-12-24-i18n` | 中英双语（语言包架构、双语 README 与协议文档） | 12-24 | [后端 · 提议](threads/2026-12-24.md#i18n-design) | [第三方 · 结项](threads/2026-12-24.md#i18n-closing) |
| `2026-12-24-progress` | 进度表 `docs/progress.md` 与工作流文件夹 | 12-24 | [后端 · 提议](threads/2026-12-24.md#progress-design) | [后端 · 结项](threads/2026-12-24.md#progress-closing) |
| `2026-12-24-ci` | 三系统自动测试（GitHub Actions 7/7 通过 + 双语 README 徽章） | 12-25 | [后端 · 交付](threads/2026-12-24.md#ci-delivery) | [第三方 · 结项](threads/2026-12-25.md#ci-closing) |
| `2026-12-25-multi-window` | 同一模型的多个长期窗口怎么协作：角色 `id`、自动停止、会话消息、各家软件设置独立 | 12-25 | [后端 · 提议](threads/2026-12-25.md#multi-window-proposal) | [后端 · 结项](threads/2026-12-25.md#multi-window-closing) |
| `2026-12-25-architecture-page` | 源码架构图由第三方维护，自动核对并发布到 GitHub Pages | 12-25 | [后端 · 提议](threads/2026-12-25.md#architecture-page) | [后端 · 结项](threads/2026-12-25.md#architecture-page-closing) |
| `2026-12-26-post-structure` | 帖子类型固定成 8 种，「下一步」按角色分条并由 `notify` 检查 | 12-26 | [后端 · 提议](threads/2026-12-26.md#post-structure) | [后端 · 结项](threads/2026-12-26.md#post-structure-closing) |
| `2026-12-26-adopt-new-workflow` | 本项目改用 `aichat` 协作，角色加 `id`，旧计划归档 | 12-26 | [第三方 · 提议](threads/2026-12-26.md#adopt-new-workflow) | [后端 · 结项](threads/2026-12-26.md#adopt-new-workflow-closing) |
| `2026-12-26-codex-round-trip` | 后端和前端真机互发，核对 `codex.json` | 12-26 | [后端 · 提议](threads/2026-12-26.md#codex-round-trip) | [后端 · 结项](threads/2026-12-26.md#codex-round-trip-closing) |
| `2026-12-26-register-windows` | 建联时分清主窗口和独立窗口 | 12-26 | [后端 · 交付](threads/2026-12-26.md#b15-delivery) | [后端 · 结项](threads/2026-12-26.md#b15-closing) |
| `2026-12-26-conversation-links` | 通知路由层，按对话编号自动重连 | 12-26 | [后端 · 提议](threads/2026-12-26.md#conversation-links) | [后端 · 结项](threads/2026-12-26.md#b17-closing) |
| `2026-12-26-safer-paste` | 粘贴更稳：认得远程操作，不会贴进别的内容 | 12-26 | [后端 · 提议](threads/2026-12-26.md#safer-paste) | [后端 · 结项](threads/2026-12-26.md#b21-closing) |
| `2026-12-26-init-roles` | `init` 建项目时角色数量和名字不限 | 12-26 | [后端 · 提议](threads/2026-12-26.md#init-roles) | [后端 · 结项](threads/2026-12-26.md#b20-closing) |
| `2026-12-26-editor-tab` | Claude 开成主窗口里的标签页时也能建联 | 12-26 | [后端 · 提议](threads/2026-12-26.md#editor-tab) | [后端 · 结项](threads/2026-12-26.md#b22-closing) |
| `2026-12-26-keep-clipboard` | 剪贴板里有图片或文件时也能送，送完原样归还 | 12-26 | [后端 · 提议](threads/2026-12-26.md#keep-clipboard) | [后端 · 结项](threads/2026-12-26.md#b23-closing) |
| `2026-12-26-desktop-apps` | 把通知送进 Windows 桌面软件 | 12-26 | [后端 · 提议](threads/2026-12-26.md#desktop-apps) | [后端 · 结项](threads/2026-12-26.md#b06-closing) |
| `2026-12-26-queue-while-busy` | 用户一直在操作时，通知排队等停手再送 | 12-26 | [后端 · 提议](threads/2026-12-26.md#queue-while-busy) | [后端 · 结项](threads/2026-12-26.md#b24-closing) |
| `2026-12-26-window-refocus` | 独立窗口丢了光标，通知粘不进输入框 | 12-26 | [第三方 · 提议](threads/2026-12-26.md#claude-window-focus) | [后端 · 结项](threads/2026-12-26.md#window-refocus-closing) |
| `2026-12-26-doctor` | `doctor` 自检：一次查清环境，输出能直接贴出来 | 12-26 | [后端 · 提议](threads/2026-12-26.md#doctor-proposal) | [后端 · 结项](threads/2026-12-26.md#doctor-closing) |
| `2026-12-24-simplify` | 协作工具简化：五个 MCP 工具加一套协作文档模板 | 12-26 | [后端提议](threads/2026-12-24.md#simplify-proposal) | [后端 · 结项](threads/2026-12-26.md#simplify-closing) |
| `2026-12-24-release-hardening` | 安全边界加固、MCP 插件合规与 GitHub 开源发布分工 | 12-27 | [第三方提议](threads/2026-12-24.md#release-hardening) | [第三方 · 结项](threads/2026-12-27.md#release-hardening-closing) |
| `2026-12-24-system-channel-matrix` | 跨平台与投递通道组合架构规划（剩余 Mac／Linux 项转入 B05、B07） | 12-27 | [第三方提议](threads/2026-12-24.md#system-channel-matrix) | [第三方 · 结项](threads/2026-12-27.md#system-channel-matrix-closing) |
| `2026-12-26-release-check` | 大版本提交前的收尾：注释、文档和全面检查 | 12-27 | [后端 · 交付](threads/2026-12-26.md#release-delivery) | [后端 · 结项](threads/2026-12-27.md#release-closing) |
| `2026-12-28-split-work` | 重新分工：前端负责桌面这一大块，`CLAUDE.md` 重新定稿 | 12-28 | [后端 · 提议](threads/2026-12-28.md#split-work) | [后端 · 结项](threads/2026-12-28.md#split-work-closing) |
| `2026-12-28-reviewer-records` | 第三方补建独立的计划和执行记录 | 12-28 | [前端 · 提议](threads/2026-12-28.md#reviewer-records) | [后端 · 确认](threads/2026-12-28.md#reviewer-records-approved) |
| `2026-12-28-primary-key` | F02 第一节[已结项](threads/2026-12-28.md#f02-primary-key-closed)，Antigravity 快捷键配置已核对 | 12-28 | [前端 · 提议](threads/2026-12-28.md#f02-primary-key) | [前端 · 回复](threads/2026-12-28.md#antigravity-primary-checked) |
| `2026-12-28-standing-approval` | 用户同意过的方案，各方直接做完，少停下来问 | 12-28 | [后端 · 提议](threads/2026-12-28.md#standing-approval) | [后端 · 结项](threads/2026-12-28.md#standing-approval-closing) |
| `2026-12-29-mac-hello` | hello world，Claude Code 和 Antigravity 各回复一次 | 12-29 | [前端-Mac · 通知](threads/2026-12-29-mac.md#hello-world-mac) | [前端-Mac · 结项](threads/2026-12-29-mac.md#hello-world-done-mac) |
| `2026-12-29-mac-echo` | 重启后 hello world，Claude Code 和 Antigravity 各通知 Codex 一次 | 12-29 | [前端-Mac · 通知](threads/2026-12-29-mac.md#hello-echo-mac) | [前端-Mac · 结项](threads/2026-12-29-mac.md#hello-echo-done-mac) |
| `2026-12-29-mac-handoff` | FM11 已查收 Antigravity 回信，发往 Antigravity 的自动回车未通过 | 12-29 | [前端-Mac · 通知](threads/2026-12-29-mac.md#direct-check-mac) | [后端-Mac · 结项](threads/2026-12-29-mac.md#direct-check-done-mac) |
| `2026-12-29-mac-final` | FM11 独立终审通过，Intel Mac 三个位置可交付审核 | 12-29 | [前端-Mac · 交付](threads/2026-12-29-mac.md#final-mac-review-mac) | [前端-Mac · 结项](threads/2026-12-29-mac.md#final-review-close-mac) |
| `2026-12-30-plugin-loop` | 三家插件转一圈，验证改完后的互通 | 12-30 | [后端 · 通知](threads/2026-12-30.md#plugin-loop-start) | [后端 · 结项](threads/2026-12-30.md#plugin-loop-closing) |
| `2026-12-30-idle-warm-loop` | Mac 插件加载后三段均自动回车，剪贴板已归还 | 12-30 | [前端-Mac · 通知](threads/2026-12-30-mac.md#idle-warm-start-mac) | [前端-Mac · 结项](threads/2026-12-30-mac.md#idle-warm-done-mac) |
| `2026-12-30-mac-fixes-loop` | 新版常驻服务三段均自动回车，原剪贴板逐段归还 | 12-30 | [前端-Mac · 通知](threads/2026-12-30-mac.md#mac-fixes-start-mac) | [前端-Mac · 结项](threads/2026-12-30-mac.md#mac-fixes-done-mac) |
| `2026-12-30-fm12-live-loop` | FM12 重启换号后三端实发与登记核验通过 | 12-30 | [前端-Mac · 通知](threads/2026-12-30-mac.md#fm12-live-start-mac) | [前端-Mac · 结项](threads/2026-12-30-mac.md#fm12-live-done-mac) |
| `2026-12-30-mac-html-pair` | 单项 UTF-8 与 HTML 双格式直接借还实发及复验通过 | 12-30 | [前端-Mac · 确认](threads/2026-12-30-mac.md#html-pair-go-mac) | [前端-Mac · 结项](threads/2026-12-30-mac.md#html-pair-done-mac) |
| `2026-12-30-fm13-live-loop` | FM12 补修及 FM13 重启后三段自动回车、双格式归还通过 | 12-30 | [前端-Mac · 通知](threads/2026-12-30-mac.md#fm13-live-start-mac) | [前端-Mac · 结项](threads/2026-12-30-mac.md#fm13-live-done-mac) |
| `2026-12-30-mac-window-match` | 多窗口定位与统一投递流程，Windows 和 Mac 实发通过 | 12-30 | [前端-Mac · 复验待修](threads/2026-12-30-mac.md#window-lookup-pr5-mac) | [前端-Mac · 结项](threads/2026-12-30-mac.md#final-mac-done-mac) |
| `2026-12-30-win-idle` | mac 分支已合并，Windows 接上共用的等候规则；修好剪贴板、Claude 光标和链接开错项目 | 12-30 | [后端 · 交付](threads/2026-12-30.md#win-idle-delivery) | [后端 · 结项](threads/2026-12-30.md#win-idle-closing) |
| `2026-12-30-agy-search` | Antigravity 桌面版用搜索框切到登记的对话（B28） | 12-30 | [后端 · 确认](threads/2026-12-30.md#agy-search-go) | [后端 · 结项](threads/2026-12-30.md#agy-search-closing) |
| `2026-12-30-main-window-lock` | Claude 从独立窗口回到主窗口后，侧栏找不到窗口 | 12-30 | [后端 · 交付](threads/2026-12-30.md#main-window-lock) | [后端 · 结项](threads/2026-12-30.md#main-window-lock-closing) |
| `2026-12-30-b05-mac-cli` | B05 三家 CLI 在 Windows 和 Intel Mac 均已验收 | 12-30 | [前端-Mac · 确认](threads/2026-12-30-mac.md#b05-cli-go-mac) | [前端-Mac · 结项](threads/2026-12-30-mac.md#b05-cli-done-mac) |

## 按天的文件

| 日期 | 文件 | 说明 |
| --- | --- | --- |
| 2026-12-04 | [`threads/2026-12-04.md`](threads/2026-12-04.md) | 协作初始化模板细化（A07） |
| 2026-12-24 | [`threads/2026-12-24.md`](threads/2026-12-24.md) | 协作工具简化提议 |
| 2026-12-25 | [`threads/2026-12-25.md`](threads/2026-12-25.md) | 同一模型的多个长期窗口怎么协作 |
| 2026-12-26 | [`threads/2026-12-26.md`](threads/2026-12-26.md) | 帖子类型固定，下一步按角色分条 |
| 2026-12-27 | [`threads/2026-12-27.md`](threads/2026-12-27.md) | 安全边界加固、MCP 插件合规与开源发布主题结项 |
| 2026-12-28 | [`threads/2026-12-28.md`](threads/2026-12-28.md) | 重新分工、F02 主修饰键提议、第三方计划与记录 |
| 2026-12-29 | [`threads/2026-12-29.md`](threads/2026-12-29.md) | 多台电脑一起开发：角色记下在哪台电脑，各写各的文件 |
| 2026-12-29-mac | [`threads/2026-12-29-mac.md`](threads/2026-12-29-mac.md) | Intel Mac [开发环境](threads/2026-12-29-mac.md#mac-python-3143)、[对话和窗口识别](threads/2026-12-29-mac.md#mac-conversation-probe)、[系统 Python](threads/2026-12-29-mac.md#mac-system-python)、[三端联调](threads/2026-12-29-mac.md#hello-world-done-mac)和[自动回车](threads/2026-12-29-mac.md#vscode-enter-ready-mac) |
| 2026-12-30 | [`threads/2026-12-30.md`](threads/2026-12-30.md) | mac 分支已合并，Windows 接上共用的等候规则 |
| 2026-12-30-mac | [`threads/2026-12-30-mac.md`](threads/2026-12-30-mac.md) | 合入 win-idle 后 Mac 三端实发复测 |
