"""Polling the alert events once each.

``GET /v1/events`` answers the events of ``[since - 120 s, now]``, so an event
may come again in the next answer. ``EventFeed`` keeps the cursor and the ids
seen in the last ten minutes and returns each event once.
"""

from __future__ import annotations

from collections.abc import Callable
import time

from .client import HehkuClient
from .const import EVENT_MEMORY_SECONDS
from .models import Event


class EventFeed:
    """Each new alert event once, oldest first."""

    def __init__(
        self,
        client: HehkuClient,
        *,
        lang: str | None = None,
        memory_seconds: float = EVENT_MEMORY_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create a feed; the first ``poll`` only starts the cursor."""
        self._client = client
        self._lang = lang
        self._memory = memory_seconds
        self._clock = clock
        self._cursor: str | None = None
        self._seen: dict[str, float] = {}

    @property
    def cursor(self) -> str | None:
        """The cursor the next poll sends (None before the first poll)."""
        return self._cursor

    async def poll(self) -> list[Event]:
        """Fetch the events since the previous poll that were not returned yet.

        The first poll returns nothing (the API replays no history) and starts
        the cursor. On an error the cursor stays, so nothing is lost.
        """
        page = await self._client.get_events(self._cursor, lang=self._lang)
        now = self._clock()
        self._seen = {
            event_id: seen_at
            for event_id, seen_at in self._seen.items()
            if now - seen_at < self._memory
        }
        fresh: list[Event] = []
        for event in page.events:
            if event.id in self._seen:
                continue
            self._seen[event.id] = now
            fresh.append(event)
        if page.cursor:
            self._cursor = page.cursor
        return fresh
