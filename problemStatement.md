# Problem Statement: Weekly Review Pulse for Groww

This document stores the full project context. Source: `Problem Statement.txt`.

## Product Scope

This project is for the **Groww** platform.

**Product reference:** [Groww Stocks, Mutual Fund, IPO – Apps on Google Play](https://play.google.com/store/apps/details?id=com.nextbillion.groww&hl=en_IN)

**Play Store listing:** `https://play.google.com/store/apps/details?id=com.nextbillion.groww&hl=en_IN`

**Package id:** `com.nextbillion.groww`

**Locale:** `en_IN`

## Goal

Turn raw mobile-store feedback into a **weekly pulse** the team can scan in minutes: what users care about, what they actually said, and what to do next.

Reviews are already public. The work is to **aggregate, theme, summarize, and deliver** that insight through familiar surfaces:

- **Google Docs** for the written pulse
- **Gmail** for a draft that can be sent to self

The solution must do this **without handling credentials or REST wiring directly**.

## End-to-End Flow (What “Done” Looks Like)

1. Pull recent Play Store reviews for Groww, within the rules below.
   - Source: [Groww on Google Play](https://play.google.com/store/apps/details?id=com.nextbillion.groww&hl=en_IN)
2. Cluster those reviews into a small set of themes and distill a **one-page weekly note**.
3. Put that note where stakeholders can read it (**Google Docs**).
4. Create a **draft email** to self (or an alias) that contains or links to that pulse (**Gmail**).

## Deliverables

The weekly one-page pulse must include:

| Required item | Requirement |
| --- | --- |
| Top themes | What people are talking about most |
| Real user quotes | Verbatim snippets from reviews; no invented wording |
| Three action ideas | Concrete next steps grounded in the themes |
| Draft email | A draft to self containing this weekly note, or a clear pointer to it |

## Who This Helps

| Audience | Why |
| --- | --- |
| Product / Growth | Prioritize fixes and improvements from real signals |
| Support | Align messaging with what users are actually saying |
| Leadership | One-page health check without drowning in raw reviews |

## What Must Be Built

1. **Import reviews** from roughly the last **8–12 weeks**. Fields include whatever the export provides, such as rating, title, text, and date.
2. **Group reviews into at most 5 themes.** Examples include onboarding, KYC, payments, statements, and withdrawals. Theme choices should fit Groww.
3. **Generate a weekly one-page note** with:
   - Top **3** themes (a subset of the clustered themes, as appropriate)
   - **3** user quotes
   - **3** action ideas
4. **Draft an email** with the note to self or an alias.

## Integrations: Google Docs and Gmail via MCP

Use **MCP (Model Context Protocol)** servers for Google Docs and Gmail.

Examples of intended MCP usage:

- Creating or updating the pulse document in Google Docs
- Creating the draft message in Gmail

Do **not** integrate Google APIs directly as the primary path. That means no bespoke OAuth client and no REST client code as the main integration.

MCP servers expose tools an agent or app can call. The implementation should lean on that pattern so Docs and Gmail stay consistent with the course tooling and avoid duplicating auth and HTTP plumbing.

Choose MCP servers or connectors the environment provides for Docs and Gmail. The requirement is **MCP-first**, not “call Google APIs manually.”

## Key Constraints

| Constraint | Rule |
| --- | --- |
| Reviews | Use public review exports only. No scraping behind store logins and no ToS-violating automation. |
| Themes | Maximum **5** themes for clustering. The written pulse highlights the **top 3**. |
| Length | Keep the note scannable and **≤ 250 words** where applicable. |
| Privacy | Do not include PII: no usernames, emails, device IDs, or other identifiable reviewer data in any artifact. Quotes must be anonymous and stripped as needed. |
| Delivery | The final step is to send (as a draft) an email to self containing the weekly note, or a clear pointer to it. |

## Acceptance Summary

The project is complete when:

- Public Groww Play Store reviews from about the last 8–12 weeks have been imported.
- Those reviews are clustered into **no more than 5 themes**.
- A weekly one-page pulse exists in **Google Docs**, highlighting the **top 3 themes**, **3 verbatim quotes**, and **3 action ideas**.
- The note stays scannable and **≤ 250 words** where applicable.
- Artifacts contain **no PII**.
- A **Gmail draft** to self or an alias contains the weekly note or a clear pointer to it.
- Google Docs and Gmail are used through **MCP**, with MCP as the primary integration path.
