# Source data model: Supabase schema `laliga`

```mermaid
erDiagram
    teams ||--o{ players : "squad"
    teams ||--o{ matches : "home / away"
    matches ||--o{ match_events : "has"
    matches ||--o{ player_match_stats : "has"
    players ||--o{ player_match_stats : "plays"
    players ||--o{ match_events : "involved"
    players ||--o{ player_eod : "snapshot"

    teams { int team_id PK }
    players { bigint player_id PK  int team_id FK }
    matches { bigint match_id PK  smallint matchweek  text status }
    match_events { bigint event_id PK  bigint match_id FK  text event_type }
    player_match_stats { bigint stat_id PK  bigint match_id FK  bigint player_id FK }
    player_eod { bigint eod_id PK  date snapshot_date  bigint player_id FK }
```

| Table | Grain | Natural key | Unique? | Rows / week | Changes over time |
|---|---|---|---|---|---|
| `teams` | club | `team_id` | yes | – | static |
| `players` | player | `player_id` | yes | – | ~10 market-value updates per week |
| `matches` | fixture | `(season, home, away)` | yes | 10 updated | `scheduled` → `finished` / `postponed` → `finished` |
| `match_events` | goal / card / substitution | `event_id` | yes | ~150 | assist reassignments |
| `player_match_stats` | player × match | `(match_id, player_id)` | **no** | ~300 | duplicates, late arrivals, corrections, `expected_goals` added by E001 |
| `player_eod` | player × day | `(snapshot_date, player_id)` | **no** | 3,500 | duplicates |

Every table has `created_at`, `updated_at` (trigger-maintained) and an index on `updated_at`.

## Scenarios per simulated week

| Scenario | How it appears in the data | What the lakehouse must do |
|---|---|---|
| New matches | 10 `matches` rows updated to `finished`, new events and stats | incremental load |
| Historical corrections | `player_match_stats` rows from earlier weeks get a new `rating` / `chances_created`; assists move between players (event + both stats rows) | MERGE / upsert, latest version wins |
| Duplicates | ~2% of stats and EOD rows resent with a new surrogate key | dedup in Silver |
| Late-arriving stats | ~10% of matches get stats only in the next run, **backdated** to the previous run | lookback window on watermark |
| Late-arriving matches | ~3% of games postponed and played two weeks later | event-time vs processing-time |
| Daily snapshots | 500 players × 7 days season-to-date totals | append / snapshot partitioning |
| Schema evolution | `laliga-sim apply-evolution` adds `player_match_stats.expected_goals` (NULL for old rows) | schema evolution in Bronze/Silver |
| Slowly changing dimension | `players.market_value_eur` changes | SCD handling (Silver/Gold) |

## Guaranteed invariants (tested)
- After deduplication (latest `updated_at` per natural key), player goals per team equal the
  final score of every match.
- After assist corrections, player assists equal assisted-goal events.
- One logical EOD row per player per day.

These make good **data-quality rules** for Silver later.
