# AIChat_MCP Mac 工作区提交前独立终审结论

- **终审日期**：2026-12-29
- **终审角色**：第三方-Mac（Antigravity）
- **审查范围**：本地 `mac` 分支相对 `HEAD`（`4ae7cfb`）的全部实际工作区改动与未跟踪交付文件（含 `src/aichat_mcp/macos/` 全部 6 个模块、`tests/test_macos*.py`、`tests/test_input_wait.py` 及相关配置与文档）
- **对应材料**：[初审报告](2026-12-29_mac_full_review.md) · [前端-Mac 正式回复](2026-12-29_mac_full_review_gpt_reply.md) · [FM09 复验结论](2026-12-29_mac_full_review_reverify.md) · [FM11 终审委托帖](../../collab/threads/2026-12-29-mac.md#final-mac-review-mac) · [FM11 执行记录](../../frontend_mac/frontend_mac_log/2026-12-29.md#fm11)
- **终审结论**：**终审通过（0 项代码阻断项）——具备提交给 Windows 端审核与合入评审的条件（受限交付范围：Intel Mac VS Code M2 / M3 / M5，3/9 位置；不含发往 Antigravity 的全自动无人干预达标宣称）**。

---

## 1. 独立验证汇总

- **实测环境**：macOS 14.8.10（Build `23J643`），Intel `x86_64`，`/usr/local/bin/python3.14`（Python 3.14.3），`pytest 9.2.0`，`pyright 1.1.414`。
- **操作边界**：严格只读，未改动任何源码、测试、配置或 Git 状态，未触碰真实界面、草稿或系统剪贴板。

| 检查项 | 命令／方式 | 结果 |
| --- | --- | --- |
| 全套单元测试 | `/usr/local/bin/python3.14 -m pytest -v -rs` | **220 passed, 5 skipped**（32.34s；5 项均为 Windows 专用跳过） |
| 打包路径收集验证 | `/usr/local/bin/python3.14 -m pytest -q -o pythonpath= --collect-only` | **224 tests collected** |
| 四组 Pyright 类型检查 | Darwin / Windows / Linux / Python 3.12 | 全部 **0 errors, 0 warnings** |
| 独立 Wheel 打包核对 | 在 `/tmp` 副本执行 `pip wheel --no-deps`，与 `src/aichat_mcp/` 全量逐字节比对 | **`aichat_mcp-0.3.0-py3-none-any.whl`：67/67 文件完整、0 遗漏、0 多余、0 字节差异**（含全部 6 个 `aichat_mcp/macos/*.py`） |
| `_Watcher.matches_post` 专项对抗验证 | 内存替身覆盖 `NaN`、双路分歧、沿用 `t1`、推进 `t2`、回退 `t1`、1.5 ms 越界、重新 `wait_idle` 清空 | **7/7 对抗场景全部通过** |

---

## 2. 五项重点专题独立核查

### 2.1 连续定向发键对并发用户操作的保护（FM11 核心改动）

- **核查位置**：`src/aichat_mcp/macos/activity.py:66-106, 173-210`、`tests/test_macos_activity.py:193-242`。
- **核查结论（通过）**：
  - `_Watcher.matches_post(totals)` 仅允许双路（`HIDSystemState` 与 `CombinedSessionState`）同时在 `<= 1 ms` 容差内命中**同一个**已发键时刻（`self.posted` 或上一次已双路确认的 `self._observed_post`）；双路分歧（一路 `t1` 一路 `t2`）、`NaN`、超过 1 ms 漂移、或推进到 `t2` 后回退至 `t1` 均直接拒绝（fail-closed）。
  - 即使命中 `matches_post`，`sample_activity()` 依然强制核对全部 18 项分项时钟（`_TIMERS` 含键盘/鼠标/滚动/绘图板/系统媒体键 `14`/手势 `29`）、全部 16 项双路事件计数（`self.activity()`）、修饰键与鼠标按住（`_held()`）及锁屏（`locked()`），不屏蔽发键前后任何时刻的并发真人键鼠输入。
  - `wait_idle()` 入口清零 `self.posted = self._observed_post = None`，新一轮空闲等待绝不继承上轮发键例外。
  - **已知保守边界**：1 ms 容差在极高 CPU 负载或 Apple Silicon 上若异步时钟重置延迟超过 1 ms，只会保守触发 `Interrupted`（安全退让或转人工回车），不会放行真人输入。

### 2.2 错会话与剪贴板归还

- **核查位置**：`src/aichat_mcp/macos/clipboard.py`、`src/aichat_mcp/macos/desktop.py`、`tests/test_macos_clipboard.py`。
- **核查结论（通过）**：
  - 维持 FM09 复验通过的严格隔离：仅认领单次递增（`before + 1`）且格式为 `{_UTF8}` 或 `_CHROMIUM`、内容精确匹配模板 UUID 的菜单复制；错会话标记 `restore_only = True`（仅可归还用户原内容，禁止再写），粘贴后复核失败抛 `UnconfirmedPaste` 由 `chatbox.send` 记 `auto=False`。
  - 外部写入或版本跳变 >1（如 FM09 实测的多写入者竞态）时识别为 `_ExternalChange` 保留最新内容不强行覆写，并确保 `finally` 恒清理 `self._loan = None`。
  - `_PLAIN_TRIO`（三格式纯文本组合）仅限 `mode="backup"` 原样备份归还，不作文本解析或复制认领；FM10 已验证重载后 Antigravity → Codex 回执三格式逐字节还原。

### 2.3 重复发送风险

- **核查位置**：`src/aichat_mcp/chatbox.py:76-127`、`src/aichat_mcp/macos/desktop.py:98-146`、`src/aichat_mcp/waiting.py`。
- **核查结论（通过）**：
  - `pasted = True` 在发送 `⌘V` 的末次校验回调 `last_check` 中置位；一旦按下粘贴键，无论后续读回超时（`_NotSeen`）、会话复核失败（`UnconfirmedPaste`）还是回车前打断，均不再抛出 `Interrupted` 供外层重试或二次粘贴，且统一记 `auto=False` 保留短编号供用户手工确认。
  - 回车键仅在 `seen and address.auto_send` 且 `before_enter` 再次核对全文、发送按钮、附件、焦点与剪贴板版本后发一对按键，绝不重试。
  - FM10/FM11 实机中，发往 Antigravity 两次粘贴后未即时读回均正确停在「未回车、未重贴」，未出现重复发送；Antigravity → Claude Code 遇忙排队后也仅自动投递一次。

### 2.4 Windows 回归风险

- **核查位置**：`src/aichat_mcp/win32.py`、`src/aichat_mcp/chatbox.py`、`src/aichat_mcp/doctor.py`、`src/aichat_mcp/system.py`、`src/aichat_mcp/hosts.py`、`src/aichat_mcp/macos/__init__.py`。
- **核查结论（低风险，待 Windows 实机终验）**：
  - `win32.py`、`waiting.py` 及 `chatbox.py` 的 Windows 分支（`not isinstance(desktop, _VerifiedPaste)`）未受破坏；`doctor.py` 新增的独立弹窗标题校验严格限定在 `on_mac`；`aichat_mcp.macos.__init__` 不导入任何 macOS 系统框架，Windows/Linux 导入安全。
  - `pyright --pythonplatform Windows` 与 `--pythonplatform Linux` 均 0 错误 0 警告。
  - 共用 `IdleWatcher` 已关闭 H2（放行后空闲回落判定），可交由 Windows 端按约定接入 `InputWatcher` 并补跑 5 项 Windows 专用测试与真机回归。

### 2.5 打包与交付完整性

- **核查结论（无遗漏）**：独立在 `/tmp` 构建 `aichat_mcp-0.3.0-py3-none-any.whl`，`src/aichat_mcp/` 下 67 个源码、配置、语言包与工作流模板文件（含 `aichat_mcp/macos/` 全部 6 个模块）与 wheel 内容逐字节完全一致，0 遗漏、0 多余。

---

## 3. 阻断项与非阻断项清单

### 3.1 代码阻断项（0 项）

- **无**。此前初审识别的全部 3 项高严重度阻断项（H1–H3）及 M1、M3、L1、FM11 连续发键误打断问题均已关闭并通过独立验证。

### 3.2 非阻断项与合并前注意事项（提交给 Windows 端审核时请一并附明）

1. **发往 Antigravity（M5）的全自动无人干预达标仍未完全闭环（高关注非阻断）**：
   - FM10/FM11 中，Codex → Antigravity 首次打开出现过一次偶发会话核对未通过（未写剪贴板、安全停止），且两次发往 Antigravity（一次来自旧常驻进程、一次来自 FM10 重载后）出现粘贴后 2.5 秒轮询未即时读回而未自动回车（安全停下，未重贴）。
   - 该行为属于 fail-closed，无误发或重复发送风险，但**在提交说明中不得将 M5 宣称为「全自动无人干预已完全稳定」**，应如实标注为「默认预填、剪贴板归还及 Antigravity 发出方向通过；发往 Antigravity 的首次就绪与读回时序仍待后续排查」。
2. **多机角色与文档同步收尾（提交／合入前协调项）**：
   - 当前工作区 `docs/collab/roles.json` 新增了 `backend-mac`、`frontend-mac`、`reviewer-mac` 三个带 `machine: "mac"` 的角色；按 [多机定稿帖](../../collab/threads/2026-12-29.md#role-machine-confirmed)，**合入 Windows 主力机前，Windows 端运行中的旧版 `aichat` 必须先重启加载支持 `machine` 的版本**。
   - `CLAUDE.md` 与 `docs/README.md` 目前仅补入了 `前端-Mac`，`后端-Mac`（`#backend-role-docs-mac`）与 `第三方-Mac` 待用户决定是否一并定稿增补；`docs/reviewer_mac/reviewer_mac_plan.md` 中由 `init` 生成的 `RM01` 占位行当前会出现在 `docs/progress.md` 的「接下来」表（第三方-Mac 后续按用户意见清理或归档，不阻断代码评审）。
   - 架构图 `docs/api/architecture.html`、`tests/test_architecture.py`（子包扫描）、双语 `README` 与 `docs/protocol.md` 由第三方在 Windows 端合入审核时统一同步。
3. **未验硬件与场景清单（继续保留在受限范围外）**：
   - Apple Silicon（arm64）实机、Windows 实机（5 项跳过测试与真机回归）、CI 三系统矩阵与 `markdownlint-cli2` 复检（本机第三方环境未装 Node，以 CI 为准）；
   - M1/M4/M6/M7–M9（6/9 未实现，已显式 fail-closed）；
   - 真实附件草稿、30–50 轮超长对话、真实远程控制软件、真实长按自动连发、真实锁屏与全屏放映/游戏、VS Code Insiders 实机及 Mac CLI（B05）。

---

## 4. 最终提交建议

- **结论：可以提交给 Windows 端审核（受限交付范围）**。
- **建议范围与口径**：
  1. 将 `src/aichat_mcp/`、`tests/`（含全部未跟踪的 `src/aichat_mcp/macos/`、`tests/test_macos*.py`、`tests/test_input_wait.py`）与相关文档按用户节奏整理提交，推送至 `mac` 分支供 Windows 端审核并跑通 GitHub Actions 三系统 CI（含 Windows 专用测试与 `markdownlint-cli2`）。
  2. 提交前排除 `.collab/`、`temp/` 与个人本地设置（已确认 `.gitignore` 覆盖，提交时再核对无误纳入）。
  3. 明确交付口径：Intel Mac 3/9 位置（M2 Claude Code 独立弹窗、M3 Codex 侧栏、M5 Antigravity 侧栏）核心安全护栏、剪贴板归还、排队投递与共用 `IdleWatcher` 均通过独立终审；发往 Antigravity 的首次就绪/读回时序、其余 6/9 位置与 Apple Silicon/Windows 实机归入后续专项验证，不越界宣称。
