import logging
import time
import requests
from datetime import datetime, timezone

from src.sources.base import JobListing
from src.config import Config
from src.database import Database

logger = logging.getLogger(__name__)


def _color_from_score(score: float) -> int:
    if score >= 80:
        return 0x2ECC71
    elif score >= 60:
        return 0xF1C40F
    else:
        return 0xE67E22


def _format_salary(job: JobListing) -> str:
    currency = job.salary_currency or "CAD"
    interval = getattr(job, "salary_interval", None)
    suffix_map = {
        "hourly": "/hr",
        "monthly": "/mo",
        "weekly": "/wk",
        "yearly": "/yr",
    }
    suffix = suffix_map.get(interval, "")
    if job.salary_min and job.salary_max:
        return f"${job.salary_min:,.0f} - ${job.salary_max:,.0f}{suffix} {currency}"
    elif job.salary_min:
        return f"From ${job.salary_min:,.0f}{suffix} {currency}"
    elif job.salary_max:
        return f"Up to ${job.salary_max:,.0f}{suffix} {currency}"
    return "Not listed"


def _format_date(posted_at: str | None) -> str:
    if not posted_at:
        return "Unknown"
    try:
        dt = datetime.fromisoformat(posted_at.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except (ValueError, TypeError):
        return posted_at[:10] if len(posted_at) >= 10 else posted_at


def _truncate(text: str, length: int = 300) -> str:
    if not text:
        return "No description available."
    text = text.replace("\n", " ").strip()
    if len(text) <= length:
        return text
    return text[:length].rsplit(" ", 1)[0] + "..."


class DiscordNotifier:
    def __init__(self, webhook_url: str, config: Config, db: Database):
        self.webhook_url = webhook_url
        self.config = config
        self.db = db

    def _generate_candidate_pitch(self, job: JobListing) -> str:
        """Generate a concise role summary plus fit note. Falls back to truncated description."""
        if not self.config.has_gemini():
            return _truncate(job.description, 300)

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.config.gemini_api_key)

            profile = self.db.get_profile()
            skills = ", ".join(profile.get("skills", [])[:20])
            experience = profile.get("experience_summary", "")[:500]
            resume_snippet = profile.get("resume_text", "")[:800]

            candidate_context = ""
            if experience:
                candidate_context = f"Experience: {experience}"
            elif resume_snippet:
                candidate_context = f"Resume excerpt: {resume_snippet}"
            else:
                about_summary = getattr(self.config, 'about', None)
                about_text = getattr(about_summary, 'summary', '') if about_summary else ''
                candidate_context = f"About: {about_text}" if about_text else "No candidate background provided."

            prompt = (
                "Based on the job posting and candidate profile below, write a concise Discord alert "
                "description that helps the candidate decide whether to click the posting.\n\n"
                "Format:\n"
                "1. First sentence: summarize what the role does in plain language, including the "
                "main function/team or responsibilities when available.\n"
                "2. Optional second sentence: explain why this candidate could be a good fit using "
                "specific matching experience or skills.\n\n"
                "Do NOT write a generic hype pitch. Do NOT use first person. Keep it under 320 characters.\n\n"
                f"Job: {job.title} at {job.company}\n"
                f"Description: {job.description[:800]}\n\n"
                f"Candidate skills: {skills}\n"
                f"{candidate_context}\n"
            )

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    thinking_config=types.ThinkingConfig(thinking_budget=0)
                ),
            )
            pitch = response.text.strip()

            if len(pitch) > 350:
                pitch = pitch[:350].rsplit(" ", 1)[0] + "..."

            return pitch
        except Exception as e:
            logger.warning(f"AI pitch generation failed: {e}")
            return _truncate(job.description, 300)

    def _post(self, payload: dict) -> bool:
        if not self.webhook_url:
            logger.warning("No Discord webhook URL configured")
            return False

        try:
            resp = requests.post(self.webhook_url, json=payload, timeout=15)
            if resp.status_code == 429:
                retry_after = resp.json().get("retry_after", 5)
                logger.warning(f"Discord rate limited, waiting {retry_after}s")
                time.sleep(retry_after)
                resp = requests.post(self.webhook_url, json=payload, timeout=15)
            resp.raise_for_status()
            return True
        except requests.RequestException as e:
            logger.error(f"Discord webhook error: {e}")
            return False

    def send_job_alert(self, job: JobListing, score: float, stream_name: str | None = None) -> bool:
        location_val = job.location or ("\U0001F310 Remote" if job.is_remote else "Not specified")
        footer = f"Posted: {_format_date(job.posted_at)} | Found by JobSearch Bot"
        if stream_name:
            footer = f"{footer} | {stream_name}"

        embed = {
            "title": f"\U0001F3AF {job.title}",
            "url": job.url or "",
            "color": _color_from_score(score),
            "fields": [
                {"name": "\U0001F3E2 Company", "value": job.company or "Not specified", "inline": True},
                {"name": "\U0001F4CD Location", "value": location_val, "inline": True},
                {"name": "\U0001F4B0 Salary", "value": _format_salary(job), "inline": True},
                {"name": "\U0001F4CB Type", "value": job.job_type or "Not specified", "inline": True},
                {"name": "\U0001F4CA Match Score", "value": f"{score:.0f}/100", "inline": True},
                {"name": "\U0001F517 Apply via", "value": job.apply_source or "Link", "inline": True},
            ],
            "description": self._generate_candidate_pitch(job),
            "footer": {"text": footer},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        payload = {"embeds": [embed]}
        return self._post(payload)

    def send_batch(self, scored_jobs: list[tuple[JobListing, float]], stream_name: str | None = None) -> list[str]:
        to_send = list(reversed(scored_jobs))
        sent_ids: list[str] = []
        for i, (job, score) in enumerate(to_send, 1):
            logger.info(f"  Sending notification {i}/{len(to_send)}: {job.title} (score: {score:.0f})")
            if self.send_job_alert(job, score, stream_name=stream_name):
                sent_ids.append(job.external_id)
            time.sleep(1)
        return sent_ids

    def send_daily_digest(self, jobs: list[tuple[JobListing, float]]) -> bool:
        if not jobs:
            return False

        entries = []
        for job, score in jobs[:10]:
            company = job.company or "Unknown"
            entries.append(f"• **{job.title}** at {company} — {score:.0f}/100")

        description = "\n".join(entries)

        embed = {
            "title": f"\U0001F4CB Daily Job Digest \u2014 {len(jobs)} jobs found",
            "color": 0x3498DB,
            "description": description,
            "footer": {"text": "JobSearch Bot — Daily Digest"},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        payload = {"embeds": [embed]}
        return self._post(payload)

    def send_test(self) -> bool:
        embed = {
            "title": "\u2705 JobSearch Bot — Webhook Test",
            "color": 0x2ECC71,
            "description": "Your Discord webhook is configured correctly! Job alerts will appear here.",
            "fields": [
                {"name": "Status", "value": "Connected", "inline": True},
                {"name": "Bot", "value": "JobSearch Alert System", "inline": True},
            ],
            "footer": {"text": "Test message from JobSearch Bot"},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        payload = {"embeds": [embed]}
        return self._post(payload)
