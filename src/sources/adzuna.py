import logging
import requests
from datetime import datetime, timezone

from src.sources.base import BaseJobSource, JobListing
from src.utils import strip_html, RateLimiter

logger = logging.getLogger(__name__)


class AdzunaSource(BaseJobSource):
    name = "adzuna"
    BASE_URL = "https://api.adzuna.com/v1/api/jobs"

    def __init__(self, config):
        super().__init__(config)
        self.app_id = config.adzuna_app_id
        self.api_key = config.adzuna_api_key
        self.country = getattr(config.sources.adzuna, "country", "ca")
        self.rate_limiter = RateLimiter(max_calls=5, period=60)

    def is_available(self) -> bool:
        return bool(self.app_id and self.api_key)

    def fetch(self, query: str, location: str = "", page: int = 1) -> list[JobListing]:
        self.rate_limiter.wait()
        url = f"{self.BASE_URL}/{self.country}/search/{page}"
        params = {
            "app_id": self.app_id,
            "app_key": self.api_key,
            "what": query,
            "results_per_page": getattr(self.config.sources.adzuna, "results_per_page", 10),
            "content-type": "application/json",
            "max_days_old": 7,
        }
        if location:
            params["where"] = location

        try:
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            logger.error(f"Adzuna API error: {e}")
            return []

        jobs = []
        for item in data.get("results", []):
            sal_min = item.get("salary_min")
            sal_max = item.get("salary_max")
            desc = strip_html(item.get("description", ""))
            title = item.get("title", "")
            loc_name = item.get("location", {}).get("display_name", "")
            is_remote = "remote" in title.lower() or "remote" in desc[:200].lower()

            job = JobListing(
                external_id=f"adzuna_{item.get('id', '')}",
                title=strip_html(title),
                company=item.get("company", {}).get("display_name"),
                location=loc_name,
                url=item.get("redirect_url"),
                description=desc,
                salary_min=sal_min,
                salary_max=sal_max,
                salary_currency="CAD",
                job_type=item.get("contract_type"),
                is_remote=is_remote,
                source="adzuna",
                posted_at=item.get("created"),
            )
            if job.title:
                jobs.append(job)

        logger.info(f"Adzuna returned {len(jobs)} job(s) for '{query}'")
        return jobs
