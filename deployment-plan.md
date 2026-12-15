# Deployment Plan: Vercel (Frontend) + Railway (Backend)

Target architecture for **Groww Weekly Review Pulse**.

| Piece | Host | Role |
| --- | --- | --- |
| UI (`frontend/`) | **Vercel** | Dashboard, pulse, themes, quotes, actions, history, settings |
| Pulse API + pipeline (`src/pulse`) | **Railway** | HTTP API that runs the weekly analysis and returns/publishes results |
| Docs + Gmail MCP | **Already on Vercel** | `update_google_doc` / `send_email` — do not redeploy here |

```text
Browser  →  Vercel (static UI)
                │
                │  HTTPS  /api/*
                ▼
            Railway (FastAPI + pulse pipeline)
                │
                ├── Groq API (LLM report)
                └── Hosted MCP (Docs + Gmail)
```

---

## 0. Why this split

- **Vercel** is ideal for the Stitch/Vite static UI (CDN, free SSL, fast deploys).
- **Railway** is better for the Python pipeline: longer runtimes, env secrets, disk for export/artifacts, cron if you want weekly auto-runs.
- Your current backend is a **CLI** (`python -m pulse run`). Railway needs a thin **HTTP API** in front of that CLI/pipeline so the Vercel UI can call it.

**Do not** put Groq / MCP keys in the frontend. Secrets live only on Railway (and GitHub if you use Actions later).

---

## 1. Prerequisites

