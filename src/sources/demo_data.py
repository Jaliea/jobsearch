"""Demo seed data for recordings, screenshots, and trying the bot without API keys.

These are entirely fictional postings. Companies, URLs, and salaries are made up
so you can demo the full pipeline (fetch -> score -> Discord alert -> digest)
without exposing any real job posting. Each entry carries a preset ``demo_score``
so footage is deterministic and reproducible across takes, regardless of whether
GEMINI_API_KEY or a resume is configured.
"""
from datetime import datetime, timedelta, timezone

from src.sources.base import BaseJobSource, JobListing


def _days_ago(n: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()


# (JobListing, preset demo score). Scores are chosen to show the full color
# spread: green (>=80), yellow (60-79), orange (50-59), and digest tier (30-49).
_DEMO: list[tuple[JobListing, float]] = [
    (
        JobListing(
            external_id="demo-001",
            title="Program Coordinator",
            company="Northwind Labs",
            location="Vancouver, BC",
            url="https://demo.example/northwind/program-coordinator",
            description=(
                "Coordinate cross-functional research and education programs end to end: "
                "scheduling, documentation, stakeholder communication, and workflow improvements. "
                "Strong fit for someone who has led teaching-team operations and coordinated "
                "research studies in an entry-level capacity."
            ),
            salary_min=58000,
            salary_max=68000,
            salary_currency="CAD",
            salary_interval="yearly",
            job_type="Full-time",
            is_remote=False,
            source="demo",
            posted_at=_days_ago(1),
            apply_source="Demo Board",
        ),
        92.0,
    ),
    (
        JobListing(
            external_id="demo-002",
            title="Operations Coordinator",
            company="Lumina Studios",
            location="Remote (Canada)",
            url="https://demo.example/lumina/operations-coordinator",
            description=(
                "Support studio operations for a small games team: event and community program "
                "coordination, onboarding, and keeping digital systems tidy. Great match for "
                "operations + community experience in a gaming-adjacent environment."
            ),
            salary_min=55000,
            salary_max=65000,
            salary_currency="CAD",
            salary_interval="yearly",
            job_type="Full-time",
            is_remote=True,
            source="demo",
            posted_at=_days_ago(2),
            apply_source="Demo Board",
        ),
        86.0,
    ),
    (
        JobListing(
            external_id="demo-003",
            title="Project Coordinator",
            company="Cedar & Co.",
            location="Vancouver, BC",
            url="https://demo.example/cedar/project-coordinator",
            description=(
                "Coordinate client projects from kickoff to delivery: meeting minutes, resource "
                "scheduling, and stakeholder updates. Project management and client communication "
                "experience preferred."
            ),
            salary_min=52000,
            salary_max=60000,
            salary_currency="CAD",
            salary_interval="yearly",
            job_type="Full-time",
            is_remote=False,
            source="demo",
            posted_at=_days_ago(3),
            apply_source="Demo Board",
        ),
        74.0,
    ),
    (
        JobListing(
            external_id="demo-004",
            title="Business Operations Associate",
            company="Beacon Health",
            location="Vancouver, BC (Hybrid)",
            url="https://demo.example/beacon/business-operations-associate",
            description=(
                "Assist business operations across a growing health-tech team: process "
                "improvement, documentation, and cross-functional collaboration. Entry-level "
                "welcome."
            ),
            salary_min=54000,
            salary_max=62000,
            salary_currency="CAD",
            salary_interval="yearly",
            job_type="Full-time",
            is_remote=False,
            source="demo",
            posted_at=_days_ago(2),
            apply_source="Demo Board",
        ),
        63.0,
    ),
    (
        JobListing(
            external_id="demo-005",
            title="Implementation Coordinator",
            company="Harbor Software",
            location="Remote (Canada)",
            url="https://demo.example/harbor/implementation-coordinator",
            description=(
                "Help new customers get set up: onboarding, training sessions, and tracking "
                "rollout tasks. Facilitation and onboarding experience is a plus."
            ),
            salary_min=50000,
            salary_max=58000,
            salary_currency="CAD",
            salary_interval="yearly",
            job_type="Full-time",
            is_remote=True,
            source="demo",
            posted_at=_days_ago(4),
            apply_source="Demo Board",
        ),
        54.0,
    ),
    (
        JobListing(
            external_id="demo-006",
            title="Marketing Assistant",
            company="Brightside Media",
            location="Vancouver, BC",
            url="https://demo.example/brightside/marketing-assistant",
            description=(
                "Support the marketing team with scheduling, content calendars, and event "
                "logistics. Some coordination overlap, but primarily a marketing role."
            ),
            salary_min=46000,
            salary_max=52000,
            salary_currency="CAD",
            salary_interval="yearly",
            job_type="Full-time",
            is_remote=False,
            source="demo",
            posted_at=_days_ago(5),
            apply_source="Demo Board",
        ),
        41.0,
    ),
    (
        JobListing(
            external_id="demo-007",
            title="Administrative Assistant",
            company="Maple Group",
            location="Vancouver, BC",
            url="https://demo.example/maple/administrative-assistant",
            description=(
                "Front-desk and calendar support for a busy office. Light coordination duties; "
                "mostly administrative."
            ),
            salary_min=44000,
            salary_max=48000,
            salary_currency="CAD",
            salary_interval="yearly",
            job_type="Full-time",
            is_remote=False,
            source="demo",
            posted_at=_days_ago(6),
            apply_source="Demo Board",
        ),
        33.0,
    ),
]


def demo_listings() -> list[JobListing]:
    """Return the fake job listings (no scores)."""
    return [job for job, _ in _DEMO]


def demo_scored() -> list[tuple[JobListing, float]]:
    """Return fake listings paired with their preset deterministic scores."""
    return [(job, score) for job, score in _DEMO]


class DemoJobSource(BaseJobSource):
    """A job source that returns the bundled fake listings instead of scraping."""

    name = "demo"

    def __init__(self, config):
        super().__init__(config)
        self._served = False

    def fetch(self, query: str, location: str = "", page: int = 1) -> list[JobListing]:
        # Serve the full demo set once; subsequent queries return nothing so the
        # manager's title x location loop doesn't re-emit duplicates.
        if self._served:
            return []
        self._served = True
        return demo_listings()

    def is_available(self) -> bool:
        return True
