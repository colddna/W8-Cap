# Capstone — FastAPI + MongoDB + React

A minimal full-stack app: a React (Vite) frontend calls a FastAPI backend, which checks its connection to MongoDB and searches the Merced College (MCCD) documents (a vector store built from five PDFs).

| Layer    | Tech                         | Hosting |
|----------|------------------------------|---------|
| Frontend | React 19 + Vite              | Vercel  |
| Backend  | Python 3.12, FastAPI, PyMongo (async) | Render  |
| Database | MongoDB (document store), e.g. MongoDB Atlas | Atlas |
| Search   | Chroma vector store, all-MiniLM-L6-v2 embeddings | In the repo (`chroma_store/`), opened by the backend |

## Folder structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            # App factory: CORS, lifespan (DB connect/close), router mount
│   │   ├── core/
│   │   │   ├── config.py      # Settings read from environment variables / .env
│   │   │   ├── logging.py     # log.debug/info/warn/error(event, details) -> one JSON line
│   │   │   └── middleware.py  # Logs request_start / request_done / request_failed
│   │   ├── db/mongodb.py      # Mongo client lifecycle, get_db(), ping()
│   │   ├── api/
│   │   │   ├── router.py      # /api prefix; register every resource router here
│   │   │   └── routes/
│   │   │       ├── health.py  # GET /api/health
│   │   │       └── search.py  # POST /api/search
│   │   ├── models/            # Future: Pydantic document schemas, one file per resource
│   │   └── services/
│   │       └── search.py      # Opens the Chroma store at startup, runs queries
│   ├── requirements.txt
│   ├── .python-version        # Python version used by Render
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/client.js      # All backend calls; reads VITE_API_BASE_URL
│   │   ├── lib/log.js         # log.debug/info/warn/error(event, details); level from VITE_LOG_LEVEL
│   │   ├── App.jsx            # Health-check result, search box and results
│   │   └── main.jsx
│   ├── index.html
│   ├── vite.config.js
│   ├── package.json
│   └── .env.example
├── scripts/                   # Corpus pipeline (see "Search pipeline" below)
│   ├── convert_mccd.py        # MCCD PDFs -> clean Markdown (OCR for the contract)
│   ├── chunk_markdown.py      # Clean Markdown -> JSONL chunks
│   ├── clean_corpus.py        # Trailhead originals -> lowercase plain text
│   ├── chunk_document.py      # One cleaned Trailhead file -> JSONL chunks
│   ├── ingest_chroma.py       # Chunks -> embeddings -> chroma_store/
│   ├── hybrid_search.py       # Search by meaning and matching words (same file as the backend's)
│   ├── view_store.py          # Count, list, show and search the store
│   ├── ask.py                 # Answer a question from the store with Claude (command line)
│   └── requirements-ingest.txt
├── mccd-corpus-clean/         # Clean Markdown (the PDFs in mccd_corpus/ are not committed)
├── mccd-chunks/               # 662 chunks as JSONL, one file per document
├── trailhead-corpus-clean/    # Cleaned documents (originals in trailhead-corpus/ are not committed)
├── trailhead-chunks/          # 181 chunks as JSONL, one file per document
├── chroma_store/              # The vector store; committed so Render can serve search
├── render.yaml                # Render Blueprint for the backend
├── .gitattributes             # Marks chroma_store/ as binary
└── .gitignore                 # Excludes .env files, venvs, node_modules, build output
```

**Adding a resource later** (e.g. `items`): create `models/item.py` (schema), `services/item_service.py` (uses `get_db()["items"]`), `api/routes/items.py` (endpoints), then add one `include_router` line in `api/router.py`. On the frontend, add functions to `src/api/client.js`.

## Environment variables

| File | Variable | Purpose |
|------|----------|---------|
| `backend/.env` | `MONGODB_URI` | MongoDB connection string (contains credentials — never commit) |
| | `MONGODB_DB_NAME` | **Required.** `capstone_dev` locally, `capstone` in production (see below) |
| | `CORS_ORIGINS` | Comma-separated origins allowed to call the API |
| | `LOG_LEVEL` | `debug` locally, `info` in production (default `info`) |
| | `CHROMA_PATH` | Optional. Vector store folder (default: `chroma_store/` at the repo root) |
| | `CHROMA_COLLECTION` | Optional. Collection name (default `mccd`) |
| | `ANTHROPIC_API_KEY` | Only for `scripts/ask.py`; the API does not read it (never commit) |
| `frontend/.env.local` | `VITE_API_BASE_URL` | Backend base URL, no trailing slash |
| | `VITE_LOG_LEVEL` | `debug`, `info` (default), `warn`, `error` or `silent`. Set in Vercel for production; read at build time |

Copy the examples and fill in real values:

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
```

