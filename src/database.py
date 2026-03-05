import sqlite3
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class Database:
    """SQLite database for storing jobs, profile, and notifications."""

    def __init__(self, db_path: str = "jobs.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self):
        cursor = self.conn.cursor()
        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                external_id TEXT NOT NULL,
                title TEXT NOT NULL,
                company TEXT,
                location TEXT,
                description TEXT,
                url TEXT NOT NULL,
                salary_min REAL,
                salary_max REAL,
                salary_currency TEXT,
                job_type TEXT,
                is_remote BOOLEAN DEFAULT 0,
                posted_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                match_score REAL,
                notified BOOLEAN DEFAULT 0,
                UNIQUE(source, external_id)
            );

            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                email TEXT,
                skills TEXT,
                experience TEXT,
                education TEXT,
                raw_text TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                channel TEXT NOT NULL,
                sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
                status TEXT DEFAULT 'sent',
                FOREIGN KEY (job_id) REFERENCES jobs(id)
            );
        """)
        self.conn.commit()

    def insert_job(self, job_data: dict) -> bool:
        """Insert a job record. Returns True if inserted, False if duplicate."""
        try:
            self.conn.execute(
                """INSERT INTO jobs
                   (source, external_id, title, company, location, description,
                    url, salary_min, salary_max, salary_currency, job_type,
                    is_remote, posted_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    job_data["source"],
                    job_data["external_id"],
                    job_data["title"],
                    job_data.get("company"),
                    job_data.get("location"),
                    job_data.get("description"),
                    job_data["url"],
                    job_data.get("salary_min"),
                    job_data.get("salary_max"),
                    job_data.get("salary_currency"),
                    job_data.get("job_type"),
                    job_data.get("is_remote", False),
                    job_data.get("posted_at"),
                ),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def job_exists(self, source: str, external_id: str) -> bool:
        """Check if a job already exists in the database."""
        row = self.conn.execute(
            "SELECT 1 FROM jobs WHERE source = ? AND external_id = ?",
            (source, external_id),
        ).fetchone()
        return row is not None

    def get_all_jobs(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM jobs ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def close(self):
        self.conn.close()
