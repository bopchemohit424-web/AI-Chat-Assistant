import sqlite3
import time
from contextlib import closing
from pathlib import Path

DAILY_CALL_LIMIT = 30
DEFAULT_DB = Path(__file__).with_name(".chat-state") / "usage.sqlite3"


class LimitReached(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class UsageLimits:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def take(self, scope, subject, window, maximum):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            bucket = now // window
            db.execute(
                """CREATE TABLE IF NOT EXISTS counters (
                    scope TEXT NOT NULL, subject TEXT NOT NULL,
                    bucket INTEGER NOT NULL, used INTEGER NOT NULL,
                    PRIMARY KEY (scope, subject)
                )"""
            )
            db.execute("DELETE FROM counters WHERE scope = ? AND bucket < ?", (scope, bucket))
            row = db.execute(
                "SELECT used FROM counters WHERE scope = ? AND subject = ? AND bucket = ?",
                (scope, subject, bucket),
            ).fetchone()
            if row and row[0] >= maximum:
                raise LimitReached(window - now % window)
            db.execute(
                """INSERT INTO counters VALUES (?, ?, ?, 1)
                ON CONFLICT(scope, subject) DO UPDATE SET
                    used = CASE WHEN bucket = excluded.bucket THEN used + 1 ELSE 1 END,
                    bucket = excluded.bucket""",
                (scope, subject, bucket),
            )

    def take_gemini_call(self):
        self.take("gemini", "global", 86400, DAILY_CALL_LIMIT)
