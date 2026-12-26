# 前后端往来（索引）

> 前端、后端（以及涉及两边的项目级事项）的讨论、通知、确认和交付。帖子格式和分工见根目录 [`CLAUDE.md`](../../CLAUDE.md#7-各方之间) 第 7 节。

## 怎么用

- **发帖**：追加到 `threads/YYYY-MM-DD.md` 末尾，日期按帖子标题里的日期。当天还没有文件时，由第一个发帖方新建，开头写 `# YYYY-MM-DD 前后端往来` 和一行「格式见 `CLAUDE.md` 第 7 节」，并在下面「按天的文件」加一行。
- **第三方审查**：前后端关于审查的讨论、排期、确认和交付也写在当天的帖子里。给第三方的正式回复放在 [审查归档目录](../reviews/README.md)，往来帖可链接报告和回复。
- **续卷**：单个文件超过 3000 行，当天后面的帖子写进 `YYYY-MM-DD-2.md`（再满就 `-3`），同样登记。
- **主题**：主题号跨天沿用。发起方发提议帖时在「进行中的主题」加一行；状态变了由发帖方顺手改；主题做完，发最后一帖的一方把这行挪到「已结束的主题」，补上结束日期和末帖链接。
- **开工时**：读本索引和最近一天的文件；追溯某个主题，从首帖链接进去。

## 进行中的主题

| 主题号 | 说明 | 状态 | 首帖 |
| --- | --- | --- | --- |
| `2026-12-24-simplify` | 协作工具简化：五个 MCP 工具加一套协作文档模板 | 用户定保留 MCP；`init`、`new`、`check` [已交付](threads/2026-12-24.md#simplify-delivery)，`register`、`notify` [代码写完](threads/2026-12-24.md#notify-code)，待实机测试 | [后端提议](threads/2026-12-24.md#simplify-proposal) |
| `2026-12-24-release-hardening` | 安全边界加固、MCP 插件合规与 GitHub 开源发布分工（后端逻辑 + 第三方注释／校验／发布） | 第三方复验与注释润色[已通过](threads/2026-12-24.md#hardening-verify-pass)；`CLAUDE.md` 用户 12-25 已定稿；待本机安装完成三端真实 MCP 互发验收 | [第三方提议](threads/2026-12-24.md#release-hardening) |
| `2026-12-24-system-channel-matrix` | 跨平台（macOS／Linux）与投递方法（`vscode`／`desktop`／`cli`）组合架构、存储选型与兼容性规划 | 用户 12-24 定先只做 `cli`（B05），B06／B07 已暂停；后端 `cli`（含 `agy`）8 项修复已由第三方[验收通过并同步 README](threads/2026-12-24.md#cli-review-pass)；待用户决定装进三端试用或推进 B04 | [第三方提议](threads/2026-12-24.md#system-channel-matrix) |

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

## 按天的文件

| 日期 | 文件 | 说明 |
| --- | --- | --- |
| 2026-12-04 | [`threads/2026-12-04.md`](threads/2026-12-04.md) | 协作初始化模板细化（A07） |
| 2026-12-24 | [`threads/2026-12-24.md`](threads/2026-12-24.md) | 协作工具简化提议 |
| 2026-12-25 | [`threads/2026-12-25.md`](threads/2026-12-25.md) | 同一模型的多个长期窗口怎么协作 |
| 2026-12-26 | [`threads/2026-12-26.md`](threads/2026-12-26.md) | 帖子类型固定，下一步按角色分条 |
