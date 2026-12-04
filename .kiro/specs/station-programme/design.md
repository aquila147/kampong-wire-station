# Design Document

## Overview

Kampong Wire Station is a lightweight Kiro Crew App that drives one senior's care Hub over HTTP. Each morning the Producer assembles a three-segment spoken programme (weather, scam, news) from the three sibling MCP tools, has the Safety Reviewer screen each segment, and posts the kept segments to the Hub. A Watcher runs the Hub's safety evaluation every five minutes. A dashboard page shows the latest safety state and the last programme. The App supplies spoken content only; the Hub stays authoritative over safety decisions and family-first ordering.

The design is deliberately small: a thin HTTP client, a segment-assembly module, a screening function, a per-day memory store, env-based config, three agents, and one dashboard page.

### Stack

- **Python 3.11+** — single runtime for agents, modules, and tests.
- **httpx** — the Hub HTTP client (sync; small, modern, easy to fake in tests).
- **python-dotenv** — load `.env` into the environment for local runs.
- **pytest** — the two required unit tests.

The three MCP servers are **referenced** from the sibling repo at `../kampong-wire/mcp/`; they are not copied here. `sg-weather.get_today_weather`, `scam-alerts.get_weekly_scam_alert`, and `trusted-news.get_headline` each return a calm, non-empty string and never raise, so the Producer treats their output as plain text.

## Architecture

```mermaid
flowchart LR
    subgraph App[Kampong Wire Station Crew App]
        P[Producer agent]
        R[Safety Reviewer step]
        W[Watcher agent]
        D[Dashboard page]
        M[(Crew memory)]
        HC[hub_client]
    end
    subgraph MCP[../kampong-wire/mcp]
        WX[sg-weather]
        SC[scam-alerts]
        NW[trusted-news]
    end
    Hub[(Hub HTTP API<br/>HUB_URL)]

    P -->|get_today_weather| WX
    P -->|get_weekly_scam_alert| SC
    P -->|get_headline| NW
    P --> R
    R --> P
    P -->|post_programme| HC
    W -->|post_evaluate| HC
    D -->|get_state| HC
    HC --> Hub
    P --> M
    R --> M
    W --> M
    D --> M
```

The Producer calls the three MCP tools, builds three segments, runs the Safety Reviewer **in process** (it must finish before the send), posts the kept segments, and records the outcome in Crew memory. The Watcher independently ticks the Hub evaluation and records the action. The dashboard reads the Hub state plus the last programme from memory.

## Repository Layout

```
kampong-wire-station/
  station.manifest.json          App manifest: names the three agents, their
                                 schedules, and the shared-crew flag
  .kiro/settings/mcp.json        references the three sibling MCP servers by
                                 command/args pointing at ../kampong-wire/mcp/
  agents/
    producer.py                  scheduled: assemble -> review -> post -> record
    safety_reviewer.py           in-process screening invoked by the Producer
    watcher.py                   scheduled: post_evaluate -> record action
  station/
    config.py                    env loading (HUB_URL, STATION_TOKEN, PROGRAMME_TIME)
    hub_client.py                HTTP wrapper over HUB_URL + bearer
    segments.py                  segment assembly + Source-line stripping
    memory.py                    Crew memory read/write (per-day JSON store)
  dashboard/
    page.py                      one page: Hub state + last programme + scam source
  tests/
    test_safety_reviewer.py      required: 40-word / alarming-word / fallback rules
    test_segments.py             required: Source-line stripping, Hub calls faked
  .env.example                   HUB_URL, STATION_TOKEN, PROGRAMME_TIME (no secrets)
  requirements.txt               httpx, python-dotenv, pytest
  README.md
```

`.kiro/settings/mcp.json` points each server at the sibling path, e.g.

```json
{
  "mcpServers": {
    "sg-weather":   { "command": "python", "args": ["../kampong-wire/mcp/sg-weather/server.py"] },
    "scam-alerts":  { "command": "python", "args": ["../kampong-wire/mcp/scam-alerts/server.py"] },
    "trusted-news": { "command": "python", "args": ["../kampong-wire/mcp/trusted-news/server.py"] }
  }
}
```

## Components and Interfaces

### `station/config.py`

```python
@dataclass(frozen=True)
class Config:
    hub_url: str
    station_token: str
    programme_time: str   # "HH:MM" SGT, default "08:00"

def load() -> Config: ...
```

