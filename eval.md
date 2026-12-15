# Evaluation: Groww Weekly Review Pulse

Evaluation rubric for each phase in `implementation-plan.md`. Use it after a phase is built, and again before the next phase starts.

A phase passes only when every required check for that phase passes. A failed required check keeps the phase open. Later phases are not evaluated as complete while an earlier phase is still open.

## How To Evaluate A Phase

1. Confirm the phase files exist.
2. Run the checks listed for that phase.
3. Record the result of each check as `Pass`, `Fail`, or `Blocked`.
4. Mark the phase `Pass` only when every required check is `Pass`.
5. Mark the phase `Blocked` when a required input, fixture, MCP server, or earlier phase is missing.
6. Keep evidence: command output, test names, artifact paths, and any Doc or draft identifiers.

### Result meanings

| Result | Meaning |
| --- | --- |
| Pass | The observed behavior matches the check |
| Fail | The observed behavior misses the check |
| Blocked | The check cannot run because a dependency is missing |
| Not run | The check has not been evaluated yet |

### Phase score

Each phase uses required checks only. Optional notes may be recorded, but they do not change the phase result.

| Phase result | Rule |
| --- | --- |
| Pass | Every required check is Pass |
| Fail | At least one required check is Fail |
| Blocked | No required check failed, and at least one required check is Blocked |
| Not run | No required check has been evaluated |

## Evaluation Record

Fill this table as phases are evaluated.

| Phase | Name | Result | Evidence | Notes |
| --- | --- | --- | --- | --- |
| 0 | Project foundation | Not run | | |
| 1 | Review import and privacy | Not run | | |
| 2 | Theme clustering and ranking | Not run | | |
| 3 | Quotes, actions, and pulse | Not run | | |
| 4 | Validation and local artifacts | Not run | | |
| 5 | Pipeline orchestration | Not run | | |
| 6 | Google Docs delivery via MCP | Not run | | |
| 7 | Gmail draft delivery via MCP | Not run | | |
| 8 | End-to-end verification | Not run | | |

## Phase 0: Project Foundation

**Goal under evaluation:** The project skeleton, configuration, shared models, and fixture exist and enforce the startup limits.

**Depends on:** Nothing.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P0-01 | Package layout | `src/pulse/`, `src/pulse/mcp/`, `config/`, `data/raw/`, `data/processed/`, `output/`, and `tests/fixtures/` exist | Directory listing |
| P0-02 | Dependencies | `requirements.txt` covers YAML config, date parsing, and tests | File contents |
| P0-03 | Package markers | `src/pulse/__init__.py` and `src/pulse/mcp/__init__.py` exist | File listing |
| P0-04 | Shared models | `src/pulse/models.py` defines raw review, sanitized review, themed review, theme summary, quote, action idea, pulse payload, and run result | Model definitions |
| P0-05 | Settings defaults | `config/settings.yaml` sets `app_id` to `com.nextbillion.groww`, `locale` to `en_IN`, `export_path` to `data/raw/groww_reviews.csv`, `window_weeks` to `10`, `max_themes` to `5`, `top_themes` to `3`, `quote_count` to `3`, `action_count` to `3`, `max_words` to `250`, a self or alias `draft_recipient`, and `doc_title_prefix` to `Groww Weekly Review Pulse` | Loaded settings |
| P0-06 | Theme lexicon | `config/themes.yaml` contains exactly five themes: Onboarding and KYC; Payments, deposits, and withdrawals; Trading, orders, and market data; Mutual funds, SIPs, and IPO; App reliability, UX, and support | Theme names and ids |
| P0-07 | Config load | `src/pulse/config.py` loads both config files with the defaults above | Load result |
| P0-08 | Week limit | `window_weeks` of 7 or 13 fails at startup | Error output |
| P0-09 | Theme limit | A sixth theme, or `max_themes` above 5, fails at startup | Error output |
| P0-10 | Pulse limits | `top_themes` above 3, or `max_words` above 250, fails at startup | Error output |
| P0-11 | Synthetic fixture | `tests/fixtures/groww_reviews_sample.csv` uses invented review text, includes dates inside and outside the window, and includes identity columns for later redaction checks | Fixture sample |
| P0-12 | Fixture privacy | The fixture contains no real reviewer names, emails, device ids, or other real identity data | Fixture review |
| P0-13 | Ignore rules | `.gitignore` excludes raw exports, processed outputs, and virtual environments | `.gitignore` contents |
| P0-14 | README start | `README.md` names the run command and the public-export input path | README contents |
| P0-15 | Raw input folder | `data/raw/` exists and raw exports are excluded from shared artifacts | Ignore rules and folder presence |

