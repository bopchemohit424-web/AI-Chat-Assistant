# AI Chat Assistant

A local web chat application powered by the **Google Gemini API**. The backend uses **Python** and **FastAPI**. The responsive frontend uses **HTML**, **CSS**, and **JavaScript**.

## Features

- Dark interface with blue accents, a message composer, and a loading indicator.
- Gemini 3.1 Flash-Lite replies with context from recent messages.
- Conversation history survives a refresh in the same browser tab. **New Chat** clears it.
- Input validation, readable error messages, and bounded retries for temporary upstream failures.
- Server-side API key handling using a local `.env` file.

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
.\.venv\Scripts\python.exe -B -m uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000/) in your browser. Type a message and click **Send** or press **Enter**. Use **Shift+Enter** for a new line and **New Chat** to clear the conversation. Press **Ctrl+C** in PowerShell to stop the server.

Starting the server and opening the page are local operations. Sending a valid chat message sends its text and recent context to the Gemini API and uses your Gemini project's quota.
