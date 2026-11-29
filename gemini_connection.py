import os
from pathlib import Path

from dotenv import dotenv_values
from google import genai
from google.genai import types

MODEL = "gemini-3.1-flash-lite"
ENV_FILE = Path(__file__).with_name(".env")


def settings():
    return {**dotenv_values(ENV_FILE, interpolate=False), **os.environ}


def load_api_key():
    key = (settings().get("GEMINI_API_KEY") or "").strip()
    if not key or key == "your_gemini_api_key_here":
        raise ValueError("Set GEMINI_API_KEY in the hosting environment or local .env file.")
    return key


def create_client(api_key, response_hook=None):
    client_args = {"trust_env": False, "follow_redirects": False}
    if response_hook is not None:
        client_args["event_hooks"] = {"response": [response_hook]}
    return genai.Client(
        api_key=api_key,
        vertexai=False,
        http_options=types.HttpOptions(
            base_url="https://generativelanguage.googleapis.com",
            timeout=15000,
            retry_options=types.HttpRetryOptions(attempts=1),
            client_args=client_args,
        ),
    )