`frontend/.env.local` is optional locally: without it, the frontend calls `http://localhost:8000`.

### Development vs. production databases

Local development and the Render deployment share one MongoDB cluster (the same `MONGODB_URI`) but use **separate databases**, so test data never mixes with real data:

| Environment | Where it's set | `MONGODB_DB_NAME` |
|-------------|----------------|-------------------|
| Development (your machine) | `backend/.env` | `capstone_dev` |
| Production (Render) | Render → Environment | `capstone` |

`MONGODB_DB_NAME` has no default in the code: if it is missing, the app refuses to start rather than guessing which database to use.

MongoDB creates a database the first time data is written to it, so neither appears in Atlas until the app saves something. To reset development data, drop `capstone_dev` in Atlas; production is unaffected.

## Run locally

Prerequisites: **Python 3.12–3.14**, Node 20+, and a MongoDB instance (a free MongoDB Atlas cluster, or local `mongodb://localhost:27017`).

> Python 3.15 does not work yet: Chroma depends on `onnxruntime`, which has no 3.15 build, so `pip install` fails. Render uses 3.12 (`backend/.python-version`).

**Backend** (terminal 1):

```bash
cd backend
uv venv --python 3.14 .venv     # or, if your default Python is 3.12-3.14: python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
uv pip install -r requirements.txt   # or, with a python -m venv: pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

On startup the terminal shows `search_store_opened` with `"chunks": 662` before `app_started`. Startup takes a few seconds because the embedding model loads; the first run downloads it (~80 MB) to `~/.cache/chroma`.

**Frontend** (terminal 2):

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

## Verify all layers are communicating

1. **Backend → Database:** open http://localhost:8000/api/health
   - Healthy (HTTP 200): `{"status": "ok", "api": "ok", "database": "connected"}`
   - DB unreachable (HTTP 503): `{"status": "degraded", "api": "ok", "database": "error: ServerSelectionTimeoutError"}` (takes ~5 s)
2. **Frontend → Backend:** open http://localhost:5173. The page should list `Backend API: ok` and `Database: connected`.
   - `Backend: unreachable` means the backend isn't running, `VITE_API_BASE_URL` is wrong, or CORS is blocking the request (check the browser console; make sure the frontend's origin is in `CORS_ORIGINS`).
3. **Search:** on http://localhost:5173, ask "how many days of bereavement leave do I get?". You should get 5 passages, with "ARTICLE 22 - LEAVES" first.
4. **Ask:** ask "work from home stipend". You should get the $500 answer with its source underneath. "where do I get my parking pass" should get the "I don't know" line in a gray box. Each question is a paid Claude call.
5. Interactive API docs: http://localhost:8000/docs

## Search

`POST /api/search` returns the 5 best passages. It ranks them two ways and merges the rankings: by meaning (embeddings) and by matching words (BM25), which handles numbers such as "range 22". The code is `hybrid_search.py`, kept as identical copies in `scripts/` and `backend/app/services/`.

```bash
curl -X POST http://localhost:8000/api/search -H "Content-Type: application/json" -d '{"query": "how many days of bereavement leave do I get?"}'
```

```json
{"query": "how many days of bereavement leave do I get?",
 "results": [{"id": "2024_2027_contract-s086-p1", "source": "2024_2027_contract.md",
              "section": "ARTICLE 22 - LEAVES", "part": 1, "parts": 2,
              "distance": 0.4145, "text": "Merced College CSEA Chapter 274 Contract 2024-2027 > ARTICLE 22 - LEAVES > 22.3 BEREAVEMENT LEAVE\n\n..."}, ...]}
```

`distance` is cosine distance: lower means closer in meaning. Results are in order of the merged ranking, so distances may not be. Search always returns 5 passages, even for a question the documents can't answer, so a high distance is a sign of a weak match.

| Response | Meaning |
|----------|---------|
| 200 | Results returned |
| 422 | Empty question, or longer than 500 characters |
| 503 | `search is not available`: the vector store was not found at startup (the rest of the API keeps working) |

Use `http://` for localhost and `https://` for Render; sending `https://` to localhost gives an SSL `WRONG_VERSION_NUMBER` error.

## Ask

`POST /api/ask` answers a question from the documents, and only from them. It gets the same 5 passages as search from the `mccd` collection, labels each with its document and section, and sends them to Claude (`claude-opus-5-5`) with the same rules as `scripts/ask.py`. The code is `backend/app/services/ask.py`.

```json
{"question": "work from home stipend"}
```

```json
{"answer": "Employees assigned to work primarily from home ... receive a one-time $500.00 stipend ...",
 "source": "CSEA Contract 2024-2027, Section: Article 16: Pay and Allowances, Subsection: Work-From-Home Stipend"}
```

When the passages don't contain the answer, `answer` is exactly `I don't know, the documents I have don't cover that.` and `source` is `null`. That is a normal 200 response, and the page shows it as one.