### Phase 0 pass rule

Phase 0 passes when P0-01 through P0-15 all pass. Configuration must load with the planned defaults, and invalid week counts or a sixth theme must fail at startup.

## Phase 1: Review Import and Privacy

**Goal under evaluation:** A public export loads from a local file, identity is removed, and only reviews inside the configured 8–12 week window remain.

**Depends on:** Phase 0 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P1-01 | Local file input | `src/pulse/ingest.py` reads CSV or JSON from the configured local path | Import result from the fixture |
| P1-02 | Field mapping | Rating, title, text, and date are mapped when the export provides them | Mapped records |
| P1-03 | Temporary source fields | Unused columns stay only in temporary `source_fields` | Record shape before sanitization |
| P1-04 | Empty rows | Rows with neither title nor text are skipped | Count before and after import |
| P1-05 | Missing file | A missing export fails and names the expected path | Error output |
| P1-06 | Unreadable input | An unreadable format, or an export with no usable text rows, fails | Error output |
| P1-07 | Public export boundary | Import does not log into the Play Store and does not scrape authenticated pages | Import code path |
| P1-08 | Identity fields dropped | Reviewer name, username, image, profile URL, email, device id, user id, and other reviewer identifiers are absent after sanitization | Sanitized records |
| P1-09 | Text redaction | Emails, phone numbers, UPI ids, PAN-like identifiers, account or card number patterns, and URLs with personal query data are redacted from title and text | Before and after samples |
| P1-10 | Internal id | Each remaining review receives an internal `run_id` | Sanitized records |
| P1-11 | Sanitized handoff | Later stages receive sanitized text only | Sanitizer output |
| P1-12 | Date parsing | Review dates parse into calendar dates | Parsed dates |
| P1-13 | Window retention | Reviews inside the configured window remain, measured backward from the run date | Filtered set |
| P1-14 | Window exclusion | Reviews outside the 8–12 week window are excluded | Excluded fixture rows |
| P1-15 | Bad dates | Missing or unparseable dates are dropped and counted for the run summary | Drop count |
| P1-16 | Empty window | An empty filtered set fails before clustering | Error output |
| P1-17 | Period bounds | Inclusive period start and end are recorded | Window result |
| P1-18 | Import tests | `tests/test_ingest.py` covers field mapping, skipped empty rows, and missing file failure, and those tests pass | Test output |
| P1-19 | Sanitize tests | `tests/test_sanitize.py` covers dropped identity fields and redacted identifiers, and those tests pass | Test output |
| P1-20 | Window tests | `tests/test_window.py` covers older-review exclusion, rejection of week counts outside 8–12, and empty-window failure, and those tests pass | Test output |
| P1-21 | No early write | No processed file is written before sanitization | File timestamps or write path review |

### Phase 1 pass rule

Phase 1 passes when P1-01 through P1-21 all pass. A fixture export must yield sanitized records with rating, title, text, date, and `run_id`. Reviewer names, emails, phone numbers, and device ids must be absent. Only in-window reviews may remain.

## Phase 2: Theme Clustering and Ranking

**Goal under evaluation:** Every analyzed review is assigned to one of at most 5 Groww themes, themes are ranked, and the top 3 are selected.

**Depends on:** Phase 1 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P2-01 | Matching text | Clustering uses sanitized title and body | Cluster input |
| P2-02 | Lexicon scoring | Each review is scored against the five theme lexicons | Scores or assignment trace |
| P2-03 | Primary theme | Each review is assigned the highest-scoring theme | Themed reviews |
| P2-04 | Tie break | Ties prefer the stronger phrase match, then the stable theme order in `config/themes.yaml` | Tie-case result |
| P2-05 | Unmatched reviews | A review below the minimum match threshold is assigned to the closest theme by token overlap | Unmatched-case result |
| P2-06 | Assignment fields | Each assignment stores theme id and match score | Themed review records |
| P2-07 | Theme cap | The clustered result contains at most 5 themes and never emits a sixth theme | Theme id set |
| P2-08 | Theme coverage | Fixture reviews cluster into the five Groww themes or a subset of them | Theme names |
| P2-09 | Config overflow | Clustering fails when theme configuration defines more than 5 themes | Error output |
| P2-10 | Theme metrics | Each theme summary includes mention count, share, average rating, and count of 1–2 star reviews | Theme summary |
| P2-11 | Ranking score | Themes are scored as `mention_count + (negative_review_count * 1.5) + (recent_week_count * 0.5)` | Score calculation |
| P2-12 | Recent window | A review counts as recent when it falls in the latest 7 days of the window | Recent-count case |
| P2-13 | Rank ties | Ranking ties break by lower average rating, then by theme name | Tie-case ranking |
| P2-14 | Top 3 selection | The ranker returns all ranked themes, still at most 5, and exactly the top 3 for the pulse | Ranked output |
| P2-15 | Empty ranking | Ranking fails when there are no themed reviews | Error output |
| P2-16 | Cluster tests | `tests/test_cluster.py` proves every review receives one theme, the result has at most 5 themes, the top 3 are a subset of the clustered themes, and ranking follows the score and tie-break rules. Those tests pass | Test output |