1. GitHub (or GitLab) repo with this project pushed (`.env` **not** committed).
2. Accounts: [Vercel](https://vercel.com), [Railway](https://railway.app).
3. Working local run:
   ```text
   python -m pulse run --export data/raw/groww_reviews.csv --weeks 10
   ```
4. Secrets ready (from `.env.example`):
   - `GROQ_API_KEY`, optional `GROQ_MODEL`, `GROQ_BASE_URL`
   - `MCP_SERVER_URL`, `MCP_API_KEY`, `GOOGLE_DOC_ID`
   - `DRAFT_RECIPIENT`
5. A public review export strategy for Railway (see §4.3).

---

## 2. Target end state

| Capability | Who does it |
| --- | --- |
| Open dashboard at `https://your-app.vercel.app` | Vercel |
| Load latest pulse metrics / themes / quotes | UI → Railway `GET` APIs |
| Click **Run weekly pulse** | UI → Railway `POST /runs` |
| Append Doc + send Gmail | Railway pipeline → existing MCP |
| Optional Monday auto-run | Railway Cron → `POST /runs` or CLI command |

---

## 3. Phase A — Backend API on Railway (build first)

Your repo today exposes a CLI only. Before deploy, add a small API layer that reuses `run_pipeline`.

### 3.1 Add a FastAPI (or Flask) wrapper

Suggested layout:

```text
src/pulse/api.py          # FastAPI app
Procfile or railway.toml  # start command
requirements additions    # fastapi, uvicorn[standard]
```

Suggested endpoints (keep them small):

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Railway + Vercel health checks |
| `GET` | `/pulse/latest` | Latest pulse JSON for the dashboard |
| `GET` | `/themes` | Theme summary |
| `GET` | `/runs` | Run history (from `output/run_summary.json` + history store) |
| `POST` | `/runs` | Trigger a pipeline run (`weeks`, `publish_docs`, `send_email`) |
| `GET` | `/runs/{id}` | Status of an in-flight / past run |

Implementation notes:

- Call existing `run_pipeline(...)` — do **not** reimplement clustering/LLM.
- Protect `POST /runs` with a shared secret header, e.g. `X-API-KEY` / `RUN_API_KEY`, so random internet traffic cannot burn Groq credits.
- Enable **CORS** for your Vercel domain only (and `http://localhost:5173` for local UI).
- Return JSON shaped for the UI (reuse fields already in `output/weekly_pulse.md`, `theme_summary.json`, `run_summary.json`).

### 3.2 Railway project setup

1. Create a new Railway project → **Deploy from GitHub** → select this repo.
2. Set **Root Directory** to repo root (Python package lives in `src/`).
3. Start command (example):
   ```text
   uvicorn pulse.api:app --host 0.0.0.0 --port $PORT
   ```
4. Ensure `PYTHONPATH=src` (or install with `pip install -e .` in build).
5. Attach a **public HTTPS domain** (Railway provides `*.up.railway.app`).

### 3.3 Railway environment variables

Set in Railway → Variables (never in Vercel frontend):

| Variable | Required |
| --- | --- |
| `GROQ_API_KEY` | Yes |
| `GROQ_MODEL` | Optional |
| `GROQ_BASE_URL` | Optional |
| `MCP_SERVER_URL` | Yes |
| `MCP_API_KEY` | Yes |
| `GOOGLE_DOC_ID` | Yes (for Docs publish) |
| `DRAFT_RECIPIENT` | Yes (for email) |
| `RUN_API_KEY` | Yes (protect trigger endpoint) |
| `CORS_ORIGINS` | Yes — e.g. `https://your-app.vercel.app,http://localhost:5173` |
| `WINDOW_WEEKS` | Optional default `10` |

### 3.4 Review data on Railway

Pick one approach:

| Option | Pros | Cons |
| --- | --- | --- |
| **A. Bundle a sanitized sample CSV** in `data/raw/` for demos | Simple | Not live data |
| **B. Fetch public reviews at run start** (`scripts/fetch_public_reviews.py`) | Fresher | Longer runs; respect ToS / rate limits |
| **C. Upload CSV to Railway volume / object storage** | Controlled | Slightly more ops |

**Recommendation for course/demo:** start with **B** (fetch on run) or **A** (fixture), then harden later.

### 3.5 Optional: Railway Cron

Add a Railway cron service (or scheduled job) weekly, e.g. Monday 08:00 IST:

```text
curl -X POST https://YOUR-RAILWAY-URL/runs \
  -H "X-API-KEY: $RUN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"weeks":10,"publish_docs":true,"send_email":true}'
```

Or run the CLI directly as the cron command if you prefer no HTTP for schedules.

### 3.6 Backend acceptance checks

- [ ] `GET /health` → `200`
- [ ] `POST /runs` without API key → `401`
- [ ] `POST /runs` with key → creates pulse artifacts / returns run id
- [ ] With publish flags → Doc updated + email via MCP
- [ ] No PII in API responses
- [ ] CORS allows only configured Vercel origin

---

## 4. Phase B — Frontend on Vercel

### 4.1 Wire UI to Railway

Today the Stitch UI is static HTML with hard-coded sample metrics. Before or right after first Vercel deploy:

1. Add a small config, e.g. `frontend/config.js`:
   ```js
   window.PULSE_API_BASE = 'https://YOUR-SERVICE.up.railway.app'
   // RUN key must NOT be embedded for public sites.
   // Prefer: Vercel serverless proxy, or Railway-only cron + public read APIs.
   ```
2. Prefer this safe pattern:
   - **Public read:** `GET /pulse/latest`, `GET /themes` (no secret)
   - **Trigger run:** either
     - only from Railway cron, **or**
     - via a tiny **Vercel serverless function** that holds `RUN_API_KEY` server-side and forwards to Railway

Do **not** put `RUN_API_KEY` or Groq/MCP keys in browser JS.

### 4.2 Vercel project setup

1. Import the same GitHub repo in Vercel.
2. Configure:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Env vars on Vercel (public / non-secret only), e.g.:
   - `VITE_API_BASE_URL=https://YOUR-SERVICE.up.railway.app`
4. Deploy → note the production URL (`*.vercel.app`).
5. Update Railway `CORS_ORIGINS` to include that URL; redeploy Railway if needed.

### 4.3 Frontend acceptance checks

- [ ] Dashboard loads over HTTPS
- [ ] Navigation across all 8 screens works
- [ ] Metrics load from Railway (or graceful empty state)
- [ ] “Run weekly pulse” works only through the secured path (proxy or cron)
- [ ] No secrets visible in browser Network/Sources

---

## 5. Phase C — Connect the two (integration)

1. Deploy Railway API first; confirm `/health` and `/pulse/latest`.
2. Deploy Vercel UI pointing at Railway base URL.
3. Fix CORS if browser blocks requests.
4. Run one end-to-end flow:
   - Trigger run (secured) → wait → refresh dashboard → confirm themes/quotes/actions → confirm Doc/email if enabled.
5. Optionally add Railway cron for weekly automation.

```text
Order of operations
1. API wrapper in repo
2. Railway deploy + secrets
3. Verify API
4. Vercel deploy + VITE_API_BASE_URL
5. CORS + E2E
6. Cron (optional)
```

---

## 6. Repo / config files to add (implementation checklist)

When you execute this plan in code, add:

| File | Purpose |
| --- | --- |
| `src/pulse/api.py` | FastAPI app |
| `requirements.txt` or `pyproject.toml` deps | `fastapi`, `uvicorn` |
| `railway.toml` or `Procfile` | Start command / healthcheck |
| `frontend/vercel.json` (optional) | SPA/static headers if needed |
| `frontend` API client helpers | `fetch(`${API}/pulse/latest`)` |
| Optional `api/` Vercel function | Secure proxy for `POST /runs` |

Keep `.env` out of git. Use Railway Variables + Vercel Env.

---

## 7. Cost / free-tier expectations

| Host | Free expectation |
| --- | --- |
| Vercel Hobby | Enough for this static UI |
| Railway trial / free credits | Enough for light weekly runs; watch usage after trial |
| Groq | Separate API quota |
| MCP on Vercel | Already deployed |

If Railway credits run out, fall back to local CLI runs; UI can still show last published Doc link.

---

## 8. Security checklist

- [ ] `.env` never committed
- [ ] Groq / MCP / `RUN_API_KEY` only on Railway (or Vercel **server** functions)
- [ ] CORS locked to Vercel + localhost
- [ ] API responses anonymized (same PII rules as pulse)
- [ ] Rate-limit or auth on `POST /runs`
- [ ] Review CSV has no usernames/emails in committed fixtures

---

## 9. Suggested execution order (your next work sessions)

1. **Session 1 — API:** Add FastAPI wrapper + local `uvicorn` test against existing pipeline.
2. **Session 2 — Railway:** Deploy backend, set secrets, verify `/health` and one full run.
3. **Session 3 — UI wiring:** Point frontend at Railway read APIs; secure run trigger.
4. **Session 4 — Vercel:** Deploy frontend; CORS; E2E demo.
5. **Session 5 — Polish:** Railway cron, empty/loading/error states, run history persistence.

---

## 10. Decision summary

| Question | Answer |
| --- | --- |
| Frontend where? | **Vercel** (`frontend/`) |
| Backend where? | **Railway** (FastAPI + existing `pulse` pipeline) |
| Docs/Gmail where? | Existing **MCP on Vercel** (unchanged) |
| Put whole project on Vercel? | **No** |
| Put API keys in frontend? | **No** |
| First deploy? | Railway API → then Vercel UI |

---

## 11. Implementation status (in repo)

Code for this plan is in place:

| Item | Location |
| --- | --- |
| FastAPI backend | `src/pulse/api.py` |
| Run history store | `src/pulse/run_store.py` |
| Dashboard JSON artifact | `output/pulse_latest.json` (written by pipeline) |
| Railway | `railway.toml`, `Procfile`, `nixpacks.toml` |
| Frontend API client | `frontend/config.js`, `frontend/api.js`, `frontend/app.js` |
| Vercel run proxy | `frontend/api/runs.js`, `frontend/vercel.json` |
| API tests | `tests/test_api.py` |

**Your next steps (accounts / deploy only):**

1. Push repo to GitHub  
2. Create Railway service from repo → set secrets → deploy  
3. Create Vercel project with root `frontend` → set `VITE_API_BASE_URL`, `RAILWAY_API_BASE_URL`, `RUN_API_KEY`  
4. Add the Vercel URL to Railway `CORS_ORIGINS`  
5. Smoke-test `/health`, dashboard load, and one secured run  
