"""Async client of the Hehku public API v1 (https://api.hehku.app/v1).

All HTTP of the Home Assistant integration goes through this class. The caller
owns the ``aiohttp.ClientSession``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
import json
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp

from .const import DEFAULT_BASE_URL, DEFAULT_TIMEOUT, USER_AGENT
from .exceptions import (
    HehkuConnectionError,
    HehkuError,
    HehkuResponseError,
    error_for,
)
from .models import CommandResult, EventsPage, LoginResult, Me, State


def _retry_after(value: str | None) -> int | None:
    """``Retry-After`` in seconds; the API sends whole seconds."""
    if value is None:
        return None
    try:
        seconds = int(value.strip())
    except ValueError:
        return None
    return max(0, seconds)


_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _checked_base_url(base_url: str) -> str:
    """The base URL without a trailing slash.

    The password and the credential travel to this address, so it must be
    ``https``; plain ``http`` is accepted only for this machine (tests).
    """
    url = base_url.rstrip("/")
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.hostname:
        return url
    if parts.scheme == "http" and parts.hostname in _LOOPBACK_HOSTS:
        return url
    raise ValueError("base_url must be an https address.")


class HehkuClient:
    """Talks to the Hehku public API.

    Sign in once with ``login`` (email and password are sent only then) and keep
    the returned ``LoginResult.token``; every other call uses that credential.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        request_timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        """Create a client on the caller's ``session``."""
        self._session = session
        self._token = token
        self._base_url = _checked_base_url(base_url)
        self._timeout = request_timeout

    @property
    def token(self) -> str | None:
        """The credential in use."""
        return self._token

    @token.setter
    def token(self, value: str | None) -> None:
        self._token = value

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        body: Mapping[str, Any] | None = None,
        authenticated: bool = True,
    ) -> dict[str, Any]:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if authenticated:
            if not self._token:
                raise error_for(401, "unauthorized", "No credential set.")
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            async with asyncio.timeout(self._timeout):
                async with self._session.request(
                    method,
                    f"{self._base_url}{path}",
                    params=params,
                    json=body,
                    headers=headers,
                    # The API never redirects; a redirect is not followed, so the
                    # password or the credential never goes to another address.
                    allow_redirects=False,
                ) as response:
                    text = await response.text()
                    status = response.status
                    retry_after = _retry_after(response.headers.get("Retry-After"))
        except TimeoutError as err:
            raise HehkuConnectionError("Timed out talking to Hehku.") from err
        except aiohttp.ClientError as err:
            raise HehkuConnectionError(f"Could not reach Hehku: {err}") from err

        if 300 <= status < 400:
            raise HehkuResponseError(f"Unexpected redirect (HTTP {status}).")

        data: Any = None
        if text:
            try:
                data = json.loads(text)
            except ValueError as err:
                if status < 400:
                    raise HehkuResponseError("The answer was not JSON.") from err

        if status >= 400:
            code = data.get("code") if isinstance(data, dict) else None
            message = data.get("error") if isinstance(data, dict) else None
            raise error_for(
                status,
                code if isinstance(code, str) else None,
                message if isinstance(message, str) else f"HTTP {status}",
                retry_after=retry_after,
            )
        if not isinstance(data, dict):
            raise HehkuResponseError("The answer was not a JSON object.")
        return data

    async def login(
        self,
        email: str,
        password: str,
        *,
        name: str | None = None,
        instance_id: str | None = None,
        scopes: Iterable[str] | None = None,
    ) -> LoginResult:
        """Exchange the account's email and password for a credential.

        The password is sent once and not kept. ``instance_id`` names this
        installation: signing in again with the same value replaces the earlier
        connection. The returned token is also set on this client.
        """
        body: dict[str, Any] = {"email": email, "password": password}
        if name is not None:
            body["name"] = name
        if instance_id is not None:
            body["instanceId"] = instance_id
        if scopes is not None:
            body["scopes"] = list(scopes)
        result = LoginResult.from_dict(
            await self._request("POST", "/v1/auth/login", body=body, authenticated=False)
        )
        if not result.token:
            raise HehkuResponseError("The sign-in answer had no credential.")
        self._token = result.token
        return result

    async def get_me(self) -> Me:
        """Check the credential and return the connection it belongs to."""
        return Me.from_dict(await self._request("GET", "/v1/me"))

    async def revoke_token(self) -> bool:
        """Remove this connection from the account; the credential stops working."""
        data = await self._request("DELETE", "/v1/auth/token")
        return data.get("removed") is True

    async def get_state(self, *, lang: str | None = None) -> State:
        """The account's probes and their cooks now.

        ``lang`` (da, de, en, et, fi, sv) is the language of generated cook names.
        """
        params = {"lang": lang} if lang else None
        return State.from_dict(await self._request("GET", "/v1/state", params=params))

    async def get_events(
        self, since: str | None = None, *, lang: str | None = None
    ) -> EventsPage:
        """Alerts fired since the cursor ``since`` (None: start from now).

        An event may repeat in the next answer; use ``EventFeed`` to get each
        event once.
        """
        params: dict[str, str] = {}
        if since:
            params["since"] = since
        if lang:
            params["lang"] = lang
        return EventsPage.from_dict(
            await self._request("GET", "/v1/events", params=params or None)
        )

    async def _command(self, session_id: str, body: dict[str, Any]) -> CommandResult:
        if not session_id:
            raise HehkuError("A cook id is needed.")
        return CommandResult.from_dict(
            await self._request(
                "POST",
                f"/v1/sessions/{quote(session_id, safe='')}/commands",
                body=body,
            )
        )

    async def set_target(
        self, session_id: str, temperature: float, *, base_rev: int | None = None
    ) -> CommandResult:
        """Change the cook's target core temperature (°C, 10–120).

        With ``base_rev`` (the cook's ``rev`` the user saw) the server refuses
        the change if the cook changed since (``HehkuConflictError``).
        """
        body: dict[str, Any] = {"type": "set_target", "temperature": temperature}
        if base_rev is not None:
            body["baseRev"] = base_rev
        return await self._command(session_id, body)

    async def acknowledge_alert(
        self, session_id: str, alert_key: str, *, base_rev: int | None = None
    ) -> CommandResult:
        """Acknowledge the alert showing now (``Cook.alert.key``) everywhere."""
        body: dict[str, Any] = {"type": "acknowledge_alert", "alertKey": alert_key}
        if base_rev is not None:
            body["baseRev"] = base_rev
        return await self._command(session_id, body)
