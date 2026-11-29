"""Test the Gemini Developer API with bounded retries on HTTP 503."""

import logging
import sys
import time
import sqlite3
import httpx2
from google.genai import errors

from gemini_connection import MODEL, create_client, load_api_key, settings
from usage_limits import LimitReached, UsageUnavailable, create_usage_limits
FALLBACK_MODEL = "gemini-3.5-flash-lite"
PROMPT = "Explain Artificial Intelligence in one sentence."


def fail(message):
    print(message, file=sys.stderr)
    return 1


def report_http_status(response):
    print(f"HTTP {response.status_code}", flush=True)


def main():
    logging.disable(logging.CRITICAL)
    try:
        api_key = load_api_key()
    except (OSError, UnicodeError):
        return fail("Could not read the project's .env file.")
    except ValueError:
        return fail("Set GEMINI_API_KEY in the project's .env file.")

    try:
        config = settings()
        limits = create_usage_limits(config)
        with create_client(api_key, report_http_status) as client:
            for delay, model in ((1, MODEL), (2, FALLBACK_MODEL), (4, FALLBACK_MODEL)):
                time.sleep(delay)
                print(f"Testing {model}", flush=True)
                try:
                    limits.take_gemini_call()
                    response = client.models.generate_content(model=model, contents=PROMPT)
                except errors.APIError as error:
                    if error.code != 503 or delay == 4:
                        raise
                else:
                    answer = (response.text or "").strip()
                    break
    except LimitReached:
        return fail("Daily Gemini limit reached. It resets at midnight UTC.")
    except (OSError, sqlite3.Error, UsageUnavailable):
        return fail("Chat limits are temporarily unavailable.")
    except errors.APIError as error:
        if error.code == 429:
            return fail("Gemini quota or rate limit reached (HTTP 429).")
        if error.code in (401, 403) or "API_KEY_INVALID" in str(error):
            return fail("Gemini rejected the API key or denied project access.")
        if error.code == 404:
            return fail(f"Gemini model {model} is unavailable for this project (HTTP 404).")
        return fail(f"Gemini returned HTTP {error.code}.")
    except httpx2.RequestError:
        return fail("Could not reach Gemini. Check the network connection or try again later.")
    except Exception:
        return fail("The Gemini SDK could not complete the test.")

    if not answer:
        return fail("Gemini returned no text.")
    print(answer.replace(api_key, "[REDACTED]"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
