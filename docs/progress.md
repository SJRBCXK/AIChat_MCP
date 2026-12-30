<!-- aichat:generated -->

# 进度表

> 由工具从各方计划和往来帖汇总，不要手改；要改就改计划。合并时有冲突，随便留一边，下次会重新生成。

**等你 1 件** · 各方在办 4 件 · 没开始 1 件 · 暂停 2 件 · 做完 41 件 · 取消 3 件

## 等你处理

| 编号 | 事项 | 要你做什么 |
| --- | --- | --- |
| [B29](backend/backend_plan.md#b29) | 投递流程、软件适配、系统层分开，先修侧栏记错窗口 | 第 1 步窗口记错已修；第 2 步送到才更新登记，核对通过；第 3 步软件操作已拆到 `adapter.py`，第三方复验通过，Windows 真机通过；第 4 步 Mac 已接入并实发通过，在 Windows 上核对过；两处 Windows 风险已修，流程已收成一份，第三方复验通过，Windows 真机通过；Mac 已删旧入口，Windows 也清掉过渡代码、修了两处剪贴板边界，第三方复验通过，Windows 最后一轮真机通过；等用户提交，Mac 只测不改，通过就结项 |

## 各方在办

| 编号 | 事项 | 轮到 | 状态 | 进度／下一步 |
| --- | --- | --- | --- | --- |
| [B26](backend/backend_plan.md#b26) | 几台电脑一起开发：角色记下在哪台电脑，各写各的文件 | 前端 | 👀 待验收 | 后端代码和测试已写好，第三方查漏已处理，等前端查漏；`CLAUDE.md` 和 `.gitattributes` 已定稿；Mac 的三个角色已加，`mac` 分支已合并 |
| [F07](frontend/frontend_plan.md#f07) | B29 修复粘贴前换板与按键报错，统一桌面输入流程 | 后端 | 👀 待验收 | 读板后重查目标和前台，197 项通过，27 项需 Mac，等后端复核 |
| [FM04](frontend_mac/frontend_mac_plan.md#fm04) | 核对 Mac 上 VS Code 三家输入框与目标会话的对应关系 | 前端-Mac | 🔨 进行中 | 三个已登记会话实测相符，待验跨会话切换、同名与空白页对照 |
| [FM12](frontend_mac/frontend_mac_plan.md#fm12) | 拆分宿主窗口定位与聊天软件交互，明确登记更新时机 | 前端 | 👀 待验收 | Mac 已直接提供 InputSession，主力电脑可清理公共兼容分支 |

## 接下来

| 编号 | 事项 | 轮到 |
| --- | --- | --- |
| [RM01](reviewer_mac/reviewer_mac_plan.md#rm01) | 补全 `CLAUDE.md` 里的待填项，用户定稿 | 第三方-Mac |

## 暂停的

| 编号 | 事项 | 进度／下一步 |
| --- | --- | --- |
| [B05](backend/backend_plan.md#b05) | `cli` 送法：用命令行接着对方的会话发 | Windows 已通过，还差 Mac；用户的 Mac 上什么都没装，以后有合适的 Mac 再测 |
| [F02](frontend/frontend_plan.md#f02) | macOS 桌面投递（承接 B07） | 第一节复验通过，快捷键配置已核对。待重启后正常投递时验证侧栏，Mac 真机已验 0/9 |

## 最近做完

| 编号 | 事项 | 完成日期 |
| --- | --- | --- |
| [FM13](frontend_mac/frontend_mac_plan.md#fm13) | 原样借还 UTF-8 纯文本与 HTML 双格式剪贴板 | 2026-12-30 |
| [FM10](frontend_mac/frontend_mac_plan.md#fm10) | 重载后三端双向通知与剪贴板归还实机复核 | 2026-12-30 |
| [R01](reviewer/reviewer_plan.md#r01) | 架构图标注六层和新分工 | 2026-12-30 |
| [F06](frontend/frontend_plan.md#f06) | B29 第 3 步，拆分窗口选择、软件操作和输入框读回 | 2026-12-30 |
| [F05](frontend/frontend_plan.md#f05) | B29 第 2 步，桌面投递核验后才记住窗口 | 2026-12-30 |

## 没结束的讨论

| 主题 | 最后一帖 | 日期 |
| --- | --- | --- |
| 多窗口定位回归与宿主、软件适配重构 | [后端 · 交付](collab/threads/2026-12-30.md#final-to-mac) | 2026-12-30 |
| 合入 win-idle 后 Mac 三端实发复测 | [前端-Mac · 交付](collab/threads/2026-12-30-mac.md#mac-first-fixes-ready-mac) | 2026-12-30 |
| FM10 重启后验证 Codex 与 Antigravity 双向通知 | [前端-Mac · 复验待修](collab/threads/2026-12-29-mac.md#reload-result-mac) | 2026-12-29 |
| 请第三方-Mac 独立核查全项目代码及 Mac VS Code 交付范围 | [第三方-Mac · 通知](collab/threads/2026-12-29-mac.md#mac-review-notify-blocked-mac) | 2026-12-29 |
| 先跑通 Mac 上的 VS Code 三家扩展，从项目标题识别开始 | [前端-Mac · 交付](collab/threads/2026-12-29-mac.md#activity-policy-ready-mac) | 2026-12-29 |
| 多台电脑一起开发：角色记下在哪台电脑，各写各的文件 | [后端-Mac · 提议](collab/threads/2026-12-29-mac.md#backend-role-docs-mac) | 2026-12-29 |
| Mac 端九种登记位置和接手说明 | [前端 · 交付](collab/threads/2026-12-29-mac.md#mac-system-python) | 2026-12-29 |
