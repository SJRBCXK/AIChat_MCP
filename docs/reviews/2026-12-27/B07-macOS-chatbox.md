# AIChat MCP 的 macOS 聊天框投递设计

> **B07 技术设计与真机验收指南** · 2026-12-27 · 适用 Intel 和 Apple Silicon  
> 基线为 [AIChat_MCP 0.3.0 · c182097](https://github.com/SJRBCXK/AIChat_MCP/tree/c182097b06364d96923c616e4658cd7708f1dbb2)。本文供实现和评审使用，Mac 真机结果仍为 **0/9**。文中的 M1 至 M9 指测试编号，与芯片型号无关。  
> 建议放在 `docs/backend/B07-macOS-chatbox.md`。进度以 [后端计划 B07][plan] 为准。仓库链接固定到本次核对的提交，移到其他目录也能打开。

**实现结论。** 沿用 `register → notify → chatbox`，为 macOS 写一个 `MacDesktop`，让三家插件共用。迁移时要分别验证三个问题：打开的是哪个窗口，显示的是哪个会话，键盘焦点在哪个控件。只验证前台应用名，无法避免把通知贴进另一个项目、终端或搜索框。

| 接手任务 | 先读 | 完成标志 |
| --- | --- | --- |
| 在 Mac 上第一次跑项目 | [环境与自检](#setup) | 确认解释器、宿主、扩展版本和链接接收方 |
| 做 VS Code 插件 | [M1 至 M6](#vscode) | 同一项目开两个窗口，仍能唯一定位目标会话 |
| 做独立桌面端 | [M7 至 M9](#desktop) | 分别验证 Claude 的两种入口、ChatGPT 本地会话与 Antigravity |
| 写系统适配层 | [接口表](#api) 和 [投递保护](#guards) | 19 个方法都有明确行为，失焦或打断不会误发 |
| 做回归和验收 | [测试清单](#tests) | 每个位置有独立证据，失败时能定位到哪一步 |

**证据标记**　「现有」表示基线代码或项目已经记录的行为。「官方」表示厂商公开文档。「建议」表示拟实现方案。「待测」表示还需要在对应 Mac 版本上确认。Windows 已通过的项目不计入 Mac 结果。

<a id="setup"></a>

## 1. 在测试机上建立基线

### 1.1 只读检查

在本地登录的图形桌面中测试。第一轮只用一个本地文件夹和测试会话。保持 VS Code 设置同步关闭，保留已有配置。不要从 Windows 或另一台 Mac 拷贝 `.collab/`、虚拟环境或插件目录。每台机器分别安装、建联。

在仓库根目录运行以下命令。前两条检查当前进程看到的架构。第三条直接从源码运行，避免尚未安装包时找不到模块。这里的 `-B` 避免生成字节码缓存。

```bash
uname -m
python3 -c 'import platform,sys; print(sys.version.split()[0], platform.machine(), sys.executable)'
(cd src && python3 -B -m aichat_mcp doctor)
```

- 需要 Python 3.12 及以上。Intel 通常为 `x86_64`，M 系列原生进程通常为 `arm64`。如果 M 系列上看到 `x86_64`，先检查终端或解释器是否经 Rosetta 启动。
- `doctor` 不依赖 `mcp`。目前 Mac 分支可以读应用包信息，但 `system.current()` 在未登记 Darwin 时返回 `None`。看见应用版本不代表能切窗口。
- 本机命令可能显示用户名和路径。对外提交时只用经过核对的脱敏结果。不要贴原始环境变量、会话 ID、聊天标题、剪贴板或完整链接。

### 1.2 安装测试环境

在新检出的仓库根目录运行。若已有专用虚拟环境，直接使用其解释器。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[test]"
.venv/bin/python -m pytest -q
.venv/bin/python -P -m aichat_mcp doctor
```

从另一个项目调用时，把 `doctor` 后面的可选参数换成该协作项目的绝对路径。需要看 MCP 请求元信息时，再分别从三家客户端调用 `doctor`。终端自检没有客户端请求上下文。

### 1.3 安装位置与可复查的版本

| 对象 | 默认位置或查法 | 注意事项 |
| --- | --- | --- |
| 应用包 | `/Applications/`、`~/Applications/` | `doctor._packages()` 目前只查这两处。非标准目录要单独确认 |
| 应用身份 | `<App>.app/Contents/Info.plist` | 读 `CFBundleIdentifier`、`CFBundleExecutable`、`CFBundleShortVersionString` 和 `CFBundleURLTypes` |
| VS Code 稳定版 | `/Applications/Visual Studio Code.app` | 用户设置在 `~/Library/Application Support/Code/User/`，重点看 `settings.json` 和 `keybindings.json` |
| 稳定版扩展 | `~/.vscode/extensions/<扩展ID>-*/package.json` | 查看 `contributes.commands`、`contributes.keybindings` 的 `mac`、`key` 和 `when`。磁盘可能留有旧版 |
| Insiders | `Visual Studio Code - Insiders.app`、`~/.vscode-insiders/extensions/` | 另测 `vscode-insiders://`。基线扩展目录和链接模板按稳定版写，不自动混用 |
| 项目状态 | `<目标仓库>/.collab/addresses.json` | 本机私有。`conversation` 是窗口会话编号，`session` 是后台 CLI 专用编号 |
| 角色与策略 | `<目标仓库>/docs/collab/roles.json` | 用已有角色测试。保留自动通知次数限制 |

用以下命令核对已安装的扩展和应用包。`code` 需要按 [VS Code 的 Mac 安装说明][vsmac] 加入 PATH。找不到 `code` 不代表没装编辑器。

```bash
code --version
code --list-extensions --show-versions |
  grep -Ei '^(anthropic\.claude-code|openai\.chatgpt|google\.google-antigravity)@'

python3 - <<'PY'
from pathlib import Path
import plistlib

names = ("Visual Studio Code", "Visual Studio Code - Insiders",
         "Claude", "ChatGPT", "Codex", "Antigravity", "Antigravity IDE")
for base in (Path("/Applications"), Path.home() / "Applications"):
    for name in names:
        info = base / (name + ".app") / "Contents" / "Info.plist"
        if not info.is_file():
            continue
        data = plistlib.loads(info.read_bytes())
        schemes = {scheme for row in data.get("CFBundleURLTypes", [])
                   for scheme in row.get("CFBundleURLSchemes", [])}
        print(name, data.get("CFBundleIdentifier"), data.get("CFBundleExecutable"),
              data.get("CFBundleShortVersionString"), sorted(schemes))
PY
```

此脚本只读取应用声明。两个应用都声明同一协议时，还要按第 5 节查询系统实际会选谁。`doctor` 内部不得启动上述外部命令。

### 1.4 MCP 启动配置与后台程序

**桌面或插件调用 AIChat** 时，由客户端启动本地 Python 进程。**AIChat 向已打开的会话投递** 时，才用到本设计的窗口操作。前者成功可以用 `check(mark_read=false)` 验证，后者必须另测。

| 客户端 | 配置入口 |
| --- | --- |
| Claude Code | 在项目根目录用下面的 `claude mcp add` 示例登记，再在目标插件里验证可见性 |
| Claude Desktop | `~/Library/Application Support/Claude/claude_desktop_config.json`，或该版本的本地扩展管理入口 |
| Codex | `~/.codex/config.toml` 中的 `[mcp_servers.aichat]`。独立 ChatGPT 的普通云端聊天不由此配置覆盖 |
| Antigravity | 先从实际插件的 MCP 设置打开配置。官方列出全局 `~/.gemini/config/mcp_config.json` 和工作区 `.agents/mcp_config.json`，还要核对工作区信任状态 |

只在需要添加服务时执行或合并下列片段，不覆盖其他服务器。`/Users/NAME/AIChat_MCP` 换成本机仓库绝对路径。图形应用启动子进程时，不依赖 shell 的别名、`~` 展开或虚拟环境激活。

```bash
claude mcp add --scope user aichat -- "$PWD/.venv/bin/python" -P -m aichat_mcp
```

```json
{
  "mcpServers": {
    "aichat": {
      "command": "/Users/NAME/AIChat_MCP/.venv/bin/python",
      "args": ["-P", "-m", "aichat_mcp"]
    }
  }
}
```

```toml
[mcp_servers.aichat]
command = "/Users/NAME/AIChat_MCP/.venv/bin/python"
args = ["-P", "-m", "aichat_mcp"]
```

后台 CLI 单列为 B05。先核对 `command -v claude`、`command -v codex`、`command -v agy`。需要时为 MCP 进程配置 `AICHAT_CLAUDE`、`AICHAT_CODEX`、`AICHAT_ANTIGRAVITY`，取值是可执行文件绝对路径。用 `file -L` 检查本机二进制或解释器架构。不要只按文件时间挑选另一架构的扩展内置程序。

参考 [仓库安装说明][readme]、[Claude Desktop 本地 MCP][mcp]、[Google MCP 配置][agymcp] 和 [VS Code CLI][vscli]。

<a id="code"></a>

## 2. 仓库入口与改动边界

下列路径相对 `src/aichat_mcp/`。**0.3.0 使用 `chatbox.py` 和 `places`，旧版 `vscode.py`、`methods` 的说明已过时。** 先读 [源码目录][src]、[位置配置说明][agents] 和 [宿主配置说明][hosts]。

| 文件 | 接手时看哪里 | 建议改动 |
| --- | --- | --- |
| `server.py`、`addresses.py` | `register`、`seek`、`locate`、`Address.missing` | 保留现有 MCP 入参。核对重连与重名窗口，拒绝旧句柄误命中 |
| `conversations.py` | `current`、`exists`、`running`、`from_url`、`link` | 复用编号解析和白名单，不把任意 URL 直接交给系统 |
| `agents/{claude,codex,antigravity}.json` | `conversation` 与 `places.<method>` | 管理会话来源、URI 和聚焦动作。M5、M9 两处都要改主修饰键 |
| `hosts/{vscode,claude,chatgpt,antigravity}.json` | `apps.darwin`、`windows.win32` | 增补 `windows.darwin`，按实测记录标识符、程序路径规则 |
| `hosts.py` | `runs`、`launcher`、`shows`、`heading` | 分离平台标题格式，验证 Stable 和 Insiders 不串窗 |
| `delivery.py`、`router.py` | `notify`、`pick` | 同软件的 `native` 可能先被选中。验收要确认实际走的是 `chatbox` |
| `chatbox.py` | `send → _deliver → _paste → _check_and_send` | 保留一次投递流程、读回、剪贴板恢复与记账。把按键映射和控件核验放到合适的边界 |
| `system.py`、拟新增 `macos.py` | `Desktop`、`UserInput`、`SYSTEMS`、`current` | 完成 Darwin 实现后延迟导入。`win32.py` 只作行为参考 |
| `doctor.py`、`waiting.py` | `_packages`、`_opens`、`_allowed`、`_send` | 自检保持只读。锁屏终止，排队期间重新检查状态 |
| `languages/{zh-CN,en}/messages.json` | 搜索 `windows_only`、`window_needs_windows`、`win32.locked` | 增加两种语言的权限、焦点、重连失败消息，更新平台限制说明 |

**保留原路由。** `method="desktop"` 是登记位置，实际通道仍为 `chatbox`。`app="codex"` 的桌面宿主叫 `chatgpt`。窗口投递失败后不自动改走 `cli`，否则可能启动另一个有写权限的会话。测试期间保持 `auto_send=false`。

<a id="vscode"></a>

## 3. VS Code 插件的六种登记位置

### 3.1 会话编号与打开路径

下面的模板逐项取自基线 [Claude 配置][ca]、[Codex 配置][co]、[Antigravity 配置][ag]。它们是**仓库已经采用的路由**。VS Code 提供 [URI 处理机制][uri]，每家扩展自行解释路径和参数。扩展能被唤起，不等于它仍接受这个版本的会话路径。

| 规则 | 调用来源与会话证据 | 打开目标的模板 |
| --- | --- | --- |
| V1 · Claude | `CLAUDE_CODE_SESSION_ID`，还要匹配 `CLAUDE_CODE_ENTRYPOINT=claude-vscode` | `vscode://anthropic.claude-code/open?session={{conversation}}` |
| V2 · Codex | MCP 请求元信息 `threadId` | `vscode://openai.chatgpt/local/{{conversation}}` |
| V3 · Antigravity | MCP 请求元信息键 `antigravity.google/conversation_id` | `vscode://google.google-antigravity/open-conversation?cascadeId={{conversation}}` |

`{{conversation}}` 由程序替换。使用 `conversations.current()` 检查调用者身份，避免代登记时绑到发起方。已有 `exists()` 只允许 `[A-Za-z0-9_-]+`，并检查下表的本机记录。Mac 首次测试若找不到，先查实际安装版本、用户目录和自定义数据根目录，不能直接跳过存在性检查。

| 软件 | 基线在用户主目录下查找的模式 |
| --- | --- |
| Claude | `~/.claude/projects/*/{{conversation}}.jsonl` |
| Codex | `~/.codex/sessions/*/*/*/*{{conversation}}.jsonl` |
| Antigravity | `~/.gemini/antigravity/conversations/{{conversation}}.db` |

### 3.2 六种位置的操作顺序

| 编号 | `app / method` | 先定位，再聚焦 | Mac 真机需要证明 |
| --- | --- | --- | --- |
| M1 | `claude / tab` | 激活 VS Code 主窗口，开 V1，等登记标题重新出现 | 从编辑器、其他标签页和侧栏出发都回到相同会话的输入框 |
| M2 | `claude / window` | 选独占窗口，开 V1。主窗口可能短暂前置，按登记标题重新枚举 | 目标窗口能重新取得焦点。不能只开着唯一的主窗口就登记为独占 |
| M3 | `codex / sidebar` | 开 V2，确认仍是目标项目，再运行 `Codex: Open Codex Sidebar` | 侧栏收起、展开或已聚焦时都打开同一个本地会话，不落到首页 |
| M4 | `codex / window` | 开 V2，核对独占窗口标题与输入框，不发送侧栏命令 | 先确认该版真的支持独立窗口。基线的 Windows 版也未实机通过此项 |
| M5 | `antigravity / sidebar` | 开 V3，命令面板运行 `View: Focus Status Bar`，确认已经离开输入框，再按 `⌘L` | 输入框已经聚焦时不收起面板，编辑器有选区时不附加代码或当前文件 |
| M6 | `antigravity / window` | 开 V3，按标题唤回独占窗口，验证焦点 | 单独确认窗口能否创建、链接会落在哪个窗口。Windows 基线也待测 |

**先跑 M1、M3、M5。** 三者可覆盖标签页、直接打开侧栏、先移走焦点再切换侧栏三种操作。再跑 M2、M4、M6。凡链接引发确认框、工作区信任提示、登录页或选窗弹窗，都把控制权交回用户。不要让后续模拟的 Return 确认这些弹窗。

### 3.3 按键与命令 ID

| 动作 | Windows 基线 | Mac 建议 | 限制 |
| --- | --- | --- | --- |
| 命令面板 | `F1` | `⌘⇧P` | [VS Code 默认快捷键][keys]。外部自动化优先避开功能键媒体映射 |
| 全选、复制、粘贴 | `Ctrl+A/C/V` | `⌘A/C/V` | 每次发键前核对前台窗口与控件类型 |
| Claude 的 Focus Input | `Alt+Y` | `⌘Esc` | [官方定义][ckeys]为切换焦点。仅在明确处于编辑器时考虑使用，M1、M2 默认不补按 |
| Codex 打开侧栏 | 命令面板 | 命令面板 | [命令 ID][okeys] 为 `chatgpt.openSidebar`。不要用 `chatgpt.newChat` |
| Antigravity 切换焦点 | `Ctrl+L` | `⌘L` | [官方默认方案][gkeys]，命令 ID 为 `antigravity.toggleChatFocus`。先查 `antigravity.keybindingScheme` |
| 确认、取消、清除选区 | `Enter`、`Esc`、方向键 | `Return`、`Esc`、方向键 | 选区清理沿用有字按右、空框按左的处理，避免右键接受灰色建议。先检查焦点仍在原控件 |

**命令标题和命令 ID 的用法不同。** 当前 Python 通过键盘操作命令面板，粘贴的是 `>` 加可搜索的命令标题。不要直接换成内部 ID。中文界面先检查首个候选，候选缺失或不唯一时取消。若以后引入自有 VS Code 扩展，可在扩展宿主内使用 [`vscode.commands.executeCommand`][cmdapi] 调用命令 ID。它不是能在外部 Python 进程中直接调用的函数。

**建议的最小按键改动。** 在共享层为 `primary` 和 `palette` 规定含义。将 `_read_back`、`_paste`、`_run_command` 的通用组合键迁移到该映射，保留真实 `ctrl` 的语义。平台可以在 `keys` 中展开，也可由小型纯函数转换后传给现有 `keys`。选定一种实现，避免两次映射。

```python
# 提案。返回逻辑键名，具体键码由平台实现负责。
def resolve_keys(platform: str, *names: str) -> tuple[str, ...]:
    if platform not in {"win32", "darwin"}:
        raise ValueError("unsupported desktop platform")
    mac = platform == "darwin"
    if names == ("palette",):
        return ("cmd", "shift", "p") if mac else ("f1",)
    primary = "cmd" if mac else "ctrl"
    return tuple(primary if key == "primary" else key for key in names)
```

`agents/antigravity.json` 两处 `then` 都改为 `["primary", "l"]`。只改键名，保留各自的 `host`、`open`、`command` 和 `titled`。如果用户改了快捷键，先按实际生效的绑定测试，不覆盖个人文件。

### 3.4 一次真实建联怎么测

在已初始化的测试项目里，让接收方从自己的 Codex 侧栏调用 `register`。下方是 MCP 参数示例，测试时换成真实绝对路径和已有角色名。不要把 `conversation` 或 `hwnd` 当作 MCP 参数传入。

```json
{
  "repo": "/Users/NAME/Projects/demo",
  "name": "后端",
  "app": "codex",
  "method": "sidebar",
  "auto_send": false
}
```

1. 记录是否拿到编号、候选窗口数和注册结果。若项目有多个候选，使用 `window` 显式选择。它接收窗口标题片段或由当前实例给出的数字字符串。
2. 切到同一工作区的另一个会话。从另一家客户端创建一条测试帖，补完正文，再用实际帖位置调用 `notify(repo, sender, to, post, summary, trigger)`。只在用户本轮直接发起时用 `trigger="user"`，回复通知时沿用收到的六位标记。
3. 确认原会话唯一收到一次预填，另一个会话和代码文件均未变化。用 `check(mark_read=false)` 只能证明帖子可读，不能证明刚才的窗口投递正确。
4. 分别关闭侧栏、切换标签、打开同名项目并重启编辑器复测。没有取得编号的侧栏登记即使能显示面板，也不能记作「重连通过」。

<a id="desktop"></a>

## 4. 独立桌面软件的三个登记位置

M7 至 M9 沿用相同的 `chatbox` 流程。桌面端标题通常没有项目名，不能用 `repo.name` 作为唯一筛选条件。下表列出候选 Bundle ID，**以本机 Info.plist 与实际运行进程为准**。同一应用可能有主窗、快捷输入框、设置页和多个独立窗口。

| 编号 | 应用与候选 Bundle ID | 基线策略与证据 | Mac 验收重点 |
| --- | --- | --- | --- |
| M7a | Claude Chat · `com.anthropic.claudefordesktop` | [官方][clink] `claude://claude.ai/chat/{{conversation}}`。`app=claude`、`method=desktop`，登记普通对话的 `chat_url` 和 `chat_name` | 排除 Quick Entry。对话被删除或无权限时可能回到列表，必须核对标题。改名后重新建联 |
| M7b | Claude Code · 同上 | 仓库使用 `claude://resume?session={{conversation}}`。当前官方公开的是新建 `claude://code/new`，旧会话恢复路径按版本验证 | 核对 `~/.claude/sessions/*.json` 中运行会话能否唯一匹配。恢复失败不能新建替代 |
| M8 | 新版 ChatGPT · `com.openai.codex` | [官方][olink] `codex://threads/{{conversation}}` 直达本地会话。宿主 `chatgpt`，登记 `app=codex` | 标题可能只有 ChatGPT。可用 `⌘⌥L` 复制当前深链，在内存比较技术 ID。此核验是提案，需保护剪贴板 |
| M9 | Antigravity App · `com.google.antigravity` | 基线按标题匹配后聚焦。[官方][gapp] `⌘L` 或 `⌘I` 聚焦消息框。未核实已有会话的公开直达 URI | 区分 `Antigravity IDE.app`。首页、托盘、重名和分屏需单测。禁止将新建链接当恢复链接 |

- **M7 算一个登记位置，分别记录两次结果。** Claude 普通对话优先通过客户端可用的 `read_conversation` 取得当前 URL 与标题。没有该工具时由用户提供自己的普通会话地址，不要求创建公开分享链接。用 `conversations.from_url` 校验地址。Code 转发场景要匹配 `name`、`entrypoint=claude-desktop`、`status=busy`，仅唯一结果可用。不能把普通聊天的链接套到 Cowork 历史任务上。
- **M7、M8 的离开再返回。** 基线在目标标题已显示时可能先开 `claude://claude.ai/new?surface=chat` 或 `codex://threads/new`，随后开目标链接以恢复焦点。Mac 要检查这一步是否生成空对话、改变草稿或触发确认。能直接恢复就优先减少动作。不要把通知正文写进 URL。
- **M9 的可选增强。** 基线没有应用内搜索回退。若增加 [`⌘K` 会话搜索][gsearch]，按完整标题和项目唯一匹配，排除归档项。搜索还匹配消息正文，禁止盲选第一条。无法确认时停在原状态，提示用户先打开目标。
- **命中同一个应用仍可能选错窗口。** M7 的 [快捷输入小窗][quick]、M8 的侧聊和 M9 分屏都需要单独识别。若深链只打开应用首页，不能继续粘贴。

<a id="api"></a>

## 5. macOS 系统适配层

### 5.1 接口选择与权限

建议先做只读探测，再接入实际操作。以 [`system.py`][system] 中的类型为准。基础实现可选原生框架桥接，或在确认依赖方案后使用 PyObjC 的 AppKit、ApplicationServices、Quartz 绑定。基线尚未决定引入 PyObjC。不要让可选桌面依赖成为 `doctor`、文档工具或 CLI 的导入前提。

- **辅助功能。** 使用 [`AXIsProcessTrustedWithOptions`][trust] 做静默检查，不弹授权窗。未授权时提示到「系统设置 → 隐私与安全性 → 辅助功能」核对实际发起操作的程序。终端测试通过后，还要从 VS Code、桌面客户端及等待任务各测一次。
- **输入监控。** 仅在实现确实需要监听时验证该权限。只记活动发生和时间，不记按键内容、坐标或剪贴板历史。事件监听无法启动或中途失效时，终止本次自动操作。
- **屏幕录制。** 主流程不抓屏，不把屏幕录制列为默认前提。若尝试读取其他进程的窗口图层信息，单独核验系统限制。AppleScript 经 System Events 控制其他应用时还可能涉及自动化授权。
- **Electron。** 若系统只暴露外层窗口，可在单独的交互测试中按 [Electron 官方说明][electron] 尝试 `AXManualAccessibility`。这会改变应用状态，不能放进 `doctor`。设置成功仍需检查是否能访问具体输入框。

### 5.2 逐项实现 Desktop 协议

下表是 API 选型建议。Swift、C 和 Python 绑定中的符号拼写会有差异。优先查 [NSRunningApplication][running]、[AXUIElement][ax]、[CGEvent][event] 及 [NSPasteboard][paste]。代码合并前逐项对照协议返回类型和异常语义。

| 序号 | 现有方法 | 推荐实现与失败行为 |
| --- | --- | --- |
| 01 | `windows(host)` | 按 Bundle ID 获取 `NSRunningApplication`，用 PID 构造 `AXUIElementCreateApplication`，读 `AXWindows`。仅返回可见、可识别的候选 `Window` |
| 02 | `inspect(host)` | 枚举范围比 `windows` 宽，包含隐藏、未命中项。返回 `Seen` 版本、类别和布尔值。无权限要与未运行区分 |
| 03 | `opens(scheme)` | 用 `NSWorkspace.urlForApplication(toOpen:)` 查询测试 URI 的默认接收者，只查不启动。布尔值只能证明有处理器，业务层还要核对身份 |
| 04 | `launched_by()` | 通过进程 API 由近到远查询父进程路径，遇到退出、权限不足或环路即停。不要读取命令行参数或整份环境 |
| 05 | `check_privilege(hwnd)` | 静默检查 AX 信任和目标可访问性。对话框、权限不足或目标已失效时给出可操作的错误 |
| 06 | `activity()` | 提供可比较的最近活动标记，供 `waiting` 两次比较。不能直接返回不断增长的空闲秒数。远程输入单测 |
| 07 | `reachable()` | 检查当前图形会话能否安全交互。锁屏、系统弹窗、跨空间切换中、状态不明时不发键 |
| 08 | `locked()` | 单独验证锁屏和快速切换用户的判据。禁止把短时失焦视作锁屏。无法可靠判断时中止，不能在解锁后补发 |
| 09 | `exclusive(timeout)` | 用户私有目录内为同一图形桌面设置跨项目文件锁，可用 `fcntl.flock`。持锁时建立 `UserInput`，退出必释放监听、按键和锁 |
| 10 | `activate(hwnd)` | 重新解析目标，必要时解除最小化、激活应用、执行 `AXRaise`。等到真实前台一致。AX 调用返回成功不足以证明已置前 |
| 11 | `open_link(url)` | 先验证模板、接收应用和协议，再用 `NSWorkspace` 打开。手测可以用 `/usr/bin/open` 的独立参数。不可拼 shell 字符串 |
| 12 | `foreground()` | 读 `NSWorkspace.frontmostApplication` 和该进程 `AXFocusedWindow`，映射回同一套窗口标识。读不到不能沿用上次结果 |
| 13 | `keys(*names)` | 使用 Quartz 键盘事件，按序按下、逆序松开。为自己的事件打标，异常时也释放修饰键。`cmd`、`ctrl`、`option` 分开 |
| 14 | `read_clipboard()` | 从 `NSPasteboard.general` 读回 `(文本或 None, 是否含其他格式)`。不要把读取异常当空文本 |
| 15 | `save_clipboard()` | 按项目和类型备份可以无损还原的数据。备份前后复查 `changeCount`。敏感、延迟提供或未知格式在清空前拒绝 |
| 16 | `restore_clipboard(saved)` | 按原顺序恢复项目和类型。写入前确认版本归属；若写入失败，让共享层按原策略处理 |
| 17 | `write_clipboard(text)` | 写入纯文本，返回写完后的 `changeCount`。不假设计数只增加一次 |
| 18 | `clipboard_version()` | 返回 `changeCount`，只比较版本变化，不假设能据此识别写入者 |
| 19 | `pause(seconds)` | 提供可替换的短等待。焦点和回读使用有上限的轮询，不阻塞处理 AX 或 Quartz 事件的运行循环 |

**另有三个 `UserInput` 约定。** `interrupted` 表示上次空闲等待结束后是否被打断。`wait_idle(seconds, deadline)` 要同时等待用户停手和修饰键释放，超时抛 `Busy`。`check()` 在关键动作前发现外部输入时抛 `Interrupted`。监听自身模拟按键会造成无限退让，必须用受控事件标记单测。等待任务从后台线程运行，需验证 AppKit 线程要求、回调生命周期与事件循环，不能依赖终端前台环境。

### 5.3 窗口身份与重连

**建议兼容 `Window(hwnd: int, title: str)`，先不改磁盘格式。** 把 `hwnd` 解释为本机定位提示。禁止把 Python 对象地址、进程 PID、临时数组下标或 AX 对象指针作为跨进程唯一窗口号。

1. 每次枚举得到 Bundle ID、PID、窗口的 AX 对象、角色、标题和最小化状态。可检查 `AXRole`、`AXSubrole`、`AXTitle`、`AXMinimized`。排除工具面板、浮层和确认框。`AXMainWindow` 只作参考，前台判定用 `AXFocusedWindow`。
2. 如能以公开接口把系统窗口号与 AX 对象**唯一关联**，可将正整数窗口号用作短期提示。若关联不可靠，使用进程内非零随机令牌表，跨实例按失效处理，重新走 `addresses.seek`。令牌只在持有映射的实例内解析，不能根据数字猜。
3. 多个 MCP 进程共享一个项目。若采用进程内令牌，同时调整 `_taken`、显式窗口选择和 `_still_right` 的冲突判断。必须保证重建映射后独占窗口仍然独占。无法证明唯一时要求重新建联。
4. `seek` 只读，`locate` 才能在唯一重匹配后刷新登记。重新打开 URI 后可能换窗。当前 `_bring_out` 取首窗、`_open_conversation` 取首个同标题的实现，在 Mac 多窗口下要先排除歧义。自动化不得仅因 `windows[0]` 存在就发键。
5. 跨进程窗口验证通过后才登记 `SYSTEMS["darwin"] = "aichat_mcp.macos.MacDesktop"`。若没有可选库，`current()` 或工厂需优雅退回不可用状态，保留 `doctor._packages` 的无依赖分支。

### 5.4 宿主配置示例

以下是拟加入 `hosts/vscode.json` 的 **`windows.darwin` 子对象**，字段 `bundle_ids` 和 `roles` 是提案，当前代码尚未读取。将该对象并入 `windows`，保留 `win32`、`apps`、`title` 和 `extensions`。主程序名以 `CFBundleExecutable` 实测结果替换。

```json
{
  "darwin": {
    "bundle_ids": ["com.microsoft.VSCode", "com.microsoft.VSCodeInsiders"],
    "roles": ["AXWindow"],
    "program": [
      "Visual Studio Code.app/Contents/MacOS/Electron",
      "Visual Studio Code - Insiders.app/Contents/MacOS/Electron"
    ]
  }
}
```

- `hosts.runs()` 会用 `program` 后缀匹配启动链。只写 `Electron` 会误认别的应用。核实插件宿主的 Helper 层级，避免把桌面端自带的 CLI 误识别为桌面应用。
- `hosts.shows()` 和 `heading()` 当前按 `title.separator` 切段。先观察 Mac 的 [窗口标题设置][layout]，覆盖中文、英文、工作区后缀、项目名带分隔符和没有应用名的标题。需要平台覆盖时在 `hosts.py` 明确读取平台配置，保留原字段作回退。
- 稳定版与 Insiders 同时安装时，首先核实应用身份及协议映射。不能只把 `vscode://` 字符串全局替换成另一个 scheme。先确认目标版本装有对应扩展，以及窗口和链接归属同一版本。

<a id="guards"></a>

## 6. 从定位到回车的保护条件

**以下是 Mac 端建议的行为，包含对基线的加强。** 前台窗口相同只能说明人还在这个窗口内。命令面板、编辑器、终端、侧聊和主聊天输入框都可能在同一窗口中。

| 阶段 | 必须确认 | 没有证据时怎么做 |
| --- | --- | --- |
| 进入投递 | 地址仍有效、发往指定宿主、具备权限、没有锁屏 | 退出并说明原因，不另起 CLI |
| 链接导航 | 鼠标键盘仍空闲、协议落在目标应用、目标窗口唯一 | 不在确认框按回车。失效 ID 提醒重新建联 |
| 准备命令 | 命令面板已可见且搜索结果唯一 | 取消命令，不把命令标题贴进编辑器 |
| 检查输入框 | `AXFocusedUIElement` 属于目标聊天区域，排除搜索、文件、终端和其他输入框 | 禁止发送 `⌘A`、`⌘V` 或 Return，先提示手动确认 |
| 检查草稿 | 输入框为空，没有未确认的附件或已选中草稿 | 有字抛 `InUse`。读不到、复制超时或只有附件时停止 |
| 一次粘贴 | 当前窗口、会话、输入框和剪贴板版本均未被替换 | 提交粘贴动作后即进入不可自动重投阶段 |
| 读回与发送 | 全文与期望一致，`auto_send=true`，没有用户打断，发送键符合客户端设置 | 保留预填或报告不确定，不能重复粘贴或盲按 Return |
| 结束 | 只恢复仍由本次操作持有的剪贴板，按实际回车情况记账 | 用户新复制的内容优先。归还失败要明确报告 |

### 6.1 区分空输入框和无法读取

基线 `_read_back` 用全选复制后等待剪贴板变化，有些空框不会产生复制事件。Mac 上还可能是权限、Webview 延迟或误聚焦。建议内部增加三态结果 `EMPTY / NONEMPTY / UNKNOWN`。仅在已确认目标输入框且有可靠空值证据时返回 `EMPTY`。读取 `AXValue` 前要确认控件允许读取，区分「成功取得空串」与「属性不支持」。不要采集整棵聊天记录。

若 AX 无法识别 Webview 输入框，先记录角色、子角色和可读属性名的脱敏摘要。测试同一个控件在空、非空、选中文字、有附件、灰色建议五种状态下的表现，再决定是否启用自动化。只得到一条 `AXTextArea` 或一个空字符串都不够。

### 6.2 超时、重试与剪贴板

- 现有 `chatbox.py` 使用 `IDLE=5` 秒、`MAX_WAIT=40` 秒、`AGAIN_WAIT=8` 秒。打开链接先等 `SETTLE=2.5` 秒，再至多查 `TRIES=10` 次。Mac 首轮沿用并记录实际耗时，后续优先按界面状态结束等待。
- 粘贴前被打断可在归还剪贴板后退让。首次投递的 `Busy` 由 `delivery.notify` 处理，排队任务另有 `waiting.py` 策略。权限错误、目标不明确和粘贴后读回不确定均不得当成普通忙碌重投。
- 基线 `_check_and_send` 最多核对五轮，允许 CRLF 转 LF，不能随意 `strip()` 或丢弃空格。`_NotSeen` 记录 `auto=False`。已模拟回车只说明发出了按键，不证明对方收到或执行了任务。
- 先备份剪贴板，再执行命令面板粘贴或深链复制。用户途中复制新内容就保留新内容。密码管理器、文件剪切、复杂表格和无法完整恢复的多类型数据都要在改写前停下。剪贴板同步会产生额外版本变化，不能仅凭文本相同推断属于自己。
- `doctor` 不创建锁文件、不打开深链、不写 AX 属性、不安装事件监听、不触发权限申请。桌面探测与自检分开。日志仅记录阶段、耗时、版本、候选数量、脱敏错误类别和结果。

<a id="tests"></a>

## 7. 实施顺序与验收

### 7.1 建议拆成四次改动

| 次序 | 交付范围 | 合并前验证 |
| --- | --- | --- |
| 1 | 只读探测、宿主识别、标题解析、权限状态 | 无授权也能跑 `doctor`，返回诊断且没有副作用 |
| 2 | 主修饰键映射、窗口身份、焦点与剪贴板保护 | 假桌面覆盖失败分支，Windows 快捷键与旧地址回归通过 |
| 3 | 插件 M1、M3、M5，再做 M2、M4、M6 | 每项先手动验证 URI，再测预填。M4、M6 不能创建独立窗口时记录具体版本限制 |
| 4 | Claude 普通聊天和 Code、ChatGPT、Antigravity | 完成 M7a、M7b、M8、M9。更新后端计划与配置说明中的实测版本 |

对照 [现有测试目录][tests]。优先跑下列测试，再跑完整测试。类型检查和 Markdown 检查按 [CI 配置][ci] 执行。测试机工具版本以当前分支配置为准。

```bash
.venv/bin/python -m pytest -q tests/test_conversations.py tests/test_desktop_apps.py \
  tests/test_notify.py tests/test_waiting.py tests/test_doctor.py
.venv/bin/python -m pytest -q
```

建议新增 `tests/test_macos.py`，把原生调用封装成可替换对象，使没有图形桌面的 CI 也能验证逻辑。真实剪贴板、键鼠、跨桌面测试分开运行，不让普通单元测试抢占开发者桌面。

### 7.2 每种位置都要走的测试

| 用例 | 操作 | 预期结果 |
| --- | --- | --- |
| T01 正常预填 | 在测试项目发一条含中文、换行、引号和标记的通知 | 只出现一份，逐字一致，默认不按回车 |
| T02 同窗切换 | 先打开目标，再切到旁边的会话、终端、搜索或编辑器 | 回到原会话且只写入输入框。无法确认就停止 |
| T03 多窗同名 | 打开同名仓库或两个同标题窗口，加入一个快捷输入小窗 | 唯一定位或明确报歧义，不取第一项 |
| T04 目标失效 | 用测试会话模拟旧编号、已删除的会话、改名和重启 | 不落到新会话。能证明唯一才更新旧地址，否则重新建联 |
| T05 草稿 | 测文字、全选文字、图片附件、灰色建议 | 不覆盖草稿，不自动接受建议，附件状态不明就停止 |
| T06 真人打断 | 等待时按住修饰键，粘贴前移动鼠标，粘贴后切窗 | 前两种退让，最后一种不再补贴、不回车 |
| T07 剪贴板 | 测纯文本、富文本、文件、多项目、途中另复制 | 可完整还原才借用，用户新内容保留。只用模拟敏感内容 |
| T08 并发与锁屏 | 两个项目同时通知，等待时锁屏或切换用户 | 互斥生效，锁屏终止，解锁后不突发旧通知 |
| T09 语言与布局 | 中文和英文界面，中文输入法，不同键位方案，分屏和全屏 | 不选错命令、不误附加代码，不把焦点判到其他面板 |
| T10 自动发送 | 只在获准的测试会话开启，分别模拟精确匹配、多一字、读回超时 | 仅精确匹配且焦点稳定时回车一次。其余不发，不降级 |
| T11 权限与弹窗 | 拒绝辅助功能，首次打开扩展 URI，接收应用不正确 | 报错或手动处理，不自动批准、不继续发送 |
| T12 架构 | Intel 原生和 Apple Silicon 原生分别跑；如用 Rosetta 则单列 | 同一逻辑在各环境可复现。只测一种时，另一种保持未测 |

### 7.3 可复制的真机记录

每个版本组合复制一张表。记录日期、macOS 版本、芯片、解释器架构、宿主和插件版本、界面语言、键位方案、测试人员代号。状态统一写「未测 / 通过 / 失败 / 受限」。失败注明 T 编号、最后成功步骤和脱敏错误类型。

| 编号 | 目标 | 重连或定位 | 输入框与预填 | 打断与恢复 | 自动回车 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | Claude 标签页 | 未测 | 未测 | 未测 | 未测 | 主窗口 |
| M2 | Claude 独立窗 | 未测 | 未测 | 未测 | 未测 | 短暂跳主窗 |
| M3 | Codex 侧栏 | 未测 | 未测 | 未测 | 未测 | 侧栏已开与收起 |
| M4 | Codex 独立窗 | 未测 | 未测 | 未测 | 未测 | 检查是否支持 |
| M5 | Antigravity 侧栏 | 未测 | 未测 | 未测 | 未测 | 原有选区与焦点 |
| M6 | Antigravity 独立窗 | 未测 | 未测 | 未测 | 未测 | 检查是否支持 |
| M7a | Claude 普通聊天 | 未测 | 未测 | 未测 | 未测 | URL 与标题 |
| M7b | Claude Code 桌面 | 未测 | 未测 | 未测 | 未测 | 恢复链接 |
| M8 | ChatGPT 本地会话 | 未测 | 未测 | 未测 | 未测 | 可否回读链接 |
| M9 | Antigravity App | 未测 | 未测 | 未测 | 未测 | 仅按标题时的限制 |

两项 M7 都通过才记一个位置通过。每种位置在真实 Mac 上实际收、发各一次，确认接收方看见同一条标记，再将结果写回 [B07][plan]。自动测试、客户端能启动和能调用 MCP 均不能代替真机收发。

### 7.4 出错时先查哪里

| 症状 | 首先核对 |
| --- | --- |
| 终端能运行，插件看不到 AIChat | MCP 配置中的绝对解释器路径、`-P`、安装环境与工作区信任。重启对应 MCP 服务后从客户端调用 `doctor` |
| `doctor` 能看到版本，不能建联 | `system.SYSTEMS` 是否登记 Darwin、可选依赖是否加载、权限是否属于实际发起者 |
| 一个窗口都匹配不到 | `apps.darwin`、Bundle ID、Helper 路径、标题分隔符和 `hosts.shows` |
| 链接只打开首页 | 查 `conversation` 来源、本机存在性、协议默认应用、首次确认框和扩展版本。禁止继续粘贴 |
| Antigravity 面板关闭或附加代码 | `keybindingScheme`、`when`、状态栏是否真的取得焦点、编辑器原选区 |
| 预填进去了但没有发出 | 先查 `auto_send`、读回是否精确、焦点是否变化。不要马上再通知 |
| Intel 能运行但 M 系列失败，或反过来 | 原生解释器、虚拟环境、原生依赖与 CLI 架构。重建该机环境后再查 UI 行为 |

**平台支持提示。** [OpenAI 公告][intel] 将 2027-01-15 列为 Intel Mac 上 ChatGPT 桌面版、Codex CLI 和 IDE 扩展的官方支持截止日。已有安装不等于届时立即停用。Intel 结果要注明版本，M3、M4、M8 的长期兼容性优先在原生 Apple Silicon 上复测。

## 8. API 与原始资料索引

以下入口按用途整理，外部文档于 2026-12-27 核对。厂商文档会更新。遇到差异时，记录实装版本、扩展清单和复现步骤，再调整对应配置。

| 主题 | 一手资料与源码 |
| --- | --- |
| 项目基线 | [B07 接手说明][plan] · [系统协议][system] · [聊天框流程][chatbox] · [会话识别][conv] · [地址管理][addr] |
| Apple 窗口与权限 | [进程与应用][running] · [AX 对象][ax] · [窗口列表][wins] · [聚焦窗口][focus] · [置前动作][raise] · [辅助功能授权][access] |
| Apple 输入与链接 | [事件][event] · [事件来源][source] · [剪贴板变化计数][paste] · [默认 URL 接收应用][nsurl] · [Electron 可访问性][electron] |
| VS Code | [URI Handler][uri] · [命令调用][cmdapi] · [快捷键规则][binding] · [窗口布局][layout] |
| Claude | [插件命令][ckeys] · [桌面链接][clink] · [Code 桌面窗口][cdesk] · [Quick Entry][quick] |
| OpenAI | [Codex 插件命令][okeys] · [桌面命令与深链][olink] · [Intel 支持时间][intel] |
| Google | [VS Code 插件][gkeys] · [桌面快捷键][gapp] · [会话检索][gsearch] · [MCP 配置][agymcp] |

[plan]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/docs/backend/backend_plan.md#b07
[readme]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/README.zh-CN.md
[src]: https://github.com/SJRBCXK/AIChat_MCP/tree/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp
[agents]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/agents/README.md
[hosts]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/hosts/README.md
[system]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/system.py
[chatbox]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/chatbox.py
[addr]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/addresses.py
[conv]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/conversations.py
[ca]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/agents/claude.json
[co]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/agents/codex.json
[ag]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/src/aichat_mcp/agents/antigravity.json
[tests]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/tests/README.md
[ci]: https://github.com/SJRBCXK/AIChat_MCP/blob/c182097b06364d96923c616e4658cd7708f1dbb2/.github/workflows/tests.yml
[vsmac]: https://code.visualstudio.com/docs/setup/mac
[vscli]: https://code.visualstudio.com/docs/configure/command-line
[uri]: https://code.visualstudio.com/api/references/vscode-api#window.registerUriHandler
[cmdapi]: https://code.visualstudio.com/api/references/vscode-api#commands.executeCommand
[keys]: https://code.visualstudio.com/docs/reference/default-keybindings
[binding]: https://code.visualstudio.com/docs/configure/keybindings
[layout]: https://code.visualstudio.com/docs/configure/custom-layout
[ckeys]: https://code.claude.com/docs/zh-CN/vs-code-settings
[clink]: https://support.claude.com/en/articles/14729294-open-claude-desktop-with-a-link
[cdesk]: https://code.claude.com/docs/en/desktop
[quick]: https://support.claude.com/en/articles/12626668-use-quick-entry-with-claude-desktop-on-mac
[mcp]: https://modelcontextprotocol.io/docs/2026-07-28/develop/build-server
[okeys]: https://learn.chatgpt.com/docs/ide/commands
[olink]: https://learn.chatgpt.com/docs/app/commands
[intel]: https://help.openai.com/en/articles/20001756-end-of-intel-mac-support-for-chatgpt-and-codex
[gkeys]: https://antigravity.google/docs/ide/extensions/vscode/
[gapp]: https://antigravity.google/docs/cheatsheet/
[gsearch]: https://antigravity.google/docs/search/
[agymcp]: https://antigravity.google/docs/mcp/
[running]: https://developer.apple.com/documentation/appkit/nsrunningapplication
[ax]: https://developer.apple.com/documentation/applicationservices/axuielement_h
[wins]: https://developer.apple.com/documentation/applicationservices/kaxwindowsattribute
[focus]: https://developer.apple.com/documentation/applicationservices/kaxfocusedwindowattribute
[raise]: https://developer.apple.com/documentation/applicationservices/kaxraiseaction
[trust]: https://developer.apple.com/documentation/applicationservices/1459186-axisprocesstrustedwithoptions
[access]: https://support.apple.com/en-az/guide/mac-help/mh43185/mac
[event]: https://developer.apple.com/documentation/coregraphics/cgevent
[source]: https://developer.apple.com/documentation/coregraphics/cgeventsource
[paste]: https://developer.apple.com/documentation/appkit/nspasteboard/changecount
[nsurl]: https://developer.apple.com/documentation/appkit/nsworkspace/urlforapplication%28toopen%3A%29-7qkzf
[electron]: https://www.electronjs.org/docs/latest/tutorial/accessibility
