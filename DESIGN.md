# Qalbu Design System and Frontend System Design

Status: implemented source of truth for the Qalbu web frontend.
Product code, API names, and storage keys still use `qalbu` internally.
Visible brand and copy use **Qalbu**.

Implementation lives in `frontend/assets/css/tokens.css`,
`frontend/assets/css/app.css`, page CSS files, and ES modules under
`frontend/assets/js/`.

## 1. Direction

Reading line: `Reading this as: a quiet writing place for anyone carrying
something heavy, in a warm paper-and-ink editorial language, dial
ENERGY 1 / RHYTHM 1 / MOTION 1.`

- **Product.** A private place to write what feels heavy, then receive a
  short reflection and Quran evidence only after pressing the arrow.
- **Character.** Hening, hangat, lapang.
- **World.** An early writing desk: warm ivory paper, forest ink, one muted
  gold point.
- **Moments.** The home writing field and the first result block are the only
  rich surfaces.
- **Signature.** The leaf logo mark in a forest disc beside the `Qalbu` wordmark.
- **Dials.** `ENERGY 1 / RHYTHM 1 / MOTION 1`.

### Product principles

1. **Listen first.** The first screen asks one question and offers one blank
   writing surface. No date, prompt chips, verse preview, or advice before the
   user presses the arrow.
2. **Hidden sidebar.** The menu stays out of sight on every viewport. Opening
   it reveals `Rasa terakhir`, the daily sources `Ayat Hari Ini` and
   `Hadis Hari Ini`, and `Pengaturan`. The home footer repeats the two daily
   source links quietly.
3. **Arrow means send.** The submit control is a 44px icon button with an
   accessible name, no visible button text. It sends immediately.
4. **Quote after the arrow.** The verse, translation, tafsir, and reflection
   appear only on the result view. Tafsir stays collapsed and small.
5. **Source first.** Arabic, translation, tafsir, and generated reflection keep
   separate labels and boundaries.
6. **Honest states.** Loading, empty, error, and crisis states explain what
   happened and what to do next.
7. **Inclusive naming.** `Qalbu` does not require the user to identify as
   Muslim. Islamic source material remains clearly attributed when shown.
8. **Accessible by construction.** Keyboard operation, focus return, 44px
   targets, contrast, reduced motion, and 320px reflow are baseline behavior.

## 2. System Boundary and Runtime Flow

### Routes

| Route | Page | Primary job |
|---|---|---|
| `/` | Beranda | Ask what feels heavy, accept free writing, send with the arrow |
| `/chat` | Hasil | Show the user's words, reflection, compact evidence, and composer |
| `/ayat` | Ayat Hari Ini | Read the daily verse, translation, and tafsir |
| `/riwayat` | Rasa terakhir | Search, open, or delete local sessions |
| `/pengaturan` | Pengaturan & Profil | Manage account, theme, local data, and source limits |
| `/masuk` | Masuk | Start Google sign-in or explain disabled auth |
| `/dataset` | Dataset Quran | Search and filter verse metadata and request additions |
| `/dataset/verse/{surah}/{ayah}` | Detail Ayat | Read Arabic, translation, tafsir, provenance, and start a draft |
| `/hadis` | Hadis & Sumber | Search hadith and read source versions |

FastAPI serves HTML from `app/main.py`. Existing API endpoints stay unchanged:
`/api/v1/auth/*`, `/api/v1/chat` (SSE), `/api/v1/dataset/*`, and
`/api/v1/hadith/*`.

### Client data ownership

| State | Storage | Owner |
|---|---|---|
| Chat sessions | `localStorage["qalbu.chat-history.v1"]` | `history.js`, `riwayat.js`, `recent-history.js`, `pengaturan.js` |
| Pending reflection draft | `sessionStorage["qalbu.reflection-draft.v1"]` | `home.js`, `ayat.js`, `verse.js`, `chat.js` |
| Display theme | `localStorage["qalbu.theme.v1"]` | `theme.js` |
| Auth session | Server-set HTTP-only cookie | `app/api/routes/auth.py`, reflected by `auth.js` |
| Conversation stream | `/api/v1/chat` SSE | `chat.js`, `sse.js`, `chat-render.js` |

## 3. Layout System and Responsive Sizing

All spacing uses the 4px scale. No component uses a fixed width that exceeds
the viewport minus its gutters.

### Shell tokens

| Token | Value | Role |
|---|---|---|
| `--topbar-height` | `64px` desktop, `56px` below 768px | Quiet app bar |
| `--gutter` | `clamp(16px, 4vw, 32px)` | Page and drawer edge padding |
| `--measure-home` | `680px` | Max width of the centered writing stage |
| `--measure-read` | `720px` | Max width of result and form columns |
| `--measure-wide` | `1120px` | Dataset catalog and wide admin views |

### Breakpoints

- **320 to 479px:** Single column, 16px gutters, 56px top bar. Rule formula
  and writing stage shrink; controls stay at least 44px.
- **480 to 767px:** Single column, 16 to 24px gutters. Sidebar remains an
  eye-level drawer; no bottom navigation.
