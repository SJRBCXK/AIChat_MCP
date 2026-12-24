"""MCP 层：把五个函数暴露成工具。只管参数和回话，业务都在别的模块。"""

import functools
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from aichat_mcp import addresses, delivery, records, scaffold
from aichat_mcp.system import Desktop
from aichat_mcp.posts import check as check_posts
from aichat_mcp.posts import drafts

INSTRUCTIONS = """多个 Agent 靠项目里的 Markdown 往来帖协作。repo 一律传项目根目录的完整路径。
开工时用 check 看别人的新帖；要发帖、写执行记录或加计划事项时用 new 开头，再填正文。
用户说「建联」时用 register 登记这个聊天框；帖子写完、需要对方处理时用 notify 通知一次。"""


def create_server() -> MCPServer:
    server = MCPServer("aichat", instructions=INSTRUCTIONS)
    for tool in (init, new, check, register, notify):
        server.tool()(_explain_errors(tool))
    return server


def _explain_errors(tool: Callable[..., str]) -> Callable[..., str]:
    """SDK 只把 ToolError 的内容告诉 Agent，别的异常一律显示「执行出错」，所以在这里转一下。"""

    @functools.wraps(tool)
    def wrapped(*args: object, **kwargs: object) -> str:
        try:
            return tool(*args, **kwargs)
        except (ValueError, OSError) as error:
            raise ToolError(str(error)) from error

    return wrapped


def main() -> None:
    create_server().run(transport="stdio")


def init(
    repo: str,
    name: str,
    backend: str = "Claude",
    frontend: str = "Codex",
    reviewer: str = "Antigravity",
    backend_folder: str = "backend",
    frontend_folder: str = "frontend",
    backend_prefix: str = "B",
    frontend_prefix: str = "F",
) -> str:
    """给项目搭好协作文档：CLAUDE.md、AGENTS.md、docs/ 和 tests/README.md。已有的文件不动。

    后端和前端各有一个文件夹 docs/<folder>/，放自己的计划和执行记录；文件夹名按项目起，
    如 kernel、gui，动手前先问用户。prefix 是计划编号的前缀，如 L、D。
    """
    created, kept = scaffold.init_project(
        _repo(repo), name, backend=backend, frontend=frontend, reviewer=reviewer,
        backend_folder=backend_folder, frontend_folder=frontend_folder,
        backend_prefix=backend_prefix, frontend_prefix=frontend_prefix,
    )
    lines = [f"新建 {len(created)} 个文件：", *(f"- {path}" for path in created)]
    if kept:
        lines += [f"原来就有、没动的 {len(kept)} 个：", *(f"- {path}" for path in kept)]
    if "CLAUDE.md" in created:
        lines.append("接着和用户一起把「待填」的地方补上，再请用户定稿 CLAUDE.md。temp/ 需要自己加进 .gitignore。")
    return "\n".join(lines)


def new(
    repo: str,
    kind: Literal["帖子", "执行记录", "计划事项"],
    role: str,
    title: str,
    type: str = "",
    topic: str = "",
    reply_to: str = "",
    anchor: str = "",
) -> str:
    """开一条帖子、执行记录或计划事项。时间、锚点、链接和索引都会写好，你只填正文。

    role 是你自己：后端、前端或第三方。下面四个参数按需给：
    - type：帖子类型，如 提议、回复、确认、通知、交付、复验、结项（帖子必填）
    - reply_to：接哪一帖，写它的锚点；主题号会自动沿用
    - topic：开新主题时给简短英文名，日期会自动加上
    - anchor：想要好记的锚点时给，如 export-delivery
    """
    path = _repo(repo)
    if kind == "帖子":
        record = records.new_post(path, role, title, type, topic=topic, reply_to=reply_to, anchor=anchor)
        hint = "正文依次写 **内容**、**影响与验证**、**下一步**，各成一段。填完对方才看得到。"
    elif kind == "执行记录":
        record = records.new_log(path, role, title, anchor=anchor)
        hint = "正文写做法、验证和没动的部分。"
    else:
        record = records.new_plan_item(path, role, title)
        hint = "正文写起因、定下的事和验收。排期由用户定，定了再填主表。"
    return "\n".join([
        f"已开好：{record.where}",
        f"用编辑工具把「{record.placeholder}」这一行换成正文。{hint}",
        *record.reminders,
    ])


def check(repo: str, role: str, mark_read: bool = True) -> str:
    """看别人发了哪些你还没看过的帖子，附位置和「下一步」。role 是你自己：后端、前端或第三方。

    看过的下次不再列出；只想看一眼、不标成已读时，mark_read 传 false。
    """
    path = _repo(repo)
    posts = check_posts(path, role, mark_read=mark_read)
    lines = [f"{len(posts)} 条新帖，正文按位置去读：" if posts else "没有新帖"]
    for post in posts:
        lines += ["", f"■ {post.title}", f"位置：{post.where}" + (f"（锚点 {post.anchor}）" if post.anchor else "")]
        if post.next_step:
            lines.append(post.next_step)
    if unfinished := drafts(path, role):
        lines += ["", "你还有没写完的帖子，别人看不到：", *(f"- {post.where} {post.title}" for post in unfinished)]
    return "\n".join(lines)


def register(
    repo: str,
    name: str,
    app: Literal["claude", "codex", "antigravity"],
    window: str = "",
    session: str = "",
    method: Literal["", "window", "sidebar"] = "",
    auto_send: bool = False,
) -> str:
    """登记你自己的回信地址，别人才能把通知送进这个聊天框。只在用户说「建联」时调用。

    name 是你的角色：后端、前端或第三方；同一方的第二个会话写成 后端-2。
    找到几个窗口时会列出来，问过用户再把窗口编号传给 window，不要自己猜。
    - session：Codex 的会话编号，在终端读环境变量 CODEX_THREAD_ID
    - method：一般不填。Claude 是独立窗口 window，Codex 和 Antigravity 是侧栏 sidebar
    - auto_send：粘贴后自动回车，框里有别的字时不会回车。只有用户明确要求才打开
    """
    address = addresses.register(
        _repo(repo), name, app, window=window, session=session, method=method, auto_send=auto_send, desktop=_desktop()
    )
    text = (
        f"已登记 {address.name}：{address.app}，{address.method}，窗口「{address.title}」，"
        f"自动发送{'开' if address.auto_send else '关'}，{address.registered_at}。请用户核对窗口对不对。"
    )
    if address.method == "sidebar":
        text += "通知会进侧栏当时开着的那个会话，停在首页就会变成新会话，请提醒用户让这个会话一直开着。"
    return text


def notify(repo: str, sender: str, to: str, post: str, summary: str) -> str:
    """把一条通知送进对方的聊天框，自动带上帖子位置和你的回信地址。会短暂切换用户的窗口。

    sender 是你自己登记的名字，to 是对方的名字，post 是帖子锚点，summary 用一句话说要对方做什么。
    一帖只通知一次。没送到时把原因告诉用户，不要反复重试。
    """
    return delivery.notify(_repo(repo), sender, to, post, summary, desktop=_desktop())


def _desktop() -> Desktop:
    if sys.platform != "win32":
        raise ValueError("建联和通知目前只支持 Windows")
    from aichat_mcp.win32 import Win32Desktop

    return Win32Desktop()


def _repo(text: str) -> Path:
    path = Path(text)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError(f"repo 要写项目根目录的完整路径，而且要存在：{text}")
    return path