### Phase 2 pass rule

Phase 2 passes when P2-01 through P2-16 all pass. Unmatched reviews must stay inside the five-theme set. Pulse candidates must be exactly the top 3 ranked themes.

## Phase 3: Quotes, Actions, and Pulse

**Goal under evaluation:** The weekly note contains the top 3 themes, 3 verbatim anonymized quotes, and 3 concrete action ideas, within 250 words.

**Depends on:** Phase 2 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P3-01 | Quote count | Exactly 3 quotes are selected | Selected quotes |
| P3-02 | Verbatim spans | Each quote is a contiguous span copied from one sanitized title or body | Quote and source text |
| P3-03 | Theme coverage | One quote is preferred from each of the top 3 themes when usable text exists | Quote theme ids |
| P3-04 | Quote length | Selected spans are one or two sentences when possible, and spans shorter than 8 words are rejected unless the whole review is shorter and still meaningful | Quote word counts |
| P3-05 | Rating preference | Ratings 1–3 are preferred when the review contains a clear complaint. A higher-rated review is used only when it states a concrete product signal | Selected ratings |
| P3-06 | Quote metadata | Each quote carries rating and no reviewer identity, device, or personal context | Quote records |
| P3-07 | Source check | Each selected span still occurs in the sanitized source text | Verbatim comparison |
| P3-08 | Redaction skip | A review is skipped when redaction removed the useful wording, and another span is chosen | Skip case |
| P3-09 | Quote shortfall | Fewer than 3 usable quotes stops the run before composition | Error output |
| P3-10 | No invented wording | Quote text is not generated or rewritten | Quote and source comparison |
| P3-11 | Action count | Exactly 3 actions are produced | Action list |
| P3-12 | Action grounding | Each action names one top theme, states a concrete next step, and points at review count or a repeated failure mode | Action text |
| P3-13 | Action audience | Each action is usable as follow-through for Product / Growth, Support, or Leadership | Action text |
| P3-14 | Action privacy | Actions contain no reviewer identity and no invented user wording | Action text |
| P3-15 | Missing evidence | Action generation fails when theme evidence is missing | Error output |
| P3-16 | Note order | The note is built as title, period and counts, top 3 themes, 3 quotes, then 3 actions | Pulse body |
| P3-17 | Note header | The title is `Groww Weekly Review Pulse`, and the header includes period start, period end, reviews analyzed, and average rating | Pulse header |
| P3-18 | Theme lines | Each top theme shows count, share, and a one-line insight | Pulse body |
| P3-19 | Quote fidelity | Quotes in the note match the selected quotes exactly | Pulse quotes |
| P3-20 | Word limit | The pulse body is at most 250 words | Word count |
| P3-21 | Shortening | An over-length draft is shortened in insights and actions, then recounted. Shorter quote spans may be chosen. Quote wording stays verbatim | Before and after word counts |
| P3-22 | Unshrinkable note | Composition fails when the note cannot fit within 250 words without changing quote wording | Error output |
| P3-23 | Quote tests | `tests/test_quotes.py` confirms quotes are contiguous spans of sanitized source text, and those tests pass | Test output |
| P3-24 | Compose tests | `tests/test_compose.py` confirms the pulse contains top themes, 3 quotes, and 3 actions, and that the body is at most 250 words. Those tests pass | Test output |
| P3-25 | Anonymous quotes | Quotes in the composed note contain no usernames, emails, device ids, or other reviewer identifiers | Pulse body |

### Phase 3 pass rule

