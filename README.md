# Aria

Aria is a personal AI assistant. It chats, keeps a local memory, tracks tasks, transcribes voice on the machine, and can open or search websites in a real browser. The interface sits on an adaptive sky that shifts from day to night with the clock. That sky artwork is original.

Replies, browser planning, and result selection are powered by **Grok** through the [xAI API](https://api.x.ai). The client is the official OpenAI Python SDK pointed at `https://api.x.ai/v1`. The default model id is `grok-4.7`, overridable with `ARIA_MODEL`.

This repository is a public showcase of a project that is still in progress. Several screens are labeled examples. They are described in [Status](#status--roadmap) and are not live integrations.

## Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS
- **Backend:** FastAPI, SQLite (WAL, FTS5)
- **Model:** Grok via the xAI API (`openai` Python client, base URL `https://api.x.ai/v1`)
- **Browser:** Playwright (Chromium) for open, search, screenshots, cancellation, and comparison of prices that were actually read off the page
- **Voice:** optional local [faster-whisper](https://github.com/SYSTRAN/faster-whisper) transcription

## What works today

- Streaming chat when `XAI_API_KEY` is set
- Conversations saved in SQLite
- Memories you type in yourself, searchable with FTS5
- After a chat reply, one short Grok call can save up to three durable preferences or facts. A memory is skipped when its text matches or contains an existing one. Without a key, extraction is skipped and the reply is still saved
- Home **Websuche**: one short Grok call rewrites the query, then Playwright opens a DuckDuckGo results page and returns up to five links it actually saw. Without `XAI_API_KEY` the panel gets a clear error and no browser is opened
- Browser tasks from chat: open a site, search, stop, and compare listed prices on the results that were inspected. Signing in, buying, and booking are refused
- Dictation, if faster-whisper is installed for the configured Python
- The time-of-day sky (`SkyCanvas` plus the `aria-day-sky.webp` / `aria-sky.webp` artwork, with the `part_*.webp` and `sky.webp` assets kept alongside it)

## Status / Roadmap

Aria is not a finished daily driver. The longer plan is in [ROADMAP.md](ROADMAP.md). These parts are stubs or demos and are marked that way in the interface:

- **Task approval does not run the task.** `approve_task()` sets the card to completed and stores a receipt that says nothing was executed. The home button reads "Als erledigt markieren".
- **Home weather, delivery, and news** are hardcoded examples (Example City weather, an Example Product parcel with tracking `EXAMPLE-TRACKING-0000`, sample USD headlines). Each panel is badged "Beispiel". The third-party logos that used to sit on those cards are not in this repo.
- **Project cards** on the Projekte tab are hardcoded examples. Creating and saving projects is not wired up. A fresh database also inserts one example project row.
- A fresh database still seeds three example memories, labeled "Beispiel", so the list is not blank. New memories saved from chat are separate from those rows.
- Email, calendar, background price checks, and phone-ready HTTPS dictation are not built. Binary uploads are stored, but the text model is told it cannot read them.

Home web search and chat browser search both use Playwright. Chat price comparisons use numbers extracted from the page. Shipping and the final total are not verified. Home search does not rank prices; it lists the links from one results page.

## Run it

There is **no authentication**. The default bind is `127.0.0.1`. Do not put this on the public internet until you add your own access control. Chat text is sent to xAI when a key is set.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium

cp .env.example .env
# edit .env and set XAI_API_KEY

cd frontend
npm install
npm run dev
```

In another terminal, from the repo root, with the same virtualenv active:

```bash
uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

The Vite dev server is at `http://localhost:5173` and proxies `/api` to port 8000.

`./run.sh` builds the frontend if `frontend/dist` is missing, activates `.venv` (or `backend/.venv`), and serves the API and the built UI together on port 8000.

### Voice

Transcription shells out to a Python that can `import faster_whisper`. Install it into the API virtualenv, or set `ARIA_WHISPER_PYTHON` to another interpreter that has it. `ARIA_WHISPER_MODEL` defaults to `base`. Without that package, dictation returns an empty transcript.

## Environment

Copy `.env.example` to `.env`. The backend reads it on startup and does not override variables you already exported. Never commit `.env`.

| Variable | Purpose |
| --- | --- |
| `XAI_API_KEY` | Required for live model calls. Create one at [console.x.ai](https://console.x.ai). |
| `ARIA_MODEL` | Chat model. Default `grok-4.7`. |
| `ARIA_PLANNER_MODEL` | Browser planner. Default `grok-4.7`. |
| `ARIA_RESULT_MODEL` | Which search hits match the request. Default `grok-4.7`. |
| `ARIA_REASONING_EFFORT` | Optional: `low`, `medium`, `high`, or `xhigh`. Omitted when unset. |
| `XAI_TIMEOUT_SECONDS` | Request timeout. Default `90`. |
| `ARIA_DB_PATH` | SQLite file. Default `data/aria.db`. |
| `ARIA_WHISPER_PYTHON` | Interpreter for local transcription. Default: the current one. |
| `ARIA_WHISPER_MODEL` | faster-whisper model name. Default `base`. |
| `HOST`, `PORT` | Used by `run.sh`. Default `127.0.0.1:8000`. |

The health endpoint reports the provider as Grok via xAI and says when the API key is missing. It does not call the API.

## Tests

API and planner tests stub the model, so they do not need a key:

```bash
python -m unittest discover -s tests -v
```

`tests/test_browser_actions.py` launches Chromium against a local fixture site. That needs `python -m playwright install chromium`. Frontend stream parsing:

```bash
cd frontend && node --experimental-strip-types --test tests/stream.test.mjs
```

## Layout

```
backend/     FastAPI app, SQLite, Grok client, Playwright handoff
frontend/    React UI and the sky artwork
tests/       API, planner, and browser fixture tests
```

How browser planning chooses an action is described in [backend/REASONING.md](backend/REASONING.md).

## License

[MIT](LICENSE). Copyright 2026.

Inter is bundled with `@fontsource/inter` and is licensed under the SIL Open Font License. The upstream project is [rsms/inter](https://github.com/rsms/inter).
