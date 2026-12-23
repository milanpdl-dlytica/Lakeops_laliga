"""Platform settings from LAKEHOUSE_* environment variables.

Holds no secrets. Credentials for sources are resolved per connection name by
``common.connections`` so they are only read when a job actually needs them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PlatformSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LAKEHOUSE_", extra="ignore", frozen=True)

    environment: Literal["local", "dev", "prod"] = "local"
    catalog: str = Field("lakehouse", pattern=r"^[a-z][a-z0-9_]*$")
    table_config_dir: Path = Path("conf/tables")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True
