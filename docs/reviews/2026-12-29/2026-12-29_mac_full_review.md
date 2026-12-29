# AIChat_MCP 全量代码与 Mac VS Code 交付独立核查报告

- **审查日期**：2026-12-29
- **审查角色**：第三方-Mac（Antigravity）
- **委托来源**：[`docs/collab/threads/2026-12-29-mac.md#mac-review-request-mac`](../../collab/threads/2026-12-29-mac.md#mac-review-request-mac)
- **审查基线**：`mac` 分支 `4ae7cfb`（`Merge remote-tracking branch 'origin/main' into mac`）+ 本机工作区全部已修改文件与未跟踪文件（含 `src/aichat_mcp/macos/`、`tests/test_macos*.py`、`tests/test_input_wait.py`）
- **排除范围**：`temp/` 临时探针、`.collab/` 运行态与个人本机配置
- **总体结论**：**复验待修（暂不具备直接合并为稳定交付的条件）**。全项目基础架构、协议一致性、平台导入隔离、多机分文件与类型检查质量扎实；但在 Mac 剪贴板跨会话回退、共用 `IdleWatcher` 打断判定与 `paste_verified` 异常处理上存在 **3 项高严重度阻断项（H1–H3）**，建议修复并补齐回归测试后再合并。

---

## 1. 覆盖范围与独立验证结果

### 1.1 代码与文档核查范围

- **核心生产代码（全量逐文件核查）**：`src/aichat_mcp/` 全部 20 个顶层模块（`__init__.py`、`__main__.py`、`server.py`、`doctor.py`、`scaffold.py`、`records.py`、`posts.py`、`progress.py`、`delivery.py`、`router.py`、`addresses.py`、`conversations.py`、`rounds.py`、`chatbox.py`、`waiting.py`、`cli.py`、`jobs.py`、`native.py`、`system.py`、`win32.py`、`apps.py`、`hosts.py`、`i18n.py`、`project.py`）。
- **未跟踪 Mac 子包（全量逐行核查）**：`src/aichat_mcp/macos/__init__.py`、`desktop.py`、`activity.py`、`ax.py`、`clipboard.py`、`webview.py`。
- **配置、打包与 CI**：`src/aichat_mcp/agents/*.json`、`src/aichat_mcp/hosts/*.json`、`src/aichat_mcp/hosts/README.md`、`src/aichat_mcp/languages/{zh-CN,en}/messages.json`、`pyproject.toml`、`.github/workflows/tests.yml`、`.github/workflows/pages.yml`。
- **测试与文档**：`tests/test_macos*.py`、`tests/test_input_wait.py`、`tests/test_i18n.py`、`tests/test_architecture.py`、`tests/README.md`、`CLAUDE.md`、`docs/protocol.md`、`docs/backend/backend_plan.md`、`docs/frontend/frontend_plan.md`、`docs/frontend_mac/frontend_mac_plan.md`、`docs/frontend_mac/frontend_mac_log/2026-12-29.md`（重点对照 `#fm07`、`#fm08`）。

### 1.2 独立测试与静态检查记录

- **实测环境**：macOS 14.8.10（Build `23J643`），Intel `x86_64`，`/usr/local/bin/python3.14`（Python 3.14.3），`pytest 9.2.0`，`pyright 1.1.414`。

| 检查项 | 命令 | 结果 | 说明 |
| --- | --- | --- | --- |
| 全套单元测试 | `/usr/local/bin/python3.14 -m pytest -v -rs` | **198 passed, 5 skipped**（32.44s） | 5 项跳过均为 Windows 专用测试（见下） |
| 打包路径收集验证 | `/usr/local/bin/python3.14 -m pytest -q -o pythonpath= --collect-only` | **202 tests collected** | 验证已安装路径与 `macos/` 子包可收集 |
| 类型检查（Darwin） | `pyright --pythonplatform Darwin src tests` | **0 errors, 0 warnings** | 通过 |
| 类型检查（Windows） | `pyright --pythonplatform Windows src tests` | **0 errors, 0 warnings** | 通过 |
| 类型检查（Linux） | `pyright --pythonplatform Linux src tests` | **0 errors, 0 warnings** | 与 CI 对齐，通过 |
| 类型检查（Python 3.12） | `pyright --pythonversion 3.12 src tests` | **0 errors, 0 warnings** | 与 CI 对齐，通过 |
| Markdown 格式检查 | `markdownlint-cli2 "**/*.md" "#docs/reviews" "#temp" "#src"` | **未执行（环境缺失）** | 本机未安装 `node` / `npx` / `markdownlint-cli2` |

- **5 项跳过的测试明细（均为平台限制，非回归失败）**：
  1. `tests/test_win32_clipboard.py:17`（仅 Windows 剪贴板）
  2. `tests/test_desktop_apps.py:321`（`test_finding_who_started_us`，仅 Windows 进程链实测）
  3. `tests/test_notify.py:309`（`test_windows_primary_is_control`，仅 Windows 键码表）
  4. `tests/test_waiting.py:350`（`test_which_windows_states_can_be_interrupted`，仅 Windows）
  5. `tests/test_waiting.py:369`（`test_nobody_at_the_desk_is_not_a_pause`，仅 Windows）

- **专项隔离复现实验（未触碰真实草稿、真实系统剪贴板或发送额外测试消息）**：
  - 使用独立临时 `NSPasteboard`（`pasteboardWithUniqueName`）、内存 `IdleWatcher`、临时项目目录与 `FakeDesktop` 独立复现验证了 **H1、H2、H3、M1、L1** 五项问题。

---

## 2. 问题清单（按严重程度排序）

> 严重程度分级：**高（阻断合并/违反核心底线）** · **中（影响诊断准确性、稳定性或升级安全）** · **低（兼容性边界与工程文档细节）**。每项均明确标注证据类型（**实测** / **推断**）。

### 高严重度（阻断项，合并前应修复）

#### H1 · 侧栏跨会话不匹配时 `_verify_copy` 破坏用户原剪贴板且吞掉真实错误

- **文件与行号**：
  - `src/aichat_mcp/macos/clipboard.py:165-179`（`Clipboard.confirm_copy`）
  - `src/aichat_mcp/macos/desktop.py:21-36`（`MacDesktop._verify_copy`）
  - `src/aichat_mcp/macos/desktop.py:80-83, 102-104, 120-128`（`MacDesktop.paste_verified`）
- **触发条件**：向 Codex（M3）或 Antigravity（M5）侧栏发 `notify` 时，用户系统剪贴板存有原内容（纯文本 / RTF / HTML / BMP），而侧栏当前实际停在**另一条会话**（例如链接切回慢于 2.5 秒，或粘贴后、回车前侧栏切到了别处）。`_verify_copy` 点击扩展菜单「复制深度链接 / Conversation ID」，扩展写入另一会话的链接或 UUID 使 `changeCount` 变为 `before + 1`，`confirm_copy` 因文本不等于预期目标会话而返回 `False`，但未认领该版本变更。
- **影响**：
  1. **违背剪贴板原样归还底线**：`finally` 调用 `restore_clipboard(saved)` 时，`saved.check(pb)` 见到 `_version(pb) == before + 1 != loan.version`，直接拒绝写回；用户原有剪贴板内容（含高达 64 MiB 的 BMP 图片或重要文本）丢失，剪贴板被永久替换为另一会话的链接/UUID。
  2. **掩盖根因并误报**：粘贴前首次 `_verify_copy` 抛出 `mac.session` 后，第 126–127 行又抛出 `paste.not_given_back(result=mac.clipboard_changed)` 覆盖原异常，错误提示变为「剪贴板已变化，已停止写入，保留最新内容。另外，剪贴板里原来的内容没能放回去」。
  3. **既有测试漏检**：`tests/test_macos_paste.py:424-473`（`test_sidebar_rechecks_the_current_id_after_paste`）桩掉了 `confirm_copy` 与 `restore_clipboard`，未经过真实 `Clipboard` 版本校验。
- **证据（实测）**：在独立临时 `NSPasteboard`（`pasteboardWithUniqueName`）上运行真实 `Clipboard.save_clipboard()`（存入 `USER IMPORTANT DATA`）→ 写入另一会话深链 `codex://threads/22222222-2222-4222-8222-222222222222` → `confirm_copy(before, expected_target)` 返回 `False` → `restore_clipboard(saved)` 抛出 `ValueError: The clipboard changed. Writing stopped to preserve the latest contents`，剪贴板最终残留另一会话深链，原内容未能恢复。
- **建议**：在 `confirm_copy`（或配套的扩展复制校验）中，将「版本恰递增 1 且内容符合该扩展深链/UUID 模板（确由本程序菜单触发），但会话编号与目标不符」与「外部未知改板」分开处理：前者仍标记会话核对失败以抛 `mac.session`，但更新 `loan.version` / `loan.current` / `loan.copied`，确保 `finally` 无损归还用户原剪贴板；后者才视为外部改板保留现状。
- **回归用例**：在 `tests/test_macos_clipboard.py` 与 `tests/test_macos_paste.py` 使用真实临时 `NSPasteboard`（不桩 `restore_clipboard`），覆盖粘贴前与回车前两次 `_verify_copy` 读到另一合法会话编号的场景，断言抛出 `mac.session`（且未误报 `paste.not_given_back`）并验证临时粘贴板逐字节恢复为用户原内容。

#### H2 · `IdleWatcher._observe` 在 `wait_idle` 放行后忽略 `idle_seconds` 回落，投递中途连发键或非追踪事件无法打断

- **文件与行号**：
  - `src/aichat_mcp/system.py:92-119`（`IdleWatcher._observe`、`interrupted`、`check`）
  - `src/aichat_mcp/macos/activity.py:39, 91-97`（`_EVENTS`、`Activity.sample_activity`）
- **触发条件**：`wait_idle(5, deadline)` 满足条件并置 `_armed = True` 后，在后续切窗、`accessibility`（最多 3 秒）、`open_link`（2.5 秒）、菜单复制、粘贴与回车窗口内，用户触发**不改变 `stamp` 但会重置系统空闲时长 `idle_seconds` 的输入**——例如按住非修饰键产生自动连发（`activity.py:92` 注释已写明「事件计数不含按键自动连发」），或触控板手势（`kCGEventGesture = 29`）、媒体/系统功能键（`NX_SYSDEFINED = 14`）等未列入 `_EVENTS` 的事件。
- **影响**：`_observe()` 仅在首次采样（`self._previous is None`）消费 `state.idle_seconds`，后续只比对 `state.stamp`、`held`、`reachable`、`locked`。一旦放行后 `idle_seconds` 从 `60.0` 回落到 `0.05`，`_armed` 仍保持 `True`，`interrupted` 为 `False`，`check()` 不抛 `Interrupted`，违背「用户一动键鼠就让开」底线；且 `IdleWatcher` 是后续 Windows 端也要接入的共用等候器，不修会将缺陷扩散至双平台。
- **证据（实测）**：直接实例化 `system.IdleWatcher` 并用假时钟驱动：`wait_idle(5.0, 10.0)` 在 `now = 1.0` 放行后，将采样更新为 `ActivitySample(stamp=(0, 0), idle_seconds=0.05)`，实测 `watch.interrupted` 仍为 `False`，`watch.check()` 正常返回未抛 `Interrupted`。同时核对 `tests/test_input_wait.py:67-76` 仅覆盖了 `wait_idle` 阶段，未测放行后的 `check()`。
- **建议**：在 `IdleWatcher._observe()` 中持续记录并校验 `idle_seconds`：当 `age` 有效且显著回落（例如 `age < prev_age - eps` 或 `now - age > self._quiet_since + eps`），或由有效变为非有限/负值时，立即更新 `self._quiet_since = now` 并置 `self._armed = False`；同时复核 `activity.py` 的 `_EVENTS` 是否需要补充其他可安全计数的输入事件类型。
- **回归用例**：在 `tests/test_input_wait.py` 新增用例：先通过 `wait_idle(5, 8)` 放行，再保持 `stamp` 不变并将 `idle_seconds` 从 `60.0` 降至 `0.05`，断言 `watch.interrupted is True`、`watch.check()` 抛出 `Interrupted`，且再次调用 `wait_idle(5, ...)` 必须重等满 5 秒。

#### H3 · `paste_verified` 的 `check_board()` 与 `finally` 异常处理错位：用户按 `⌘C` 直接中止不重试，且外部改板会误报归还失败并吞掉 `InUse`/`Interrupted`

- **文件与行号**：
  - `src/aichat_mcp/macos/desktop.py:61-65`（`check_board`）
  - `src/aichat_mcp/macos/desktop.py:80-83, 117-128`（`paste_verified` `except`/`finally`）
- **触发条件**：
  - **场景 A**：切窗或等待期间（粘贴前），用户按 `⌘C` 复制内容（同时产生真人按键和剪贴板变更）。`check_board()` 先检查 `clipboard_version() != version` 抛 `ValueError(mac.clipboard_changed)`，排在 `user.check()` 之前；`chatbox._deliver` 仅对 `Interrupted` 退让重试，导致直接中止（排队任务直接判 `FAILED`），与 Windows `_BorrowedClipboard.check()` 抛 `Interrupted` 让开重试的行为不一致。
  - **场景 B**：`borrowed = True` 后、粘贴前，发生 `InUse`（检测到草稿/附件）或 `Interrupted`（用户操作）且期间剪贴板被外部改写（如用户复制了新内容）。进入 `finally` 后，`_restore(saved)` 返回 `False`，第 126–127 行无条件抛出 `ValueError(paste.not_given_back(result=mac.clipboard_changed))`，吞掉原始 `InUse` / `Interrupted`（导致 `waiting.py` 失去对 `InUse` 的 5 次退避重探与对 `Interrupted` 的重试）；在用户本就复制了新内容的场景下还误报「原来的内容没能放回去」，且 `self._loan` 未清理。
- **证据（实测）**：
  - 场景 A：隔离脚本模拟 `user.touched = True` 且 `clipboard_version` 递增，`paste_verified` 抛出 `ValueError(mac.clipboard_changed)` 而非 `Interrupted`。
  - 场景 B：隔离脚本模拟 `borrowed = True` 后 `press` 前置检查抛 `InUse` 且剪贴板版本变化，`paste_verified` 最终抛出 `ValueError: The clipboard changed... Also, what was on the clipboard before could not be put back`，原 `InUse` 异常类型与草稿提示完全丢失。
- **建议**：
  1. `check_board()` 先调用 `user.check()`；粘贴前检测到外部换板时，若未破坏用户新内容，应清空 `self._loan` 并按退让逻辑抛 `Interrupted`（对齐 Windows `_BorrowedClipboard`），而不是立即致命失败。
  2. 区分「外部已写入新内容，有意保留新内容（视为无需归还，返回 `restored=True` 并清空 `_loan`）」与「确实尝试归还但 AppKit 写入失败（`mac.clipboard_restore`，返回 `restored=False`）」。
  3. `finally` 中若确实归还失败，应包裹当前传播中的原异常消息（而非硬编码 `mac.clipboard_changed`），且避免吞掉 `InUse` / `Interrupted` 的语义。
- **回归用例**：在 `tests/test_macos_paste.py` 补充：(1) 粘贴前同时触发用户操作与换板时抛出 `Interrupted`；(2) `borrowed=True` 后外部换板并遇 `InUse` 时，保留用户新剪贴板、清空 `_loan` 并保持抛出 `InUse`；(3) 仅在 `writeObjects:` 真实失败时才报 `paste.not_given_back`。

---

### 中严重度（建议近期修复）

#### M1 · Claude Code 独立弹窗（M2）关闭或改名后，`doctor` 误报「窗口找得到」且零告警

- **文件与行号**：
  - `src/aichat_mcp/addresses.py:203-206`（`seek`）
  - `src/aichat_mcp/doctor.py:293-305`（`_role`）
  - `src/aichat_mcp/macos/desktop.py:51-52`（`paste_verified`）
- **触发条件**：角色登记为 Mac `claude window`（M2，`own_window=True, titled=True`）后，用户关闭该独立弹窗或修改对话标题，而 VS Code 主窗口仍打开同一项目。
- **影响**：`doctor._role` 调 `seek()`，因第 203 行兜底逻辑匹配到 VS Code 主窗口，输出无 `(!)` 的「窗口找得到」；但 Mac 上 `paste_verified` 对独立弹窗不调用 `open_link` 且严格校验 `window.title == address.title`，实际 `notify` 必然报 `mac.window` 失败。自检结果误导排障。
- **证据（实测）**：临时项目中构造主窗口 `{100: "__main__.py — AIChat_MCP"}`、M2 独立窗口 `{200: "旧会话 — AIChat_MCP"}` 已关闭的场景，实测 `seek()` 返回主窗口 `Window(hwnd=100, ...)`，`doctor._role()` 输出 `alert=False` 且提示「the window can be found」。
- **建议**：在 `doctor._role` 针对 `darwin` 且 `address.own_window` 时，要求 `seek()` 命中的窗口标题严格等于 `address.title`，否则标 `(!)` 并报 `doctor.window_lost`。
- **回归用例**：在 `tests/test_macos.py` 增加测试：仅开主窗口、M2 独立窗口关闭或改名时，`doctor._role` 返回 `alert=True` 且提示窗口找不到。

#### M2 · 附件检测依赖带构建哈希的 CSS Module 类名与单语种文案，扩展小版本升级或非英文界面可能静默放行草稿附件

- **文件与行号**：
  - `src/aichat_mcp/hosts/vscode.json:18-45`
  - `src/aichat_mcp/macos/webview.py:173-196, 213-237`
- **触发条件**：
  - Claude Code（M2）扩展发布小版本并重新生成 CSS Module 哈希类名（当前写死 `selectionChip_gGYT1w`、`attachedFilesContainer_cKsPxg`、`removeButton_lcdCYQ`、`titleText_aqhumA`）。若附件类名变化，`attachments` 检查静默不命中（fail-open）；当输入框无文本但带选区芯片时，粘贴通知后发送按钮启用，自动回车会把用户草稿选区/附件一并发出。
  - Codex（M3）未配置 `send_button`，空框与回车前附件拦截完全依赖 `attachment_actions: ["移除", "Remove "]`；Antigravity（M5）的 `attachment_actions` 仅配置英文 `["Remove "]`（且 `label`、`send_button`、`copy` 菜单仅英文）。
- **影响**：插件小版本更新或切换界面语言时，附件/选区保护可能静默失效（fail-open），或菜单/标签识别全部失败。
- **证据（推断）**：静态核对 `vscode.json:18-45` 与 `webview.py:173-237`；且 [FM06 记录](../../frontend_mac/frontend_mac_log/2026-12-29.md#fm06) 明确说明「附件识别依赖插件暴露的类名或按钮文案，模拟覆盖已知标记，未用真实附件发送」。
- **建议**：附件类名匹配优先使用不依赖构建哈希的语义属性或稳定前缀匹配（如 `selectionChip_` / `attachedFilesContainer_`），复核 Codex 是否可补充 `send_button` 判据与 Antigravity 的中文文案，并在真实桌面用真实图片/文件/代码选区附件补跑一次三端 `InUse` 实测。
- **回归用例**：在 `tests/test_macos_paste.py` 增加类名哈希变更与中文移除按钮用例，并在真机验收清单补齐真实附件拦截实测项。

#### M3 · 侧栏投递时 `Editor.guard()` 对主窗口 `AXTitle` 做严格相等比对，文件自动保存或切标签会误中止

- **文件与行号**：`src/aichat_mcp/macos/webview.py:66-72`（`Editor.guard`）
- **触发条件**：向非标题绑定的侧栏角色（M3 Codex / M5 Antigravity，`address.titled == False`）投递时，在 `activate`、`accessibility`（3 秒）或 `open_link`（2.5 秒）期间，VS Code 主窗口因文件自动保存（脏标记 `●` 消失）或切换编辑器标签页导致 `AXTitle` 变更（仍属同一项目与同一窗口句柄）。
- **影响**：`self._text(win, "AXTitle") != self.window.title` 命中并抛出误导性错误 `paste.lost_focus`（「焦点被别的窗口拿走了」），无故中断本可正常完成的侧栏投递。
- **证据（推断）**：对比 `webview.py:70` 与 `addresses.py:290-294`（`_still_right`）、`chatbox.py:345-347`（`_confirm_title`）——后两者均仅对 `address.titled` 要求标题严格相等，侧栏只核对窗口仍属目标项目。
- **建议**：`Editor.guard()` 仅在 `self.address.titled` 时要求 `AXTitle == self.window.title`；非 `titled` 侧栏保持 `ax.equal(win, self.win)` 且校验标题仍满足 `hosts.shows(host, current_title, project)`。
- **回归用例**：在 `tests/test_macos_paste.py` 模拟侧栏投递中途主窗口标题由 `● a.py — 项目` 变为 `a.py — 项目` 时允许继续，切换为其他项目名或 `titled` 弹窗改名时仍中止。

#### M4 · `_walk()` 4,500 节点硬上限在长期多轮对话下可能触发永久核对失败

- **文件与行号**：`src/aichat_mcp/macos/webview.py:124-135`（`Editor._walk`）
- **触发条件**：长时间协作会话累积几十轮以上富文本消息与工具卡片后，VS Code 整个窗口（`focus()` 遍历 `self.win`）或聊天内页（`_send_enabled()` / `_menu()` 遍历 `self.page`）的 AX 节点数突破 4,500。
- **影响**：`_walk()` 触发 `_require(False)` 抛出 `mac.session`（fail-closed，不会误投，但使该长期会话无法继续接收通知；若在粘贴后、回车前的 `ready_to_send()` 恰好越界，会导致自动回车退化为未回车）。此外 [FM07](../../frontend_mac/frontend_mac_log/2026-12-29.md#fm07) 已记录一次粘贴后 2.5 秒轮询 `contains` 未及时读回的现象，说明重型 Webview 存在 AX 刷新延迟与树规模压力。
- **证据（推断）**：代码静态核对 `webview.py:124-135` 与 `desktop.py:97-100`，结合 FM07 实测记录。
- **建议**：实测 30–50 轮真实长对话下 `self.win` 与 `self.page` 的 AX 节点规模；考虑优先从当前焦点或已知 Webview 容器切入，并跳过与输入框/菜单无关的重型子树（如代码编辑器或历史消息列表），避免长会话后期不可用。
- **回归用例**：在 `tests/test_macos_paste.py` 增加大规模历史节点下的定位与上限报错边界测试。

---

### 低严重度与观察项

#### L1 · `hosts/vscode.json` 缺少 Mac 版 VS Code Insiders 的现代主程序路径 `Code - Insiders`

- **文件与行号**：`src/aichat_mcp/hosts/vscode.json:7-11`
- **触发条件**：在 macOS 上使用新版 VS Code Insiders（`Visual Studio Code - Insiders.app/Contents/MacOS/Code - Insiders`）启动 MCP 服务并调用 `doctor` 或不传 `method` 调 `register`。
- **影响**：`hosts.launcher()` 返回空串，`doctor` 报未知启动来源，`register` 无法自动推断宿主。
- **证据（实测）**：实跑 `hosts.launcher(["/Applications/Visual Studio Code - Insiders.app/Contents/MacOS/Code - Insiders"])` 返回 `""`（仅旧版 `.../Electron` 返回 `"vscode"`）。
- **建议**：在 `windows.darwin.program` 补充 `"Visual Studio Code - Insiders.app/Contents/MacOS/Code - Insiders"`，并在 `tests/test_macos.py` 补回归断言。

#### L2 · 后台队列轮询未感知非修饰键自动连发，会周期性加锁重试

- **文件与行号**：`src/aichat_mcp/waiting.py:100-104`、`src/aichat_mcp/macos/activity.py:72-73, 88-89`
- **触发条件**：通知排队期间，用户长按非修饰键（方向键/退格/空格）触发自动连发超过 5 秒。
- **影响**：`_Turn.come()` 仅检查 `activity()` 计数与 `reachable()`（`_held()` 仅含修饰键和鼠标键），会以为空闲满 5 秒而进入 `exclusive(8)`；虽会被 `IdleWatcher` 中的 `idle_seconds` 拦截不会误切窗，但会每 5 秒抢锁空等 8 秒。
- **证据（推断）**：静态核对 `waiting.py:100-104` 与 `activity.py:72-97`。
- **建议**：后续评估是否在 `reachable()` 或统一轮询采样中纳入极短 `idle_seconds` 判据。

#### L3 · Mac 全屏放映／游戏识别空白、私有 SPI 与废弃 API 的长期兼容风险

- **文件与行号**：
  - `src/aichat_mcp/macos/activity.py:114-115`（`reachable` 未检测全屏放映/游戏）
  - `src/aichat_mcp/macos/ax.py:145-150`（私有符号 `_AXUIElementGetWindow`，已做 `hasattr` fail-closed 防护）
  - `src/aichat_mcp/macos/ax.py:356`（`activateWithOptions: U(2)`，即 macOS 14+ 已弃用的 `NSApplicationActivateIgnoringOtherApps`）
  - `src/aichat_mcp/macos/ax.py:371-377`（`accessibility()` 内 `time.sleep(3)` 未分段检查 `self._check_user()`，且 `finally` 中 `_set_accessibility(root, False)` 在宿主退出时可能抛 `ValueError` 覆盖先前 `Interrupted`）
- **影响**：全屏演示或游戏期间可能意外切窗打断用户；未来 macOS 大版本若移除私有符号或禁止强制激活，窗口定位/激活可能失效；`accessibility()` 遇打断退让偏慢。
- **证据（推断）**：静态源码审查与 macOS 14+ API 规范（FM08 已注明全屏放映/游戏尚未实测）。
- **建议**：将 `accessibility()` 的 3 秒等待改为短间隔轮询 `self._check_user()` 并在清理失败时不覆盖已触发的 `Interrupted`；在文档中明确 Mac 尚未支持全屏演示/游戏检测；后续在 Apple Silicon 与新版 macOS 实机核验 `_AXUIElementGetWindow` 与 `activateWithOptions:`。

#### L4 · 工程与文档配套缺口（架构图检查范围、多机角色文档同步、本机缺少 `markdownlint`）

- **文件与行号**：`tests/test_architecture.py:13-20`、`docs/collab/roles.json`、`CLAUDE.md`、`docs/README.md`、`docs/api/architecture.html`、`src/aichat_mcp/macos/__init__.py:15`（`str(UUID(...)) != address.conversation` 严格小写校验与 `hosts.py:145` 大小写无关 `_UUID` 略有差异）
- **影响**：
  - `tests/test_architecture.py` 使用 `glob("*.py")` 未扫描 `src/aichat_mcp/macos/` 子包，未提示同步 `docs/api/architecture.html`（应待合并定稿后由第三方统一更新架构图与该测试）。
  - 当前工作区 `roles.json` 已含 `后端-Mac` 与 `第三方-Mac`，但 `CLAUDE.md` 与 `docs/README.md` 尚未定稿补行（`#backend-role-docs-mac` 待用户确认）。
  - 本机无 Node/`markdownlint-cli2`，文档格式门禁需由 CI 或具备 Node 环境的机器补跑。
- **证据（实测）**：本机 `which npx node markdownlint-cli2` 均未找到；`test_architecture.py:18` 为 `glob("*.py")`；`git status` 核对确认。
- **建议**：合并前由用户定稿共用文档增补，并在 CI 验证 `markdownlint-cli2`；合入主分支时由第三方同步更新 `docs/api/architecture.html`、`docs/protocol.md` 与双语 `README`。

---

## 3. 专题评估

### 3.1 全链路风险核查（建联 → 会话识别 → 路由 → 投递 → 排队 → 记账 → 自动停止 → 回帖）

- **通过项**：
  - `server.py` / `doctor.py` / `project.py` / `posts.py` / `records.py` / `rounds.py` / `router.py` / `cli.py` / `jobs.py` / `native.py` 分层清晰，MCP 层零业务渗透，`doctor` 零 `mcp` 依赖且保持只读脱敏。
  - `roles.json` 的 `machine` 分文件写帖、锚点加 `-mac` 后缀、按时间合并读取与异机 `notify` 拦截实现干净。
  - `rounds.py` 6 位短编号校验、后台 CLI 禁冒充 `user`、`auto_stop` 上限、全局 `stop` 与 `waiting.py` 按角色保序排队逻辑严密，未发现单边重复自动回车风险（`chatbox.py` 与 `desktop.py` 均严格保证按下粘贴键后不再重试）。
- **需留意边界**：
  - `delivery.py:58-68` 中若两个不同发送方在空闲瞬间对同一接收方、同一帖子锚点同时发起 `notify`（队列均为空），可能先后拿到桌面锁各投递一次（靠协作规矩「一帖只通知一次」约束，风险低）。
  - `project.py:199-203` 的 60 秒过期锁清理存在经典 POSIX 竞争窗口（仅在崩溃超 60 秒且双进程同毫秒抢锁时出现，概率极低）。

### 3.2 Mac VS Code 位置矩阵与 FM07 / FM08 对照评估

| 位置 | 实现状态 | 实测状态（Intel Mac） | 保护边界评估 |
| --- | --- | --- | --- |
| **M2 · Claude Code 独立弹窗** | 已接入 `paste_rules` + 自动回车 | FM06 / FM07 双向实测通过 | 需修 **H2、H3、M1**；另需关注 **M2**（CSS Module 哈希类名）与 **M4**（4500 节点上限） |
| **M3 · Codex 侧栏** | 已接入 `paste_rules` + 自动回车 | FM05 / FM07 / FM08 实测通过 | 需修 **H1、H2、H3、M3**；另需关注 **M2**（无 `send_button`）与 **M4** |
| **M5 · Antigravity 侧栏** | 已接入 `paste_rules` + 自动回车 | FM06 / FM07 / 19:07 实测通过 | 需修 **H1、H2、H3、M3**；另需关注 **M2**（英文文案限制）与 **M4** |
| **M1 · Claude 主窗口标签页** | 显式 fail-closed 拦截 | 未验收 | `paste_rules` 拒绝，安全边界清晰 |
| **M4 · Codex 独立窗口** | 显式 fail-closed 拦截 | 未验收 | `paste_rules` 拒绝，安全边界清晰 |
| **M6 · Antigravity 独立窗口** | 显式 fail-closed 拦截 | 未验收 | `paste_rules` 拒绝，安全边界清晰 |
| **M7～M9 · 三家独立桌面应用** | `windows.darwin: {}` 显式未接入 | 暂缓，未验收 | 仅 `doctor` 检查 `.app` 安装包，安全边界清晰 |

- **剪贴板可用性边界（已知刻意收紧，非缺陷但需明确预期）**：Mac 剪贴板当前仅允许空白、纯文本、特定 RTF/HTML/Chromium 组合（每格式 ≤ 1 MiB）与单格式 BMP（≤ 64 MiB）。日常从浏览器、VS Code 编辑器、Finder 或系统截图（PNG/TIFF）复制的内容会被安全拒送（fail-closed），需用户先清空或复制纯文本。

### 3.3 Intel / Apple Silicon 兼容性、打包与 Windows 回归风险

- **Intel（x86_64）**：本机实测通过全套 198 项单测与三端核心链路。
- **Apple Silicon（arm64）**：
  - **代码层 ABI 检查通过**：`ax.py:55-58` 的 `objc_msgSend` 均按参数类型构建非变参 `CFUNCTYPE` 原型，无变参直调隐患；`NSInteger` / `NSUInteger` / `pid_t` / `BOOL` 映射准确；`PROC_PIDT_SHORTBSDINFO` 64 字节布局与 x86_64 一致。
  - **未验风险**：无 Apple Silicon 实机运行记录，私有符号 `_AXUIElementGetWindow`、`CGEventPostToPid` 行为、Webview AX 树延迟与 `activateWithOptions:` 均需在 arm64 实机补验。
- **Windows 回归与 `IdleWatcher` 接线评估**：
  - `win32.py`、`chatbox.py` 的 Windows 分支及 `waiting.py` 均未改动，`pyright --pythonplatform Windows` 零错误，`aichat_mcp.macos.__init__` 不导入任何 macOS 系统框架，Windows/Linux 导入安全。
  - `pyproject.toml` 使用 `[tool.setuptools.packages.find] where = ["src"]`，打包安装会自动收入 `aichat_mcp.macos`。
  - **关键前提**：主力电脑前端在将 Windows `InputWatcher` 接入共用 `IdleWatcher` 之前，**必须先修复 H2**（放行后 `idle_seconds` 回落判定）。

---

## 4. 未验风险清单

1. **Apple Silicon（M 系列）实机**：全部 Mac 窗口定位、AX 树、剪贴板与投递尚未在 arm64 真机验证。
2. **Windows 实机与 CI 矩阵**：本机无法运行 5 项 Windows 专用测试与 Windows 真实桌面回归；`markdownlint-cli2` 未在本机运行。
3. **跨会话切换与空白页真实对照**：M3/M5 侧栏停在另一会话或首页时的真实切换失败路径（且当前受 **H1** 阻断）、M2 同名多窗口与旧参数残留真机对照。
4. **真实草稿附件与长对话**：含真实图片/文件/代码选区附件的拦截实测；30–50 轮长对话下的 AX 节点规模（**M4**）与读回耗时。
5. **复杂桌面状态**：真实远程控制软件（ToDesk / VNC / RustDesk 等）输入计数、长按键盘自动连发、真实锁屏与全屏放映/游戏场景。
6. **其余 6 个 Mac 位置与 Mac CLI（B05）**：M1/M4/M6/M7–M9 窗口投递与 Mac 端三家 CLI 后台通道均未实测。

---

## 5. 验收与交付结论

- **是否具备直接交付/合并条件**：**暂不具备（复验待修）**。
- **合并前必修正项（阻断）**：
  1. **H1**：修复侧栏跨会话不匹配时 `_verify_copy` 破坏用户原剪贴板并吞掉 `mac.session` 的缺陷，补齐基于真实临时 `NSPasteboard` 的回归测试。
  2. **H2**：修复 `system.IdleWatcher._observe()` 在 `wait_idle` 放行后漏检 `idle_seconds` 回落的缺陷，补齐 `tests/test_input_wait.py` 回归测试（同时消除后续 Windows 接入隐患）。
  3. **H3**：修复 `paste_verified` 中 `check_board()` 顺序（先 `user.check()`）及 `finally` 误报 `paste.not_given_back` 并覆盖 `InUse`/`Interrupted` 的缺陷，补齐回归测试。
- **建议一并处理项（中/低）**：
  4. **M1**：修正 Mac `doctor._role` 对已关闭/改名 M2 独立弹窗误报「窗口找得到」。
  5. **M3**：放宽 `Editor.guard()` 对非 `titled` 侧栏主窗口标题变动的误中止校验。
  6. **L1**：`hosts/vscode.json` 补齐 Mac `Code - Insiders` 启动路径。
  7. **M2 / M4 / L3**：评估附件类名抗哈希策略、长对话 AX 节点规模实测与 `accessibility()` 分段检查用户活动；在 CI 补跑三系统测试与 `markdownlint-cli2`，待用户定稿 `CLAUDE.md` 与 `docs/README.md` 角色增补。
- **当前可限定验收范围**：仅限 Intel Mac + VS Code 1.151.1 下 M2/M3/M5 受控单机联调（目标会话已打开、无外部换板、无附件草稿、短中等对话、无连发打断），不得作为无条件生产交付宣称；修复 H1–H3 并通过复验后，可就 M2/M3/M5（Intel 实机 3/9）进入受限交付。
