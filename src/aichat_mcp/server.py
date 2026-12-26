"""MCP 协议适配层：通过 ``stdio`` 暴露六个协作工具，负责参数校验、安全标注与错误转换，业务逻辑均下沉至独立模块。"""

import functools
import io
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from aichat_mcp import addresses, apps, cli, delivery, i18n, progress, records, rounds, scaffold
from aichat_mcp.posts import check as check_posts
from aichat_mcp.posts import drafts
from aichat_mcp.project import in_project_language, project_language
from aichat_mcp.system import Desktop


def create_server() -> MCPServer:
    """构建 ``MCPServer`` 实例，注册六个协作工具并附加 MCP ``ToolAnnotations`` 安全标注与异常转换包装。"""
    # 这时还不知道是哪个项目，所以工具说明用电脑的语言
    descriptions = {
        init: i18n.tr(
            "tool.init", languages=i18n.join(i18n.languages()),
            agents=i18n.join(role["agent"] for role in scaffold.default_roles().values()),
        ),
        new: i18n.tr("tool.new", types=records.post_types()), check: i18n.tr("tool.check"), register: _describe_register(),
        notify: i18n.tr("tool.notify"), stop: i18n.tr("tool.stop"),
    }
    server = MCPServer("aichat", instructions=i18n.tr("tool.instructions"))
    for tool, description in descriptions.items():
        # 仅 notify 会与外部窗口或子进程交互，标记为破坏性／开放世界操作以提示客户端确认；其余工具仅操作项目内文档与本地状态
        outward = tool is notify
        notes = ToolAnnotations(
            read_only_hint=False, destructive_hint=outward, idempotent_hint=tool is init, open_world_hint=outward
        )
        server.tool(description=description, annotations=notes)(_explain_errors(tool))
    return server


def _describe_register() -> str:
    """``register`` 的说明，各家软件的差别照 ``agents/`` 里的设置写。"""
    known = apps.names()
    return i18n.tr(
        "tool.register", apps=i18n.join(known), defaults=i18n.join(f"{app} {apps.setting(app, 'methods')[0]}" for app in known),
        programs=i18n.join(apps.setting(app, "cli.program") for app in known if apps.setting(app, "cli")),
        chats="".join(
            "\n" + i18n.tr("register.find_chat", app=app, how=apps.wording(app, "native.find"))
            for app in known if apps.setting(app, "native")
        ),
    )


def _explain_errors(tool: Callable[..., str]) -> Callable[..., str]:
    """将业务层 ``ValueError`` / ``OSError`` 转换为 ``ToolError``，确保 MCP 客户端向模型说清楚出错的原因。"""

    @functools.wraps(tool)
    def wrapped(*args: object, **kwargs: object) -> str:
        try:
            return tool(*args, **kwargs)
        except (ValueError, OSError) as error:
            raise ToolError(str(error)) from error

    return wrapped


def main() -> None:
    """命令行主入口：支持 ``stop`` 紧急叫停、``progress`` 刷新进度表，默认以 ``stdio`` 传输启动本地 MCP 服务。

    ``stdio`` 模式下，进程从标准输入读取客户端发来的 JSON-RPC 2.0 请求，向标准输出写出响应帧，
    不监听任何网络端口；SDK 日志统一输出至标准错误，避免污染协议流。
    """
    if isinstance(sys.stdout, io.TextIOWrapper):  # 英文系统的管道写不了中文，换成转义，不能因此报错退出
        sys.stdout.reconfigure(errors="backslashreplace")
    if sys.argv[1:2] == ["stop"]:  # 用户自己在终端里也能叫停：python -m aichat_mcp stop [项目目录]
        print(stop(str(Path(*sys.argv[2:3]).resolve())))
        return
    if sys.argv[1:2] == ["progress"]:  # 手改计划后想马上看到：python -m aichat_mcp progress [项目目录]
        if problem := progress.refresh(Path(*sys.argv[2:3]).resolve()):
            sys.exit(problem)  # 原因写到标准错误，退出码为 1
        print(i18n.tr("progress.refreshed", file=progress.FILE))
        return
    create_server().run(transport="stdio")


def init(
    repo: str,
    name: str,
    backend: str = "",
    frontend: str = "",
    reviewer: str = "",
    backend_folder: str = "",
    frontend_folder: str = "",
    backend_prefix: str = "",
    frontend_prefix: str = "",
    language: str = "",
) -> str:
    """给项目搭好协作文档，已有的文件不动。"""
    path = _repo(repo)
    created, kept = scaffold.init_project(
        path, name, backend=backend, frontend=frontend, reviewer=reviewer,
        backend_folder=backend_folder, frontend_folder=frontend_folder,
        backend_prefix=backend_prefix, frontend_prefix=frontend_prefix, language=language,
    )
    is_new = not (path / progress.FILE).exists()
    problem = progress.refresh(path)
    if is_new and not problem:
        created = sorted([*created, progress.FILE])
    with i18n.speaking(project_language(path)):
        lines = [i18n.tr("init.created", count=len(created)), *(f"- {file}" for file in created)]
        if kept:
            lines += [i18n.tr("init.kept", count=len(kept)), *(f"- {file}" for file in kept)]
        if "CLAUDE.md" in created:
            lines.append(i18n.tr("init.next"))
        return "\n".join([*lines, *scaffold.missing_rows(path), *filter(None, [problem])])


