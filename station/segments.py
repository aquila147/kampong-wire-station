"""Segment assembly and scam Source-line stripping (Req 1, 2).

The Producer calls the three MCP tools to obtain a weather line, a scam
alert, and a news headline, then builds the three spoken segments that are
posted to the Hub. The ``scam-alerts`` tool may append a second
newline-joined line of the form ``Source: <url>``; that line is excluded
from the spoken text but retained for dashboard display (Req 2).
"""

from __future__ import annotations

from typing import TypedDict


class Segment(TypedDict):
    """One spoken item sent to the Hub.

    Attributes:
        kind: One of ``"weather"``, ``"scam"``, or ``"news"``.
        text: The spoken line for this segment.
    """

    kind: str
    text: str


def strip_source_line(raw: str) -> tuple[str, str | None]:
    """Split scam-alerts output into spoken text and an optional Source line.

    The ``scam-alerts`` tool returns either a single warning line or the
    warning line followed by a newline and a ``Source: <url>`` line. Only the
    spoken warning belongs in the segment text; the Source line is returned
    separately for the dashboard (Req 2).

    Args:
        raw: The raw string returned by ``scam-alerts.get_weekly_scam_alert``.

    Returns:
        A ``(spoken_text, source_line)`` tuple. When ``raw`` contains a
        trailing ``Source:`` line, ``spoken_text`` is the first line and
        ``source_line`` is that ``Source: <url>`` line. When there is no
        Source line, ``spoken_text`` is ``raw`` unchanged and ``source_line``
        is ``None`` (Req 2.1, 2.2, 2.3).
    """
    first, sep, rest = raw.partition("\n")
    if sep and rest.lstrip().startswith("Source:"):
        return first, rest.strip()
    return raw, None


def assemble_segments(
    weather: str, scam: str, news: str
) -> tuple[list[Segment], str | None]:
    """Build the three spoken segments from the raw MCP tool outputs.

    Produces one segment of each kind in programme order (``weather``,
    ``scam``, ``news``). The scam segment carries only the spoken warning;
    any ``Source: <url>`` line is stripped from the text and returned
    separately for the dashboard (Req 1.1, 2).

    Args:
        weather: Raw output of ``sg-weather.get_today_weather``.
        scam: Raw output of ``scam-alerts.get_weekly_scam_alert``.
        news: Raw output of ``trusted-news.get_headline``.

    Returns:
        A ``(segments, source_line)`` tuple. ``segments`` is the three
        segments in order; ``source_line`` is the retained scam
        ``Source: <url>`` line, or ``None`` when the scam alert had no
        Source line.
    """
    scam_text, source_line = strip_source_line(scam)
    segments: list[Segment] = [
        {"kind": "weather", "text": weather},
        {"kind": "scam", "text": scam_text},
        {"kind": "news", "text": news},
    ]
    return segments, source_line
