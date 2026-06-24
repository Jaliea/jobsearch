import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any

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
        self.stream_channels: dict[str, discord.abc.Messageable] = {}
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

        await self._resolve_stream_channels()

        if not self._scheduler_started:
            self._start_scheduler()
            self._scheduler_started = True
            await self.run_cycle()
            await self._retry_unnotified()

    def _enabled_streams(self) -> list[Any]:
        return [
            stream
            for stream in getattr(self.config, "search_streams", [])
            if getattr(stream, "enabled", True)
        ]

    async def _resolve_stream_channels(self):
        self.stream_channels = {}
        for idx, stream in enumerate(self._enabled_streams()):
            stream_name = getattr(stream, "name", f"stream-{idx + 1}")
            channel_env = getattr(stream, "channel_env", "")
            channel_value = os.getenv(channel_env, "") if channel_env else ""
            if not channel_value:
                logger.warning(
                    f"Skipping search stream '{stream_name}' in bot mode: {channel_env or 'channel_env'} is not set"
                )
                continue
            try:
                channel_id = int(channel_value)
            except ValueError:
                logger.warning(f"Skipping search stream '{stream_name}': invalid {channel_env}={channel_value}")
                continue
            try:
                channel = self.get_channel(channel_id)
                if channel is None:
                    channel = await self.fetch_channel(channel_id)
            except Exception as e:
                logger.warning(f"Skipping search stream '{stream_name}': could not fetch channel {channel_id}: {e}")
                continue
            self.stream_channels[stream_name] = channel
            logger.info(f"Search stream '{stream_name}' will post to channel {channel_id}")

    def _start_scheduler(self):
        tz = self.config.schedule.timezone
        self.scheduler.add_job(
            self.run_cycle,
            CronTrigger(hour="12,18", minute=0, timezone=tz),
            id="job_checks",
            name="Scheduled Job Check",
        )

        self._schedule_streams()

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

    def _parse_check_time(self, check_time: str) -> tuple[int, int] | None:
        try:
            hour, minute = map(int, check_time.split(":", 1))
        except (TypeError, ValueError):
            return None
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        return hour, minute

    def _schedule_streams(self):
        tz = self.config.schedule.timezone
        for idx, stream in enumerate(self._enabled_streams()):
            stream_name = getattr(stream, "name", f"stream-{idx + 1}")
            channel = self.stream_channels.get(stream_name)
            if channel is None:
                continue
            check_times = getattr(stream, "check_times", []) or []
            for time_idx, check_time in enumerate(check_times):
                parsed = self._parse_check_time(check_time)
                if parsed is None:
                    logger.warning(f"Skipping invalid check time '{check_time}' for stream '{stream_name}'")
                    continue
                hour, minute = parsed
                self.scheduler.add_job(
                    self.run_stream_cycle,
                    CronTrigger(hour=hour, minute=minute, timezone=tz),
                    args=[stream, channel],
                    id=f"job_checks_stream_{idx}_{time_idx}",
                    name=f"Scheduled Job Check — {stream_name}",
                )

    async def send_job_alert(
        self,
        job: JobListing,
        score: float,
        job_db_id: int,
        target_channel: discord.abc.Messageable | None = None,
        stream_name: str | None = None,
    ) -> bool:
        channel = target_channel or self.channel
        if channel is None:
            logger.warning("Discord channel is not available")
            return False

        location_val = job.location or ("🌐 Remote" if job.is_remote else "Not specified")
        pitch = await asyncio.to_thread(self._helper_notifier._generate_candidate_pitch, job)
        embed = discord.Embed(
            title=f"🎯 {job.title}",
            url=job.url or None,
            color=_color_from_score(score),
            description=pitch,
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="🏢 Company", value=job.company or "Not specified", inline=True)
        embed.add_field(name="📍 Location", value=location_val, inline=True)
        embed.add_field(name="💰 Salary", value=_format_salary(job), inline=True)
        embed.add_field(name="📋 Type", value=job.job_type or "Not specified", inline=True)
        embed.add_field(name="📊 Match Score", value=f"{score:.0f}/100", inline=True)
        embed.add_field(name="🔗 Apply via", value=job.apply_source or "Link", inline=True)
        footer = f"Posted: {_format_date(job.posted_at)} | Found by JobSearch Bot"
        if stream_name:
            footer = f"{footer} | {stream_name}"
        embed.set_footer(text=footer)

        try:
            msg = await channel.send(embed=embed)
            for emoji in self._reaction_meanings:
                await msg.add_reaction(emoji)
            self.db.store_job_message(job_db_id, msg.id)
            return True
        except Exception as e:
            logger.error(f"Failed to send job alert for {job.external_id}: {e}")
            return False

    async def send_batch(
        self,
        scored_jobs: list[tuple[JobListing, float]],
        target_channel: discord.abc.Messageable | None = None,
        stream_name: str | None = None,
    ) -> int:
        sent = 0
        for job, score in reversed(scored_jobs):
            row = self.db.conn.execute(
                "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
            ).fetchone()
            if not row:
                logger.warning(f"No DB row found for external_id={job.external_id}")
                await asyncio.sleep(1)
                continue
            if await self.send_job_alert(
                job,
                score,
                row["id"],
                target_channel=target_channel,
                stream_name=stream_name,
            ):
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

    async def on_message(self, message: discord.Message):
        if message.author == self.user:
            return

        content = message.content.strip()
        if content == "!jobs":
            await self.cmd_jobs(message)
        elif content == "!retry":
            await self.cmd_retry(message)

    async def cmd_jobs(self, message: discord.Message):
        min_score = self.config.matching.min_score
        total_jobs = self.db.conn.execute("SELECT COUNT(*) AS c FROM jobs").fetchone()["c"]
        threshold_counts = self.db.conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN notified = 1 THEN 1 ELSE 0 END) AS notified_count,
                SUM(CASE WHEN notified = 0 THEN 1 ELSE 0 END) AS unnotified_count
            FROM jobs
            WHERE score >= ?
            """,
            (min_score,),
        ).fetchone()
        top_rows = self.db.conn.execute(
            """
            SELECT score, title, company, notified
            FROM jobs
            ORDER BY score DESC
            LIMIT 20
            """
        ).fetchall()

        above_total = threshold_counts["total"] or 0
        notified_count = threshold_counts["notified_count"] or 0
        unnotified_count = threshold_counts["unnotified_count"] or 0

        lines: list[str] = []
        truncated = False
        max_description_len = 4096
        for row in top_rows:
            status = "✓" if row["notified"] else "✗"
            score = int(round(row["score"] or 0))
            title = (row["title"] or "Untitled").strip()
            company = (row["company"] or "Unknown").strip()
            line = f"{status}  {score:>3}  {title} at {company}"
            candidate = "\n".join(lines + [line])
            if len(candidate) > max_description_len - 4:
                truncated = True
                break
            lines.append(line)
        if truncated:
            lines.append("...")

        description = "\n".join(lines) if lines else "No jobs found."
        embed = discord.Embed(
            title="📊 Job Database Summary",
            color=0x3498DB,
            description=description,
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Total Jobs", value=str(total_jobs), inline=False)
        embed.add_field(
            name=f"Above Threshold (≥{min_score:.0f})",
            value=str(above_total),
            inline=False,
        )
        embed.add_field(
            name="Notified",
            value=f"{notified_count} ✓ | {unnotified_count} ✗",
            inline=False,
        )
        if unnotified_count > 0:
            embed.set_footer(
                text=f"Use !retry to send notifications for {unnotified_count} unnotified jobs"
            )

        await message.channel.send(embed=embed)

    async def cmd_retry(self, message: discord.Message):
        total, sent = await self._retry_unnotified(channel=message.channel, announce=True)
        if total == 0:
            await message.channel.send("✅ No unnotified jobs above threshold — nothing to retry.")
            return
        await message.channel.send(f"✅ Retry complete — sent {sent}/{total} notification(s)")

    async def _retry_unnotified(
        self,
        channel: discord.abc.Messageable | None = None,
        announce: bool = False,
    ) -> tuple[int, int]:
        min_score = self.config.matching.min_score
        rows = self.db.conn.execute(
            """
            SELECT * FROM jobs
            WHERE score >= ?
              AND notified = 0
              AND COALESCE(search_stream, 'main') = 'main'
            ORDER BY score DESC
            """,
            (min_score,),
        ).fetchall()

        if not rows:
            return 0, 0

        if announce and channel is not None:
            await channel.send(f"🔄 Retrying {len(rows)} unnotified job(s)...")

        sent = 0
        job_ids: list[int] = []
        for row in rows:
            job = JobListing(
                external_id=row["external_id"],
                title=row["title"],
                company=row["company"],
                location=row["location"],
                url=row["url"],
                description=row["description"] or "",
                salary_min=row["salary_min"],
                salary_max=row["salary_max"],
                salary_currency=row["salary_currency"] or "CAD",
                job_type=row["job_type"],
                is_remote=bool(row["is_remote"]),
                source=row["source"] or "",
                posted_at=row["posted_at"],
            )
            score = row["score"]
            if await self.send_job_alert(job, score, row["id"]):
                sent += 1
                job_ids.append(row["id"])
            await asyncio.sleep(1)

        self.db.mark_notified(job_ids)
        return len(rows), sent

    async def run_cycle(self):
        try:
            logger.info("Starting job check cycle...")
            new_jobs = await asyncio.to_thread(self.source_manager.fetch_new_jobs)
            logger.info(f"Found {len(new_jobs)} new job(s)")

            if not new_jobs:
                return

            scored = await asyncio.to_thread(self.matcher.score_batch, new_jobs)
            min_score = self.config.matching.min_score
            qualified = [(job, score) for job, score in scored if score >= min_score]
            logger.info(f"{len(qualified)} job(s) above threshold ({min_score})")

            if qualified:
                sent = await self.send_batch(qualified)
                logger.info(f"Sent {sent} Discord notification(s)")

                job_ids = []
                for job, _ in qualified:
                    row = self.db.conn.execute(
                        "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
                    ).fetchone()
                    if row:
                        job_ids.append(row["id"])
                self.db.mark_notified(job_ids)
        except Exception as e:
            logger.exception(f"Error in job check cycle: {e}")

    async def run_stream_cycle(self, stream: Any, target_channel: discord.abc.Messageable):
        stream_name = getattr(stream, "name", "unnamed stream")
        try:
            logger.info(f"Starting job check cycle for stream '{stream_name}'...")
            new_jobs = await asyncio.to_thread(self.source_manager.fetch_new_jobs, stream=stream)
            logger.info(f"Found {len(new_jobs)} new job(s) for stream '{stream_name}'")

            if not new_jobs:
                return

            scored = await asyncio.to_thread(self.matcher.score_batch, new_jobs)
            min_score = self.config.matching.min_score
            qualified = [(job, score) for job, score in scored if score >= min_score]
            logger.info(f"{len(qualified)} job(s) above threshold ({min_score}) for stream '{stream_name}'")

            if qualified:
                sent = await self.send_batch(
                    qualified,
                    target_channel=target_channel,
                    stream_name=stream_name,
                )
                logger.info(f"Sent {sent} Discord notification(s) for stream '{stream_name}'")

                job_ids = []
                for job, _ in qualified:
                    row = self.db.conn.execute(
                        "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
                    ).fetchone()
                    if row:
                        job_ids.append(row["id"])
                self.db.mark_notified(job_ids)
        except Exception as e:
            logger.exception(f"Error in job check cycle for stream '{stream_name}': {e}")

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
                    salary_interval=row.get("salary_interval"),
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
            new_titles = await asyncio.to_thread(self.title_generator.refresh_titles)
            logger.info(f"AI title refresh complete: {len(new_titles)} title(s) generated")
        except Exception as e:
            logger.exception(f"Error in AI title refresh: {e}")
