"""Non-network checks for search stream configuration and filtering."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from src.config import Config
from src.sources.base import JobListing
from src.sources.jobspy_source import JobSpySource
from src.sources.manager import JobSourceManager


class FakeDB:
    def get_ai_search_titles(self) -> list[str]:
        return []

    def job_exists(self, external_id: str) -> bool:
        return False

    def job_exists_by_title_company(self, title: str, company: str | None) -> bool:
        return False

    def insert_job(self, **kwargs) -> int:
        return 1


def assert_passes(manager: JobSourceManager, job: JobListing, stream=None) -> None:
    assert not manager._is_blacklisted(job, stream=stream), f"expected pass: {job.location}"


def assert_filters(manager: JobSourceManager, job: JobListing, stream=None) -> None:
    assert manager._is_blacklisted(job, stream=stream), f"expected filter: {job.location}"


def main() -> None:
    config = Config()
    config.gemini_api_key = ""
    streams = config.search_streams
    assert streams, "expected search_streams to parse from profile"
    sf_stream = next(stream for stream in streams if stream.name == "SF / Remote-US")

    source = JobSpySource(
        config,
        country=getattr(sf_stream, "country", None),
        remote_only=getattr(sf_stream, "remote_only", None),
    )
    assert source.country == "usa", source.country
    assert source.remote_only is False, source.remote_only

    manager = JobSourceManager(config, FakeDB())
    sf_job = JobListing(
        external_id="sf-job",
        title="Project Coordinator",
        company="ExampleCo",
        location="San Francisco, CA",
        description="Full-time coordination role.",
    )
    remote_us_job = JobListing(
        external_id="remote-us-job",
        title="Program Coordinator",
        company="ExampleCo",
        location="United States",
        description="Full-time remote coordination role.",
        is_remote=True,
    )

    assert_passes(manager, sf_job, stream=sf_stream)
    assert_passes(manager, remote_us_job, stream=sf_stream)
    assert_filters(manager, sf_job)

    print("search stream verification passed")


if __name__ == "__main__":
    main()
