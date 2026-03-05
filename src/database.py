import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY DEFAULT 1,
    resume_text TEXT,
    resume_path TEXT,
    skills TEXT,
    interests TEXT,
    target_titles TEXT,
    experience_summary TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT,
    location TEXT,
    description TEXT,
    url TEXT,
    salary_min REAL,
    salary_max REAL,
    salary_currency TEXT,
    job_type TEXT,
    is_remote BOOLEAN DEFAULT 0,
    posted_at TIMESTAMP,
    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    relevance_score REAL,
    notified BOOLEAN DEFAULT 0,
    UNIQUE(source, external_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER REFERENCES jobs(id),
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    channel TEXT DEFAULT 'discord'
);
"""


class Database:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
        return self._conn

    def init_db(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def upsert_profile(
        self,
        resume_text: str | None = None,
        resume_path: str | None = None,
        skills: list[str] | None = None,
        interests: list[str] | None = None,
        target_titles: list[str] | None = None,
        experience_summary: str | None = None,
    ) -> None:
        existing = self.get_profile()

        if existing is None:
            self.conn.execute(
                """INSERT INTO profile (id, resume_text, resume_path, skills, interests,
                   target_titles, experience_summary, updated_at)
                   VALUES (1, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    resume_text,
                    resume_path,
                    json.dumps(skills) if skills is not None else None,
                    json.dumps(interests) if interests is not None else None,
                    json.dumps(target_titles) if target_titles is not None else None,
                    experience_summary,
                    datetime.now().isoformat(),
                ),
            )
        else:
            fields: list[str] = []
            values: list[Any] = []

            if resume_text is not None:
                fields.append("resume_text = ?")
                values.append(resume_text)
            if resume_path is not None:
                fields.append("resume_path = ?")
                values.append(resume_path)
            if skills is not None:
                fields.append("skills = ?")
                values.append(json.dumps(skills))
            if interests is not None:
                fields.append("interests = ?")
                values.append(json.dumps(interests))
            if target_titles is not None:
                fields.append("target_titles = ?")
                values.append(json.dumps(target_titles))
            if experience_summary is not None:
                fields.append("experience_summary = ?")
                values.append(experience_summary)

            if not fields:
                return

            fields.append("updated_at = ?")
            values.append(datetime.now().isoformat())
            values.append(1)

            sql = f"UPDATE profile SET {', '.join(fields)} WHERE id = ?"
            self.conn.execute(sql, values)

        self.conn.commit()

    def get_profile(self) -> dict | None:
        row = self.conn.execute("SELECT * FROM profile WHERE id = 1").fetchone()
        if row is None:
            return None
        data = dict(row)
        for key in ("skills", "interests", "target_titles"):
            if data.get(key):
                data[key] = json.loads(data[key])
            else:
                data[key] = []
        return data

    def insert_job(
        self,
        source: str,
        external_id: str,
        title: str,
        company: str | None = None,
        location: str | None = None,
        description: str | None = None,
        url: str | None = None,
        salary_min: float | None = None,
        salary_max: float | None = None,
        salary_currency: str | None = None,
        job_type: str | None = None,
        is_remote: bool = False,
        posted_at: str | None = None,
        relevance_score: float | None = None,
    ) -> bool:
        try:
            self.conn.execute(
                """INSERT INTO jobs (source, external_id, title, company, location,
                   description, url, salary_min, salary_max, salary_currency,
                   job_type, is_remote, posted_at, relevance_score)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    source,
                    external_id,
                    title,
                    company,
                    location,
                    description,
                    url,
                    salary_min,
                    salary_max,
                    salary_currency,
                    job_type,
                    int(is_remote),
                    posted_at,
                    relevance_score,
                ),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def get_unsent_jobs(self, min_score: float = 0) -> list[dict]:
        rows = self.conn.execute(
            """SELECT * FROM jobs
               WHERE notified = 0 AND relevance_score >= ?
               ORDER BY relevance_score DESC""",
            (min_score,),
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_notified(self, job_ids: list[int]) -> None:
        if not job_ids:
            return
        placeholders = ",".join("?" for _ in job_ids)
        self.conn.execute(
            f"UPDATE jobs SET notified = 1 WHERE id IN ({placeholders})",
            job_ids,
        )
        for job_id in job_ids:
            self.conn.execute(
                "INSERT INTO notifications (job_id) VALUES (?)",
                (job_id,),
            )
        self.conn.commit()

    def job_exists(self, source: str, external_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM jobs WHERE source = ? AND external_id = ?",
            (source, external_id),
        ).fetchone()
        return row is not None
