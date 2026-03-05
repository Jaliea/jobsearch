import logging
from datetime import datetime, timezone

import requests

from .base import BaseJobSource, JobListing
from ..utils import RateLimiter

logger = logging.getLogger(__name__)


class JSearchSource(BaseJobSource):
    """JSearch API integration via RapidAPI."""

    name = "jsearch"

    def __init__(self, api_key: str, radius_km: int = 25):
        self.api_key = api_key
        self.radius_km = radius_km
        self.base_url = "https://jsearch.p.rapidapi.com"
        self.headers = {
            "X-RapidAPI-Key": api_key,
            "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
        }
        self._limiter = RateLimiter(calls_per_minute=10)

    def search(self, query: str, location: str | None = None, remote_only: bool = False) -> list[JobListing]:
        """Search JSearch API for job listings."""
        self._limiter.wait()

        search_query = query
        if location and not remote_only:
            search_query = f"{query} in {location}"
        elif remote_only:
            search_query = f"{query} in Canada"

        params = {
            "query": search_query,
            "page": "1",
            "num_pages": "1",
            "date_posted": "today",
            "radius": str(self.radius_km),
        }

        if remote_only:
            params["remote_jobs_only"] = "true"

        try:
            logger.info("JSearch query: %s", search_query)
            response = requests.get(
                f"{self.base_url}/search",
                headers=self.headers,
                params=params,
                timeout=15,
            )

            if response.status_code == 429:
                logger.warning("JSearch rate limit exceeded (429)")
                return []

            response.raise_for_status()
            data = response.json()

        except requests.exceptions.Timeout:
            logger.warning("JSearch request timed out for query: %s", search_query)
            return []
        except requests.exceptions.RequestException as e:
            logger.error("JSearch API error: %s", e)
            return []

        results = data.get("data", [])
        if not results:
            logger.info("JSearch returned 0 results for: %s", search_query)
            return []

        jobs = []
        for item in results:
            try:
                job = self._parse_job(item)
                jobs.append(job)
            except (KeyError, ValueError) as e:
                logger.warning("Failed to parse JSearch job: %s", e)
                continue

        logger.info("JSearch returned %d jobs for: %s", len(jobs), search_query)
        return jobs

    def _parse_job(self, item: dict) -> JobListing:
        """Parse a JSearch API result into a JobListing."""
        location_parts = [
            item.get("job_city"),
            item.get("job_state"),
            item.get("job_country"),
        ]
        location = ", ".join(p for p in location_parts if p)

        posted_at = None
        posted_str = item.get("job_posted_at_datetime_utc")
        if posted_str:
            try:
                posted_at = datetime.fromisoformat(posted_str.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        return JobListing(
            source="jsearch",
            external_id=str(item["job_id"]),
            title=item.get("job_title", ""),
            company=item.get("employer_name"),
            location=location or None,
            description=item.get("job_description"),
            url=item.get("job_apply_link") or item.get("job_google_link", ""),
            salary_min=item.get("job_min_salary"),
            salary_max=item.get("job_max_salary"),
            salary_currency=item.get("job_salary_currency"),
            job_type=self._normalize_job_type(item.get("job_employment_type")),
            is_remote=bool(item.get("job_is_remote")),
            posted_at=posted_at,
        )

    @staticmethod
    def _normalize_job_type(raw: str | None) -> str | None:
        if not raw:
            return None
        mapping = {
            "FULLTIME": "full-time",
            "PARTTIME": "part-time",
            "CONTRACTOR": "contract",
            "INTERN": "internship",
            "TEMPORARY": "temporary",
        }
        return mapping.get(raw.upper(), raw.lower())
