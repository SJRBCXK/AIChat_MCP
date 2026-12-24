"""桌面系统原语抽象层：定义窗口管理、键鼠监听与剪贴板操作的平台无关协议。

Windows 真实实现位于 ``win32.py``，单元测试通过内存替身实现本协议，以在不触碰真实桌面与剪贴板的前提下
覆盖全部安全护栏分支。
"""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol


class Interrupted(Exception):
    """投递途中检测到真人键鼠输入，用于中止本轮尝试并退让重试。"""


@dataclass(frozen=True)
class Window:
    """顶层编辑器窗口标识。"""

    hwnd: int  # 窗口句柄（重启后可能变化，由 addresses.locate 核验）
    title: str  # 窗口标题，用于按项目名匹配与独立窗口防切换核对


class UserInput(Protocol):
    """真人键鼠输入监听接口（仅检测活动事件以实现防打扰避让，不记录按键内容或坐标）。"""

    @property
    def interrupted(self) -> bool:
        """自上次空闲等待完成后，期间是否发生过真人键鼠输入。"""
        ...

    def wait_idle(self, seconds: float, deadline: float) -> None:
        """等待用户停手 ``seconds`` 秒且未按住修饰键；超过 ``deadline`` 抛 ``ValueError``。"""
        ...

    def check(self) -> None:
        """每小步前调用：期间用户动过就抛 ``Interrupted``。"""
        ...


class Desktop(Protocol):
    """桌面投递依赖的最小系统原语集合。"""

    def windows(self) -> list[Window]:
        """只读列出当前可见的候选编辑器窗口，不切换焦点。"""
        ...

    def check_privilege(self, hwnd: int) -> None:
        """检查当前进程与目标窗口权限是否匹配（防 UIPI 静默丢弃按键），不匹配抛 ``ValueError``。"""
        ...

    def exclusive(self, timeout: float) -> AbstractContextManager[UserInput]:
        """获取跨进程桌面互斥锁并启动真人输入监听，确保同一时刻仅执行单次桌面投递。"""
        ...

    def activate(self, hwnd: int) -> None:
        """还原最小化窗口并切到前台；切失败时抛 ``ValueError``。"""
        ...

    def foreground(self) -> int:
        """返回当前前台窗口句柄。"""
        ...

    def keys(self, *names: str) -> None:
        """按顺序按下并倒序松开一组按键（如 ``keys('ctrl', 'v')``）。"""
        ...

    def read_clipboard(self) -> tuple[str | None, bool]:
        """读取剪贴板，返回 ``(纯文本, 是否包含图片或文件等非文字内容)``。"""
        ...

    def write_clipboard(self, text: str | None) -> int:
        """写入纯文本到剪贴板（``None`` 表示清空），返回写入后的剪贴板序列版本号。"""
        ...

    def clipboard_version(self) -> int:
        """返回系统剪贴板当前序列版本号，用于判断中途是否被用户或外部程序改写。"""
        ...

    def pause(self, seconds: float) -> None:
        """短暂等待界面响应或焦点落定。"""
        ...
