# Qalbu Design System and Frontend System Design

Status: implemented source of truth for the Qalbu web frontend.

This file defines the product direction, interface system, component
contracts, and WCAG 2.2 AA accessibility requirements for the pages in
`frontend/`. Implementation lives in `frontend/assets/css/tokens.css`,
`frontend/assets/css/app.css`, the page CSS files, and the ES modules under
`frontend/assets/js/`.

## 1. Design Read

Reading this as: a private Quran reflection companion for Indonesian Muslims,
in a quiet manuscript editorial language, with dial
**ENERGY 1 / RHYTHM 2 / MOTION 1**.

The product should feel calm, credible, and private. It is not an AI
dashboard, a social messenger, a therapy product, or a religious authority.
The interface gives the user room to think, shows Quran evidence honestly, and
keeps generated reflection visually distinct from source text.

### Direction principles

1. **Source first.** A reflection never pretends to be revelation. Arabic,
   translation, tafsir, and generated reflection keep separate labels and
   boundaries.
2. **Quiet, not sterile.** Warm paper surfaces, deep forest navigation, one
   muted gold family, and readable typography create identity without glow,
   glass, gradients, or decorative noise.
3. **Private by default.** Local history stays in browser storage. Auth and
   model-processing implications are stated in plain Indonesian where they
   apply.
4. **Honest states.** Loading, empty, error, fallback, and signed-out states
   explain what happened and what the user can do next.
5. **No false authority.** Qalbu is a reflection companion. It never claims to
   be a therapist, diagnosis, fatwa source, or substitute for professional
   help.
6. **Accessible by construction.** Keyboard operation, visible focus, readable
   contrast, native semantics, touch targets, and reduced motion are part of
   the system, not a polish pass.

## 2. System Boundary and Runtime Flow

### Routes

| Route | Page | Primary job |
|---|---|---|
| `/` | Beranda | Write a reflection, choose a prompt, inspect the daily verse and recent sessions |
| `/chat` | Sesi Refleksi | Continue a local conversation, read SSE reflection and Quran evidence, sign in when required |
| `/ayat` | Ayat Hari Ini | Read the daily verse, translation, and tafsir, then start a reflection draft |
| `/riwayat` | Riwayat Refleksi | Search, open, or delete local reflection sessions |
| `/pengaturan` | Pengaturan & Profil | Manage account state, light/dark theme, local data clearing, and source transparency |
| `/masuk` | Masuk ke Qalbu | Start Google sign-in or explain when auth is disabled |
| `/dataset` | Dataset Quran | Search and filter the verse metadata catalog and prepare a manual request |
| `/dataset/verse/{surah}/{ayah}` | Detail Ayat | Read Arabic, translation, tafsir, provenance, copy text, and start a reflection |

FastAPI serves the HTML pages from `app/main.py`. The existing API endpoints
are unchanged: `/api/v1/auth/*`, `/api/v1/chat` (SSE), and
`/api/v1/dataset/*`.

### Client data ownership

| State | Storage | Owner |
|---|---|---|
| Chat sessions | `localStorage["qalbu.chat-history.v1"]` | `history.js`, `riwayat.js`, `recent-history.js`, `pengaturan.js` |
| Pending reflection draft | `sessionStorage["qalbu.reflection-draft.v1"]` | `home.js`, `ayat.js`, `verse.js`, `chat.js` |
| Display theme | `localStorage["qalbu.theme.v1"]` | `theme.js` |
| Auth session | Server-set HTTP-only cookie | `app/api/routes/auth.py`, reflected by `auth.js` |
| Daily verse | `/api/v1/dataset/verse-of-day` plus detail endpoint | `daily-verse.js` |
| Conversation stream | `/api/v1/chat` SSE | `chat.js`, `sse.js`, `chat-render.js` |

### Frontend module map

- `tokens.css`: self-hosted fonts, light/dark design tokens, base reset,
  keyboard focus, reduced motion, pointer cursors.
- `app.css`: app shell, sidebar, mobile navigation, shared disclaimer,
  buttons, cards, chips, fields, dialogs, toast, auth split layout.
