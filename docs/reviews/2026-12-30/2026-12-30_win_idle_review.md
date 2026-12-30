# `win-idle` 分支全量代码核查报告

- **审查日期**：2026-12-30
- **审查人**：第三方（Antigravity）
- **审查范围**：`win-idle` 分支工作区相对 `main`（`d659485`）的全部改动及未跟踪新文件，重点核查：
  - 规则层：`src/aichat_mcp/idle.py`、`src/aichat_mcp/system.py`、`src/aichat_mcp/chatbox.py`
  - 排队层：`src/aichat_mcp/waiting.py`
  - Windows 触发层与拆分：`src/aichat_mcp/windows/{__init__,activity,desktop,clipboard}.py`（对照 `HEAD:src/aichat_mcp/win32.py`）
  - Mac 触发层与投递联动：`src/aichat_mcp/macos/activity.py`、`src/aichat_mcp/macos/desktop.py`
  - 测试与架构图：`tests/test_input_wait.py`、`tests/test_macos_activity.py`、`tests/test_waiting.py`、`tests/test_architecture.py`、`tests/test_desktop_apps.py`、`tests/test_notify.py`、`tests/test_win32_clipboard.py`、`docs/api/architecture.html`
- **核查方式**：只读核查代码与 AST 符号比对 + 内存边界复现脚本 + 全套自动化检查，未修改任何源码、测试或 Git 状态。

---

## 一、总体结论

**总体评价：架构拆层清晰、Windows 拆分零遗漏、防重复粘贴底线完好，但在 `idle.py` 规则层查出 2 项中危边界缺陷（均已通过独立内存脚本实测复现）和 4 项低危隐患／尾项。建议先修掉 M1、M2 两项中危缺陷后再进行真机复验和合并。**

| 严重程度 | 数量 | 摘要 |
| --- | --- | --- |
| 高危 | 0 | 未发现会导致误发、重复粘贴或把已粘贴报成未送的漏洞 |
| 中危 | 2 | **M1**：`idle.py` 等待期间 `not reachable` / `locked` 未重置 `Stillness.since`，导致退出全屏／UAC 后 0 秒放行且与 `waiting.py` 语义不一致（实测复现）；<br>**M2**：放行后粘贴前瞬时锁屏再解锁时，`check()` 只抛 `Interrupted` 且不记锁屏标志，回到 `wait_idle()` 后会在解锁后继续投递，违反「锁屏即终止、解锁不补送」契约（实测复现） |
| 低危／尾项 | 4 | **L1**：放行后忽略 `held` 对 Windows 合理，但对 Mac 属于额外放宽（Mac `press()` 不改全局修饰键、不查全屏）且放宽了两条 Mac 测试；<br>**L2**：`windows/activity.py` 钩子线程就绪等待超时后未清理线程、`PostThreadMessageW` 未检返回值（原有遗留）；<br>**L3**：`waiting.py` 锁屏提示仍复用 `win32.locked` 键名；<br>**L4**：`windows/desktop.py` 残留未使用签名 `IsWindow`、`InputWatcher` 构造与挂载间微小空窗及文档同步尾项 |

---

## 二、问题清单（按严重程度排序）

### [M1] 中危（实测复现）：`IdleWatcher._observe()` 等待期间未在 `not reachable` 或 `locked` 时重置 `Stillness.since`

- **文件与行号**：`src/aichat_mcp/idle.py:73`（对照 `src/aichat_mcp/waiting.py:104`）
- **现状代码**：
  ```python
  # src/aichat_mcp/idle.py:73
  moved = self._still.see(state, now, restart=state.held)
  if moved or state.held or not state.reachable or state.locked:
      self._armed = False
  ```
- **触发方式（已用内存脚本实测复现）**：
  1. 以 `ActivitySample(0, None, reachable=False)`（无历史空闲时长，且桌面处于全屏放映／全屏游戏／UAC 不可达状态）进入 `wait_idle(5, 5.0)`，超时抛 `Busy`。
  2. 在这 5 秒内 `restart=state.held` 始终为 `False`，导致 `Stillness.since` 一直停在 `0.0`，不可达期间被照常计入空闲时长。
  3. 第 5.0 秒桌面刚恢复 `reachable=True`，再次进入 `wait_idle(5, 20.0)`，实测输出：`After 5s unreachable (idle_seconds=None): now=5.0, still.since=0.0`，随后 `waited=0.00s` 即立刻放行。
  4. 当 `state.locked=True` 且无键鼠计数变化时，同样不重置 `Stillness.since`（与 M2 叠加后会直接 0 秒放行）。