- **768 to 1023px:** Single column, 24 to 32px gutters. Home stage stays
  centered and slightly above true middle.
- **1024px and up:** Single column with the same 720px reading measure.
  Sidebar is still hidden until opened.

### Component sizing

| Component | Desktop | Mobile | Contract |
|---|---|---|---|
| Brand lockup | 36px leaf mark + 20px Playfair 500 `Qalbu` | 36px mark + 19px name | Links to `/`; favicon and logo PNG assets stay in place |
| Topbar menu button | 44x44px | 44x44px | `aria-label="Buka menu"` toggles drawer |
| Sidebar drawer | `min(320px, 88vw)` | `min(320px, 88vw)` | Closed and inert by default; focus trapped when open |
| Sidebar rows | 44px min, 12px label, 13px item title | Same | `Rasa terakhir` list, `Ayat Hari Ini`, `Hadis Hari Ini`, `Pengaturan` |
| Home greeting | 12px / 16px, muted | 12px / 16px | Always `Assalamu'alaikum`, small |
| Home question | `clamp(26px, 3.4vw, 34px)` / 1.22 | `clamp(24px, 6.8vw, 28px)` | Playfair 500, balanced |
| Home textarea | 17px / 27px, min-height 132px | 16px / 26px, min-height 120px | 24px radius, no visible label text except the question |
| Arrow submit | 44x44px, right 10px / bottom 10px | 44x44px, right 8px / bottom 8px | Arrow icon only, `aria-label="Kirim"` |
| Result column | 720px max | Full width minus 16px gutters | User words right, reflection left |
| Reflection text | 17px / 29px | 16px / 27px | Open text, no bubble or avatar |
| Evidence Arabic | `clamp(22px, 2.4vw, 26px)` / 1.95 | 22px / 1.9 | Amiri, right-to-left, `lang="ar"` |
| Evidence translation | 14px / 24px | 14px / 24px | Source wording kept verbatim |
| Tafsir/details | 13px / 21px, collapsed by default | 13px / 21px | Summary 12px / 18px, 44px row |
| Chat composer | 24px radius, 44px arrow | 22px radius, 44px arrow | Sticky bottom on mobile |
| Action buttons | 44px min height | 44px min height | Primary forest, secondary hairline |
| Focus ring | `3px` solid `--focus`, `2px` offset | Same | Never removed without replacement |

## 4. Color and Type

Warm paper, forest ink, one gold point. Light is the default; dark is a
designed token set, not an inversion.

| Role | Light | Dark |
|---|---|---|
| Canvas `--bg` | `#F8F6EF` | `#121815` |
| Raised `--surface-lowest` | `#FFFFFF` | `#0D120F` |
| Quiet container `--surface-low` | `#F3EFE4` | `#171F1B` |
| Primary ink `--primary` | `#183D32` | `#A8CFC0` |
| Secondary text `--text-muted` | `#5D5F58` | `#B8B9B0` |
| Source/gold `--tertiary` | `#745A27` | `#E4C284` |
| Hairline `--outline-variant` | `#DDD8C8` | `#323B36` |
| Error `--error` | `#BA1A1A` | `#FFB4AB` |

Verified contrast pairs remain: light text 12.79:1, light muted 5.99:1, white
on forest 11.98:1; dark text 14.41:1, dark muted 9.09:1, dark primary
10.04:1. Recheck whenever a token changes.

### Typography

| Family | Role | Reason |
|---|---|---|
| Playfair Display | Brand wordmark, question, headings, verse translation | Calm editorial voice without decorative calligraphy |
| Plus Jakarta Sans | UI, body, controls | Clear Indonesian reading at 12 to 17px |
| Amiri | Quranic Arabic | Preserves harakat and right-to-left rhythm |

Rules: sentence case, weights 400/500/600, no italic emphasis, no negative
tracking below 16px, body measure 65 to 75 characters, form fields at least
16px to prevent iOS zoom.

## 5. Components and Accessibility Contracts

| Component | Behavior | Accessibility contract |
|---|---|---|
| App topbar | Brand lockup left, menu button right, sticky | 44px targets, no extra status pills |
| Sidebar drawer | Hidden on all widths, opens on button, closes on Escape/backdrop/close | `aria-expanded`, `aria-controls`, `inert` when closed, page content inert while open, focus trap, focus returns to trigger |
| Sidebar recent list | Shows up to 5 local sessions; heading links to `/riwayat` | Real links, empty state explains next action, 44px rows |
| Home writing field | One form, Enter sends, Shift+Enter makes a new line | Visible question is `<label for>`, error `role="alert"`, 16px input text, hidden shortcut hint |
| Arrow submit | Icon-only button submits immediately | `aria-label="Kirim"`, disabled state visible, 44px target |
| Result stream | User text and open reflection, no bubble or avatar | `role="log" aria-live="polite"`, `aria-busy` while loading |
| Evidence block | Arabic, translation, collapsed tafsir, source status | `lang="ar" dir="rtl"`, labels separate reflection from source, no invented provenance |
| Tafsir details | Closed by default using native `<details>` | 44px summary row, source text kept verbatim |
| Chat composer | Sticky bottom, arrow submit, no suggestion chips | Visible label via heading/placeholder plus `sr-only` label, `aria-describedby` hint |
| Crisis state | Replaces reflection with immediate support copy | `role="alert"`, focus moves to heading, composer focus does not steal it back |
| Error state | Says what failed and offers retry | `role="alert"`, retry button is a real action |
| History page | Search, open, delete local sessions | Search label visible, count live, delete dialog returns focus |
| Settings | Account, theme, limits, local data | Two theme buttons with `aria-pressed`, destructive dialog, plain copy |
| Auth page | Signed out, signed in, disabled, error | Real Google OAuth start, no fake sign-in when disabled |