Phase 3 passes when P3-01 through P3-25 all pass. The composed note must name the top 3 themes, contain exactly 3 verbatim quotes and exactly 3 action ideas, keep quotes anonymous, and stay at or under 250 words.

## Phase 4: Validation and Local Artifacts

**Goal under evaluation:** Constraint failures block publish, and a valid pulse writes sanitized local outputs.

**Depends on:** Phase 3 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P4-01 | Window check | Validation requires configured weeks between 8 and 12, and analyzed reviews inside that window | Validator result |
| P4-02 | Theme cap check | Validation requires at most 5 clustered themes | Validator result |
| P4-03 | Highlight check | Validation requires at most 3 highlighted themes, each drawn from the clustered set | Validator result |
| P4-04 | Quote check | Validation requires exactly 3 quotes, each a contiguous span in sanitized source text | Validator result |
| P4-05 | Action check | Validation requires exactly 3 action ideas tied to a highlighted theme or the analyzed set | Validator result |
| P4-06 | Length check | Validation requires a pulse body of at most 250 words | Validator result |
| P4-07 | Privacy check | Validation rejects reviewer name, email, device id, or other identity patterns in the pulse or delivery payloads | Validator result |
| P4-08 | Delivery content check | Validation accepts email body content that can carry the pulse text or the Doc link | Validator result |
| P4-09 | Failure list | A failed validation returns the list of failed checks | Failure output |
| P4-10 | Valid artifacts | After validation succeeds, the run writes `data/processed/reviews_sanitized.json`, `output/theme_summary.json`, `output/weekly_pulse.md`, and `output/run_summary.json` | Artifact paths |
| P4-11 | Failed artifacts | A validation failure writes failure reasons to `output/run_summary.json` and does not write the publishable pulse as a successful output | Run summary |
| P4-12 | Invented quote | Invented quote text fails validation | Test result |
| P4-13 | Sixth theme | A sixth theme fails validation | Test result |
| P4-14 | Excess words | A pulse over 250 words fails validation | Test result |
| P4-15 | Leftover identity | Leftover PII fails validation | Test result |
| P4-16 | Publish hold | Failed validation leaves Docs and Gmail unpublished | Delivery call record or absence of publish |
| P4-17 | Sanitized artifacts | Local publish artifacts contain sanitized text only | Artifact contents |
| P4-18 | Log privacy | Logs record counts, theme ids, and failure reasons, and do not print reviewer names, emails, or full raw rows | Log sample |
| P4-19 | Validation tests | `tests/test_validate.py` covers invented quote text, a sixth theme, excess words, and leftover PII, and those tests pass | Test output |

### Phase 4 pass rule

Phase 4 passes when P4-01 through P4-19 all pass. A valid pulse must write the four local artifacts. Invented quotes, extra themes, excess length, or leftover identity data must fail validation.

## Phase 5: Pipeline Orchestration

**Goal under evaluation:** One weekly command runs analysis from export to validated pulse and stops at the first failing stage.

**Depends on:** Phase 4 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P5-01 | Stage order | `src/pulse/pipeline.py` runs load configuration, import, sanitize, date-window filter, cluster, rank, quote selection, action generation, composition, validation, and local artifact writing, in that order | Pipeline order |
| P5-02 | Run command | `src/pulse/cli.py` supports `python -m pulse run --export data/raw/groww_reviews.csv --weeks 10` | Command help or successful invocation |
| P5-03 | Week option | `--weeks` accepts 8 through 12 and defaults to 10 | Accepted and rejected values |
| P5-04 | Module entry | The package runs as `python -m pulse` through `src/pulse/__main__.py` | Command result |
| P5-05 | Success path | A successful fixture run returns the local pulse path and produces `output/weekly_pulse.md` | Command output and file |
| P5-06 | Run summary | The run summary records window, counts, and validation status | `output/run_summary.json` |
| P5-07 | Failure path | Failure returns the failing stage and reason | Failure output |
| P5-08 | Fail closed | A constraint failure stops the pipeline and does not report success | Failure run result |
| P5-09 | Invalid weeks | The command rejects `--weeks` outside 8–12 | Error output |
| P5-10 | Delivery disabled | Delivery hooks remain disabled until Docs and Gmail phases, so analysis can run locally | Pipeline behavior before delivery is enabled |
| P5-11 | Pipeline tests | `tests/test_pipeline.py` covers a successful fixture run and fail-closed behavior when validation fails, and those tests pass | Test output |

### Phase 5 pass rule

Phase 5 passes when P5-01 through P5-11 all pass. One command must produce `output/weekly_pulse.md` from the synthetic fixture.