`load()` reads `HUB_URL`, `STATION_TOKEN`, `PROGRAMME_TIME` from the environment (after `python-dotenv` loads `.env`). `PROGRAMME_TIME` defaults to `"08:00"` when unset (Req 8.2). Missing `HUB_URL` or `STATION_TOKEN` raises a clear `ConfigError`.

### `station/hub_client.py`

A thin wrapper that attaches `Authorization: Bearer <STATION_TOKEN>` to every request.

```python
class HubClient:
    def __init__(self, config: Config, client: httpx.Client | None = None): ...
    def get_state(self) -> dict: ...                       # GET  /api/station/state
    def post_evaluate(self) -> dict: ...                   # POST /api/station/evaluate -> {"action": ...}
    def post_programme(self, segments: list[dict]) -> dict: ...  # POST /api/station/programme
```

The optional `client` parameter lets tests inject a fake `httpx.Client`. Each method raises `HubError` on a non-2xx response (see Error Handling).

### `station/segments.py`

```python
def strip_source_line(raw: str) -> tuple[str, str | None]:
    """Split scam-alerts output into (spoken_text, source_line).
    Two newline-joined lines -> (first line, "Source: <url>").
    One line -> (line, None)."""

def assemble_segments(weather: str, scam: str, news: str) -> tuple[list[Segment], str | None]:
    """Build the three segments. Returns the segments plus the retained scam
    Source_Line (or None) for dashboard display. The scam segment carries only
    the first line; the Source_Line is excluded from spoken text (Req 2)."""
```

### `agents/safety_reviewer.py`

```python
ALARMING_WORDS = frozenset({"emergency", "danger"})  # case-insensitive
FALLBACK_LINES = frozenset({
    "The weather report is not ready today.",
    "There is no scam warning to share today.",
    "There is no news to share today.",
})

def review(segments: list[Segment]) -> tuple[list[Segment], list[DropRecord]]:
    """Screen each segment (Req 3). A segment is DROPPED when its text has
    more than 40 words OR contains an Alarming_Word. A segment whose text
    equals a Fallback_Line is always KEPT regardless of those checks.
    Returns (kept, dropped_with_reasons)."""
```

Word count splits on whitespace. Alarming-word matching is case-insensitive on word boundaries. The fallback allowlist is checked **first** so a fallback line is never dropped (Req 3.4).

### `agents/producer.py`

Flow (Req 1, 2, 5):

