# AI Chat Assistant

A local web chat application powered by the **Google Gemini API**. The backend uses **Python** and **FastAPI**. The responsive frontend uses **HTML**, **CSS**, and **JavaScript**.

## Features

- Dark interface with blue accents, a message composer, and a loading indicator.
- Gemini 3.1 Flash-Lite replies with context from recent messages.
- Conversation history survives a refresh in the same browser tab. **New Chat** clears it.
- Input validation, readable error messages, and bounded retries for temporary upstream failures.
- Server-side API key handling using a local `.env` file.
- Hosted chat access code, configurable request rate limit, and a shared daily Gemini call budget.
- Lightweight `GET /health` endpoint for hosting health checks.

## Tech stack

| Component | Technology |
| --- | --- |
| Backend | Python, FastAPI, Uvicorn |
| AI integration | Gemini API, official Google Gen AI SDK |
| Frontend | HTML, CSS, JavaScript |
| Configuration | python-dotenv |
| Session history | Browser `sessionStorage` |
| Usage counters | SQLite locally, Upstash Redis REST API when hosted |

## Architecture

1. FastAPI serves the interface and its assets from `static/`.
2. The browser sends the latest user message and up to 24 preceding messages as JSON to `POST /api/chat`.
3. FastAPI validates the message text and role order. The backend loads the API key from `.env` and sends the conversation to `gemini-3.1-flash-lite`.
4. FastAPI returns the reply as JSON. The browser renders it as plain text and saves the completed turn in the current tab's session storage.

| Path | Purpose |
| --- | --- |
| `app.py` | FastAPI routes, request validation, retries, and error handling |
| `gemini_connection.py` | API key loading and Gemini SDK client setup |
| `usage_limits.py` | Local SQLite and hosted Redis implementations for per-client and daily counters |
| `serve.py` | Server launcher with configurable host and port |
| `static/` | Chat interface markup, styles, and browser logic |
| `test_gemini_connection.py` | Optional command-line connection diagnostic that makes live Gemini requests |
| `requirements.txt` | Pinned Python dependencies |
| `.env.example` | Shareable configuration template with a placeholder |

## Installation

You need Python 3.14 (the version used to test the project) and a Gemini API key. Run these commands from the project folder in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If you do not already have a `.env` file, copy the template:

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

Edit `.env` locally and set `GEMINI_API_KEY` to your own key. Keep the real key in `.env` and share only the placeholder in `.env.example`.

## Usage

Start the server from the project folder:

```powershell
.\.venv\Scripts\python.exe -B serve.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000/) in your browser. Type a message and click **Send** or press **Enter**. Use **Shift+Enter** for a new line and **New Chat** to clear the conversation. Press **Ctrl+C** in PowerShell to stop the server.

Starting the server and opening the page are local operations. Sending a valid chat message sends its text and recent context to the Gemini API and uses your Gemini project's quota.

## Vercel configuration

Use the repository root and the FastAPI framework preset. Vercel loads the exported `app` from `app.py` and installs `requirements.txt`. The Python version is pinned in `.python-version`. The existing FastAPI static mount serves the HTML, CSS, and JavaScript, so the UI and API use the same origin and need no frontend build command. See the [Vercel FastAPI guide](https://vercel.com/docs/frameworks/backend/fastapi) and [FastAPI static file support](https://vercel.com/changelog/fastapi-frontends-and-static-files-served-from-the-cdn).

Set these values in the Vercel project's environment settings for each hosted environment you use. Keep the Gemini key, app access code, and Redis token server-side. Process environment variables take precedence over the local `.env`.

| Variable | Value or behavior |
| --- | --- |
| `APP_MODE` | Set to `hosted` for production and preview. Vercel production and preview also select hosted mode automatically when system variables are exposed. |
| `APP_ALLOWED_HOSTS` | Comma-separated hostname allowlist, without schemes, ports, or wildcards. Vercel's deployment, branch, and production hostname variables are added automatically when available. Set this explicitly for custom domains or when those variables are disabled. |
| `GEMINI_API_KEY` | Your Gemini API key. Set this as a secret in the provider's dashboard. |
| `CHAT_ACCESS_CODE` | A unique, randomly generated shared code of at least 24 printable ASCII characters without spaces. Set this as a secret and share it privately with authorized users. |
| `UPSTASH_REDIS_REST_URL` | HTTPS REST endpoint from the Upstash database dashboard. |
| `UPSTASH_REDIS_REST_TOKEN` | Upstash REST token with write access. Set this as a secret. |
| `CHAT_RATE_LIMIT` | Positive integer for chat requests per client IP per fixed minute. Default is `10`. Authentication failures also count. |

Vercel runs the app directly, so `HOST`, `PORT`, and `serve.py` are for running your own server. Local development uses SQLite, with optional `CHAT_USAGE_DB` to override the default `.chat-state/usage.sqlite3`. For a self-managed hosted server, use `APP_MODE=hosted`, the Redis settings above, and set `HOST`, `PORT`, and optional `TRUSTED_PROXY_IPS` for your ingress arrangement.

`GET /health` checks that the app is responding without contacting Redis or Gemini. On Vercel with system variables exposed, the per-client rate limiter uses Vercel's forwarded client IP and groups requests with no valid IP into one bucket. See [Vercel request headers](https://vercel.com/docs/headers/request-headers).

When the hosted chat asks for the access code, enter it in the password field and press **Send** again. The page sends the code in a request header and keeps it in the open page only. It is not saved with the chat history. Keep that header out of proxy logs and request tracing.

## Limits and restarts

- The app allows **30 Gemini attempts per UTC calendar day**. Each attempt is reserved before the SDK call, including retries and attempts that fail during transport. A hosted diagnostic configured with the same Redis database uses the same budget. Direct calls made elsewhere are outside this budget.
- In hosted mode, a Redis Lua script checks, increments, and expires each counter in one atomic operation. All instances using the same Upstash database share the same quota, even after a cold start or redeploy. Use the same database across preview and production if both must share one cap. Different databases, a flush, or eviction of the quota key can reset or split that budget. See the [Upstash REST API docs](https://upstash.com/docs/redis/features/restapi).
- Locally, SQLite counters survive restarts while the same file is retained. The per-IP limiter uses fixed minute windows, so traffic can arrive on both sides of a minute boundary and users behind a shared NAT may share a bucket.
- Limit violations return HTTP `429` with `Retry-After`. Missing Redis configuration or a Redis failure returns HTTP `503` before an unreserved Gemini call. The hosted app never falls back to SQLite.
