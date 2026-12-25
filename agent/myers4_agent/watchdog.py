"""Decide the link state and when the title may be relaunched. Pure: the clock is injected."""

from collections.abc import Callable
from dataclasses import dataclass

DELAYS = (30.0, 60.0, 120.0)
HEALTHY_RESET = 600.0
_DEBOUNCE = 2  # consecutive polls before "ok" is given up


@dataclass(frozen=True)
class Decision:
    state: str
    events: tuple[str, ...] = ()
    relaunch: bool = False


class Watchdog:
    def __init__(
        self, stall_seconds: float, relaunch_enabled: bool, clock: Callable[[], float]
    ) -> None:
        self._stall = stall_seconds
        self._enabled = relaunch_enabled
        self._clock = clock
        self.state = "host_offline"
        self._bad_polls = 0
        self._last_status: float | None = None
        self._healthy_since: float | None = None
        self._was_healthy = False
        self._fault_since: float | None = None
        self._attempts = 0
        self._last_attempt = 0.0
        self._gave_up = False
        self._relaunched_at: float | None = None

    def observe(self, console_up: bool, title_running: bool, new_status: bool) -> Decision:
        """Feed one poll. new_status means a status with a new sequence was read."""
        now = self._clock()
        previous = self.state
        state = self._classify(now, console_up, title_running, new_status)
        if previous == "ok" and state in ("host_offline", "title_not_running"):
            self._bad_polls += 1
            if self._bad_polls < _DEBOUNCE:
                return Decision(previous)
        self._bad_polls = 0
        self.state = state
        if state == "title_not_running":
            self._last_status = None
        events: list[str] = []
        if state == "game_stalled" and previous != "game_stalled":
            events.append("game_stalled")

        if state == "ok":
            self._was_healthy = True
            self._fault_since = None
            if self._healthy_since is None:
                self._healthy_since = now
            elif now - self._healthy_since >= HEALTHY_RESET:
                self._attempts = 0
                self._gave_up = False
            return Decision(state, tuple(events))
        self._healthy_since = None

        faulty = state == "game_stalled" or (state == "title_not_running" and self._was_healthy)
        if not faulty:
            if state == "host_offline":
                self._fault_since = None
            return Decision(state, tuple(events))
        if self._fault_since is None:
            self._fault_since = now
        if not self._enabled or self._gave_up:
            return Decision(state, tuple(events))
        since = self._last_attempt if self._attempts else self._fault_since
        if now - since < DELAYS[min(self._attempts, len(DELAYS) - 1)]:
            return Decision(state, tuple(events))
        if self._attempts >= len(DELAYS):
            self._gave_up = True
            events.append("relaunch_gave_up")
            return Decision(state, tuple(events))
        self._record_attempt(now)
        events.append("relaunch_attempt")
        return Decision(state, tuple(events), relaunch=True)

    def manual_relaunch(self) -> str:
        """Return "" and count an attempt if allowed, otherwise the rejection reason."""
        now = self._clock()
        if not self._enabled:
            return "relaunch_disabled"
        if self.state == "host_offline":
            return "host_offline"
        if self._attempts >= len(DELAYS):
            return "relaunch_limit"
        if self._attempts and now - self._last_attempt < DELAYS[self._attempts]:
            return "relaunch_backoff"
        self._record_attempt(now)
        return ""

    def _record_attempt(self, now: float) -> None:
        self._attempts += 1
        self._last_attempt = now
        self._healthy_since = None
        # A relaunched game that never reports again counts as stalled after the usual limit.
        self._last_status = None
        self._relaunched_at = now

    def _classify(self, now: float, console_up: bool, running: bool, new_status: bool) -> str:
        if not console_up:
            return "host_offline"
        if not running:
            return "title_not_running"
        if self.state == "host_offline" and self._last_status is not None:
            self._last_status = now  # a fresh stall window after an outage
        if new_status:
            self._last_status = now
            self._relaunched_at = None
            return "ok"
        if self._last_status is not None:
            return "game_stalled" if now - self._last_status >= self._stall else "ok"
        if self._relaunched_at is not None and now - self._relaunched_at >= self._stall:
            return "game_stalled"
        return "mod_missing"
