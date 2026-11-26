"""Injectable clocks.

Termination control must be testable deterministically, so every component reads
time through a ``Clock``. ``RealClock`` is used by the running application;
``SimulatedClock`` is used by tests and by the evaluation harness so that time
limits and tool timeouts are reproducible.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone


class Clock:
    """Abstract clock interface."""

    def monotonic(self) -> float:  # pragma: no cover - interface
        raise NotImplementedError

    def now(self) -> datetime:  # pragma: no cover - interface
        raise NotImplementedError

    def sleep(self, seconds: float) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    @property
    def is_simulated(self) -> bool:
        return False

    def iso_now(self) -> str:
        return self.now().isoformat(timespec="microseconds")


class RealClock(Clock):
    def monotonic(self) -> float:
        return time.monotonic()

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


class SimulatedClock(Clock):
    """A controllable clock. ``sleep`` and ``advance`` move time instantly."""

    def __init__(self, start: datetime | None = None) -> None:
        self._offset = 0.0
        self._start = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
        self._lock = threading.Lock()

    def monotonic(self) -> float:
        with self._lock:
            return self._offset

    def now(self) -> datetime:
        with self._lock:
            return self._start + timedelta(seconds=self._offset)

    def sleep(self, seconds: float) -> None:
        self.advance(seconds)

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("cannot move a clock backwards")
        with self._lock:
            self._offset += seconds

    @property
    def is_simulated(self) -> bool:
        return True
