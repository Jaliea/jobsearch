import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from src.config import Config
from src.database import Database
from src.sources.manager import JobSourceManager
from src.sources.base import JobListing
from src.matcher import JobMatcher
from src.notifier import DiscordNotifier
from src.title_generator import TitleGenerator

logger = logging.getLogger(__name__)


class JobScheduler:
    def __init__(
        self,
        config: Config,
        db: Database,
        source_manager: JobSourceManager,
        matcher: JobMatcher,
        notifier: DiscordNotifier,
        title_generator: TitleGenerator,
    ):
        self.scheduler = BlockingScheduler()
        self.config = config
        self.db = db
        self.source_manager = source_manager
        self.matcher = matcher
        self.notifier = notifier
        self.title_generator = title_generator

    def start(self):
        tz = self.config.schedule.business_hours.timezone

        self.scheduler.add_job(
            self.run_cycle,
            CronTrigger(hour="8-17", minute=0, timezone=tz),
            id="business_hours",
            name="Business Hours Check",
        )

        self.scheduler.add_job(
            self.run_cycle,
            CronTrigger(hour="0,4,18,22", minute=0, timezone=tz),
            id="off_hours",
            name="Off-Hours Check",
        )

        if self.config.notifications.daily_digest:
            digest_time = getattr(self.config.notifications, "digest_time", "18:00")
            digest_hour, digest_min = map(int, digest_time.split(":"))
            self.scheduler.add_job(
                self.send_digest,
                CronTrigger(hour=digest_hour, minute=digest_min, timezone=tz),
                id="daily_digest",
                name="Daily Digest",
            )

        self.scheduler.add_job(
            self.refresh_titles,
            CronTrigger(hour=7, minute=0, timezone=tz),
            id="title_refresh",
            name="Daily AI Title Refresh",
        )

        logger.info("Scheduler started. Jobs scheduled:")
        for job in self.scheduler.get_jobs():
            logger.info(f"  - {job.name}: {job.trigger}")

        self.scheduler.start()

    def run_cycle(self):
        try:
            logger.info("Starting job check cycle...")

            new_jobs = self.source_manager.fetch_new_jobs()
            logger.info(f"Found {len(new_jobs)} new job(s)")

            if not new_jobs:
                return

            scored = self.matcher.score_batch(new_jobs)

            min_score = self.config.matching.min_score
            qualified = [(job, score) for job, score in scored if score >= min_score]
            logger.info(f"{len(qualified)} job(s) above threshold ({min_score})")

            if qualified and self.notifier.webhook_url:
                sent = self.notifier.send_batch(qualified, self.config.notifications.max_per_cycle)
                logger.info(f"Sent {sent} Discord notification(s)")

                job_ids = []
                for job, _ in qualified[: self.config.notifications.max_per_cycle]:
                    row = self.db.conn.execute(
                        "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
                    ).fetchone()
                    if row:
                        job_ids.append(row["id"])
                self.db.mark_notified(job_ids)

        except Exception as e:
            logger.exception(f"Error in job check cycle: {e}")

    def send_digest(self):
        try:
            logger.info("Preparing daily digest...")

            min_score = self.config.matching.min_score
            digest_min = 30
            rows = self.db.get_recent_unnotified_jobs(
                hours=24, min_score=digest_min, max_score=min_score
            )

            if not rows:
                logger.info("No jobs for daily digest")
                return

            digest_jobs = []
            for row in rows:
                job = JobListing(
                    external_id=row["external_id"],
                    title=row["title"],
                    company=row.get("company"),
                    location=row.get("location"),
                    url=row.get("url"),
                    description=row.get("description", ""),
                    salary_min=row.get("salary_min"),
                    salary_max=row.get("salary_max"),
                    salary_currency=row.get("salary_currency", "CAD"),
                    job_type=row.get("job_type"),
                    is_remote=bool(row.get("is_remote")),
                    source=row.get("source", ""),
                    posted_at=row.get("posted_at"),
                )
                digest_jobs.append((job, row.get("score", 0)))

            if self.notifier.webhook_url:
                success = self.notifier.send_daily_digest(digest_jobs)
                if success:
                    job_ids = [row["id"] for row in rows[:10]]
                    self.db.mark_notified(job_ids)
                    logger.info(f"Sent daily digest with {min(len(digest_jobs), 10)} job(s)")
                else:
                    logger.warning("Failed to send daily digest")

        except Exception as e:
            logger.exception(f"Error in daily digest: {e}")

    def refresh_titles(self):
        try:
            logger.info("Running daily AI title refresh...")
            new_titles = self.title_generator.refresh_titles()
            logger.info(f"AI title refresh complete: {len(new_titles)} title(s) generated")
        except Exception as e:
            logger.exception(f"Error in AI title refresh: {e}")
