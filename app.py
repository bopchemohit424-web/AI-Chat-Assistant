import time
from pathlib import Path
from typing import Annotated, Literal

import httpx2
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from google.genai import errors, types
from pydantic import BaseModel, Field, StringConstraints, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from gemini_connection import MODEL, create_client, load_api_key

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


def generate_reply(messages, max_attempts):
    try:
        key = load_api_key()
    except (OSError, ValueError):
        raise HTTPException(503, "Set GEMINI_API_KEY in the local .env file.") from None

    contents = [
        types.Content(
            role="user" if message.role == "user" else "model",
            parts=[types.Part(text=message.text.replace(key, "[REDACTED]"))],
        )
        for message in messages
    ]
    with create_client(key) as client:
        for attempt in range(max_attempts):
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
    return text.replace(key, "[REDACTED]")


def create_app(max_attempts=3):
    app = FastAPI(debug=False, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        return JSONResponse(
            status_code=422,
            content={"detail": "Send a non-empty message of up to 4,000 characters with valid chat history."},
        )

    @app.post("/api/chat")
    def chat(payload: ChatRequest, request: Request):
        origin = request.headers.get("origin")
        if origin and origin != f"http://{request.headers['host']}":
            raise HTTPException(403, "Open the chat directly on localhost.")
        try:
            return {"reply": generate_reply(payload.messages, max_attempts)}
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
