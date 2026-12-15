---
name: "Groww Weekly Review Pulse — Design System"
description: "Calm, trustworthy India-fintech operations design system for Groww Weekly Review Pulse, pairing soft mint-tinted off-white surfaces with Groww emerald accents and crisp geometric typography."
---

## Overview

Groww Weekly Review Pulse is an internal AI-powered product intelligence workspace for Product Managers, Growth, Support Leads, and Leadership at Groww. The interface must feel calm, sharp, and trustworthy—like a modern India-fintech operations desk rather than a flashy consumer marketing page or a dark AI chatbot.

The visual style blends **Minimalism** and **Corporate / Modern** clarity: generous whitespace, strong typographic hierarchy, soft off-white atmospheric surfaces (`#F5FBF4`), and cards reserved strictly for scan-critical modules (KPI tiles, ranked theme rows, anonymized quote blocks, and action cards). Color is restrained to Groww-inspired emerald greens, crisp neutrals, and clear semantic rating/status indicators.

## Colors

The palette is anchored by Groww emerald green (`#00875A` / `#006B47`) and a bright mint accent (`#00D09C`) for chart series and positive highlights, resting on soft mint-tinted off-white surfaces (`#F5FBF4`) with pure white (`#FFFFFF`) reserved for elevated interactive modules.

- **Primary (`#006B47` / `#00875A`):** Primary actions, active navigation states, and key positive metrics.
- **Groww Mint (`#00D09C`):** Brand accent for chart bars, sparklines, and subtle progress indicators (never used as a text color on light backgrounds).
- **Semantic Status:** Warning amber (`#B45309` / `#FEF3C7`) for "Needs review" or 3-star ratings, Error crimson (`#BA1A1A` / `#FFDAD6`) for 1–2 star negative signals and failed runs, and Success emerald for verified checks and completed deliveries.

```yaml
colors:
  groww-mint: "#00D09C"
  success: "#006B47"
  on-success: "#FFFFFF"
  success-container: "#D1FAE5"
  on-success-container: "#064E3B"
  warning: "#B45309"
  on-warning: "#FFFFFF"
  warning-container: "#FEF3C7"
  on-warning-container: "#78350F"
  light:
    primary: "#006B47"
    on-primary: "#FFFFFF"
    primary-container: "#00875A"
    on-primary-container: "#FFFFFF"
    secondary: "#416652"
    on-secondary: "#FFFFFF"
    secondary-container: "#C0E9CF"
    on-secondary-container: "#456A56"
    tertiary: "#9B403E"
    on-tertiary: "#FFFFFF"
    tertiary-container: "#BA5855"
    on-tertiary-container: "#FFFFFF"
    error: "#BA1A1A"
    on-error: "#FFFFFF"
    error-container: "#FFDAD6"
    on-error-container: "#93000A"
    background: "#F5FBF4"
    on-background: "#171D19"
    surface: "#F5FBF4"
    surface-dim: "#D6DBD5"
    surface-bright: "#F5FBF4"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F0F5EF"
    surface-container: "#EAEFE9"
    surface-container-high: "#E4EAE3"
    surface-container-highest: "#DEE4DE"
    on-surface: "#171D19"
    surface-variant: "#D9E6DB"
    on-surface-variant: "#3E4942"
    outline: "#6E7A71"
    outline-variant: "#BDCAC0"
    inverse-surface: "#2C322E"
    inverse-on-surface: "#EDF2EC"
    inverse-primary: "#71DBA6"
    shadow: "#000000"
    scrim: "#000000"
  dark:
    primary: "#71DBA6"
    on-primary: "#003823"
    primary-container: "#00875A"
    on-primary-container: "#FFFFFF"
    secondary: "#A7D0B7"
    on-secondary: "#113726"
    secondary-container: "#2B503D"
    on-secondary-container: "#99C2A9"
    tertiary: "#FFB3AF"
    on-tertiary: "#5F1416"
    tertiary-container: "#BA5855"
    on-tertiary-container: "#FFFFFF"
    error: "#FFB4AB"
    on-error: "#690005"
    error-container: "#93000A"
    on-error-container: "#FFDAD6"
    background: "#0F1511"
    on-background: "#DEE4DE"
    surface: "#0F1511"
    surface-dim: "#0F1511"
    surface-bright: "#353B36"
    surface-container-lowest: "#0A0F0C"
    surface-container-low: "#171D19"
    surface-container: "#1B211D"
    surface-container-high: "#262B27"
    surface-container-highest: "#303632"
    on-surface: "#DEE4DE"
    surface-variant: "#3E4942"
    on-surface-variant: "#BDCAC0"
    outline: "#87948B"
    outline-variant: "#3E4942"
    inverse-surface: "#DEE4DE"
    inverse-on-surface: "#2C322E"
    inverse-primary: "#006C47"
    shadow: "#000000"
    scrim: "#000000"
```

