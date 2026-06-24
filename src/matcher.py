import re
import time
import random
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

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

# Markers for transient Gemini API failures worth retrying (rate limits / 5xx).
# Parallel scoring raises burst rate, so a brief backoff keeps AI signals from
# silently degrading to keyword-only scoring and diverging the ranking.
_TRANSIENT_ERROR_MARKERS = (
    "429", "resource_exhausted", "rate limit", "quota",
    "500", "502", "503", "504", "unavailable", "deadline", "timeout", "overloaded",
)


def _is_transient_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(marker in msg for marker in _TRANSIENT_ERROR_MARKERS)


_REACTION_WEIGHTS = {
    "excited_applied": 1.0,
    "applied": 0.3,
    "interested": 0.2,
    "bad_match": -0.5,
}


def _normalize_title(title: str) -> str:
    t = title.lower().strip()
    for abbr, full in TITLE_NORMALIZATIONS.items():
        t = t.replace(abbr, full)
    return t


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"\b[a-z]{2,}\b", text.lower()))


def _contains_phrase(text: str, phrase: str) -> bool:
    pattern = r"\b" + re.escape(phrase.lower()).replace(r"\ ", r"\s+") + r"\b"
    return re.search(pattern, text.lower()) is not None


class JobMatcher:
    def __init__(self, db: Database, config: Config):
        self.db = db
        self.config = config
        self.profile = db.get_profile()
        self._profile_keywords: list[str] | None = None
        self._feedback_profiles: tuple[dict[str, float], dict[str, float], dict[str, float]] | None = None
        # Thread-local Gemini clients: score_batch() scores jobs concurrently, so
        # each worker thread gets its own client instance and never shares client
        # state across threads. This avoids any reliance on the SDK's concurrent
        # request thread-safety while still reusing a client within each thread.
        self._genai_local = threading.local()

    def _get_genai_client(self):
        """Return a Gemini client unique to the calling thread (built once per thread)."""
        client = getattr(self._genai_local, "client", None)
        if client is None:
            from google import genai

            client = genai.Client(api_key=self.config.gemini_api_key)
            self._genai_local.client = client
        return client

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
                best = max(best, 30.0)
                break

            target_tokens = _tokenize(target)
            job_tokens = _tokenize(job_title_norm)
            if target_tokens and job_tokens:
                overlap = len(target_tokens & job_tokens)
                ratio = overlap / len(target_tokens)
                best = max(best, ratio * 30.0)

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

        return min(matched / 10.0, 1.0) * 25.0

    def _description_relevance_score(self, job: JobListing) -> float:
        profile_kw = self._get_profile_keywords()
        if not profile_kw:
            return 0.0

        desc_tokens = _tokenize(job.description)
        if not desc_tokens:
            return 0.0

        matched = sum(1 for kw in profile_kw if kw in desc_tokens)
        return (matched / len(profile_kw)) * 20.0

    def _industry_score(self, job: JobListing) -> float:
        """Score based on whether the job is in a preferred industry."""
        preferred = getattr(self.config.matching, 'preferred_industries', [])
        if not preferred:
            return 0.0

        searchable = ""
        if job.company:
            searchable += job.company.lower() + " "
        if job.description:
            searchable += job.description[:1500].lower()

        matched = 0
        for term in preferred:
            if _contains_phrase(searchable, term):
                matched += 1

        if matched >= 3:
            return 25.0
        elif matched == 2:
            return 20.0
        elif matched == 1:
            return 15.0
        return 0.0

    def _title_focus_adjustment(self, job: JobListing) -> float:
        title = job.title or ""
        if not title:
            return 0.0

        adjustment = 0.0
        focus_keywords = getattr(self.config.matching, "title_focus_keywords", [])
        penalty_keywords = getattr(self.config.matching, "title_penalty_keywords", [])
        exempt_context_keywords = getattr(
            self.config.matching, "title_penalty_exempt_context_keywords", []
        )

        if any(_contains_phrase(title, term) for term in focus_keywords):
            adjustment += 6.0

        has_penalty_keyword = any(_contains_phrase(title, term) for term in penalty_keywords)
        searchable_context = " ".join(
            part for part in [job.title, job.company, job.description] if part
        )
        has_exempt_context = any(
            _contains_phrase(searchable_context, term) for term in exempt_context_keywords
        )

        if has_penalty_keyword and not has_exempt_context:
            adjustment -= 12.0

        return adjustment

    def _build_feedback_profiles(
        self, signals: list[dict] | None = None
    ) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
        """Build weighted token profiles from reaction history.

        Returns (title_prefs, company_prefs, keyword_prefs) where each is
        a dict mapping token -> cumulative weighted score.
        """
        if signals is None:
            signals = self.db.get_feedback_signals()
        if not signals:
            return {}, {}, {}

        title_prefs: dict[str, float] = {}
        company_prefs: dict[str, float] = {}
        keyword_prefs: dict[str, float] = {}

        for sig in signals:
            weight = _REACTION_WEIGHTS.get(sig["reaction_type"], 0)
            if weight == 0:
                continue

            if sig["title"]:
                for token in _tokenize(sig["title"]):
                    title_prefs[token] = title_prefs.get(token, 0) + weight

            if sig["company"]:
                company = sig["company"].lower().strip()
                company_prefs[company] = company_prefs.get(company, 0) + weight

            if sig["description"]:
                for token in _tokenize(sig["description"][:500]):
                    keyword_prefs[token] = keyword_prefs.get(token, 0) + weight

        return title_prefs, company_prefs, keyword_prefs

    def _feedback_score(self, job: JobListing) -> float:
        """Score adjustment based on similarity to previously reacted jobs."""
        if self._feedback_profiles is None:
            self._feedback_profiles = self._build_feedback_profiles()

        title_prefs, company_prefs, keyword_prefs = self._feedback_profiles
        if not title_prefs and not company_prefs and not keyword_prefs:
            return 0.0

        adjustment = 0.0

        if job.title and title_prefs:
            for token in _tokenize(job.title):
                if token in title_prefs:
                    adjustment += title_prefs[token] * 0.4

        if job.company and company_prefs:
            company = job.company.lower().strip()
            if company in company_prefs:
                adjustment += company_prefs[company] * 0.3

        if job.description and keyword_prefs:
            keywords = _tokenize(job.description[:500])
            overlap_score = sum(keyword_prefs.get(token, 0) for token in keywords)
            if keywords:
                adjustment += (overlap_score / len(keywords)) * 0.3

        max_boost = getattr(self.config.matching, "max_feedback_boost", 10)
        return max(-max_boost, min(max_boost, adjustment))

    def _ai_score(self, job: JobListing) -> float | None:
        if not self.config.has_gemini():
            return None

        try:
            from google.genai import types

            client = self._get_genai_client()

            skills = ", ".join(self.profile.get("skills", [])[:20])
            interests = ", ".join(self.profile.get("interests", [])[:10])
            experience = self.profile.get("experience_summary", "")[:500]
            resume_snippet = self.profile.get("resume_text", "")[:600]

            preferred_industries = getattr(self.config.matching, 'preferred_industries', [])
            industries_str = ", ".join(preferred_industries[:10]) if preferred_industries else "tech, gaming, education, fashion"

            candidate_context = ""
            if experience:
                candidate_context = f"Experience: {experience}"
            elif resume_snippet:
                candidate_context = f"Resume excerpt: {resume_snippet}"
            else:
                candidate_context = "Recent graduate with coordination, operations, and event planning experience."

            about_summary = getattr(self.config, 'about', None)
            about_text = getattr(about_summary, 'summary', '') if about_summary else ''

            prompt = (
                "Evaluate how well this job matches the candidate. Consider TWO dimensions:\n"
                "1. DESIRE: How much would this candidate WANT this role? "
                "(role type is the #1 priority, then industry/company context, then culture)\n"
                "2. CAPABILITY: How qualified is this candidate? "
                "(skills overlap, experience level, tools they know)\n"
                "\n"
                f"Job: {job.title} at {job.company}\n"
                f"Description: {job.description[:800]}\n"
                "\n"
                f"{f'Candidate: {about_text}' + chr(10) if about_text else ''}"
                f"Skills: {skills}\n"
                f"Interests: {interests}\n"
                f"{candidate_context}\n"
                f"Target industries/context (secondary to role type): {industries_str}\n"
                "\n"
                "Current search preferences:\n"
                "- Primary target: entry-level/new-grad project management, program coordination, "
                "product operations, business operations, implementation, learning operations, "
                "and research operations roles.\n"
                "- Student advising/services can be a good match only when the department/domain is "
                "familiar: UBC, Cognitive Systems, Computer Science, HCI, product management, "
                "science, research, AI, technology, or closely related academic/product domains.\n"
                "- People Ops, HR, recruiting, and talent roles can be a good match only when the "
                "company is clearly AI-native, AI-first, product-led, or building AI/automation products.\n"
                "- Intermediate, mid-level, senior, lead, director, VP, and head-level roles should score "
                "0-39 even if the industry is attractive.\n"
                "- Generic admin, admissions/enrollment, non-AI HR/recruiting, marketing, retail, sales, "
                "camp/youth, and one-off event staffing roles should score lower unless they clearly "
                "include meaningful PM/operations ownership in one of the preferred contexts.\n"
                "\n"
                "Scoring guide:\n"
                "90-100: Primary target role + preferred context/industry + candidate is qualified\n"
                "75-89: Strong PM/ops/product/program fit, or an allowed HR/student-services exception with strong context\n"
                "60-74: Some alignment but weaker context, generic coordination, or partial skills fit\n"
                "40-59: Adjacent but not targeted, weak context, or likely noisy\n"
                "0-39: Intermediate/senior or poor fit\n"
                "\n"
                "Reply with ONLY a number 0-100."
            )

            max_attempts = max(1, int(getattr(self.config.matching, "ai_max_retries", 3)))
            last_exc: Exception | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    response = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            thinking_config=types.ThinkingConfig(thinking_budget=0)
                        ),
                    )
                    text = response.text.strip()
                    val = float(re.search(r"\d+", text).group())
                    return max(0.0, min(100.0, val))
                except Exception as e:
                    last_exc = e
                    if attempt < max_attempts and _is_transient_error(e):
                        # Exponential backoff with jitter so retries don't all
                        # fire simultaneously across the worker pool.
                        backoff = (2 ** (attempt - 1)) + random.uniform(0, 0.5)
                        logger.warning(
                            f"AI scoring transient error (attempt {attempt}/{max_attempts}), "
                            f"retrying in {backoff:.1f}s: {e}"
                        )
                        time.sleep(backoff)
                        continue
                    break
            logger.warning(f"AI scoring failed: {last_exc}")
            return None
        except Exception as e:
            logger.warning(f"AI scoring failed: {e}")
            return None

    def score(self, job: JobListing) -> float:
        keyword_score = (
            self._title_score(job)
            + self._industry_score(job)
            + self._skills_score(job)
            + self._description_relevance_score(job)
            + self._title_focus_adjustment(job)
        )

        if self.config.has_gemini():
            ai = self._ai_score(job)
            if ai is not None:
                ai_weight = getattr(self.config.matching, "ai_weight", 0.6)
                kw_weight = getattr(self.config.matching, "keyword_weight", 0.4)
                base = ai * ai_weight + keyword_score * kw_weight
                return max(0.0, min(100.0, base + self._feedback_score(job)))

        return max(0.0, min(100.0, keyword_score + self._feedback_score(job)))

    def score_batch(self, jobs: list[JobListing]) -> list[tuple[JobListing, float]]:
        self.profile = self.db.get_profile()
        self._profile_keywords = None
        feedback_signals = self.db.get_feedback_signals()
        self._feedback_profiles = self._build_feedback_profiles(feedback_signals)
        # Pre-populate the cached profile keywords so parallel workers don't race
        # on the lazy initialization inside _description_relevance_score.
        self._get_profile_keywords()
        logger.info(f"Feedback profiles loaded: {len(feedback_signals)} reaction(s) from history")
        use_ai = self.config.has_gemini()
        logger.info(f"Scoring {len(jobs)} job(s) ({'AI + keyword' if use_ai else 'keyword only'})...")

        # AI scoring is network-bound (one Gemini call per job), so scoring runs
        # concurrently. Keyword-only scoring is pure CPU and gains nothing from
        # threads, so it stays serial. score() only reads shared state here;
        # all DB writes happen afterwards on this thread, keeping SQLite single-threaded.
        workers = max(1, int(getattr(self.config.matching, "score_workers", 8)))
        if use_ai and workers > 1 and len(jobs) > 1:
            workers = min(workers, len(jobs))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                results = list(executor.map(self.score, jobs))
            scored = list(zip(jobs, results))
            logger.info(f"  Scored {len(jobs)}/{len(jobs)} (parallel, {workers} workers)")
        else:
            scored = []
            for i, job in enumerate(jobs, 1):
                s = self.score(job)
                scored.append((job, s))
                if i % 5 == 0 or i == len(jobs):
                    logger.info(f"  Scored {i}/{len(jobs)} — latest: {job.title} ({s:.0f})")

        for job, s in scored:
            try:
                row = self.db.conn.execute(
                    "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
                ).fetchone()
                if row:
                    self.db.update_job_score(row["id"], s)
            except Exception:
                pass

        scored.sort(key=lambda x: x[1], reverse=True)
        if scored:
            scores = [s for _, s in scored]
            logger.info(
                f"  Score range: {min(scores):.0f} - {max(scores):.0f} (avg {sum(scores) / len(scores):.0f})"
            )
        return scored
