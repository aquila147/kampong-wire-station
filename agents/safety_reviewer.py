"""In-process safety screening for station segments (Req 3).

The Safety Reviewer runs in process, invoked by the Producer after segment
assembly and before the programme is sent (Req 3.1). It screens each segment
and returns the kept segments plus a record of every dropped segment with the
reason, so the Producer can both send the kept segments (Req 3.5) and record
each drop in Crew memory (Req 3.2, 3.3).

Screening rules, in evaluation order:

1. Fallback-line allowlist (checked FIRST): a segment whose text equals one of
   the three known MCP :data:`FALLBACK_LINES` is always kept, regardless of the
   word-count and alarming-word checks below (Req 3.4).
2. Word count: a segment whose text has more than :data:`MAX_WORDS` words is
   dropped (Req 3.2).
3. Alarming words: a segment whose text contains an :data:`ALARMING_WORDS`
   entry, matched case-insensitively on word boundaries, is dropped (Req 3.3).
"""

from __future__ import annotations

import logging
import re
from typing import Mapping, NamedTuple

logger = logging.getLogger(__name__)

# A segment is the wire shape sent to the Hub: a mapping with "kind" and "text".
Segment = Mapping[str, str]

# Maximum spoken words allowed in a single segment (Req 3.2).
MAX_WORDS = 40

# Words unsuitable for a senior programme (Req 3.3). Matched case-insensitively
# on word boundaries. "emergency" and "danger" are the words the glossary names.
ALARMING_WORDS = frozenset({"emergency", "danger"})

# The three known MCP fallback strings. A segment whose text equals one of these
# is always kept (Req 3.4); this allowlist is checked before any drop rule.
FALLBACK_LINES = frozenset(
    {
        "The weather report is not ready today.",
        "There is no scam warning to share today.",
        "There is no news to share today.",
    }
)


class DropRecord(NamedTuple):
    """A dropped segment paired with the reason it was dropped.

    Attributes:
        segment: The original segment that was dropped.
        reason: Human-readable reason, suitable for recording in Crew memory.
    """

    segment: Segment
    reason: str


# Precompiled per-word patterns for case-insensitive, word-boundary matching.
_ALARMING_PATTERNS = {
    word: re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE) for word in ALARMING_WORDS
}


def _find_alarming_word(text: str) -> str | None:
    """Return the first alarming word found in ``text``, or ``None``.

    Matching is case-insensitive and respects word boundaries, so "danger"
    matches "Danger" but not "endangered".
    """
    for word, pattern in _ALARMING_PATTERNS.items():
        if pattern.search(text):
            return word
    return None


def _drop_reason(text: str) -> str | None:
    """Return the reason ``text`` should be dropped, or ``None`` to keep it.

    Assumes the caller has already cleared the fallback-line allowlist. The
    word-count check is applied before the alarming-word check so an overly
    long segment reports the length reason.
    """
    word_count = len(text.split())
    if word_count > MAX_WORDS:
        return f"exceeds {MAX_WORDS} words (has {word_count})"

    alarming = _find_alarming_word(text)
    if alarming is not None:
        return f"contains alarming word {alarming!r}"

    return None


def review(segments: list[Segment]) -> tuple[list[Segment], list[DropRecord]]:
    """Screen each segment, returning the kept segments and the dropped ones.

    A segment is dropped when its text has more than :data:`MAX_WORDS` words
    (Req 3.2) or contains an :data:`ALARMING_WORDS` entry (Req 3.3). A segment
    whose text equals one of the :data:`FALLBACK_LINES` is always kept, and the
    allowlist is checked first so a fallback line is never dropped (Req 3.4).

    Args:
        segments: The assembled segments to screen, in order.

    Returns:
        A ``(kept, dropped)`` tuple. ``kept`` is the segments that passed, in
        their original order; ``dropped`` is a list of :class:`DropRecord`,
        each pairing a dropped segment with its reason (Req 3.5).
    """
    kept: list[Segment] = []
    dropped: list[DropRecord] = []

    for segment in segments:
        text = segment.get("text", "")

        # Allowlist first: a fallback line is always kept (Req 3.4).
        if text in FALLBACK_LINES:
            kept.append(segment)
            continue

        reason = _drop_reason(text)
        if reason is None:
            kept.append(segment)
        else:
            logger.info(
                "Dropping %s segment: %s", segment.get("kind", "unknown"), reason
            )
            dropped.append(DropRecord(segment=segment, reason=reason))

    return kept, dropped
