# Requirements Document

## Introduction

Kampong Wire Station is a Kiro Crew App that drives one senior's care Hub over HTTP. Each morning it assembles a short spoken programme (weather, scam warning, news) from three MCP tools and posts it to the Hub, which voices it and places family messages first. A Safety Reviewer screens every segment so nothing alarming reaches the senior, a Watcher runs the Hub's safety evaluation on a schedule and records the result, and a dashboard shows the latest safety state and programme. The App supplies spoken content only; the Hub stays authoritative over safety and family-first ordering.

The App comprises an App manifest, three scheduled agents (Producer, Safety Reviewer, Watcher), Crew memory, a Shared Kiro Crew, and one dashboard page. The three MCP servers are referenced from the sibling repo at `../kampong-wire/mcp/` (registered in `../kampong-wire/.kiro/settings/mcp.json`); they are not duplicated into this repo.

## Glossary

- **App**: The Kampong Wire Station Kiro Crew App described by this spec.
- **Hub**: The sibling senior-care service at `HUB_URL` that voices programmes and owns all safety decisions.
- **Producer**: The scheduled agent that assembles and posts the daily programme.
- **Safety_Reviewer**: The agent that screens each segment before the Producer sends.
- **Watcher**: The scheduled agent that runs the Hub safety evaluation and records the result.
- **Segment**: One spoken item supplied to the Hub, of kind `weather`, `scam`, or `news`, carrying `text`.
- **Crew_Memory**: The App's per-day record of which segment kinds were sent and which were dropped.
- **Dashboard**: The single App page showing the latest safety state and programme.
- **MCP_Tool**: One of `sg-weather.get_today_weather`, `scam-alerts.get_weekly_scam_alert`, `trusted-news.get_headline`.
- **Fallback_Line**: One of the three known MCP fallback strings: "The weather report is not ready today.", "There is no scam warning to share today.", "There is no news to share today.".
- **Source_Line**: An optional second line from `scam-alerts` of the form `Source: <url>`.
- **PROGRAMME_TIME**: The SGT programme time from the environment variable `PROGRAMME_TIME`, default `08:00`.
- **Alarming_Word**: A word unsuitable for a senior programme, including "emergency" and "danger".

## Requirements

### Requirement 1: Produce the daily programme

**User Story:** As a senior's family, I want the App to assemble and send a short morning programme, so that the senior hears weather, a scam warning, and news each day.

#### Acceptance Criteria

1. WHEN the time reaches 30 minutes before PROGRAMME_TIME in SGT, THE Producer SHALL call `sg-weather.get_today_weather`, `scam-alerts.get_weekly_scam_alert`, and `trusted-news.get_headline` and assemble one Segment of kind `weather`, one of kind `scam`, and one of kind `news`.
2. WHEN the Producer has assembled the reviewed Segments, THE Producer SHALL send a `POST` to `HUB_URL` path `/api/station/programme` with body `{"segments":[{"kind","text"}, ...]}` containing only Segments of kind `weather`, `scam`, or `news`.
3. THE Producer SHALL send each request to `/api/station/programme` with header `Authorization: Bearer <STATION_TOKEN>` read from the environment.
4. IF the response to `POST /api/station/programme` is a success body `{"id","audioUrl","metadata":{"duration","language"}}`, THEN THE Producer SHALL record the programme `id` and the kinds of the sent Segments in Crew_Memory.
5. IF a call to an MCP_Tool returns the Fallback_Line for that tool, THEN THE Producer SHALL use the Fallback_Line as that Segment's text.

### Requirement 2: Strip the scam source line from spoken text

**User Story:** As a senior, I want the scam segment to speak only the warning, so that the spoken programme stays short and the source link appears only on the dashboard.

#### Acceptance Criteria

1. WHEN `scam-alerts.get_weekly_scam_alert` returns two newline-joined lines, THE Producer SHALL set the `scam` Segment text to the first line only and exclude the Source_Line from the Segment text.
2. WHEN `scam-alerts.get_weekly_scam_alert` returns two newline-joined lines, THE Producer SHALL retain the Source_Line for Dashboard display.
3. WHEN `scam-alerts.get_weekly_scam_alert` returns a single line, THE Producer SHALL set the `scam` Segment text to that line and record no Source_Line.

### Requirement 3: Screen each segment for safety

**User Story:** As a senior's family, I want every segment screened before it is sent, so that the senior never hears alarming content.

