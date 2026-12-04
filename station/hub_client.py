"""HTTP client for the senior-care Hub.

A thin wrapper over ``httpx`` that targets ``HUB_URL`` and attaches
``Authorization: Bearer <STATION_TOKEN>`` to every request (Req 1.3, 4.1, 7.1).
Each method raises :class:`HubError` on any non-2xx response.

The underlying ``httpx.Client`` is injectable so tests can pass a fake client
and assert the request body and header shape without reaching a real Hub.
"""

from __future__ import annotations

from typing import Any

import httpx

from station.config import Config

STATE_PATH = "/api/station/state"
EVALUATE_PATH = "/api/station/evaluate"
PROGRAMME_PATH = "/api/station/programme"


class HubError(Exception):
    """Raised when the Hub returns a non-2xx response.

    Carries the HTTP status code and the raw response body so callers can log
    the failure and record nothing for the day.
    """

    def __init__(self, status_code: int, body: str, *, method: str = "", path: str = "") -> None:
        self.status_code = status_code
        self.body = body
        self.method = method
        self.path = path
        where = f"{method} {path}".strip()
        prefix = f"{where} " if where else ""
        super().__init__(f"{prefix}failed with status {status_code}: {body}")


class HubClient:
    """Authenticated HTTP client for the Hub station API.

    Attaches the bearer token to every request and raises :class:`HubError`
    on non-2xx responses.
    """

    def __init__(self, config: Config, client: httpx.Client | None = None) -> None:
        """Create a client bound to the Hub described by ``config``.

        Args:
            config: Resolved station configuration supplying the Hub base URL
                and bearer token.
            client: Optional ``httpx.Client`` to use for requests. When omitted,
                a client is created targeting ``config.hub_url`` with the
                ``Authorization`` header set. Tests may inject a fake client.
        """
        self._config = config
        self._auth_header = {"Authorization": f"Bearer {config.station_token}"}
        if client is None:
            client = httpx.Client(base_url=config.hub_url, headers=self._auth_header)
        self._client = client

    def get_state(self) -> dict[str, Any]:
        """Fetch the current Hub safety state.

        Returns:
            The parsed camelCase state dict (Req 7.1).

        Raises:
            HubError: If the Hub responds with a non-2xx status.
        """
        response = self._client.get(STATE_PATH, headers=self._auth_header)
        return self._parse(response, method="GET", path=STATE_PATH)

    def post_evaluate(self) -> dict[str, Any]:
        """Run the Hub safety evaluation.

        Returns:
            The parsed response, of the form ``{"action": <name>}`` (Req 4).

        Raises:
            HubError: If the Hub responds with a non-2xx status.
        """
        response = self._client.post(EVALUATE_PATH, headers=self._auth_header)
        return self._parse(response, method="POST", path=EVALUATE_PATH)

    def post_programme(self, segments: list[dict]) -> dict[str, Any]:
        """Post the day's reviewed segments to the Hub.

        Args:
            segments: The kept segments as wire dicts, each ``{"kind", "text"}``.

        Returns:
            The parsed success body ``{"id", "audioUrl", "metadata"}`` (Req 1.4).

        Raises:
            HubError: If the Hub responds with a non-2xx status.
        """
        response = self._client.post(
            PROGRAMME_PATH,
            json={"segments": segments},
            headers=self._auth_header,
        )
        return self._parse(response, method="POST", path=PROGRAMME_PATH)

    def _parse(self, response: httpx.Response, *, method: str, path: str) -> dict[str, Any]:
        """Return the JSON body of a 2xx response or raise :class:`HubError`."""
        if not (200 <= response.status_code < 300):
            raise HubError(response.status_code, response.text, method=method, path=path)
        return response.json()
