"""Typed views of the Hehku public API v1 answers.

Parsing is tolerant, as the contract asks: unknown fields are ignored, unknown
enum values become ``UNKNOWN`` (``EventType.OTHER`` for events), and a missing
or malformed field becomes ``None``. Every value is the API's own: nothing is
computed, smoothed or extrapolated here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Self

ACTION_SET_TARGET = "set_target"
ACTION_ACKNOWLEDGE_ALERT = "acknowledge_alert"

SCOPE_READ_LIVE = "read-live"
SCOPE_CONTROL_LIVE = "control-live"


class _TolerantEnum(StrEnum):
    """A string enum whose unknown values map to ``UNKNOWN``."""

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        return cls.__members__.get("UNKNOWN")  # type: ignore[return-value]

    @classmethod
    def parse(cls, value: Any) -> Self | None:
        """Return the member for ``value``; None when the value is absent."""
        if not isinstance(value, str):
            return None
        return cls(value)


class CookState(_TolerantEnum):
    """The cook's phase, as the app shows it."""

    WAITING = "waiting"
    NOT_STARTED = "not_started"
    COOKING = "cooking"
    RESTING = "resting"
    FINISHED = "finished"
    UNKNOWN = "unknown"


class TargetType(_TolerantEnum):
    """What the cook aims at: a core temperature or a time."""

    TEMPERATURE = "temperature"
    TIME = "time"
    UNKNOWN = "unknown"


class Via(_TolerantEnum):
    """How the probe reaches Hehku."""

    PHONE = "phone"
    DOCK = "dock"
    BRIDGE = "bridge"
    UNKNOWN = "unknown"


