"""Required tests for scam Source-line stripping (Req 9.2).

Verify that ``station.segments`` splits the ``scam-alerts`` output so the
spoken scam segment carries only the warning line while the ``Source: <url>``
line is retained separately for the dashboard, and that ``assemble_segments``
builds the three segments in programme order with the Source line excluded
from spoken text.

``station/segments.py`` is a pure text module, so no Hub HTTP is needed to
exercise its behaviour. One test still drives the assembled segments through a
faked ``httpx.Client`` injected into ``HubClient`` to confirm the stripped
segments post with the ``Authorization: Bearer`` header and the expected body
shape, without reaching a real Hub.
"""

from __future__ import annotations

import httpx
import pytest

from station.config import Config
from station.hub_client import PROGRAMME_PATH, HubClient
from station.segments import Segment, assemble_segments, strip_source_line

WARNING = "Watch for fake bank calls asking for your OTP."
SOURCE = "Source: https://www.police.gov.sg/scam-alert"


# --- strip_source_line -------------------------------------------------------


def test_strip_source_line_two_lines_splits_warning_and_source() -> None:
    """A trailing ``Source:`` line is separated from the spoken warning (Req 2.1, 2.2)."""
    spoken, source = strip_source_line(f"{WARNING}\n{SOURCE}")

    assert spoken == WARNING
    assert source == SOURCE


def test_strip_source_line_single_line_returns_text_and_none() -> None:
    """A lone warning line is returned unchanged with no Source line (Req 2.3)."""
    spoken, source = strip_source_line(WARNING)

    assert spoken == WARNING
    assert source is None


def test_strip_source_line_fallback_line_has_no_source() -> None:
    """A single fallback line keeps its text and records no Source line (Req 2.3)."""
    fallback = "There is no scam warning to share today."
    spoken, source = strip_source_line(fallback)

    assert spoken == fallback
    assert source is None


def test_strip_source_line_tolerates_whitespace_before_source() -> None:
    """A Source line indented with whitespace is still detected and trimmed (Req 2.1)."""
    spoken, source = strip_source_line(f"{WARNING}\n   {SOURCE}")

    assert spoken == WARNING
    assert source == SOURCE


def test_strip_source_line_second_line_not_a_source_is_not_stripped() -> None:
    """A non-``Source:`` second line is not treated as a Source line.

    The implementation only splits off a trailing ``Source:`` line; any other
    second line leaves the text unchanged and yields no Source line.
    """
    raw = f"{WARNING}\nStay alert this week."
    spoken, source = strip_source_line(raw)

    assert spoken == raw
    assert source is None


# --- assemble_segments -------------------------------------------------------


def test_assemble_segments_orders_weather_scam_news() -> None:
    """The three segments are produced in programme order (Req 1.1)."""
    segments, _source = assemble_segments(
        "Sunny, 31 degrees.", WARNING, "MRT line reopens after upgrade."
    )

    assert [seg["kind"] for seg in segments] == ["weather", "scam", "news"]


def test_assemble_segments_strips_scam_source_and_returns_it() -> None:
    """The scam segment speaks only the warning; the Source line is returned (Req 2.1, 2.2)."""
    segments, source = assemble_segments(
        "Sunny, 31 degrees.",
        f"{WARNING}\n{SOURCE}",
        "MRT line reopens after upgrade.",
    )

    scam = next(seg for seg in segments if seg["kind"] == "scam")
    assert scam["text"] == WARNING
    assert SOURCE not in scam["text"]
    assert source == SOURCE


def test_assemble_segments_single_scam_line_records_no_source() -> None:
    """A single-line scam alert becomes the text with no Source line recorded (Req 2.3)."""
    segments, source = assemble_segments(
        "Sunny, 31 degrees.", WARNING, "MRT line reopens after upgrade."
    )

    scam = next(seg for seg in segments if seg["kind"] == "scam")
    assert scam["text"] == WARNING
    assert source is None


def test_assemble_segments_preserves_weather_and_news_text() -> None:
    """Non-scam segments carry their raw tool output unchanged (Req 1.1)."""
    weather = "Sunny, 31 degrees."
    news = "MRT line reopens after upgrade."
    segments, _source = assemble_segments(weather, f"{WARNING}\n{SOURCE}", news)

    by_kind = {seg["kind"]: seg["text"] for seg in segments}
    assert by_kind["weather"] == weather
    assert by_kind["news"] == news


# --- faked Hub post of the assembled (stripped) segments ---------------------


class _FakeClient:
    """Minimal stand-in for ``httpx.Client`` capturing a single POST.

    Records the path, JSON body, and headers of the ``post`` call so the test
    can assert the request shape, and returns a canned 200 response. No network
    access occurs.
    """

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def post(self, path: str, *, json=None, headers=None) -> httpx.Response:
        self.calls.append({"path": path, "json": json, "headers": headers or {}})
        return httpx.Response(
            status_code=200,
            json={
                "id": "2026-01-18",
                "audioUrl": "https://hub.example/2026-01-18.m4a",
                "metadata": {"duration": 95, "language": "cantonese"},
            },
            request=httpx.Request("POST", f"https://hub.example{path}"),
        )


def test_post_programme_sends_stripped_segments_with_bearer_header() -> None:
    """The stripped scam segment posts with the bearer header and expected body (Req 9.2).

    The Hub HTTP is faked via an injected client; the Source line never reaches
    the posted spoken text, and the request carries ``Authorization: Bearer``.
    """
    segments, source = assemble_segments(
        "Sunny, 31 degrees.",
        f"{WARNING}\n{SOURCE}",
        "MRT line reopens after upgrade.",
    )
    config = Config(
        hub_url="https://hub.example", station_token="secret-token", programme_time="08:00"
    )
    fake = _FakeClient()
    client = HubClient(config, client=fake)

    result = client.post_programme(segments)

    assert result["id"] == "2026-01-18"
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["path"] == PROGRAMME_PATH
    assert call["headers"]["Authorization"] == "Bearer secret-token"

    sent = call["json"]["segments"]
    assert [seg["kind"] for seg in sent] == ["weather", "scam", "news"]
    sent_scam = next(seg for seg in sent if seg["kind"] == "scam")
    assert sent_scam["text"] == WARNING
    assert SOURCE not in sent_scam["text"]
    # The Source line is retained out-of-band for the dashboard, not posted.
    assert source == SOURCE


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
