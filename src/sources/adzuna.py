import logging
from datetime import datetime, timezone

import requests

from .base import BaseJobSource, JobListing
from ..utils import RateLimiter, strip_html

logger = logging.getLogger(__name__)


class AdzunaSource(BaseJobSource):
    """Adzuna API integration."""

    name = "adzuna"

    def __init__(self, app_id: str, api_key: str, country: str = "ca", radius_km: int = 25):
        self.app_id = app_id
        self.api_key = api_key
        self.country = country
        self.radius_km = radius_km
        self.base_url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
        self._limiter = RateLimiter(calls_per_minute=10)

    def search(self, query: str, location: str | None = None, remote_only: bool = False) -> list[JobListing]:
        """Search Adzuna API for job listings."""
        self._limiter.wait()

        params = {
            "app_id": self.app_id,
            "app_key": self.api_key,
            "results_per_page": 50,
            "sort_by": "date",
            "max_days_old": 1,
        }

        if remote_only:
            params["what"] = f"{query} remote"
            params["where"] = "Canada"
        else:
            params["what"] = query
            if location:
                params["where"] = location
                params["distance"] = self.radius_km

        try:
            logger.info("Adzuna query: what=%s, where=%s", params.get("what"), params.get("where"))
            response = requests.get(
                self.base_url,
                params=params,
                timeout=15,
            )

            if response.status_code == 429:
                logger.warning("Adzuna rate limit exceeded (429)")
                return []

            response.raise_for_status()
            data = response.json()

        except requests.exceptions.Timeout:
            logger.warning("Adzuna request timed out for query: %s", params.get("what"))
            return []
        except requests.exceptions.RequestException as e:
            logger.error("Adzuna API error: %s", e)
            return []

        results = data.get("results", [])
        if not results:
            logger.info("Adzuna returned 0 results for: %s", params.get("what"))
            return []

        jobs = []
        for item in results:
            try:
                job = self._parse_job(item)
                jobs.append(job)
            except (KeyError, ValueError) as e:
                logger.warning("Failed to parse Adzuna job: %s", e)
                continue

        logger.info("Adzuna returned %d jobs for: %s", len(jobs), params.get("what"))
        return jobs

    def _parse_job(self, item: dict) -> JobListing:
        """Parse an Adzuna API result into a JobListing."""
        location_raw = item.get("location", {}).get("display_name")
        title_raw = item.get("title", "")
        description_raw = item.get("description", "")

        title = strip_html(title_raw) or ""
        description = strip_html(description_raw)

        is_remote = False
        if location_raw and "remote" in location_raw.lower():
            is_remote = True
        if "remote" in title.lower():
            is_remote = True

        posted_at = None
        created_str = item.get("created")
        if created_str:
            try:
                posted_at = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        contract_time = item.get("contract_time")
        job_type = self._normalize_job_type(contract_time)

        return JobListing(
            source="adzuna",
            external_id=str(item["id"]),
            title=title,
            company=item.get("company", {}).get("display_name"),
            location=location_raw,
            description=description,
            url=item.get("redirect_url", ""),
            salary_min=item.get("salary_min"),
            salary_max=item.get("salary_max"),
            salary_currency="CAD" if self.country == "ca" else None,
            job_type=job_type,
            is_remote=is_remote,
            posted_at=posted_at,
        )

    @staticmethod
    def _normalize_job_type(raw: str | None) -> str | None:
        if not raw:
            return None
        mapping = {
            "full_time": "full-time",
            "part_time": "part-time",
            "contract": "contract",
        }
        return mapping.get(raw.lower(), raw.lower())
