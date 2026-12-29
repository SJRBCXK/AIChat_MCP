# AIChat_MCP FM09 修复独立复验结论

- **复验日期**：2026-12-29
- **复验角色**：第三方-Mac（Antigravity）
- **对应材料**：[初审报告](2026-12-29_mac_full_review.md) · [前端-Mac 正式回复](2026-12-29_mac_full_review_gpt_reply.md) · [FM09 交付帖](../../collab/threads/2026-12-29-mac.md#mac-review-fixes-mac) · [FM09 执行记录](../../frontend_mac/frontend_mac_log/2026-12-29.md#fm09)
- **总体结论**：**复验通过（限定范围）**。三项高严重度阻断项（**H1、H2、H3**）及 **M1、M3、L1** 均已核实修复并通过独立回归验证；其余中/低项（**M2、M4、L2、L3、L4**）的边界收口与未验声明合理。当前 `mac` 分支在 **Intel Mac（x86_64）的 VS Code M2 / M3 / M5（3/9 位置）受限范围内具备交付与合入审核条件**；未验场景仍须严格保留在未验清单内，不扩大宣称范围。

---

## 1. 独立验证记录

- **实测环境**：macOS 14.8.10（Build `23J643`），Intel `x86_64`，`/usr/local/bin/python3.14`（Python 3.14.3），`pytest 9.2.0`，`pyright 1.1.414`。
- **操作边界**：全程未修改任何实现、测试、配置或 Git 状态，未触碰真实草稿或系统剪贴板，仅使用独立临时 `NSPasteboard`（`pasteboardWithUniqueName`）、假时钟、临时项目与桌面替身。

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 全套单元测试 | `/usr/local/bin/python3.14 -m pytest -v -rs` | **219 passed, 5 skipped**（32.30s；5 项均为 Windows 专用跳过） |
| 打包路径收集验证 | `/usr/local/bin/python3.14 -m pytest -q -o pythonpath= --collect-only` | **223 tests collected** |
| 类型检查（Darwin） | `pyright --pythonplatform Darwin src tests` | **0 errors, 0 warnings** |
| 类型检查（Windows） | `pyright --pythonplatform Windows src tests` | **0 errors, 0 warnings** |
| 类型检查（Linux） | `pyright --pythonplatform Linux src tests` | **0 errors, 0 warnings** |
| 类型检查（Python 3.12） | `pyright --pythonversion 3.12 src tests` | **0 errors, 0 warnings** |
| 原阻断项复现脚本重跑 | 独立临时 `NSPasteboard` / 假时钟 `IdleWatcher` / `FakeDesktop` | **H1、H2、H3、M1、L1 全部通过** |

---

## 2. 逐项复验结果

### 2.1 三项阻断项（已全部关闭）

| 编号 | 核查位置 | 复验结果 | 实测与代码依据 |
| --- | --- | --- | --- |
| **H1** | `macos/clipboard.py:29-37, 182-204`、`macos/desktop.py:21-40, 111-116, 138-146`、`chatbox.py:92-94`、`tests/test_macos_clipboard.py` | **通过** | `_menu_result` 严格校验模板前后缀与 36 位小写 UUID 字节长度；`confirm_copy` 仅在版本恰增 1、格式为单 `{_UTF8}` 或 `_CHROMIUM`、未被打断时认领，`restore_only=True` 只许归还禁止再写；粘贴后复核失败抛 `UnconfirmedPaste` 由 `chatbox.send` 记 `auto=False` 且不重试。独立临时板重跑原复现脚本：`confirm_copy` 返回 `False`、`saved.restore_only is True`，`restore_clipboard` 逐字节还原 `USER IMPORTANT DATA`。 |
| **H2** | `system.py:96-117`、`macos/activity.py:39-40, 91-106, 198`、`tests/test_input_wait.py`、`tests/test_macos_activity.py` | **通过** | `IdleWatcher._idle_dropped` 在放行后持续核对空闲回落（含 1 ms 抖动容差）、读数丢失（`float → None`）及非有限/负值，撤销放行并重置计时；重跑原假时钟复现脚本：`wait_idle` 放行后 `idle_seconds` 由 `60.0` 降至 `0.05` 时 `interrupted is True` 且 `check()` 抛 `Interrupted`。`activity.py` 在两路总计时均与 `user.posted` 差值 ≤ 1 ms 时改查分项计时（含 `_TIMERS` 中的手势 `29` 与媒体/系统键 `14`），并发输入与单路回落均能命中打断。 |
| **H3** | `macos/desktop.py:42-50, 67-70, 131-146`、`macos/clipboard.py:25-26, 135-142`、`tests/test_macos_clipboard.py`、`tests/test_macos_paste.py` | **通过** | `check_board()` 已先调 `user.check()` 再查剪贴板版本，粘贴前换板抛 `Interrupted` 允许退让重试；`_restore()` 区分 `_ExternalChange`（保留用户最新内容，返回 `True`）与真实 AppKit 写回失败（重试 2 次后返回 `False`），`finally` 保证清理 `self._loan = None`；写回真失败时携带原始异常说明并阻止队列重投，外部换板叠加 `InUse` 时完整保留 `InUse` 与最新剪贴板。重跑原隔离复现脚本通过。 |

### 2.2 重点边界核查：多写入者剪贴板版本跳变

- **复核结论（同意保持严格不放宽）**：针对 FM09 实机探针中观察到的单次核对期间版本增量达到 3 的现象，当前实现仅认领 `before + 1` 的单次受控菜单复制；版本跳变大于 1 时 `confirm_copy` 拒绝认领，`_verify_copy` 报 `mac.clipboard_changed`（粘贴后包装为 `UnconfirmedPaste` 并记 `auto=False`），`_restore` 识别 `_ExternalChange` 后保留最新剪贴板内容、不按文本相同强行覆写。该策略在多写入者竞态下属于正确的 fail-closed 保护，不应放宽。

### 2.3 中／低严重度项处理复核

| 编号 | 状态 | 复核结论 |
| --- | --- | --- |
| **M1** | **已修复通过** | `doctor.py:303-309` 对 Mac 独立弹窗要求 `window.title == address.title and window.hwnd == matched.hwnd`，排除主窗口兜底与同名多窗冲突；独立复现脚本实测关闭 M2 弹窗后 `doctor._role` 返回 `alert=True` 并提示窗口丢失，Windows 路径保持不变。 |
| **M3** | **已修复通过** | `chatbox.send → _deliver → paste_verified → Editor` 传入完整 `project=repo.name`；`webview.py:55-66` `_same_title` 对独立弹窗维持严格相等，对侧栏允许同项目保存/切文件且拒绝旧式含糊短横线标题放宽。 |
| **L1** | **已修复通过** | `hosts/vscode.json:10` 已补齐 `Visual Studio Code - Insiders.app/Contents/MacOS/Code - Insiders`，独立复现脚本与 `tests/test_macos.py` 正反用例通过（未实装 Insiders 真机）。 |
| **M2** | **边界收口合理** | Claude Code `attachments` 已改为前缀匹配（`selectionChip_` / `attachedFilesContainer_` / `removeButton_`），Antigravity 补齐中文 `移除`；未盲猜 Codex `send_button`。真实附件草稿仍属未验项。 |
| **M4** | **边界收口合理** | `webview.py:137-151` `_walk()` 改为入队计数 `remaining = 4500 - len(queue)`，完整检查 4500 节点并在超限时立即 fail-closed 中止，不再出现截断后误判唯一性。30–50 轮超长对话仍属未验项。 |
| **L2** | **可接受（观察）** | 后台队列保持按活动计数轮询，避免把递增秒数当计数；锁内 `IdleWatcher` 兜底防护，后续可结合真实长按实测评估取锁频次。 |
| **L3** | **已改善（部分待长期观察）** | `ax.py:364-388` `accessibility()` 已改为 15 × 0.2s 分段检查用户活动，异常清理失败通过 `error.add_note` 保留原 `Interrupted`；全屏放映/游戏、私有 `_AXUIElementGetWindow`、`activateWithOptions:` 及 `activity.py:99` 的 1 ms 异步重置容差在高负载或 Apple Silicon 上的表现留作后续专项实测观察。 |
| **L4** | **归口清晰** | 架构图与 `test_architecture.py` 子包扫描、双语 `README` / `protocol.md` 同步归第三方在合并审核阶段统一更新；共用文档角色表待用户定稿；`markdownlint-cli2` 需在具备 Node 环境或 CI 中确认零告警。 |

---

## 3. 最终验收结论

- **可验收范围**：**Intel Mac（x86_64，macOS 14.8.10）+ VS Code 1.151.1 下的 M2（Claude Code 独立弹窗）、M3（Codex 侧栏）、M5（Antigravity 侧栏）受限交付（3/9）**，以及共用 `IdleWatcher` / `ActivitySample`（H2 已关闭，后续 Windows 端可安全接入）。
- **明确排除在本次验收之外的未验范围**：Apple Silicon（arm64）实机、Windows 实机与 CI 矩阵、M1/M4/M6/M7–M9（6/9）、真实图片/文件/选区附件草稿、30–50 轮超长会话、真实远程控制软件/长按自动连发/锁屏/全屏放映与游戏、VS Code Insiders 实机、Mac CLI（B05）以及客户端整体重载后的无人干预互发。
