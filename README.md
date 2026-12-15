# Groww Weekly Review Pulse

Turn public Groww Play Store reviews into a weekly one-page pulse, then append it to an existing Google Doc and email it to yourself via the hosted MCP server.

**Product:** Groww (`com.nextbillion.groww`, `en_IN`)  
**Stack:** Python 3.11+, local theme clustering, Groq LLM report, MCP Docs/Gmail delivery

## 1. Place the public export

Put a public Groww review export at:

```text
data/raw/groww_reviews.csv
```

CSV or JSON is fine. Expected fields when available: `rating`, `title`, `text`, `reviewed_at` (or equivalent column names). Use public export data only — the pipeline never logs into the Play Store.

To fetch a fresh public export covering roughly the last 8–12 weeks (no store login):

```text
pip install google-play-scraper
python scripts/fetch_public_reviews.py --weeks 12
```

## 2. Configure environment

Copy `.env.example` to `.env` and set:

| Variable | Required for | Notes |
| --- | --- | --- |
| `GROQ_API_KEY` | Report + LLM validation | Required from Phase 4 onward |
| `GROQ_MODEL` | Optional | Default `openai/gpt-oss-120b` (30 RPM / 1K RPD / 8K TPM / 200K TPD) |
| `GROQ_BASE_URL` | Optional | Default Groq OpenAI-compatible URL |
| `MCP_SERVER_URL` | Docs/Gmail | Default `https://mcp-server-git-main-mustafahita94.vercel.app/mcp` |
| `MCP_API_KEY` | Docs/Gmail | Bearer token for the hosted MCP server |
| `GOOGLE_DOC_ID` | Docs | Existing Google Doc **id** (not a URL) |
| `DRAFT_RECIPIENT` | Gmail | Bare self/alias email address |

Never commit `.env`. Google OAuth stays inside the hosted MCP server ([mustafahita94/MCP-Server](https://github.com/mustafahita94/MCP-Server)); this app only calls MCP tools.

## 3. Install

```text
pip install -e .
pip install -e ".[dev]"
```

## 4. Run

Local analysis (cleaned artifacts only):

```text
python -m pulse run --export data/raw/groww_reviews.csv --weeks 10
```

`--weeks` accepts 8–12 (default 10).

Publish to Docs and email via MCP:

```text
python -m pulse run --export data/raw/groww_reviews.csv --weeks 10 --publish-docs --send-email
```

Safe previews (no provider write):

```text
python -m pulse run --export data/raw/groww_reviews.csv --weeks 10 --publish-docs --send-email --docs-dry-run --gmail-dry-run
```

Docs use `update_google_doc` with `append_and_format` (period heading + section headings + bold theme names). Gmail uses `send_email` with `body_format: html` so the note is scannable in the inbox, including a Doc link.

## 5. Where to find results

| Output | Path / location |
| --- | --- |
| Sanitized reviews | `data/processed/reviews_sanitized.json` |
| Theme summary | `output/theme_summary.json` |
| Weekly pulse | `output/weekly_pulse.md` |
| Run summary (counts, validation, delivery) | `output/run_summary.json` |
| Doc index (id, URL, `request_id`) | `output/doc_index.json` |
| Doc link | Printed on success; also in `output/doc_index.json` → `document_url` |
| Email message id | Printed on success; also in `output/run_summary.json` → `email_message_id` |

Inspect cleaned artifacts after a run:

```text
python scripts/verify_phase9.py
```

Same-period re-runs reuse MCP `request_id` values keyed by period end (`pulse-docs-<date>`, `pulse-email-<date>`) so retries can deduplicate; a new period end produces a new append/send.

## Hosted MCP endpoint

```text
https://mcp-server-git-main-mustafahita94.vercel.app/mcp
```

Tools used: `update_google_doc`, `send_email`.

## Deploy (Vercel UI + Render API)

See `deployment-plan.md` for the full plan. Code support:

| Piece | Path |
| --- | --- |
| FastAPI backend | `src/pulse/api.py` |
| Render Blueprint | `render.yaml` / `Procfile` |
| Frontend | `frontend/` |
| Vercel run proxy | `frontend/api/runs.js` |

### Run API locally

```text
pip install -e ".[dev]"
set RUN_API_KEY=dev-local-run-key
set PYTHONPATH=src
uvicorn pulse.api:app --reload --port 8000
```

Health: `GET http://127.0.0.1:8000/health`  
Trigger (protected): `POST /runs` with header `X-API-KEY`.

### Run frontend locally

```text
cd frontend
copy .env.example .env
npm install
npm run dev
```

`VITE_API_BASE_URL` points at the Render/local API. Browser run triggers go to `/api/runs` (Vite proxies locally; Vercel serverless proxies in production) so `RUN_API_KEY` never ships to the client.
