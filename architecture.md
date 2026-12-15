# Architecture: Groww Weekly Review Pulse

This document is the build architecture for the project described in `problemStatement.md`.

The system turns public Google Play reviews for Groww into a weekly one-page pulse. It clusters reviews into at most five themes, writes a scannable note of at most 250 words, publishes that note to Google Docs, and creates a Gmail draft to self or an alias. Google Docs and Gmail are reached through MCP. The application does not own Google OAuth clients or Google REST calls.

## 1. System Purpose

**Product:** Groww — Stocks, Mutual Fund, IPO  
**Play Store listing:** `https://play.google.com/store/apps/details?id=com.nextbillion.groww&hl=en_IN`  
**Package id:** `com.nextbillion.groww`  
**Locale:** `en_IN`

The pulse answers three questions for Product / Growth, Support, and Leadership:

1. What are users talking about most?
2. What did they actually say?
3. What should the team do next?

A successful run produces:

- A sanitized review set covering roughly the last 8–12 weeks
- At most 5 themes, with the top 3 highlighted
- 3 verbatim, anonymized user quotes
- 3 concrete action ideas grounded in those themes
- A one-page pulse of at most 250 words in Google Docs
- A Gmail draft to self or an alias that contains the note or a clear pointer to the Doc

## 2. Architecture Principles

| Principle | Design consequence |
| --- | --- |
| Public exports only | Reviews enter through a local public export file. The pipeline does not log into the Play Store and does not scrape behind authentication. |
| MCP-first delivery | Document creation and draft creation go through Google Docs and Gmail MCP tools. Direct Google API clients are outside the primary path. |
| Privacy by construction | Identity fields are dropped at ingest. Quote text is redacted before clustering outputs, local artifacts, Docs, or email are written. |
| Deterministic analysis | Date filtering, sanitization, theme assignment, ranking, quote checks, and word-count validation are local and repeatable. |
| Scannable output | The published note stays one page, highlights three themes, and stays within 250 words. |
| Fail closed | A run that breaks theme limits, quote fidelity, word count, or privacy checks does not publish. |

## 3. Context Diagram

```mermaid
flowchart LR
    Export["Public Play review export"] --> Pipeline["Weekly Pulse Pipeline"]
    Config["Run configuration"] --> Pipeline
    Pipeline --> Local["Local pulse artifacts"]
    Pipeline --> DocsMCP["Google Docs MCP"]
    Pipeline --> GmailMCP["Gmail MCP"]
    DocsMCP --> Doc["Google Doc: weekly pulse"]
    GmailMCP --> Draft["Gmail draft to self or alias"]
    Doc --> Readers["Product / Growth, Support, Leadership"]
    Draft --> Owner["Review owner"]
```

External systems and their roles:

| System | Role | Boundary |
| --- | --- | --- |
| Public review export | Source of Groww Play reviews | File input only. Expected fields include rating, title, text, and date when present. |
| Weekly Pulse Pipeline | Import, sanitize, cluster, summarize, validate | Local application boundary. |
| Google Docs MCP server | Create or update the pulse document and return its link | Auth and Google API calls stay inside the MCP server. |
| Gmail MCP server | Create a draft containing the note or a pointer to the Doc | Auth and Google API calls stay inside the MCP server. |
| Stakeholders | Read the published pulse | They consume the Doc. The draft is addressed to self or an alias. |

## 4. Logical Components

```mermaid
flowchart TB
    CLI["CLI / run orchestrator"] --> Ingest["Review importer"]
    Ingest --> Sanitize["PII sanitizer"]
    Sanitize --> Window["Date-window filter"]
    Window --> Cluster["Theme clusterer"]
    Cluster --> Rank["Theme ranker"]
    Rank --> Quotes["Quote selector"]
    Rank --> Actions["Action generator"]
    Quotes --> Compose["Pulse composer"]
    Actions --> Compose
    Compose --> Validate["Constraint validator"]
    Validate --> Store["Artifact writer"]
    Validate --> Deliver["MCP delivery adapter"]
    Deliver --> Docs["Docs publisher"]
    Deliver --> Mail["Gmail draft publisher"]
```