| Response | Meaning |
|----------|---------|
| 200 | Answered, or "I don't know" |
| 422 | Empty question, longer than 500 characters, or declined by Claude's safety filter |
| 429 | Question limit reached: 5 a minute per visitor, 100 a day in total (`ASK_PER_MINUTE`, `ASK_PER_DAY`) |
| 502 | The Claude API failed (for example a rejected key, or the spending limit was reached) |
| 503 | `ANTHROPIC_API_KEY` is not set, or the vector store was not found |

Each question is a paid Claude call. The limits are counted in memory and start over when the server restarts, so also set a monthly spending limit in the Claude Console.

### Search pipeline

The store is built offline, then committed. The document text it is built from (`mccd-corpus-clean/` and `mccd-chunks/`) stays on the local computer and is not committed. The website and `ask.py` search only the `mccd` collection:

| Step | Command (from the repo root) | Output |
|------|------------------------------|--------|
| 1. Convert | `python scripts/convert_mccd.py` (needs `pymupdf`, `rapidocr`, `onnxruntime`) | `mccd-corpus-clean/*.md`; OCR results are cached in `mccd-ocr/` (not committed) |
| 2. Chunk | `.venv-ingest/Scripts/python.exe scripts/chunk_markdown.py mccd-corpus-clean mccd-chunks` | `mccd-chunks/*.jsonl` |
| 3. Embed + load | `.venv-ingest/Scripts/python.exe scripts/ingest_chroma.py --chunks-dir mccd-chunks --collection mccd` | `chroma_store/`, collection `mccd`, 662 chunks |

Chunks never cross a heading and start with their document and section title. They stay under 1,000 characters and 250 tokens (the embedding model ignores text past 256). Each pay range and job title is its own chunk. Pay steps blacked out in the PDFs are left out.

The earlier Trailhead collection is still in the store but is not searched. It was built like this (steps 4 and 5 now read `mccd`):

| Step | Command (from the repo root) | Output |
|------|------------------------------|--------|
| 1. Clean | `python scripts/clean_corpus.py trailhead-corpus trailhead-corpus-clean` | Lowercase plain text; `pricing.csv` skipped |
| 2. Chunk | `python scripts/chunk_document.py trailhead-corpus-clean/<file>.txt` (flags per file, below) | `trailhead-chunks/<file>.jsonl` |
| 3. Embed + load | `.venv-ingest/Scripts/python.exe scripts/ingest_chroma.py` | `chroma_store/`, collection `trailhead`, 181 chunks |
| 4. Inspect | `.venv-ingest/Scripts/python.exe scripts/view_store.py [list\|show <id>\|search]` | Count, chunk list, one chunk, or interactive search |
| 5. Ask | `.venv-ingest/Scripts/python.exe scripts/ask.py "question"` | An answer from the documents, then its source line (see below) |

Chunk flags: the policy and FAQ need none. The handbook uses `--by-chapter --chapter "a note before you begin" --chapter "a few final notes" --not-heading "greta & cal"`, and the operations manual uses `--by-chapter --chapter "about this manual" --chapter "questions?"`.

Chunks are 800–1,000 characters (802 on average), prefixed with their section title, with whole-sentence overlap of about 11% inside a section. FAQ question-and-answer pairs are never split.

The ingestion environment is separate from the backend's: create it once with `uv venv --python 3.14 .venv-ingest`, then `uv pip install --python .venv-ingest/Scripts/python.exe -r scripts/requirements-ingest.txt`.

### Asking questions (command line)

`scripts/ask.py` turns search into answers. It takes the 5 best chunks, labels each with its document and section, and sends them to Claude (`claude-opus-5-5`) as the only allowed context. The prompt forbids outside knowledge, requires a 1-2 sentence answer followed by a `Reference:` line naming the document and section (two sources go on one line, separated by ` - `), and requires the exact reply `I don't know, the documents I have don't cover that.` when the chunks don't contain the answer. When they cover only part of a question, the answer ends with a short note such as "The documents don't cover how to apply."

```text
> .venv-ingest/Scripts/python.exe scripts/ask.py "how many days of bereavement leave do I get?"
<1-2 sentences, leading with the figure or rule>
Reference: CSEA Contract 2024-2027, Section: Article 22: Leaves, Subsection: 22.3 Bereavement Leave
```

It needs `ANTHROPIC_API_KEY` in `backend/.env`, and each question is one paid Claude API call. If Claude's safety filter declines, the request retries on a fallback model in the same call (`fallbacks: "default"`).

**After changing any chunks**, rerun step 3 and commit `chroma_store/`, then redeploy Render (see Deploy). The backend only reads the store; it never writes to it.

## Logging

The backend writes one JSON line per event to stdout, which Render collects under **Logs**:

