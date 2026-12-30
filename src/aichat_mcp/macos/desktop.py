"""Mac 的 VS Code 窗口投递。仅按显式登记的设置，核对完整通知后回车一次。"""

from time import monotonic

from aichat_mcp import apps, i18n
from aichat_mcp.addresses import Address
from aichat_mcp.macos import ax, paste_rules
from aichat_mcp.macos.activity import Activity
from aichat_mcp.macos.clipboard import Clipboard, _ExternalChange, _Loan
from aichat_mcp.macos.webview import Editor
from aichat_mcp.system import InUse, Interrupted, UnconfirmedPaste, Unkeepable, UserInput, Window


def _rules(address: Address) -> dict:
    if spec := paste_rules(address):
        return spec
    raise ValueError(i18n.tr("mac.unsupported"))


class MacDesktop(ax.Windows, Activity, Clipboard):
    platform = "darwin"

    def _verify_copy(self, editor: Editor, before: int) -> int:
        def unchanged() -> None:
            editor.user.check()
            if self.clipboard_version() != before:
                raise Interrupted

        template = editor.spec["copy"]["link"]
        expected = apps.fill(template, {"conversation": editor.address.conversation})
        editor.copy_link(unchanged, lambda key, check: self.press(editor.window.hwnd, key, before=check))
        for _ in range(30):
            editor.user.check()
            if self.clipboard_version() != before:
                break
            self.pause(0.05)
        if not self.confirm_copy(before, expected, template=template, check=editor.user.check):
            if self.clipboard_version() not in (before, before + 1):
                raise ValueError(i18n.tr("mac.clipboard_changed"))
            raise ValueError(i18n.tr("mac.session"))
        editor.refocus()
        return before + 1  # confirm_copy 仅认领紧跟原版本的一次复制。

    def _restore(self, saved: _Loan) -> bool:
        for _ in range(2):
            try:
                self.restore_clipboard(saved)
                return True
            except _ExternalChange:
                return True  # 用户或其他程序已复制新内容，无需回写。
            except ValueError:
                self.pause(0.1)
        return False

    def paste_verified(
        self, address: Address, window: Window, user: UserInput, text: str, *, project: str = "",
    ) -> tuple[bool, bool, bool]:
        """返回读回、归还及回车状态。写入后即使焦点丢失也不让上层重试。"""
        spec = _rules(address)
        user.check()
        if address.titled and window.title != address.title:
            raise ValueError(i18n.tr("mac.window"))
        # 读板、试还都在切窗前。没法原样归还时不打扰用户。
        try:
            saved, version = self.save_clipboard()
        except ValueError as error:
            raise Unkeepable(str(error)) from error

        def check_board() -> None:
            user.check()
            if self.clipboard_version() != version:
                raise Interrupted

        def wait_for_sidebar() -> None:
            # 首次打开可能先出现首页或缺少按钮。只重读控件，每轮释放原生引用。
            deadline = monotonic() + 4
            while monotonic() < deadline:
                check_board()
                with ax.sample() as probe:
                    ready = Editor(probe, window, address, user, spec, project).ready_to_focus()
                check_board()
                remaining = deadline - monotonic()
                if remaining <= 0:
                    break
                if ready:
                    return
                self.pause(min(remaining, 0.25))
            raise ValueError(i18n.tr("mac.sidebar_loading"))

        borrowed = pasted = seen = entered = False
        failure: ValueError | Interrupted | None = None
        try:
            check_board()
            self.activate(window.hwnd)
            with self.accessibility(window.hwnd), ax.sample() as attr:
                editor = Editor(attr, window, address, user, spec, project)
                editor.guard()
                if not address.own_window:
                    check_board()
                    self.open_link(address.link)
                    self.pause(2.5)
                    if spec.get("nested_frame"):
                        wait_for_sidebar()
                else:
                    self.pause(0.5)  # 独立弹窗只核对已登记的会话，避免链接激活主窗口
                check_board()
                editor.focus()
                editor.require_empty()
                if spec.get("copy"):
                    check_board()
                    borrowed = True
                    version = self._verify_copy(editor, version)
                self.pause(0.25)
                editor.require_empty()
                # Claude Code 的 AXSelectedText 可报告成功却仍为空。三家统一走编辑器的粘贴事件。
                check_board()
                borrowed = True
                version = self.write_clipboard(text)

                def last_check() -> None:
                    nonlocal pasted
                    editor.require_empty()
                    check_board()
                    pasted = True  # 按下后即使被打断也不能再写入

                self.press(window.hwnd, "primary", "v", before=last_check)
                for _ in range(10):
                    self.pause(0.25)
                    if editor.contains(text):
                        seen = True
                        break
                if seen and address.auto_send:
                    # 侧栏换会话时可能复用同一个输入框和网页，再取一次当前编号。
                    if spec.get("copy"):
                        check_board()
                        version = self._verify_copy(editor, version)

                    def before_enter() -> None:
                        nonlocal entered
                        if not editor.ready_to_send() or not editor.contains(text):
                            raise ValueError(i18n.tr("mac.session"))
                        check_board()
                        entered = True

                    self.press(window.hwnd, "enter", before=before_enter)
                    self.pause(0.3)
        except (ValueError, Interrupted) as error:
            failure = error
        finally:
            try:
                if pasted and not seen:
                    self.pause(3)  # 控件异步读取剪贴板，避免把归还的内容贴进去。
                restored = not borrowed or self._restore(saved)
            finally:
                self._loan = None
        if failure is not None and seen and address.auto_send and spec.get("copy") and not entered:
            # 第一次读回到回车前的末次检查之间，侧栏仍可能换会话。不得建议用户直接发送。
            reason = str(failure)
            if isinstance(failure, (Interrupted, InUse)) or reason == i18n.tr("paste.lost_focus"):
                reason = i18n.tr("mac.recheck")  # 失焦和草稿原提示只适用于粘贴前。
            result = i18n.tr("mac.after_paste", reason=reason)
            if not restored:
                result = i18n.tr("paste.not_given_back", result=result)
            raise UnconfirmedPaste(result) from failure
        if failure is not None and not pasted:
            if not restored:
                # 真的写回失败时不能再借用残留内容。保留原始原因，阻止队列再次尝试。
                reason = str(failure) or i18n.tr("paste.interrupted")
                raise ValueError(i18n.tr("paste.not_given_back", result=reason)) from failure
            if isinstance(failure, _ExternalChange):
                raise Interrupted from failure
            raise failure
        return seen, restored, entered
