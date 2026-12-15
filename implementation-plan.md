# Implementation Plan: Groww Weekly Review Pulse

Phase-wise build plan for the system defined in `problemStatement.md` and `architecture.md`.

The finished system imports public Groww Play Store reviews from roughly the last 8–12 weeks, clusters them into at most 5 themes locally, generates the one-page weekly report with Groq LLM (at most 250 words), appends that report to an existing Google Doc through the hosted MCP `update_google_doc` tool, and emails the cleaned note or Doc link to self or an alias through MCP `send_email`.

**Product:** Groww — Stocks, Mutual Fund, IPO  
**Package id:** `com.nextbillion.groww`  
**Locale:** `en_IN`  
**Language:** Python 3.11 or later

## How To Use This Plan

Work through the phases in order. Start a phase only after the previous phase meets its exit criteria. Each phase lists the work, the files it produces, and the checks that close it.

Theme clustering and ranking stay local and deterministic. After themes exist, **weekly report generation** (insights, actions, and the full pulse note) and LLM-assisted validation use Groq. Google Docs and Gmail stay behind the **existing** MCP server ([mustafahita94/MCP-Server](https://github.com/mustafahita94/MCP-Server), hosted at `https://mcp-server-git-main-mustafahita94.vercel.app/mcp`) using `update_google_doc` and `send_email`. Direct Google OAuth or REST clients are outside this plan. The Groq API key is required starting in Phase 4; store it in `.env` as `GROQ_API_KEY` and never commit it. MCP credentials (`MCP_API_KEY`, target `GOOGLE_DOC_ID`) are required starting in Phase 7. The email recipient (`DRAFT_RECIPIENT`) is required starting in Phase 8.

Data ingestion and data cleaning are separate phases. Ingestion loads the public export into raw review records. Cleaning removes identity, redacts sensitive text, strips emojis, discards reviews under 8 words and non-English reviews, and applies the 8–12 week analysis window. Scraping and authenticated store access remain out of scope.

## Phase Overview

| Phase | Name | Outcome |
| --- | --- | --- |
| 0 | Project foundation | Runnable Python package, configuration, theme lexicon, and folders |
| 1 | Data ingestion | Public export loaded into raw review records |
| 2 | Data cleaning | Identity removed, text redacted, emojis stripped, short and non-English reviews discarded, 8–12 week window applied |
| 3 | Theme clustering and ranking | Cleaned in-window reviews assigned to at most 5 Groww themes, ranked, with the top 3 selected |
| 4 | Quotes and LLM report | Local verbatim quotes; Groq LLM generates the weekly report (insights, actions, ≤250-word pulse) |
| 5 | Validation and local artifacts | Local hard checks plus Groq review of the generated report; sanitized artifacts only |
| 6 | Pipeline orchestration | One command runs raw export → clean → theme → LLM report → validate |
| 7 | Google Docs delivery via MCP | Validated LLM report appended to Google Docs via the existing hosted MCP server |
| 8 | Gmail delivery via MCP | Email to self/alias carries cleaned LLM report text or Doc link only |
| 9 | End-to-end verification | Public export yields cleaned artifacts, LLM report Doc, and recipient email with no PII |

```mermaid
flowchart LR
    P0["Phase 0 Foundation"] --> P1["Phase 1 Ingestion"]
    P1 --> P2["Phase 2 Cleaning"]
    P2 --> P3["Phase 3 Themes"]
    P3 --> P4["Phase 4 Pulse"]
    P4 --> P5["Phase 5 Validation"]
    P5 --> P6["Phase 6 Pipeline"]
    P6 --> P7["Phase 7 Docs MCP"]
    P7 --> P8["Phase 8 Gmail send MCP"]
    P8 --> P9["Phase 9 Verification"]
```

## Phase 0: Project Foundation

**Goal:** Create the project skeleton, configuration, and shared models so later phases have a stable place to land.

### Tasks

1. Create the package layout from the architecture:
   - `src/pulse/`
   - `src/pulse/mcp/`
   - `config/`
   - `data/raw/`
   - `data/processed/`
   - `output/`
   - `tests/fixtures/`
2. Add `requirements.txt` with the runtime and test dependencies needed for YAML config, date parsing, and tests.
3. Add package markers: `src/pulse/__init__.py` and `src/pulse/mcp/__init__.py`.
4. Define shared records in `src/pulse/models.py`:
   - raw review
   - sanitized review
   - themed review
   - theme summary
   - quote
   - action idea
   - pulse payload
   - run result
5. Add `config/settings.yaml` with:
   - `app_id`: `com.nextbillion.groww`
   - `locale`: `en_IN`
   - `export_path`: `data/raw/groww_reviews.csv`
   - `window_weeks`: `10`
   - `max_themes`: `5`
   - `top_themes`: `3`
   - `quote_count`: `3`
   - `action_count`: `3`
   - `max_words`: `250`
   - `draft_recipient`: placeholder only; live value comes from `DRAFT_RECIPIENT` in `.env` (Phase 8)
   - `doc_title_prefix`: `Groww Weekly Review Pulse`
   - optional non-secret defaults for later delivery: `mcp_server_url` pointing at `https://mcp-server-git-main-mustafahita94.vercel.app/mcp`, and empty/`null` `doc_id` until `GOOGLE_DOC_ID` is set in `.env`
6. Add `config/themes.yaml` with exactly these five Groww themes and their match phrases:
   - Onboarding and KYC
   - Payments, deposits, and withdrawals
   - Trading, orders, and market data
   - Mutual funds, SIPs, and IPO
   - App reliability, UX, and support
7. Implement `src/pulse/config.py` to load both files and reject:
   - `window_weeks` outside 8–12
   - more than 5 themes
   - `max_themes` above 5
   - `top_themes` above 3
   - `max_words` above 250
8. Add `.env.example` with empty placeholders for secrets used later (do not put real values in git):
   - `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL` (Phase 4+)
   - `MCP_SERVER_URL`, `MCP_API_KEY`, `GOOGLE_DOC_ID` (Phase 7+)
   - `DRAFT_RECIPIENT` (Phase 8+)
9. Add a synthetic fixture at `tests/fixtures/groww_reviews_sample.csv` with invented review text, dates inside and outside the window, and identity columns used only to prove later redaction.
10. Add `.gitignore` entries for raw exports, processed outputs, virtual environments, `.env`, and local recipient/MCP secrets.
11. Add a short `README.md` that names the run command, the public-export input path, and that Docs/Gmail delivery uses the existing hosted MCP server (not a Google REST client in this repo).

### Files

- `requirements.txt`
- `README.md`
- `.gitignore`
- `.env.example`
- `config/settings.yaml`
- `config/themes.yaml`
- `src/pulse/__init__.py`
- `src/pulse/models.py`
- `src/pulse/config.py`
- `src/pulse/mcp/__init__.py`
- `tests/fixtures/groww_reviews_sample.csv`

### Exit Criteria

- Configuration loads with the defaults above.
- A sixth theme or a week count outside 8–12 fails at startup.
- The fixture contains no real reviewer data.
- `data/raw/` is ready for a public export and is excluded from shared artifacts.
- `.env.example` documents Groq and MCP-related keys without secret values.
- `src/pulse/mcp/` exists as a package stub for Phases 7–8 clients against the existing MCP server.

## Phase 1: Data Ingestion

**Goal:** Load a public review export from a local file into raw review records. Keep rating, title, text, and date. Do not clean, redact, or filter the analysis window in this phase.

### Tasks

1. Implement `src/pulse/ingest.py`.
   - Read CSV or JSON from the configured local path.
   - Map export columns onto rating, title, text, and date when those fields exist.
   - Keep unused columns only in temporary `source_fields`.
   - Skip rows that have neither title nor text.
   - Fail with the expected path when the file is missing.
   - Fail when the format cannot be read or no usable text rows remain.
   - Do not log into the Play Store and do not scrape authenticated pages.
   - Do not drop identity fields, redact text, or apply the 8–12 week window here. Those steps belong to Phase 2.
2. Add `tests/test_ingest.py` for field mapping, skipped empty rows, and missing file failure.

### Files

- `src/pulse/ingest.py`
- `tests/test_ingest.py`

### Exit Criteria

- A fixture export yields raw review records with rating, title, text, and date when those fields exist.
- Rows with neither title nor text are skipped.
- A missing export fails and names the expected path.
- Ingestion remains a local public-export read. No store login and no authenticated scraping.
- Identity fields may still be present in temporary `source_fields`. Cleaning starts in Phase 2.
- No processed file is written in this phase.

## Phase 2: Data Cleaning

**Goal:** Remove reviewer identity, redact sensitive text, strip noise, discard low-signal or non-English reviews, assign internal run ids, and retain reviews from the configured 8–12 week window. Later phases receive only cleaned, in-window reviews.

### Tasks

1. Implement `src/pulse/sanitize.py`.
   - Accept raw reviews produced by Phase 1 ingestion.
   - Drop reviewer name, username, image, profile URL, email, device id, user id, and other reviewer identifiers.
   - Redact emails, phone numbers, UPI ids, PAN-like identifiers, account or card number patterns, and URLs that contain personal query data.
   - Remove emojis from title and text. Emoji removal happens before word-count and language checks so discarded and retained reviews are judged on cleaned wording.
   - Discard any review whose combined title and text contain fewer than 8 words after redaction and emoji removal.
   - Discard any review that is not in English after redaction and emoji removal. Keep only English-language reviews for analysis.
   - Assign each remaining review an internal `run_id`.
   - Return only sanitized text for later stages.
   - Fail when no reviews remain after cleaning.
2. Implement `src/pulse/window.py`.
   - Accept sanitized reviews.
   - Parse review dates into calendar dates.
   - Keep reviews inside the configured window, measured backward from the run date.
   - Drop missing or unparseable dates and count them for the run summary.
   - Fail when the filtered set is empty.
   - Record inclusive period start and end.
3. Add tests:
   - `tests/test_sanitize.py` for dropped identity fields, redacted identifiers in title and text, emoji removal, discard of reviews under 8 words, and discard of non-English reviews.
   - `tests/test_window.py` for exclusion of older reviews, rejection of week counts outside 8–12, and empty-window failure.

### Files

- `src/pulse/sanitize.py`
- `src/pulse/window.py`
- `tests/test_sanitize.py`
- `tests/test_window.py`

### Exit Criteria

- Raw ingested reviews become sanitized records with rating, title, text, date, and `run_id`.
- Reviewer names, emails, phone numbers, and device ids are absent from sanitized output.
- Emojis are removed from sanitized title and text.
- Reviews with fewer than 8 words after cleaning are discarded.
- Non-English reviews are discarded; only English reviews continue.
- Only reviews inside the 8–12 week window remain for analysis.
- No processed file is written before sanitization completes.
- Theme clustering and later phases receive cleaned, in-window reviews only.

## Phase 3: Theme Clustering and Ranking

**Goal:** Assign every Phase 2 cleaned, in-window review to one of at most 5 Groww themes, then rank those themes and select the top 3.

Phase 3 does not re-clean raw exports. It receives only sanitized English reviews that already passed identity drop, PII redaction, emoji removal, the 8-word minimum, language filtering, and the 8–12 week window.

**No LLM for theme assignment.** Themes are fixed in `config/themes.yaml`. Classification is local, deterministic lexicon and token scoring. Do not call an LLM, embedding API, or generative model to invent themes or label reviews. That keeps token cost at zero for this stage and makes runs repeatable.

### Theme Strategy On Clean Reviews

Use the cleaned review set as the only clustering input. Matching text is the sanitized title plus sanitized body. Classification technique: rule-based multi-label-capable lexicon scoring that assigns one primary theme per review.

1. **Input contract**
   - Accept `SanitizedReview` records from Phase 2 only.
   - Require English text with at least 8 words after cleaning.
   - Do not read raw `source_fields`, reviewer identity, or pre-clean wording.
2. **Matching text**
   - Build one lowercase matching string from cleaned title and cleaned body.
   - Ignore redaction markers such as `[REDACTED]` so identity placeholders do not score as theme signal.
   - Collapse repeated whitespace before phrase and token matching.
3. **Lexicon scoring against the five Groww themes**
   - Score each cleaned review against `config/themes.yaml` only:
     - Onboarding and KYC
     - Payments, deposits, and withdrawals
     - Trading, orders, and market data
     - Mutual funds, SIPs, and IPO
     - App reliability, UX, and support
   - Prefer multi-word phrase hits over single-token hits.
   - Count each lexicon phrase at most once per review.
   - Because cleaned reviews are English and at least 8 words, rely on phrase presence and token overlap rather than emoji, language detection, or short-noise heuristics.
4. **Assignment rules**
   - Assign the highest-scoring theme.
   - Break ties by stronger multi-word phrase match, then by the stable theme order in `config/themes.yaml`.
   - When no theme clears the minimum match threshold, assign the closest theme by token overlap with that theme’s lexicon.
   - Every cleaned in-window review receives exactly one theme id and match score.
   - Never invent a sixth theme. Unmatched reviews stay inside the five-theme set.
5. **Ranking on themed clean reviews**
   - Rank only themes that received at least one cleaned review.
   - Compute mention count, share of analyzed cleaned reviews, average rating, and 1–2 star count.
   - Score each theme as `mention_count + (negative_review_count * 1.5) + (recent_week_count * 0.5)`.
   - Count a review as recent when it falls in the latest 7 days of the analysis window.
   - Break ties by lower average rating, then by theme name.
   - Return all ranked themes, still at most 5, and the top 3 for the pulse.

### Tasks

1. Implement `src/pulse/cluster.py` using the theme strategy above.
   - Accept cleaned, in-window reviews from Phase 2.
   - Build matching text from sanitized title and body, excluding redaction markers.
   - Score each review against the five theme lexicons.
   - Assign the highest-scoring theme with the tie-break and fallback rules above.
   - Store theme id and match score on the review.
   - Never emit a sixth theme.
   - Fail when theme configuration defines more than 5 themes.
2. Implement `src/pulse/rank.py`.
   - Rank themes from the clustered cleaned reviews using the scoring formula above.
   - Return all ranked themes, still at most 5, and the top 3 for the pulse.
   - Fail when there are no themed reviews.
3. Add `tests/test_cluster.py`.
   - Clustering runs on sanitized fixture reviews, not raw identity-bearing rows.
   - Every cleaned review receives one theme.
   - Redaction markers do not drive theme assignment.
   - The result contains at most 5 themes.
   - The top 3 are a subset of the clustered themes.
   - Ranking follows the score and tie-break rules.

### Files

- `src/pulse/cluster.py`
- `src/pulse/rank.py`
- `tests/test_cluster.py`

### Exit Criteria

- Only Phase 2 cleaned, in-window reviews enter clustering.
- Cleaned fixture reviews cluster into the five Groww themes or a subset of them.
- Unmatched reviews stay inside that five-theme set.
- Theme summaries include count, share, average rating, negative count, and rank.
- The pulse candidates are exactly the top 3 ranked themes.

## Phase 4: Quotes and LLM Weekly Report

**Goal:** Select verbatim quotes locally, then generate the weekly review **report** with Groq LLM from Phase 2 cleaned reviews and Phase 3 ranked themes. The report must include the top 3 themes, 3 anonymized quotes, and 3 action ideas, and stay within 250 words.

Phase 4 does not re-ingest or re-clean raw exports. It does not re-cluster themes. Inputs are themed cleaned reviews, the ranked theme summaries, and the top 3 themes from Phase 3.

**Report generation is LLM-driven (Groq).** After themes exist, Groq writes the weekly report: theme insights, action ideas, and the full scannable note. Quote selection stays local and deterministic so user wording is never invented. Do not use Groq to create themes or to fabricate quotes.

**API key:** Set `GROQ_API_KEY` in `.env` before running this phase. Use `.env.example` as the template. Default model is `openai/gpt-oss-120b` via `GROQ_MODEL`. Optional: `GROQ_BASE_URL` (defaults to `https://api.groq.com/openai/v1`). Fail clearly when the key is missing.

### Report Generation Strategy On Clean Themed Reviews

1. **Input contract**
   - Accept `ThemedReview` records that already passed Phase 2 cleaning and Phase 3 assignment.
   - Accept ranked `ThemeSummary` results and the top 3 pulse themes from Phase 3.
   - Use only sanitized title and body text. Do not read raw `source_fields`, reviewer identity, emoji-bearing originals, or pre-window rows.
   - Treat `[REDACTED]` as non-content: it may remain inside a verbatim span, but a span that is mostly redaction markers is not usable.
   - When calling Groq for report generation, send cleaned theme metrics, recurring lexicon phrases, period facts, and the three selected verbatim quotes only. Never send raw identity fields.
2. **Quote selection from cleaned text (local, no LLM)**
   - Select exactly 3 quotes.
   - Copy each quote as a contiguous span from one sanitized title or body.
   - Prefer one quote from each of the top 3 themes when usable cleaned text exists.
   - Prefer one or two sentences from English cleaned reviews that already meet the Phase 2 8-word minimum.
   - Reject candidate spans shorter than 8 words.
   - Prefer ratings 1–3 when the cleaned review contains a clear complaint; use a higher-rated review only when it states a concrete product signal.
   - Attach rating only. Never attach reviewer name, email, device id, or other identity.
   - Confirm each selected span still occurs exactly in the sanitized source text.
   - Skip a review when redaction removed the useful wording, and choose another cleaned span.
   - Fail when fewer than 3 usable quotes exist. Do not invent wording to fill the gap.
3. **Weekly report generation with Groq (required)**
   - Call Groq to generate the full weekly report as the product deliverable.
   - The report must follow this order: title, period and counts, top 3 themes with one-line insights, 3 quotes, 3 actions.
   - Require the title `Groww Weekly Review Pulse`.
   - Pass period start, period end, cleaned reviews analyzed, and average rating as fixed facts the model must not invent.
   - Ask Groq for exactly 3 concrete actions, one per top theme, grounded in mention count, negative-review count, recent-week count, and recurring lexicon phrases.
   - Ask Groq for one-line insights for each top theme.
   - Inject the three locally selected quotes verbatim; the model must not rewrite them.
   - Keep the report body at or under 250 words.
   - If the report is too long, retry with a shorten instruction or locally trim insights/actions, recount, and if needed choose shorter cleaned quote spans that still meet the 8-word floor.
   - Fail when top-theme evidence is missing, Groq returns unusable output, or the report cannot fit within 250 words without changing quote wording.
4. **Groq client**
   - Implement a small local client such as `src/pulse/llm/groq.py`.
   - Read `GROQ_API_KEY` from the environment.
   - Keep prompts and responses logged only as counts and failure reasons, not as full raw exports.

### Tasks

1. Implement `src/pulse/quotes.py` using the local quote strategy above.
   - Select exactly 3 verbatim spans from Phase 2 sanitized, Phase 3 themed reviews.
   - Prefer one quote per top theme.
   - Enforce the 8-word minimum on selected spans.
   - Verify each span against sanitized source text and skip redaction-damaged reviews.
   - Fail when fewer than 3 usable quotes exist.
2. Implement `src/pulse/llm/groq.py` to call Groq with the configured model and API key.
3. Implement `src/pulse/actions.py` as the Groq-backed action/insight helper used by report generation, or fold that prompting into compose if preferred—either way, actions and insights come from Groq.
4. Implement `src/pulse/compose.py` as the **LLM report generator**: call Groq to produce `weekly_pulse` / report body while keeping quotes verbatim and the body at or under 250 words.
5. Add tests:
   - `tests/test_quotes.py` confirms quotes are contiguous spans of sanitized source text from themed cleaned reviews, spans are at least 8 words, redaction-only spans are skipped, and invented text is not used.
   - `tests/test_compose.py` stubs Groq, confirms the generated report names the top 3 Phase 3 themes, contains 3 verbatim quotes and 3 actions, stays within 250 words, and never sends raw identity fields to the LLM.

### Files

- `src/pulse/quotes.py`
- `src/pulse/llm/__init__.py`
- `src/pulse/llm/groq.py`
- `src/pulse/actions.py`
- `src/pulse/compose.py`
- `.env.example` with `GROQ_API_KEY=`
- `tests/test_quotes.py`
- `tests/test_compose.py`

### Exit Criteria

- Quotes are selected locally from Phase 2 cleaned, Phase 3 themed reviews.
- The weekly report (insights, actions, and full note body) is generated with Groq after themes exist.
- The generated report names the top 3 themes.
- It contains exactly 3 verbatim quotes and exactly 3 action ideas.
- Quotes remain anonymous and are contiguous sanitized spans of at least 8 words.
- Word count is at most 250.
- Missing `GROQ_API_KEY` or a shortfall of usable cleaned quotes stops the run before a successful report.

## Phase 5: Validation and Local Artifacts

**Goal:** Enforce cleaned-data and pulse constraints before anything is published, then write sanitized local outputs only.

Phase 5 validates the Phase 2–4 analysis set. It never writes raw export rows, reviewer identity fields, or pre-clean wording into processed artifacts.

**Hybrid validation:** local hard checks remain authoritative and fail closed. Groq provides an additional semantic review of the **LLM-generated report** after themes and report generation exist. A Groq pass cannot override a failed local hard check.

### Validation Strategy On Clean Data

1. **Local hard checks (required)**
   - Configured weeks are between 8 and 12, and analyzed reviews fall inside that window.
   - Analyzed records are Phase 2 sanitized English reviews with at least 8 words.
   - At most 5 clustered themes; at most 3 highlighted themes from that set.
   - Exactly 3 quotes, each a contiguous span in sanitized source text and at least 8 words.
   - Exactly 3 action ideas tied to a highlighted theme or the cleaned analyzed set.
   - No invented quote wording: each quote must still occur in sanitized source text.
   - Pulse body is at most 250 words.
   - No reviewer name, email, device id, or other identity pattern in the pulse or delivery payloads.
2. **Groq LLM validation of the generated report (required after local hard checks pass)**
   - Send the LLM-generated report plus the fixed facts: top theme names, counts, and the three verbatim quotes.
   - Ask Groq to confirm: the report matches the provided top 3 themes, quotes were not rewritten, actions are concrete and tied to those themes, tone is scannable, and no identity appears.
   - If Groq reports a failure or returns unusable output, validation fails.
   - If `GROQ_API_KEY` is missing, validation fails clearly.
3. **Artifact writing**
   - Write artifacts only after both local and Groq validation succeed.
   - `data/processed/reviews_sanitized.json` contains cleaned reviews only.
   - Theme summary, weekly pulse, and run summary reference cleaned counts and theme ids only.
   - On validation failure, write failure reasons to `output/run_summary.json` and do not write a successful publishable pulse.

### Tasks

1. Implement `src/pulse/validate.py` with the local hard checks above.
2. Add a Groq validation pass that runs only after local hard checks pass.
3. Return a pass result or the list of failed checks from both layers.
4. Implement `src/pulse/artifacts.py` to write, only after validation succeeds:
   - `data/processed/reviews_sanitized.json`
   - `output/theme_summary.json`
   - `output/weekly_pulse.md`
   - `output/run_summary.json`
5. Write failure reasons to `output/run_summary.json` when validation fails, and do not write the publishable pulse as a successful output.
6. Keep logs limited to counts, theme ids, and failure reasons. Do not log raw reviewer identity, uncleaned text, or the API key.
7. Add `tests/test_validate.py` covering invented quote text, a sixth theme, excess words, leftover PII, short quotes, rejection of raw identity-bearing payloads, and a stubbed Groq validation failure/success path.

### Files

- `src/pulse/validate.py`
- `src/pulse/artifacts.py`
- `tests/test_validate.py`

### Exit Criteria

- A valid cleaned pulse writes the four local artifacts only after local and Groq validation both pass.
- Invented quotes, extra themes, excess length, short quotes, leftover identity data, or a failed Groq review fail validation.
- Failed validation leaves Docs and Gmail unpublished (no MCP `update_google_doc` / `send_email` calls).
- Local publish artifacts contain sanitized cleaned text only.

## Phase 6: Pipeline Orchestration

**Goal:** Connect cleaned analysis stages behind one weekly command and stop at the first failing stage.

### Pipeline Strategy On Clean Data

1. Keep ingestion and cleaning as separate stages. Raw export rows never skip Phase 2.
2. Pass only sanitized, in-window reviews into clustering and ranking.
3. Pass only themed cleaned reviews and top themes into local quote selection, then Groq report generation.
4. Validate and write artifacts only after the LLM-generated report is complete.
5. Delivery hooks stay disabled until Phases 7 and 8. When enabled later, they call only the existing hosted MCP tools (`update_google_doc`, then `send_email`) with the validated cleaned report—never raw exports or direct Google APIs.

### Tasks

1. Implement `src/pulse/pipeline.py` in this order:
   - load configuration
   - ingest the export
   - sanitize (identity drop, redaction, emoji removal, short and non-English discard)
   - filter the date window
   - cluster cleaned reviews
   - rank cleaned themes
   - select quotes from sanitized themed text (local)
   - generate the weekly report with Groq (insights, actions, full note)
   - validate cleaned constraints and the generated report
   - write local sanitized artifacts
2. Implement `src/pulse/cli.py` with:

```text
python -m pulse run --export data/raw/groww_reviews.csv --weeks 10
```

3. Accept `--weeks` from 8 through 12, defaulting to 10.
4. Make the package runnable as `python -m pulse`.
5. Return the local pulse path on success.
6. On failure, return the failing stage and reason.
7. Leave MCP delivery hooks in the pipeline, disabled until Phases 7 and 8, so cleaned analysis can be run and inspected locally without requiring `MCP_API_KEY`, `GOOGLE_DOC_ID`, or `DRAFT_RECIPIENT`.
8. Add `tests/test_pipeline.py` for a successful fixture run on cleaned outputs and for fail-closed behavior when sanitization, windowing, or validation fails.

### Files

- `src/pulse/pipeline.py`
- `src/pulse/cli.py`
- `src/pulse/__main__.py`
- `tests/test_pipeline.py`

### Exit Criteria

- One command produces `output/weekly_pulse.md` from the synthetic fixture after cleaning and theming.
- The run summary records window, cleaned review counts, theme ids, and validation status.
- A cleaning or constraint failure stops the pipeline and does not report success.
- The command rejects `--weeks` outside 8–12.
- Local runs succeed without calling the hosted MCP server.

## Phase 7: Google Docs Delivery via MCP

**Goal:** Publish a validated cleaned pulse to Google Docs by calling the existing hosted MCP server already built for this project. Do not build a new Docs MCP server or wire Google Docs REST/OAuth in the Pulse app.

### Existing MCP Server (reuse — do not recreate)

The Docs and Gmail MCP surface is already implemented and deployed. Phase 7 connects the Pulse pipeline to that server as a client.

| Item | Value |
| --- | --- |
| Repo | https://github.com/mustafahita94/MCP-Server |
| Hosted base URL | https://mcp-server-git-main-mustafahita94.vercel.app/ |
| Streamable HTTP MCP endpoint | `https://mcp-server-git-main-mustafahita94.vercel.app/mcp` |
| Docs tool | `update_google_doc` — append and/or format text in an **existing** Google Doc |
| Gmail tool (Phase 8) | `send_email` — used later; not required to finish Phase 7 |
| Auth | Bearer `MCP_API_KEY` in the `Authorization` header (hosted mode) |

Google OAuth, Docs API calls, and credential storage stay inside that MCP server. The Pulse package only discovers tools and invokes `update_google_doc`.

**Tool contract for Phase 7:** The hosted server does not create new Google Docs. Provide a configured `document_id` (Google document id, not a URL). Publish by appending the validated pulse with `mode: "append"` (or `append_and_format` if light heading formatting is needed). Include a unique `request_id` per publish attempt for deduplication. Prefer `dry_run: true` in tests and local smoke checks before a live write.

### Delivery Strategy On Clean Data

1. Publish only after Phase 5 validation succeeds on cleaned analysis outputs.
2. Send the validated pulse body only. Do not upload raw exports, reviewer identity fields, or pre-clean wording.
3. Re-scan the Doc body for PII and identity patterns before the MCP call.
4. Keep local sanitized artifacts if Docs delivery fails.
5. Target the existing hosted MCP endpoint above (overrideable via config for local stdio/dev), not a second Docs integration.

### Tasks

1. Add MCP connection settings to config and `.env.example` (values stay out of git):
   - `MCP_SERVER_URL` defaulting to `https://mcp-server-git-main-mustafahita94.vercel.app/mcp`
   - `MCP_API_KEY` for the Bearer token
   - `GOOGLE_DOC_ID` (or `settings.yaml` `doc_id`) for the existing weekly pulse document
   - Optional: period label / heading text such as `Groww Weekly Review Pulse — <period end>` prepended in the appended body so each week is scannable in the shared Doc
2. Implement `src/pulse/mcp/client.py` as an MCP client against the configured Streamable HTTP endpoint.
   - Authenticate with `Authorization: Bearer <MCP_API_KEY>`.
   - Discover tools and confirm `update_google_doc` is present.
   - Call tools with structured arguments; do not invent a parallel HTTP Docs API client.
3. Do not add a Google OAuth client, refresh-token handling, or Google REST calls as the delivery path in this repo.
4. Implement `src/pulse/mcp/docs.py` against `update_google_doc`.
   - Require a configured existing `document_id`.
   - Append the validated cleaned pulse body (include the period heading in the text payload).
   - Pass a stable or unique `request_id` (for example keyed by period end) so same-week re-runs can rely on MCP deduplication behavior.
   - Return the document id and readable link from the tool result (`documentUrl` / equivalent).
   - Optionally record the last successful period and document id in `output/doc_index.json` for run traceability (not as a substitute for creating Docs).
5. Call the Docs publisher only after validation succeeds.
6. If the hosted MCP server is unreachable, auth fails, or `update_google_doc` is missing/unavailable, keep the local cleaned pulse, mark Docs delivery failed, and do not mark the run complete.
7. Scan the Doc body with the privacy check before the MCP call.
8. Stub MCP calls in tests (including a dry-run shaped `update_google_doc` payload) and assert that the Docs publisher is invoked only for a validated cleaned pulse, with `document_id` and cleaned text only.

### Files

- `src/pulse/mcp/client.py`
- `src/pulse/mcp/docs.py`
- `.env.example` updated with `MCP_SERVER_URL`, `MCP_API_KEY`, and `GOOGLE_DOC_ID`
- `config/settings.yaml` updated with optional `doc_id` / MCP URL defaults as appropriate
- `output/doc_index.json` written at runtime when a publish succeeds

### Exit Criteria

- The Pulse app connects to the existing hosted MCP server at `https://mcp-server-git-main-mustafahita94.vercel.app/mcp` (or the configured override).
- A validated cleaned pulse is appended to the configured Google Doc through `update_google_doc`.
- The appended content includes a clear period heading such as `Groww Weekly Review Pulse — <period end>`.
- The returned document link is available for the Phase 8 email body.
- A Docs/MCP failure leaves the local cleaned pulse on disk and reports delivery failure.
- Application code in this repo does not perform Google authentication or REST delivery; it only uses the existing MCP server as the Docs path.

## Phase 8: Gmail Delivery via MCP

**Goal:** Email the cleaned weekly note or a clear pointer to the Doc to self or an alias by calling `send_email` on the same existing hosted MCP server used in Phase 7. Do not build a separate Gmail MCP server or wire Gmail REST/OAuth in the Pulse app.

### Existing MCP Server (reuse — same as Phase 7)

| Item | Value |
| --- | --- |
| Repo | https://github.com/mustafahita94/MCP-Server |
| Streamable HTTP MCP endpoint | `https://mcp-server-git-main-mustafahita94.vercel.app/mcp` |
| Gmail tool | `send_email` — send one email through the connected Google account |
| Auth | Bearer `MCP_API_KEY` (same client as Phase 7) |
| Recipient config | `DRAFT_RECIPIENT` in `.env` (self or alias; bare email address only) |

Google OAuth and Gmail API calls stay inside that MCP server. The Pulse package reuses `src/pulse/mcp/client.py` and invokes `send_email`.

**Tool contract for Phase 8:** The hosted server’s email tool **sends** mail (`gmail.users.messages.send`). It does not create a Gmail draft object. Address only the configured self/alias from `DRAFT_RECIPIENT`. Use `dry_run: true` in tests and local smoke checks to validate the payload without a provider write. Live weekly runs send to that recipient. Include a unique `request_id` per send attempt for deduplication.

### Delivery Strategy On Clean Data

1. Email content is the validated cleaned pulse text, the Doc link, or both.
2. Do not attach raw export files or include reviewer identity in the email body.
3. Re-scan the email body for PII before the MCP call.
4. Call `send_email` only after validation succeeds, and after Docs delivery has produced a link when the email body depends on that link.
5. Use the same hosted MCP endpoint and API key as Phase 7; only the tool name and arguments change.

### Tasks

1. Confirm `.env` / `.env.example` include `DRAFT_RECIPIENT` and that config loading prefers that env value over a placeholder in `settings.yaml`.
2. Implement `src/pulse/mcp/gmail.py` against `send_email` via the shared MCP client.
   - Set `to` to `[DRAFT_RECIPIENT]` (bare address; no display name).
   - Use the subject `Groww Weekly Review Pulse — <period end>`.
   - Include the cleaned pulse text and the Doc link when the link is available (`body_format: "text"`).
   - Pass a unique `request_id` (for example keyed by period end).
   - Support `dry_run` for tests and safe previews.
   - Return the MCP send receipt (`messageId` / equivalent) for the run summary.
3. If Docs delivery failed and no Doc link exists when the email requires that link, report the failure and do not mark delivery complete.
4. If the hosted MCP server is unreachable, auth fails, or `send_email` is missing/unavailable, keep the local cleaned pulse and any Doc link, and mark email delivery failed.
5. Scan the email body with the privacy check before the MCP call.
6. Connect Docs delivery and Gmail send to `pipeline.py` so a successful weekly run returns the local cleaned pulse path, Doc link, and email message id.
7. Extend pipeline tests so Gmail is called only after validation, stubs use a dry-run shaped `send_email` payload, and the body includes the cleaned note or the Doc link with no raw identity fields.

### Files

- `src/pulse/mcp/gmail.py`
- updated `src/pulse/pipeline.py`
- updated `src/pulse/config.py` (read `DRAFT_RECIPIENT` from env)
- updated `.env.example` with `DRAFT_RECIPIENT=`
- updated `tests/test_pipeline.py`

### Exit Criteria

- The Pulse app reuses the existing hosted MCP client and calls `send_email`.
- A successful live run emails the configured `DRAFT_RECIPIENT`.
- The message contains the cleaned weekly note, the Doc link, or both.
- Tests and smoke checks can exercise the tool with `dry_run: true` without sending.
- A Gmail/MCP failure does not claim the run is complete.
- Application code in this repo does not perform Google authentication or REST delivery; it only uses the existing MCP server as the Gmail path.

## Phase 9: End-to-End Verification

**Goal:** Run the completed pipeline on a public Groww review export and confirm every cleaned-data acceptance condition, including live delivery through the existing hosted MCP server.

### Verification Strategy On Clean Data

1. Confirm Phase 2 cleaning removed identity, emojis, short reviews, and non-English reviews before analysis artifacts are inspected.
2. Confirm Phase 3 themes and Phase 4 quotes/actions come only from that cleaned set.
3. Confirm Docs and Gmail carry the same cleaned pulse, with no PII.
4. Confirm delivery went through the existing MCP server only (`update_google_doc` then `send_email` at `https://mcp-server-git-main-mustafahita94.vercel.app/mcp` or the configured override)—no Google OAuth/REST client in this repo.

### Tasks

1. Place a public Groww Play review export at `data/raw/groww_reviews.csv` or the configured path. Use public export data only.
2. Confirm the export covers roughly the last 8–12 weeks and includes the available review fields, such as rating, title, text, and date.
3. Confirm `.env` has live values for `GROQ_API_KEY`, `MCP_SERVER_URL`, `MCP_API_KEY`, `GOOGLE_DOC_ID` (existing Doc id, not a URL), and `DRAFT_RECIPIENT`.
4. Run:

```text
python -m pulse run --export data/raw/groww_reviews.csv --weeks 10
```

5. Inspect local outputs:
   - sanitized reviews contain no reviewer identity, no emojis, and English text of at least 8 words
   - theme summary contains at most 5 themes derived from cleaned reviews
   - weekly pulse highlights the top 3 themes, 3 verbatim cleaned quotes (≥ 8 words), and 3 action ideas
   - pulse word count is at most 250
6. Confirm the configured Google Doc received an **append** of the cleaned pulse (period heading visible), is readable, and contains no PII.
7. Confirm the Gmail message was sent to `DRAFT_RECIPIENT` (or validated with `dry_run` in a controlled check) and contains the cleaned note or the Doc link.
8. Re-run the same period and confirm MCP `request_id` behavior: retries of the same write are deduplicated as designed; intentional new publishes append again when a new `request_id` is used.
9. Run the test suite and fix any failure in privacy, cleaning filters, theme cap, verbatim quotes, word count, or delivery order.
10. Update `README.md` with the export placement step, required env vars, the run command, the hosted MCP endpoint, and where to find the Doc link and email result.

### Exit Criteria

The project is complete when all of the following are true:

- Public Groww Play Store reviews from about the last 8–12 weeks have been imported and cleaned.
- Cleaned reviews are clustered into no more than 5 themes without LLM labeling.
- A weekly one-page report is generated with Groq LLM and appended into the configured Google Doc via `update_google_doc`, highlighting the top 3 themes, 3 verbatim cleaned quotes, and 3 action ideas.
- The note stays scannable and at most 250 words.
- Artifacts, Docs, and email content contain no PII and no raw uncleaned review payloads.
- A Gmail message to self or an alias (`DRAFT_RECIPIENT`) contains the cleaned weekly note or a clear pointer to it, sent via `send_email`.
- Google Docs and Gmail are reached only through the existing hosted MCP server ([mustafahita94/MCP-Server](https://github.com/mustafahita94/MCP-Server)).
- The full test suite passes.

## Constraint Checklist Across Phases

| Constraint | Where it is implemented | Where it is verified |
| --- | --- | --- |
| Public review exports only | Phase 1 ingestion reads a local file | Phase 9 uses a public export and no store login |
| Reviews from roughly the last 8–12 weeks | Phase 2 window filter | Phase 2 and Phase 9 |
| Clustering uses cleaned reviews only | Phase 3 clusterer accepts Phase 2 sanitized, in-window reviews | Phase 3 tests |
| No LLM for theme classification | Phase 3 lexicon/token scoring only | Phase 3 code review and tests |
| At most 5 themes | Phase 0 theme config and Phase 3 clusterer | Phase 3 tests and Phase 5 validator |
| Pulse highlights the top 3 themes | Phase 3 ranker and Phase 4 composer | Phase 4 tests and Phase 9 Doc review |
| Pulse uses cleaned themed reviews only | Phase 4 quotes and Groq report read Phase 2/3 outputs | Phase 4 tests |
| Weekly report generated with Groq LLM | Phase 4 compose/report generation after themes | Phase 4 tests and Phase 9 Doc review |
| No LLM-invented quotes | Phase 4 local quote selector; Groq must keep quotes verbatim | Phase 4 tests and Phase 5 verbatim check |
| Groq API key required for report and LLM validation | Phase 4 and Phase 5 read `GROQ_API_KEY` | Missing-key failure tests |
| 3 verbatim quotes | Phase 4 quote selector | Phase 4 tests and Phase 5 verbatim check |
| 3 action ideas | Phase 4 Groq report generation | Phase 4 tests and Phase 9 Doc review |
| Note at most 250 words | Phase 4 Groq report generator | Phase 4 tests and Phase 5 length check |
| No PII in any artifact | Phase 2 sanitizer and Phase 5 privacy scan | Phase 2 tests, Phase 5 tests, and Phase 9 inspection |
| Emojis removed from review text | Phase 2 sanitizer | Phase 2 sanitize tests |
| Reviews under 8 words discarded | Phase 2 sanitizer | Phase 2 sanitize tests |
| Non-English reviews discarded | Phase 2 sanitizer | Phase 2 sanitize tests |
| Artifacts store cleaned data only | Phase 5 artifact writer | Phase 5 and Phase 9 inspection |
| Pipeline never skips cleaning | Phase 6 stage order | Phase 6 tests |
| Docs/Gmail receive cleaned pulse only | Phases 7 and 8 publishers | Phase 7–9 privacy scans and inspection |
| Pulse appended to existing Google Doc via `update_google_doc` | Phase 7 Docs MCP publisher using `GOOGLE_DOC_ID` | Phase 9 Doc confirmation |
| Email to self or an alias via `send_email` | Phase 8 Gmail MCP publisher using `DRAFT_RECIPIENT` | Phase 9 email confirmation |
| MCP-first Google integration via existing hosted server | Phases 7 and 8 clients call `update_google_doc` / `send_email` on the deployed MCP server | Review of delivery code and live MCP run against the Vercel endpoint |
| Fail closed before publish | Phase 5 validator and Phase 6 pipeline | Phase 5 and Phase 6 tests |
| No Google OAuth/REST in the Pulse app | Phases 0, 7, and 8 keep Google auth inside the MCP server | Code review of `src/pulse/mcp/` |

## Suggested Build Order Inside Each Phase

Implement the module, add its tests, run those tests, then move to the next module in the same phase. Keep ingestion and cleaning as separate phases. Keep later phases on cleaned, themed outputs only. Keep MCP client work after the local pipeline can produce a validated cleaned pulse, so delivery receives content that already meets the pulse and privacy rules. Do not recreate the Docs/Gmail MCP server—connect Phases 7–8 to the existing hosted deployment.

## Out of Scope

- Play Store login, authenticated review access, or ToS-violating collection
- Direct Google API integration as the primary Docs or Gmail path
- Building a second Docs/Gmail MCP server (reuse the existing hosted server)
- Creating new Google Docs from the Pulse app (the hosted tool appends to an existing `GOOGLE_DOC_ID`)
- Creating Gmail draft objects (the hosted tool sends mail; use `dry_run` for safe previews)
- Emailing anyone other than the configured self/alias `DRAFT_RECIPIENT`
- More than 5 clustering themes
- LLM, embedding API, or generative-model theme discovery or review labeling
- LLM-invented quote wording (quotes stay verbatim from cleaned reviews)
- Stakeholder dashboards beyond the Google Doc and the recipient email
- Committing `GROQ_API_KEY`, `MCP_API_KEY`, or other secrets to the repo
