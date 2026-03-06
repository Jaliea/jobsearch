import logging
import requests
from datetime import datetime, timezone

from src.sources.base import BaseJobSource, JobListing
from src.utils import strip_html, RateLimiter

logger = logging.getLogger(__name__)

PREFERRED_PUBLISHERS = {"linkedin", "indeed", "glassdoor", "glassdoor ca"}
BLOCKED_PUBLISHERS = {"bebee", "learn4good", "jobrapido", "talent.com", "jooble", "careerjet"}
_JSEARCH_PERIOD_MAP = {
    "HOUR": "hourly",
    "MONTH": "monthly",
    "WEEK": "weekly",
    "YEAR": "yearly",
}


def _pick_best_url(item: dict) -> str | None:
    apply_options = item.get("apply_options") or []

    for opt in apply_options:
        publisher = (opt.get("publisher") or "").strip().lower()
        if opt.get("is_direct") and opt.get("apply_link") and publisher not in BLOCKED_PUBLISHERS:
            return opt["apply_link"]

    for opt in apply_options:
        publisher = (opt.get("publisher") or "").strip().lower()
        if publisher in PREFERRED_PUBLISHERS and opt.get("apply_link"):
            return opt["apply_link"]

    return item.get("job_apply_link") or item.get("job_google_link")


def _pick_apply_source(item: dict) -> str | None:
    apply_options = item.get("apply_options") or []

    for opt in apply_options:
        publisher = (opt.get("publisher") or "").strip()
        publisher_key = publisher.lower()
        if opt.get("is_direct") and opt.get("apply_link") and publisher_key not in BLOCKED_PUBLISHERS:
            return "Direct"

    for opt in apply_options:
        publisher = (opt.get("publisher") or "").strip()
        if publisher.lower() in PREFERRED_PUBLISHERS and opt.get("apply_link"):
            return publisher or "Preferred"

    if item.get("job_apply_link"):
        return "Apply Link"
    if item.get("job_google_link"):
        return "Google Jobs"
    return None


class JSearchSource(BaseJobSource):
    name = "jsearch"
    BASE_URL = "https://jsearch.p.rapidapi.com/search"

    def __init__(self, config):
        super().__init__(config)
        self.api_key = config.jsearch_api_key
        self.rate_limiter = RateLimiter(max_calls=5, period=60)

    def is_available(self) -> bool:
        return bool(self.api_key)

    def fetch(self, query: str, location: str = "", page: int = 1) -> list[JobListing]:
        self.rate_limiter.wait()
        headers = {
            "X-RapidAPI-Key": self.api_key,
            "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
        }
        params = {
            "query": f"{query} in {location}" if location else query,
            "page": str(page),
            "num_pages": "1",
            "date_posted": "week",
        }

        remote_only = getattr(self.config.search, "remote_only", False)
        if remote_only:
            params["remote_jobs_only"] = "true"

        job_types = getattr(self.config.search, "job_types", [])
        if job_types:
            params["employment_types"] = ",".join(t.upper() for t in job_types)

        try:
            resp = requests.get(self.BASE_URL, headers=headers, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            logger.error(f"JSearch API error: {e}")
            return []

        jobs = []
        for item in data.get("data", []) or []:
            # Skip expired job listings
            expiration = item.get("job_offer_expiration_datetime_utc")
            salary_period = item.get("job_salary_period")
            if expiration:
                try:
                    exp_dt = datetime.fromisoformat(expiration.replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                    if exp_dt < datetime.now(timezone.utc):
                        logger.info(f"Skipping expired job: {item.get('job_title', 'Unknown')}")
                        continue
                except (ValueError, TypeError):
                    pass
            job = JobListing(
                external_id=f"jsearch_{item.get('job_id', '')}",
                title=item.get("job_title", ""),
                company=item.get("employer_name"),
                location=item.get("job_city") or item.get("job_state") or item.get("job_country"),
                url=_pick_best_url(item),
                description=strip_html(item.get("job_description", "")),
                salary_min=item.get("job_min_salary"),
                salary_max=item.get("job_max_salary"),
                salary_currency=item.get("job_salary_currency") or "CAD",
                salary_interval=_JSEARCH_PERIOD_MAP.get((salary_period or "").upper()),
                job_type=item.get("job_employment_type"),
                is_remote=item.get("job_is_remote", False),
                source="jsearch",
                posted_at=item.get("job_posted_at_datetime_utc"),
                apply_source=_pick_apply_source(item),
            )
            if job.title:
                jobs.append(job)

        logger.info(f"JSearch returned {len(jobs)} job(s) for '{query}'")
        return jobs