### Required states

Every data surface has loading, empty, error, success, and degraded states.
Empty states say why the list is empty and what to do next. Error copy names
the failed action and the next step. Safety copy stays visible near composing
and in settings.

## 6. Anti-Slop Decisions

- **No chatbot chrome.** No avatars, bubbles, suggestion chips, intro bubble,
  or visible chat header on the result page.
- **No visible verse on home.** Source text appears only after the arrow.
- **No persistent navigation.** No desktop rail, no mobile bottom bar.
  Sidebar content is limited to `Rasa terakhir`, `Ayat Hari Ini`,
  `Hadis Hari Ini`, and `Pengaturan`; the home footer repeats the two daily
  source links so those features stay discoverable.
- **No decorative motion.** Dials `1 / 1 / 1`: hover color/surface, press
  scale, and functional motion only. Reduced-motion disables transitions.
- **No gradients, glow, glass, or decorative status dots.** One accent:
  forest for primary action and focus; gold only for the leaf mark detail and
  source labels.
- **No invented content.** No fake names, stats, testimonials, or placeholder
  avatars. Empty history says it is empty.
- **No dead controls.** Every button and link maps to a real route, form,
  dialog, toggle, or auth flow.
- **Source status is runtime-derived.** Evidence labels come from the active
  corpus response, not hardcoded page footers.
- **Copy stays specific.** Tulis rasa, Rasa terakhir, Pengaturan, Batasan,
  Bantuan profesional. No generic AI marketing language.

## 7. WCAG 2.2 AA Requirements

- Text contrast at least 4.5:1 normal and 3:1 large; UI boundaries, focus
  rings, and status indicators at least 3:1.
- Every interactive element is a native `a[href]`, `button`, `summary`,
  `select`, or form control.
- Visible `:focus-visible` outline of at least 3px with offset on every
  control. Container focus rings are acceptable only when the inner control
  removes its outline and the container ring is clearly visible.
- Touch targets at least 44x44px with spacing.
- Sidebar traps Tab while open, marks page content `inert`, closes on Escape
  and backdrop, restores focus to its trigger.
- Native dialogs close on Escape and restore focus to their trigger.
- Skip link is the first focusable element and targets the `<main>` landmark
  on every shell page.
- `lang="id"`, unique `<title>`, one `<h1>`, logical heading order,
  landmarks, and unique accessible names. Arabic passages carry `lang="ar"`
  and `dir="rtl"`.
- Every form field has a visible `<label>`; icon-only controls have
  `aria-label`; errors set `aria-invalid` and are announced.
- Chat message rows expose sender names and keep live regions to state
  changes, not streamed tokens.
- Touch targets are at least 44x44px except inline links inside prose.
- No horizontal overflow at 320px or 200% zoom; `scroll-padding-top` keeps
  focused content clear of the sticky topbar.
- Form controls use at least 16px text and matching `inputmode`.
- `prefers-reduced-motion: reduce` removes non-essential movement.

## 8. Verification Record

Run after frontend changes:

```bash
pytest -q
ruff check .
mypy app
```

Browser verification uses the running app or a local mock server with the same
CSP. Verify:

- 1440, 1024, 768, 390, and 320 CSS px widths with no horizontal overflow.
- Light and dark themes on every page.
- Keyboard Tab order, skip link, hidden sidebar open/close/focus return,
  dialogs, and focus rings.
- Home: empty submit error, typing enables send, arrow stores draft and opens
  `/chat?new=1&draft=1&autosend=1`.
- Result: autosend produces one user row and one answer row, streaming render
  updates, loading/error/crisis states, evidence and collapsed tafsir.
- History search/delete, settings clear, theme toggle, auth states, daily verse
  on `/ayat`, dataset catalog and request form.
- Contrast token pairs with the WCAG formula.

## 9. Change Discipline

- Keep decisions in this file and tokens in `tokens.css`; add semantic tokens
  instead of hardcoded page colors.
- New pages use the shared topbar, hidden sidebar, skip link, unique title, and
  `lang="id"`.
- UI copy must not add em dashes, hype words, invented stats, or fake names.
- Accessibility behavior is part of the implementation, not a later pass.
- Internal names (`qalbu`, storage keys, API routes) remain stable unless a
  migration is explicitly planned.
