# Deployment Plan: Vercel (Frontend) + Render (Backend)

Target architecture for **Groww Weekly Review Pulse**.

**Note:** Backend host changed from Railway → **Render** because the Railway free-plan limit was exceeded. The same FastAPI + pulse pipeline deploys on Render with minimal config changes.

| Piece | Host | Role |
| --- | --- | --- |
| UI (`frontend/`) | **Vercel** | Dashboard, pulse, themes, quotes, actions, history, settings |
| Pulse API + pipeline (`src/pulse`) | **Render** | HTTP API that runs the weekly analysis and returns/publishes results |
| Docs + Gmail MCP | **Already on Vercel** | `update_google_doc` / `send_email` — do not redeploy here |

```text
Browser  →  Vercel (static UI)
                │
                │  HTTPS  /api/*
                ▼
            Render (FastAPI + pulse pipeline)
                │
                ├── Groq API (LLM report)
                └── Hosted MCP (Docs + Gmail)
```

---

## 0. Why this split

- **Vercel** is ideal for the Stitch/Vite static UI (CDN, free SSL, fast deploys).
- **Render** fits the Python pipeline: longer request timeouts than typical serverless, env secrets, persistent disk option, and free-tier cron for weekly auto-runs.
- The backend is a FastAPI wrapper around `run_pipeline` so the Vercel UI can call it over HTTPS.

**Do not** put Groq / MCP keys in the frontend. Secrets live only on Render (and in Vercel **server** env for the run proxy).

---

## 1. Prerequisites

