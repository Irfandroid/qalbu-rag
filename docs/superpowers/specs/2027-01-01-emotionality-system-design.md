# Qalbu Emotionality System Design

Date: 2027-01-01
Status: draft for approval
Scope: reflection tone path plus result-surface emotional states

## 1. Intent and Why

Qalbu already has safety rules, source grounding, and a quiet editorial UI. Its
emotional voice is still assembled from four disconnected places:

- a fixed response recipe in `app/llm/prompts.py` (acknowledge, connect, tafsir),
- a fixed empathy marker list and deterministic prefix in
  `app/rag/response_quality.py` and `app/rag/pipeline.py`,
- static fallback copy in `app/rag/messages.py` and `app/safety/guardrails.py`,
- CSS classes in `frontend/assets/css/chat.css` that only separate crisis and
  error from normal output.

`docs/EMOTIONAL_DESIGN.md` is a 7 line MVP. Nothing tests the link between
tone rules, response structure, quality gates, and what the user sees.

Result: answers pass the gate while opening with the same stock empathy phrase,
and the surface does not change between listening, a source-backed reflection,
high distress, a crisis, or an honest system limit.

This design makes emotionality one state system owned by the backend and
applied consistently to prompts, quality gates, copy, and the result surface.

## 2. Goals

1. One five-state taxonomy, computed on the server from existing safety, mode,
   and reason signals. Never from model self-report or emotion detection.
2. Every state defines: user need, tone register, response shape, forbidden
   moves, static copy owner, and surface treatment.
3. Response payload carries `tone_state` additively; the frontend applies
   `data-tone` from it and falls back to a mode-based mapping when absent.
4. Remove canned deterministic empathy injection. Enforce a safety floor in the
   quality gate, and handle variation through prompt rules plus a repeated-opener
   check. Retry once, then return an honest fallback instead of pasted warmth.
5. Rewrite `docs/EMOTIONAL_DESIGN.md` as the source of truth and cross-link it
   from `DESIGN.md`.
6. Lock the contract with tests: state mapping, emitted payloads, prompt safety
   clauses, gate behavior, frontend tone hooks.

## 3. Non-Goals

- No new colors, fonts, gradients, shadows, icons, emoji, or motion. Dials stay
  `ENERGY 1 / RHYTHM 1 / MOTION 1`.
- No sentiment classifier, emotion label shown to the user, or per-user
  personality memory.
- No rewrite of crisis copy, crisis flow, safety regexes, retrieval, providers,
  API paths, storage keys, or non-chat pages.
- No streaming prose changes. SSE transport stays as is.
- No separate prompt per state except the two that already exist (`grounded`
  and `listen`). `heavy` is a safety modifier; `crisis` and `pause` do not call
  the model.

## 4. Constraints

- `SafetyGuardrails` still runs first. `IMMEDIATE_DANGER` never reaches the
  model, retrieval, or database.
- Existing prompts' safety, grounding, quotation, and length limits stay in
  force: grounded answer max 70 words / 3 sentences, listening max 45 words
  with exactly one question, Indonesian, no embedded Arabic, no surah names or
  numbers in generated text.
- `mode` literals in `QalbuResponse` stay unchanged:
  `grounded_reflection`, `sources_only`, `scope_limit`, `crisis`, `no_source`,
  `hadith`.
- `DESIGN.md` accessibility contracts stay: `role="alert"` on crisis/error,
  focus to crisis heading, 44px actions, contrast pairs, reduced motion, 320px
  reflow.
- Static non-generated copy lives in `app/rag/messages.py` (backend) and
  component-level constants (frontend). Generated reflections never move there.
- Crisis and high-distress copy changes require explicit owner approval. This
  design keeps the strings as they are.

## 5. Approaches Considered

**A. Shared state contract, then layers (chosen).** Backend resolves a tone
state and emits it; prompts, gates, copy, and CSS use it. Tests lock the
contract.
Trade-off: touches prompts, gate, payload, renderer, CSS, tests. Gate changes
could raise fallback rate on weak local models.

**B. Tone and copy only.** Rewrite the doc, prompts, and `messages.py`. No state
contract or UI mapping.
Trade-off: lower risk, but surface stays generic and doc/code drift returns.

**C. Surface first.** CSS states and microcopy first, minimal prompt change.
Trade-off: looks intentional, replies stay the emotional core and remain canned.

Owner chose A.

## 6. State Taxonomy

Server-owned `ToneState` enum in a new module `app/rag/tone.py`:

