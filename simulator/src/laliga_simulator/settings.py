"""Environment-based configuration (12-factor). Secrets come from env / .env, never code."""

from __future__ import annotations

import re
from datetime import date

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_SEASON_PATTERN = re.compile(r"^\d{4}-\d{2}$")
_FRIDAY = 4


class SimulatorSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SIM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Shared with the rest of the platform, so it has no SIM_ prefix.
    database_url: SecretStr = Field(validation_alias="SUPABASE_DB_URL")

    seed: int = 42
    season: str = "2025-26"
    season_start: date = date(2025, 8, 15)

    duplicate_rate: float = Field(0.02, ge=0.0, le=0.5)
    late_match_rate: float = Field(0.1, ge=0.0, le=1.0)
    postponement_rate: float = Field(0.03, ge=0.0, le=0.5)
    stat_corrections_per_week: int = Field(5, ge=0)
    assist_corrections_per_week: int = Field(2, ge=0)
    market_value_updates_per_week: int = Field(10, ge=0)
    # Late stats rows get created_at/updated_at = the moment their match was marked finished
    # (i.e. the previous run). This reproduces the classic watermark trap: rows that become
    # visible AFTER an ingestion run but carry a timestamp OLDER than its watermark.
    backdate_late_rows: bool = True

    @field_validator("season")
    @classmethod
    def _season_format(cls, value: str) -> str:
        if not _SEASON_PATTERN.match(value):
            raise ValueError("season must look like '2025-26'")
        return value

    @field_validator("season_start")
    @classmethod
    def _season_starts_on_friday(cls, value: date) -> date:
        if value.weekday() != _FRIDAY:
            raise ValueError("season_start must be a Friday (matchweeks run Friday..Monday)")
        return value
