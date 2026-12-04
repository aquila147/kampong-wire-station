"""Per-day Crew memory store for Kampong Wire Station.

A small JSON-backed store that records, for each SGT calendar day, which
segment kinds were sent, which were dropped (with reasons), the scam
Source_Line retained for the dashboard, and the Watcher actions seen that day
(Req 5). Prior-date records stay readable so the Producer can see patterns over
time (Req 5.3).

The store keeps one JSON file holding a map of ISO date -> day record. There is
no dependence on replay data between days: each day's record is self-contained
and the Hub does not track replays.

Day record shape (per the design)::

    {
      "date": "2026-01-18",
      "programme_id": "2026-01-18",
      "sent_kinds": ["weather", "scam", "news"],
      "source_line": "Source: https://www.police.gov.sg/...",
      "dropped": [ { "kind": "news", "reason": "exceeds 40 words" } ],
      "actions": [ { "action": "NOTHING", "error": false } ]
    }
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date as _date
from pathlib import Path

DEFAULT_STORE_PATH = Path("station_memory.json")

# Environment variable allowing an operator (or a test) to point the store at a
# specific file without changing call sites.
STORE_PATH_ENV = "STATION_MEMORY_PATH"


@dataclass
class ProgrammeRecord:
    """The programme recorded for a single day (for the dashboard)."""

    date: str
    programme_id: str | None
    sent_kinds: list[str]
    source_line: str | None


@dataclass
class DayRecord:
    """The full memory record for a single SGT calendar day."""

    date: str
    programme_id: str | None = None
    sent_kinds: list[str] = field(default_factory=list)
    source_line: str | None = None
    dropped: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)

    def to_json(self) -> dict:
        """Serialise this record to a plain JSON-ready dict."""
        return {
            "date": self.date,
            "programme_id": self.programme_id,
            "sent_kinds": list(self.sent_kinds),
            "source_line": self.source_line,
            "dropped": [dict(d) for d in self.dropped],
            "actions": [dict(a) for a in self.actions],
        }

    @classmethod
    def from_json(cls, data: dict) -> DayRecord:
        """Build a record from a stored JSON dict, tolerating missing keys."""
        return cls(
            date=data["date"],
            programme_id=data.get("programme_id"),
            sent_kinds=list(data.get("sent_kinds") or []),
            source_line=data.get("source_line"),
            dropped=[dict(d) for d in (data.get("dropped") or [])],
            actions=[dict(a) for a in (data.get("actions") or [])],
        )


def _store_path() -> Path:
    """Resolve the JSON store path (env override, else the default file)."""
    override = (os.environ.get(STORE_PATH_ENV) or "").strip()
    return Path(override) if override else DEFAULT_STORE_PATH


def _iso(date: str | _date) -> str:
    """Normalise a date argument to an ISO ``YYYY-MM-DD`` string."""
    if isinstance(date, _date):
        return date.isoformat()
    return str(date)


def _load_all(path: Path) -> dict[str, dict]:
    """Load the whole store as a date -> record dict, or empty if absent."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    if not text.strip():
        return {}
    data = json.loads(text)
    # Stored as a map of ISO date -> day record.
    return dict(data)


def _write_all(path: Path, store: dict[str, dict]) -> None:
    """Write the whole store back to disk (keys sorted by date)."""
    ordered = {key: store[key] for key in sorted(store)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(ordered, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _get_day(store: dict[str, dict], iso: str) -> DayRecord:
    """Return the existing day record for ``iso`` or a fresh empty one."""
    existing = store.get(iso)
    if existing is not None:
        return DayRecord.from_json(existing)
    return DayRecord(date=iso)


def record_programme(
    date: str | _date,
    programme_id: str | None,
    sent_kinds: list[str],
    source_line: str | None,
) -> None:
    """Record a sent programme for ``date`` (Req 5.1).

    Stores the programme ``id``, the kinds of the sent segments, and the scam
    Source_Line retained for the dashboard. Replaces any programme already
    recorded for that date while preserving the day's dropped/action records.

    Args:
        date: SGT calendar day (``datetime.date`` or ISO ``YYYY-MM-DD`` string).
        programme_id: The Hub programme id, or ``None`` if unknown.
        sent_kinds: Kinds of the segments that were sent.
        source_line: The retained scam Source_Line, or ``None``.
    """
    path = _store_path()
    iso = _iso(date)
    store = _load_all(path)
    day = _get_day(store, iso)
    day.programme_id = programme_id
    day.sent_kinds = list(sent_kinds)
    day.source_line = source_line
    store[iso] = day.to_json()
    _write_all(path, store)


def record_drop(date: str | _date, kind: str, reason: str) -> None:
    """Record a dropped segment for ``date`` (Req 5.2).

    Appends a ``{"kind", "reason"}`` entry to the day's dropped list.

    Args:
        date: SGT calendar day (``datetime.date`` or ISO ``YYYY-MM-DD`` string).
        kind: The dropped segment kind (``weather``/``scam``/``news``).
        reason: Human-readable drop reason recorded by the Safety Reviewer.
    """
    path = _store_path()
    iso = _iso(date)
    store = _load_all(path)
    day = _get_day(store, iso)
    day.dropped.append({"kind": kind, "reason": reason})
    store[iso] = day.to_json()
    _write_all(path, store)


def record_action(date: str | _date, action: str, *, is_error: bool = False) -> None:
    """Record a Watcher action for ``date`` (Req 4.2, 4.3).

    Appends an ``{"action", "error"}`` entry to the day's action list. The
    Watcher sets ``is_error=True`` when the action name is outside the known
    set.

    Args:
        date: SGT calendar day (``datetime.date`` or ISO ``YYYY-MM-DD`` string).
        action: The action name returned by the Hub evaluation.
        is_error: Whether the action was recorded as an error.
    """
    path = _store_path()
    iso = _iso(date)
    store = _load_all(path)
    day = _get_day(store, iso)
    day.actions.append({"action": action, "error": is_error})
    store[iso] = day.to_json()
    _write_all(path, store)


def last_programme() -> ProgrammeRecord | None:
    """Return the most recent day's programme for the dashboard (Req 7.2, 7.3).

    Scans the store for the latest date that recorded sent segments and returns
    its programme id, sent kinds, and scam Source_Line. Returns ``None`` when no
    programme has been recorded.
    """
    path = _store_path()
    store = _load_all(path)
    for iso in sorted(store, reverse=True):
        day = DayRecord.from_json(store[iso])
        if day.sent_kinds:
            return ProgrammeRecord(
                date=day.date,
                programme_id=day.programme_id,
                sent_kinds=list(day.sent_kinds),
                source_line=day.source_line,
            )
    return None


def read_day(date: str | _date) -> DayRecord:
    """Return the full record for ``date`` (Req 5.3).

    Prior-date records are readable so the Producer can see sent/dropped
    patterns over time. Returns an empty :class:`DayRecord` for that date when
    nothing has been recorded.

    Args:
        date: SGT calendar day (``datetime.date`` or ISO ``YYYY-MM-DD`` string).
    """
    path = _store_path()
    iso = _iso(date)
    store = _load_all(path)
    return _get_day(store, iso)
