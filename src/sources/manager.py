import logging
import re
from datetime import datetime, timezone

from src.sources.base import JobListing
from src.sources.jsearch import JSearchSource
from src.sources.adzuna import AdzunaSource
from src.sources.jobspy_source import JobSpySource

logger = logging.getLogger(__name__)


def _exceeds_experience(description: str, max_years: int) -> bool:
    """Check if a job description requires more than max_years of experience."""
    desc_lower = description.lower()

    # Match patterns like: "5+ years", "5-7 years", "5 years", "five years"
    # Also handles: "minimum 5 years", "at least 5 years", "5 years' experience"
    word_to_num = {
        'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
        'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
    }

    # Numeric patterns: "5+ years", "5-7 years", "5 to 7 years", "5 years"
    numeric_pattern = r'(\d+)\s*(?:\+|[-–]?\s*\d*)\s*years?\b'
    for match in re.finditer(numeric_pattern, desc_lower):
        years = int(match.group(1))
        # Check if this is in an experience context (within 50 chars)
        start = max(0, match.start() - 50)
        context = desc_lower[start:match.end() + 30]
        experience_words = ['experience', 'professional', 'working', 'relevant', 'related', 'minimum', 'at least', 'required']
        if any(word in context for word in experience_words):
            if years > max_years:
                return True

    # Word patterns: "five years of experience"
    for word, num in word_to_num.items():
        if num > max_years:
            pattern = rf'\b{word}\s*(?:\(\d+\))?\s*years?\b'
            for match in re.finditer(pattern, desc_lower):
                start = max(0, match.start() - 50)
                context = desc_lower[start:match.end() + 30]
                experience_words = ['experience', 'professional', 'working', 'relevant', 'related', 'minimum', 'at least', 'required']
                if any(word in context for word in experience_words):
                    return True

    return False


