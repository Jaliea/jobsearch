import logging
import math
import re
import threading
import time

from src.sources.base import BaseJobSource, JobListing

try:
    from jobspy import scrape_jobs
except ImportError:
    scrape_jobs = None

logger = logging.getLogger(__name__)


def _clean_nan(val):
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    return val


def strip_markdown(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_]{1,3}([^*_]+)[*_]{1,3}", r"\1", text)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _normalize_salary(min_amt, max_amt, interval, currency):
    if min_amt is not None and isinstance(min_amt, float) and math.isnan(min_amt):
        min_amt = None
    if max_amt is not None and isinstance(max_amt, float) and math.isnan(max_amt):
        max_amt = None

    if min_amt is None and max_amt is None:
        return None, None, currency or "CAD", None

    sal_min = round(min_amt) if min_amt else None
    sal_max = round(max_amt) if max_amt else None
    norm_interval = None
    if interval in ("hourly", "monthly", "weekly", "yearly"):
        norm_interval = interval

    return sal_min, sal_max, currency or "CAD", norm_interval


def _extract_job_type(job_type_val, description: str) -> str | None:
    if job_type_val is not None and not (isinstance(job_type_val, float) and math.isnan(job_type_val)):
        type_str = str(job_type_val).lower().strip()
        type_map = {
            "fulltime": "Full-time",
            "parttime": "Part-time",
            "contract": "Contract",
            "internship": "Internship",
            "temporary": "Temporary",
        }
        return type_map.get(type_str, type_str.replace("_", " ").title())

    if description:
        desc_lower = description[:500].lower()
        if "full-time" in desc_lower or "full time" in desc_lower:
            return "Full-time"
        if "part-time" in desc_lower or "part time" in desc_lower:
            return "Part-time"
        if "contract" in desc_lower:
            return "Contract"
        if "internship" in desc_lower or "intern " in desc_lower:
            return "Internship"

    return None


def _determine_apply_source(row) -> str:
    direct_url = row.get("job_url_direct")
    has_direct = (
        direct_url is not None
        and not (isinstance(direct_url, float) and math.isnan(direct_url))
        and str(direct_url).startswith("http")
    )

    if has_direct:
        return "Direct"

    site = str(row.get("site", "")).lower()
    site_labels = {
        "linkedin": "LinkedIn",
        "indeed": "Indeed",
        "glassdoor": "Glassdoor",
        "zip_recruiter": "ZipRecruiter",
        "google": "Google Jobs",
    }
    return site_labels.get(site, site.title())


class JobSpySource(BaseJobSource):
    name = "jobspy"

    def __init__(self, config, country: str | None = None, remote_only: bool | None = None):
        super().__init__(config)
        jobspy_cfg = getattr(config.sources, "jobspy", None)
        self.enabled_sites = []
        if jobspy_cfg:
            for site_key in ["linkedin", "indeed", "glassdoor", "zip_recruiter"]:
                if getattr(jobspy_cfg, site_key, False):
                    self.enabled_sites.append(site_key)
        self.results_per_site = getattr(jobspy_cfg, "results_per_site", 15) if jobspy_cfg else 15
        self.country = country or (getattr(jobspy_cfg, "country", "canada") if jobspy_cfg else "canada")
        self.remote_only = (
            remote_only
            if remote_only is not None
            else getattr(config.search, "remote_only", False)
        )
        self.proxies = getattr(jobspy_cfg, "proxies", None) if jobspy_cfg else None
        self.min_request_gap = float(getattr(jobspy_cfg, "min_request_gap", 2.0)) if jobspy_cfg else 2.0
        self._last_fetch_at = 0.0
        self._fetch_lock = threading.Lock()

    def is_available(self) -> bool:
        if len(self.enabled_sites) == 0:
            return False
        if scrape_jobs is None:
            logger.warning("JobSpy source configured but python-jobspy is not installed")
            return False
        return True

    def fetch(self, query: str, location: str = "", page: int = 1) -> list[JobListing]:
        if page > 1:
            return []

        # Stagger request starts so parallel fetches stay polite to the job sites.
        # The lock serializes only the throttle/sleep; the actual scrape below runs
        # concurrently across workers, so starts are spaced by min_request_gap while
        # the slow scrapes overlap.
        with self._fetch_lock:
            now = time.time()
            elapsed = now - self._last_fetch_at
            if self._last_fetch_at and elapsed < self.min_request_gap:
                time.sleep(self.min_request_gap - elapsed)
            self._last_fetch_at = time.time()

        try:
            kwargs = {
                "site_name": self.enabled_sites,
                "search_term": query,
                "location": location,
                "results_wanted": self.results_per_site,
                "hours_old": 168,
                "country_indeed": self.country,
                "linkedin_fetch_description": True,
                "description_format": "markdown",
                "is_remote": self.remote_only,
            }
            if self.proxies:
                kwargs["proxies"] = self.proxies
            df = scrape_jobs(**kwargs)
        except Exception as e:
            logger.error(f"JobSpy scraping error: {e}")
            return []

        if df.empty:
            return []

        jobs = []
        for _, row in df.iterrows():
            external_id = _clean_nan(row.get("id"))
            title = _clean_nan(row.get("title"))
            if not title:
                continue

            description = strip_markdown(str(_clean_nan(row.get("description")) or ""))
            interval = _clean_nan(row.get("interval"))
            salary_min, salary_max, salary_currency, salary_interval = _normalize_salary(
                _clean_nan(row.get("min_amount")),
                _clean_nan(row.get("max_amount")),
                interval,
                _clean_nan(row.get("currency")),
            )

            direct_url = _clean_nan(row.get("job_url_direct"))
            platform_url = _clean_nan(row.get("job_url"))
            job_url = direct_url if direct_url and str(direct_url).startswith("http") else platform_url

            date_posted = _clean_nan(row.get("date_posted"))
            posted_at = str(date_posted) if date_posted is not None else None

            site = str(_clean_nan(row.get("site")) or "").lower()
            source = f"jobspy_{site}" if site else "jobspy"

            is_remote = _clean_nan(row.get("is_remote"))
            is_remote = bool(is_remote) if is_remote is not None else False

            job = JobListing(
                external_id=f"jobspy_{external_id}" if external_id else f"jobspy_{title}",
                title=str(title),
                company=_clean_nan(row.get("company")),
                location=_clean_nan(row.get("location")),
                url=job_url,
                description=description,
                salary_min=salary_min,
                salary_max=salary_max,
                salary_currency=salary_currency,
                salary_interval=salary_interval,
                job_type=_extract_job_type(_clean_nan(row.get("job_type")), description),
                is_remote=is_remote,
                source=source,
                posted_at=posted_at,
                apply_source=_determine_apply_source(row),
            )
            jobs.append(job)

        logger.info(f"JobSpy returned {len(jobs)} job(s) for '{query}' from {self.enabled_sites}")
        return jobs