- `chat.css`: conversation stream, evidence cards, composer, disclaimer.
- `daily-verse.css`: daily verse card used by Beranda and Ayat Hari Ini.
- `history.css`: Riwayat search and session cards.
- `settings.css`: profile, theme segment, transparency and data rows.
- `verse.css`: dataset verse detail page.
- `dataset.css`: catalog page and manual request form.
- `home.js`: date label, draft handoff, prompt chips, validation.
- `chat.js`: submit, draft load, SSE consumption, composer state.
- `chat-render.js`: safe text rendering for reflection, evidence, errors, crisis.
- `history.js`: local session snapshot, restore, sidebar list, new session.
- `recent-history.js`: read-only recent sessions for non-chat sidebars.
- `riwayat.js`: search, open, and delete local sessions.
- `auth.js`: account display, chat gating, sign in/out, auth errors.
- `theme.js`: persisted light/dark theme.
- `sidebar.js`: mobile drawer, focus containment, Escape close, backdrop.
- `daily-verse.js`: daily verse fetch, enrichment, loading/error states.
- `verse.js`: dataset detail render, copy, reflection draft.
- `disclaimer.js`: expand/collapse safety disclosure.
- `ayat.js`, `pengaturan.js`: page-specific date and clear-data behavior.

## 3. Identity and Anti-Slop Decisions

The interface applies the anti-slop filter as a constraint, not as a style
source. Reference: https://github.com/miqdadbadjuber/anti-slop. Direction
comes from this document and the product content.

### Identity motif

The identity is a **quiet manuscript reading column**: a warm paper reading
measure inside a deep forest app shell, with a sage/tertiary label language,
an Amiri Quran reading block, and a distinct framed evidence unit. The evidence
frame is functional: it separates retrieved Quran text, translation, tafsir,
and provenance from generated reflection. It is not a decorative card stack.

### Decisions that must stay true

- **No decorative status dots.** Headings use typography and spacing, not an
  empty colored dot. A dot is allowed only when it marks a real state.
- **No gradient, glow, glass, orb, grid, or sparkle decoration.** The only
  gradient is the loading skeleton shimmer, which communicates loading.
- **One accent family.** Deep forest is the primary action and navigation
  color. Muted gold/tertiary appears only on source and verse labels, the
  brand mark, and small section labels. Sage appears in auth and quiet
  secondary marks.
- **Radius is hierarchical.** Small controls and segments use 6 to 12px,
  cards and evidence use 16px, primary composer surfaces use 24px, and pills
  are reserved for chips and status labels.
- **Shadows are elevation markers.** Composer separation, dialogs, toast, and
  the optional elevated card use shadow. Ordinary cards use a hairline border.
- **Arrows are directional.** Forward arrows appear on actions that move the
  user to the next step, such as starting a reflection or opening a verse.
  They are not attached to every button.
- **No fabricated content.** Sample names such as "Nadia Putri" do not ship as
  real user data; signed-out surfaces use "Tamu", and server auth supplies the
  real name. No invented statistics, testimonials, or trust claims are shown.
- **Source status is visible and runtime-derived.** Daily verse and evidence
  render the status returned by the active corpus. Static Kemenag attribution
  is not hardcoded on pages that can load another source.
- **No dead controls.** Every button and link maps to a real route, form,
  dialog, toggle, copy action, or auth flow. If a server feature is disabled,
  the UI explains that state instead of faking success.
- **Copy stays specific.** Prefer names such as "Mulai Refleksi", "Kirim
  refleksi", "Baca tafsir sumber", and "Hapus Semua Riwayat". Avoid generic AI
  marketing language.
- **Disclaimer stays visible.** Home and chat name the limits before composing
  or sending: not fatwa, therapy, or a crisis service; AI can be wrong; do not
  send sensitive personal data. Settings holds the full disclosure at
  `/pengaturan#batasan`.
- **Icons are content-relevant.** The local SVG sprite uses navigation,
  source, privacy, copy, bookmark, send, and status glyphs that match their
  labels. Generic sparkle or magic icons are not used for feature claims.

### Copy rules

- Indonesian first, sentence case, calm, direct, non-judgmental.
- No em dash in user-facing copy; use commas, periods, colons, or parentheses.
- Error copy says what failed and what to try next.
- Safety copy distinguishes reflection companion from professional care.
- Arabic is always exact, right-to-left, and never animated or truncated.