class JobSourceManager:
    def __init__(self, config, db):
        self.config = config
        self.db = db
        self.sources = []

        jsearch = JSearchSource(config)
        if jsearch.is_available():
            self.sources.append(jsearch)
            logger.info("JSearch source enabled")
        else:
            logger.info("JSearch source skipped (no API key)")

        adzuna = AdzunaSource(config)
        if adzuna.is_available():
            self.sources.append(adzuna)
            logger.info("Adzuna source enabled")
        else:
            logger.info("Adzuna source skipped (no API key)")

        jobspy = JobSpySource(config)
        if jobspy.is_available():
            self.sources.append(jobspy)
            logger.info(f"JobSpy source enabled (sites: {jobspy.enabled_sites})")
        else:
            logger.info("JobSpy source skipped (no sites enabled or dependency missing)")
            
    def _is_blacklisted(self, job: JobListing) -> bool:
        """Check if a job's URL, title, company, or description matches blacklisted patterns."""
        blacklist = getattr(self.config, 'blacklist', None)
        if not blacklist:
            return False

        # URL domain check
        if job.url:
            domains = getattr(blacklist, 'domains', [])
            url_lower = job.url.lower()
            for domain in domains:
                if domain.lower() in url_lower:
                    return True

        # Title keyword check (against both title AND company name)
        title_keywords = getattr(blacklist, 'title_keywords', [])
        if title_keywords:
            searchable = []
            if job.title:
                searchable.append(job.title.lower())
            if job.company:
                searchable.append(job.company.lower())
            combined = " ".join(searchable)
            if combined:
                for kw in title_keywords:
                    if kw.lower() in combined:
                        logger.info(f"Filtered blacklisted job: {job.title} ({job.company})")
                        return True

        # Description keyword check
        description_keywords = getattr(blacklist, 'description_keywords', [])
        if description_keywords and job.description:
            desc_lower = job.description.lower()
            for kw in description_keywords:
                if kw.lower() in desc_lower:
                    logger.info(f"Filtered description-blacklisted job: {job.title} ({kw})")
                    return True

        # Experience level check
        max_years = getattr(blacklist, 'max_experience_years', None)
        if max_years is not None and job.description:
            if _exceeds_experience(job.description, max_years):
                logger.info(f"Filtered high-experience job: {job.title} (>{max_years} years)")
                return True

        # Location allowlist check
        allowed_cities = getattr(self.config.search, 'allowed_cities', [])
        if allowed_cities and job.location:
            # Skip check for remote / hybrid / country-level jobs
            loc_lower = job.location.lower()
            title_lower = (job.title or "").lower()
            desc_start = (job.description or "")[:300].lower()

            is_remote_location = (
                job.is_remote
                or "remote" in loc_lower
                or "remote" in title_lower
                or "hybrid" in title_lower
                or "remote" in desc_start
            )

            # Also skip for country/province-level locations (not city-specific)
            broad_locations = ["canada", "british columbia", "ontario", "alberta", "quebec", "manitoba", "saskatchewan", "nova scotia", "new brunswick", "nationwide"]
            is_broad_location = any(bl in loc_lower for bl in broad_locations)

            if not is_remote_location and not is_broad_location:
                city_match = any(city.lower() in loc_lower for city in allowed_cities)
                if not city_match:
                    logger.info(f"Filtered out-of-area job: {job.title} ({job.location})")
                    return True

        # AI-powered filter (second pass — only if job survived keyword checks)
        if self._is_ai_blacklisted(job):
            return True

        return False

    def _is_ai_blacklisted(self, job: JobListing) -> bool:
        """Use Gemini AI to check job against natural-language dealbreakers."""
        blacklist = getattr(self.config, 'blacklist', None)
        if not blacklist:
            return False

        ai_filter = getattr(blacklist, 'ai_filter', None)
        if not ai_filter or not getattr(ai_filter, 'enabled', False):
            return False

        if not self.config.gemini_api_key:
            return False

        dealbreakers = getattr(ai_filter, 'dealbreakers', [])
        if not dealbreakers:
            return False

        if not job.title:
            return False

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.config.gemini_api_key)

            dealbreakers_text = "\n".join(f"- {d}" for d in dealbreakers)

            description_snippet = ""
            if job.description:
                description_snippet = f"Description: {job.description[:3000]}\n"

            prompt = (
                "You are a job filter. Determine if this job listing should be FILTERED OUT "
                "based on the dealbreakers below.\n"
                "\n"
                f"Job: {job.title} at {job.company or 'Unknown'}\n"
                f"Location: {job.location or 'Unknown'}\n"
                f"{description_snippet}"
                "\n"
                f"Dealbreakers (filter if ANY clearly apply):\n{dealbreakers_text}\n"
                "\n"
                "Reply with ONLY the word \"FILTER\" or \"PASS\".\n"
                "FILTER = at least one dealbreaker CLEARLY applies based on the listing.\n"
                "PASS = none clearly apply, or it is ambiguous.\n"
                "Be conservative — only FILTER when a dealbreaker is clearly evident. When in doubt, PASS."
            )

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    thinking_config=types.ThinkingConfig(thinking_budget=0)
                ),
            )
            result = response.text.strip().upper()

            if "FILTER" in result:
                logger.info(f"AI filter blocked: {job.title} at {job.company}")
                return True

            return False

        except Exception as e:
            logger.warning(f"AI blacklist filter failed for '{job.title}': {e}")
            return False

    def fetch_new_jobs(self) -> list[JobListing]:
        all_jobs = []
        config_titles = list(self.config.search.titles)
        ai_titles = self.db.get_ai_search_titles()
        seen = {t.lower().strip() for t in config_titles}
        for t in ai_titles:
            if t.lower().strip() not in seen:
                config_titles.append(t)
                seen.add(t.lower().strip())
        titles = config_titles
        if ai_titles:
            logger.info(f"Searching with {len(self.config.search.titles)} config + {len(ai_titles)} AI-generated title(s)")
        locations = getattr(self.config.search, "locations", [""])
        total_searches = len(self.sources) * len(titles) * len(locations)
        search_num = 0
        blacklisted_count = 0
        duplicate_count = 0

        for source in self.sources:
            logger.info(f"--- Source: {source.name} ---")
            source_jobs = 0
            for title in titles:
                for location in locations:
                    search_num += 1
                    location_display = location or "remote"
                    logger.info(f"  Searching [{search_num}/{total_searches}] '{title}' in {location_display}...")
                    try:
                        jobs = source.fetch(title, location)
                        new_from_query = 0
                        for job in jobs:
                            if self._is_blacklisted(job):
                                blacklisted_count += 1
                                continue
                            if not self.db.job_exists(job.external_id):
                                if self.db.job_exists_by_title_company(job.title, job.company):
                                    duplicate_count += 1
                                    logger.info(f"Filtered cross-source duplicate: {job.title} ({job.company})")
                                    continue
                                row_id = self.db.insert_job(
                                    external_id=job.external_id,
                                    title=job.title,
                                    company=job.company,
                                    location=job.location,
                                    url=job.url,
                                    description=job.description,
                                    salary_min=job.salary_min,
                                    salary_max=job.salary_max,
                                    salary_currency=job.salary_currency,
                                    salary_interval=job.salary_interval,
                                    job_type=job.job_type,
                                    is_remote=job.is_remote,
                                    source=job.source,
                                    posted_at=job.posted_at,
                                    fetched_at=datetime.now(timezone.utc).isoformat(),
                                )
                                if row_id:
                                    all_jobs.append(job)
                                    new_from_query += 1
                                    source_jobs += 1
                        if jobs:
                            logger.info(f"    → {len(jobs)} result(s), {new_from_query} new")
                    except Exception as e:
                        logger.error(f"  Error fetching from {source.name}: {e}")
            logger.info(f"--- {source.name} complete: {source_jobs} new job(s) ---")

        logger.info(
            f"Fetch summary: {len(all_jobs)} new, {blacklisted_count} blacklisted, {duplicate_count} duplicate(s)"
        )
        return all_jobs
