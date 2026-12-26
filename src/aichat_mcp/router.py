"""通知通道路由模块：根据双方已登记的地址选择唯一投递通道，不涉足帖子校验、轮次计数与具体发送细节。

- 各软件可登记位置在 ``agents/<软件>.json`` 的 ``places`` 中声明 ``channel``，新增通道只需在 ``CHANNELS`` 注册一行。
- 单次投递仅选路一次；所选通道失败时直接报错，绝不静默降级至其他通道（避免误拉起无上下文且具备写权限的后台 CLI 会话）。
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Protocol

from aichat_mcp import chatbox, cli, i18n, native
from aichat_mcp.addresses import Address
from aichat_mcp.system import Desktop


class Send(Protocol):
    """单通道发送函数协议：成功返回给 Agent 的状态说明，失败抛出 ``ValueError``，桌面持续占用时抛出 ``Busy``。

    ``record(auto=...)`` 用于登记本条通知与自动计数（``auto=True`` 表示无需人工回车即可送达）。
    记账时机由各通道自行决定：异步／直发通道先记后发，防止对方即时回信时查不到编号；交互式通道在确认是否回车后记账；未启动投递即失败的不记账。
    """

    def __call__(
        self, repo: Path, address: Address, post: str, text: str, *, record: Callable[..., None], desktop: Desktop | None
    ) -> str: ...


@dataclass(frozen=True)
class Channel:
    """投递通道描述符。"""

    send: Send
    registered: Callable[[Address], str]  # 建联成功后的通道说明生成函数
    background: bool = False  # 目标是否处于无人值守的后台执行环境
    again: Send | None = None  # 忙时后台排队后的重投函数；非交互通道为 None


CHANNELS = {
    chatbox.CHANNEL: Channel(chatbox.send, chatbox.registered, again=partial(chatbox.send, wait=chatbox.AGAIN_WAIT)),
    cli.CHANNEL: Channel(cli.send, cli.registered, background=True),
}
NATIVE = Channel(native.send, native.registered)  # 依赖双方同款软件条件，并非独立登记位置，故不纳入 CHANNELS


def pick(mine: Address | None, other: Address) -> Channel:
    """为从 ``mine`` 到 ``other`` 的通知选择通道：满足同软件原生消息条件时走 ``NATIVE``，否则走接收方登记通道。"""
    return NATIVE if native.available(mine, other) else channel_of(other)


def channel_of(address: Address) -> Channel:
    """解析登记位置对应的通道；若配置中已移除该位置或对应通道，则抛出 ``ValueError`` 提示重新建联。"""
    channel = CHANNELS.get(address.place.get("channel", ""))
    if channel is None:
        raise ValueError(i18n.tr("notify.no_channel", name=address.name, place=address.method))
    return channel