## 4. Color System

Tokens live in `frontend/assets/css/tokens.css`. Light is the default theme.
Dark mode is a designed token set, not an inversion.

### Light theme

| Token | Value | Role |
|---|---|---|
| `--bg` | `#F8F6EF` | Warm ivory canvas |
| `--surface-lowest` | `#FFFFFF` | Reading cards and composer |
| `--surface-low` | `#F3EFE4` | Sidebar and quiet grouping |
| `--surface` | `#EFEBDD` | User message and soft containers |
| `--surface-high` | `#E5E0D0` | Hover and quiet elevation |
| `--text` | `#292E2A` | Primary text |
| `--text-muted` | `#5D5F58` | Secondary text and metadata |
| `--outline` | `#85877F` | Strong boundaries |
| `--outline-variant` | `#DDD8C8` | Hairline borders |
| `--primary` | `#183D32` | Primary action, active nav, brand |
| `--on-primary` | `#FFFFFF` | Text on primary |
| `--primary-soft` | `#D1FAE9` | Primary quiet container |
| `--secondary-soft` | `#E4F6DB` | Avatar and quiet highlight |
| `--tertiary` | `#745A27` | Source and date labels |
| `--tertiary-soft` | `#FFEFD7` | Warning and auth note |
| `--error` | `#BA1A1A` | Error text and destructive border |
| `--focus` | `#0F513F` | Focus outline |

### Dark theme

| Token | Value | Role |
|---|---|---|
| `--bg` | `#121815` | Night canvas |
| `--surface-lowest` | `#0D120F` | Reading card |
| `--surface-low` | `#171F1B` | Sidebar |
| `--surface` | `#1D2621` | Soft container |
| `--surface-high` | `#27312C` | Hover |
| `--text` | `#E8E6DF` | Primary text |
| `--text-muted` | `#B8B9B0` | Secondary text |
| `--outline-variant` | `#323B36` | Hairline border |
| `--primary` | `#A8CFC0` | Primary action and active state |
| `--on-primary` | `#002118` | Text on primary |
| `--tertiary` | `#E4C284` | Source and date labels |
| `--error` | `#FFB4AB` | Error text and destructive border |
| `--focus` | `#A8CFC0` | Focus outline |

The auth hero uses the fixed brand forest `#183D32` with white text and sage
metadata in both themes, because it is a brand panel rather than a
theme-dependent app surface.

### Verified contrast pairs

WCAG 2.2 AA requires 4.5:1 for normal text and 3:1 for large text, UI
components, and focus indicators. Ratios below are computed from the token
values with the WCAG relative-luminance formula.

| Pair | Ratio | Normal text | Large/UI |
|---|---:|---|---|
| Light text `#292E2A` on `#F8F6EF` | 12.79:1 | PASS | PASS |
| Light muted `#5D5F58` on `#F8F6EF` | 5.99:1 | PASS | PASS |
| White on light primary `#183D32` | 11.98:1 | PASS | PASS |
| Light tertiary `#745A27` on `#F8F6EF` | 6.00:1 | PASS | PASS |
| Light error `#BA1A1A` on `#F8F6EF` | 5.97:1 | PASS | PASS |
| Dark text `#E8E6DF` on `#121815` | 14.41:1 | PASS | PASS |
| Dark muted `#B8B9B0` on `#121815` | 9.09:1 | PASS | PASS |
| Dark primary text `#002118` on `#A8CFC0` | 10.04:1 | PASS | PASS |
| Dark tertiary `#E4C284` on `#121815` | 10.58:1 | PASS | PASS |
| Auth sage `#A8B9A0` on forest `#183D32` | 5.77:1 | PASS | PASS |

Contrast must be rechecked whenever a token changes. Do not claim a pairing
passes from memory.

## 5. Typography

All fonts are self-hosted WOFF2 files under `frontend/assets/fonts/`, avoiding
runtime third-party font requests and matching the CSP `font-src 'self'`.

| Family | Files | Role | Reason |
|---|---|---|---|
| Playfair Display | `playfair-display-latin.woff2` | Display, page headings, reflection headlines | Editorial calm and a manuscript feel without decorative calligraphy |
| Plus Jakarta Sans | `plus-jakarta-sans-latin.woff2` | UI, body, labels, controls | Indonesian readability at small sizes and a contemporary, calm interface voice |
| Amiri | `amiri-400-arabic.woff2`, `amiri-700-arabic.woff2` | Quranic Arabic | Preserves harakat, letterforms, and right-to-left reading rhythm |