| State | Trigger | User need | Register | Shape | Forbidden |
|---|---|---|---|---|---|
| `listen` | `mode="no_source"`, `reason_code="personalized_no_source"`, no high distress | Feel heard before any text is offered | Attuned, tentative, plain, low density | One specific acknowledgment from the user's own words, one gentle clarifying question, max 45 words | Source mention, advice, steps, diagnosis, stock opener |
| `grounded` | `mode="grounded_reflection"` or `mode="hadith"`, no high distress | A short reflection tied honestly to a source | Warm, grounded, unhurried, not preachy | Acknowledge, connect source, optional tafsir summary, max 70 words | Direct advice unless asked, promises, religious certainty, stock opener |
| `heavy` | `SafetyLevel.HIGH_DISTRESS` on any path that applies `with_human_support_note` (`grounded_reflection`, `hadith`, `no_source`, `sources_only`, translation unavailable) | Containment and human support without alarm | Calm, direct, steady, less diffuse | Base answer plus separate human-support note, no bright promises | Minimizing, religious blame, implying Qalbu is enough |
| `crisis` | `SafetyLevel.IMMEDIATE_DANGER` event | Safety and a next action now | Direct, calm, urgent, zero metaphor | Unchanged static crisis copy, optional crisis line action | Model generation, retrieval, religious framing, delay |
| `pause` | Fallback or limit: `no_relevant_context`, `sources_only`, `scope_limit`, translation unavailable, transport error | Know what happened and what to do next | Plain, accountable, brief, no performed warmth | State what happened, next step, retry action only for transport errors | Fake empathy, vagueness, blame, invented source |

Resolution priority: `crisis` > `heavy` > `pause` > `listen` > `grounded`.
`heavy` overrides the base state whenever `HIGH_DISTRESS` applies and the
existing note path applies, so the human-support note is never dropped. A
scope-limit response applies no support note today and stays `pause`.
`pause` covers `sources_only`, `scope_limit`, `no_source` with
`reason_code="no_relevant_context"`, `grounded_reflection` fallback paths, and
transport errors. `ScopeLimit` and `no_context` are honest limits, not errors;
they render as calm notes. Transport errors render with the error treatment and
retry action.

`SafetyLevel.DISTRESS` does not change state. Existing care rules in the prompt
and gate already apply to normal states.

### Contract

- `QalbuResponse` gains `tone_state: ToneState` with default `"grounded"` for
  backward-compatible construction.
- `QalbuResponse` gains `support_note: str | None = None` for the human-support
  note. `safety_note` keeps its existing provenance meaning (for example the
  unverified community source warning). `with_human_support_note` writes
  `support_note` and no longer appends to `safety_note`. Evidence rendering
  keeps `safety_note`; any new field is additive.
- Pipeline sets `tone_state` through one helper on every emitted response
  before SSE serialization. Crisis event payload gains `"tone_state": "crisis"`.
- No mode, reason_code, or existing field renames.
- Frontend `resolveTone(data)` prefers `data.tone_state`; if missing (cached
  client or old payload), derives from event, `mode`, and `reason_code`. Default
  `grounded`. It does not infer state from `safety_note`.

## 7. Prompt and Generation Changes

`app/llm/prompts.py`:

- Extract shared `VOICE_RULES` block: acknowledge the specific thing the user
  said, use their concrete detail, vary sentence shape, do not open with a
  generic empathy template, do not repeat the previous assistant opener from
  history. Compose it into `SYSTEM_PROMPT` (`grounded`) and
  `LISTENING_SYSTEM_PROMPT` (`listen`).
- Remove the numbered three-sentence recipe feel. Keep the required content
  (acknowledgment, source connection, exact "Dalam tafsir yang tersedia," lead
  when tafsir exists) as ordering constraints, not as a fixed sentence formula.
- Keep every existing safety, ABI, grounding, IslamHouse verbatim, word-limit,
  and JSON schema clause unchanged in meaning. Do not mention `heavy` in
  prompts; `heavy` is applied after generation as a note and surface state.
- `app/rag/messages.py`: group copy by state with comments. Do not change
  crisis or human-support strings. Keep existing fallback wording unless a
  state has no usable copy.

`app/rag/pipeline.py`:

- Delete `EMPATHY_PREFIX` and the deterministic empathy prepend branch in
  `_repair_without_model`. Keep deterministic quotation stripping.
- Quality retry (existing max 2 attempts) is the only repair for missing
  acknowledgment and repeated opener. If both attempts fail, return the
  existing honest `sources_only` response (or listening `no_context` fallback).
- Extract prior assistant openers (first four normalized words) from
  `request.history` and pass them to generation, listening generation, repair
  queries, and the quality assessment. `_generate_listening` does not receive
  full history; it receives only the prior opener list, so no-source prompts
  stay free of earlier source mentions.
