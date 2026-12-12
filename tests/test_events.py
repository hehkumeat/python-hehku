"""EventFeed returns each alert once across overlapping polls."""

from __future__ import annotations

import pytest

from hehku import EventFeed, HehkuClient, HehkuConnectionError

from .conftest import FakeApi, event


def _page(cursor: str, *ids: str) -> dict[str, object]:
    return {"schemaVersion": 1, "cursor": cursor, "events": [event(i) for i in ids]}


async def test_first_poll_starts_the_cursor_and_repeats_are_dropped(
    api: FakeApi, client: HehkuClient
) -> None:
    now = [0.0]
    feed = EventFeed(client, lang="fi", clock=lambda: now[0])
    for page in (_page("100"), _page("130", "e1"), _page("160", "e1", "e2"), _page("190", "e2")):
        api.add("GET", "/v1/events", payload=page)

    assert await feed.poll() == []
    assert feed.cursor == "100"
    now[0] = 30
    assert [e.id for e in await feed.poll()] == ["e1"]
    now[0] = 60
    assert [e.id for e in await feed.poll()] == ["e2"]
    now[0] = 90
    assert await feed.poll() == []
    assert feed.cursor == "190"

    sent = [r.query for r in api.seen("GET", "/v1/events")]
    assert sent[0] == {"lang": "fi"}
    assert sent[1] == {"since": "100", "lang": "fi"}
    assert sent[3] == {"since": "160", "lang": "fi"}


async def test_ids_are_forgotten_after_the_memory(api: FakeApi, client: HehkuClient) -> None:
    now = [0.0]
    feed = EventFeed(client, memory_seconds=600, clock=lambda: now[0])
    api.add("GET", "/v1/events", payload=_page("1", "e1"))
    api.add("GET", "/v1/events", payload=_page("2", "e1"))
    assert len(await feed.poll()) == 1
    now[0] = 601
    # Far outside the API's 120 s re-send window: a new occurrence with the same id.
    assert len(await feed.poll()) == 1


async def test_an_error_keeps_the_cursor(api: FakeApi, client: HehkuClient) -> None:
    feed = EventFeed(client)
    api.add("GET", "/v1/events", payload=_page("100"))
    api.add("GET", "/v1/events", status=502, text="bad gateway")
    await feed.poll()
    with pytest.raises(HehkuConnectionError):
        await feed.poll()
    assert feed.cursor == "100"