### Scale

| Role | Size / line height | Weight |
|---|---|---|
| Display | `clamp(30px, 4.2vw, 44px)` / 1.16 | 600 |
| Headline large | `32px / 40px` | 600 |
| Headline medium | `24px / 32px` | 600 |
| Headline small | `20px / 28px` | 500 |
| Title medium | `16px / 24px` | 600 |
| Body large | `16px / 26px` | 400 |
| Body medium | `14px / 22px` | 400 |
| Body small | `13px / 20px` | 400 |
| Label large | `14px / 20px` | 600 |
| Label medium | `12px / 16px` | 600 |
| Label small | `12px / 14px` | 500 |
| Arabic medium | `26px / 56px` | 400 |
| Arabic large | `32px / 68px` | 400 |

Form controls use `16px` text so iOS Safari does not auto-zoom on focus.
Arabic is never below 26px in reading cards.

## 6. Spacing, Shape, Elevation, Motion

- Spacing scale: `4, 8, 12, 16, 24, 32, 48px`. Mobile pages use `16px` side
  padding; desktop main uses `32px` and a `768px` reading measure.
- Radius: `6px` small, `10px` base, `12px` controls, `16px` cards and
  evidence, `24px` primary composer and layout cards, `9999px` chips/pills.
- Elevation: hairline borders do most grouping. Shadow is reserved for
  composer separation, dialogs, toast, and the optional elevated card.
- Motion: `150ms` state changes, `280ms` surface enter, `180ms` surface exit.
  Message arrival is `160ms` opacity plus `4px` translate. Loading skeleton
  shimmer communicates loading only. All non-essential motion stops under
  `prefers-reduced-motion: reduce`.

## 7. Components and Accessibility Contracts

| Component | Behavior | Accessibility contract |
|---|---|---|
| App shell / sidebar | Desktop fixed rail, mobile drawer | `<aside aria-label>`, `#sidebar-toggle` with `aria-expanded`/`aria-controls`, drawer traps `Tab`, `Escape` and backdrop close, focus returns to trigger |
| Primary and secondary buttons | Native `<button>` or `<a href>` with real action | 44px minimum target, visible `:focus-visible`, disabled state, pointer cursor base layer |
| Navigation | Desktop rail and mobile bottom nav | `aria-current="page"`, active marker not color-only, safe-area padding on fixed bottom nav, content reserves bar height |
| Reflection textareas | Home, chat, dataset request | Visible `<label for>`, 16px input text, helper/error linked with `aria-describedby`, 1500 character limit (home/chat) and 500 (dataset request), inline validation |
| Suggestion chips | Fill composer/textarea, never auto-submit | Native buttons, 44px target, text label is the accessible name |
| Daily verse / evidence | Fetch, render Arabic RTL, translation, tafsir, source | `lang="ar" dir="rtl"`, loading state, error state with retry, source label only when provenance supports it |
| Chat stream | SSE reflection, citations, errors, crisis | `role="log" aria-live="polite"`, loading note, error `role="alert"`, crisis `role="alert"`, focus moves to crisis heading |
| History cards | Open saved session, search, delete | Real `<a>` to `/chat?session=...`, delete button has accessible name, search label visible, count `aria-live` |
| Dialogs | Delete session, clear all local history | Native `<dialog>` with `role="alertdialog"`, `aria-labelledby`/`aria-describedby`, `showModal`, Escape close, focus returns to trigger |
| Theme control | Persist light/dark preference | Two native buttons with `aria-pressed`, visible active state in both themes, works on every page |
| Toast / status | Confirmation after action | `role="status"` live region, does not replace the action itself |
| Auth panel | Signed out, signed in, disabled, error | Accessible names, real Google OAuth start, no fake sign-in behavior when auth disabled |

### Required states

Every data surface has:

1. **Loading:** text plus skeleton or busy region, never a bare spinner.
2. **Empty:** explains why empty and offers a next action.
3. **Error:** says what failed and offers retry when possible.
4. **Success:** confirmation through toast, status, or updated view.
5. **Partial or degraded:** explains missing translation/tafsir/auth/source
   without pretending the missing piece exists.

