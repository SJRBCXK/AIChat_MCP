# 聊天框所在的软件窗口

> 一种窗口一个 `<宿主>.json`，代码用 [`hosts.py`](../hosts.py) 按键取。软件改了名字、窗口标题的格式，只改这里。`agents/` 里的位置用 `host` 指到这里的文件名。

怎么切窗口、按键、打开链接、用命令面板，都是「怎么操作」，写在代码里，不放这里。

| 键 | 意思 |
| --- | --- |
| `name` | 提示里给人看的名字 |
| `windows.<系统>` | 在这个系统上怎么认出它的窗口，`<系统>` 是 Python 的 `sys.platform`。`win32` 要写窗口类名 `class`、标题里一定有的字 `title`，和程序名 `program`。打开对话后标题里没有软件名的，`title` 写空的，只靠程序名认。`program` 可以带上一级文件夹、用 `*`，如 `app/Claude.exe`，因为有的软件和它的命令行同名；它也用来认出本工具是谁启动的 |
| `apps.<系统>` | 软件包叫什么，可以写几个。现在只有 Mac（`darwin`）用，自检到应用程序文件夹里找，读版本和能接哪些链接 |
| `windows.darwin` | `bundle` 列出可定位和接收链接的应用包标识，`program` 列出启动程序路径后缀。空对象表示该位置尚未接入 Mac 窗口投递，自检仍可检查安装包 |
| `windows.darwin.webview` | Mac 网页输入框和会话标记规则。诊断、预填和回车共用，单独匹配网页标记不能授权投递 |
| `extensions` | 插件装在用户文件夹里的哪儿，`{{id}}` 是插件编号，`*` 是版本。只有自检用；不装插件的软件不写 |
| `title.shows_project` | 写 `false` 表示标题里没有项目名，所有项目共用一个窗口，找窗口时不看项目名。标题正好是 `name` 的，当作停在首页，没有打开对话 |
| `title.separator` | 标题各段之间用什么隔开。标题里没有项目名时，是对话名和软件名之间的；没有软件名就不写 |
| `title.after_project` | 项目名后面可能带的说明，如 `(工作区)`。软件的语言不一定和项目一样，各种语言都列上，前面的空格也要写上 |
| `title.<系统>` | 可选。标题含本系统的 `separator` 时，先去掉末尾完整匹配 `app_names` 的应用名（可省略），再从末尾核对项目名和工作区后缀。前面各段都保留为标签名。核对失败就停止匹配。未配置这条规则或标题不含该分隔符时，沿用 `title.separator` |

## Mac 的 VS Code 插件诊断与投递

`webview_evidence(place, conversation, focus)` 接收登记位置的配置、预期会话编号和一份 `WebviewFocus` 采样。调用方先确认项目、前台窗口及控件归属。采样中的 `ancestors` 和 `pages` 从输入框向外排列。原始网址可能包含私密参数，不应记入日志。

- `role`、`ancestors` 和各插件的 `class` 或 `label` 用来排除编辑器、终端与搜索框。`workbench` 匹配主窗口最外层网页。只有实测过的插件才配置弹窗的 `auxiliary`。
- `frame` 指定两层扩展网页的协议、路径、扩展名和容器编号参数。两层必须同源且属于同一扩展和容器。`webview.extensions` 按位置配置中 `open` 链接的扩展名取规则，完整匹配并忽略 ASCII 大小写。
- `session_query` 指向内页的会话参数。额外嵌入本地网页的插件用 `purpose`、`nested_frame` 和 `local_path` 核对视图、嵌套层及回环地址中的会话路径。容器编号不能用作会话编号。
- `empty_paragraph` 表示已实测该插件以单个换行和一个空段落表示空输入框。缺少控件结构或只读到换行符时停下。
- `method` 限定此插件可投递的登记位置。当前支持 Codex 和 Antigravity 的 `sidebar`、Claude Code 的 `window`。三家都要求登记本地会话编号。其他位置仍可诊断。
- `copy` 用于两个侧栏。`menu`、`submenu`、`item` 分别列出按钮、复制子菜单和目标命令的固定文案。`expand_with_arrow` 表示子菜单聚焦后可能仍需右方向键。`link` 是复制结果模板，Codex 为本地深度链接，Antigravity 为会话编号本身。粘贴前、自动回车前分别核对本次复制结果和登记编号。
- Claude Code 独立弹窗须同时匹配登记标题、`session_query` 和唯一可用的 `session_button`。空态提示 `placeholder` 还要核对静态子节点和发送按钮。
- `attachments` 列出附件或选区控件的 CSS 类名前缀，构建后缀变化时仍避让。`attachment_actions` 列出移除按钮的文案前缀。配置了 `send_button` 的插件，空框时要求该按钮禁用，回车前要求已启用。

结果为 `UNCONFIRMED`（无法确认）、`INPUT_ONLY`（只认出输入框）、`DIFFERENT_ID`（编号不符）或 `MATCHING_ID`（采样时的编号相符）。切换页面时旧参数可能短暂保留，即使编号相符也不能据此粘贴或发送。
