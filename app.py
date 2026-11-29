import hashlib
import hmac
import ipaddress
import sqlite3
import time
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx2
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from google.genai import errors, types
from pydantic import BaseModel, Field, StringConstraints, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from gemini_connection import MODEL, create_client, load_api_key, settings
from usage_limits import LimitReached, UsageUnavailable, create_usage_limits, is_vercel_hosted

MessageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: MessageText


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=25)

    @field_validator("messages")
    @classmethod
    def validate_turns(cls, messages):
        roles = [message.role for message in messages]
        if roles != ["user", "assistant"] * (len(roles) // 2) + ["user"]:
            raise ValueError("Messages must alternate and end with a user message.")
        return messages


def generate_reply(messages, max_attempts, limits, access_code):
    try:
        key = load_api_key()
    except (OSError, ValueError):
        raise HTTPException(503, "Gemini credentials are not configured on the server.") from None

    def redact(text):
        safe_text = text.replace(key, "[REDACTED]")
        return safe_text.replace(access_code, "[REDACTED]") if access_code else safe_text

    contents = [
        types.Content(
            role="user" if message.role == "user" else "model",
            parts=[types.Part(text=redact(message.text))],
        )
        for message in messages
    ]
    with create_client(key) as client:
        for attempt in range(max_attempts):
            limits.take_gemini_call()
            try:
                reply = client.models.generate_content(model=MODEL, contents=contents)
                break
            except (errors.APIError, httpx2.RequestError) as error:
                transient = isinstance(error, httpx2.RequestError) or error.code in (500, 502, 503, 504)
                if not transient or attempt + 1 == max_attempts:
                    raise
                time.sleep(2**attempt)
    text = (reply.text or "").strip()
    if not text:
        raise HTTPException(502, "Gemini returned no text. Try rephrasing your message.")
    return redact(text)


def create_app(max_attempts=3):
    config = settings()
    vercel = is_vercel_hosted(config)
    hosted = config.get("APP_MODE", "local") == "hosted" or vercel
    access_code = config.get("CHAT_ACCESS_CODE") or ""
    if config.get("APP_MODE", "local") not in ("local", "hosted"):
        raise ValueError("APP_MODE must be local or hosted.")
    if (hosted or access_code) and (len(access_code) < 24 or not access_code.isascii()
                                    or not access_code.isprintable() or " " in access_code):
        raise ValueError("CHAT_ACCESS_CODE must contain at least 24 printable ASCII characters without spaces.")
    hosts = [host.strip() for host in config.get("APP_ALLOWED_HOSTS", "").split(",") if host.strip()]
    if vercel:
        hosts.extend(config[name] for name in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL")
                     if config.get(name))
    if hosted and not hosts:
        raise ValueError("Set APP_ALLOWED_HOSTS to the hosted domain.")
    if not hosted and not hosts:
        hosts = ["127.0.0.1", "localhost"]
    if not hosts or any("*" in host for host in hosts):
        raise ValueError("APP_ALLOWED_HOSTS must list explicit hostnames.")
    if not access_code and any(host not in ("127.0.0.1", "localhost") for host in hosts):
        raise ValueError("Public hostnames require CHAT_ACCESS_CODE.")
    rate_limit = int(config.get("CHAT_RATE_LIMIT", "10"))
    if rate_limit < 1:
        raise ValueError("CHAT_RATE_LIMIT must be a positive integer.")
    limits = create_usage_limits(config)
    expected_digest = hashlib.sha256(access_code.encode()).digest()
    app = FastAPI(debug=False, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    def protect_chat(request: Request):
        origin = request.headers.get("origin")
        if origin:
            try:
                source = urlsplit(origin)
                same_site = (source.scheme in (("https",) if hosted else ("http", "https"))
                             and source.netloc.lower() == request.headers["host"].lower())
            except ValueError:
                same_site = False
            if not same_site:
                raise HTTPException(403, "Open the chat directly on its server.")
        client_ip = request.client.host if request.client else "unknown"
        if vercel:
            try:
                client_ip = str(ipaddress.ip_address(request.headers.get("x-vercel-forwarded-for", "")))
            except ValueError:
                client_ip = "unknown"
        try:
            limits.take("chat", str(client_ip), 60, rate_limit)
        except LimitReached as error:
            raise HTTPException(429, "Too many chat requests. Try again shortly.",
                                headers={"Retry-After": str(error.retry_after)}) from None
        except (OSError, sqlite3.Error, UsageUnavailable):
            raise HTTPException(503, "Chat limits are temporarily unavailable.") from None
        supplied = request.headers.get("X-Chat-Access-Code", "")
        if access_code and not hmac.compare_digest(hashlib.sha256(supplied.encode()).digest(), expected_digest):
            raise HTTPException(401, "Enter the chat access code to continue.")

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        return JSONResponse(
            status_code=422,
            content={"detail": "Send a non-empty message of up to 4,000 characters with valid chat history."},
        )

    @app.post("/api/chat", dependencies=[Depends(protect_chat)])
    def chat(payload: ChatRequest):
        try:
            return {"reply": generate_reply(payload.messages, max_attempts, limits, access_code)}
        except LimitReached as error:
            raise HTTPException(429, "Daily Gemini limit reached. It resets at midnight UTC.",
                                headers={"Retry-After": str(error.retry_after)}) from None
        except (OSError, sqlite3.Error, UsageUnavailable):
            raise HTTPException(503, "Chat limits are temporarily unavailable.") from None
        except errors.APIError as error:
            if error.code == 429:
                raise HTTPException(429, "Gemini quota or rate limit reached. Try again later.") from None
            if error.code in (401, 403) or "API_KEY_INVALID" in str(error):
                raise HTTPException(502, "Gemini rejected the API key or denied access.") from None
            if error.code in (500, 502, 503, 504):
                raise HTTPException(503, "Gemini is temporarily unavailable. Try again shortly.") from None
            raise HTTPException(502, "Gemini could not complete this request.") from None
        except httpx2.TimeoutException:
            raise HTTPException(504, "Gemini took too long to respond.") from None
        except httpx2.RequestError:
            raise HTTPException(503, "Could not reach Gemini. Check your connection.") from None
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(502, "The assistant could not complete this request.") from None

    app.mount("/", StaticFiles(directory=Path(__file__).with_name("static"), html=True), name="chat-ui")
    return app


app = create_app()
