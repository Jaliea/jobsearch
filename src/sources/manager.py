import logging
from datetime import datetime, timezone

from src.sources.base import JobListing
from src.sources.jsearch import JSearchSource
from src.sources.adzuna import AdzunaSource

logger = logging.getLogger(__name__)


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
            
    def _is_blacklisted(self, job: JobListing) -> bool:
        """Check if a job's URL matches a blacklisted domain."""
        if not job.url:
            return False
        blacklisted_domains = getattr(self.config, 'blacklist', None)
        if not blacklisted_domains:
            return False
        domains = getattr(blacklisted_domains, 'domains', [])
        url_lower = job.url.lower()
        for domain in domains:
            if domain.lower() in url_lower:
                return True
        return False

    def _is_blacklisted(self, job: JobListing) -> bool:
        """Check if a job's URL matches a blacklisted domain."""
        if not job.url:
            return False
        blacklisted_domains = getattr(self.config, 'blacklist', None)
        if not blacklisted_domains:
            return False
        domains = getattr(blacklisted_domains, 'domains', [])
        url_lower = job.url.lower()
        for domain in domains:
            if domain.lower() in url_lower:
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
