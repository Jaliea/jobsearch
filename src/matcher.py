import re
import logging
from datetime import datetime, timezone

from src.sources.base import JobListing
from src.database import Database
from src.config import Config
from src.utils import extract_keywords

logger = logging.getLogger(__name__)

TITLE_NORMALIZATIONS = {
    "coord.": "coordinator",
    "mgmt": "management",
    "assoc.": "associate",
    "sr.": "senior",
    "jr.": "junior",
    "mgr": "manager",
    "admin": "administration",
    "dev": "developer",
    "eng": "engineer",
}


def _normalize_title(title: str) -> str:
    t = title.lower().strip()
    for abbr, full in TITLE_NORMALIZATIONS.items():
        t = t.replace(abbr, full)
    return t


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"\b[a-z]{2,}\b", text.lower()))


class JobMatcher:
    def __init__(self, db: Database, config: Config):
        self.db = db
        self.config = config
        self.profile = db.get_profile()
        self._profile_keywords: list[str] | None = None

    def _get_profile_keywords(self) -> list[str]:
        if self._profile_keywords is None:
            self._profile_keywords = extract_keywords(self.profile.get("resume_text", ""), top_n=50)
        return self._profile_keywords

    def _title_score(self, job: JobListing) -> float:
        job_title_norm = _normalize_title(job.title)
        target_titles = [_normalize_title(t) for t in self.config.search.titles]
        profile_titles = [_normalize_title(t) for t in self.profile.get("target_titles", [])]
        all_targets = target_titles + profile_titles

        if not all_targets:
            return 0.0

        best = 0.0
        for target in all_targets:
            if target in job_title_norm or job_title_norm in target:
                best = max(best, 40.0)
                break

            target_tokens = _tokenize(target)
            job_tokens = _tokenize(job_title_norm)
            if target_tokens and job_tokens:
                overlap = len(target_tokens & job_tokens)
                ratio = overlap / len(target_tokens)
                best = max(best, ratio * 40.0)

        return best

    def _skills_score(self, job: JobListing) -> float:
        skills = self.profile.get("skills", [])
        interests = self.profile.get("interests", [])
        all_terms = [s.lower() for s in skills + interests]

        if not all_terms:
            keywords = [k.lower() for k in getattr(self.config.search, "keywords", [])]
            all_terms = keywords

        if not all_terms:
            return 0.0

        desc_lower = job.description.lower()
        matched = 0
        for term in all_terms:
            pattern = r"\b" + re.escape(term) + r"\b"
            if re.search(pattern, desc_lower):
                matched += 1

        return (matched / len(all_terms)) * 30.0

    def _description_relevance_score(self, job: JobListing) -> float:
        profile_kw = self._get_profile_keywords()
        if not profile_kw:
            return 0.0

        desc_tokens = _tokenize(job.description)
        if not desc_tokens:
            return 0.0

        matched = sum(1 for kw in profile_kw if kw in desc_tokens)
        return (matched / len(profile_kw)) * 20.0

    def _recency_score(self, job: JobListing) -> float:
        if job.posted_at is None:
            return 5.0

        try:
            posted = datetime.fromisoformat(job.posted_at.replace("Z", "+00:00"))
            if posted.tzinfo is None:
                posted = posted.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            days = (now - posted).total_seconds() / 86400
        except (ValueError, TypeError):
            return 5.0

        if days <= 1:
            return 10.0
        elif days <= 3:
            return 7.0
        elif days <= 7:
            return 4.0
        return 0.0

    def _ai_score(self, job: JobListing) -> float | None:
        if not self.config.has_openai():
            return None

        try:
            from openai import OpenAI
            client = OpenAI(api_key=self.config.openai_api_key)

            skills = ", ".join(self.profile.get("skills", [])[:20])
            interests = ", ".join(self.profile.get("interests", [])[:10])
            experience = self.profile.get("experience_summary", "")[:500]

            prompt = (
                "Rate 0-100 how well this job matches the candidate profile.\n"
                f"Job: {job.title} at {job.company} - {job.description[:500]}\n"
                f"Candidate skills: {skills}\n"
                f"Candidate interests: {interests}\n"
                f"Candidate experience: {experience}\n"
                "Reply with ONLY a number 0-100."
            )

            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=10,
                temperature=0,
            )
            text = response.choices[0].message.content.strip()
            val = float(re.search(r"\d+", text).group())
            return max(0.0, min(100.0, val))
        except Exception as e:
            logger.warning(f"AI scoring failed: {e}")
            return None

    def score(self, job: JobListing) -> float:
        keyword_score = (
            self._title_score(job)
            + self._skills_score(job)
            + self._description_relevance_score(job)
            + self._recency_score(job)
        )

        if self.config.has_openai():
            ai = self._ai_score(job)
            if ai is not None:
                ai_weight = getattr(self.config.matching, "ai_weight", 0.6)
                kw_weight = getattr(self.config.matching, "keyword_weight", 0.4)
                return ai * ai_weight + keyword_score * kw_weight

        return keyword_score

    def score_batch(self, jobs: list[JobListing]) -> list[tuple[JobListing, float]]:
        self.profile = self.db.get_profile()
        self._profile_keywords = None

        scored = []
        for job in jobs:
            s = self.score(job)
            scored.append((job, s))
            try:
                row = self.db.conn.execute(
                    "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
                ).fetchone()
                if row:
                    self.db.update_job_score(row["id"], s)
            except Exception:
                pass

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored
