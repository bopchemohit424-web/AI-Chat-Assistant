import hashlib
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import httpx2

DAILY_CALL_LIMIT = 30
DEFAULT_DB = Path(__file__).with_name(".chat-state") / "usage.sqlite3"


class LimitReached(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class UsageUnavailable(Exception):
    pass


def is_vercel_hosted(config):
    return config.get("VERCEL") == "1" and config.get("VERCEL_ENV") != "development"


def create_usage_limits(config):
    if config.get("APP_MODE") == "hosted" or is_vercel_hosted(config):
        return RedisUsageLimits(
            config.get("UPSTASH_REDIS_REST_URL") or "",
            config.get("UPSTASH_REDIS_REST_TOKEN") or "",
        )
    return UsageLimits(config.get("CHAT_USAGE_DB") or DEFAULT_DB)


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


# Redis time keeps all instances on the same fixed window. A single SET records
# the reservation and expiry together. Zero means admitted, otherwise wait.
RESERVE_COUNTER = """
local now = tonumber(redis.call('TIME')[1])
local window = tonumber(ARGV[1])
local maximum = tonumber(ARGV[2])
local bucket = math.floor(now / window)
local remaining = window - (now % window)
local used = 0
local current = redis.call('GET', KEYS[1])
if current then
    local stored_bucket, count = string.match(current, '^(%d+):(%d+)$')
    if not stored_bucket then
        return redis.error_reply('Invalid usage counter')
    end
    if tonumber(stored_bucket) == bucket then
        used = tonumber(count)
    end
end
if used >= maximum then
    return remaining
end
redis.call('SET', KEYS[1], bucket .. ':' .. (used + 1), 'EX', remaining)
return 0
"""


class RedisUsageLimits:
    def __init__(self, url, token):
        try:
            endpoint = urlsplit(url)
            valid_url = (
                endpoint.scheme == "https" and endpoint.hostname
                and not endpoint.username and not endpoint.password
                and endpoint.path in ("", "/") and not endpoint.query and not endpoint.fragment
            )
        except ValueError:
            valid_url = False
        self.url = url if valid_url else ""
        self.token = token

    def take(self, scope, subject, window, maximum):
        if not self.url or not self.token:
            raise UsageUnavailable
        subject_hash = hashlib.sha256(subject.encode()).hexdigest()
        key = f"ai-chat-assistant:usage:v1:{scope}:{subject_hash}"
        try:
            response = httpx2.post(
                self.url,
                headers={"Authorization": f"Bearer {self.token}"},
                json=["EVAL", RESERVE_COUNTER, 1, key, window, maximum],
                timeout=3.0,
                trust_env=False,
                follow_redirects=False,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx2.HTTPError, httpx2.InvalidURL, ValueError):
            raise UsageUnavailable from None
        result = payload.get("result") if isinstance(payload, dict) and "error" not in payload else None
        if type(result) is not int or not 0 <= result <= window:
            raise UsageUnavailable
        if result:
            raise LimitReached(result)

    def take_gemini_call(self):
        self.take("gemini", "global", 86400, DAILY_CALL_LIMIT)