```json
{"ts": "2026-12-24T20:10:12.343+00:00", "level": "info", "event": "request_done", "details": {"method": "GET", "route": "/api/health", "status": 200, "ms": 936.9}}
```

Call it from anywhere in the backend:

```python
from app.core.logging import log
log.info("item_created", {"item_id": item_id})
```

| Event | Level | When |
|-------|-------|------|
| `app_started` / `app_stopped` | info | Startup (with database name and log level) / shutdown |
| `request_start` / `request_done` | info | Every request, from middleware: method, route, status, ms |
| `request_failed` | error | A route raised: error type and message; the client gets a 500 |
| `request_failed_trace` | debug | Full traceback for the same failure (dev only) |
| `db_ping_failed` | warn | Health check could not reach MongoDB |
| `health_checked` | debug | Every health check (used to prove the dev/prod split) |
| `search_store_opened` | info | Startup found the vector store: collection and chunk count |
| `search_store_missing` | warn | Startup found no vector store; `/api/search` returns 503 |
| `search_done` | info | Every search: the question and the number of results |
| `ask_done` | info | Every answer: the question, whether it was answered, and the source |
| `ask_limited` / `ask_declined` | warn | A question limit was reached / Claude's safety filter declined |
| `ask_failed` | error | The Claude API failed: error type and status only |

**Rules: never log secrets.** Log facts and IDs, never request bodies, headers, query strings, tokens or the MongoDB URI. The middleware logs only the path, and settings errors hide input values so a bad config cannot print the connection string.

One deliberate exception: `search_done` and `ask_done` log the question itself (up to 500 characters), so requests can be traced end to end. Whatever a user types into the Ask or Search box ends up in the logs.

### Requests, errors and latency in production

In Render → your service → **Logs**, search:
- `request_done`: how many requests (each has `status` and `ms`, so you can see how slow)
- `request_failed`: how many errors
- `"status": 5`: server-error responses
- `search_done`: every search, with its question and result count

### Proving dev and prod never mix

Same code, different config:

| | Dev sandbox | Production |
|---|---|---|
| Runs on | your machine | Render + Vercel |
| Database | `capstone_dev` | `capstone` |
| `LOG_LEVEL` | `debug` | `info` |
| Secrets live in | `backend/.env` (git-ignored) | Render / Vercel dashboards only |

To check: call `/api/health` in both. Locally the terminal shows a `health_checked` debug line; in Render's logs it is absent, and only `request_start` / `request_done` appear. The `app_started` line in each also shows which database that world uses.

## Deploy

### 1. MongoDB Atlas
1. Create a cluster and a database user.
2. Under **Network Access**, allow Render to connect (simplest: `0.0.0.0/0`; Render's free tier has no fixed outbound IPs).
3. Copy the `mongodb+srv://...` connection string.

### 2. Backend on Render
Push the repo to GitHub, then either:

- **Blueprint:** Render dashboard → **New → Blueprint** → select the repo. It reads `render.yaml` and prompts for `MONGODB_URI`, `CORS_ORIGINS` and `ANTHROPIC_API_KEY`.
- **Manual:** **New → Web Service** → select the repo, then set:
  - Root Directory: `backend`
  - Runtime: Python
  - Build Command: `pip install -r requirements.txt`
  - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - Health Check Path: `/api/health`
  - Environment: `MONGODB_URI`, `MONGODB_DB_NAME=capstone` (the production database), `CORS_ORIGINS`, `ANTHROPIC_API_KEY` (for `/api/ask`), `LOG_LEVEL=info`

Until the frontend exists, set `CORS_ORIGINS` to `http://localhost:5173`. Check `https://<your-service>.onrender.com/api/health`.

Render clones the whole repo, so the backend finds `chroma_store/` at the repo root; the logs should show `search_store_opened` with 662 chunks. Because the Root Directory is `backend`, a push that only changes files outside it (such as `chroma_store/`) may not trigger a deploy: use **Manual Deploy → Deploy latest commit**. Chroma and the embedding model use a lot of the free tier's 512 MB of memory, so watch for out-of-memory restarts.

### 3. Frontend on Vercel
1. Vercel → **Add New → Project** → import the repo.
2. Root Directory: `frontend` (Vite is auto-detected: build `npm run build`, output `dist`).
3. Environment variable: `VITE_API_BASE_URL=https://<your-service>.onrender.com`
4. Deploy. Vite bakes env vars in at build time, so redeploy after changing it.

### 4. Connect them
In Render, set `CORS_ORIGINS` to your Vercel URL, e.g. `https://your-app.vercel.app,http://localhost:5173`, and save (Render redeploys). Open the Vercel URL: it should show `Database: connected`, and a search should return 5 passages.

> Render's free tier sleeps after inactivity, so the first request can take ~1 minute.
