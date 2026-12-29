"""macOS 桌面实现。原生框架只随本平台的桌面类加载。"""

from urllib.parse import urlsplit
from uuid import UUID

from aichat_mcp import hosts
from aichat_mcp.addresses import Address


def paste_rules(address: Address) -> dict | None:
    """登记、自检、投递共用的本地位置规则。实际操作前还要核对当前会话。"""
    if address.chat_url or not address.conversation or address.host not in hosts.names():
        return None
    try:
        if str(UUID(address.conversation)) != address.conversation:
            return None
        extension = urlsplit(address.place.get("open", "")).netloc
    except ValueError:
        return None
    rules = hosts.setting(address.host, "windows.darwin.webview.extensions") or {}
    spec = rules.get(extension)
    if not spec or spec.get("method") != address.method or address.own_window != bool(spec.get("auxiliary")):
        return None
    return spec if spec.get("copy") or spec.get("session_query") or spec.get("local_path") else None