1. GitHub (or GitLab) repo with this project pushed (`.env` **not** committed).
2. Accounts: [Vercel](https://vercel.com), [Render](https://render.com).
3. Working local run:
   ```text
   python -m pulse run --export data/raw/groww_reviews.csv --weeks 10
   ```
4. Secrets ready (from `.env.example`):
   - `GROQ_API_KEY`, optional `GROQ_MODEL`, `GROQ_BASE_URL`
   - `MCP_SERVER_URL`, `MCP_API_KEY`, `GOOGLE_DOC_ID`
   - `DRAFT_RECIPIENT`
5. A public review export strategy for Render (see §3.4).

---

## 2. Target end state

| Capability | Who does it |
| --- | --- |
| Open dashboard at `https://your-app.vercel.app` | Vercel |
| Load latest pulse metrics / themes / quotes | UI → Render `GET` APIs |
| Click **Run weekly pulse** | UI → Render `POST /runs` (via Vercel proxy) |
| Append Doc + send Gmail | Render pipeline → existing MCP |
| Optional Monday auto-run | Render Cron Job → `POST /runs` or CLI command |

---

## 3. Phase A — Backend API on Render (build first)

Your repo already has the FastAPI layer that reuses `run_pipeline`. Deploy that on Render.

### 3.1 API layout (already in repo)

```text
src/pulse/api.py          # FastAPI app
Procfile                  # start command (Render can use this)
requirements / pyproject  # fastapi, uvicorn[standard]
```

Optional for Render: add a `render.yaml` Blueprint (see §6) so service + env keys are reproducible.

Suggested endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Render + Vercel health checks |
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

### 3.2 Render project setup

1. Go to [Render Dashboard](https://dashboard.render.com) → **New** → **Web Service**.
2. Connect the GitHub repo for this project.
3. Configure:
   - **Name:** e.g. `groww-pulse-api`
   - **Region:** closest to you (or leave default)
   - **Runtime:** Python 3
   - **Root Directory:** leave blank (repo root; package lives in `src/`)
   - **Build Command:**
     ```text
     pip install -e .
     ```
     (or `pip install -r requirements.txt` if that is how deps are declared)
   - **Start Command:**
     ```text
     PYTHONPATH=src uvicorn pulse.api:app --host 0.0.0.0 --port $PORT
     ```
     Render injects `$PORT` automatically. The existing `Procfile` uses the same pattern.
4. **Instance type:** Free (or Starter if you need always-on / no spin-down).
5. Deploy → note the public URL: `https://YOUR-SERVICE.onrender.com`.

**Free-tier behavior to expect:**

- Service **spins down** after ~15 minutes of idle traffic; first request after idle can take 30–60+ seconds (cold start).
- Health checks and dashboard loads may need a longer timeout on first hit.
- The UI warms `/health` before loading pulse data and retries on timeout.
- `render.yaml` includes an optional **keep-alive cron** (`groww-pulse-keepalive`) that pings `/health` every 12 minutes — set `PULSE_API_BASE_URL` on that cron after the first deploy.
- For demos, hit `/health` once before showing the UI, or **upgrade to Starter** if cold starts are unacceptable.

### 3.3 Render environment variables

Set in Render → Web Service → **Environment** (never in Vercel frontend):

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
| `PYTHONPATH` | Optional if start command already sets `PYTHONPATH=src` |

Mark secrets as **Secret** in the Render UI where available.

### 3.4 Review data on Render

Pick one approach:

| Option | Pros | Cons |
| --- | --- | --- |
| **A. Bundle a sanitized sample CSV** in `data/raw/` for demos | Simple | Not live data |
| **B. Fetch public reviews at run start** (`scripts/fetch_public_reviews.py`) | Fresher | Longer runs; respect ToS / rate limits |
| **C. Upload CSV to Render Disk / object storage** | Controlled | Free tier has limited / paid disk; more ops |

**Recommendation for course/demo:** start with **B** (fetch on run) or **A** (fixture), then harden later.

**Persistence note:** On free Web Services, the filesystem is **ephemeral** — artifacts under `output/` may disappear on redeploy/restart. The API **auto-seeds** `data/fixtures/pulse_latest.json` into `output/` on boot so the dashboard loads instantly after redeploy; click **Run analysis** for live LLM data. For durable live history, add a Render Disk / external store.

### 3.5 Optional: Render Cron Job

Add a [Render Cron Job](https://render.com/docs/cronjobs) weekly, e.g. Monday 08:00 IST (`30 2 * * 1` UTC):

```text
curl -X POST https://YOUR-SERVICE.onrender.com/runs \
  -H "X-API-KEY: $RUN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"weeks":10,"publish_docs":true,"send_email":true}'
```

Or run the CLI as the cron command if you prefer no HTTP for schedules:

```text
PYTHONPATH=src python -m pulse run --weeks 10 --publish-docs --send-email
```

(Set the same env vars on the Cron Job as on the Web Service.)

### 3.6 Backend acceptance checks

- [ ] `GET /health` → `200` (allow for cold start on free tier)
- [ ] `POST /runs` without API key → `401`
- [ ] `POST /runs` with key → creates pulse artifacts / returns run id
- [ ] With publish flags → Doc updated + email via MCP
- [ ] No PII in API responses
- [ ] CORS allows only configured Vercel origin

---

## 4. Phase B — Frontend on Vercel

### 4.1 Wire UI to Render

1. Add / keep config, e.g. `frontend/config.js`:
   ```js
   window.PULSE_API_BASE = 'https://YOUR-SERVICE.onrender.com'
   // RUN key must NOT be embedded for public sites.
   // Prefer: Vercel serverless proxy, or Render-only cron + public read APIs.
   ```
2. Prefer this safe pattern:
   - **Public read:** `GET /pulse/latest`, `GET /themes` (no secret)
   - **Trigger run:** either
     - only from Render Cron Job, **or**
     - via a tiny **Vercel serverless function** that holds `RUN_API_KEY` server-side and forwards to Render

Do **not** put `RUN_API_KEY` or Groq/MCP keys in browser JS.

### 4.2 Vercel project setup

1. Import the same GitHub repo in Vercel.
2. Configure:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Env vars on Vercel (public / non-secret only for `VITE_*`):
   - `VITE_API_BASE_URL=https://YOUR-SERVICE.onrender.com`
   - `PULSE_API_BASE_URL=https://YOUR-SERVICE.onrender.com`
   - `RUN_API_KEY=<same secret as Render>`
4. Deploy → note the production URL (`*.vercel.app`).
5. Update Render `CORS_ORIGINS` to include that URL; redeploy Render if needed.

### 4.3 Frontend acceptance checks

- [ ] Dashboard loads over HTTPS
- [ ] Navigation across all 8 screens works
- [ ] Metrics load from Render (or graceful empty state; tolerate cold start)
- [ ] “Run weekly pulse” works only through the secured path (proxy or cron)
- [ ] No secrets visible in browser Network/Sources

---

## 5. Phase C — Connect the two (integration)

1. Deploy Render Web Service first; confirm `/health` and `/pulse/latest`.
2. Deploy Vercel UI pointing at Render base URL.
3. Fix CORS if browser blocks requests.
4. Run one end-to-end flow:
   - Trigger run (secured) → wait (cold start + pipeline) → refresh dashboard → confirm themes/quotes/actions → confirm Doc/email if enabled.
5. Optionally add Render Cron Job for weekly automation.

```text
Order of operations
1. API wrapper in repo (done)
2. Render Web Service + secrets
3. Verify API (/health, /pulse/latest)
4. Vercel deploy + VITE_API_BASE_URL + run proxy env
5. CORS + E2E
6. Cron Job (optional)
```

---

## 6. Repo / config files to add (implementation checklist)

When you execute this plan in code, use / add:

| File | Purpose |
| --- | --- |
| `src/pulse/api.py` | FastAPI app (exists) |
| `requirements.txt` or `pyproject.toml` deps | `fastapi`, `uvicorn` (exists) |
| `Procfile` | Start command Render can pick up (exists) |
| `render.yaml` | Render Blueprint: web service + env keys (exists) |
| `frontend/vercel.json` (optional) | SPA/static headers if needed |
| `frontend` API client helpers | `fetch(`${API}/pulse/latest`)` |
| Optional `api/` Vercel function | Secure proxy for `POST /runs` |

Keep `.env` out of git. Use Render Environment + Vercel Env.

See repo root `render.yaml` for the live Blueprint (fill secret env vars in the Render dashboard).

---

## 7. Cost / free-tier expectations

| Host | Free expectation |
| --- | --- |
| Vercel Hobby | Enough for this static UI |
| Render Free Web Service | Enough for light weekly demos; **spins down when idle**; cold starts on first hit |
| Render Cron Jobs | Separate free/paid limits — check current Render pricing |
| Groq | Separate API quota |
| MCP on Vercel | Already deployed |

If Render free hours or spin-down become a problem, upgrade the Web Service plan or fall back to local CLI runs; UI can still show last published Doc link.

---

## 8. Security checklist

- [ ] `.env` never committed
- [ ] Groq / MCP / `RUN_API_KEY` only on Render (or Vercel **server** functions)
- [ ] CORS locked to Vercel + localhost
- [ ] API responses anonymized (same PII rules as pulse)
- [ ] Rate-limit or auth on `POST /runs`
- [ ] Review CSV has no usernames/emails in committed fixtures

---

## 9. Suggested execution order (your next work sessions)

1. **Session 1 — API:** FastAPI wrapper + local `uvicorn` (already done — re-verify).
2. **Session 2 — Render:** Create Web Service, set secrets, verify `/health` and one full run (watch cold start).
3. **Session 3 — UI wiring:** Point frontend at Render read APIs; secure run trigger via Vercel proxy.
4. **Session 4 — Vercel:** Deploy frontend; CORS; E2E demo.
5. **Session 5 — Polish:** Render Cron Job, empty/loading/error states (incl. “waking up…”), run history persistence if needed.

---

## 10. Decision summary

| Question | Answer |
| --- | --- |
| Frontend where? | **Vercel** (`frontend/`) |
| Backend where? | **Render** (FastAPI + existing `pulse` pipeline) |
| Why not Railway? | Free-plan limit exceeded — switched to Render |
| Docs/Gmail where? | Existing **MCP on Vercel** (unchanged) |
| Put whole project on Vercel? | **No** |
| Put API keys in frontend? | **No** |
| First deploy? | Render API → then Vercel UI |

---

## 11. Implementation status (in repo)

Code for this plan is in place:

| Item | Location |
| --- | --- |
| FastAPI backend | `src/pulse/api.py` |
| Run history store | `src/pulse/run_store.py` |
| Dashboard JSON artifact | `output/pulse_latest.json` (written by pipeline) |
| Process start | `render.yaml`, `Procfile`, `runtime.txt` |
| Frontend API client | `frontend/config.js`, `frontend/api.js`, `frontend/app.js` |
| Vercel run proxy | `frontend/api/runs.js`, `frontend/vercel.json` |
| API tests | `tests/test_api.py` |

**Your next steps (accounts / deploy only):**

1. Push repo to GitHub  
2. Create Render **Web Service** (or Blueprint from `render.yaml`) → set secrets → deploy  
3. Create Vercel project with root `frontend` → set `VITE_API_BASE_URL`, `PULSE_API_BASE_URL`, `RUN_API_KEY`  
4. Add the Vercel URL to Render `CORS_ORIGINS`  
5. Smoke-test `/health` (allow cold start), dashboard load, and one secured run  
