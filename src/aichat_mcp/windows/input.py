"""用全选复制读回输入框。只依赖桌面协议，假桌面也能在其他系统复用。"""

from aichat_mcp import system
from aichat_mcp.system import ClipboardLoan, Desktop, UserInput, Window


def read_input(desktop: Desktop, user: UserInput, clipboard: ClipboardLoan, window: Window) -> str:
    """全选并复制输入框文本，供本机比对（不传给模型），结束后取消选中状态。"""
    system.press(desktop, user, window, "primary", "a")
    found = ""
    try:
        desktop.pause(0.1)
        clipboard.check()
        system.press(desktop, user, window, "primary", "c")
        for _ in range(10):  # 轮询等待聊天框完成异步剪贴板写入
            desktop.pause(0.05)
            if clipboard.changed:
                found = clipboard.take(user)
                break
        return found
    finally:
        # 必须解除全选状态，防止用户后续敲键覆盖正文；即便期间挪动过鼠标也需执行。
        # 空框里可能有灰色的建议，按右方向键等于接受它，所以没读到字时按左
        if desktop.foreground() == window.hwnd:
            desktop.keys("right" if found else "left")
