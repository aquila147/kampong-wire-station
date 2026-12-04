"""Scheduled Hub safety-evaluation Watcher (Req 4).

The Watcher runs the Hub's safety evaluation every five minutes so an
escalation starts promptly when the senior does not check in (Req 4.1). Each
tick posts to ``/api/station/evaluate`` via :class:`~station.hub_client.HubClient`
and records the returned action name in Crew memory (Req 4.2). An action name
outside the known set is recorded as an error rather than treated as a valid
action (Req 4.3), and a Hub failure is logged and recorded as nothing for that
tick so the loop keeps running (see the design's Error Handling section).

The module exposes three entry points:

- :func:`tick` runs a single evaluation and records the outcome.
- :func:`run` loops forever, calling :func:`tick` every five minutes.
- :func:`main` wires config + client and starts :func:`run` (the schedule
  entry point named by the App manifest).
"""

from __future__ import annotations

import logging
import time
from datetime import date as _date
from datetime import datetime, timedelta, timezone

from station import memory
from station.config import Config, load
from station.hub_client import HubClient, HubError

logger = logging.getLogger(__name__)

# The action names the Hub evaluation may legitimately return (Req 4.3). Any
# other value is recorded as an error in Crew memory rather than as an action.
KNOWN_ACTIONS = frozenset(
    {
        "NOTHING",
        "RADIO_OFFLINE",
        "START_LADDER",
        "ESCALATE",
        "RESOLVE",
    }
)

# Singapore Standard Time is UTC+8 with no daylight saving; the memory store
# keys records by the SGT calendar day.
SGT = timezone(timedelta(hours=8))

# The Watcher runs the evaluation every five minutes (Req 4.1).
INTERVAL_SECONDS = 5 * 60


def _today_sgt() -> _date:
    """Return the current SGT calendar day used to key the memory record."""
    return datetime.now(SGT).date()


def tick(hub_client: HubClient) -> None:
    """Run one Hub safety evaluation and record the outcome (Req 4).

    Posts to ``/api/station/evaluate`` and records the returned action name in
    Crew memory for the current SGT day (Req 4.2). An action name outside
    :data:`KNOWN_ACTIONS` is recorded as an error (Req 4.3). A :class:`HubError`
    is logged and recorded as nothing for this tick; it is never re-raised, so a
    single Hub failure does not stop the schedule.

    Args:
        hub_client: The authenticated Hub client used to post the evaluation.
    """
    try:
        response = hub_client.post_evaluate()
    except HubError as exc:
        # Hub non-2xx: log and record nothing for this tick, then keep going.
        logger.warning("Hub evaluation failed; recording no action: %s", exc)
        return

    action = response.get("action")
    today = _today_sgt()

    if not isinstance(action, str) or action not in KNOWN_ACTIONS:
        # Unexpected or missing action name: record it as an error (Req 4.3).
        recorded = action if isinstance(action, str) else repr(action)
        logger.warning("Unexpected evaluation action %r; recording as error", action)
        memory.record_action(today, recorded, is_error=True)
        return

    logger.info("Evaluation action %s", action)
    memory.record_action(today, action)


def run(hub_client: HubClient, *, interval_seconds: int = INTERVAL_SECONDS) -> None:
    """Run :func:`tick` on a fixed schedule, forever (Req 4.1).

    Calls :func:`tick` immediately, then once every ``interval_seconds`` (five
    minutes by default). Because :func:`tick` swallows :class:`HubError`, the
    loop keeps ticking across transient Hub failures. Exit by interrupting the
    process (``KeyboardInterrupt`` is caught and logged).

    Args:
        hub_client: The authenticated Hub client used for each evaluation.
        interval_seconds: Seconds between evaluations; defaults to five minutes.
    """
    logger.info("Watcher starting; evaluating every %d seconds", interval_seconds)
    try:
        while True:
            tick(hub_client)
            time.sleep(interval_seconds)
    except KeyboardInterrupt:
        logger.info("Watcher stopped")


def main(config: Config | None = None) -> None:
    """Schedule entry point: build the Hub client and run the Watcher loop.

    Loads configuration from the environment when ``config`` is not supplied,
    constructs a :class:`HubClient`, and starts :func:`run`.

    Args:
        config: Optional pre-loaded configuration; loaded via
            :func:`station.config.load` when omitted.
    """
    if config is None:
        config = load()
    hub_client = HubClient(config)
    run(hub_client)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
