import shutil
from pathlib import Path

from .config import Config
from .database import Database
from .resume_parser import ResumeParser


class ProfileManager:
    def __init__(self, db: Database, config: Config):
        self.db = db
        self.config = config
        self.parser = ResumeParser()

    def load_resume(self, pdf_path: str) -> dict:
        pdf_path = Path(pdf_path).resolve()
        parsed = self.parser.parse(str(pdf_path))

        dest = self.config.resumes_dir / pdf_path.name
        if pdf_path != dest:
            shutil.copy2(pdf_path, dest)

        self.db.upsert_profile(
            resume_text=parsed["full_text"],
            resume_path=str(dest),
            skills=parsed["skills"],
            experience_summary=parsed["experience_summary"],
        )

        return parsed

    def set_interests(self, interests: list[str]) -> None:
        self.db.upsert_profile(interests=interests)

    def get_interests(self) -> list[str]:
        profile = self.db.get_profile()
        if profile is None:
            return []
        return profile.get("interests", [])

    def get_profile_summary(self) -> dict:
        profile = self.db.get_profile()
        if profile is None:
            return {
                "resume_loaded": False,
                "skills": [],
                "interests": [],
                "target_titles": self.config.search.titles,
                "experience_summary": "",
            }
        return {
            "resume_loaded": bool(profile.get("resume_text")),
            "resume_path": profile.get("resume_path", ""),
            "skills": profile.get("skills", []),
            "interests": profile.get("interests", []),
            "target_titles": profile.get("target_titles") or self.config.search.titles,
            "experience_summary": profile.get("experience_summary", ""),
            "updated_at": profile.get("updated_at", ""),
        }

    def update_target_titles(self, titles: list[str]) -> None:
        self.db.upsert_profile(target_titles=titles)
