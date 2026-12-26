"""通知调度入口模块（``notify``）：校验目标往来帖与回信地址、拼装通知文本并分发至具体投递通道。

两条通道：``vscode.py``（Windows 桌面预填）与 ``cli.py``（跨平台后台命令行）。双方是同一款软件、它又有会话消息时，
这里只写好通知，由 Agent 用自带的工具发，因为 MCP 服务调不了各家软件内部的功能。
"""

import os
import time
from pathlib import Path

from aichat_mcp import apps, cli, i18n, rounds
from aichat_mcp.addresses import Address, load_addresses, locate
from aichat_mcp.posts import asks, read_posts
from aichat_mcp.project import find_role, in_project_language, read_roles
from aichat_mcp.system import Desktop
from aichat_mcp.vscode import deliver


MAX_SUMMARY = 300


@in_project_language
def notify(
    repo: Path, sender: str, to: str, post: str, summary: str, *, trigger: str, desktop: Desktop | None = None
) -> str:
    """查过帖子、地址和这次是谁开的头，再送出一条通知；不能送或没送到时抛 ``ValueError`` 说明原因。"""
    summary = " ".join(summary.split())
    if not summary:
        raise ValueError(i18n.tr("notify.no_summary"))
    if len(summary) > MAX_SUMMARY:
        raise ValueError(i18n.tr("notify.long_summary", limit=MAX_SUMMARY))
    me, other = find_role(repo, sender), find_role(repo, to)
    if me == other:
        raise ValueError(i18n.tr("notify.self"))
    anchor = post.rpartition("#")[2]
    target = next((p for p in reversed(read_posts(repo)) if p.anchor and p.anchor == anchor), None)
    if target is None:
        raise ValueError(i18n.tr("record.no_post", anchor=anchor))
    if target.pending:
        raise ValueError(i18n.tr("notify.pending", anchor=anchor))
    if not asks(read_roles(repo), target.next_step, other):
        raise ValueError(i18n.tr("notify.not_asked", name=other.name, next=i18n.word("post.next")))
    addresses = load_addresses(repo)
    if other.id not in addresses:
        raise ValueError(i18n.tr("notify.not_registered", to=other.name))

    by_user = rounds.user_spoke(repo, me.id, trigger)
    code = rounds.new_code()
    lines = [
        f"{rounds.mark(code)} " + i18n.word("notice.heading", sender=me.name, to=other.name, summary=summary),
        i18n.word("notice.address", where=f"{target.file}#{anchor}"),
    ]
    if me.id in addresses:
        lines.append(i18n.word("notice.reply_to", sender=me.name))
    address = addresses[other.id]
    native = _can_chat(addresses.get(me.id), address)
    in_background = address.method == "cli" and not native
    lines.append(i18n.word("notice.closing_cli", name=other.name) if in_background else i18n.word("notice.closing"))
    lines.append(i18n.word("notice.automatic", code=code) + rounds.mark(code))
    text = "\n".join(lines)

    if native:
        rounds.record(repo, code, other.id, auto=True, by_user=by_user)  # 之后发没发这里不知道，宁可多算一次
        how = apps.wording(address.app, "native.send", chat=address.chat_name)
        result = i18n.tr("notify.native", name=other.name, how=how, text=text)
    elif address.method == "cli":
        cli.find(address.app)  # 没装命令行就在这里报错，不算次数
        sent = time.time()
        rounds.record(repo, code, other.id, auto=True, by_user=by_user)  # 先记再送，免得对方回得太快、编号还查不到
        result = cli.deliver(repo, address, anchor, text, sent)
    elif desktop is None:
        raise ValueError(i18n.tr("notify.window_needs_windows", to=other.name))
    else:
        window = locate(repo, address, desktop)
        desktop.check_privilege(window.hwnd)
        entered, result = deliver(desktop, address, window, text)
        rounds.record(repo, code, other.id, auto=entered, by_user=by_user)
    if me.id not in addresses:
        result += i18n.tr("notify.no_reply_address")
    return result


def _can_chat(mine: Address | None, other: Address) -> bool:
    """能不能用软件自带的会话消息。后台会话没有试过能不能这样发，先不用。"""
    return (
        mine is not None and mine.app == other.app and bool(other.chat_name)
        and bool(apps.setting(other.app, "native")) and not os.environ.get(rounds.BACKGROUND)
    )
