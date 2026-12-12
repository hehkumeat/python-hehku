"""Shared fixtures: a local fake of the API serving the examples of docs/public-api.md."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
import copy
from dataclasses import dataclass, field
import json
from typing import Any

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

from hehku import HehkuClient

TOKEN = "hehku_" + "a" * 40

STATE: dict[str, Any] = {
    "schemaVersion": 1,
    "serverTime": "2026-12-11T15:30:00.000Z",
    "account": {"id": "a_5e0c1f8a2b9d4c7e6f3a1b2c"},
    "probes": [
        {
            "id": "p_9c2e4b1f7a3d8e6c0b5a2f1d",
            "name": None,
            "color": "#ff0000",
            "tag": 3,
            "via": "bridge",
            "connection": {"probe": True, "phone": None, "dock": True, "bridge": True},
            "temperature": 52.3,
            "ambientTemperature": 181.5,
            "ambientSensorFault": False,
            "batteryLevel": 3,
            "signalLevel": 2,
            "updatedAt": "2026-12-11T15:29:58.000Z",
            "secondProbeOf": None,
            "cook": {
                "sessionId": "Zt1k2b9QwXc4",
                "rev": 412,
                "name": "Sunday steak",
                "doneness": "Medium",
                "state": "cooking",
                "estimating": False,
                "targetType": "temperature",
                "targetTemperature": 58,
                "removeFromHeatTemperature": 55.5,
                "peakTemperature": 52.3,
                "startedAt": "2026-12-11T14:40:00.000Z",
                "elapsedSeconds": 3000,
                "takeOffHeatAt": "2026-12-11T15:41:00.000Z",
                "restEndsAt": "2026-12-11T15:51:00.000Z",
                "readyAt": "2026-12-11T15:51:00.000Z",
                "phaseStartedAt": "2026-12-11T14:41:30.000Z",
                "phaseEndsAt": "2026-12-11T15:41:00.000Z",
                "remainingSeconds": 660,
                "progress": 0.82,
                "waitingForCarryover": False,
                "takeOffHeatNow": False,
                "alert": None,
                "secondProbe": {
                    "probeId": "p_1a7d0c3e9b2f4a6c8e5d7b1f",
                    "temperature": 49.8,
                },
                "actions": ["set_target"],
            },
        },
        {
            "id": "p_1a7d0c3e9b2f4a6c8e5d7b1f",
            "name": None,
            "color": None,
            "tag": None,
            "via": "bridge",
            "connection": {"probe": True, "phone": None, "dock": True, "bridge": True},
            "temperature": 49.8,
            "ambientTemperature": None,
            "ambientSensorFault": None,
            "batteryLevel": 4,
            "signalLevel": None,
            "updatedAt": "2026-12-11T15:29:58.000Z",
            "secondProbeOf": "p_9c2e4b1f7a3d8e6c0b5a2f1d",
            "cook": None,
        },
    ],
}

LOGIN: dict[str, Any] = {
    "schemaVersion": 1,
    "token": TOKEN,
    "connection": {
        "id": "675a0f3c9e1b2c4d5e6f7a8b",
        "name": "Home Assistant",
        "client": "home-assistant",
        "scopes": ["read-live", "control-live"],
        "createdAt": "2026-12-11T15:04:05.000Z",
        "lastUsedAt": None,
    },
    "account": {"id": "a_5e0c1f8a2b9d4c7e6f3a1b2c"},
    "replacedConnectionIds": [],
}


def event(event_id: str, **over: Any) -> dict[str, Any]:
    """One event as the API sends it."""
    return {
        "id": event_id,
        "type": "take_off_heat",
        "kind": "TakeFromHeat",
        "at": "2026-12-11T15:41:02.000Z",
        "probeId": "p_9c2e4b1f7a3d8e6c0b5a2f1d",
        "sessionId": "Zt1k2b9QwXc4",
        "cookName": "Sunday steak",
    } | over


@dataclass
class Seen:
    """One request the fake received."""

    method: str
    path: str
    raw_path: str
    query: dict[str, str]
    headers: dict[str, str]
    body: Any


@dataclass
class Answer:
    status: int = 200
    payload: Any = None
    text: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    delay: float = 0


class FakeApi:
    """Answers queued per (method, path); the last answer of a path repeats."""

    def __init__(self) -> None:
        self.answers: dict[tuple[str, str], list[Answer]] = defaultdict(list)
        self.requests: list[Seen] = []
        self.url = ""

    def add(self, method: str, path: str, **answer: Any) -> None:
        self.answers[(method, path)].append(Answer(**answer))

    def seen(self, method: str, path: str) -> list[Seen]:
        return [r for r in self.requests if r.method == method and r.path == path]

    async def handle(self, request: web.Request) -> web.StreamResponse:
        raw = await request.text()
        self.requests.append(
            Seen(
                request.method,
                request.path,
                request.raw_path.split("?")[0],
                dict(request.query),
                dict(request.headers),
                json.loads(raw) if raw else None,
            )
        )
        queue = self.answers.get((request.method, request.path))
        if not queue:
            return web.json_response({"error": "No route.", "code": "not_found"}, status=404)
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if answer.delay:
            await asyncio.sleep(answer.delay)
        if answer.text is not None:
            return web.Response(status=answer.status, text=answer.text, headers=answer.headers)
        return web.json_response(answer.payload, status=answer.status, headers=answer.headers)


@pytest.fixture
def state_json() -> dict[str, Any]:
    """A fresh copy of the state example."""
    return copy.deepcopy(STATE)


@pytest.fixture
async def api() -> AsyncIterator[FakeApi]:
    """A local fake of the API."""
    fake = FakeApi()
    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", fake.handle)
    server = TestServer(app)
    await server.start_server()
    fake.url = str(server.make_url("")).rstrip("/")
    yield fake
    await server.close()


@pytest.fixture
async def session() -> AsyncIterator[aiohttp.ClientSession]:
    """The caller's session."""
    async with aiohttp.ClientSession() as s:
        yield s


@pytest.fixture
def client(api: FakeApi, session: aiohttp.ClientSession) -> HehkuClient:
    """A client with a credential, talking to the fake."""
    return HehkuClient(session, TOKEN, base_url=api.url)
