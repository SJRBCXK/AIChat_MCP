"""通知调度入口模块（``notify``）：校验目标往来帖、「下一步」点名、触发编号与回信地址，再交由 ``router`` 所选通道发送；桌面持续占用时转入 ``waiting`` 排队。

本模块与具体投递通道解耦，新增通道无需修改此处逻辑。
"""

import time
from functools import partial
from pathlib import Path

from aichat_mcp import i18n, posts, rounds, router, waiting
from aichat_mcp.addresses import load_addresses
from aichat_mcp.posts import asks, read_posts
from aichat_mcp.project import find_role, in_project_language, read_roles
from aichat_mcp.system import Busy, Desktop

MAX_SUMMARY = 300


@in_project_language
def notify(
    repo: Path, sender: str, to: str, post: str, summary: str, *, trigger: str, desktop: Desktop | None = None
) -> str:
    """校验帖子状态、触发来源与接收方登记地址后投递通知；条件不满足或发送失败时抛出 ``ValueError``。"""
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
    if me.machine != other.machine:
        raise ValueError(i18n.tr("notify.elsewhere", to=other.name))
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
    channel = router.pick(addresses.get(me.id), address)
    lines.append(i18n.word("notice.closing_cli", name=other.name) if channel.background else i18n.word("notice.closing"))
    lines.append(i18n.word("notice.automatic", code=code) + rounds.mark(code))
    text = "\n".join(lines)
    notice = waiting.Notice(
        other.id, anchor, text, time.time(), sender=me.id, code=code, by_user=by_user, seen=posts.has_read(repo, other.id, anchor)
    )
    if channel.again and waiting.ahead(repo, other.id, anchor):  # 前面还有没送的，不能插队
        result = waiting.add(repo, notice)
    else:
        record = partial(rounds.record, repo, code, other.id, by_user=by_user)
        try:
            result = channel.send(repo, address, anchor, text, record=record, desktop=desktop)
        except Busy:
            if channel.again is None:
                raise
            result = waiting.add(repo, notice)
    if me.id not in addresses:
        result += i18n.tr("notify.no_reply_address")
    return result
