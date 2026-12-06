"""Execution events with independent subscribers."""

import logging
from collections.abc import Callable
from contextvars import ContextVar
from datetime import datetime, timezone

Subscriber = Callable[[dict], None]
current_run: ContextVar[tuple[str, str] | None] = ContextVar("reading_run", default=None)


class EventBus:
    def __init__(self):
        self._subscribers: list[Subscriber] = []

    def subscribe(self, subscriber: Subscriber):
        self._subscribers.append(subscriber)

    def publish(self, event: str, **payload):
        context = current_run.get()
        if context is None:
            return
        session_id, run_id = context
        message = {
            "event": event, "session_id": session_id, "run_id": run_id,
            "timestamp": datetime.now(timezone.utc).isoformat(), "payload": payload,
        }
        for subscriber in tuple(self._subscribers):
            try:
                subscriber(message)
            except Exception:
                logging.getLogger(__name__).warning("독서 Agent 이벤트 구독 처리 실패")


events = EventBus()