### 4.1 Run orchestrator

Entry point for one weekly run. It loads configuration, executes stages in order, stops on validation failure, and records a run summary.

Responsibilities:

- Resolve the review window, theme limits, word limit, document title, and draft recipient
- Pass sanitized records between stages
- Keep delivery behind successful validation
- Return the local pulse path, Doc link when available, and draft id when available

Suggested command shape:

```text
python -m pulse run --export data/raw/groww_reviews.csv --weeks 10
```

`--weeks` accepts values from 8 through 12. The default is 10.

### 4.2 Review importer

Loads a public export from CSV or JSON.

Responsibilities:

- Read the export without contacting authenticated Play Store surfaces
- Map source columns onto the internal review record
- Preserve rating, title, text, and date when the export provides them
- Reject rows that have neither title nor text
- Keep source row order only as a stable tie-breaker; identity is not retained

Internal record after import, before sanitization is complete:

| Field | Use |
| --- | --- |
| `rating` | Severity and ranking |
| `title` | Theme evidence and quote source |
| `text` | Theme evidence and quote source |
| `reviewed_at` | Window filter and period label |
| `source_fields` | Temporary hold of unused export columns until sanitization drops identity fields |

### 4.3 PII sanitizer

Runs before any analysis artifact is written.

Drop identity fields when present, including:

- reviewer name or username
- reviewer image or profile URL
- email address
- device id
- user id
- any other reviewer identifier supplied by the export

Redact from title and text before quotes are selected:

- email addresses
- phone numbers
- UPI ids
- PAN-like identifiers
- account or card number patterns
- URLs that contain personal query data

A quote may be used only after redaction. If redaction removes the wording that made the snippet useful, the selector skips that review and chooses another verbatim span from a different review. Invented wording is not allowed. Redaction markers may replace identifiers inside an otherwise verbatim span.

Sanitized text is the only text that later stages may persist.

### 4.4 Date-window filter

Keeps reviews from the last 8–12 weeks, measured backward from the run date.

Rules:

- Parse the export date into a calendar date
- Include reviews whose date falls inside the configured window
- Drop reviews with missing or unparseable dates from the analysis set, and count them in the run summary
- If the filtered set is empty, stop before clustering

The pulse header states the inclusive period start and end, plus the number of reviews analyzed.

### 4.5 Theme clusterer

Assigns each sanitized review to one primary theme. The published taxonomy contains at most 5 themes.

Groww-fit seed themes:

| Theme id | Theme name | Typical signals |
| --- | --- | --- |
| `onboarding_kyc` | Onboarding and KYC | signup, KYC, PAN, Aadhaar verification, account opening, login setup |
| `payments_withdrawals` | Payments, deposits, and withdrawals | UPI, add money, deposit, withdrawal, bank transfer, payment failure |
| `trading_orders` | Trading, orders, and market data | buy, sell, order, brokerage, charts, price, F&O, execution |
| `funds_ipo` | Mutual funds, SIPs, and IPO | mutual fund, SIP, redemption, IPO, allotment, NAV |
| `app_support` | App reliability, UX, and support | crash, lag, bug, UI, statement, notification, customer support |

Assignment method:

1. Build a matching text from sanitized title and body.
2. Score the review against each theme lexicon.
3. Assign the highest-scoring theme.
4. If two themes tie, prefer the theme with the stronger phrase match, then the stable theme order above.
5. If no theme scores above the minimum match threshold, assign the review to the closest theme by token overlap so every analyzed review belongs to one of the five themes.
6. Never emit a sixth theme. Unmatched reviews stay inside the five-theme set.

Each assignment stores the theme id, match score, and the sanitized review reference used later for quotes. The reference is an internal run id, not a Play reviewer id.

### 4.6 Theme ranker

Ranks the five themes and selects the top 3 for the written pulse.

Ranking score, highest first:

```text
score = mention_count
      + (negative_review_count * 1.5)
      + (recent_week_count * 0.5)
```

