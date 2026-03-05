import argparse
import logging
import sys

from .config import Config
from .database import Database
from .sources.manager import JobSourceManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def fetch_jobs(args):
    """Fetch jobs from all configured sources."""
    config = Config()
    db = Database(config.database_path)
    manager = JobSourceManager(db=db, config=config)

    logger.info("Fetching jobs...")
    new_jobs = manager.fetch_new_jobs()

    if not new_jobs:
        print("\nNo new jobs found.")
        db.close()
        return

    title_w = 40
    company_w = 25
    location_w = 25
    source_w = 10
    remote_w = 8

    header = (
        f"{'Title':<{title_w}} "
        f"{'Company':<{company_w}} "
        f"{'Location':<{location_w}} "
        f"{'Source':<{source_w}} "
        f"{'Remote?':<{remote_w}}"
    )
    separator = "-" * len(header)

    print(f"\nFound {len(new_jobs)} new job(s):\n")
    print(header)
    print(separator)

    for job in new_jobs:
        title = (job.title or "")[:title_w]
        company = (job.company or "N/A")[:company_w]
        location = (job.location or "N/A")[:location_w]
        source = job.source[:source_w]
        remote = "Yes" if job.is_remote else "No"

        print(
            f"{title:<{title_w}} "
            f"{company:<{company_w}} "
            f"{location:<{location_w}} "
            f"{source:<{source_w}} "
            f"{remote:<{remote_w}}"
        )

    db.close()


def main():
    parser = argparse.ArgumentParser(
        prog="jobsearch",
        description="Job search alert system",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    subparsers.add_parser("fetch-jobs", help="Fetch new jobs from all configured sources")

    args = parser.parse_args()

    if args.command == "fetch-jobs":
        fetch_jobs(args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
