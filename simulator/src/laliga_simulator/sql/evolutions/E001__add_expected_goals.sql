-- E001: schema-evolution scenario.
-- The stats provider starts publishing expected goals (xG). Existing rows stay NULL;
-- rows written after this evolution carry a value. Downstream ingestion must handle
-- a column that appears mid-season without breaking or silently dropping it.

alter table laliga.player_match_stats
    add column expected_goals numeric(4,2) check (expected_goals >= 0);

comment on column laliga.player_match_stats.expected_goals is
    'Added by evolution E001. NULL for rows produced before the evolution was applied.';