Where:

- `mention_count` is the number of reviews assigned to the theme
- `negative_review_count` is the number of those reviews rated 1 or 2
- `recent_week_count` is the number of those reviews dated in the latest 7 days of the window

Ties break by lower average rating, then by theme name.

The ranker also computes, for each theme:

- review count
- share of analyzed reviews
- average rating
- count of 1–2 star reviews

Only the top 3 themes appear in the pulse. The other themes may remain in the local run summary for audit, still capped at 5 total themes.

### 4.7 Quote selector

Selects exactly 3 quotes.

Rules:

- Each quote is a contiguous span copied from one sanitized review title or body
- Prefer one quote from each of the top 3 themes when each of those themes has usable text
- Prefer spans of one or two sentences, short enough to keep the pulse within 250 words
- Prefer reviews rated 1–3 when they contain a clear complaint, and include a higher-rated review only when it states a concrete product signal
- Reject spans shorter than 8 words unless the whole review is shorter and still meaningful
- Attach rating to the quote. Do not attach reviewer identity, device, or exact personal context
- After selection, verify each quote span still occurs in the sanitized source text

If fewer than 3 usable quotes exist, the run stops and reports the shortfall. The composer does not fill the gap with generated wording.

### 4.8 Action generator

Produces exactly 3 action ideas.

Each action:

- Names one top theme
- States a concrete next step
- Points at the evidence that justifies it, such as review count or a repeated failure mode
- Is written for Product / Growth, Support, or Leadership follow-through

Action text is derived from theme statistics and recurring terms in that theme. It does not quote reviewer identity and does not invent user wording.

Example shape:

```text
Payments, deposits, and withdrawals: review failed add-money and withdrawal cases from the last 10 weeks, then publish the top failure reason to Support.
```

### 4.9 Pulse composer

Builds the one-page note.

Required sections, in order:

1. Title: `Groww Weekly Review Pulse`
2. Period, reviews analyzed, and average rating
3. Top 3 themes, each with count, share, and a one-line insight
4. Three verbatim user quotes
5. Three action ideas

Composition rules:

- Keep the note scannable
- Keep the body at or under 250 words
- Use theme names, counts, and ratings from the analysis
- Use quotes exactly as selected
- Omit usernames, emails, device ids, and other reviewer identifiers
- If the draft exceeds 250 words, shorten insights and action wording, then recount. Quotes stay verbatim; if the note still exceeds the limit, choose shorter quote spans and revalidate

Target layout:

```text
Groww Weekly Review Pulse
Period: <start> to <end>
Reviews analyzed: <n>
Average rating: <x.x>

Top themes
1. <Theme> — <count> reviews (<share>%). <insight>
2. <Theme> — <count> reviews (<share>%). <insight>
3. <Theme> — <count> reviews (<share>%). <insight>

What users said
- "<quote>" (<rating> stars)
- "<quote>" (<rating> stars)
- "<quote>" (<rating> stars)

Next actions
1. <action>
2. <action>
3. <action>
```

### 4.10 Constraint validator

Runs after composition and before any publish step.

| Check | Pass condition |
| --- | --- |
| Window | Configured weeks are between 8 and 12, and analyzed reviews fall inside that window |
| Theme cap | Cluster output contains at most 5 themes |
| Pulse themes | The note highlights at most 3 themes, and each is one of the clustered themes |
| Quotes | Exactly 3 quotes, each present as a contiguous span in sanitized source text |
| Actions | Exactly 3 action ideas, each tied to a highlighted theme or to the analyzed set |
| Length | Pulse body is at most 250 words |
| Privacy | Pulse, local publish artifacts, Doc body, and email body contain no reviewer name, email, device id, or other configured identity pattern |
| Delivery content | The email body contains the pulse text or the Doc link |

A failed check blocks Docs and Gmail delivery and writes the failure reason to the run summary.

### 4.11 Artifact writer

Writes local outputs after validation succeeds:

