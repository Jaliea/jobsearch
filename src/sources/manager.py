import logging
import re
from datetime import datetime, timezone

from src.sources.base import JobListing
from src.sources.jsearch import JSearchSource
from src.sources.adzuna import AdzunaSource
from src.sources.jobspy_source import JobSpySource

logger = logging.getLogger(__name__)


def _exceeds_experience(description: str, max_years: int) -> bool:
    """Check if a job description requires more than max_years of experience."""
    desc_lower = description.lower()

    # Match patterns like: "5+ years", "5-7 years", "5 years", "five years"
    # Also handles: "minimum 5 years", "at least 5 years", "5 years' experience"
    word_to_num = {
        'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
        'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
    }

    # Numeric patterns: "5+ years", "5-7 years", "5 to 7 years", "5 years"
    numeric_pattern = r'(\d+)\s*(?:\+|[-–]?\s*\d*)\s*years?\b'
    for match in re.finditer(numeric_pattern, desc_lower):
        years = int(match.group(1))
        # Check if this is in an experience context (within 50 chars)
        start = max(0, match.start() - 50)
        context = desc_lower[start:match.end() + 30]
        experience_words = ['experience', 'professional', 'working', 'relevant', 'related', 'minimum', 'at least', 'required']
        if any(word in context for word in experience_words):
            if years > max_years:
                return True

    # Word patterns: "five years of experience"
    for word, num in word_to_num.items():
        if num > max_years:
            pattern = rf'\b{word}\s*(?:\(\d+\))?\s*years?\b'
            for match in re.finditer(pattern, desc_lower):
                start = max(0, match.start() - 50)
                context = desc_lower[start:match.end() + 30]
                experience_words = ['experience', 'professional', 'working', 'relevant', 'related', 'minimum', 'at least', 'required']
                if any(word in context for word in experience_words):
                    return True

    return False


class JobSourceManager:
    def __init__(self, config, db):
        self.config = config
        self.db = db
        self.sources = []

        jsearch = JSearchSource(config)
        if jsearch.is_available():
            self.sources.append(jsearch)
            logger.info("JSearch source enabled")
        else:
            logger.info("JSearch source skipped (no API key)")

        adzuna = AdzunaSource(config)
        if adzuna.is_available():
            self.sources.append(adzuna)
            logger.info("Adzuna source enabled")
        else:
            logger.info("Adzuna source skipped (no API key)")

        jobspy = JobSpySource(config)
        if jobspy.is_available():
            self.sources.append(jobspy)
            logger.info(f"JobSpy source enabled (sites: {jobspy.enabled_sites})")
        else:
            logger.info("JobSpy source skipped (no sites enabled or dependency missing)")
            
    def _is_blacklisted(self, job: JobListing) -> bool:
        """Check if a job's URL, title, company, or description matches blacklisted patterns."""
        blacklist = getattr(self.config, 'blacklist', None)
        if not blacklist:
            return False

        # URL domain check
        if job.url:
            domains = getattr(blacklist, 'domains', [])
            url_lower = job.url.lower()
            for domain in domains:
                if domain.lower() in url_lower:
                    return True

        # Title keyword check (against both title AND company name)
        title_keywords = getattr(blacklist, 'title_keywords', [])
        if title_keywords:
            searchable = []
            if job.title:
                searchable.append(job.title.lower())
            if job.company:
                searchable.append(job.company.lower())
            combined = " ".join(searchable)
            if combined:
                for kw in title_keywords:
                    if kw.lower() in combined:
                        logger.info(f"Filtered blacklisted job: {job.title} ({job.company})")
                        return True

        # Description keyword check
        description_keywords = getattr(blacklist, 'description_keywords', [])
        if description_keywords and job.description:
            desc_lower = job.description.lower()
            for kw in description_keywords:
                if kw.lower() in desc_lower:
                    logger.info(f"Filtered description-blacklisted job: {job.title} ({kw})")
                    return True

        # Experience level check
        max_years = getattr(blacklist, 'max_experience_years', None)
        if max_years is not None and job.description:
            if _exceeds_experience(job.description, max_years):
                logger.info(f"Filtered high-experience job: {job.title} (>{max_years} years)")
                return True

        return False

    def fetch_new_jobs(self) -> list[JobListing]:
        all_jobs = []
        titles = self.config.search.titles
        locations = getattr(self.config.search, "locations", [""])

        for source in self.sources:
            for title in titles:
                for location in locations:
                    try:
                        jobs = source.fetch(title, location)
                        for job in jobs:
                            if self._is_blacklisted(job):
                                logger.info(f"Filtered blacklisted job: {job.title} ({job.url})")
                                continue
                            if not self.db.job_exists(job.external_id):
                                if self.db.job_exists_by_title_company(job.title, job.company):
                                    logger.info(f"Filtered cross-source duplicate: {job.title} ({job.company})")
                                    continue
                                row_id = self.db.insert_job(
                                    external_id=job.external_id,
                                    title=job.title,
                                    company=job.company,
                                    location=job.location,
                                    url=job.url,
                                    description=job.description,
                                    salary_min=job.salary_min,
                                    salary_max=job.salary_max,
                                    salary_currency=job.salary_currency,
                                    job_type=job.job_type,
                                    is_remote=job.is_remote,
                                    source=job.source,
                                    posted_at=job.posted_at,
                                    fetched_at=datetime.now(timezone.utc).isoformat(),
                                )
                                if row_id:
                                    all_jobs.append(job)
                    except Exception as e:
                        logger.error(f"Error fetching from {source.name}: {e}")

        logger.info(f"Fetched {len(all_jobs)} new job(s) total from {len(self.sources)} source(s)")
        return all_jobs
