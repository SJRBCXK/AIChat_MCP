"""规则层：用户停手多久才送、什么时候让开。所有系统共用这一份，不碰任何系统接口。

用户动没动、能不能切窗口、锁屏了没有，由各系统的触发层报告（``ActivitySample``）：
Windows 在 ``windows/activity.py``，Mac 在 ``macos/activity.py``。前台送用 ``IdleWatcher``，
后台排队在 ``waiting.py``，停手时间都由 ``Stillness`` 算。
"""

from collections.abc import Callable
from dataclasses import replace
from math import isfinite

from aichat_mcp.system import ActivitySample, Busy, Interrupted

IDLE = 5  # 用户停手多久才算停手（秒）；想词时常会停 3 秒，太短会抢走窗口
MAX_WAIT = 40  # 单次投递总等待上限（秒），避免超出 MCP 客户端工具调用超时；等不到就排队
AGAIN_WAIT = 8  # 排队轮到时最多等多久（秒）：已经看过用户停手了，不行就让开，不占着桌面


class Stillness:
    """从一次次采样算用户从什么时候起没再动过。"""

    JITTER = 0.001  # 允许系统空闲时长有一毫秒的取整误差

    def __init__(self, now: float) -> None:
        self.since = now
        self._previous: ActivitySample | None = None

    def see(self, state: ActivitySample, now: float, *, restart: bool = False) -> bool:
        """记下一次采样，返回和上次比用户动过没有。``restart`` 表示眼下不算停手，从现在重新算。"""
        age, previous = state.idle_seconds, self._previous
        moved = previous is not None and (state.stamp != previous.stamp or self._dropped(previous.idle_seconds, age, now))
        if previous is None:
            self.since = now - (age if age is not None and isfinite(age) and age >= 0 else 0)
        elif moved:  # 远程事件可能只改变记号，连发可能只重置空闲时长，两样都要核对
            self.since = now
        if restart:
            self.since = now
        self._previous = state
        return moved

    def _dropped(self, before: float | None, age: float | None, now: float) -> bool:
        if age is None:
            return before is not None  # 一直没有历史时长时仍可按本地观察计时
        if not isfinite(age) or age < 0:
            return True
        # 首次恢复可靠读数时，核对本轮已观察的时长。连续采样只比较回落，允许读数暂时不变
        baseline = before if before is not None and isfinite(before) and before >= 0 else now - self.since
        return age + self.JITTER < baseline


class IdleWatcher:
    """拿到桌面锁以后的等候与打断规则。排队和重试仍由调用方负责。"""

    WATCH = 1.0  # 启动监听后至少观察一秒，避免只凭系统报告的历史时长立即切窗
    POLL = 0.2

    def __init__(self, sample: Callable[[], ActivitySample], *, clock: Callable[[], float],
                 pause: Callable[[float], None], locked_message: str, busy_message: str):
        self._sample, self._clock, self._pause = sample, clock, pause
        self._locked_message, self._busy_message = locked_message, busy_message
        self._started = clock()
        self._still = Stillness(self._started)
        self._armed = self._waiting = self._was_locked = False

    def _observe(self) -> tuple[ActivitySample, float]:
        state = self._sample()
        now = self._clock()
        if not self._waiting:  # 放行后切窗、按键都是我们自己在做：目标窗口全屏、修饰键还没弹起都不算，只看新的操作和锁屏
            state = replace(state, held=False, reachable=True)
        # 按着键、切不了窗口时都不算停手，过后重新等满；有的按住平台不会报告计数变化
        moved = self._still.see(state, now, restart=state.held or not state.reachable or state.locked)
        self._was_locked = self._was_locked or state.locked
        if moved or state.held or not state.reachable or state.locked:
            self._armed = False
        return state, now

    @property
    def interrupted(self) -> bool:
        self._observe()
        return not self._armed

    def check(self) -> None:
        if self.interrupted:  # 锁屏也先让开：还没粘贴的，重新等的时候会说锁屏；粘贴过的不能说成没有送
            raise Interrupted

    def wait_idle(self, seconds: float, deadline: float) -> None:
        self._armed, self._waiting = False, True
        try:
            self._wait(seconds, deadline)
        finally:
            self._waiting = False

    def _wait(self, seconds: float, deadline: float) -> None:
        while True:
            state, now = self._observe()
            if self._was_locked:  # 锁过屏这一次就不送了，已经解锁也一样
                raise ValueError(self._locked_message)
            enough = now >= max(self._started + self.WATCH, self._still.since + seconds)
            # 有的事件（如键盘连发）不增加计数，仍须核对当前空闲时长
            age = state.idle_seconds
            if (now <= deadline and enough and state.reachable and not state.held
                    and (age is None or isfinite(age) and age >= seconds)):
                self._armed = True
                return
            if now >= deadline:
                raise Busy(self._busy_message)
            self._pause(min(self.POLL, deadline - now))