@in_project_language
def new(
    repo: str,
    kind: Literal["post", "log", "plan"],
    role: str,
    title: str,
    type: str = "",
    topic: str = "",
    reply_to: str = "",
    anchor: str = "",
) -> str:
    """开一条帖子、执行记录或计划事项，正文留给 Agent 填。"""
    path = _repo(repo)
    if kind == "post":
        record = records.new_post(path, role, title, type, topic=topic, reply_to=reply_to, anchor=anchor)
        hint = i18n.tr(
            "new.post_hint", content=i18n.word("post.content"), impact=i18n.word("post.impact"), next=i18n.word("post.next")
        )
    elif kind == "log":
        record = records.new_log(path, role, title, anchor=anchor)
        hint = i18n.tr("new.log_hint")
    else:
        record = records.new_plan_item(path, role, title)
        hint = i18n.tr("new.plan_hint")
    return "\n".join([
        i18n.tr("new.where", where=record.where),
        i18n.tr("new.fill", placeholder=record.placeholder, hint=hint),
        *record.reminders,
        *filter(None, [progress.refresh(path)]),
    ])


@in_project_language
def check(repo: str, role: str, mark_read: bool = True) -> str:
    """列出没看过的帖子、没写完的草稿和后台任务的进展。"""
    path = _repo(repo)
    posts = check_posts(path, role, mark_read=mark_read)
    lines = [i18n.tr("check.new", count=len(posts)) if posts else i18n.tr("check.none")]
    for post in posts:
        anchored = i18n.tr("check.where_anchor", where=post.where, anchor=post.anchor)
        lines += ["", f"■ {post.title}", anchored if post.anchor else i18n.tr("check.where", where=post.where)]
        if post.next_step:
            lines.append(post.next_step)
    if unfinished := drafts(path, role):
        lines += ["", i18n.tr("check.drafts"), *(f"- {post.where} {post.title}" for post in unfinished)]
    if background := cli.status(path):
        lines += ["", i18n.tr("check.background"), *(f"- {line}" for line in background)]
    return "\n".join(lines)


@in_project_language
def register(
    repo: str,
    name: str,
    app: str,
    window: str = "",
    method: Literal["", "window", "sidebar", "cli"] = "",
    auto_send: bool = False,
    chat_name: str = "",
) -> str:
    """登记一方的回信地址。"""
    address = addresses.register(
        _repo(repo), name, app, window=window, method=method, auto_send=auto_send, chat_name=chat_name, desktop=_desktop()
    )
    chat = i18n.tr("register.native", chat=address.chat_name, app=address.app) if address.chat_name else ""
    if address.method == "cli":
        review = i18n.tr("register.unreviewed") if cli.unreviewed(address.app) else i18n.tr("register.reviewed")
        text = i18n.tr(
            "register.done_cli", name=address.name, app=address.app, time=address.registered_at, review=review
        )
    else:
        text = i18n.tr(
            "register.done_window", name=address.name, app=address.app, method=address.method, title=address.title,
            switch=i18n.tr("register.on") if address.auto_send else i18n.tr("register.off"), time=address.registered_at,
        )
    if address.method == "sidebar":
        text += i18n.tr("register.sidebar")
    return text + chat


@in_project_language
def notify(repo: str, sender: str, to: str, post: str, summary: str, trigger: str) -> str:
    """把一条通知送给对方。"""
    path = _repo(repo)
    result = delivery.notify(path, sender, to, post, summary, trigger=trigger, desktop=_desktop())
    return "\n".join([result, *filter(None, [progress.refresh(path)])])


@in_project_language
def stop(repo: str) -> str:
    """叫停：结束后台任务，正在互相通知的那几方也不能再自动往下发。"""
    path = _repo(repo)
    names = cli.active(path)
    rounds.stop(path)
    running = i18n.tr("stop.running", names=i18n.join(names)) if names else i18n.tr("stop.none")
    return i18n.tr("stop.done", running=running)


def _desktop() -> Desktop | None:
    """按当前运行平台返回桌面操作实现；非 Windows 平台返回 ``None``（仅启用跨平台文档与 ``cli`` 能力）。"""
    if sys.platform != "win32":
        return None
    from aichat_mcp.win32 import Win32Desktop

    return Win32Desktop()


def _repo(text: str) -> Path:
    """校验并返回存在的目标仓库根目录绝对路径。"""
    path = Path(text)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError(i18n.tr("server.bad_repo", path=text))
    return path