- **后果**：
  - 全屏演示或 UAC 弹窗刚退出的瞬间，可能 0 秒缓冲立即抢走焦点切窗；
  - 前台规则（`idle.py:73`）与后台排队规则（`waiting.py:104` 明确传 `restart=not state.reachable`）语义不一致。
- **修复建议**：
  - 将 `idle.py:73` 改为 `moved = self._still.see(state, now, restart=state.held or not state.reachable or state.locked)`。
  - 注：因为放行后 L71–72 已将 `state` 替换为 `held=False, reachable=True`，此修改仅在等待期间（`_waiting=True`）对 `not reachable` 生效，不会影响放行后目标窗口本身全屏的场景；而放行后锁屏时同步重置 `since` 也是安全的。
  - 核对影响：现有测试 `tests/test_input_wait.py:53-69` 中 `clock.now=2` 后调用 `wait_idle(5, 8)`，`2 + 5 = 7 <= 8`，逻辑依然通过且语义更严密；建议新增一条用例验证「不可达期间不累计空闲，恢复可达后需重新停手满 5 秒」。

---

### [M2] 中危（实测复现）：放行后、粘贴前「瞬时锁屏再解锁」不再终止投递，违反「解锁后不补送」契约

- **文件与行号**：`src/aichat_mcp/idle.py:74-83`、`src/aichat_mcp/chatbox.py:101-135`、`src/aichat_mcp/macos/desktop.py:111-135`
- **触发方式（已用内存脚本实测复现）**：
  1. `wait_idle(5, 10.0)` 在 `t=1.0` 放行（`_armed=True`, `_waiting=False`）。
  2. 在**尚未粘贴**前（例如刚切窗口、打开链接或准备剪贴板时），系统短暂锁屏（`locked=True`）。
  3. `user.check()` 按新版逻辑抛出 `Interrupted`（旧版 `system.py` 在 `check()` 中直接抛 `ValueError(locked_message)`）。
  4. 外层 `chatbox._deliver` 捕获 `Interrupted` 并归还剪贴板（最多重试 2 次），回到 `while True` 再次调用 `user.wait_idle(IDLE, deadline)`。
  5. 若在此窗口内屏幕解除锁定（例如快速解锁／Touch ID／Apple Watch／屏保取消），实测 `wait_idle()` 看到 `locked=False` 后直接返回成功（且叠加 M1 在 `now=1.00` 即刻放行），继续完成投递。
- **后果**：
  - 违背 `src/aichat_mcp/system.py:106` 及 `win32.locked` 提示文案承诺（「电脑锁屏了，没有送，解锁以后也不会自动送」）。
  - 需肯定本次改动的正确动机：**粘贴之后**锁屏必须让 `check()` 走 `Interrupted` 路径，让 `chatbox._check_and_send` / `macos.paste_verified` 记作「已粘贴未回车、禁止重试」，绝不能抛 `ValueError("锁屏")` 误报成未送。
- **修复建议**：
  - 在 `IdleWatcher` 中增加实例状态 `self._seen_locked = False`：
    - `_observe()` 中一旦观察到 `state.locked` 为真，置 `self._armed = False` 且 `self._seen_locked = True`；
    - `check()` 保持抛 `Interrupted`（保护**粘贴后**锁屏路径不被误报为未送或重发）；
    - `_wait()` 首行改为 `if state.locked or self._seen_locked: raise ValueError(self._locked_message)`。
  - 这样**粘贴前**一旦锁过屏，即便退回 `wait_idle()` 时屏幕已经解锁，仍会立刻终止并报锁屏；**粘贴后**锁屏则依然安全收尾、记作 `auto=False`、不重试，两全其美。

---

### [L1] 低危（代码分析／推断）：放行后一刀切忽略 `held`，对 Windows 合理但对 Mac 属于额外放宽