## 8. WCAG 2.2 AA Requirements

These are hard requirements for every frontend change.

### Perceivable

- Text contrast: at least 4.5:1 normal, 3:1 large. UI boundaries, focus
  indicators, and status indicators: at least 3:1.
- Do not use color alone for state; pair with text, icon, or shape.
- Every image has `alt`; decorative images use `alt=""`.
- Arabic passages have `lang="ar"` and `dir="rtl"`.
- Layout reflows at 320 CSS px and 200% zoom without horizontal page scroll or
  clipped text. Fixed bottom nav reserves space with safe-area insets.

### Operable

- Every interactive element is a native `a[href]`, `button`, `summary`,
  `select`, or form control. No clickable `div` or `span`.
- Visible `:focus-visible` outline at least 3px with offset on every control.
  Do not remove an outline without a replacement focus indicator.
- Mobile targets are at least 44x44px with spacing.
- Mobile drawer traps focus, closes on Escape and backdrop, restores focus.
- Native dialogs close on Escape and restore focus to their trigger.
- No keyboard traps. Skip link is first focusable element on app pages.
- Hover-only actions have a tap/focus equivalent.

### Understandable

- `<html lang="id">`, unique `<title>`, one `<h1>`, logical heading order,
  landmarks, and unique accessible names for controls.
- Every form field has a visible `<label for>`; placeholder is not the label.
- Errors are inline, associated with the field, and announced.
- Error copy names the problem and the next step.
- No automatic focus steal on page load; chat focus only moves after user
  action or crisis response.

### Robust

- Use native semantics before ARIA. ARIA must not contradict the native role.
- `aria-expanded` for disclosure/drawer controls, `aria-controls` for the
  controlled panel, `aria-live` for status updates.
- `prefers-reduced-motion: reduce` disables non-essential animation and
  transitions.
- Form fields on mobile use at least 16px text and matching `type`,
  `inputmode`, and `autocomplete` where applicable.
- Never block zoom with `user-scalable=no` or `maximum-scale=1`.

## 9. Anti-Slop Delivery Gate

Before delivering UI changes, run this gate and report concrete evidence:

1. Hard gate: no decorative status dots, no dead controls, no fabricated
   numbers/testimonials, no em dash in UI copy, no horizontal overflow at
   320px, no missing loading/empty/error state, no unlabeled control or field,
   no invisible focus, no broken light/dark mode.
2. Purpose gate: every technique has a one-line reason in this document or the
   change record. No default blue-purple gradient, glow, glass stack, bento
   template, fake terminal, or feature-card clone.
3. Liveliness: dials stay ENERGY 1 / RHYTHM 2 / MOTION 1. One focal point per
   screen, structural whitespace, one deliberate accent, manuscript reading
   identity.
4. Craftsmanship: intentional choices, complete behavior, content-driven
   composition, resilience in all states, evidence over claims.

## 10. Verification Record

Run these checks after frontend changes:

```bash
pytest -q
ruff check .
mypy app
```

Browser verification uses the running app or a local mock server with the
same CSP. Verify:

- 1440, 390, and 320 CSS px widths with no horizontal overflow.
- Light and dark themes on every page.
- Fonts loaded from local assets with no CSP console errors.
- Keyboard Tab order, skip link, drawer focus containment, dialogs and focus
  return.
- Home draft handoff, chat SSE render, history search/delete, settings clear,
  theme toggle, auth signed-out/signed-in/disabled states, daily verse loading
  and error state.
- Contrast token pairs with the WCAG formula.

A PASS report without this recorded click-through is not a pass.

## 11. Change Discipline

- Keep design decisions in this file and tokens in `tokens.css`; do not
  hardcode new hex values in page CSS without adding a semantic token.
- New pages must be served by `app/main.py`, use the shared shell, include a
  skip link, unique title, `lang="id"`, and all required states.
- User-facing copy must not add em dashes, marketing buzzwords, fake stats, or
  fabricated names.
- Accessibility behavior is not optional polish. A page with broken keyboard,
  focus, contrast, labels, or mobile reflow is unfinished.
