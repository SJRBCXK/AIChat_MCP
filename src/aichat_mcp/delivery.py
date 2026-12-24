"""通知调度入口模块（``notify``）：校验目标往来帖与回信地址、拼装通知文本并分发至具体投递通道。

当前支持两条通道：``vscode.py``（Windows 桌面预填）与 ``cli.py``（跨平台后台命令行）。
"""

from pathlib import Path

from aichat_mcp import cli, i18n, rounds
from aichat_mcp.addresses import load_addresses, locate
from aichat_mcp.posts import read_posts
from aichat_mcp.project import find_role, in_project_language
from aichat_mcp.system import Desktop
from aichat_mcp.vscode import deliver


MAX_SUMMARY = 300


@in_project_language
def notify(
    repo: Path, sender: str, to: str, post: str, summary: str, *, user_asked: bool = False, desktop: Desktop | None = None
) -> str:
    """校验参数与轮次护栏后执行单次通知投递；校验或投递失败时抛出 ``ValueError`` 说明原因。"""
    summary = " ".join(summary.split())
    if not summary:
        raise ValueError(i18n.tr("notify.no_summary"))
    if len(summary) > MAX_SUMMARY:
        raise ValueError(i18n.tr("notify.long_summary", limit=MAX_SUMMARY))
    if sender == to:
        raise ValueError(i18n.tr("notify.self"))
    anchor = post.rpartition("#")[2]
    target = next((p for p in reversed(read_posts(repo)) if p.anchor and p.anchor == anchor), None)
    if target is None:
        raise ValueError(i18n.tr("record.no_post", anchor=anchor))
    if target.pending:
        raise ValueError(i18n.tr("notify.pending", anchor=anchor))
    addresses = load_addresses(repo)
    if sender not in addresses:
        find_role(repo, sender)
    if to not in addresses:
        raise ValueError(i18n.tr("notify.not_registered", to=to))

    lines = [
        i18n.word("notice.heading", sender=sender, to=to, summary=summary),
        i18n.word("notice.address", where=f"{target.file}#{anchor}"),
    ]
    if sender in addresses:
        lines.append(i18n.word("notice.reply_to", sender=sender))
    address = addresses[to]
    lines.append(i18n.word("notice.closing_cli", name=to) if address.method == "cli" else i18n.word("notice.closing"))
    text = "\n".join(lines)

    chain = rounds.next_in_chain(repo, sender, user_asked=user_asked)
    if address.method == "cli":
        cli.find(address.app)  # 前置校验可执行文件存在，避免失败时污染轮次状态
        rounds.remember(repo, to, chain)  # 投递前先记录轮次，防止后台进程快速回信时读不到链路
        result = cli.deliver(repo, address, anchor, text, chain.started)
    elif desktop is None:
        raise ValueError(i18n.tr("notify.window_needs_windows", to=to))
    else:
        window = locate(repo, address, desktop)
        desktop.check_privilege(window.hwnd)
        result = deliver(desktop, address, window, text)
        rounds.remember(repo, to, chain)
    if sender not in addresses:
        result += i18n.tr("notify.no_reply_address")
    return result
