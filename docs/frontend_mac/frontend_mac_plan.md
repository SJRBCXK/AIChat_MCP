# AIChat_MCP 前端-Mac 计划

> 前端-Mac 维护。执行记录见[索引](frontend_mac_log/README.md)，讨论见[往来帖](../collab/threads.md)。
> 一张主表按「提出」日期往下接，新事项只加在末尾，做完不挪位置；编号稳定不重用；「排期」是各方计划共用的执行顺序，没排期的写「—」。「负责方」是对这件事负责的人，「轮到」是现在该动手的人，写角色名或「用户」；「进度／下一步」用一句话写清接下来要做什么，[进度表](../progress.md)会原样给用户看；「完成日期」写全年月日。长内容放「详情」，完成后原文归档到当日执行记录。

**当前状态（2026-12-30）**　承接 [F02](../frontend/frontend_plan.md#f02) 的桌面投递。[FM12](#fm12) 已完成公共流程接线、登记占用核对及[上一版三段实发](frontend_mac_log/2026-12-30.md#fm13-live)。[FM13](#fm13) 双格式剪贴板直接借还已通过[独立复验](../collab/threads/2026-12-30-mac.md#fm12-fm13-review-pass-mac)。合入 `ef33ee8` 后 Mac [直接返回统一输入对象](frontend_mac_log/2026-12-30.md#fm12-one-flow)，旧入口已删除。临时副本移除公共兼容代码后 Mac 与等候回归通过。

**下一项**　按[交付帖](../collab/threads/2026-12-30-mac.md#one-flow-mac-ready-mac)由主力电脑清理公共过渡分支，核对两种 Windows 读回风险。Mac 常驻服务重启后可复验新版三端实发。Apple Silicon、远程输入、长按、锁屏和全屏放映仍待实测。[FM04](#fm04) 继续验证同名与不同会话切换、空白页残留标记。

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
| FM12 | 12-30 17:47 | 拆分宿主窗口定位与聊天软件交互，明确登记更新时机 | 前端-Mac | 前端 | 👀 待验收 | — | — | Mac 已直接提供 InputSession，主力电脑可清理公共兼容分支 | [方案](#fm12) · [确认](../collab/threads/2026-12-30-mac.md#mac-guarded-go-mac) · [记录](frontend_mac_log/2026-12-30.md#fm12-adapt) · [实发](frontend_mac_log/2026-12-30.md#fm12-live) · [交付](../collab/threads/2026-12-30-mac.md#mac-guarded-ready-mac) · [补修](../collab/threads/2026-12-30-mac.md#mac-popup-claim-mac) · [重启复测](frontend_mac_log/2026-12-30.md#fm13-live) · [统一输入](frontend_mac_log/2026-12-30.md#fm12-one-flow) |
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

**分工与顺序** 用户 12-30 定，[Windows 主力电脑主导重构，Mac 后接入](../collab/threads/2026-12-30-mac.md#win-leads-adapters-mac)。Windows 已交付前三步。用户[确认](../collab/threads/2026-12-30-mac.md#mac-guarded-go-mac)在 Mac 本地接入第 4 步并修复共用占用核对。

**实际接口**　`addresses.locate()` 只找窗口，`adapter.prepare()` 取得实际落点，`adapter.target_window()` 在同一份登记上核对收件人和占用。Mac 通过 `guarded_input()` 和 `read_input()` 接入 `chatbox`，每轮共用一份剪贴板借用。记账后由 `addresses.remember()` 核对并更新稳定侧栏的编号。独立窗每次按登记与标题核验，不刷新编号。旧 `paste_verified()` 等验收后再清理。详见[交付帖](../collab/threads/2026-12-30-mac.md#mac-guarded-ready-mac)。

#### 为什么先拆窗口定位

[PR #5 合并后的旧定位](frontend_mac_log/2026-12-30.md#fm10-pr5)在投递前就把猜到的窗口写回了地址簿。标题只能说明窗口当前显示什么，配置了聚焦命令只能说明有一种操作手段，两者都无法证明哪个是主窗口。即使稍后会话核验拦下了投递，下一条通知仍可能沿用错误登记。

例如 Claude 独立窗 11 被拖回主窗 12，同时还有文件弹窗 41。12 正显示 Claude 的会话名。旧标题与 12 相符，只说明对话可能在 12。只要 12 仍属于原项目、未被其他有效独占登记占用，两个侧栏就应优先核对 12。若无法判明归属，停止并保留原登记，不能把剩下的 41 当作主窗。

#### 各层决定什么

| 谁负责 | 输入和输出 | 边界 |
| --- | --- | --- |
| 路由与地址簿，后端 | `delivery` 和 `router` 按登记选通道。`addresses` 提供目标与占用信息，负责登记的读写 | 不根据命令名、按键或页面结构判断窗口身份。CLI 和原生会话消息不走窗口适配 |
| 宿主窗口规则，前端 | `hosts` 根据项目、位置要求、当前窗口列表和已有占用，给出候选、依据和冲突原因 | VS Code 区分主窗、独立窗及未知窗口。桌面应用有自己的窗口规则。只读判断，不切窗、不写盘 |
| 聊天软件交互，两端前端 | 按宿主、位置能力和平台选择操作，核对实际窗口、会话、输入框归属及焦点，返回核验结果 | 共享能复用的操作，按需增加专有步骤。将命令、链接、标签和控件特征留在 `agents/`、`hosts/` |
| 通用投递与等待，前端 | `chatbox` 约束何时可写入、可回车和如何记账。`idle` 和 `waiting` 继续决定等候与退让 | 已可能粘贴的通知不重试、不换通道。默认只预填。不得用搜索或命令面板的回车判定通知已发 |
| 平台实现，两端前端 | `system`、`windows/`、`macos/` 提供窗口、键鼠、控件和剪贴板操作 | 保留各系统的最后一刻复核、版本检查和归还机制，原生引用不跨采样保存 |

**引入适配的尺度** 先在现有模块中分开判断和操作。同一套操作能靠 JSON 配置覆盖时直接复用。只有操作顺序或核验方法不同才新增实现。宿主规则只接收普通数据，避免 `hosts` 反向导入 `addresses`，也避免 `addresses` 依赖 `chatbox`。新增模块或改名时由第三方同步架构图，核对[架构测试](../../tests/test_architecture.py)和[路由测试](../../tests/test_router.py)。

#### 原提议的内部接口与调用顺序

1. **只读选择。** `hosts.select_window(target, windows, claims)` 返回候选窗口、依据及状态。状态区分「可核验」「仅供唤起」「有冲突」「找不到」。登记、自检和通知复用判定。自检只报告可定位程度，不触发打开、复制和写回。建联遇到多个候选仍由用户选择。
2. **等待后重新确认。** `chatbox` 沿用桌面锁及 `wait_idle()`。拿到操作机会后重新取窗口列表和登记。若收件会话、位置或自动回车授权已变，停止本次操作。旧窗口编号失效时，重新选择并验证。唤起用的窗口只能用于定位，实际写入前必须确认最终目标。
3. **按现有方式核验和投递。** 初期保留 Mac 的 `paste_verified()` 和 Windows 的现有操作顺序。后续让两条路径分别返回最终窗口、位置与会话是否核实、是否可能已粘贴、读回及回车状态、剪贴板归还结果。仅在平台操作内部检查草稿和完整通知，结果中不携带消息或草稿。每次真实粘贴和发送前仍要现场复核。
4. **记账和更新登记分开。** 先按实际投递结果记账一次。仅成功读回且目标核验完整、窗口归属稳定的投递允许刷新窗口编号。临时借用、核验失败、回车结果不明均保留旧登记。建议由 `addresses.remember_verified(original, target)` 在同一次项目写锁内重读、比较原登记并核对其他角色占用，仅更新获准的窗口字段。若用户已重新建联或出现冲突就跳过。写回失败单独提示，不能触发再次粘贴或回车。

**窗口依据的优先级**

- 确认窗口还属于对应宿主和项目。其他角色仍在线的真实独占窗口不能给侧栏使用，即使只列出这一扇。仅凭窗口数量、标题或 `command` 不得解除独占。
- 已登记的有效主窗优先于由消失的弹窗标题推测出的占用。编号也可能被复用，仍须核对项目、窗口类型与目标会话。若只剩标题推断且无法区分主窗和弹窗，宁可暂停并说明原因。
- 主窗重启换号时，允许验证有充分依据的候选。Claude 临时回到主窗不会把主窗改记成独立窗。Mac 仍只支持已验证的三种位置，Claude 标签页不能借用独立窗的授权。

#### 两端保留的差异

| 位置 | 现有操作应保留 | 验收要点 |
| --- | --- | --- |
| Mac 侧栏 M3、M5 | Codex 复制深度链接，Antigravity 等目标内页就绪并复制会话编号 | 粘贴前、自动回车前各核对一次。错号、重复候选、草稿、附件、失焦均停 |
| Mac 独立窗 M2 | Claude Code 核对弹窗标题、内页会话参数、会话按钮与输入框 | 不能用主窗同名标签代替弹窗，不靠命令面板判定身份 |
| Windows VS Code | 继续使用已验证的项目激活、链接、聚焦命令、标题及剪贴板读回流程 | 链接可能改变最终窗口。只保存已确认的目标，保留拖回再拖出的行为 |
| Windows 桌面应用 | 按现有能力选择链接、唤起或名称搜索 | 按名称搜索存在重名限制。搜索框中的文字和回车不得算作通知。Mac 暂不扩展桌面应用 |

#### 分步交付与验收

| 顺序 | 交付范围 | 通过条件 |
| --- | --- | --- |
| 1 | 后端先补失败用例，修正 `seek()` 对真实独占与标题推断的区分。前端核对自检 | 原双窗、重启换号、拖回再拖出、另有文件弹窗、仅列出独占窗均能选对或明确停止。交换窗口枚举顺序和先收通知的一方，结果不变 |
| 2 | 后端与两端前端共同确认只读候选和最终写回接口。保留旧调用入口，逐个迁移 | 等待中换窗、并发重新建联、临时窗口、错会话、写回失败均不污染登记。独立验证只预填、自动回车、用户打断及归还失败，已有通知不重复 |
| 3 | 逐项提取宿主规则与软件交互。先处理 VS Code，桌面应用另验 | 同一模拟输入下比较两端投递结果、次数与剪贴板。增加能复用现有操作的新位置时，路由和队列不改。全套测试、类型检查、架构图和打包检查通过 |
| 4 | 两端分别实机验收，第三方复验 | 用户同意实发后，Mac 重启复核 M2、M5、M3，Windows 复核原有插件和桌面位置。每段一次，核对收件回执、队列和剪贴板。未验的平台单列 |

前三步的 Windows 实测见[主力电脑交付](../collab/threads/2026-12-30.md#adapters-to-mac)。Mac 已完成[第 4 步接线与模拟](frontend_mac_log/2026-12-30.md#fm12-adapt)，[新版常驻服务重启换号实发](frontend_mac_log/2026-12-30.md#fm12-live)通过。[第三方-Mac 复验](../collab/threads/2026-12-30-mac.md#fm12-fm13-review-pass-mac)后又修复了[独立窗最后一次列窗时被侧栏占用](frontend_mac_log/2026-12-30.md#fm12-last-claim)的情况。[补修后重启实发](frontend_mac_log/2026-12-30.md#fm13-live)已通过。迁移期旧地址簿无需转换，单次通知只执行一条路径。

主力电脑已[核对上述交付](../collab/threads/2026-12-30.md#mac-step4-checked)，修复原先两项 Windows 风险并[交回统一流程](../collab/threads/2026-12-30.md#one-flow-to-mac)。Mac 已按[确认帖](../collab/threads/2026-12-30.md#one-flow-go)第 4 处完成[直连和旧用例迁移](frontend_mac_log/2026-12-30.md#fm12-one-flow)，待主力电脑[清理公共兼容代码](../collab/threads/2026-12-30-mac.md#one-flow-mac-ready-mac)。

<a id="fm13"></a>

### FM13 · 原样借还 UTF-8 纯文本与 HTML 双格式剪贴板

已完成。见[执行记录](frontend_mac_log/2026-12-30.md#fm13-html-pair)、[结项帖](../collab/threads/2026-12-30-mac.md#html-pair-done-mac)及[重启后三端实发](frontend_mac_log/2026-12-30.md#fm13-live)。
