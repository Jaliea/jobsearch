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
from src.profile import ProfileManager
from src.title_generator import TitleGenerator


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

    pm = ProfileManager(db)
    if not pm.get_profile().get("resume_text", ""):
        resumes_dir = Path("me")
        if resumes_dir.is_dir():
            resume_files = sorted(
                p for p in resumes_dir.iterdir()
                if p.suffix.lower() in (".pdf", ".txt")
            )
            if resume_files:
                logger.info(f"Auto-loading resume: {resume_files[0]}")
                pm.load_resume(str(resume_files[0]))
            else:
                logger.info("No PDF/TXT resumes found in me/ directory")
        else:
            logger.info("No me/ directory found — skipping auto-load")
    else:
        logger.info("Resume already loaded in profile")

    source_manager = JobSourceManager(config, db)
    matcher = JobMatcher(db, config)
    title_generator = TitleGenerator(config, db)

    if not db.get_ai_search_titles():
        logger.info("No AI search titles found — running initial refresh...")
        title_generator.refresh_titles()

    if not source_manager.sources:
        logger.warning("No job sources available — check your API keys in .env")

    if config.discord_bot_token:
        from src.discord_bot import JobSearchBot

        logger.info("Starting in Discord Bot mode...")
        bot = JobSearchBot(config, db, source_manager, matcher, title_generator)
        bot.run(config.discord_bot_token)
    else:
        logger.warning("No Discord bot token — falling back to webhook mode")
        notifier = DiscordNotifier(config.discord_webhook_url, config, db)
        if not config.has_discord():
            logger.warning("No Discord webhook URL — notifications will be skipped")

        logger.info("Running initial check cycle...")
        scheduler = JobScheduler(config, db, source_manager, matcher, notifier, title_generator)
        scheduler.run_cycle()
        scheduler.run_streams_once()

        logger.info("Starting scheduled checks...")
        scheduler.start()


if __name__ == "__main__":
    main()