## Phase 6: Google Docs Delivery via MCP

**Goal under evaluation:** A validated pulse is created or updated in Google Docs through the environment’s Docs MCP server.

**Depends on:** Phase 5 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P6-01 | MCP client | `src/pulse/mcp/client.py` discovers and calls tools exposed by the configured MCP servers | Client behavior or stubbed discovery |
| P6-02 | MCP-first path | Delivery does not add a Google OAuth client, refresh-token handling, or Google REST calls as the primary path | Delivery code review |
| P6-03 | Document create | A validated pulse creates a Google Doc through MCP | Document id |
| P6-04 | Document update | When a document id is already stored for the same period, the existing document is updated | Stored id and update result |
| P6-05 | Document title | The title is `Groww Weekly Review Pulse — <period end>` | Document title |
| P6-06 | Document body | The document contains the validated pulse body | Document contents |
| P6-07 | Document link | The publisher returns the document id and a readable link | Returned link |
| P6-08 | Period mapping | The period-to-document mapping is stored for same-week re-runs, including `output/doc_index.json` when a document is created | Index contents |
| P6-09 | Validation gate | The Docs publisher is called only after validation succeeds | Stub call record |
| P6-10 | Privacy scan | The Doc body is scanned for identity data before the MCP call | Scan result |
| P6-11 | Docs failure | If the Docs MCP server or required tool is unavailable, the local pulse remains, Docs delivery is marked failed, and the run is not marked complete | Failure result and local pulse path |
| P6-12 | Stubbed tests | MCP calls are stubbed in tests, and those tests show the Docs publisher is invoked only for a validated pulse | Test output |

### Phase 6 pass rule

Phase 6 passes when P6-01 through P6-12 all pass. Application code must not perform Google authentication or REST delivery. A Docs failure must leave the local pulse on disk.

## Phase 7: Gmail Draft Delivery via MCP

**Goal under evaluation:** A Gmail draft to self or an alias is created through MCP and contains the weekly note or a clear pointer to the Doc.

**Depends on:** Phase 6 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P7-01 | Draft recipient | The draft is addressed to the configured self address or alias | Draft recipient |
| P7-02 | Draft subject | The subject is `Groww Weekly Review Pulse — <period end>` | Draft subject |
| P7-03 | Draft content | The draft includes the pulse text and the Doc link when the link is available | Draft body |
| P7-04 | Draft only | Delivery creates a draft and does not send the message | Draft status |
| P7-05 | Missing Doc link | If Docs delivery failed and no Doc link exists, the run reports failure and does not mark delivery complete | Failure result |
| P7-06 | Gmail failure | If the Gmail MCP server or required tool is unavailable, the local pulse and any Doc link remain, and draft creation is marked failed | Failure result |
| P7-07 | Privacy scan | The email body is scanned for identity data before the MCP call | Scan result |
| P7-08 | Pipeline connection | A successful weekly run returns the local pulse path, Doc link, and draft id | Run result |
| P7-09 | Validation gate | Gmail is called only after validation succeeds | Stub call record |
| P7-10 | Draft payload | Pipeline tests show the draft payload includes the note or the Doc link, and those tests pass | Test output |
| P7-11 | Incomplete run | A Gmail failure does not claim the run is complete | Failure result |
| P7-12 | MCP path | Gmail delivery uses the MCP client and does not send through a direct Google API client | Delivery code review |

### Phase 7 pass rule

Phase 7 passes when P7-01 through P7-12 all pass. The message must remain a draft for manual send.

## Phase 8: End-to-End Verification

**Goal under evaluation:** A public Groww review export produces a validated local pulse, a Google Doc, a Gmail draft, and a passing test suite.

**Depends on:** Phase 7 Pass.

### Required checks

