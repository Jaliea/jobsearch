import logging
import time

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
        tz = self.config.schedule.timezone
        self.scheduler.add_job(
            self.run_cycle,
            CronTrigger(hour="12,18", minute=0, timezone=tz),
            id="job_checks",
            name="Scheduled Job Check",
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
            cycle_start = time.time()
            logger.info("=== Job Check Cycle Started ===")

            logger.info("[Step 1/4] Fetching new jobs from all sources...")
            t0 = time.time()
            new_jobs = self.source_manager.fetch_new_jobs()
            logger.info(
                f"[Step 1/4] Complete — {len(new_jobs)} new job(s) found ({time.time() - t0:.1f}s)"
            )

            if not new_jobs:
                logger.info("=== Cycle Complete — no new jobs to process ===")
                return

            logger.info(f"[Step 2/4] Scoring {len(new_jobs)} job(s)...")
            t0 = time.time()
            scored = self.matcher.score_batch(new_jobs)
            logger.info(
                f"[Step 2/4] Complete — scored {len(scored)} job(s) ({time.time() - t0:.1f}s)"
            )

            min_score = self.config.matching.min_score
            qualified = [(job, score) for job, score in scored if score >= min_score]
            logger.info(
                f"[Step 3/4] Filtering — {len(qualified)} of {len(scored)} job(s) above threshold ({min_score})"
            )

            if qualified and self.notifier.webhook_url:
                logger.info(
                    f"[Step 4/4] Sending up to {min(len(qualified), self.config.notifications.max_per_cycle)} notification(s)..."
                )
                t0 = time.time()
                sent = self.notifier.send_batch(qualified, self.config.notifications.max_per_cycle)
                logger.info(
                    f"[Step 4/4] Complete — sent {sent} notification(s) ({time.time() - t0:.1f}s)"
                )

                job_ids = []
                for job, _ in qualified[: self.config.notifications.max_per_cycle]:
                    row = self.db.conn.execute(
                        "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
                    ).fetchone()
                    if row:
                        job_ids.append(row["id"])
                self.db.mark_notified(job_ids)
            else:
                logger.info("[Step 4/4] Skipped — no qualified jobs or no webhook configured")

            logger.info(f"=== Cycle Complete ({time.time() - cycle_start:.1f}s total) ===")

        except Exception as e:
            logger.exception(f"Error in job check cycle: {e}")

    def send_digest(self):
        try:
            digest_start = time.time()
            logger.info("=== Daily Digest Started ===")

            logger.info("[Step 1/4] Loading digest window and score thresholds...")
            t0 = time.time()
            min_score = self.config.matching.min_score
            digest_min = 30
            logger.info(
                f"[Step 1/4] Complete — using score range {digest_min}-{min_score} ({time.time() - t0:.1f}s)"
            )

            logger.info("[Step 2/4] Querying recent unnotified jobs...")
            t0 = time.time()
            rows = self.db.get_recent_unnotified_jobs(
                hours=24, min_score=digest_min, max_score=min_score
            )
            logger.info(
                f"[Step 2/4] Complete — found {len(rows)} candidate job(s) ({time.time() - t0:.1f}s)"
            )

            if not rows:
                logger.info("=== Daily Digest Complete — no jobs to include ===")
                return

            logger.info(f"[Step 3/4] Building digest payload from {len(rows)} job(s)...")
            t0 = time.time()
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
                    salary_interval=row.get("salary_interval"),
                    job_type=row.get("job_type"),
                    is_remote=bool(row.get("is_remote")),
                    source=row.get("source", ""),
                    posted_at=row.get("posted_at"),
                )
                digest_jobs.append((job, row.get("score", 0)))
            logger.info(
                f"[Step 3/4] Complete — prepared {len(digest_jobs)} digest job(s) ({time.time() - t0:.1f}s)"
            )

            if self.notifier.webhook_url:
                logger.info("[Step 4/4] Sending daily digest notification...")
                t0 = time.time()
                success = self.notifier.send_daily_digest(digest_jobs)
                if success:
                    job_ids = [row["id"] for row in rows[:10]]
                    self.db.mark_notified(job_ids)
                    logger.info(
                        f"[Step 4/4] Complete — sent digest with {min(len(digest_jobs), 10)} job(s) ({time.time() - t0:.1f}s)"
                    )
                else:
                    logger.warning(
                        f"[Step 4/4] Failed — digest send unsuccessful ({time.time() - t0:.1f}s)"
                    )
            else:
                logger.info("[Step 4/4] Skipped — no webhook configured")

            logger.info(f"=== Daily Digest Complete ({time.time() - digest_start:.1f}s total) ===")

        except Exception as e:
            logger.exception(f"Error in daily digest: {e}")

    def refresh_titles(self):
        try:
            logger.info("Running daily AI title refresh...")
            new_titles = self.title_generator.refresh_titles()
            logger.info(f"AI title refresh complete: {len(new_titles)} title(s) generated")
        except Exception as e:
            logger.exception(f"Error in AI title refresh: {e}")
