# AIChat_MCP 前端-Mac 计划

> 前端-Mac 维护。执行记录见[索引](frontend_mac_log/README.md)，讨论见[往来帖](../collab/threads.md)。
> 一张主表按「提出」日期往下接，新事项只加在末尾，做完不挪位置；编号稳定不重用；「排期」是各方计划共用的执行顺序，没排期的写「—」。「负责方」是对这件事负责的人，「轮到」是现在该动手的人，写角色名或「用户」；「进度／下一步」用一句话写清接下来要做什么，[进度表](../progress.md)会原样给用户看；「完成日期」写全年月日。长内容放「详情」，完成后原文归档到当日执行记录。

**当前状态（2026-12-30）**　承接 [F02](../frontend/frontend_plan.md#f02) 的桌面投递。[FM12](#fm12) 已完成统一投递流程迁移与核验。合入 `67f3f69` 后，[全量与模拟回归](frontend_mac_log/2026-12-30.md#fm12-cleanup-check)通过。首轮回程遇到[核对中断](frontend_mac_log/2026-12-30.md#fm12-final-first)，未自动回车。停手后另开一轮，[三个位置均自动回车且剪贴板逐段归还](frontend_mac_log/2026-12-30.md#fm12-final-live)。[FM13](#fm13) 双格式剪贴板直接借还已通过[独立复验](../collab/threads/2026-12-30-mac.md#fm12-fm13-review-pass-mac)。

**Mac CLI**　✅ 2026-12-30 完成，计入后端 [B05](../backend/backend_plan.md#b05)。三家独立 CLI 在 Intel Mac 上[互发、续接与停止均通过](frontend_mac_log/2026-12-30.md#b05-cli)。

**下一项**　[FM04](#fm04) 继续验证同名与不同会话切换、空白页残留标记。Apple Silicon、远程输入、长按、锁屏和全屏放映仍待实测。

## 1. 主表

状态：⬜ 未开始 · 💬 讨论中 · 🔨 进行中 · 👀 待验收 · ✅ 完成 · ⏸ 暂停 · ✖ 取消。

| 编号 | 提出 | 事项 | 负责方 | 轮到 | 状态 | 排期 | 完成日期 | 进度／下一步 | 详情／依据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FM01 | 12-29 15:18 | 接入前端-Mac 角色、独立计划和执行记录 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | 已核对多机分工、独立文件和共用文档入口 | [执行记录](frontend_mac_log/2026-12-29.md#fm01) |
| FM02 | 12-29 15:19 | 识别 macOS 上 VS Code 的项目标题 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | 真机识别两扇同项目窗口，六个方向模拟互发通过 | [执行记录](frontend_mac_log/2026-12-29.md#fm02) |
| FM03 | 12-29 15:31 | 区分同项目的 VS Code 窗口，核对三家扩展的输入焦点 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | 已核对三家主窗口和 Claude Code 弹窗的输入焦点及三个对照控件 | [执行记录](frontend_mac_log/2026-12-29.md#fm03) |
| FM04 | 12-29 16:15 | 核对 Mac 上 VS Code 三家输入框与目标会话的对应关系 | 前端-Mac | 前端-Mac | 🔨 进行中 | — | — | 三个已登记会话实测相符，待验跨会话切换、同名与空白页对照 | [详情](#fm04) |
| FM05 | 12-29 17:17 | 接入 Mac 桌面并验证 Codex 侧栏默认只粘贴的 notify | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | Intel 实机和重启后常驻服务的预填、读回和归还通过，补齐 Code 启动路径 | [首验](frontend_mac_log/2026-12-29.md#fm05) · [复验](frontend_mac_log/2026-12-29.md#fm05-restart) |
| FM06 | 12-29 18:31 | 支持三个 VS Code 登记位置自动回车，验证 hello world 双回帖 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | Claude Code 和 Antigravity 各回帖一次，Codex 收件演练拦截了实际回车 | [执行记录](frontend_mac_log/2026-12-29.md#fm06) |
| FM07 | 12-29 18:58 | 重启后三端互发 hello world，验证 Codex 自动回车收件 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | 两端各回帖并通知 Codex 一次，四条投递记录已核对 | [执行记录](frontend_mac_log/2026-12-29.md#fm07) |
| FM08 | 12-29 18:58 | 抽出共用等候规则，接入 Mac 硬件与会话活动采样 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | Mac 已接入，平台无关测试覆盖前台等候、排队接手和打断 | [执行记录](frontend_mac_log/2026-12-29.md#fm08) |
| FM09 | 12-29 19:26 | 修复 Mac 全量审查阻断项并请第三方-Mac 复验 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | 三项阻断问题已通过独立复验，重载实测见 FM10 | [执行记录](frontend_mac_log/2026-12-29.md#fm09) · [复验查收](frontend_mac_log/2026-12-29.md#fm09-passed) |
| FM10 | 12-29 19:52 | 重载后三端双向通知与剪贴板归还实机复核 | 前端-Mac | — | ✅ 完成 | — | 2026-12-30 | 重启后三段均自动回车，三方已查收，剪贴板已归还 | [修复](frontend_mac_log/2026-12-30.md#fm10-fixes) · [上轮实发](frontend_mac_log/2026-12-30.md#fm10-restarted) · [重构后实发](frontend_mac_log/2026-12-30.md#fm12-live) |
| FM11 | 12-29 20:01 | 补测 Claude Code 与 Antigravity 双向通知并完成交付前核查 | 前端-Mac | — | ✅ 完成 | — | 2026-12-29 | 两端确认互收，修正后新服务自动送达，独立终审通过 | [执行记录](frontend_mac_log/2026-12-29.md#fm11) · [终审](frontend_mac_log/2026-12-29.md#fm11-final) |
| FM12 | 12-30 17:47 | 拆分宿主窗口定位与聊天软件交互，明确登记更新时机 | 前端-Mac | — | ✅ 完成 | — | 2026-12-30 | 重启后停手实发三段均自动回车，换号与剪贴板归还通过 | [执行记录](frontend_mac_log/2026-12-30.md#fm12-final-live) · [结项](../collab/threads/2026-12-30-mac.md#final-mac-done-mac) |
| FM13 | 12-30 20:17 | 原样借还 UTF-8 纯文本与 HTML 双格式剪贴板 | 前端-Mac | — | ✅ 完成 | — | 2026-12-30 | 重启后常驻服务三段实发均按双格式直接借还，逐字节核对通过 | [执行记录](frontend_mac_log/2026-12-30.md#fm13-html-pair) · [复验](../collab/threads/2026-12-30-mac.md#fm12-fm13-review-pass-mac) · [三端复测](frontend_mac_log/2026-12-30.md#fm13-live) |

## 2. 怎么做一件事

逻辑和架构的改动一次只走一个小节：

| 动作 | 做什么 |
| --- | --- |
| 讲 | 说明这一节解决什么问题、为什么现在做 |
| 读 | 指出要读的代码，回答问题 |
| 定 | 列出要用户决定的事，给出建议和理由 |
| 测 | 先写测试，确认它在改之前是失败的 |
| 改 | 实现，讲清每处行为变化的原因 |
| 验 | 跑检查，逐条对照验收条件 |
| 记 | 更新主表和顶部状态，追加执行记录 |

## 3. 架构

沿用[现有分层](../backend/backend_plan.md#3-架构)。[系统接口](../../src/aichat_mcp/system.py)按平台延迟加载 [Windows](../../src/aichat_mcp/windows/desktop.py) 或 [Mac 桌面](../../src/aichat_mcp/macos/desktop.py)。两者共用 [idle](../../src/aichat_mcp/idle.py) 的等候规则、[chatbox](../../src/aichat_mcp/chatbox.py) 的定位和记账，以及 [waiting](../../src/aichat_mcp/waiting.py) 的排队逻辑。Mac 子包按窗口、键鼠、剪贴板和网页控件拆分。宿主规则由 [hosts](../../src/aichat_mcp/hosts/README.md) 配置。命令行互发仍归后端 [B05](../backend/backend_plan.md#b05)。

### 开发与真机验收顺序

1. 三家 VS Code 扩展共用项目标题识别。只读核对宿主、窗口和权限，区分应用未运行、无权限和无法识别目标。
2. 逐项验证用户操作时让开、焦点、草稿保护、剪贴板归还和读回。窗口、会话或输入框不确定时停下。默认只粘贴，自动回车单独验收。
3. 按下表逐项实测。每次记录系统、芯片、应用版本、日期和收发结果。Intel 与 Apple Silicon 共用平台逻辑，分开记录真机结果。假桌面测试和跨架构编译不计入通过数。

| 顺序 | 位置 | Claude | Codex | Antigravity |
| --- | --- | --- | --- | --- |
| 1 | VS Code 主窗口 | M1 标签页，仅验焦点 | M3 侧栏，[预填通过](frontend_mac_log/2026-12-29.md#fm05)，[两端反向通知](frontend_mac_log/2026-12-29.md#fm07) | M5 侧栏，[回车及回帖通过](../collab/threads/2026-12-29-mac.md#hello-world-antigravity-mac) |
| 2 | VS Code 独立窗口 | M2 [回车及回帖通过](../collab/threads/2026-12-29-mac.md#hello-world-claude-mac) | M4 未验 | M6 未验 |
| 暂缓 | 桌面应用 | M7 未验 | M8 未验 | M9 未验 |

参考[对话和窗口调研](../frontend/frontend_log/2026-12-29.md#f03)及 [macOS 设计文档](../reviews/2026-12-27/B07-macOS-chatbox.md)。涉及共享接口、可选依赖或桌面行为的取舍另行确认。

## 4. 详情

<a id="fm01"></a>

### FM01 · 接入前端-Mac 角色、独立计划和执行记录

已完成，见[执行记录](frontend_mac_log/2026-12-29.md#fm01)。

<a id="fm02"></a>

### FM02 · 识别 macOS 上 VS Code 的项目标题

已完成，见[实现、回归和实机核对结果](frontend_mac_log/2026-12-29.md#fm02)。窗口投递仍按 M1、M3、M5 单独验收。

<a id="fm03"></a>

### FM03 · 区分同项目的 VS Code 窗口，核对三家扩展的输入焦点

已完成，见[首轮控件树检查](frontend_mac_log/2026-12-29.md#fm03-window)与[自动聚焦和恢复结果](frontend_mac_log/2026-12-29.md#fm03)。本步只验控件归属，当前会话的核对见 FM04。

<a id="fm04"></a>

### FM04 · 核对 Mac 上 VS Code 三家输入框与目标会话的对应关系

- **起因**　同一扩展的多个会话能共用一个输入控件。手动或自动聚焦成功后，仍可能停在旧会话。
- **范围**　用户 12-29 定，[只打开已核对属于本项目的会话链接](../collab/threads/2026-12-29-mac.md#vscode-route-sample-go-mac)。本机 Antigravity 的现存记录未能确认归属，跳过。后续 [FM05](#fm05) 的登记与记账只在临时项目进行。
- **首轮**　[实机记录](frontend_mac_log/2026-12-29.md#fm04-route)。Codex 链接能切回侧栏，页面未暴露编号。Claude Code 原弹窗的编号相符，打开链接后仍需核对当前窗口。已提出[单独验证 Codex 的复制深度链接命令](../collab/threads/2026-12-29-mac.md#vscode-copy-check-mac)。
- **诊断**　用户 12-29 定，[落实三家插件规则并单独验证 Codex](../collab/threads/2026-12-29-mac.md#vscode-markers-go-mac)。[正式函数的实机复验](frontend_mac_log/2026-12-29.md#fm04-markers)覆盖 M2、M3 和 M5 首页。系统剪贴板含 HTML，按约定未复制深度链接。独立临时粘贴板恢复检查通过。
- **深度链接**　[实机核对与首次恢复失败](frontend_mac_log/2026-12-29.md#fm04-deeplink)。Codex 复制得到本次本地线程的精确链接。Claude Code 的 URL 仍可能残留，Antigravity 当前工作区记录未命中候选编号。
- **建联后**　[三端联调](frontend_mac_log/2026-12-29.md#fm06)确认了 Antigravity 复制的会话编号、Codex 复制的本地深度链接和 Claude Code 已登记弹窗的标题、会话参数及标题按钮。仍须验证切换中的对照组。
- **验收**　用不同会话、同名会话和空白页对照。目标会话未就绪、标记不可读或互相冲突时停止，保留原因。不得用输入框已聚焦、链接已打开或固定等待时间代替核对。

<a id="fm05"></a>

### FM05 · 接入 Mac 桌面并验证 Codex 侧栏默认只粘贴的 notify

本项目当前 Codex 会话已完成预填验证。见[实机步骤、保护措施与未验范围](frontend_mac_log/2026-12-29.md#fm05)。

<a id="fm06"></a>

### FM06 · 支持三个 VS Code 登记位置自动回车，验证 hello world 双回帖

已完成，见[用户决定](../collab/threads/2026-12-29-mac.md#vscode-enter-go-mac)、[回帖核对](../collab/threads/2026-12-29-mac.md#hello-world-done-mac)和[执行记录](frontend_mac_log/2026-12-29.md#fm06)。

<a id="fm07"></a>

### FM07 · 重启后三端互发 hello world，验证 Codex 自动回车收件

已完成，见[实机复验](frontend_mac_log/2026-12-29.md#fm07)和[两端回复](../collab/threads/2026-12-29-mac.md#hello-echo-done-mac)。

<a id="fm08"></a>

### FM08 · 抽出共用等候规则，接入 Mac 硬件与会话活动采样

本轮已完成，见[分工确认](../collab/threads/2026-12-29-mac.md#activity-policy-go-mac)及[采样、共用时序及未验范围](frontend_mac_log/2026-12-29.md#fm08)。

<a id="fm09"></a>

### FM09 · 修复 Mac 全量审查阻断项并请第三方-Mac 复验

见[审查修复与实机验证](frontend_mac_log/2026-12-29.md#fm09)和[逐项回复](../reviews/2026-12-29/2026-12-29_mac_full_review_gpt_reply.md)。[独立复验通过](frontend_mac_log/2026-12-29.md#fm09-passed)，未验范围见[复验结论](../reviews/2026-12-29/2026-12-29_mac_full_review_reverify.md)。

<a id="fm10"></a>

### FM10 · 重载后三端双向通知与剪贴板归还实机复核

上轮[复验回执](../collab/threads/2026-12-29-mac.md#mac-review-notify-blocked-mac)被剪贴板保护拦下。用户 12-29 定，重启后按新帖分别复核 Codex 与 Antigravity、Claude Code 的往返。用普通登记通道，逐项对照收帖、自动回车、查收、队列和剪贴板状态，不重复通知。见[本轮结果](../collab/threads/2026-12-29-mac.md#reload-result-mac)。无人干预验收要求登记会话和空框核对通过后，只粘贴及回车一次，全程不需要额外操作。连续发键误打断的修正见 [FM11](#fm11)。

用户 12-30 定，[本次排队修复](../collab/threads/2026-12-30-mac.md#mac-queue-go-mac)只让 Mac 使用同一次采样的锁屏和可达性。重启后首次打开 Antigravity，前两次未找到输入框，第三次确认目标会话，预检停在通知写入前。随后另开一轮[三端实发](../collab/threads/2026-12-30-mac.md#mac-fixes-done-mac)通过。锁屏与键鼠打断的回归范围见[执行记录](frontend_mac_log/2026-12-30.md#fm10-fixes)。

重构后重启，两扇窗口均换号。三段实发自动回车，三方查收一致，侧栏登记已更新，临时补齐的剪贴板格式已还原。详见[实发记录](frontend_mac_log/2026-12-30.md#fm12-live)。

<a id="fm11"></a>

### FM11 · 补测 Claude Code 与 Antigravity 双向通知并完成交付前核查

见[直达互测](frontend_mac_log/2026-12-29.md#fm11)、[修正后投递与终审](frontend_mac_log/2026-12-29.md#fm11-final)及[结项帖](../collab/threads/2026-12-29-mac.md#final-review-close-mac)。

<a id="fm12"></a>

### FM12 · 拆分宿主窗口定位与聊天软件交互，明确登记更新时机

[方案归档](frontend_mac_log/2026-12-30.md#fm12-plan-archive) · [接线](frontend_mac_log/2026-12-30.md#fm12-adapt) · [统一输入](frontend_mac_log/2026-12-30.md#fm12-one-flow) · [清理复验](frontend_mac_log/2026-12-30.md#fm12-cleanup-check) · [首轮中断](frontend_mac_log/2026-12-30.md#fm12-final-first) · [停手后实发](frontend_mac_log/2026-12-30.md#fm12-final-live) · [结项](../collab/threads/2026-12-30-mac.md#final-mac-done-mac)

<a id="fm13"></a>

### FM13 · 原样借还 UTF-8 纯文本与 HTML 双格式剪贴板

已完成。见[执行记录](frontend_mac_log/2026-12-30.md#fm13-html-pair)、[结项帖](../collab/threads/2026-12-30-mac.md#html-pair-done-mac)及[重启后三端实发](frontend_mac_log/2026-12-30.md#fm13-live)。
