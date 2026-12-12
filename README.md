# hehku

Async Python client of the [Hehku](https://hehku.app) public API: your Hehku
meat thermometers, their cooks and the alerts that fire on them. Used by the
official Hehku integration of Home Assistant.

- Sign in once with the Hehku email and password; the library exchanges them
  for a credential of this installation. Keep only that credential; the
  password is never needed again.
- Read the probes and cooks (`get_state`), the alerts once each (`EventFeed`),
  change a cook's target and acknowledge an alert.
- Every value is the Hehku app's own (readings, phase, estimate). The library
  computes nothing.

```python
import aiohttp
from hehku import EventFeed, HehkuClient

async with aiohttp.ClientSession() as session:
    client = HehkuClient(session)
    login = await client.login(
        "cook@example.com", "password", name="My script", instance_id="my-script-1"
    )
    token = login.token  # store this, not the password

    state = await client.get_state(lang="en")
    for probe in state.probes:
        cook = probe.cook
        print(probe.id, probe.temperature, cook and cook.state, cook and cook.ready_at)

    feed = EventFeed(client)
    await feed.poll()  # starts the cursor
    # every 30 s:
    for event in await feed.poll():
        print(event.type, event.cook_name)
```

## API

| Call | Endpoint |
|---|---|
| `login(email, password, *, name, instance_id, scopes)` | `POST /v1/auth/login` |
| `get_me()` | `GET /v1/me` |
| `revoke_token()` | `DELETE /v1/auth/token` |
| `get_state(lang=)` | `GET /v1/state` |
| `get_events(since, lang=)` / `EventFeed.poll()` | `GET /v1/events` |
| `set_target(session_id, temperature, base_rev=)` | `POST /v1/sessions/:id/commands` |
| `acknowledge_alert(session_id, alert_key, base_rev=)` | `POST /v1/sessions/:id/commands` |

Errors are exceptions by the API's `code`: `HehkuInvalidCredentialsError`,
`HehkuUnauthorizedError` (sign in again), `HehkuForbiddenError`,
`HehkuNotFoundError`, `HehkuNotAllowedError`, `HehkuAlertChangedError`,
`HehkuCookOverError`, `HehkuConflictError`, `HehkuRateLimitError`
(`retry_after` seconds), `HehkuAuthUnavailableError` and
`HehkuConnectionError` (network, timeouts, 5xx). All derive from `HehkuError`.

Limits: 60 requests a minute per connection; poll the state and the events
every 30 seconds.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
pytest
```

## License

Apache License 2.0.
