"""Best-effort in-process Topic wakeup projection."""

from __future__ import annotations

from collections.abc import Callable
from threading import RLock

from .models import TopicWakeup

TopicWakeupListener = Callable[[TopicWakeup], None]


class InProcessTopicWakeupHub:
    """Route ephemeral wakeups to listeners bound to one subscriber Agent."""

    def __init__(self) -> None:
        self._listeners: dict[str, list[TopicWakeupListener]] = {}
        self._lock = RLock()

    def subscribe(
        self,
        subscriber_agent_id: str,
        listener: TopicWakeupListener,
    ) -> None:
        if not subscriber_agent_id:
            raise ValueError("subscriber_agent_id must be non-empty")
        with self._lock:
            listeners = self._listeners.setdefault(subscriber_agent_id, [])
            if listener not in listeners:
                listeners.append(listener)

    def unsubscribe(
        self,
        subscriber_agent_id: str,
        listener: TopicWakeupListener,
    ) -> None:
        with self._lock:
            listeners = self._listeners.get(subscriber_agent_id)
            if not listeners:
                return
            try:
                listeners.remove(listener)
            except ValueError:
                return
            if not listeners:
                self._listeners.pop(subscriber_agent_id, None)

    def notify(self, wakeup: TopicWakeup) -> None:
        with self._lock:
            listeners = tuple(self._listeners.get(wakeup.subscriber_agent_id, ()))
        for listener in listeners:
            try:
                listener(wakeup)
            except Exception:
                # One consumer cannot suppress wakeups for other live consumers.
                continue
