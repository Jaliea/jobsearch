import os
from pathlib import Path
from types import SimpleNamespace

import yaml
from dotenv import load_dotenv


def _dict_to_namespace(d):
    if isinstance(d, dict):
        return SimpleNamespace(**{k: _dict_to_namespace(v) for k, v in d.items()})
    if isinstance(d, list):
        return [_dict_to_namespace(i) for i in d]
    return d


class Config:
    def __init__(self, config_path: str | None = None, env_path: str | None = None):
        load_dotenv(env_path or ".env")

        config_file = config_path or os.getenv("CONFIG_PATH", "config.yaml")
        with open(config_file, "r") as f:
            raw = yaml.safe_load(f)

        ns = _dict_to_namespace(raw)
        self.search = ns.search
        self.sources = ns.sources
        self.matching = ns.matching
        self.notifications = ns.notifications
        self.schedule = ns.schedule
        self.blacklist = getattr(ns, "blacklist", None)

        self.jsearch_api_key = os.getenv("JSEARCH_API_KEY", "")
        self.adzuna_app_id = os.getenv("ADZUNA_APP_ID", "")
        self.adzuna_api_key = os.getenv("ADZUNA_API_KEY", "")
        self.openai_api_key = os.getenv("OPENAI_API_KEY", "")
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        self.discord_webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "")
        self.discord_bot_token = os.getenv("DISCORD_BOT_TOKEN", "")
        self.discord_channel_id = os.getenv("DISCORD_CHANNEL_ID", "")
        self.database_path = os.getenv("DATABASE_PATH", "data/jobsearch.db")

    def has_jsearch(self) -> bool:
        return bool(self.jsearch_api_key) and self.sources.jsearch.enabled

    def has_adzuna(self) -> bool:
        return bool(self.adzuna_app_id and self.adzuna_api_key) and self.sources.adzuna.enabled

    def has_jobspy(self) -> bool:
        jobspy_cfg = getattr(self.sources, "jobspy", None)
        if not jobspy_cfg:
            return False
        return any(
            getattr(jobspy_cfg, site, False)
            for site in ["linkedin", "indeed", "glassdoor", "zip_recruiter"]
        )

    def has_openai(self) -> bool:
        return bool(self.gemini_api_key) and self.matching.use_ai_matching

    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key) and self.matching.use_ai_matching

    def has_discord(self) -> bool:
        return bool(self.discord_webhook_url)

    def has_discord_bot(self) -> bool:
        return bool(self.discord_bot_token and self.discord_channel_id)
