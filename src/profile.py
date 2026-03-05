import logging

from .database import Database

logger = logging.getLogger(__name__)


class ProfileManager:
    """Manages user profile data for job matching."""

    def __init__(self, db: Database):
        self.db = db

    def save_profile(self, profile_data: dict):
        self.db.conn.execute(
            """INSERT OR REPLACE INTO profile (id, name, email, skills, experience, education, raw_text)
               VALUES (1, ?, ?, ?, ?, ?, ?)""",
            (
                profile_data.get("name"),
                profile_data.get("email"),
                str(profile_data.get("skills", [])),
                str(profile_data.get("experience", [])),
                str(profile_data.get("education", [])),
                profile_data.get("raw_text"),
            ),
        )
        self.db.conn.commit()

    def get_profile(self) -> dict | None:
        row = self.db.conn.execute("SELECT * FROM profile WHERE id = 1").fetchone()
        return dict(row) if row else None
