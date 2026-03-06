import asyncio
import logging
from datetime import datetime, timezone

import discord
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from src.config import Config
from src.database import Database
from src.matcher import JobMatcher
from src.notifier import DiscordNotifier, _color_from_score, _format_date, _format_salary
from src.sources.base import JobListing
from src.sources.manager import JobSourceManager
from src.title_generator import TitleGenerator

logger = logging.getLogger(__name__)


class JobSearchBot(discord.Client):
    def __init__(
        self,
        config: Config,
        db: Database,
        source_manager: JobSourceManager,
        matcher: JobMatcher,
        title_generator: TitleGenerator | None = None,
    ):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.reactions = True

        super().__init__(intents=intents)
        self.config = config
        self.db = db
        self.source_manager = source_manager
        self.matcher = matcher
        self.title_generator = title_generator
        self.channel: discord.abc.Messageable | None = None
        self.scheduler = AsyncIOScheduler()
        self._scheduler_started = False
        self._helper_notifier = DiscordNotifier("", config, db)
        self._reaction_meanings = {
            "🤩": "excited_applied",
            "📩": "applied",
            "👀": "interested",
            "🚫": "bad_match",
        }

    async def on_ready(self):
        logger.info(f"Logged in as {self.user} (id={self.user.id})")
        if not self.config.discord_channel_id:
            logger.error("DISCORD_CHANNEL_ID is not set")
            return

        try:
            channel_id = int(self.config.discord_channel_id)
        except ValueError:
            logger.error(f"Invalid DISCORD_CHANNEL_ID: {self.config.discord_channel_id}")
            return

        self.channel = self.get_channel(channel_id)
        if self.channel is None:
            self.channel = await self.fetch_channel(channel_id)

        if not self._scheduler_started:
            self._start_scheduler()
            self._scheduler_started = True
            await self.run_cycle()

    def _start_scheduler(self):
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

        if self.title_generator:
            self.scheduler.add_job(
                self._refresh_titles,
                CronTrigger(hour=7, minute=0, timezone=tz),
                id="title_refresh",
                name="Daily AI Title Refresh",
            )

        logger.info("Bot scheduler started. Jobs scheduled:")
        for job in self.scheduler.get_jobs():
            logger.info(f"  - {job.name}: {job.trigger}")
        self.scheduler.start()

    async def send_job_alert(self, job: JobListing, score: float, job_db_id: int) -> bool:
        if self.channel is None:
            logger.warning("Discord channel is not available")
            return False

        location_val = job.location or ("🌐 Remote" if job.is_remote else "Not specified")
        embed = discord.Embed(
            title=f"🎯 {job.title}",
            url=job.url or None,
            color=_color_from_score(score),
            description=self._helper_notifier._generate_candidate_pitch(job),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="🏢 Company", value=job.company or "Not specified", inline=True)
        embed.add_field(name="📍 Location", value=location_val, inline=True)
        embed.add_field(name="💰 Salary", value=_format_salary(job), inline=True)
        embed.add_field(name="📋 Type", value=job.job_type or "Not specified", inline=True)
        embed.add_field(name="📊 Match Score", value=f"{score:.0f}/100", inline=True)
        embed.add_field(name="🔗 Apply via", value=job.apply_source or "Link", inline=True)
        embed.set_footer(text=f"Posted: {_format_date(job.posted_at)} | Found by JobSearch Bot")

        try:
            msg = await self.channel.send(embed=embed)
            for emoji in self._reaction_meanings:
                await msg.add_reaction(emoji)
            self.db.store_job_message(job_db_id, msg.id)
            return True
        except Exception as e:
            logger.error(f"Failed to send job alert for {job.external_id}: {e}")
            return False

    async def send_batch(self, scored_jobs: list[tuple[JobListing, float]], max_per_cycle: int = 10) -> int:
        sent = 0
        for job, score in reversed(scored_jobs[:max_per_cycle]):
            row = self.db.conn.execute(
                "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
            ).fetchone()
            if not row:
                logger.warning(f"No DB row found for external_id={job.external_id}")
                await asyncio.sleep(1)
                continue
            if await self.send_job_alert(job, score, row["id"]):
                sent += 1
            await asyncio.sleep(1)
        return sent

    async def send_daily_digest(self, jobs: list[tuple[JobListing, float]]) -> bool:
        if self.channel is None or not jobs:
            return False

        entries = []
        for job, score in jobs[:10]:
            company = job.company or "Unknown"
            entries.append(f"• **{job.title}** at {company} — {score:.0f}/100")

        embed = discord.Embed(
            title=f"📋 Daily Job Digest — {len(jobs)} jobs found",
            color=0x3498DB,
            description="\n".join(entries),
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_footer(text="JobSearch Bot — Daily Digest")

        try:
            await self.channel.send(embed=embed)
            return True
        except Exception as e:
            logger.error(f"Failed to send daily digest: {e}")
            return False

    async def send_test(self) -> bool:
        if self.channel is None:
            return False

        embed = discord.Embed(
            title="✅ JobSearch Bot — Webhook Test",
            color=0x2ECC71,
            description="Your Discord webhook is configured correctly! Job alerts will appear here.",
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Status", value="Connected", inline=True)
        embed.add_field(name="Bot", value="JobSearch Alert System", inline=True)

        embed.set_footer(text="Test message from JobSearch Bot")
        try:
            await self.channel.send(embed=embed)
            return True
        except Exception as e:
            logger.error(f"Failed to send test message: {e}")
            return False

    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        if self.user and payload.user_id == self.user.id:
            return

        emoji = str(payload.emoji)
        if emoji not in self._reaction_meanings:
            return

        job_id = self.db.get_job_id_by_message(payload.message_id)
        if not job_id:
            return

        self.db.store_reaction(
            job_id=job_id,
            message_id=payload.message_id,
            user_id=payload.user_id,
            emoji=emoji,
            reaction_type=self._reaction_meanings[emoji],
        )
        logger.info(f"Reaction recorded: {emoji} ({self._reaction_meanings[emoji]}) on job #{job_id}")

    async def run_cycle(self):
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

            if qualified:
                sent = await self.send_batch(qualified, self.config.notifications.max_per_cycle)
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

    async def send_digest(self):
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

            success = await self.send_daily_digest(digest_jobs)
            if success:
                job_ids = [row["id"] for row in rows[:10]]
                self.db.mark_notified(job_ids)
                logger.info(f"Sent daily digest with {min(len(digest_jobs), 10)} job(s)")
            else:
                logger.warning("Failed to send daily digest")
        except Exception as e:
            logger.exception(f"Error in daily digest: {e}")

    async def _refresh_titles(self):
        try:
            logger.info("Running daily AI title refresh...")
            new_titles = self.title_generator.refresh_titles()
            logger.info(f"AI title refresh complete: {len(new_titles)} title(s) generated")
        except Exception as e:
            logger.exception(f"Error in AI title refresh: {e}")