| Path | Contents |
| --- | --- |
| `data/processed/reviews_sanitized.json` | Sanitized reviews used in the run |
| `output/theme_summary.json` | Up to 5 themes with counts and ranking fields |
| `output/weekly_pulse.md` | The validated pulse text |
| `output/run_summary.json` | Window, counts, validation result, and delivery status |

Raw exports stay under `data/raw/` and are treated as sensitive input because a public export can still contain reviewer display names. Local publish artifacts contain sanitized text only.

### 4.12 MCP delivery adapter

Publishes only a validated pulse.

The adapter discovers tools exposed by the configured Google Docs and Gmail MCP servers, then calls those tools. It does not create an OAuth client, store Google refresh tokens in application code, or call Google REST endpoints as the primary integration.

Docs publisher:

- Creates the weekly pulse document, or updates the document for the same week if a prior document id is stored for that period
- Sets the title to `Groww Weekly Review Pulse — <period end>`
- Writes the validated pulse body
- Returns the document id and readable link

Gmail draft publisher:

- Creates a draft to the configured self address or alias
- Uses the subject `Groww Weekly Review Pulse — <period end>`
- Includes the pulse text and the Doc link when the link is available
- If the Doc link is unavailable because Docs delivery failed, the run reports the failure and does not claim delivery is complete
- Creates a draft only. It does not send the message.

If an MCP server or required tool is unavailable, the local validated pulse remains on disk and the run exits with a delivery error.

## 5. Runtime Sequence

```mermaid
sequenceDiagram
    participant Operator
    participant Orchestrator
    participant Pipeline
    participant Validator
    participant DocsMCP as Google Docs MCP
    participant GmailMCP as Gmail MCP

    Operator->>Orchestrator: Start weekly run
    Orchestrator->>Pipeline: Load export and config
    Pipeline->>Pipeline: Import, sanitize, filter 8-12 weeks
    Pipeline->>Pipeline: Cluster into at most 5 themes
    Pipeline->>Pipeline: Rank top 3, select 3 quotes, draft 3 actions
    Pipeline->>Pipeline: Compose pulse of at most 250 words
    Pipeline->>Validator: Check themes, quotes, length, privacy
    alt Validation fails
        Validator-->>Orchestrator: Stop with failure reason
        Orchestrator-->>Operator: Local failure summary
    else Validation passes
        Validator->>Orchestrator: Validated pulse
        Orchestrator->>DocsMCP: Create or update pulse document
        DocsMCP-->>Orchestrator: Document link
        Orchestrator->>GmailMCP: Create draft to self or alias
        GmailMCP-->>Orchestrator: Draft id
        Orchestrator-->>Operator: Pulse path, Doc link, draft id
    end
```

## 6. Data Flow and Record Shapes

```mermaid
flowchart LR
    Raw["Raw export rows"] --> Safe["Sanitized reviews"]
    Safe --> Themed["Themed reviews"]
    Themed --> Ranked["Ranked themes"]
    Ranked --> Pulse["Validated pulse"]
    Pulse --> Doc["Google Doc"]
    Pulse --> Draft["Gmail draft"]
```

### Sanitized review

```json
{
  "run_id": "r-000123",
  "rating": 2,
  "title": "Withdrawal pending",
  "text": "Withdrawal has been pending since Monday and support has not replied.",
  "reviewed_at": "2026-11-18",
  "theme_id": "payments_withdrawals"
}
```

### Theme summary

```json
{
  "theme_id": "payments_withdrawals",
  "name": "Payments, deposits, and withdrawals",
  "mention_count": 42,
  "share": 0.21,
  "average_rating": 2.4,
  "negative_review_count": 27,
  "rank": 1
}
```

### Pulse payload

```json
{
  "title": "Groww Weekly Review Pulse — 2026-12-11",
  "period_start": "2026-10-02",
  "period_end": "2026-12-11",
  "review_count": 200,
  "average_rating": 3.6,
  "top_themes": [],
  "quotes": [],
  "actions": [],
  "body": "",
  "word_count": 0
}
```

The Doc body and the email body are rendered from this payload after validation.

## 7. Configuration