| ID | Check | Pass condition | Evidence to keep |
| --- | --- | --- | --- |
| P8-01 | Public export | A public Groww Play review export is placed at `data/raw/groww_reviews.csv` or the configured path | Export path |
| P8-02 | Export source | The input is public export data. The run does not use store login or authenticated collection | Input method |
| P8-03 | Export coverage | The export covers roughly the last 8–12 weeks and includes available fields such as rating, title, text, and date | Export date range and columns |
| P8-04 | Full run | `python -m pulse run --export data/raw/groww_reviews.csv --weeks 10` completes successfully | Command output |
| P8-05 | Sanitized output | `data/processed/reviews_sanitized.json` contains no reviewer identity | Artifact inspection |
| P8-06 | Theme cap | `output/theme_summary.json` contains at most 5 themes | Theme count |
| P8-07 | Pulse contents | `output/weekly_pulse.md` highlights the top 3 themes, 3 verbatim quotes, and 3 action ideas | Pulse body |
| P8-08 | Quote source | Each published quote matches source review wording | Quote comparison |
| P8-09 | Word count | The pulse word count is at most 250 | Word count |
| P8-10 | Artifact privacy | Local artifacts, the Doc, and the draft contain no usernames, emails, device ids, or other reviewer identifiers | Privacy inspection |
| P8-11 | Google Doc | The Google Doc exists, is readable, and contains the same pulse | Doc link and contents |
| P8-12 | Gmail draft | The Gmail draft exists for self or the alias and contains the note or the Doc link | Draft id and contents |
| P8-13 | Draft not sent | The message is still a draft | Draft status |
| P8-14 | Same-period re-run | Re-running the same period updates the stored document when its id is known | Document id before and after |
| P8-15 | Test suite | The full test suite passes, including privacy, theme cap, verbatim quotes, word count, and delivery order | Test output |
| P8-16 | README finish | `README.md` describes export placement, the run command, and where to find the Doc link and draft result | README contents |
| P8-17 | MCP delivery | Google Docs and Gmail delivery both go through MCP | Delivery path and live run |

### Phase 8 pass rule

Phase 8 passes when P8-01 through P8-17 all pass. That result also means the project acceptance conditions are met:

- Public Groww Play Store reviews from about the last 8–12 weeks have been imported.
- Those reviews are clustered into no more than 5 themes.
- A weekly one-page pulse exists in Google Docs, highlighting the top 3 themes, 3 verbatim quotes, and 3 action ideas.
- The note stays scannable and at most 250 words.
- Artifacts contain no PII.
- A Gmail draft to self or an alias contains the weekly note or a clear pointer to it.
- Google Docs and Gmail are used through MCP, with MCP as the primary integration path.
- The full test suite passes.

## Cross-Phase Constraint Evaluation

Use this after Phase 8, or earlier when the named phase is complete, to confirm each project constraint still holds.

| Constraint | First phase that can prove it | Final proof | Result |
| --- | --- | --- | --- |
| Public review exports only | Phase 1 | Phase 8 uses a public export and no store login | Not run |
| Reviews from roughly the last 8–12 weeks | Phase 1 | Phase 1 window checks and Phase 8 export coverage | Not run |
| At most 5 themes | Phase 2 | Phase 2 tests, Phase 4 validator, and Phase 8 theme summary | Not run |
| Pulse highlights the top 3 themes | Phase 3 | Phase 3 tests and Phase 8 Doc review | Not run |
| 3 verbatim quotes | Phase 3 | Phase 3 tests, Phase 4 verbatim check, and Phase 8 quote comparison | Not run |
| 3 action ideas | Phase 3 | Phase 3 tests and Phase 8 Doc review | Not run |
| Note at most 250 words | Phase 3 | Phase 3 tests, Phase 4 length check, and Phase 8 word count | Not run |
| No PII in any artifact | Phase 1 | Phase 1 tests, Phase 4 tests, and Phase 8 inspection | Not run |
| Pulse published in Google Docs | Phase 6 | Phase 8 Doc confirmation | Not run |
| Draft email to self or an alias | Phase 7 | Phase 8 draft confirmation | Not run |
| MCP-first Google integration | Phase 6 | Phase 6 and Phase 7 code review, plus the Phase 8 live MCP run | Not run |
| Fail closed before publish | Phase 4 | Phase 4 and Phase 5 tests | Not run |

## Automatic Fail Conditions

Any one of these fails the phase that produced it, even if other checks pass:

- A processed file, pulse, Doc, or draft contains a reviewer name, email, device id, or other reviewer identifier
- Clustering emits more than 5 themes
- A quote does not appear as a contiguous span in sanitized source text
- The published note exceeds 250 words
- Docs or Gmail delivery runs after a failed validation
- Google authentication or REST delivery is used as the primary Docs or Gmail path
- The Gmail message is sent automatically
- Review collection uses a store login or authenticated scraping

## Evaluation Completion

Evaluation is complete when Phases 0 through 8 are all `Pass`, every cross-phase constraint is `Pass`, and no automatic fail condition is present.

Until implementation exists, every phase remains `Not run`. Record results in the evaluation table as each phase is built and checked.
