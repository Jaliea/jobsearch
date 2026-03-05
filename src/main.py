"""Main entry point for the job alert system."""
import logging
import sys
from pathlib import Path

from src.config import Config
from src.database import Database
from src.sources.manager import JobSourceManager
from src.matcher import JobMatcher
from src.notifier import DiscordNotifier
from src.scheduler import JobScheduler


def setup_logging():
    Path("data").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("data/jobsearch.log"),
        ],
    )


def main():
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting JobSearch Alert System...")

    config = Config()
    db = Database(config.database_path)
    source_manager = JobSourceManager(config, db)
    matcher = JobMatcher(db, config)
    notifier = DiscordNotifier(config.discord_webhook_url, config)

    if not source_manager.sources:
        logger.warning("No job sources available — check your API keys in .env")

    if not config.has_discord():
        logger.warning("No Discord webhook URL — notifications will be skipped")

    logger.info("Running initial check cycle...")
    scheduler = JobScheduler(config, db, source_manager, matcher, notifier)
    scheduler.run_cycle()

    logger.info("Starting scheduled checks...")
    scheduler.start()


if __name__ == "__main__":
    main()
