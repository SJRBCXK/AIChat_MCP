"""用全选复制读回输入框。只依赖桌面协议，假桌面也能在其他系统复用。"""

from collections.abc import Callable

from aichat_mcp import i18n, system
from aichat_mcp.system import ClipboardLoan, Desktop, UserInput, Window


class KeyboardInput:
    """一次键盘投递。窗口可能在打开链接后改变，正文按键只发给实际落点。"""

    checks, interval = 5, 0.5
    linger_on_error = False
    cleanup_warning = ""

    def __init__(
        self, desktop: Desktop, user: UserInput, clipboard: system.ReturnableClipboard, name: str,
        prepare: Callable[[system.WaitFor], Window],
    ) -> None:
        self.desktop, self.user, self.clipboard = desktop, user, clipboard
        self._name, self._prepare = name, prepare
        self._window: Window | None = None

    def prepare(self, wait_for: system.WaitFor) -> Window:
        self._window = self._prepare(wait_for)
        return self._window

    def read_input(self, window: Window) -> str:
        return system.read_input(self.desktop, self.user, self.clipboard, window)

    def put(self, text: str) -> None:
        self.clipboard.put(text)

    def press(self, *keys: str, before: Callable[[], None]) -> None:
        assert self._window is not None
        if keys == ("primary", "v"):
            try:
                system.paste(self.desktop, self.user, self.clipboard, self._window, before=before)
            except system.PasteKeyError as error:
                raise system.UnconfirmedPaste(i18n.tr("paste.key_failed", name=self._name)) from error
        else:
            # 公共流程刚核过登记。键盘回车无需先操作菜单或切换控件，只复查真人输入和前台。
            system.press(self.desktop, self.user, self._window, *keys)

    def give_back(self) -> bool:
        return self.clipboard.give_back()

    def on_unconfirmed(self) -> None:
        """保留键盘投递的公共预填提示。"""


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
