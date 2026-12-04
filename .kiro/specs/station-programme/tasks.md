# Implementation Plan: Kampong Wire Station

## Overview

Build the Crew App in dependency order: scaffolding and config first, then the HTTP client, the two pure text modules (segments, screening) with their required tests, the memory store, the two scheduled agents that wire everything together, the manifest plus MCP references, and finally the dashboard page. The implementation language is Python 3.11+ (per the design). Only the two required unit tests are in scope; no property-based tests.

## Tasks

- [x] 1. Scaffold the repository
  - Create `requirements.txt` pinning `httpx`, `python-dotenv`, `pytest` (Python 3.11+)
  - Create `.env.example` listing `HUB_URL`, `STATION_TOKEN`, `PROGRAMME_TIME=08:00` with no secret values
  - Create the package directories `station/`, `agents/`, `dashboard/`, `tests/` and a short `README.md`
  - _Requirements: 8.3_

- [x] 2. Implement environment configuration
  - Create `station/config.py` with a frozen `Config` dataclass (`hub_url`, `station_token`, `programme_time`) and `load()`
  - Read `HUB_URL`, `STATION_TOKEN`, `PROGRAMME_TIME` after `python-dotenv` loads `.env`; default `PROGRAMME_TIME` to `"08:00"`
  - Raise a clear `ConfigError` naming any missing `HUB_URL` or `STATION_TOKEN`
  - _Requirements: 8.1, 8.2_

- [x] 3. Implement the Hub HTTP client
  - Create `station/hub_client.py` with `HubClient(config, client=None)` attaching `Authorization: Bearer <STATION_TOKEN>` to every request
  - Implement `get_state()` (GET `/api/station/state`), `post_evaluate()` (POST `/api/station/evaluate`), `post_programme(segments)` (POST `/api/station/programme`)
  - Raise `HubError` carrying status and body on any non-2xx response; accept an injectable `httpx.Client` for tests
  - _Requirements: 1.2, 1.3, 4.1, 7.1_

- [x] 4. Implement segment assembly
  - [x] 4.1 Build `station/segments.py`
    - Write `strip_source_line(raw)` splitting two newline-joined lines into `(first_line, "Source: <url>")`, and `(line, None)` for a single line
    - Write `assemble_segments(weather, scam, news)` returning the three `weather`/`scam`/`news` segments plus the retained scam Source_Line, excluding the Source_Line from spoken text
    - _Requirements: 1.1, 2.1, 2.2, 2.3_
  - [x]* 4.2 Write `tests/test_segments.py`
    - Two newline-joined lines: scam segment text is the warning line only and the `Source: <url>` line is retained for the dashboard
    - Single line: that line becomes the text and no Source_Line is recorded; fake the Hub HTTP calls (injected fake client) and assert body plus `Authorization: Bearer` header shape
    - _Requirements: 9.2_

- [x] 5. Implement the Safety Reviewer
  - [x] 5.1 Build `agents/safety_reviewer.py`
    - Define `ALARMING_WORDS` and the three `FALLBACK_LINES`; implement `review(segments) -> (kept, dropped)`
    - Drop a segment when its text exceeds 40 words or contains an Alarming_Word; check the fallback allowlist first so a Fallback_Line is always kept
    - Return drop records carrying kind and reason for memory logging
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_
  - [x]* 5.2 Write `tests/test_safety_reviewer.py`
    - Drops a segment exceeding 40 words, drops a segment containing an Alarming_Word (`emergency`, `danger`), keeps each of the three Fallback_Lines unchanged
    - _Requirements: 9.1_

- [x] 6. Implement the per-day Crew memory store
  - Create `station/memory.py` with a per-day JSON store
  - Implement `record_programme`, `record_drop`, `record_action`, `last_programme`, and `read_day`
  - Store sent kinds, dropped kind/reason, scam Source_Line, and actions; make prior-date records readable
  - _Requirements: 5.1, 5.2, 5.3_

- [x] 7. Implement the Producer and Watcher agents
  - [x] 7.1 Build `agents/producer.py`
    - Scheduled at `PROGRAMME_TIME` minus 30 minutes: call the three MCP tools (fallback lines pass through), `assemble_segments`, then `review`
    - Post the kept segments via `hub_client.post_programme`; on success record the programme id, sent kinds, drops, and Source_Line in memory; on `HubError` record nothing for the day
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 2.1, 3.1, 5.1, 5.2_
  - [x] 7.2 Build `agents/watcher.py`
    - Every 5 minutes call `hub_client.post_evaluate()` and record the returned action name
    - Record the response as an error when the action is not one of `NOTHING`, `RADIO_OFFLINE`, `START_LADDER`, `ESCALATE`, `RESOLVE`
    - _Requirements: 4.1, 4.2, 4.3_

- [x] 8. Configure the manifest and MCP references
  - Create `station.manifest.json` naming the Producer and Watcher as scheduled agents, listing the Safety Reviewer as the Producer's in-process reviewer, and setting the shared-crew flag for family read access
  - Create `.kiro/settings/mcp.json` referencing `sg-weather`, `scam-alerts`, and `trusted-news` by command/args pointing at `../kampong-wire/mcp/`
  - _Requirements: 6.1_

- [x] 9. Implement the dashboard page
  - Create `dashboard/page.py` calling `hub_client.get_state()` and displaying the nine camelCase state fields
  - Display the last programme's sent segment kinds and text from memory, and the scam source link when a Source_Line was recorded
  - _Requirements: 7.1, 7.2, 7.3_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP; they are the two required unit tests.
- Each task references the specific requirement clauses it satisfies for traceability.
- Property-based testing does not apply here (HTTP I/O plus a few concrete screening thresholds); only the two mandated unit tests are included, placed under their feature tasks.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2"] },
    { "id": 2, "tasks": ["3", "4.1", "5.1", "6"] },
    { "id": 3, "tasks": ["4.2", "5.2", "7.1", "7.2", "8", "9"] }
  ]
}
```
