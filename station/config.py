"""Environment configuration for Kampong Wire Station.

Reads the Hub connection settings and the programme time from the
environment (after ``python-dotenv`` loads a local ``.env`` file if present).
No secret is committed to the repository (Req 8).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

DEFAULT_PROGRAMME_TIME = "08:00"


class ConfigError(Exception):
    """Raised when a required environment variable is missing or empty."""


@dataclass(frozen=True)
class Config:
    """Resolved station configuration.

    Attributes:
        hub_url: Base URL of the senior-care Hub (``HUB_URL``).
        station_token: Bearer token used to authenticate to the Hub
            (``STATION_TOKEN``).
        programme_time: SGT programme time as ``"HH:MM"`` (``PROGRAMME_TIME``),
            defaulting to ``"08:00"`` when unset.
    """

    hub_url: str
    station_token: str
    programme_time: str


def load() -> Config:
    """Load configuration from the environment.

    Loads a local ``.env`` file if present, then reads ``HUB_URL``,
    ``STATION_TOKEN``, and ``PROGRAMME_TIME``. ``PROGRAMME_TIME`` defaults to
    ``"08:00"`` SGT when unset (Req 8.2).

    Returns:
        A frozen :class:`Config`.

    Raises:
        ConfigError: If ``HUB_URL`` or ``STATION_TOKEN`` is missing or empty,
            naming the offending variable.
    """
    load_dotenv()

    hub_url = _require("HUB_URL")
    station_token = _require("STATION_TOKEN")
    programme_time = (os.environ.get("PROGRAMME_TIME") or "").strip() or DEFAULT_PROGRAMME_TIME

    return Config(
        hub_url=hub_url,
        station_token=station_token,
        programme_time=programme_time,
    )


def _require(name: str) -> str:
    """Return a required, non-empty environment variable or raise ConfigError."""
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise ConfigError(f"Required environment variable {name} is missing or empty")
    return value
