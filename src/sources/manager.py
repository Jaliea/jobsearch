import logging

from ..config import Config
from ..database import Database
from .base import BaseJobSource, JobListing
from .jsearch import JSearchSource
from .adzuna import AdzunaSource

logger = logging.getLogger(__name__)


class JobSourceManager:
    """Orchestrates all job sources and handles storage."""

    def __init__(self, db: Database, config: Config):
        self.db = db
        self.config = config
        self.sources: list[BaseJobSource] = []
        self._init_sources()

    def _init_sources(self):
        """Initialize available sources based on which API keys are configured."""
        if self.config.jsearch_api_key:
            self.sources.append(JSearchSource(api_key=self.config.jsearch_api_key))
            logger.info("JSearch source activated")
        else:
            logger.warning("JSearch source skipped — JSEARCH_API_KEY not set")

        if self.config.adzuna_app_id and self.config.adzuna_api_key:
            self.sources.append(
                AdzunaSource(
                    app_id=self.config.adzuna_app_id,
                    api_key=self.config.adzuna_api_key,
                )
            )
            logger.info("Adzuna source activated")
        else:
            logger.warning("Adzuna source skipped — ADZUNA_APP_ID / ADZUNA_API_KEY not set")

        if not self.sources:
            logger.warning("No job sources configured — set API keys in .env")

    def fetch_new_jobs(self) -> list[JobListing]:
        """
        Fetch from all active sources using config search queries and locations.
        Deduplicate across sources and insert new jobs into database.
        Returns only NEW jobs (not previously seen).
        """
        queries = self.config.search.titles
        locations = self.config.search.locations
        include_remote = self.config.search.include_remote

        if not queries:
            logger.warning("No search titles configured")
            return []

        all_jobs: list[JobListing] = []
        for source in self.sources:
            try:
                jobs = source.search_all(
                    queries=queries,
                    locations=locations,
                    include_remote=include_remote,
                )
                logger.info("Fetched %d jobs from %s", len(jobs), source.name)
                all_jobs.extend(jobs)
            except Exception as e:
                logger.error("Error fetching from %s: %s", source.name, e)

        deduped = self._cross_source_dedup(all_jobs)
        logger.info("Total after cross-source dedup: %d jobs", len(deduped))

        new_jobs = []
        for job in deduped:
            if self.db.job_exists(job.source, job.external_id):
                continue
            inserted = self.db.insert_job({
                "source": job.source,
                "external_id": job.external_id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "description": job.description,
                "url": job.url,
                "salary_min": job.salary_min,
                "salary_max": job.salary_max,
                "salary_currency": job.salary_currency,
                "job_type": job.job_type,
                "is_remote": job.is_remote,
                "posted_at": job.posted_at.isoformat() if job.posted_at else None,
            })
            if inserted:
                new_jobs.append(job)

        logger.info("Inserted %d new jobs", len(new_jobs))
        return new_jobs

    def _cross_source_dedup(self, jobs: list[JobListing]) -> list[JobListing]:
        """
        Remove duplicates across different sources.
        Same job may appear on both JSearch and Adzuna.
        Compare by normalized (title + company) — if both match closely, keep the one with more detail.
        """
        seen: dict[str, JobListing] = {}
        result: list[JobListing] = []

        for job in jobs:
            key = self._dedup_key(job)
            if key in seen:
                existing = seen[key]
                if self._detail_score(job) > self._detail_score(existing):
                    result = [j for j in result if self._dedup_key(j) != key]
                    seen[key] = job
                    result.append(job)
            else:
                seen[key] = job
                result.append(job)

        return result

    @staticmethod
    def _dedup_key(job: JobListing) -> str:
        """Create a normalized key for deduplication."""
        title = (job.title or "").lower().strip()
        company = (job.company or "").lower().strip()
        return f"{title}|{company}"

    @staticmethod
    def _detail_score(job: JobListing) -> int:
        """Score a job by how much detail it has."""
        score = 0
        if job.description:
            score += len(job.description)
        if job.salary_min is not None:
            score += 100
        if job.salary_max is not None:
            score += 100
        if job.company:
            score += 50
        if job.location:
            score += 50
        return score
