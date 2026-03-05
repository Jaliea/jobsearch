import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class ProfileManager:
    def __init__(self, db):
        self.db = db

    def load_resume(self, path: str) -> str:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Resume not found: {path}")

        text = ""
        if p.suffix.lower() == ".pdf":
            try:
                import pdfplumber
                with pdfplumber.open(p) as pdf:
                    text = "\n".join(page.extract_text() or "" for page in pdf.pages)
            except ImportError:
                logger.warning("pdfplumber not installed — cannot parse PDF")
                return ""
        elif p.suffix.lower() in (".txt", ".md"):
            text = p.read_text(encoding="utf-8")
        else:
            logger.warning(f"Unsupported resume format: {p.suffix}")
            return ""

        text = text.strip()
        if text:
            self.db.update_profile(resume_text=text)
            logger.info(f"Loaded resume from {path} ({len(text)} chars)")
        return text

    def set_interests(self, interests: list[str]):
        self.db.update_profile(interests=interests)
        logger.info(f"Set {len(interests)} interest(s)")

    def set_skills(self, skills: list[str]):
        self.db.update_profile(skills=skills)
        logger.info(f"Set {len(skills)} skill(s)")

    def set_target_titles(self, titles: list[str]):
        self.db.update_profile(target_titles=titles)
        logger.info(f"Set {len(titles)} target title(s)")

    def set_experience_summary(self, summary: str):
        self.db.update_profile(experience_summary=summary)

    def get_profile(self) -> dict:
        return self.db.get_profile()
