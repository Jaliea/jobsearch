import logging

from src.config import Config
from src.database import Database

logger = logging.getLogger(__name__)


class TitleGenerator:
    def __init__(self, config: Config, db: Database):
        self.config = config
        self.db = db

    def refresh_titles(self) -> list[str]:
        """Generate AI search titles and store them in the database. Returns the new titles."""
        if not self.config.gemini_api_key:
            logger.info("No Gemini API key — skipping AI title generation")
            return []

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.config.gemini_api_key)

            profile = self.db.get_profile()
            skills = ", ".join(profile.get("skills", [])[:20])
            interests = ", ".join(profile.get("interests", [])[:10])
            resume_snippet = profile.get("resume_text", "")[:800]
            experience = profile.get("experience_summary", "")[:500]

            current_titles = list(self.config.search.titles)
            current_titles_str = "\n".join(f"- {t}" for t in current_titles)

            preferred_industries = getattr(self.config.matching, "preferred_industries", [])
            industries_str = (
                ", ".join(preferred_industries[:10])
                if preferred_industries
                else "tech, gaming, education, fashion/beauty"
            )

            candidate_context = ""
            if experience:
                candidate_context = f"Experience summary: {experience}"
            elif resume_snippet:
                candidate_context = f"Resume excerpt: {resume_snippet}"
            else:
                about_summary = getattr(self.config, 'about', None)
                about_text = getattr(about_summary, 'summary', '') if about_summary else ''
                candidate_context = f"About: {about_text}" if about_text else "No candidate background provided."

            prompt = (
                "You are a job search assistant. Based on the candidate profile below, generate "
                "additional job title search queries that would find relevant roles on job boards.\n"
                "\n"
                "Focus on:\n"
                "- Synonyms and alternative phrasings of the current search titles\n"
                "- Related roles the candidate is qualified for but hasn't listed\n"
                "- PM/ops/product/program/implementation/learning/research operations roles first\n"
                "- People Ops/HR titles only when they would fit AI-native or AI/product-led companies\n"
                "- Student advising/services titles only when they fit familiar domains like UBC, Cognitive Systems, Computer Science, HCI, science, research, AI, tech, or product management\n"
                "- Avoid intermediate, senior, lead, director, generic admin, generic admissions/enrollment, marketing, retail, sales, camp/youth, and one-off event staffing titles\n"
                "- Do NOT repeat any titles already in the current list\n"
                "- Keep titles realistic and commonly used on job boards\n"
                "- Each title should be 2-5 words\n"
                "\n"
                f"Current search titles:\n{current_titles_str}\n"
                "\n"
                f"Candidate skills: {skills}\n"
                f"Candidate interests: {interests}\n"
                f"{candidate_context}\n"
                f"Target industries: {industries_str}\n"
                "\n"
                "Reply with ONLY a list of 10-15 additional job titles, one per line. "
                "No numbering, no bullets, no explanations — just the titles."
            )

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    thinking_config=types.ThinkingConfig(thinking_budget=0)
                ),
            )

            raw = response.text.strip()
            new_titles = []
            current_lower = {t.lower().strip() for t in current_titles}
            for line in raw.split("\n"):
                title = line.strip().strip("-•*").strip()
                if title and title.lower() not in current_lower and len(title) < 80:
                    new_titles.append(title)

            self.db.replace_ai_search_titles(new_titles)
            logger.info(f"Generated {len(new_titles)} AI search title(s): {new_titles}")
            return new_titles

        except Exception as e:
            logger.warning(f"AI title generation failed: {e}")
            return []
