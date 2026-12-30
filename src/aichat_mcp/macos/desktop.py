"""Mac 的 VS Code 窗口投递。仅按显式登记的设置，核对完整通知后回车一次。"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from time import monotonic

from aichat_mcp import adapter, addresses, apps, i18n
from aichat_mcp.addresses import Address
from aichat_mcp.macos import ax, paste_rules
from aichat_mcp.macos.activity import Activity
from aichat_mcp.macos.clipboard import Clipboard, _ExternalChange, _Loan
from aichat_mcp.macos.webview import Editor
from aichat_mcp.system import ClipboardLoan, InUse, Interrupted, UnconfirmedPaste, Unkeepable, UserInput, Window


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
            except (ValueError, OSError):
                self.pause(0.1)
        return False

    def guarded_input(self, repo: Path, address: Address, window: Window, user: UserInput, text: str) -> adapter.GuardedInput:
        """每轮只备份一次，菜单复制、通知和归还共用同一份原生借用。"""
        return _Input(self, address, window, user, text, repo.name, repo)

    def read_input(self, user: UserInput, clipboard: ClipboardLoan, window: Window) -> str:
        if not isinstance(clipboard, _Input) or clipboard.desktop is not self or clipboard.user is not user or clipboard.window != window:
            raise ValueError(i18n.tr("mac.window"))
        return clipboard.read_input()

    def paste_verified(
        self, address: Address, window: Window, user: UserInput, text: str, *, project: str = "",
    ) -> tuple[bool, bool, bool]:
        """旧调用者没有项目路径，仍只返回读回、归还、回车，不据此更新登记。"""
        box = _Input(self, address, window, user, text, project)
        failure: ValueError | Interrupted | None = None
        try:
            box.prepare()
            box.read_input()
            box.put(text)
            box.press("primary", "v", before=user.check)
            for _ in range(10):
                self.pause(0.25)
                if box.read_input():
                    break
            if box.seen and address.auto_send:
                box.press("enter", before=user.check)
        except (ValueError, Interrupted) as error:
            failure = error
        finally:
            try:
                if box.pasted and not box.seen and not isinstance(failure, UnconfirmedPaste):
                    self.pause(3)
            finally:
                restored = box.give_back()
        if failure is not None and (not box.pasted or box.seen and box.spec.get("copy") and not box.entered):
            if not restored:
                reason = str(failure) or i18n.tr("paste.interrupted")
                kind = UnconfirmedPaste if box.pasted else ValueError
                raise kind(i18n.tr("paste.not_given_back", result=reason)) from failure
            raise failure
        return box.seen, restored, box.entered


class _Input:
    """仅在一轮桌面锁内有效。控件引用和板版本从切窗前保留到归还。"""

    def __init__(
        self, desktop: MacDesktop, address: Address, window: Window, user: UserInput, text: str, project: str, repo: Path | None = None,
    ):
        self.desktop, self.address, self.window, self.user = desktop, address, window, user
        self.text, self.project, self.repo = text, project, repo
        self.spec = _rules(address)
        self.stack = ExitStack()
        self.cleanup_warning = ""
        self.borrowed = self.pasted = self.seen = self.entered = False
        user.check()
        if address.titled and window.title != address.title:
            raise ValueError(i18n.tr("mac.window"))
        try:
            self.saved, self.version = desktop.save_clipboard()
        except ValueError as error:
            raise Unkeepable(str(error)) from error

    @property
    def changed(self) -> bool:
        return self.desktop.clipboard_version() != self.version

    def check(self) -> None:
        self.user.check()
        if self.changed:
            raise Interrupted

    def _check_popup(self) -> None:
        if self.repo is None or not self.address.own_window:
            return
        # 和自检一样，只认原弹窗或唯一替代。不能将唤起用的主窗当成 M2。
        chosen, matched = addresses.seek(self.repo, self.address, self.desktop)
        if chosen != self.window or matched.hwnd != self.window.hwnd or addresses.holder(self.repo, self.address, self.window.hwnd):
            raise ValueError(i18n.tr("mac.window"))

    def prepare(self) -> Window:
        self._check_popup()
        self.check()
        desk, window = self.desktop, self.window
        desk.activate(window.hwnd)
        self.stack.enter_context(desk.accessibility(window.hwnd))
        attr = self.stack.enter_context(ax.sample())
        self.editor = Editor(attr, window, self.address, self.user, self.spec, self.project)
        self.editor.guard()
        if self.address.own_window:
            desk.pause(0.5)  # M2 只核对独立弹窗，链接会另开主窗口。
        else:
            self.check()
            desk.open_link(self.address.link)
            desk.pause(adapter.SETTLE)
            self.check()
            if self.repo is not None:
                front = desk.foreground()
                actual = adapter.target_window(self.repo, desk, self.address, front)
                if not actual or front >> 32 != window.hwnd >> 32:
                    raise ValueError(i18n.tr("mac.window"))
                if front != window.hwnd:
                    # 仅在换号后允许链接把文件弹窗的候选纠正为同进程、本项目的主窗。
                    if window.hwnd == self.address.hwnd:
                        raise ValueError(i18n.tr("mac.window"))
                    desk.check_privilege(front)
                    self.window = actual
                    self.editor = Editor(attr, actual, self.address, self.user, self.spec, self.project)
                    self.editor.guard()
            if self.spec.get("nested_frame"):
                self._wait_for_sidebar()
        self.check()
        self.editor.focus()
        return self.window

    def _wait_for_sidebar(self) -> None:
        # 首次打开可能先出现首页或缺少按钮。只重读控件，每轮释放原生引用。
        deadline = monotonic() + 4
        while monotonic() < deadline:
            self.check()
            with ax.sample() as probe:
                ready = Editor(probe, self.window, self.address, self.user, self.spec, self.project).ready_to_focus()
            self.check()
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            if ready:
                return
            self.desktop.pause(min(remaining, 0.25))
        raise ValueError(i18n.tr("mac.sidebar_loading"))

    def _copy_id(self) -> None:
        if self.spec.get("copy"):
            self.check()
            self.borrowed = True
            self.version = self.desktop._verify_copy(self.editor, self.version)

    def read_input(self) -> str:
        """写入前只确认空框，写入后仅返回在本机逐字核对成功的通知。"""
        if not self.pasted:
            self.editor.require_empty()
            return ""
        self.seen = self.editor.contains(self.text)
        if self.repo is not None:
            self.check()  # 即便只预填，读回期间换了板也不能更新登记。
        return self.text if self.seen else ""

    def take(self, user: UserInput) -> str:
        # 菜单复制只能由 confirm_copy 按格式和版本认领，不能把任意新文本当成我们的。
        raise ValueError(i18n.tr("mac.clipboard_changed"))

    def put(self, text: str) -> None:
        if self.pasted or text != self.text:
            raise ValueError(i18n.tr("mac.session"))
        self._copy_id()
        self.desktop.pause(0.25)
        self.editor.require_empty()
        self.check()
        self.borrowed = True
        try:
            self.version = self.desktop.write_clipboard(text)
        except _ExternalChange as error:
            raise Interrupted from error

    def unconfirmed(self) -> UnconfirmedPaste:
        return UnconfirmedPaste(i18n.tr("mac.after_paste", reason=i18n.tr("mac.recheck")))

    def press(self, *keys: str, before: Callable[[], None]) -> None:
        """菜单复制可能改变焦点。发键前再查登记、控件、内容及板版本。"""
        paste = keys == ("primary", "v")
        if not (paste and not self.pasted or keys == ("enter",) and self.address.auto_send and self.seen and not self.entered):
            raise ValueError(i18n.tr("mac.keys"))

        def last_check() -> None:
            if paste:
                self.editor.require_empty()
            elif not self.editor.ready_to_send() or not self.editor.contains(self.text):
                raise ValueError(i18n.tr("mac.session"))
            # 扫描附件和按钮耗时较长，之后再检查登记，避免错过刚刚撤销的回车授权。
            self._check_popup()
            before()
            self.editor.guard()
            self.check()
            if paste:
                self.pasted = True  # 已经可能发键，不能再让开重贴。
            else:
                self.entered = True

        try:
            if not paste:
                self._copy_id()  # 同一侧栏可能复用输入框，回车前重新取当前编号。
            self.desktop.press(self.window.hwnd, *keys, before=last_check)
            if not paste:
                self.desktop.pause(0.3)
        except (ValueError, OSError, Interrupted) as error:
            if not self.pasted:
                raise
            if self.entered:
                raise UnconfirmedPaste(i18n.tr("paste.enter_failed", pasted=i18n.tr("paste.pasted", name=self.address.name))) from error
            if not self.seen:
                self.desktop.pause(3)
            reason = str(error)
            if isinstance(error, (Interrupted, InUse, OSError)) or reason in (
                i18n.tr("paste.lost_focus"), i18n.tr("paste.address_changed", name=self.address.name),
            ):
                reason = i18n.tr("mac.recheck")
            raise UnconfirmedPaste(i18n.tr("mac.after_paste", reason=reason)) from error

    def give_back(self) -> bool:
        try:
            self.stack.close()
        except (ValueError, OSError, Interrupted):
            self.cleanup_warning = i18n.tr("mac.accessibility_restore")
        finally:
            try:
                restored = not self.borrowed or self.desktop._restore(self.saved)
            finally:
                self.desktop._loan = None
        return restored