- **文件与行号**：`src/aichat_mcp/idle.py:71-72`、`src/aichat_mcp/macos/activity.py:103-118, 138-139, 176-217`、`tests/test_input_wait.py:61-65`、`tests/test_macos_activity.py:125-127`
- **分析**：
  - **Windows 侧合理**：Windows 的 `SendInput` 会真实改变全局修饰键状态，且全屏 VS Code 会使 `SHQueryUserNotificationState` 返回 `AWAY(2)`；放行后只看低级键鼠钩子（过滤 `OURS`）和锁屏，是避免工具自己打断自己的必要设计。
  - **Mac 侧差异**：Mac 的 `press()` 使用 `CGEventPostToPid` 定向发键，**不会改变全局硬件／会话的修饰键和鼠标按键状态**；且 Mac 的 `reachable()` 定义为 `not self.locked() and not _held()`，**本身不包含全屏检测**。因此 Mac 放行后若 `_held()` 为真（含按住修饰键或鼠标 5 键之一），只可能来自真人操作。
  - **风险评估（定为低危）**：Mac 放行后真人刚开始按键或按鼠标时，`CGEventSourceCounterForEventType` 的 `flagsChanged`(12) 或鼠标按下事件(1/3/25) 通常会同步增加计数而被 `stamp` 变化捕获；仅在按住状态不伴随新计数变化时失去 `held` 二级兜底。同时，前端-Mac 原有的两条测试（`test_held_and_unreachable_defer_but_lock_ends_the_delivery`、`test_session_input_and_reachability_guard_every_step`）中关于放行后 `held`/`reachable` 打断的断言已按新规则放宽。
- **建议**：
  - 若为了两系统共用同一套极简规则而保留该取舍，建议在 `idle.py` 和 `macos/activity.py` 注释中显式记录该前提（Mac 侧依赖事件计数捕获按键／鼠标按下起点），并请前端-Mac 在真机复测时补测「放行后按住修饰键／鼠标键」场景确认无漏判。
  - 另顺带记录一处原有代码特征：`macos/activity.py:117-118` 中 `locked=not available and self.locked()` 若在 `reachable()` 与本行之间发生瞬时锁屏会因短路延后一次采样才看到（不影响最终安全，属于旧逻辑）。

---

### [L2] 低危（代码分析／推断，原有遗留）：`windows/activity.py` 钩子线程超时未清理及 `PostThreadMessageW` 未检返回值

- **文件与行号**：`src/aichat_mcp/windows/activity.py:97-106, 125-138`
- **触发方式**：高负载下线程启动超过 3 秒，`self._ready.wait(3)` 返回 `False` 后 `__enter__` 抛 `ValueError("win32.no_hook")`；Python 的 `with` 语句不会调用 `__exit__`。若该后台线程随后继续执行 `SetWindowsHookExW` 并进入 `GetMessageW` 阻塞循环，系统级 `WH_KEYBOARD_LL` / `WH_MOUSE_LL` 钩子将保持挂载直至进程退出。此外 `__exit__` 未检查 `PostThreadMessageW` 返回值。
- **后果**：极低概率下残留低级键鼠钩子（属原 `win32.py` 遗留逻辑，并非本次拆分引入）。
- **建议**：增加 `self._stopping = threading.Event()`，`__enter__` 失败前先置位并尝试调用 `self.__exit__()`；`_run()` 在挂钩前和进消息循环前检查 `self._stopping.is_set()`，确保失败路径同样干净卸载。

---

### [L3] 低危（代码核对／实测）：`waiting.py` 锁屏提示仍沿用 `win32.locked` 键名

- **文件与行号**：`src/aichat_mcp/waiting.py:131`
- **现象**：`if desktop.locked(): return FAILED, i18n.tr("win32.locked")`。实查两份 `messages.json`，`win32.locked` 文案本身不含「Windows」字样，不会造成错误指引，但键名带 `win32.` 且与 Mac 前台 `mac.locked` 文案措辞略有差异。
- **建议**：后续随多平台文案整理统一为平台无关键名（不阻塞本次合并）。

---

### [L4] 信息／低危（实测核对）：拆分残留与文档尾项

1. **`src/aichat_mcp/windows/desktop.py:30`**：声明了 `user32.IsWindow.argtypes = [w.HWND]`，但全包未调用 `IsWindow`（原 `win32.py` 遗留死代码，无害）。
2. **`src/aichat_mcp/windows/activity.py:89, 99`**：`_last_real` 在 `__init__` 读取 `_idle_seconds()`，而 `_started` 在 `__enter__` 钩子挂好后更新，两者间有极短空窗；因 `exclusive()` 实例化后立刻进入 `with` 且有 `WATCH=1.0` 秒兜底，风险极低，可在 `__enter__` 挂钩后用 `max(self._last_real, now - _idle_seconds())` 收口。
3. **文档同步尾项**（按委托帖，待本轮核查收尾后更新）：
   - `README.zh-CN.md:103` 仍写着 `win32.py`（待改为 `windows/activity.py`）；
   - `docs/frontend/frontend_plan.md:37` 仍写着「当前只有 Windows 实现 `win32.py`」（可提醒前端同步）；
   - `docs/api/architecture.html` 已实测 `24` 模块框、`0` 重叠、`7` 按钮且 `test_architecture.py` 通过；后续第三方复核更新时可顺手在 `system` 框补列 `UnconfirmedPaste`，并微调 `doctor` 步骤中关于 Mac 端走 `desktop is None` 的旧描述。

