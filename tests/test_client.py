"""The client against a local fake of the API."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import aiohttp
import pytest

from hehku import (
    CookState,
    EventType,
    HehkuAlertChangedError,
    HehkuAuthUnavailableError,
    HehkuClient,
    HehkuCommandRejectedError,
    HehkuConflictError,
    HehkuConnectionError,
    HehkuCookOverError,
    HehkuForbiddenError,
    HehkuInvalidCredentialsError,
    HehkuNotAllowedError,
    HehkuNotFoundError,
    HehkuRateLimitError,
    HehkuRequestError,
    HehkuResponseError,
    HehkuUnauthorizedError,
    TargetType,
    Via,
)

from .conftest import LOGIN, TOKEN, FakeApi, event


async def test_login_sends_the_password_once_and_keeps_the_token(
    api: FakeApi, session: aiohttp.ClientSession
) -> None:
    api.add("POST", "/v1/auth/login", status=201, payload=LOGIN)
    client = HehkuClient(session, base_url=api.url)
    result = await client.login(
        "cook@example.com",
        "pw",
        name="Home Assistant",
        instance_id="01JF3S8YQ2K6V0Z4M7Q1C9B5XN",
        scopes=["read-live", "control-live"],
    )
    assert result.token == TOKEN
    assert client.token == TOKEN
    assert result.account_id == "a_5e0c1f8a2b9d4c7e6f3a1b2c"
    assert result.connection.scopes == ("read-live", "control-live")
    assert result.connection.last_used_at is None
    assert TOKEN not in repr(result)
    (seen,) = api.seen("POST", "/v1/auth/login")
    assert seen.body == {
        "email": "cook@example.com",
        "password": "pw",
        "name": "Home Assistant",
        "instanceId": "01JF3S8YQ2K6V0Z4M7Q1C9B5XN",
        "scopes": ["read-live", "control-live"],
    }
    assert "Authorization" not in seen.headers
    assert seen.headers["User-Agent"].startswith("python-hehku/")


async def test_login_without_a_token_in_the_answer_is_an_error(
    api: FakeApi, session: aiohttp.ClientSession
) -> None:
    api.add("POST", "/v1/auth/login", status=201, payload={"schemaVersion": 1})
    with pytest.raises(HehkuResponseError):
        await HehkuClient(session, base_url=api.url).login("a@b.c", "pw")


async def test_state_is_parsed_field_by_field(
    api: FakeApi, client: HehkuClient, state_json: dict[str, Any]
) -> None:
    api.add("GET", "/v1/state", payload=state_json)
    state = await client.get_state(lang="fi")
    (seen,) = api.seen("GET", "/v1/state")
    assert seen.headers["Authorization"] == f"Bearer {TOKEN}"
    assert seen.query == {"lang": "fi"}

    assert state.account_id == "a_5e0c1f8a2b9d4c7e6f3a1b2c"
    assert state.server_time == datetime(2026, 12, 11, 15, 30, tzinfo=UTC)
    main, second = state.probes
    assert main.via is Via.BRIDGE
    assert main.connection.probe is True
    assert main.connection.phone is None
    assert main.temperature == 52.3
    assert main.ambient_sensor_fault is False
    assert main.battery_level == 3
    cook = main.cook
    assert cook is not None
    assert cook.state is CookState.COOKING
    assert cook.target_type is TargetType.TEMPERATURE
    assert cook.target_temperature == 58.0
    assert cook.remaining_seconds == 660
    assert cook.progress == 0.82
    assert cook.ready_at == datetime(2026, 12, 11, 15, 51, tzinfo=UTC)
    assert cook.take_off_heat_at == datetime(2026, 12, 11, 15, 41, tzinfo=UTC)
    assert cook.can_set_target
    assert not cook.can_acknowledge_alert
    assert cook.second_probe is not None
    assert cook.second_probe.probe_id == second.id
    assert second.second_probe_of == main.id
    assert second.cook is None
    assert main.shared is False
    assert state.by_id[second.id] is second


async def test_unknown_fields_and_enum_values_are_tolerated(
    api: FakeApi, client: HehkuClient, state_json: dict[str, Any]
) -> None:
    probe = state_json["probes"][0]
    probe["via"] = "satellite"
    probe["newField"] = {"x": 1}
    probe["shared"] = True
    probe["cook"]["state"] = "smoking"
    probe["cook"]["targetType"] = "weight"
    probe["cook"]["startedAt"] = "not a time"
    probe["cook"]["actions"] = ["set_target", "launch"]
    probe["cook"]["alert"] = {"key": "a1", "kind": None, "title": None}
    state_json["probes"].append({"name": "no id"})
    api.add("GET", "/v1/state", payload=state_json)
    state = await client.get_state()
    assert len(state.probes) == 2
    main = state.probes[0]
    assert main.via is Via.UNKNOWN
    assert main.shared is True
    assert main.cook is not None
    assert main.cook.state is CookState.UNKNOWN
    assert main.cook.target_type is TargetType.UNKNOWN
    assert main.cook.started_at is None
    assert main.cook.actions == frozenset({"set_target", "launch"})
    # An alert shows, but this connection may not acknowledge it.
    assert main.cook.alert is not None
    assert not main.cook.can_acknowledge_alert


async def test_while_estimating_the_api_gives_no_moments(
    api: FakeApi, client: HehkuClient, state_json: dict[str, Any]
) -> None:
    state_json["probes"][0]["cook"] |= {
        "estimating": True,
        "takeOffHeatAt": None,
        "restEndsAt": None,
        "readyAt": None,
        "phaseStartedAt": None,
        "phaseEndsAt": None,
        "remainingSeconds": None,
        "progress": None,
    }
    api.add("GET", "/v1/state", payload=state_json)
    cook = (await client.get_state()).probes[0].cook
    assert cook is not None
    assert cook.estimating is True
    assert cook.ready_at is None
    assert cook.remaining_seconds is None
    assert cook.progress is None


async def test_me_and_revoke(api: FakeApi, client: HehkuClient) -> None:
    api.add(
        "GET",
        "/v1/me",
        payload={
            "schemaVersion": 1,
            "account": {"id": "a_1"},
            "connection": LOGIN["connection"] | {"lastUsedAt": "2026-12-11T15:30:00.000Z"},
        },
    )
    api.add("DELETE", "/v1/auth/token", payload={"schemaVersion": 1, "removed": True})
    me = await client.get_me()
    assert me.account_id == "a_1"
    assert me.connection.last_used_at == datetime(2026, 12, 11, 15, 30, tzinfo=UTC)
    assert await client.revoke_token() is True


async def test_events_with_cursor(api: FakeApi, client: HehkuClient) -> None:
    api.add(
        "GET",
        "/v1/events",
        payload={
            "schemaVersion": 1,
            "cursor": "1765467030000",
            "events": [event("e1"), event("e2", type="brand_new", kind="Future"), {"type": "timer"}],
        },
    )
    page = await client.get_events("1765467000000", lang="fi")
    assert api.seen("GET", "/v1/events")[0].query == {"since": "1765467000000", "lang": "fi"}
    assert page.cursor == "1765467030000"
    assert [e.id for e in page.events] == ["e1", "e2"]
    assert page.events[0].type is EventType.TAKE_OFF_HEAT
    assert page.events[1].type is EventType.OTHER
    assert page.events[1].kind == "Future"


async def test_set_target_and_acknowledge(api: FakeApi, client: HehkuClient) -> None:
    api.add("POST", "/v1/sessions/Zt1k/2/commands", payload={"ok": True, "changed": True, "rev": 413})
    api.add("POST", "/v1/sessions/Zt1k/2/commands", payload={"ok": True, "changed": False, "rev": 413})
    result = await client.set_target("Zt1k/2", 60.5, base_rev=412)
    assert result.changed is True
    assert result.rev == 413
    result = await client.acknowledge_alert("Zt1k/2", "a1")
    assert result.changed is False
    # The id is one path segment (escaped), whatever it contains.
    sent = [r for r in api.requests if r.method == "POST"]
    assert {r.raw_path for r in sent} == {"/v1/sessions/Zt1k%2F2/commands"}
    assert [r.body for r in sent] == [
        {"type": "set_target", "temperature": 60.5, "baseRev": 412},
        {"type": "acknowledge_alert", "alertKey": "a1"},
    ]


async def test_a_cook_id_is_needed(client: HehkuClient) -> None:
    with pytest.raises(Exception, match="cook id"):
        await client.set_target("", 60)


@pytest.mark.parametrize(
    ("status", "code", "expected"),
    [
        (400, "invalid_request", HehkuRequestError),
        (401, "invalid_credentials", HehkuInvalidCredentialsError),
        (401, "unauthorized", HehkuUnauthorizedError),
        (401, None, HehkuUnauthorizedError),
        (403, "forbidden", HehkuForbiddenError),
        (404, "not_found", HehkuNotFoundError),
        (409, "not_allowed", HehkuNotAllowedError),
        (409, "alert_changed", HehkuAlertChangedError),
        (409, "cook_over", HehkuCookOverError),
        (409, "conflict", HehkuConflictError),
        (409, "something_new", HehkuCommandRejectedError),
        (503, "auth_unavailable", HehkuAuthUnavailableError),
        (502, None, HehkuConnectionError),
    ],
)
async def test_error_codes_map_to_exceptions(
    api: FakeApi,
    client: HehkuClient,
    status: int,
    code: str | None,
    expected: type[Exception],
) -> None:
    body = {"error": "Something.", "code": code} if code else {"error": "Something."}
    api.add("POST", "/v1/sessions/s1/commands", status=status, payload=body)
    with pytest.raises(expected) as err:
        await client.set_target("s1", 60)
    if code and status < 500:
        assert getattr(err.value, "code", None) == code
        assert getattr(err.value, "status", None) == status


async def test_auth_unavailable_is_also_a_connection_error(
    api: FakeApi, session: aiohttp.ClientSession
) -> None:
    api.add(
        "POST",
        "/v1/auth/login",
        status=503,
        payload={"error": "Sign-in is not available.", "code": "auth_unavailable"},
    )
    with pytest.raises(HehkuConnectionError):
        await HehkuClient(session, base_url=api.url).login("a@b.c", "pw")


async def test_rate_limit_carries_retry_after(api: FakeApi, client: HehkuClient) -> None:
    api.add(
        "GET",
        "/v1/state",
        status=429,
        headers={"Retry-After": "17"},
        payload={"error": "Too many requests.", "code": "rate_limited"},
    )
    with pytest.raises(HehkuRateLimitError) as err:
        await client.get_state()
    assert err.value.retry_after == 17


async def test_bad_bodies(api: FakeApi, client: HehkuClient) -> None:
    api.add("GET", "/v1/state", text="<html>")
    with pytest.raises(HehkuResponseError):
        await client.get_state()
    api.answers.clear()
    api.add("GET", "/v1/state", payload=[1])
    with pytest.raises(HehkuResponseError):
        await client.get_state()
    api.answers.clear()
    api.add("GET", "/v1/state", status=500, text="oops")
    with pytest.raises(HehkuConnectionError):
        await client.get_state()


async def test_timeout(api: FakeApi, session: aiohttp.ClientSession) -> None:
    api.add("GET", "/v1/state", payload={}, delay=1)
    client = HehkuClient(session, TOKEN, base_url=api.url, request_timeout=0.1)
    with pytest.raises(HehkuConnectionError):
        await client.get_state()


async def test_unreachable(session: aiohttp.ClientSession) -> None:
    client = HehkuClient(session, TOKEN, base_url="http://127.0.0.1:9")
    with pytest.raises(HehkuConnectionError):
        await client.get_state()


async def test_no_credential_is_unauthorized_without_a_request(
    api: FakeApi, session: aiohttp.ClientSession
) -> None:
    with pytest.raises(HehkuUnauthorizedError):
        await HehkuClient(session, base_url=api.url).get_state()
    assert not api.requests


@pytest.mark.parametrize(
    "base_url",
    ["http://api.hehku.app", "http://192.168.1.10:8080", "ftp://api.hehku.app", "api.hehku.app", ""],
)
async def test_the_password_is_sent_only_over_https(
    session: aiohttp.ClientSession, base_url: str
) -> None:
    with pytest.raises(ValueError):
        HehkuClient(session, base_url=base_url)


async def test_https_and_this_machine_are_accepted(session: aiohttp.ClientSession) -> None:
    HehkuClient(session)
    HehkuClient(session, base_url="https://api.example.com/")
    HehkuClient(session, base_url="http://localhost:8080")
    HehkuClient(session, base_url="http://[::1]:8080")


async def test_a_redirect_is_not_followed(
    api: FakeApi, session: aiohttp.ClientSession
) -> None:
    """The sign-in body (the password) is never sent on to a redirect's address."""
    api.add(
        "POST",
        "/v1/auth/login",
        status=307,
        payload={},
        headers={"Location": f"{api.url}/elsewhere"},
    )
    api.add("POST", "/elsewhere", status=201, payload=LOGIN)
    with pytest.raises(HehkuResponseError):
        await HehkuClient(session, base_url=api.url).login("a@b.c", "pw")
    assert [request.path for request in api.requests] == ["/v1/auth/login"]