Configuration lives in `config/settings.yaml` and `config/themes.yaml`. Secrets are not required for analysis. MCP authentication remains with the MCP servers and the host environment.

| Setting | Default | Allowed values |
| --- | --- | --- |
| `app_id` | `com.nextbillion.groww` | Fixed for this project |
| `locale` | `en_IN` | Fixed for this project |
| `export_path` | `data/raw/groww_reviews.csv` | Local public export path |
| `window_weeks` | `10` | Integer from 8 to 12 |
| `max_themes` | `5` | At most 5 |
| `top_themes` | `3` | At most 3 |
| `quote_count` | `3` | Exactly 3 |
| `action_count` | `3` | Exactly 3 |
| `max_words` | `250` | At most 250 |
| `draft_recipient` | Self or alias from local config | Address used only as the draft recipient |
| `doc_title_prefix` | `Groww Weekly Review Pulse` | Document title prefix |

`config/themes.yaml` holds the five Groww theme ids, display names, and match phrases. Adding a sixth theme is rejected at startup.

## 8. Proposed Project Structure

```text
AI Agent/
  Problem Statement.txt
  problemStatement.md
  architecture.md
  README.md
  requirements.txt
  config/
    settings.yaml
    themes.yaml
  data/
    raw/
    processed/
  output/
  src/
    pulse/
      __init__.py
      cli.py
      config.py
      models.py
      ingest.py
      sanitize.py
      window.py
      cluster.py
      rank.py
      quotes.py
      actions.py
      compose.py
      validate.py
      artifacts.py
      pipeline.py
      mcp/
        __init__.py
        client.py
        docs.py
        gmail.py
  tests/
    fixtures/
      groww_reviews_sample.csv
    test_ingest.py
    test_sanitize.py
    test_window.py
    test_cluster.py
    test_quotes.py
    test_compose.py
    test_validate.py
    test_pipeline.py
```

Implementation language: Python 3.11 or later. The analysis stages are plain modules with explicit inputs and outputs so each constraint can be tested without MCP.

## 9. Module Contracts

| Module | Input | Output | Failure |
| --- | --- | --- | --- |
| `ingest.py` | Export path | Raw review records | Missing file, unreadable format, no usable text rows |
| `sanitize.py` | Raw review records | Sanitized review records | None for individual redactions; identity fields are dropped |
| `window.py` | Sanitized reviews, week count, run date | Reviews inside the window | Empty result after filtering |
| `cluster.py` | Windowed reviews, theme config | Reviews with one of at most 5 theme ids | Theme config defines more than 5 themes |
| `rank.py` | Themed reviews | Ranked themes and top 3 | No themed reviews |
| `quotes.py` | Themed reviews, top 3 themes | 3 verbatim quotes | Fewer than 3 usable quotes |
| `actions.py` | Top 3 themes and their evidence | 3 action ideas | Missing theme evidence |
| `compose.py` | Period stats, top themes, quotes, actions | Pulse body and word count | Unable to fit the note within 250 words without altering quotes |
| `validate.py` | Pulse, source reviews, config | Pass or list of failed checks | Any failed check |
| `artifacts.py` | Validated outputs | Local files | Write failure |
| `mcp/docs.py` | Validated pulse | Document id and link | MCP tool missing or call failed |
| `mcp/gmail.py` | Validated pulse, Doc link, recipient | Draft id | MCP tool missing or call failed |
| `pipeline.py` | Run options | Run result | First failing stage |

## 10. Privacy Design

Privacy is applied at the earliest durable boundary.

1. Import may temporarily see export columns.
2. Sanitization drops identity columns before processed files are written.
3. Clustering, ranking, quoting, and composition read sanitized text only.
4. The validator scans the pulse and delivery payloads for identity patterns.
5. Logs record counts, theme ids, and failure reasons. They do not print reviewer names, emails, or full raw rows.

Artifacts that stakeholders see — the Google Doc and the Gmail draft — contain theme statistics, anonymized quotes, and action ideas only.

## 11. Error Handling

