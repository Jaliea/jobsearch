import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class BusinessHoursConfig:
    start: int = 8
    end: int = 18
    timezone: str = "America/Vancouver"
    interval_minutes: int = 60


@dataclass
class OffHoursConfig:
    interval_minutes: int = 240


@dataclass
class ScheduleConfig:
    business_hours: BusinessHoursConfig = field(default_factory=BusinessHoursConfig)
    off_hours: OffHoursConfig = field(default_factory=OffHoursConfig)


@dataclass
class SearchConfig:
    titles: list[str] = field(default_factory=lambda: [
        "program coordinator",
        "project coordinator",
        "program management associate",
        "people operations",
        "people operations coordinator",
        "program associate",
    ])
    locations: list[str] = field(default_factory=lambda: [
        "Vancouver, BC",
        "Burnaby, BC",
        "Richmond, BC",
        "Coquitlam, BC",
        "North Vancouver, BC",
    ])
    include_remote: bool = True
    remote_country: str = "Canada"
    radius_km: int = 25


@dataclass
class MatchingConfig:
    min_score: int = 50
    use_ai_matching: bool = False


@dataclass
class NotificationsConfig:
    max_per_cycle: int = 10
    daily_digest: bool = True
    digest_time: str = "09:00"


@dataclass
class Config:
    search: SearchConfig = field(default_factory=SearchConfig)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)
    matching: MatchingConfig = field(default_factory=MatchingConfig)
    notifications: NotificationsConfig = field(default_factory=NotificationsConfig)

    jsearch_api_key: str = ""
    adzuna_app_id: str = ""
    adzuna_api_key: str = ""
    discord_webhook_url: str = ""
    openai_api_key: str = ""

    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")
    resumes_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "resumes")
    db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "jobs.db")


def _build_search(raw: dict) -> SearchConfig:
    defaults = SearchConfig()
    return SearchConfig(
        titles=raw.get("titles", defaults.titles),
        locations=raw.get("locations", defaults.locations),
        include_remote=raw.get("include_remote", True),
        remote_country=raw.get("remote_country", "Canada"),
        radius_km=raw.get("radius_km", 25),
    )


def _build_schedule(raw: dict) -> ScheduleConfig:
    bh = raw.get("business_hours", {})
    oh = raw.get("off_hours", {})
    return ScheduleConfig(
        business_hours=BusinessHoursConfig(
            start=bh.get("start", 8),
            end=bh.get("end", 18),
            timezone=bh.get("timezone", "America/Vancouver"),
            interval_minutes=bh.get("interval_minutes", 60),
        ),
        off_hours=OffHoursConfig(
            interval_minutes=oh.get("interval_minutes", 240),
        ),
    )


def _build_matching(raw: dict) -> MatchingConfig:
    return MatchingConfig(
        min_score=raw.get("min_score", 50),
        use_ai_matching=raw.get("use_ai_matching", False),
    )


def _build_notifications(raw: dict) -> NotificationsConfig:
    return NotificationsConfig(
        max_per_cycle=raw.get("max_per_cycle", 10),
        daily_digest=raw.get("daily_digest", True),
        digest_time=raw.get("digest_time", "09:00"),
    )


def load_config(
    env_path: str | Path | None = None,
    yaml_path: str | Path | None = None,
    require_keys: bool = False,
) -> Config:
    if env_path is None:
        env_path = PROJECT_ROOT / ".env"
    load_dotenv(env_path)

    if yaml_path is None:
        yaml_path = PROJECT_ROOT / "config.yaml"
    yaml_path = Path(yaml_path)

    raw: dict = {}
    if yaml_path.exists():
        with open(yaml_path, "r") as f:
            raw = yaml.safe_load(f) or {}

    jsearch_api_key = os.getenv("JSEARCH_API_KEY", "")
    adzuna_app_id = os.getenv("ADZUNA_APP_ID", "")
    adzuna_api_key = os.getenv("ADZUNA_API_KEY", "")
    discord_webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "")
    openai_api_key = os.getenv("OPENAI_API_KEY", "")

    if require_keys:
        missing = []
        if not jsearch_api_key:
            missing.append("JSEARCH_API_KEY")
        if not adzuna_app_id:
            missing.append("ADZUNA_APP_ID")
        if not adzuna_api_key:
            missing.append("ADZUNA_API_KEY")
        if not discord_webhook_url:
            missing.append("DISCORD_WEBHOOK_URL")
        if missing:
            raise EnvironmentError(
                f"Missing required environment variables: {', '.join(missing)}. "
                "Copy .env.example to .env and fill in the values."
            )

    cfg = Config(
        search=_build_search(raw.get("search", {})),
        schedule=_build_schedule(raw.get("schedule", {})),
        matching=_build_matching(raw.get("matching", {})),
        notifications=_build_notifications(raw.get("notifications", {})),
        jsearch_api_key=jsearch_api_key,
        adzuna_app_id=adzuna_app_id,
        adzuna_api_key=adzuna_api_key,
        discord_webhook_url=discord_webhook_url,
        openai_api_key=openai_api_key,
    )

    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    cfg.resumes_dir.mkdir(parents=True, exist_ok=True)

    return cfg