## Typography

A three-role Google Fonts system designed for high-density financial and product review scanning: **Red Hat Display** brings geometric authority to page titles and KPI figures, **Commissioner** provides crisp, legible humanist sans-serif copy across tables, quotes, and body text, and **Reddit Mono** formats dates, percentages, review counts, and identifiers with tabular precision.

```yaml
typography:
  display-lg:
    fontFamily: "Red Hat Display"
    fontSize: 36px
    fontWeight: 700
    lineHeight: 44px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Red Hat Display"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Red Hat Display"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Red Hat Display"
    fontSize: 22px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.15px
  headline-sm:
    fontFamily: "Red Hat Display"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Commissioner"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Commissioner"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Commissioner"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 21px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Commissioner"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0.1px
  label-lg:
    fontFamily: "Commissioner"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Commissioner"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  label-sm:
    fontFamily: "Commissioner"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.3px
  mono-md:
    fontFamily: "Reddit Mono"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "Reddit Mono"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop-first (1440px target, 1280px+ comfortable) with a persistent 240px left navigation rail and a fluid main canvas capped at `1200px` content width with generous breathing room. On tablet and mobile viewports (`< 1024px`), the sidebar collapses into a slide-over drawer triggered from the top bar, multi-column KPI and content grids collapse cleanly to 2-column or 1-column stacks, and `display-lg-mobile` replaces `display-lg`. A strict 4px/8px grid governs all spacing.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 40px
  page-margin: 32px
```

## Elevation & Depth

Depth is achieved primarily through **tonal surface layering** and **low-contrast hairline outlines** (`outline-variant`), avoiding heavy drop shadows or frosted glassmorphism. The page canvas sits on `surface` (`#F5FBF4`), secondary recessed panels sit on `surface-container-low` (`#F0F5EF`), and scan-critical interactive cards (KPI tiles, theme rows, quote blocks, action cards) sit on `surface-container-lowest` (`#FFFFFF`) with a subtle `1px` `outline-variant` border and a whisper-soft ambient shadow (`0 1px 3px rgba(23, 29, 25, 0.04)`).

## Shapes

Clean, approachable geometric corners that balance operational precision with modern fintech warmth. Buttons and inputs use `8px` (`DEFAULT`), cards and panels use `12px` (`md`), drawers and modals use `16px` (`lg`), and status chips/pills use `full`.

```yaml
rounded:
  sm: 4px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Motion is calm, purposeful, and understated. Interactive hover and focus transitions complete in `120ms` (`state-change`). Drawers and detail panels enter smoothly over `220ms` (`surface-enter`). Subtle data reveals—such as KPI number count-ups and horizontal rating/sentiment bar fills—settle on load without looping or distracting the reader. All animations respect `prefers-reduced-motion` and animate only `transform`, `opacity`, and color.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone of voice:** Calm, sharp, evidence-first, and plain-spoken. Say "themes" instead of "clusters", "pulse" instead of "LLM output", and "anonymized reviews" instead of "sanitized records".
- **Capitalisation:** Sentence case for all headings, navigation items, buttons, and table headers (e.g., "Run weekly pulse", "Themes explorer", "Average rating").
- **Privacy rule:** Zero PII anywhere—never render usernames, emails, device IDs, or profile avatars on quotes. Quotes carry only star rating, theme tag, and a "Verbatim" badge.
- **Numbers & dates:** Use `tabular-nums` (`Reddit Mono` or `Commissioner` tabular) for all counts, percentages, and ratings. Dates use ISO `YYYY-MM-DD` or `Oct 6 – Dec 15, 2026` consistently.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Typography** → `@components/typography.html` — `typography-display`, `typography-body`, `typography-label`
