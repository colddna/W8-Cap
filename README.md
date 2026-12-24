# Capstone — FastAPI + MongoDB + React

A minimal full-stack scaffold: a React (Vite) frontend calls a FastAPI backend, which checks its connection to MongoDB.

| Layer    | Tech                         | Hosting |
|----------|------------------------------|---------|
| Frontend | React 19 + Vite              | Vercel  |
| Backend  | Python 3.12, FastAPI, PyMongo (async) | Render  |
| Database | MongoDB (document store), e.g. MongoDB Atlas | Atlas |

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
│   │   │       └── health.py  # GET /api/health
│   │   ├── models/            # Future: Pydantic document schemas, one file per resource
│   │   └── services/          # Future: business logic / collection access per resource
│   ├── requirements.txt
│   ├── .python-version        # Python version used by Render
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/client.js      # All backend calls; reads VITE_API_BASE_URL
│   │   ├── lib/log.js         # log.debug/info/warn/error(event, details); level from VITE_LOG_LEVEL
│   │   ├── App.jsx            # Displays the health-check result
│   │   └── main.jsx
│   ├── index.html
│   ├── vite.config.js
│   ├── package.json
│   └── .env.example
├── render.yaml                # Render Blueprint for the backend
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

Prerequisites: Python 3.12+, Node 20+, and a MongoDB instance (a free MongoDB Atlas cluster, or local `mongodb://localhost:27017`).

**Backend** (terminal 1):

```bash
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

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
3. Interactive API docs: http://localhost:8000/docs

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

**Rules: never log secrets.** Log facts and IDs, never request bodies, headers, query strings, tokens or the MongoDB URI. The middleware logs only the path, and settings errors hide input values so a bad config cannot print the connection string.

### Requests, errors and latency in production

In Render → your service → **Logs**, search:
- `request_done`: how many requests (each has `status` and `ms`, so you can see how slow)
- `request_failed`: how many errors
- `"status": 5`: server-error responses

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

- **Blueprint:** Render dashboard → **New → Blueprint** → select the repo. It reads `render.yaml` and prompts for `MONGODB_URI` and `CORS_ORIGINS`.
- **Manual:** **New → Web Service** → select the repo, then set:
  - Root Directory: `backend`
  - Runtime: Python
  - Build Command: `pip install -r requirements.txt`
  - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - Health Check Path: `/api/health`
  - Environment: `MONGODB_URI`, `MONGODB_DB_NAME=capstone` (the production database), `CORS_ORIGINS`, `LOG_LEVEL=info`

Until the frontend exists, set `CORS_ORIGINS` to `http://localhost:5173`. Check `https://<your-service>.onrender.com/api/health`.

### 3. Frontend on Vercel
1. Vercel → **Add New → Project** → import the repo.
2. Root Directory: `frontend` (Vite is auto-detected: build `npm run build`, output `dist`).
3. Environment variable: `VITE_API_BASE_URL=https://<your-service>.onrender.com`
4. Deploy. Vite bakes env vars in at build time, so redeploy after changing it.

### 4. Connect them
In Render, set `CORS_ORIGINS` to your Vercel URL, e.g. `https://your-app.vercel.app,http://localhost:5173`, and save (Render redeploys). Open the Vercel URL: it should show `Database: connected`.

> Render's free tier sleeps after inactivity, so the first request can take ~1 minute.
