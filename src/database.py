import sqlite3
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, db_path: str = "data/jobsearch.db"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self):
        cur = self.conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                resume_text TEXT DEFAULT '',
                skills TEXT DEFAULT '[]',
                interests TEXT DEFAULT '[]',
                target_titles TEXT DEFAULT '[]',
                experience_summary TEXT DEFAULT '',
                updated_at TEXT
            );
            INSERT OR IGNORE INTO profile (id) VALUES (1);

            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                external_id TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                company TEXT,
                location TEXT,
                url TEXT,
                description TEXT,
                salary_min REAL,
                salary_max REAL,
                salary_currency TEXT DEFAULT 'CAD',
                salary_interval TEXT,
                job_type TEXT,
                is_remote INTEGER DEFAULT 0,
                source TEXT,
                posted_at TEXT,
                fetched_at TEXT,
                score REAL,
                notified INTEGER DEFAULT 0,
                search_stream TEXT DEFAULT 'main'
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER REFERENCES jobs(id),
                sent_at TEXT,
                channel TEXT DEFAULT 'discord',
                status TEXT DEFAULT 'sent'
            );

            CREATE TABLE IF NOT EXISTS ai_search_titles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                generated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS job_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL REFERENCES jobs(id),
                message_id INTEGER NOT NULL,
                sent_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS job_reactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL REFERENCES jobs(id),
                message_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                emoji TEXT NOT NULL,
                reaction_type TEXT NOT NULL,
                reacted_at TEXT NOT NULL
            );
        """)
        self.conn.commit()
        try:
            self.conn.execute("ALTER TABLE jobs ADD COLUMN salary_interval TEXT")
            self.conn.commit()
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE jobs ADD COLUMN search_stream TEXT DEFAULT 'main'")
            self.conn.commit()
        except Exception:
            pass

    def get_profile(self) -> dict:
        row = self.conn.execute("SELECT * FROM profile WHERE id = 1").fetchone()
        return {
            "resume_text": row["resume_text"] or "",
            "skills": json.loads(row["skills"] or "[]"),
            "interests": json.loads(row["interests"] or "[]"),
            "target_titles": json.loads(row["target_titles"] or "[]"),
            "experience_summary": row["experience_summary"] or "",
        }

    def update_profile(self, **kwargs):
        sets = []
        vals = []
        for k, v in kwargs.items():
            if k in ("skills", "interests", "target_titles"):
                v = json.dumps(v)
            sets.append(f"{k} = ?")
            vals.append(v)
        sets.append("updated_at = ?")
        vals.append(datetime.now(timezone.utc).isoformat())
        self.conn.execute(f"UPDATE profile SET {', '.join(sets)} WHERE id = 1", vals)
        self.conn.commit()

    def job_exists(self, external_id: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM jobs WHERE external_id = ?", (external_id,)).fetchone()
        return row is not None

    def job_exists_by_title_company(self, title: str, company: str | None) -> bool:
        """Check if a job with the same title and company already exists (cross-source dedup)."""
        if not company:
            return False
        row = self.conn.execute(
            "SELECT 1 FROM jobs WHERE LOWER(title) = LOWER(?) AND LOWER(company) = LOWER(?)",
            (title.strip(), company.strip()),
        ).fetchone()
        return row is not None

    def insert_job(self, **kwargs) -> int | None:
        if self.job_exists(kwargs.get("external_id", "")):
            return None
        cols = list(kwargs.keys())
        placeholders = ", ".join(["?"] * len(cols))
        vals = []
        for c in cols:
            v = kwargs[c]
            if isinstance(v, bool):
                v = int(v)
            vals.append(v)
        cur = self.conn.execute(
            f"INSERT INTO jobs ({', '.join(cols)}) VALUES ({placeholders})", vals
        )
        self.conn.commit()
        return cur.lastrowid

    def get_unnotified_jobs(self, min_score: float = 0, search_stream: str = "main") -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT * FROM jobs
            WHERE notified = 0
              AND score >= ?
              AND COALESCE(search_stream, 'main') = ?
            ORDER BY score DESC
            """,
            (min_score, search_stream),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_recent_unnotified_jobs(
        self,
        hours: int = 24,
        min_score: float = 0,
        max_score: float = 100,
        search_stream: str = "main",
    ) -> list[dict]:
        cutoff = datetime.now(timezone.utc).isoformat()
        rows = self.conn.execute(
            """SELECT * FROM jobs
               WHERE notified = 0
               AND score >= ? AND score < ?
               AND COALESCE(search_stream, 'main') = ?
               AND fetched_at >= datetime(?, '-' || ? || ' hours')
               ORDER BY score DESC""",
            (min_score, max_score, search_stream, cutoff, hours),
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_notified(self, job_ids: list[int]):
        if not job_ids:
            return
        placeholders = ", ".join(["?"] * len(job_ids))
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(f"UPDATE jobs SET notified = 1 WHERE id IN ({placeholders})", job_ids)
        for jid in job_ids:
            self.conn.execute(
                "INSERT INTO notifications (job_id, sent_at, channel, status) VALUES (?, ?, 'discord', 'sent')",
                (jid, now),
            )
        self.conn.commit()

    def update_job_score(self, job_id: int, score: float):
        self.conn.execute("UPDATE jobs SET score = ? WHERE id = ?", (score, job_id))
        self.conn.commit()

    def get_all_jobs(self, limit: int = 50) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs ORDER BY fetched_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def replace_ai_search_titles(self, titles: list[str]):
        """Clear old AI titles and insert new ones."""
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute("DELETE FROM ai_search_titles")
        for title in titles:
            self.conn.execute(
                "INSERT INTO ai_search_titles (title, generated_at) VALUES (?, ?)",
                (title, now),
            )
        self.conn.commit()

    def get_ai_search_titles(self) -> list[str]:
        """Return all current AI-generated search titles."""
        rows = self.conn.execute("SELECT title FROM ai_search_titles").fetchall()
        return [row["title"] for row in rows]

    def store_job_message(self, job_id: int, message_id: int):
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "INSERT INTO job_messages (job_id, message_id, sent_at) VALUES (?, ?, ?)",
            (job_id, message_id, now),
        )
        self.conn.commit()

    def get_job_id_by_message(self, message_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT job_id FROM job_messages WHERE message_id = ?", (message_id,)
        ).fetchone()
        return row["job_id"] if row else None

    def store_reaction(self, job_id: int, message_id: int, user_id: int, emoji: str, reaction_type: str):
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "DELETE FROM job_reactions WHERE message_id = ? AND user_id = ?",
            (message_id, user_id),
        )
        self.conn.execute(
            "INSERT INTO job_reactions (job_id, message_id, user_id, emoji, reaction_type, reacted_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, message_id, user_id, emoji, reaction_type, now),
        )
        self.conn.commit()

    def get_feedback_signals(self) -> list[dict]:
        """Get all reactions joined with job data for feedback scoring."""
        rows = self.conn.execute("""
            SELECT j.title, j.company, j.description, j.job_type, j.location,
                   jr.reaction_type, jr.emoji
            FROM job_reactions jr
            JOIN jobs j ON j.id = jr.job_id
        """).fetchall()
        return [dict(r) for r in rows]

    def close(self):
        self.conn.close()
