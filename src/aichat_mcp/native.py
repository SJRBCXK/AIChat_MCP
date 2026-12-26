"""同软件原生会话消息通道：当收发双方处于同一软件且接收方登记了 ``chat_name`` 时，返回标准正文与发送指引由 Agent 自行调用原生工具发出。"""

import os
from collections.abc import Callable
from pathlib import Path

from aichat_mcp import apps, i18n, rounds
from aichat_mcp.addresses import Address
from aichat_mcp.system import Desktop


def available(mine: Address | None, other: Address) -> bool:
    """判断当前投递是否满足同软件原生会话消息条件（云端对话及后台 CLI 会话不启用）。"""
    return (
        mine is not None and mine.app == other.app and bool(other.chat_name) and not mine.chat_url  # 云端对话不支持原生会话消息工具
        and bool(apps.setting(other.app, "native")) and not os.environ.get(rounds.BACKGROUND)
    )


def send(
    repo: Path, address: Address, post: str, text: str, *, record: Callable[..., None], desktop: Desktop | None
) -> str:
    """预先记账并拼装原生会话消息的发送指引与通知全文，交由调用方 Agent 执行。"""
    record(auto=True)  # 后续发出时机不受服务端控制，预先记账以保守计次
    how = apps.wording(address.app, "native.send", chat=address.chat_name)
    return i18n.tr("notify.native", name=address.name, how=how, text=text)


def registered(address: Address) -> str:
    return i18n.tr("register.native", chat=address.chat_name, app=address.app)
