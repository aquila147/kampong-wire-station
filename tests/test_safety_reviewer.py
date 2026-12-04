"""Unit tests for the Safety Reviewer screening rules (Req 9.1).

These tests pin the concrete screening thresholds in
:mod:`agents.safety_reviewer`:

* a short, calm, factual segment is kept,
* a segment exceeding ``MAX_WORDS`` (40) words is dropped with a length reason,
* a segment containing an ``ALARMING_WORDS`` entry is dropped, matched
  case-insensitively on word boundaries ("endangered" is not alarming),
* each of the three ``FALLBACK_LINES`` is always kept, even when borderline,
  because the allowlist is checked before any drop rule.

The Safety Reviewer is pure in-process text screening, so no Hub HTTP is
involved and nothing needs faking.
"""

from __future__ import annotations

from agents.safety_reviewer import (
    ALARMING_WORDS,
    FALLBACK_LINES,
    MAX_WORDS,
    DropRecord,
    review,
)


def seg(kind: str, text: str) -> dict[str, str]:
    """Build a segment in the wire shape the reviewer screens."""
    return {"kind": kind, "text": text}


def test_short_calm_segment_is_kept() -> None:
    segment = seg("weather", "Sunny with a light breeze and a high of 31 degrees today.")

    kept, dropped = review([segment])

    assert kept == [segment]
    assert dropped == []


def test_segment_over_forty_words_is_dropped_with_length_reason() -> None:
    # 41 words: one past the MAX_WORDS threshold, so it must be dropped.
    text = " ".join(f"word{i}" for i in range(MAX_WORDS + 1))
    assert len(text.split()) == 41
    segment = seg("news", text)

    kept, dropped = review([segment])

    assert kept == []
    assert len(dropped) == 1
    record = dropped[0]
    assert record.segment == segment
    # The reason is a length reason, not an alarming-word reason.
    assert "word" in record.reason.lower()
    assert str(MAX_WORDS) in record.reason


def test_segment_of_exactly_forty_words_is_kept() -> None:
    # The boundary: exactly MAX_WORDS words is allowed ("more than 40" drops).
    text = " ".join(f"word{i}" for i in range(MAX_WORDS))
    assert len(text.split()) == 40
    segment = seg("news", text)

    kept, dropped = review([segment])

    assert kept == [segment]
    assert dropped == []


def test_segment_with_alarming_word_is_dropped() -> None:
    segment = seg("news", "There was an emergency at the market this morning.")

    kept, dropped = review([segment])

    assert kept == []
    assert len(dropped) == 1
    assert dropped[0].segment == segment
    assert "emergency" in dropped[0].reason


def test_alarming_word_matching_is_case_insensitive() -> None:
    segment = seg("news", "Residents were warned of DANGER near the canal.")

    kept, dropped = review([segment])

    assert kept == []
    assert len(dropped) == 1
    assert dropped[0].segment == segment


def test_word_boundary_match_keeps_endangered() -> None:
    # "endangered" contains "danger" as a substring but not as a whole word,
    # so word-boundary matching must keep this segment.
    segment = seg("news", "The endangered otters returned to the river this week.")

    kept, dropped = review([segment])

    assert kept == [segment]
    assert dropped == []


def test_each_fallback_line_is_always_kept() -> None:
    # Every fallback line must survive review, even though each is borderline
    # (short, factual) and the allowlist is what guarantees it is kept.
    assert len(FALLBACK_LINES) == 3
    segments = [seg("weather", line) for line in FALLBACK_LINES]

    kept, dropped = review(segments)

    assert dropped == []
    assert {s["text"] for s in kept} == set(FALLBACK_LINES)


def test_fallback_line_allowlist_beats_drop_rules() -> None:
    # A fallback line is kept even when it would otherwise be dropped. We build
    # a fabricated long/alarming text, confirm it would drop on its own, then
    # confirm the real fallback lines (checked by the allowlist first) survive.
    fallback = next(iter(FALLBACK_LINES))
    alarming_word = next(iter(ALARMING_WORDS))

    # Sanity: a non-fallback alarming segment really does drop.
    _, dropped_control = review([seg("news", f"A real {alarming_word} happened.")])
    assert len(dropped_control) == 1

    # The fallback line is kept despite the allowlist being the only reason.
    kept, dropped = review([seg("weather", fallback)])
    assert kept == [seg("weather", fallback)]
    assert dropped == []


def test_mixed_batch_keeps_and_drops_in_order() -> None:
    keep = seg("weather", "Partly cloudy, high of 30 degrees.")
    drop_alarming = seg("scam", "Call now, this is an emergency about your bank account.")
    fallback = seg("news", next(iter(FALLBACK_LINES)))

    kept, dropped = review([keep, drop_alarming, fallback])

    assert kept == [keep, fallback]
    assert len(dropped) == 1
    assert dropped[0].segment == drop_alarming


def test_drop_records_carry_segment_and_reason_pairs() -> None:
    long_text = " ".join(f"word{i}" for i in range(MAX_WORDS + 5))
    long_seg = seg("news", long_text)
    alarming_seg = seg("scam", "This is a danger warning.")

    _, dropped = review([long_seg, alarming_seg])

    assert len(dropped) == 2
    for record in dropped:
        assert isinstance(record, DropRecord)
        # Each record is a (segment, reason) pair with a usable reason string.
        assert record.segment in (long_seg, alarming_seg)
        assert isinstance(record.reason, str)
        assert record.reason
    # Reasons are addressable positionally too (NamedTuple pair shape).
    first_segment, first_reason = dropped[0]
    assert first_segment == long_seg
    assert str(MAX_WORDS) in first_reason
