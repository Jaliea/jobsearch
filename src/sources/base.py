from dataclasses import dataclass
from datetime import datetime
from abc import ABC, abstractmethod


@dataclass
class JobListing:
    """Standardized job listing across all sources."""
    source: str
    external_id: str
    title: str
    company: str | None
    location: str | None
    description: str | None
    url: str
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    job_type: str | None
    is_remote: bool
    posted_at: datetime | None


class BaseJobSource(ABC):
    """Abstract base class for job sources."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Source identifier (e.g., 'jsearch', 'adzuna')."""
        ...

    @abstractmethod
    def search(self, query: str, location: str | None = None, remote_only: bool = False) -> list[JobListing]:
        """Search for jobs matching query and location. Returns standardized listings."""
        ...

    def search_all(self, queries: list[str], locations: list[str], include_remote: bool = False) -> list[JobListing]:
        """
        Run searches across all query + location combinations.
        Also run remote-only searches if include_remote is True.
        Deduplicate results by external_id before returning.
        """
        all_jobs = []
        seen_ids = set()

        for query in queries:
            for location in locations:
                results = self.search(query=query, location=location)
                for job in results:
                    if job.external_id not in seen_ids:
                        seen_ids.add(job.external_id)
                        all_jobs.append(job)

            if include_remote:
                results = self.search(query=query, remote_only=True)
                for job in results:
                    if job.external_id not in seen_ids:
                        seen_ids.add(job.external_id)
                        all_jobs.append(job)

        return all_jobs
