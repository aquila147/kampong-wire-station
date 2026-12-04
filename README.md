# Kampong Wire Station

A Kiro Crew App that drives one senior's care **Hub** over HTTP. Each morning it
assembles a short spoken programme (weather, scam warning, news) from three MCP
tools and posts it to the Hub, which voices it and places family messages first.
The App supplies spoken content only; the Hub stays authoritative over safety
decisions and family-first ordering.

Built with Kiro for Kiroween 2026.

## What it does

- **Producer** — runs once each morning (30 minutes before `PROGRAMME_TIME`),
  calls the three MCP tools, assembles one `weather`, one `scam`, and one `news`
  segment, has the Safety Reviewer screen them, and posts the kept segments to
  the Hub.
- **Safety Reviewer** — an in-process step the Producer runs before sending. It
  drops any segment longer than 40 words or containing an alarming word, while
  always keeping the known MCP fallback lines.
- **Watcher** — every 5 minutes it runs the Hub's safety evaluation and records
  the returned action.
- **Dashboard** — one page showing the latest Hub safety state and the last
  programme, including the scam source link when one was captured.

## Repository layout

```
kampong-wire-station/
  agents/        Producer, Safety Reviewer, Watcher
  station/       config, Hub client, segment assembly, memory store
  dashboard/     the single dashboard page
  tests/         the two required unit tests
  requirements.txt
  .env.example
  README.md
```

The three MCP servers (`sg-weather`, `scam-alerts`, `trusted-news`) are
referenced from the sibling repo at `../kampong-wire/mcp/` and are not copied
into this repository.

## Requirements

- Python 3.11+
- Dependencies pinned in `requirements.txt`: `httpx`, `python-dotenv`, `pytest`

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate        # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env          # then fill in HUB_URL and STATION_TOKEN
```

## Configuration

All connection settings and secrets come from the environment (loaded from
`.env` via `python-dotenv`). No secret is committed to the repository.

| Variable         | Required | Description                                  |
| ---------------- | -------- | -------------------------------------------- |
| `HUB_URL`        | yes      | Base URL of the senior-care Hub              |
| `STATION_TOKEN`  | yes      | Bearer token used to authenticate to the Hub |
| `PROGRAMME_TIME` | no       | Programme time in SGT (`HH:MM`); default `08:00` |

See `.env.example` for a template.

## Tests

```bash
pytest
```
