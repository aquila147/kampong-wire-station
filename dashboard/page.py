"""The single station dashboard page (Req 7).

One page that shows, at a glance, the senior's current safety state and the
last programme the station sent. It reads the live Hub safety state via
:meth:`station.hub_client.HubClient.get_state` and the last programme from Crew
memory via :func:`station.memory.last_programme`.

The page displays (Req 7):

- the nine camelCase fields of the Hub safety snapshot (Req 7.1):
  ``paused``, ``todayCheckedIn``, ``ladderDoneToday``, ``offlineNotified``,
  ``ladderLevel``, ``ladderAcknowledged``, ``ladderResolved``, ``lastCheckin``,
  and ``lastHeartbeat``;
- the sent segment kinds of the last recorded programme (Req 7.2);
- the retained scam source link, when the last programme recorded one (Req 7.3).

The module separates the view model from rendering: :func:`build_view_model`
gathers the data (and is what tests exercise with a fake client), and
:func:`render_html` turns a view model into a self-contained HTML page. The
Hub client is injected, so no live Hub call is required to build the page.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Any

from station.hub_client import HubClient, HubError
from station import memory

# The nine camelCase safety-snapshot fields the dashboard displays, in the
# order they appear on the page (Req 7.1). The labels are the human-readable
# captions shown beside each value.
STATE_FIELDS: tuple[tuple[str, str], ...] = (
    ("paused", "Paused"),
    ("todayCheckedIn", "Checked in today"),
    ("ladderDoneToday", "Ladder done today"),
    ("offlineNotified", "Offline notified"),
    ("ladderLevel", "Ladder level"),
    ("ladderAcknowledged", "Ladder acknowledged"),
    ("ladderResolved", "Ladder resolved"),
    ("lastCheckin", "Last check-in"),
    ("lastHeartbeat", "Last heartbeat"),
)


@dataclass(frozen=True)
class StateField:
    """One safety-snapshot field for display: its key, caption, and value."""

    key: str
    label: str
    value: Any


@dataclass(frozen=True)
class DashboardViewModel:
    """Everything the dashboard page needs to render.

    Attributes:
        state_fields: The nine safety-snapshot fields in display order
            (Req 7.1). ``value`` is ``None`` when a field is absent or the Hub
            state could not be fetched.
        state_error: A human-readable message when the Hub state could not be
            fetched, else ``None``. When set, ``state_fields`` carry ``None``
            values.
        has_programme: Whether a last programme was found in memory.
        programme_date: The SGT date of the last programme, or ``None``.
        programme_id: The Hub programme id of the last programme, or ``None``.
        sent_kinds: The kinds of the last programme's sent segments (Req 7.2).
        source_line: The retained scam Source_Line, or ``None`` (Req 7.3).
    """

    state_fields: list[StateField] = field(default_factory=list)
    state_error: str | None = None
    has_programme: bool = False
    programme_date: str | None = None
    programme_id: str | None = None
    sent_kinds: list[str] = field(default_factory=list)
    source_line: str | None = None


def _source_url(source_line: str | None) -> str | None:
    """Return the bare URL from a ``Source: <url>`` line, else the line itself.

    The memory store keeps the whole ``Source: <url>`` line; the dashboard
    shows a link, so pull the URL out when the conventional prefix is present.
    """
    if not source_line:
        return None
    stripped = source_line.strip()
    prefix = "Source:"
    if stripped.lower().startswith(prefix.lower()):
        return stripped[len(prefix):].strip() or None
    return stripped or None


def build_view_model(hub_client: HubClient) -> DashboardViewModel:
    """Gather the dashboard's data from the Hub and Crew memory (Req 7).

    Fetches the live safety state through ``hub_client`` and reads the last
    programme from memory. A :class:`~station.hub_client.HubError` is caught and
    surfaced as :attr:`DashboardViewModel.state_error` so the page still renders
    the last programme when the Hub is unreachable.

    Args:
        hub_client: The authenticated Hub client used to fetch the state. Inject
            a fake client to build the page without a live Hub call.

    Returns:
        A :class:`DashboardViewModel` ready for :func:`render_html`.
    """
    state: dict[str, Any] | None = None
    state_error: str | None = None
    try:
        state = hub_client.get_state()
    except HubError as exc:
        state_error = f"Could not load Hub state: {exc}"

    state_fields = [
        StateField(key=key, label=label, value=(state.get(key) if state else None))
        for key, label in STATE_FIELDS
    ]

    programme = memory.last_programme()
    if programme is None:
        return DashboardViewModel(
            state_fields=state_fields,
            state_error=state_error,
            has_programme=False,
        )

    return DashboardViewModel(
        state_fields=state_fields,
        state_error=state_error,
        has_programme=True,
        programme_date=programme.date,
        programme_id=programme.programme_id,
        sent_kinds=list(programme.sent_kinds),
        source_line=programme.source_line,
    )


def _format_value(value: Any) -> str:
    """Render a snapshot value for display (booleans as Yes/No, None as em dash)."""
    if value is None:
        return "\u2014"  # em dash
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def render_html(view: DashboardViewModel) -> str:
    """Render a dashboard view model as a self-contained HTML page (Req 7).

    Produces a small HTML document with three sections: the safety state (the
    nine camelCase fields, Req 7.1), the last programme's sent kinds (Req 7.2),
    and the scam source link when one was recorded (Req 7.3). All dynamic text
    is HTML-escaped.

    Args:
        view: The view model built by :func:`build_view_model`.

    Returns:
        A complete HTML page as a string.
    """
    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        "<title>Kampong Wire Station</title>",
        "</head>",
        "<body>",
        "<h1>Kampong Wire Station</h1>",
    ]

    # Safety state section (Req 7.1).
    parts.append("<section>")
    parts.append("<h2>Safety state</h2>")
    if view.state_error:
        parts.append(f'<p class="error">{html.escape(view.state_error)}</p>')
    parts.append("<table>")
    for item in view.state_fields:
        parts.append(
            "<tr>"
            f"<th>{html.escape(item.label)}</th>"
            f"<td>{html.escape(_format_value(item.value))}</td>"
            "</tr>"
        )
    parts.append("</table>")
    parts.append("</section>")

    # Last programme section (Req 7.2, 7.3).
    parts.append("<section>")
    parts.append("<h2>Last programme</h2>")
    if not view.has_programme:
        parts.append("<p>No programme has been sent yet.</p>")
    else:
        meta_bits: list[str] = []
        if view.programme_date:
            meta_bits.append(f"date {html.escape(view.programme_date)}")
        if view.programme_id:
            meta_bits.append(f"id {html.escape(view.programme_id)}")
        if meta_bits:
            parts.append(f"<p>Programme {' \u00b7 '.join(meta_bits)}</p>")

        if view.sent_kinds:
            parts.append("<p>Sent segments:</p>")
            parts.append("<ul>")
            for kind in view.sent_kinds:
                parts.append(f"<li>{html.escape(kind)}</li>")
            parts.append("</ul>")
        else:
            parts.append("<p>No segments were sent.</p>")

        source_url = _source_url(view.source_line)
        if source_url:
            safe_url = html.escape(source_url)
            parts.append(
                f'<p>Scam source: <a href="{safe_url}">{safe_url}</a></p>'
            )

    parts.append("</section>")
    parts.append("</body>")
    parts.append("</html>")
    return "\n".join(parts)


def render(hub_client: HubClient) -> str:
    """Build and render the dashboard page in one call (Req 7).

    Convenience entry point that calls :func:`build_view_model` then
    :func:`render_html`.

    Args:
        hub_client: The authenticated Hub client used to fetch the state.

    Returns:
        The rendered HTML page.
    """
    return render_html(build_view_model(hub_client))