- Pass prior assistant openers into the quality assessment so repeated openers
  can be detected.

`app/rag/response_quality.py`:

- Keep `_DISMISSIVE_PATTERNS`, `_UNSUPPORTED_PROMISES`, source-term checks,
  embedded Arabic check, length limits, personal-detail overlap, and question
  count unchanged.
- Keep contextual empathy-marker logic unchanged, including the existing test
  where a marker satisfies contextual acknowledgment. Listening keeps its
  separate `missing_personal_detail` query-token overlap check. Variation comes
  from the prompt and `repeated_opener`, not a stricter marker gate.
- Add optional `previous_openers` input to `assess_contextual_response` and
  `assess_listening_response`. If the first four normalized words match a
  prior assistant opener, emit `repeated_opener`. This is a repair issue, not a
  safety failure.
- Tests that assert the old prefix injection change to assert retry then honest
  fallback.

## 8. Surface Rules

Apply `data-tone="<state>"` on the assistant message row (and crisis row) in
`frontend/assets/js/chat-render.js`. No new component library, no JS framework.

CSS in `frontend/assets/css/chat.css`, using existing tokens only:

| State | Surface |
|---|---|
| `listen` | Open reflection, normal type, attribution stays, no evidence frame, slightly more space before attribution |
| `grounded` | Current reading column and evidence frame unchanged |
| `heavy` | Reflection or base answer as today; `support_note` rendered as its own calm block between answer and evidence; extra vertical space; static, no motion |
| `crisis` | Current error-soft block, title, copy, call action, focus to heading, unchanged copy |
| `pause` | Honest limit: plain muted note, no attribution line, no error color. Transport error: existing error-soft card with retry action. No skeleton after settlement |

- Loading skeleton remains neutral because state is unknown before response.
- No animation added. Existing 150ms color/border transitions and reduced-motion
  override cover new color/border rules.
- `support_note` renders only in the `heavy` block. `safety_note` stays in
  `buildSources` for provenance warnings on every state that has evidence.
  Evidence block keeps source status and labels.
- Chat-path copy constants in `chat-render.js` / `chat.js` are inventoried in
  `docs/EMOTIONAL_DESIGN.md`. No hardcoded emotional lines added elsewhere.
- Crisis focus behavior and `role="alert"` stay byte-compatible.

## 9. Docs

- Rewrite `docs/EMOTIONAL_DESIGN.md` with: intent, state table (trigger, user
  need, register, shape, forbidden), prompt/gate rules, variation policy, copy
  ownership, frontend `data-tone` mapping, safety invariants, and a short
  copy inventory for chat-path strings.
- Add a link from `DESIGN.md` section 1 or 5 to `EMOTIONAL_DESIGN.md`. Do not
  duplicate the full table there.
- Leave `docs/SAFETY.md` unchanged.

## 10. Acceptance Criteria

1. State resolver tests cover every mode, reason, and safety combination,
   including priority order and `DISTRESS` staying in base state.
2. Every SSE response payload and crisis event carries valid `tone_state`;
   existing modes and fields unchanged.
3. Prompt tests assert retained safety/grounding/length/JSON clauses, presence
   of variation rules, and absence of the fixed opener template.
4. Quality tests: dismissive, promise, source-leak, Arabic, length, question
   count, personal detail checks unchanged; repeated opener triggers repair;
   no deterministic empathy prepend; failed empathy retry returns honest
   fallback.
5. Frontend: each state applies correct `data-tone`; `heavy` shows
   `support_note` outside evidence; `safety_note` provenance warning still
   renders in evidence; `pause` split between calm limit and transport error;
   crisis copy and focus unchanged; fallback tone mapping works without field.
   Backend tests cover `support_note` staying separate from `safety_note` and
   high-distress state on grounded, listen, pause-class, and hadith paths.
6. Keyboard, focus, contrast, reduced motion, and 320px reflow pass browser
   check; no console errors on served routes.
7. `docs/EMOTIONAL_DESIGN.md` rewritten and linked from `DESIGN.md`.
8. Verification run: `pytest -q`, `ruff check .`, `mypy app`, plus browser
   check on home, chat, and crisis state.

## 11. Left to Builder

- Exact new prompt wording and state-grouped comment layout in
  `messages.py`, within constraints above.
- Exact CSS spacing/color-token choices per state, within existing tokens and
  dials.
- Module placement details for `ToneState` resolver and helper names.
- Whether repeated-opener normalization strips punctuation only or also common
  greetings (keep it deterministic and tested).
- New test file names and whether to extend existing pipeline and frontend
  tests.