class EventType(_TolerantEnum):
    """The kind of an alert event; a type this version does not know is ``OTHER``."""

    TAKE_OFF_HEAT = "take_off_heat"
    TAKE_OFF_HEAT_SOON = "take_off_heat_soon"
    RESTING_DONE = "resting_done"
    TEMPERATURE_ALERT = "temperature_alert"
    OVEN_TEMPERATURE_OUT_OF_RANGE = "oven_temperature_out_of_range"
    TIMER = "timer"
    CONNECTION_LOST = "connection_lost"
    OVERHEAT = "overheat"
    OTHER = "other"

    @classmethod
    def _missing_(cls, value: object) -> EventType:
        return cls.OTHER


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def _time(value: Any) -> datetime | None:
    """An ISO 8601 UTC string as an aware datetime; None when absent or malformed."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


@dataclass(frozen=True, slots=True, kw_only=True)
class Connection:
    """One Home Assistant (or other) connection of the account."""

    id: str
    name: str | None
    client: str | None
    scopes: tuple[str, ...]
    created_at: datetime | None
    last_used_at: datetime | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the API's ``connection`` object."""
        scopes = data.get("scopes")
        return cls(
            id=str(data.get("id", "")),
            name=_str(data.get("name")),
            client=_str(data.get("client")),
            scopes=tuple(s for s in scopes if isinstance(s, str))
            if isinstance(scopes, list)
            else (),
            created_at=_time(data.get("createdAt")),
            last_used_at=_time(data.get("lastUsedAt")),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginResult:
    """The answer of a sign-in: the credential is shown only here, once."""

    token: str
    account_id: str
    connection: Connection
    replaced_connection_ids: tuple[str, ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the ``POST /v1/auth/login`` answer."""
        replaced = data.get("replacedConnectionIds")
        return cls(
            token=str(data.get("token", "")),
            account_id=str(_map(data.get("account")).get("id", "")),
            connection=Connection.from_dict(_map(data.get("connection"))),
            replaced_connection_ids=tuple(r for r in replaced if isinstance(r, str))
            if isinstance(replaced, list)
            else (),
        )

    def __repr__(self) -> str:
        # Never print the credential.
        return (
            f"LoginResult(account_id={self.account_id!r}, "
            f"connection={self.connection!r}, token='***')"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Me:
    """The connection itself (``GET /v1/me``)."""

    account_id: str
    connection: Connection

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the ``GET /v1/me`` answer."""
        return cls(
            account_id=str(_map(data.get("account")).get("id", "")),
            connection=Connection.from_dict(_map(data.get("connection"))),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ProbeConnection:
    """Which links of the probe are up now; None = not known or not applicable."""

    probe: bool
    phone: bool | None
    dock: bool | None
    bridge: bool | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the probe's ``connection`` object."""
        return cls(
            probe=data.get("probe") is True,
            phone=_bool(data.get("phone")),
            dock=_bool(data.get("dock")),
            bridge=_bool(data.get("bridge")),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CookAlert:
    """The alert banner showing now in the app."""

    key: str
    kind: str | None
    title: str | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the cook's ``alert`` object."""
        return cls(
            key=str(data.get("key", "")),
            kind=_str(data.get("kind")),
            title=_str(data.get("title")),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class SecondProbe:
    """The second probe of a Duo cook."""

    probe_id: str
    temperature: float | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the cook's ``secondProbe`` object."""
        return cls(
            probe_id=str(data.get("probeId", "")),
            temperature=_float(data.get("temperature")),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Cook:
    """The cook on a probe, exactly as the API projects it from the app.

    While ``estimating`` is true the estimate moments, ``remaining_seconds`` and
    ``progress`` are None: the app shows "estimating" then, never a time.
    """

    session_id: str
    rev: int | None
    name: str | None
    doneness: str | None
    state: CookState | None
    estimating: bool
    target_type: TargetType | None
    target_temperature: float | None
    remove_from_heat_temperature: float | None
    peak_temperature: float | None
    started_at: datetime | None
    elapsed_seconds: int | None
    take_off_heat_at: datetime | None
    rest_ends_at: datetime | None
    ready_at: datetime | None
    phase_started_at: datetime | None
    phase_ends_at: datetime | None
    remaining_seconds: int | None
    progress: float | None
    waiting_for_carryover: bool
    take_off_heat_now: bool
    alert: CookAlert | None
    second_probe: SecondProbe | None
    actions: frozenset[str]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from a probe's ``cook`` object."""
        alert = data.get("alert")
        second = data.get("secondProbe")
        actions = data.get("actions")
        return cls(
            session_id=str(data.get("sessionId", "")),
            rev=_int(data.get("rev")),
            name=_str(data.get("name")),
            doneness=_str(data.get("doneness")),
            state=CookState.parse(data.get("state")),
            estimating=data.get("estimating") is True,
            target_type=TargetType.parse(data.get("targetType")),
            target_temperature=_float(data.get("targetTemperature")),
            remove_from_heat_temperature=_float(data.get("removeFromHeatTemperature")),
            peak_temperature=_float(data.get("peakTemperature")),
            started_at=_time(data.get("startedAt")),
            elapsed_seconds=_int(data.get("elapsedSeconds")),
            take_off_heat_at=_time(data.get("takeOffHeatAt")),
            rest_ends_at=_time(data.get("restEndsAt")),
            ready_at=_time(data.get("readyAt")),
            phase_started_at=_time(data.get("phaseStartedAt")),
            phase_ends_at=_time(data.get("phaseEndsAt")),
            remaining_seconds=_int(data.get("remainingSeconds")),
            progress=_float(data.get("progress")),
            waiting_for_carryover=data.get("waitingForCarryover") is True,
            take_off_heat_now=data.get("takeOffHeatNow") is True,
            alert=CookAlert.from_dict(alert) if isinstance(alert, Mapping) else None,
            second_probe=SecondProbe.from_dict(second)
            if isinstance(second, Mapping)
            else None,
            actions=frozenset(a for a in actions if isinstance(a, str))
            if isinstance(actions, list)
            else frozenset(),
        )

    @property
    def can_set_target(self) -> bool:
        """The connection may change the target of this cook now."""
        return ACTION_SET_TARGET in self.actions

    @property
    def can_acknowledge_alert(self) -> bool:
        """An alert is showing and the connection may acknowledge it."""
        return ACTION_ACKNOWLEDGE_ALERT in self.actions and self.alert is not None


@dataclass(frozen=True, slots=True, kw_only=True)
class Probe:
    """One probe of the account, with its cook when one runs."""

    id: str
    name: str | None
    color: str | None
    tag: int | None
    via: Via | None
    connection: ProbeConnection
    temperature: float | None
    ambient_temperature: float | None
    ambient_sensor_fault: bool | None
    battery_level: int | None
    signal_level: int | None
    updated_at: datetime | None
    second_probe_of: str | None
    #: The probe is shared with the account by its owner (their cook, not this account's).
    shared: bool
    cook: Cook | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from one entry of ``probes``."""
        cook = data.get("cook")
        return cls(
            id=str(data.get("id", "")),
            name=_str(data.get("name")),
            color=_str(data.get("color")),
            tag=_int(data.get("tag")),
            via=Via.parse(data.get("via")),
            connection=ProbeConnection.from_dict(_map(data.get("connection"))),
            temperature=_float(data.get("temperature")),
            ambient_temperature=_float(data.get("ambientTemperature")),
            ambient_sensor_fault=_bool(data.get("ambientSensorFault")),
            battery_level=_int(data.get("batteryLevel")),
            signal_level=_int(data.get("signalLevel")),
            updated_at=_time(data.get("updatedAt")),
            second_probe_of=_str(data.get("secondProbeOf")),
            shared=data.get("shared") is True,
            cook=Cook.from_dict(cook) if isinstance(cook, Mapping) else None,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class State:
    """The account's probes now (``GET /v1/state``)."""

    server_time: datetime | None
    account_id: str
    probes: tuple[Probe, ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the ``GET /v1/state`` answer; entries without an id are skipped."""
        probes = data.get("probes")
        parsed = (
            tuple(Probe.from_dict(p) for p in probes if isinstance(p, Mapping))
            if isinstance(probes, list)
            else ()
        )
        return cls(
            server_time=_time(data.get("serverTime")),
            account_id=str(_map(data.get("account")).get("id", "")),
            probes=tuple(p for p in parsed if p.id),
        )

    @property
    def by_id(self) -> dict[str, Probe]:
        """The probes keyed by their id."""
        return {p.id: p for p in self.probes}


@dataclass(frozen=True, slots=True, kw_only=True)
class Event:
    """An alert that fired on one of the account's cooks."""

    id: str
    type: EventType
    kind: str | None
    at: datetime | None
    probe_id: str | None
    session_id: str | None
    cook_name: str | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from one entry of ``events``."""
        return cls(
            id=str(data.get("id", "")),
            type=EventType.parse(data.get("type")) or EventType.OTHER,
            kind=_str(data.get("kind")),
            at=_time(data.get("at")),
            probe_id=_str(data.get("probeId")),
            session_id=_str(data.get("sessionId")),
            cook_name=_str(data.get("cookName")),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class EventsPage:
    """One answer of ``GET /v1/events``: send ``cursor`` as ``since`` next time."""

    cursor: str
    events: tuple[Event, ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the ``GET /v1/events`` answer; entries without an id are skipped."""
        events = data.get("events")
        parsed = (
            tuple(Event.from_dict(e) for e in events if isinstance(e, Mapping))
            if isinstance(events, list)
            else ()
        )
        return cls(
            cursor=str(data.get("cursor", "")),
            events=tuple(e for e in parsed if e.id),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CommandResult:
    """The answer of a command: ``changed`` is False when there was nothing to do."""

    changed: bool
    rev: int | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Build from the commands answer."""
        return cls(changed=data.get("changed") is True, rev=_int(data.get("rev")))