---

## 三、已核查通过（未发现漏洞）的部分

1. **`windows/` 拆分完整性（AST 自动化比对，实测通过）**：
   - 将 `HEAD:src/aichat_mcp/win32.py` 与新包 `src/aichat_mcp/windows/{activity,desktop,clipboard}.py` 逐项比对：**0 个函数丢失、0 个类丢失、0 个 Win32 `argtypes`/`restype` 64 位签名丢失**。
   - 核实三个子模块各自创建的 `WinDLL` 实例均在模块内部声明了所需的全部 64 位指针／句柄签名，不存在跨模块漏声明导致的 64 位句柄截断风险。
   - `pyproject.toml` 使用 `[tool.setuptools.packages.find]`（`where = ["src"]`），`windows/` 与 `macos/` 子包均可自动纳入打包。
2. **`waiting.py` 改用 `Stillness` 的等价性（逐行核对 + 测试通过）**：
   - 在 `idle_seconds=None` 条件下，`_Turn._rest`、`_Turn.come` 对空闲计时、全屏重算、`InUse` 退避（60s / 300s / 最多 5 次）、`Unkeepable`（剪贴板版本号监控）、`Busy`（5s 退避）的行为与旧实现完全等价。
   - `_rest()` 中比旧版多调用一次 `desktop.reachable()`，无副作用。
3. **`macos/activity.py` 变动核对（`git diff` 实测）**：
   - 仅改模块文档注释、将 `IdleWatcher` 导入迁至 `aichat_mcp.idle` 及增加两行分节注释，所有函数实现确未改动。
4. **粘贴后防重发与剪贴板归还护栏（逐行追踪）**：
   - Windows 粘贴后遇用户打断或锁屏：`chatbox._check_and_send` 捕获 `(Interrupted, _LostFocus)`，返回 `False, paste.user_busy`，归还剪贴板，记 `record(auto=False)`，绝不重试。
   - Mac 粘贴后遇用户打断或锁屏：`macos/desktop.py` 的 `paste_verified` 在 `pasted=True` 后捕获 `Interrupted` 且不重抛，归还剪贴板，返回 `(seen, restored, False)`，记 `record(auto=False)`，绝不重试，也不会将已粘贴报成未送。
5. **改过的测试核对**：
   - `tests/test_waiting.py` 中 `test_nobody_at_the_desk_is_not_a_pause` 把成功分支的期限从已过期的 `past` 改为 `time.monotonic() + 5`，合理（修复旧实现到期仍放行的松懈点）；新增 `test_after_the_pause_only_the_hooks_count` 覆盖了放行后全屏／修饰键不打断、钩子／锁屏打断及临放行瞬间用户操作防漏。
   - `tests/test_input_wait.py` 与 `tests/test_macos_activity.py` 两处放行后断言变化详见 **L1**，均与交付帖说明一致。

---

## 四、实测验证记录与未验边界

### 实测执行结果（Windows，Python 3.14.3，只读不改）

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 全套自动化测试 | `python -m pytest -q` | **167 passed, 25 skipped**（32.07s，含 `test_architecture.py`） |
| 类型检查（默认 Windows） | `pyright src tests` | **0 errors, 0 warnings** |
| 类型检查（Darwin） | `pyright --pythonplatform Darwin src tests` | **0 errors, 0 warnings** |
| 类型检查（Linux） | `pyright --pythonplatform Linux src tests` | **0 errors, 0 warnings** |
| 类型检查（Python 3.12） | `pyright --pythonversion 3.12 src tests` | **0 errors, 0 warnings** |
| 架构图布局核对 | Node mock DOM 边界框检测 `docs/api/architecture.html` | **24 模块、0 重叠、7 工具按钮** |
| Win32 拆分符号与签名比对 | AST 对比 `HEAD:win32.py` 与 `windows/*.py` | **0 缺失函数／类／64 位签名** |
| 边界复现脚本 | 内存驱动 `IdleWatcher`（M1 / M2 场景） | **M1、M2 均稳定复现** |

### 未验范围（本轮不计入实测通过）

- Windows 上软件重启后用新代码进行的真实桌面投递、全屏切换、真实锁屏与键鼠打断实测；
- macOS 真实机器及 GitHub Actions macOS Runner（本地跳过 25 条依赖 macOS 框架的测试）。
