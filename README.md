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

## Architecture

1. FastAPI serves the interface and its assets from `static/`.
2. The browser sends the latest user message and up to 24 preceding messages as JSON to `POST /api/chat`.
3. FastAPI validates the message text and role order. The backend loads the API key from `.env` and sends the conversation to `gemini-3.1-flash-lite`.
4. FastAPI returns the reply as JSON. The browser renders it as plain text and saves the completed turn in the current tab's session storage.

| Path | Purpose |
| --- | --- |
| `app.py` | FastAPI routes, request validation, retries, and error handling |
| `gemini_connection.py` | API key loading and Gemini SDK client setup |
| `usage_limits.py` | SQLite-backed per-client rate limit and shared daily call counter |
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

## Hosted configuration

Set the following values in your hosting provider's environment settings. Process environment variables take precedence over values in the local `.env`. Keep secrets out of source control and configure the public site to use HTTPS before sharing it.

| Variable | Value or behavior |
| --- | --- |
| `APP_MODE` | Set to `hosted` in production. Startup requires a valid access code and explicit allowed hostnames. |
| `APP_ALLOWED_HOSTS` | Comma-separated hostname allowlist. Enter hostnames without schemes, ports, or wildcards. |
| `GEMINI_API_KEY` | Your Gemini API key. Set this as a secret in the provider's dashboard. |
| `CHAT_ACCESS_CODE` | A unique, randomly generated shared code of at least 24 printable ASCII characters without spaces. Set this as a secret and share it privately with authorized users. |
| `HOST` | Defaults to `127.0.0.1`. Set to `0.0.0.0` if the hosting platform requires it. |
| `PORT` | Defaults to `8000`. Use the platform-provided port when available. |
| `CHAT_RATE_LIMIT` | Positive integer for chat requests per client IP per fixed minute. Default is `10`. Authentication failures also count. |
| `CHAT_USAGE_DB` | Absolute path to a SQLite file on a writable persistent volume. Defaults to `.chat-state/usage.sqlite3` in the project directory. |
| `TRUSTED_PROXY_IPS` | Optional comma-separated ingress proxy IPs or networks you control. Forwarded client addresses are ignored unless this is configured. |

Use `python -B serve.py` as the hosting start command after installing the requirements. Point the platform's health probe at `GET /health` using an allowed host. It checks that the application is responding and does not contact Gemini or expose configuration.

When the hosted chat asks for the access code, enter it in the password field and press **Send** again. The page sends the code in a request header and keeps it in the open page only. It is not saved with the chat history. Keep that header out of proxy logs and request tracing.

## Limits and restarts

- The app allows **30 Gemini attempts per UTC calendar day**, shared by all users and workers using the same database. Each attempt is reserved before the SDK call, including retries and attempts that fail during transport. The diagnostic script uses the same budget when it points to the same database. Direct calls made elsewhere are outside this budget.
- Both counters survive a server restart when the same database file is retained. An ephemeral filesystem, a new database path, or deleting the file resets the counters. Separate replicas with separate database files each get their own budget. Use one instance with persistent storage for a deployment-wide cap, or replace SQLite with a shared transactional store before scaling across hosts.
- The rate limiter uses fixed minute windows, so traffic can arrive on both sides of a minute boundary. Users behind the same NAT or proxy may share a bucket. Configure forwarded IPs only for trusted ingress and restrict direct access to the backend. This limit is per IP and does not replace an ingress-level abuse control.
- Rate and daily limit errors return HTTP `429` with a `Retry-After` header. If the database cannot be used, chat fails closed before making a Gemini call.
