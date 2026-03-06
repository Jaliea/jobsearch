from dataclasses import dataclass, field
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


@dataclass
class JobListing:
    external_id: str
    title: str
    company: str | None = None
    location: str | None = None
    url: str | None = None
    description: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str = "CAD"
    salary_interval: str | None = None
    job_type: str | None = None
    is_remote: bool = False
    source: str = ""
    posted_at: str | None = None
    apply_source: str | None = None


class BaseJobSource:
    name: str = "base"

    def __init__(self, config):
        self.config = config

    def fetch(self, query: str, location: str = "", page: int = 1) -> list[JobListing]:
        raise NotImplementedError

    def is_available(self) -> bool:
        return False