| Condition | Behavior |
| --- | --- |
| Export file missing | Stop and name the expected path |
| Export has no reviews in the window | Stop and report the window and zero matching rows |
| More than 5 themes configured | Stop at configuration load |
| Fewer than 3 usable quotes | Stop before composition |
| Quote fails verbatim check | Stop before publish |
| Pulse exceeds 250 words after shortening | Stop before publish |
| Privacy scan finds an identifier | Stop before publish |
| Docs MCP unavailable | Keep the local pulse, mark Docs delivery failed, do not mark the run complete |
| Gmail MCP unavailable | Keep the local pulse and any created Doc link, mark draft creation failed |
| Re-run for the same period | Update the stored document for that period when its id is known; otherwise create a new document and store the new id |

## 12. Security Boundaries

- The application reads a local public export.
- The application does not scrape authenticated store pages.
- Google credentials stay inside the MCP servers and the host connection setup.
- The draft recipient is operational configuration for the owner’s own inbox or alias.
- Raw exports are excluded from shared artifacts.
- Delivery creates a draft. Sending remains a manual action by the recipient.

## 13. Testing Strategy

Tests use a synthetic fixture with invented review text and no real reviewer data.

| Area | What the test proves |
| --- | --- |
| Import | Rating, title, text, and date are mapped; empty text rows are skipped |
| Window | Reviews outside 8–12 weeks are excluded; week counts outside 8–12 are rejected |
| Sanitization | Names, emails, phone numbers, and device ids do not appear in sanitized output |
| Clustering | Every review receives one theme, and the result contains at most 5 themes |
| Ranking | The top 3 are a subset of the clustered themes and follow the ranking score |
| Quotes | Selected quotes are contiguous spans of sanitized source text |
| Composition | The pulse contains top themes, 3 quotes, and 3 actions |
| Length | A composed pulse is at most 250 words |
| Validation | Invented quote text, a sixth theme, excess words, or leftover PII fails the run |
| Delivery contract | Docs and Gmail publishers are called only after validation, and Gmail creates a draft payload that includes the note or the Doc link |

MCP calls are stubbed in unit tests. A live run uses the environment’s Google Docs and Gmail MCP servers.

## 14. Build Sequence

1. Create the project structure, configuration, and theme lexicon.
2. Implement import, sanitization, and the 8–12 week filter.
3. Implement five-theme assignment and ranking.
4. Implement quote selection, action ideas, and pulse composition.
5. Implement constraint validation and local artifact writing.
6. Add the MCP adapter for Google Docs create or update.
7. Add the MCP adapter for Gmail draft creation.
8. Add tests for privacy, theme cap, verbatim quotes, and word count.
9. Run the pipeline on a public Groww review export and confirm the Doc and draft.

## 15. Acceptance Mapping

| Requirement | Architectural coverage |
| --- | --- |
| Import public reviews from roughly the last 8–12 weeks | Review importer, sanitizer, and date-window filter |
| Group reviews into at most 5 themes | Theme clusterer with a five-theme Groww taxonomy |
| Weekly note with top 3 themes, 3 quotes, and 3 action ideas | Ranker, quote selector, action generator, and pulse composer |
| Quotes are verbatim and anonymized | Quote selector plus PII sanitizer and validator |
| Note is scannable and at most 250 words | Pulse composer and word-count check |
| Publish the note where stakeholders can read it | Google Docs MCP publisher |
| Draft an email to self or an alias | Gmail MCP draft publisher |
| Avoid direct credential and REST wiring | MCP delivery adapter as the only Google integration path |
| Use public review exports only | Local export input, with no authenticated store access |
| Keep PII out of every artifact | Sanitization before persistence and privacy scan before delivery |

## 16. Operational Result

One weekly run leaves:

- `output/weekly_pulse.md` with the validated note
- A Google Doc titled for that period, containing the same note
- A Gmail draft to self or an alias with the note and the Doc link
- A run summary with review count, theme counts, validation status, and delivery status

Product / Growth, Support, and Leadership can then read the Doc. The owner can review the draft and send it manually.
