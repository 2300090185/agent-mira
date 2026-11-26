"""In-process synchronous publish/subscribe event bus."""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Callable

from app.events.models import Event

log = logging.getLogger("aiml66.bus")
Handler = Callable[[Event], None]


class EventBus:
    """Dispatches persisted events to subscribers.

    A failing subscriber never breaks the producer; the failure is logged and
    counted so it is visible in diagnostics.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Handler]] = defaultdict(list)
        self.delivery_failures = 0

    def subscribe(self, event_type: str, handler: Handler) -> None:
        self._subscribers[event_type].append(handler)

    def publish(self, event: Event) -> None:
        handlers = list(self._subscribers.get(event.event_type.value, [])) + list(self._subscribers.get("*", []))
        for handler in handlers:
            try:
                handler(event)
            except Exception:  # noqa: BLE001 - isolation of subscribers is intentional
                self.delivery_failures += 1
                log.exception("event subscriber failed for %s", event.event_type)