1. Call the three MCP tools -> three raw strings (a tool's own fallback line passes through unchanged, Req 1.5).
2. `assemble_segments(...)` -> three segments + retained scam Source_Line.
3. `review(segments)` -> (kept, dropped).
4. `hub_client.post_programme([{kind, text} for kept])`.
5. On success body `{"id","audioUrl","metadata"}`, record the programme id, the sent kinds, the dropped kinds/reasons, and the scam Source_Line in memory.

### `agents/watcher.py`

Flow (Req 4):

1. `hub_client.post_evaluate()` -> `{"action": <name>}`.
2. Record the action name in memory. If the name is not one of `NOTHING`, `RADIO_OFFLINE`, `START_LADDER`, `ESCALATE`, `RESOLVE`, record it as an error instead (Req 4.3).

### `station/memory.py`

A simple per-day JSON store (one file keyed by date; no replay dependence between days).

```python
def record_programme(date, programme_id, sent_kinds, source_line): ...
def record_drop(date, kind, reason): ...
def record_action(date, action, *, is_error: bool = False): ...
def last_programme() -> ProgrammeRecord | None: ...  # for the dashboard
def read_day(date) -> DayRecord: ...                 # sent + dropped for a date
```

### `dashboard/page.py`

Reads `hub_client.get_state()` and displays the nine camelCase fields (Req 7.1), plus the last programme's sent kinds and text from memory (Req 7.2) and the scam Source_Line when one was recorded (Req 7.3).

## Data Models

**Segment (wire shape, sent to the Hub):**

```json
{ "kind": "weather | scam | news", "text": "<spoken line>" }
```

The programme body is `{"segments": [ {kind, text}, ... ]}`.

**Programme success response (from the Hub):**

```json
{ "id": "2026-01-18", "audioUrl": "https://.../2026-01-18.m4a",
  "metadata": { "duration": 95, "language": "cantonese" } }
```

**State response (from the Hub, camelCase):**

```json
{ "paused": false, "todayCheckedIn": true, "ladderDoneToday": false,
  "offlineNotified": false, "ladderLevel": 0, "ladderAcknowledged": false,
  "ladderResolved": false, "lastCheckin": "08:12:04+08:00",
  "lastHeartbeat": "08:30:00+08:00" }
```

**Memory day record:**

```json
{
  "date": "2026-01-18",
  "programme_id": "2026-01-18",
  "sent_kinds": ["weather", "scam", "news"],
  "source_line": "Source: https://www.police.gov.sg/...",
  "dropped": [ { "kind": "news", "reason": "exceeds 40 words" } ],
  "actions": [ { "action": "NOTHING", "error": false } ]
}
```

## Agent Schedules

- **Producer** — runs once daily at `PROGRAMME_TIME` minus 30 minutes (SGT) (Req 1.1).
- **Watcher** — runs every 5 minutes (Req 4.1).
- **Safety Reviewer** — **not** a separately scheduled agent. It is an in-process step the Producer calls after assembly and before the send, because Req 3.1 requires it to finish before the programme is sent. Keeping it in process removes any cross-agent timing or hand-off risk.

The App manifest names the Producer and Watcher as the two scheduled agents, lists the Safety Reviewer as the Producer's in-process reviewer, and sets the shared-crew flag that grants family read access (Req 6).

## Error Handling

- **MCP fallback lines pass through.** The tools never raise and always return a non-empty string; a fallback line is ordinary text to the Producer and is preserved by the Safety Reviewer's allowlist (Req 1.5, 3.4).
- **Hub non-2xx.** Each `HubClient` method raises `HubError` carrying the status and body on any non-2xx response. The Producer logs the failure and records no programme for the day; the Watcher logs the failure and records no action. No partial programme is posted.
- **Unexpected action name.** A `post_evaluate` action outside the known set is recorded as an error in memory rather than treated as a valid action (Req 4.3).
- **Missing env vars.** `config.load()` raises `ConfigError` naming the missing variable; agents fail fast at startup rather than sending unauthenticated requests. `PROGRAMME_TIME` is the only optional variable (defaults to `08:00`).

## Testing Strategy

This feature is HTTP orchestration plus small text-screening rules, not a pure transformation over a large input space. Property-based testing does not apply: the Hub calls are side-effecting I/O (verified with a faked client, not 100 random iterations), and the screening rules are a handful of concrete thresholds best pinned by example. The Correctness Properties section is therefore omitted intentionally. Only the two tests Requirement 9 mandates are in scope.

**Required unit tests:**

1. `tests/test_safety_reviewer.py` (Req 9.1) — verifies `review(...)`:
   - drops a segment whose text exceeds 40 words,
   - drops a segment containing an Alarming_Word (`"emergency"`, `"danger"`),
   - keeps each of the three Fallback_Lines unchanged (allowlist beats both drop rules).

2. `tests/test_segments.py` (Req 9.2) — verifies the scam path with the Hub HTTP calls faked (injected fake `httpx.Client` / fake `HubClient`):
   - two newline-joined lines -> scam segment text is the warning line only and the `Source: <url>` line is retained for the dashboard,
   - a single line -> that line becomes the text and no Source_Line is recorded.

Both run under `pytest` with no network access; the fake client asserts the body and `Authorization: Bearer` header shape without reaching a real Hub.

## Requirements Traceability

| Requirement | Component(s) |
|---|---|
| 1 Produce daily programme | `agents/producer.py`, `station/hub_client.py`, `.kiro/settings/mcp.json` |
| 2 Strip scam source line | `station/segments.py` (`strip_source_line`, `assemble_segments`) |
| 3 Screen each segment | `agents/safety_reviewer.py` (`review`) |
| 4 Run evaluation on schedule | `agents/watcher.py`, `station/hub_client.py` (`post_evaluate`) |
| 5 Remember the day's segments | `station/memory.py` |
| 6 Share activity with family | `station.manifest.json` (shared-crew flag) |
| 7 Dashboard state + programme | `dashboard/page.py`, `station/hub_client.py` (`get_state`), `station/memory.py` |
| 8 Env configuration | `station/config.py`, `.env.example` |
| 9 Required tests | `tests/test_safety_reviewer.py`, `tests/test_segments.py` |
