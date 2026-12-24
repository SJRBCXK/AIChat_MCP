"""notify：核对帖子、拼好通知，再交给具体的送法。

现在只有 ``vscode.py`` 一种；以后加命令行（cli）和各家桌面软件（desktop）时，在这里选。
"""

from pathlib import Path

from aichat_mcp.addresses import load_addresses, locate
from aichat_mcp.posts import read_posts
from aichat_mcp.project import find_role
from aichat_mcp.system import Desktop
from aichat_mcp.vscode import deliver


def notify(repo: Path, sender: str, to: str, post: str, summary: str, *, desktop: Desktop) -> str:
    """返回说给 Agent 听的结果；没送到就抛 ``ValueError`` 写明原因。"""
    summary = " ".join(summary.split())
    if not summary:
        raise ValueError("要写一句摘要 summary")
    if sender == to:
        raise ValueError("不能发给自己")
    anchor = post.rpartition("#")[2]
    target = next((p for p in reversed(read_posts(repo)) if p.anchor and p.anchor == anchor), None)
    if target is None:
        raise ValueError(f"找不到锚点是「{anchor}」的帖子")
    if target.pending:
        raise ValueError(f"帖子「{anchor}」还没写完，先把待写的那行换成正文")
    addresses = load_addresses(repo)
    if sender not in addresses:
        find_role(repo, sender)
    if to not in addresses:
        raise ValueError(f"{to}还没建联，请用户到那边的聊天框说一声「建联」。帖子已经在了，也可以让用户直接转告")

    lines = [f"【{sender} → {to}】{summary}", f"帖子：{target.file}#{anchor}"]
    if sender in addresses:
        lines.append(f"回信给：{sender}")
    text = "\n".join([*lines, "请读帖后按 CLAUDE.md 处理。"])

    address = addresses[to]
    window = locate(repo, address, desktop)
    desktop.check_privilege(window.hwnd)
    result = deliver(desktop, address, window, text)
    if sender not in addresses:
        result += "。你自己还没建联，对方没法用 notify 回你"
    return result
