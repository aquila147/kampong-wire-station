"""The morning Producer agent (Req 1, 2, 3, 5).

The Producer is the scheduled agent that assembles and sends the daily spoken
programme. It runs once each morning, 30 minutes before ``PROGRAMME_TIME`` in
SGT (Req 1.1). Each run performs the flow described in the design:

1. Call the three MCP tools to obtain a weather line, a scam alert, and a news
   headline. A tool's own fallback line passes through unchanged (Req 1.5).
2. Assemble the three segments and retain the scam ``Source: <url>`` line for
   the dashboard, excluding it from spoken text (Req 2).
3. Run the in-process Safety Reviewer before sending (Req 3.1); drop failing
   segments and record each drop in Crew memory (Req 3.2, 3.3, 5.2).
4. Post the kept segments to the Hub (Req 1.2, 1.3). On success, record the
   programme id, the sent kinds, and the retained Source_Line (Req 1.4, 5.1).
   On a Hub failure, record nothing for the day.

The three MCP calls are abstracted behind an injectable :class:`MCPTools` seam
so the Producer can be exercised in tests without a live MCP session. The
default :func:`default_tools` binds the seam to the three sibling MCP tools
named in the design (``sg-weather.get_today_weather``,
``scam-alerts.get_weekly_scam_alert``, ``trusted-news.get_headline``).
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import sys
from dataclasses import dataclass
from datetime import date as _date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable, Protocol

from agents.safety_reviewer import review
from station import memory
from station.config import Config, load
from station.hub_client import HubClient, HubError
from station.segments import assemble_segments

logger = logging.getLogger(__name__)

# Singapore Standard Time is a fixed UTC+8 offset (no daylight saving).
SGT = timezone(timedelta(hours=8), name="SGT")

# The Producer runs this many minutes before PROGRAMME_TIME (Req 1.1).
LEAD_MINUTES = 30

# A single MCP tool call: takes no arguments and returns a calm, non-empty
# string. The sibling MCP tools never raise, so the seam has no error channel.
ToolCall = Callable[[], str]


class MCPTools(Protocol):
    """The three MCP tool calls the Producer depends on.

    Each method returns the raw string from the corresponding MCP tool. The
    sibling tools never raise and always return a non-empty string, so a
    fallback line is ordinary text to the Producer (Req 1.5). Tests supply a
    fake implementation to exercise the Producer without a live MCP session.
    """

    def get_today_weather(self) -> str:
        """Return the raw ``sg-weather.get_today_weather`` output."""
        ...

    def get_weekly_scam_alert(self) -> str:
        """Return the raw ``scam-alerts.get_weekly_scam_alert`` output."""
        ...

    def get_headline(self) -> str:
        """Return the raw ``trusted-news.get_headline`` output."""
        ...


@dataclass(frozen=True)
class CallableMCPTools:
    """An :class:`MCPTools` built from three plain callables.

    This lets the MCP seam be assembled from any three zero-argument callables
    returning strings, including the live MCP tool invocations bound in
    :func:`default_tools` and the fakes supplied by tests.
    """

    weather: ToolCall
    scam: ToolCall
    news: ToolCall

    def get_today_weather(self) -> str:
        return self.weather()

    def get_weekly_scam_alert(self) -> str:
        return self.scam()

    def get_headline(self) -> str:
        return self.news()


# The sibling repo holding the three MCP servers, resolved from this repo root
# (``../kampong-wire``). The servers are referenced, not copied (design,
# ``.kiro/settings/mcp.json``).
_SIBLING_REPO = Path(__file__).resolve().parents[1].parent / "kampong-wire"

# Each sibling server file and the tool function it defines (design: the three
# tools ``get_today_weather``, ``get_weekly_scam_alert``, ``get_headline``).
_MCP_SERVERS = {
    "sg-weather": ("mcp/sg-weather/server.py", "get_today_weather"),
    "scam-alerts": ("mcp/scam-alerts/server.py", "get_weekly_scam_alert"),
    "trusted-news": ("mcp/trusted-news/server.py", "get_headline"),
}


def _load_tool(server: str) -> ToolCall:
    """Import a sibling MCP server module and return its tool function.

    The server file is loaded directly from ``../kampong-wire`` with
    :mod:`importlib`. Each server does ``from hub import ...`` against its own
    repo root, so that root is placed on ``sys.path`` before the module runs.
    The returned callable is the plain tool function (``get_today_weather``,
    ``get_weekly_scam_alert``, or ``get_headline``); the sibling tools take no
    arguments, return a non-empty string, and never raise.
    """
    rel_path, func_name = _MCP_SERVERS[server]
    module_path = _SIBLING_REPO / rel_path

    repo_root = str(_SIBLING_REPO)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    module_name = f"_kampong_wire_mcp_{server.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:  # pragma: no cover - import guard
        raise ImportError(f"Cannot load MCP server {server} from {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return getattr(module, func_name)


def default_tools() -> MCPTools:
    """Bind the MCP seam to the three sibling MCP tool functions (Req 1.1).

    The three MCP servers are referenced from the sibling repo at
    ``../kampong-wire/mcp/`` and registered in ``.kiro/settings/mcp.json``.
    Each server module is loaded directly with :mod:`importlib` and its tool
    function is called in-process. Loading is deferred to first call so
    importing the Producer never requires the sibling repo to be present; the
    modules are only loaded when :func:`run` invokes the seam.

    Returns:
        An :class:`MCPTools` whose methods invoke ``sg-weather``,
        ``scam-alerts``, and ``trusted-news`` respectively.
    """
    # Cache the loaded tool functions so repeated calls import each server once.
    cache: dict[str, ToolCall] = {}

    def _tool(server: str) -> str:
        fn = cache.get(server)
        if fn is None:
            fn = _load_tool(server)
            cache[server] = fn
        return fn()

    return CallableMCPTools(
        weather=lambda: _tool("sg-weather"),
        scam=lambda: _tool("scam-alerts"),
        news=lambda: _tool("trusted-news"),
    )


def run(
    hub_client: HubClient,
    tools: MCPTools,
    *,
    on_date: _date | None = None,
) -> dict | None:
    """Assemble, screen, send, and record one day's programme (Req 1, 2, 3, 5).

    Performs the morning Producer flow once: calls the three MCP tools,
    assembles the three segments (retaining the scam Source_Line for the
    dashboard), runs the Safety Reviewer before sending, posts the kept
    segments to the Hub, and records the outcome in Crew memory.

    Dropped segments are recorded whether or not the send succeeds (Req 5.2).
    The sent kinds, programme id, and Source_Line are recorded only when the
    Hub accepts the programme (Req 5.1); on a :class:`HubError` the programme is
    not recorded for the day.

    Args:
        hub_client: The authenticated Hub client used to post the programme.
        tools: The MCP seam supplying the three raw tool strings.
        on_date: The SGT calendar day to record under. Defaults to today in
            SGT.

    Returns:
        The Hub success body ``{"id", "audioUrl", "metadata"}`` when the
        programme was posted, or ``None`` when the Hub rejected it.
    """
    day = on_date or datetime.now(SGT).date()

    # 1. Call the three MCP tools. A tool's own fallback line passes through
    #    unchanged (Req 1.5).
    weather = tools.get_today_weather()
    scam = tools.get_weekly_scam_alert()
    news = tools.get_headline()

    # 2. Assemble the three segments and retain the scam Source_Line (Req 2).
    segments, source_line = assemble_segments(weather, scam, news)

    # 3. Screen before sending (Req 3.1). Record each drop in Crew memory now,
    #    so drops are remembered even if the subsequent send fails (Req 5.2).
    kept, dropped = review(segments)
    for record in dropped:
        kind = record.segment.get("kind", "unknown")
        memory.record_drop(day, kind, record.reason)

    # 4. Post the kept segments to the Hub (Req 1.2). The kept segments are
    #    already of kind weather/scam/news with the Source_Line excluded.
    payload = [{"kind": s["kind"], "text": s["text"]} for s in kept]
    try:
        result = hub_client.post_programme(payload)
    except HubError as exc:
        # Hub failure: log and record no programme for the day. Drops recorded
        # above stand; no partial programme is posted.
        logger.error("Hub rejected programme for %s: %s", day, exc)
        return None

    # 5. On success, record the programme id, the sent kinds, and the retained
    #    scam Source_Line (Req 1.4, 5.1).
    programme_id = result.get("id")
    sent_kinds = [s["kind"] for s in kept]
    memory.record_programme(day, programme_id, sent_kinds, source_line)
    logger.info(
        "Posted programme %s for %s with kinds %s", programme_id, day, sent_kinds
    )
    return result


def seconds_until_run(now: datetime, programme_time: str) -> float:
    """Return seconds from ``now`` until the next Producer run (Req 1.1).

    The Producer runs 30 minutes before ``PROGRAMME_TIME`` in SGT. The target
    is computed for today; if that moment has already passed, the next day's
    run is returned instead.

    Args:
        now: The current instant. Converted to SGT for the comparison.
        programme_time: ``PROGRAMME_TIME`` as ``"HH:MM"`` SGT.

    Returns:
        The non-negative number of seconds until the next scheduled run.
    """
    now_sgt = now.astimezone(SGT)
    hour, minute = (int(part) for part in programme_time.split(":", 1))
    programme_at = datetime.combine(now_sgt.date(), time(hour, minute), tzinfo=SGT)
    run_at = programme_at - timedelta(minutes=LEAD_MINUTES)
    if run_at <= now_sgt:
        run_at += timedelta(days=1)
    return (run_at - now_sgt).total_seconds()


def main(config: Config | None = None, tools: MCPTools | None = None) -> dict | None:
    """Scheduled entrypoint: run the Producer flow once for today (Req 1).

    Loads configuration from the environment, builds the Hub client and the
    default MCP seam, and runs one programme for the current SGT day. The Crew
    scheduler is responsible for invoking this entrypoint 30 minutes before
    ``PROGRAMME_TIME``; :func:`seconds_until_run` computes that offset for
    callers that schedule themselves.

    Args:
        config: Resolved configuration. Loaded from the environment when
            omitted.
        tools: The MCP seam. Defaults to :func:`default_tools` (the live
            sibling MCP tools) when omitted.

    Returns:
        The Hub success body when a programme was posted, or ``None`` when the
        Hub rejected it.
    """
    cfg = config or load()
    mcp_tools = tools or default_tools()
    hub_client = HubClient(cfg)
    return run(hub_client, mcp_tools)


def _cli(argv: list[str] | None = None) -> int:
    """Command-line entry: ``python -m agents.producer --once`` runs now.

    ``--once`` runs a single programme immediately for today (the same flow the
    scheduler invokes), rather than waiting for the scheduled time. Returns a
    process exit code: 0 when a programme was posted, 1 when the Hub rejected
    it.
    """
    parser = argparse.ArgumentParser(prog="agents.producer")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one programme now instead of waiting for the scheduled time.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO)

    if args.once:
        result = main()
        return 0 if result is not None else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
