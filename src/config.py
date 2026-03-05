import os
import logging
from pathlib import Path

import yaml
from dotenv import load_dotenv

logger = logging.getLogger(__name__)


class _SearchConfig:
    def __init__(self, data: dict):
        self.titles: list[str] = data.get("titles", [])
        self.locations: list[str] = data.get("locations", [])
        self.include_remote: bool = data.get("include_remote", False)


class _ScheduleConfig:
    def __init__(self, data: dict):
        self.interval_minutes: int = data.get("interval_minutes", 60)
        active = data.get("active_hours", {})
        self.active_hours_start: int = active.get("start", 8)
        self.active_hours_end: int = active.get("end", 22)


class Config:
    """Application configuration loaded from .env and config.yaml."""

    def __init__(self, yaml_path: str = "config.yaml", env_path: str = ".env"):
        load_dotenv(env_path)

        self._yaml_path = Path(yaml_path)
        self._data: dict = {}
        if self._yaml_path.exists():
            with open(self._yaml_path) as f:
                self._data = yaml.safe_load(f) or {}
        else:
            logger.warning("Config file %s not found, using defaults", yaml_path)

        self.search = _SearchConfig(self._data.get("search", {}))
        self.schedule = _ScheduleConfig(self._data.get("schedule", {}))

        self.jsearch_api_key: str | None = os.getenv("JSEARCH_API_KEY")
        self.adzuna_app_id: str | None = os.getenv("ADZUNA_APP_ID")
        self.adzuna_api_key: str | None = os.getenv("ADZUNA_API_KEY")
        self.discord_webhook_url: str | None = os.getenv("DISCORD_WEBHOOK_URL")
        self.database_path: str = os.getenv("DATABASE_PATH", "jobs.db")
