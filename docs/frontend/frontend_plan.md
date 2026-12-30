# AIChat_MCP 前端计划

> 前端维护。执行记录见[索引](frontend_log/README.md)，讨论见[往来帖](../collab/threads.md)。
> 新事项按提出时间追加，编号不重用。「负责方」管整件事，「轮到」写下一步由谁处理。「排期」沿用前后端共同的执行顺序，未排期写「—」。[进度表](../progress.md)直接显示「进度／下一步」。详情归档到当日执行记录后，主表保留链接。

**当前状态（2026-12-31）**　[F07](#f07) 已随 [B29](../collab/threads/2026-12-30.md#b29-closing) 于 12-30 结项。Windows 和 Intel Mac 的统一投递流程已通过真机验证。[F02](#f02) 的 Mac 登记位置已验 3/9。

**下一项**　[F02](#f02) 其余位置暂未排期。按 [B07](../backend/backend_plan.md#b07) 的安排，M7～M9 等有 Apple Silicon Mac 和官方登录条件后再验，先验 Claude。

## 1. 主表

状态：⬜ 未开始 · 💬 讨论中 · 🔨 进行中 · 👀 待验收 · ✅ 完成 · ⏸ 暂停 · ✖ 取消。

| 编号 | 提出 | 事项 | 负责方 | 轮到 | 状态 | 排期 | 完成日期 | 进度／下一步 | 详情／依据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F01 | 12-24 12:30 | 补全 `CLAUDE.md` 里的待填项，用户定稿 | 前端 | — | ✖ 取消 | — | 2026-12-28 | 协作说明已由用户定稿，取消重复事项 | [取消记录](frontend_log/2026-12-28.md#f02-handover) |
| F02 | 12-28 00:44 | macOS 桌面投递（承接 B07） | 前端 | 前端 | ⏸ 暂停 | — | — | Intel Mac 真机已验 3/9，VS Code 的 M2、M3、M5 通过，其余六处待验 | [详情](#f02) · [交接记录](frontend_log/2026-12-28.md#f02-handover) · [第一节](frontend_log/2026-12-28.md#f02-primary-keys) · [实测](../frontend_mac/frontend_mac_log/2026-12-30.md#fm12-final-live) |
| F03 | 12-29 11:31 | 核对 Mac 上 Codex 和 Antigravity 的对话与窗口识别方式 | 前端 | — | ✅ 完成 | — | 2026-12-29 | 只读调查完成，Antigravity 暂无已有对话可验 | [执行记录](frontend_log/2026-12-29.md#f03) |
| F04 | 12-29 12:03 | 将项目和依赖同步到系统 Python 3.14.3 | 前端 | — | ✅ 完成 | — | 2026-12-29 | 38 个依赖版本一致，已验 MCP 握手和自检 | [执行记录](frontend_log/2026-12-29.md#mac-system-python) |
| F05 | 12-30 18:50 | B29 第 2 步，桌面投递核验后才记住窗口 | 前端 | — | ✅ 完成 | — | 2026-12-30 | 后端核对通过，并发误停已在 F06 修复 | [详情](#f05) · [执行记录](frontend_log/2026-12-30.md#f05-verified-window) |
| F06 | 12-30 19:12 | B29 第 3 步，拆分窗口选择、软件操作和输入框读回 | 前端 | — | ✅ 完成 | — | 2026-12-30 | 复验和 Windows 真机通过，已交 Mac | [详情](#f06) · [执行记录](frontend_log/2026-12-30.md#f06-adapters) |
| F07 | 12-30 21:03 | B29 修复粘贴前换板与按键报错，统一桌面输入流程 | 前端 | — | ✅ 完成 | — | 2026-12-30 | 后端复核、第三方验收、Windows 和 Intel Mac 真机验证通过 | [详情](#f07) · [执行记录](frontend_log/2026-12-30.md#f07-one-flow) · [补修](frontend_log/2026-12-30.md#f07-paste-order) · [结项](frontend_log/2026-12-31.md#f07-b29-closed) |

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

模块归属见[六层架构表](../backend/backend_plan.md#3-架构)。`waiting.py` 等待桌面空闲，`hosts.py` 只读选窗，`adapter.py` 负责切换对话和聚焦。`chatbox.py` 通过 `adapter.begin_input()` 取得本轮的 `system.InputSession`。Windows 用 `KeyboardInput`，Mac 由 `guarded_input()` 直接返回输入对象，两端共用一套投递、核验和记账流程。旧兼容入口[已清理](../collab/threads/2026-12-30.md#one-flow-cleanup)。`doctor.py` 负责自检，`progress.py` 汇总各方计划和往来帖。

## 4. 详情

<a id="f01"></a>

### F01 · 补全协作说明

已取消，见[原文与取消原因](frontend_log/2026-12-28.md#f02-handover)。

<a id="f02"></a>

### F02 · macOS 桌面投递（承接 B07）

- **起因**　Windows 和 Mac 的编辑快捷键使用不同的主修饰键。公共流程使用 `primary`，Windows 映射到 Ctrl，Mac 映射到 Command。
- **已定分工**　用户 12-28 定，前端承接 [B07](../backend/backend_plan.md#b07)，由[前端-Mac](../frontend_mac/frontend_mac_plan.md)负责 Mac 实现与实测。命令行互发已在 [B05](../backend/backend_plan.md#b05) 单独结项。
- **第一节**　2026-12-28 已结项，见[实现和验证记录](frontend_log/2026-12-28.md#f02-primary-keys)。
- **环境准备**　2026-12-29 已在 Intel Mac 上配置并验证 Python 3.14.3，见[执行记录](frontend_log/2026-12-29.md#f02)。
- **实机通过**　2026-12-30，Intel Mac 上的 VS Code 已验 **3/9**。M2 为 Claude Code 独立窗口，M3 为 Codex 侧栏，M5 为 Antigravity 侧栏。重启后用户停手时，三段通知均自动回车，每段都原样归还纯文本和 HTML 剪贴板内容，见[实测记录](../frontend_mac/frontend_mac_log/2026-12-30.md#fm12-final-live)。
- **尚待实测**　按 [B07 的九种登记位置](../backend/backend_plan.md#b07)，M1、M4、M6 三个 VS Code 位置和 M7～M9 三家桌面软件尚未通过 Mac 实机验收。Apple Silicon 未验。假桌面和命令行结果不计入。技术参考见 [macOS 设计文档](../reviews/2026-12-27/B07-macOS-chatbox.md)。

<a id="f03"></a>

### F03 · 核对 Mac 上 Codex 和 Antigravity 的对话与窗口识别方式

已完成，见[执行记录](frontend_log/2026-12-29.md#f03)。窗口投递仍按 [F02](#f02) 单独验收。

<a id="f04"></a>

### F04 · 将项目和依赖同步到系统 Python 3.14.3

已完成，见[执行记录和客户端启动参数](frontend_log/2026-12-29.md#mac-system-python)。

<a id="f05"></a>

### F05 · B29 第 2 步，桌面投递核验后才记住窗口

已完成，见[执行记录](frontend_log/2026-12-30.md#f05-verified-window)、[后端核对](../collab/threads/2026-12-30.md#adapters-step2-checked)和[并发修复](frontend_log/2026-12-30.md#f06-adapters)。

<a id="f06"></a>

### F06 · B29 第 3 步，拆分窗口选择、软件操作和输入框读回

已完成，见[执行记录](frontend_log/2026-12-30.md#f06-adapters)、[第三方复验](../collab/threads/2026-12-30.md#adapters-pass)、[真机验证](../backend/backend_log/2026-12-30.md#b29-live)和[交接帖](../collab/threads/2026-12-30.md#adapters-to-mac)。

<a id="f07"></a>

### F07 · B29 修复粘贴前换板与按键报错，统一桌面输入流程

已完成，见[实现](frontend_log/2026-12-30.md#f07-one-flow)、[补修](frontend_log/2026-12-30.md#f07-paste-order)和[结项记录与原计划](frontend_log/2026-12-31.md#f07-b29-closed)。