#### Acceptance Criteria

1. WHEN the Safety_Reviewer reviews a Segment, THE Safety_Reviewer SHALL run before the Producer sends the programme.
2. IF a Segment text contains more than 40 words, THEN THE Safety_Reviewer SHALL drop that Segment and record the reason in Crew_Memory.
3. IF a Segment text contains an Alarming_Word, THEN THE Safety_Reviewer SHALL drop that Segment and record the reason in Crew_Memory.
4. WHERE a Segment text equals a Fallback_Line, THE Safety_Reviewer SHALL keep that Segment regardless of the checks in 3.2 and 3.3.
5. WHEN the Safety_Reviewer has reviewed every Segment, THE Safety_Reviewer SHALL pass only the kept Segments to the Producer.

### Requirement 4: Run the safety evaluation on a schedule

**User Story:** As a senior's family, I want the Hub safety evaluation run regularly, so that an escalation starts promptly when the senior does not check in.

#### Acceptance Criteria

1. WHEN five minutes elapse since the previous evaluation, THE Watcher SHALL send a `POST` to `HUB_URL` path `/api/station/evaluate` with header `Authorization: Bearer <STATION_TOKEN>`.
2. WHEN the response to `POST /api/station/evaluate` is `{"action": <name>}`, THE Watcher SHALL record the returned action name in Crew_Memory.
3. IF the recorded action name is not one of `NOTHING`, `RADIO_OFFLINE`, `START_LADDER`, `ESCALATE`, or `RESOLVE`, THEN THE Watcher SHALL record the response as an error in Crew_Memory.

### Requirement 5: Remember the day's segments in Crew memory

**User Story:** As the Producer, I want a per-day record of what was sent and dropped, so that patterns are visible over time.

#### Acceptance Criteria

1. WHEN the Producer sends a programme, THE Crew_Memory SHALL store the date and the kinds of the sent Segments for that date.
2. WHEN the Safety_Reviewer drops a Segment, THE Crew_Memory SHALL store the date, the dropped Segment kind, and the drop reason.
3. THE Crew_Memory SHALL make the stored sent and dropped records for prior dates readable by the Producer.

### Requirement 6: Share station activity with family

**User Story:** As a family member, I want to see the station's activity, so that I know the programme and safety checks are running.

#### Acceptance Criteria

1. THE App SHALL configure a Shared Kiro Crew that grants family members read access to the station's activity.

### Requirement 7: Show the latest state and programme on the dashboard

**User Story:** As a family member, I want one page showing the current safety state and the last programme, so that I can check the senior's status at a glance.

#### Acceptance Criteria

1. WHEN the Dashboard loads, THE Dashboard SHALL send a `GET` to `HUB_URL` path `/api/station/state` with header `Authorization: Bearer <STATION_TOKEN>` and display `paused`, `todayCheckedIn`, `ladderDoneToday`, `offlineNotified`, `ladderLevel`, `ladderAcknowledged`, `ladderResolved`, `lastCheckin`, and `lastHeartbeat`.
2. THE Dashboard SHALL display the kinds and text of the last programme's sent Segments.
3. WHERE the last programme recorded a Source_Line, THE Dashboard SHALL display the scam source link.

### Requirement 8: Configure the Hub connection from the environment

**User Story:** As an operator, I want all connection settings and secrets from the environment, so that no secret is committed to the repository.

#### Acceptance Criteria

1. THE App SHALL read `HUB_URL`, `STATION_TOKEN`, and `PROGRAMME_TIME` from environment variables.
2. WHERE `PROGRAMME_TIME` is unset, THE App SHALL use `08:00` SGT as the programme time.
3. THE App SHALL provide a `.env.example` file listing `HUB_URL`, `STATION_TOKEN`, and `PROGRAMME_TIME` with no secret values.

### Requirement 9: Required tests

**User Story:** As a maintainer, I want focused tests for the risky logic, so that the safety screening and source-line stripping stay correct.

#### Acceptance Criteria

1. THE App SHALL provide a unit test that verifies the Safety_Reviewer drops Segments exceeding 40 words, drops Segments containing an Alarming_Word, and keeps each Fallback_Line.
2. THE App SHALL provide a unit test that verifies the Producer sets the `scam` Segment text to the warning line only and retains the Source_Line for Dashboard display, with the Hub HTTP calls faked.
