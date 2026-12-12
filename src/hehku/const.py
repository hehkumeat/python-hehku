"""Constants of the Hehku public API v1."""

from __future__ import annotations

__version__ = "0.1.0"

DEFAULT_BASE_URL = "https://api.hehku.app"

DEFAULT_TIMEOUT = 15.0
USER_AGENT = f"python-hehku/{__version__}"

#: The schema version of every v1 answer.
SCHEMA_VERSION = 1

#: Languages of generated cook names (``lang``).
LANGUAGES = ("da", "de", "en", "et", "fi", "sv")

#: The target range ``set_target`` accepts, °C.
TARGET_MIN_C = 10.0
TARGET_MAX_C = 120.0

#: Requests a minute per connection; the intended poll is every 30 s.
REQUESTS_PER_MINUTE = 60
POLL_INTERVAL_SECONDS = 30

#: How long ``EventFeed`` remembers an event id (the API re-sends 120 s).
EVENT_MEMORY_SECONDS = 600
