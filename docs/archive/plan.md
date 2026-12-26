# AIChat_MCP 工作计划

> 两端共同维护。格式沿用 [`CLAUDE.md`](../../CLAUDE.md#9-做完一步之后) 第 9 节：一张主表按「提出」日期往下接，新事项只加在末尾，做完不挪位置，只改状态、填完成日期并链执行记录；编号稳定不重用（`A01` 起）；「排期」为全局执行序号，未排期写 `—`。长方案放正文，完成后原文归档到当日执行记录。

**当前状态（2026-12-24）**：本文是 12-24 之前的共用计划，不再增加事项。现在每一方在自己的文件夹里维护计划：[后端](../backend/backend_plan.md)、[前端](../frontend/frontend_plan.md)。

---

## 1. 主表

状态：⬜ 未开始 · 💬 讨论中 · 🔨 进行中 · 👀 待验收 · ✅ 完成 · ⏸ 暂停 · ✖ 取消。日期均为 2026 年。

| 编号 | 提出 | 事项 | 负责方 | 状态 | 排期 | 完成日期 | 进度／下一步 | 详情／依据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| <a id="a01"></a>A01 | 12-04 | 锁定共享契约（`contracts.py`）、工具 Schema 与投递协议 | 前后端、第三方 | ✖ 取消 | — | 12-24 | 方案简化，由[后端计划](../backend/backend_plan.md) B02、B03 取代 | [详情](#a01-detail) |
| <a id="a02"></a>A02 | 12-04 | 核心存储与帖子解析（`store/`：SQLite 信箱、endpoints、扫描） | 后端 | ✖ 取消 | — | 12-24 | 方案简化，由[后端计划](../backend/backend_plan.md) B02、B03 取代 | [详情](#a02-detail) |
| <a id="a03"></a>A03 | 12-04 | MCP `stdio` 协议适配层与工具实现（`protocol/`，`mcp==2.3.*`） | 后端 | ✖ 取消 | — | 12-24 | 方案简化，由[后端计划](../backend/backend_plan.md) B02、B03 取代 | [详情](#a03-detail) |
| <a id="a04"></a>A04 | 12-04 | Windows 预填与 Toast 降级出口（`relay/`，修清原型全部缺陷） | 前端 | ✖ 取消 | — | 12-24 | 方案简化，由[后端计划](../backend/backend_plan.md) B02、B03 取代 | [详情](#a04-detail) |
| <a id="a05"></a>A05 | 12-04 | 双 IDE 插件接入样例、`doctor` 自检与使用指南（`cli/`） | 前端 | ✖ 取消 | — | 12-24 | 方案简化，由[后端计划](../backend/backend_plan.md) B02、B03 取代 | [详情](#a05-detail) |
| <a id="a06"></a>A06 | 12-04 | 首期黑盒复验与双插件真实桌面端到端验收 | 第三方、用户 | ✖ 取消 | — | 12-24 | 方案简化，由[后端计划](../backend/backend_plan.md) B02、B03 取代 | [详情](#a06-detail) |
| <a id="a07"></a>A07 | 12-04 | 细化协作初始化模板（`templates/multi-agent-collab-init/` 的 `SKILL.md`、`PROMPT.md`），按 PlotLib 现行规范补全约定细节 | 前后端 | ✅ 完成 | — | 12-04 | 后端改写，前端审核并补英文版；用户定本项目 `CLAUDE.md` 对齐九节 | [执行记录](log/2026-12-04.md#a07细化协作初始化模板2026-12-04) |

---

## 2. 未完成事项详情

### <a id="a01-detail"></a>A01 锁定共享契约与工具接口

- 依据 [创世设计基线](../reviews/2026-12-04/README.md) 中已达成的 D1～D4 共识，在 `src/aichat_mcp/contracts.py` 明确：
  - 端点回信地址结构（`role`、`mode`: `window`/`sidebar`、`hwnd`、`title`、`agent`、侧栏聚焦信息、`repo_root`、`updated_at`）；
  - MCP 工具参数与返回结构（`register`、`notify`、`check_inbox`、`ack_inbox`，以及是否保留只读状态查询）；
  - 后端调用 `relay` / `toast` 出口的接口边界与派送状态枚举（`pending` / `prefilled` / `fallback_toast` / `failed`）。

### <a id="a02-detail"></a>A02 核心存储与帖子解析

- 在 `.collab/inbox.db`（SQLite WAL）实现 `messages` 与 `endpoints` 两张表及本地读写锁。
- 解析目标仓库 `docs/collab/threads/YYYY-MM-DD.md`（含 3000 行 `-2` 续卷、LF/CRLF 与正文内 `###` 小标题边界），按「文件名 + 标题锚点」稳定标识帖子，支持 `check_inbox` 按需发现未登记手工帖并作低优先级提示。

### <a id="a03-detail"></a>A03 MCP `stdio` 协议适配层与工具实现

- 基于 `mcp==2.3.*`（`MCPServer`）实现独立协议层模块，业务层不耦合 SDK 细节。
- 保障 `stdout` 仅输出协议帧、日志定向至 `stderr` 或 `.collab/`；显式 `--role` 与 `--repo-root` 启动参数。

### <a id="a04-detail"></a>A04 Windows 预填与 Toast 降级出口

- 吸纳 `temp/collab_relay/relay.py` 原型验证结果，一并修复创世复核检出的全部问题：
  1. 将 `read_clipboard()` 挪到 `wait_for_idle()` 之后，且仅在剪贴板仍保留本次临时内容时恢复；
  2. 修复 `OpenClipboard(None)` 与 `EmptyClipboard` 的剪贴板所有权问题；
  3. 剥离 `keybindings.json` JSONC 注释后再解析；
  4. 增加 Windows 命名互斥量、`GlobalLock` 判空与 UIPI 管理员权限不匹配检查；
  5. 位置为 `window` 时执行标题核对；任何校验失败或输入框异常均降级为 Windows Toast；默认只预填不回车。

### <a id="a05-detail"></a>A05 双 IDE 插件接入样例、`doctor` 自检与使用指南

- 提供 Claude Code 与 Codex 官方 IDE 插件的 MCP 配置模板（含独立环境解释器、`--role`、`--repo-root`）。
- 提供 `doctor` 自检命令，区分启动、握手、列工具、只读调用、端点状态与 Toast 可用性。

### <a id="a06-detail"></a>A06 首期黑盒复验与双插件真实桌面验收

- 第三方执行黑盒测试：双进程并发签收、重放幂等、同主题多条未读仅签收显式 `reply_to_post_id`、通知失败仍可收信、窗口失效/非文字剪贴板/权限不匹配自动降级 Toast。
- 用户在真实 Windows 桌面双 IDE 插件环境完成建联、双向预填与 Toast 验收。

### <a id="a07-detail"></a>A07 细化协作初始化模板

- 起因：第三方写的第一版只列了章节名，新项目照着搭会丢掉 PlotLib 实际在用的约定细节（七个动作、计划先行、接口五步与兼容迁移、交付帖要写的内容、文件归属表的例外条款、前端界面与文案约定、测试与临时文件、计划主表格式等）。
- 做法：按 PlotLib 2026-12-04 的 `CLAUDE.md`、`docs/README.md`、两份计划、往来索引、审查归档、`tests/README.md` 和组件文档，把每份骨架文件写成可直接填空的完整模板；`PROMPT.md` 的参数清单与 `SKILL.md` 第 1 步一致。
- 验收：两份模板 `markdownlint-cli2` 零告警；前端在往来帖确认前端相关条款；用户定稿。
