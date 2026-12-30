# Finetuned E5 Embedding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fine-tune `intfloat/multilingual-e5-base` (768 dim) untuk retrieval Qalbu, ekspor ke ONNX, dan sediakan provider lokal opt-in yang terbukti menang pada eval terkunci.

**Architecture:** Pipeline data menghasilkan query sintetis OpenCode dari chunk `translation`/`tafsir` yang tidak dipakai eval, menambah hard negative dari E5 base, lalu training full fine-tune dengan hard negative. Model diekspor ke ONNX fp32 dan disajikan in-process lewat `LocalOnnxEmbeddingProvider`; default OpenCode `qwen3-embedding-8b` tidak berubah sampai gate lulus. Eval memakai `evaluation/retrieval_eval.py` yang sama untuk ketiga model.

**Tech Stack:** Python 3.11/3.12, pytest, httpx, SentenceTransformers (training), Optimum/ONNX (training export), `onnxruntime` + `tokenizers` + `numpy` (runtime).

**Spec:** `docs/superpowers/specs/2026-12-26-finetuned-e5-embedding-design.md`

## Global Constraints

- Dimensi tetap 768; jangan ubah schema/RPC `vector(768)`.
- Baseline produksi saat ini: OpenCode `qwen3-embedding-8b`. Default tidak boleh berubah tanpa `LOCAL_EMBEDDING_DIR`.
- Prefix E5 wajib identik training/inference: query `query: `, passage `passage: `.
- `max_seq_length = 512`; mean pooling dengan attention mask; L2 normalization.
- Input query training/mining/eval = `enrich_query(raw)[0]`, sama seperti `QuranRetriever.search`.
- Runtime target hanya lokal/VPS CPU 8 GB. Jangan tambah `torch`/`sentence-transformers` ke `requirements.txt`.
- Test unit harus lulus tanpa dependensi training; import library training secara lazy.
- Generator query hanya OpenCode API, hanya teks publik corpus, cache respons ke disk, cap biaya US$5.
- Dataset generated, model, checkpoint, dan file cache tidak di-commit; tambahkan ke `.gitignore`.
- Worktree saat ini sudah punya perubahan lain yang belum di-commit. Jangan revert, jangan stage/commit file di luar scope plan ini. Jangan commit apa pun tanpa konfirmasi user.

## Review Focus

1. `LOCAL_EMBEDDING_DIR` kosong/whitespace harus fallback ke OpenCode; path terisi tapi file model hilang harus error jelas, bukan vektor nol.
2. Model/tokenizer dengan output dimensi salah atau `embed_documents([])` harus ditangani eksplisit.
3. Teks kosong/panjang dan batch dengan padding harus menghasilkan mask yang benar, bukan mean yang ikut menghitung token padding.
4. Chunk `tafsir` panjang dipotong 512 token; query training harus dibuat dari bagian prefix yang akan di-embed.
5. Tidak boleh ada query eval yang muncul/near-duplicate di training; test dev/test tidak boleh berubah setelah test dicek.

---

### Task 1: Local ONNX embedding provider + opt-in wiring

**Files:**
- Create: `app/providers/embeddings/local.py`
- Modify: `app/core/config.py`, `app/providers/factory.py`, `app/api/routes/health.py`, `requirements.txt`, `.env.example`, `.gitignore`, `.dockerignore`, `compose.yaml`
- Test: `tests/test_local_embeddings.py`, `tests/test_provider_factory.py`

**Interfaces:**
- Consumes: kontrak `EmbeddingProvider` (`name`, `model`, `dimensions`, `manifest_version`, `embed_query`, `embed_documents`, `fingerprint`).
- Produces:
  - `LOCAL_EMBEDDING_MANIFEST_VERSION = "qalbu-e5-onnx-v1"`, `QUERY_PREFIX = "query: "`, `PASSAGE_PREFIX = "passage: "`
  - `local_embedding_fingerprint(model_name: str, dimensions: int, content: str) -> str`
  - `class LocalOnnxEmbeddingProvider(model_name: str, model_dir: str | Path, dimensions: int, max_length: int = 512, batch_size: int = 32, tokenizer: Any | None = None, session: Any | None = None)`
  - `Settings.local_embedding_model: str = "qalbu-e5-base-v1"`, `Settings.local_embedding_dir: str | None = None`, `Settings.uses_local_embeddings: bool`
  - `build_embedding_provider(settings)` returns local iff `uses_local_embeddings`, else existing OpenCode branch.
  - `embedding_identity(settings)` returns `("local", local_embedding_model)` or `("opencode", opencode_embedding_model)`.

- [ ] **Step 1: Write failing tests**

Test cases in `tests/test_local_embeddings.py`:
- `test_blank_local_dir_falls_back_to_opencode`: construct `Settings(_env_file=None, opencode_api_key="test-key", local_embedding_dir="  ")`; assert `uses_local_embeddings is False`, `isinstance(build_embedding_provider(...), OpenCodeEmbeddingProvider)`, identity `("opencode", "qwen3-embedding-8b")`.
- `test_local_dir_builds_local_provider`: `Settings(_env_file=None, local_embedding_dir="models/test", local_embedding_model="qalbu-e5-base-v1")`; monkeypatch `app.providers.factory.LocalOnnxEmbeddingProvider`, assert constructor called with model, dir, dimensions, and identity `("local", "qalbu-e5-base-v1")`.
- `test_provider_prefixes_mean_pool_normalizes_and_checks_dimensions`: fake tokenizer returns encodings with `ids=[1,2]` and `[3]` plus attention masks; fake session records feed and returns hidden states; assert query input starts `query: `, docs start `passage: `, output vectors are unit length, and padding token does not affect the mean.
- `test_provider_rejects_wrong_dimension`: fake ONNX output last dim 2 with `dimensions=768`; `pytest.raises(ValueError)`.
- `test_provider_reports_missing_artifact_files`: missing `model.onnx`/`tokenizer.json` raises `RuntimeError` naming the missing files.
- `test_empty_document_batch_returns_empty_list`: `await provider.embed_documents([]) == []`.
- `test_fingerprint_changes_with_model_dimension_and_content` (same pattern as existing `tests/test_embeddings.py`).
- `test_health_reports_local_when_local_dir_enabled`: monkeypatch `app.api.routes.health.get_settings` to local settings; `await health()` has `embeddings == "local"`.

Use `numpy` in fake session output; no real ONNX file in unit tests. In `tests/test_provider_factory.py`, keep existing OpenCode tests and add the blank-dir fallback assertion.

- [ ] **Step 2: Run tests to verify failure**

Run: `pytest tests/test_local_embeddings.py tests/test_provider_factory.py -q`
Expected: FAIL because `local.py`/settings/imports do not exist.

- [ ] **Step 3: Implement**

`app/core/config.py`:
- Add `local_embedding_model: str = "qalbu-e5-base-v1"` and `local_embedding_dir: str | None = None`.
- Add a `before` validator for `local_embedding_dir` turning blank/whitespace into `None`.
- Add `@property uses_local_embeddings -> bool: return bool(self.local_embedding_dir)`.
- Leave `embedding_dimensions` validator unchanged.

`app/providers/embeddings/local.py`:
- `local_embedding_fingerprint` hashes manifest version, model name, dimensions, `PASSAGE_PREFIX`, content (same style as other providers).
- Constructor: store fields; if `tokenizer`/`session` not injected, require `model_dir/model.onnx` and `model_dir/tokenizer.json`, load `tokenizers.Tokenizer.from_file` and `onnxruntime.InferenceSession` (imports lazy inside loader).
- Tokenize with `tokenizer.encode_batch(texts)`; manually pad `ids` to batch max using `pad_id = tokenizer.token_to_id("<pad>") or 0`; build `input_ids`, `attention_mask`, and `token_type_ids` zeros.
- ONNX feed: read `session.get_inputs()` names; always pass `input_ids`/`attention_mask`, add `token_type_ids` only if present in model inputs. `outputs = session.run(None, feed)[0]` must be `[batch, seq, dimensions]`.
- Mean pooling: sum `output * mask[..., None]`, divide by `max(mask.sum(axis=1), 1)`, L2 normalize each vector; raise `ValueError` on wrong dimension/shape or non-finite output.
- `embed_query` uses `QUERY_PREFIX`, cache key includes `local:q:{model}:{dimensions}:{text}`, runs inference in `await asyncio.to_thread(...)`.
- `embed_documents` uses `PASSAGE_PREFIX`, chunks input by `batch_size`, runs in `asyncio.to_thread`; return `[]` for empty list.

`app/providers/factory.py`: local branch before OpenCode; OpenCode branch unchanged for default.
`app/api/routes/health.py`: `"embeddings": "local" if settings.uses_local_embeddings else "opencode"`.
`requirements.txt`: add pinned `numpy`, `onnxruntime`, `tokenizers` (versions compatible with Python 3.12; install and pin).
`.env.example`: add commented optional `# LOCAL_EMBEDDING_DIR=` and `# LOCAL_EMBEDDING_MODEL=`.
`.gitignore`: append `models/`, `data/training/`, `training_artifacts/`.
`.dockerignore`: append `models/` so bobot tidak masuk build context.
`compose.yaml`: mount `./models:/service/models:ro` pada service `qalbu-api` agar path default `models/qalbu-e5-base-v1` tersedia di container tanpa masuk image.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_local_embeddings.py tests/test_provider_factory.py -q`
Expected: PASS.
Run: `ruff check app tests/test_local_embeddings.py tests/test_provider_factory.py && mypy app`
Expected: exit 0.

---

### Task 2: Eval CLI accepts cases, thresholds, and provider injection

**Files:**
- Modify: `evaluation/retrieval_eval.py`
- Test: `tests/test_retrieval_eval.py`

**Interfaces:**
- Consumes: `EmbeddingProvider` protocol.
- Produces:
  - `parse_thresholds(raw: str) -> tuple[float, ...]`
  - `load_cases(path: Path = CASES_PATH) -> list[dict[str, Any]]`
  - `evaluate(refresh: bool = False, cases_path: Path = CASES_PATH, provider: EmbeddingProvider | None = None, thresholds: tuple[float, ...] = THRESHOLDS) -> dict[str, Any]`
  - CLI flags `--cases PATH`, `--thresholds "0.1,0.2,..."`.

- [ ] **Step 1: Write failing tests** in `tests/test_retrieval_eval.py`:
  - `test_load_cases_uses_explicit_path(tmp_path)`: write a valid temp JSON `{"cases":[{"query":"q","expected":[]}]}`, assert `load_cases(path)` returns that row.
  - `test_parse_thresholds_accepts_comma_list`: `parse_thresholds("0.0,0.32,0.6") == (0.0, 0.32, 0.6)`.
  - `test_parse_thresholds_rejects_out_of_range_or_blank`: inputs `""`, `"0.2,abc"`, `"1.2"` raise `ValueError`.

- [ ] **Step 2: Run to fail**

Run: `pytest tests/test_retrieval_eval.py -q`
Expected: FAIL for missing `parse_thresholds`/wrong `load_cases` signature.

- [ ] **Step 3: Implement**
  - Change `load_cases(path: Path = CASES_PATH)` to read `path`.
  - Add `parse_thresholds`: split comma, strip; error on empty/invalid or value outside `[0.0, 1.0]`; return tuple preserving order.
  - `evaluate` accepts `cases_path`, `provider`, `thresholds`; uses `cases = load_cases(cases_path)`, `inner = provider or build_embedding_provider(settings)`, loops over `thresholds`.
  - `main`: add arguments, pass values; keep old CLI behavior working with default constants. Ensure `summary["config"]["provider"]` still set.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_retrieval_eval.py -q`
Expected: PASS.
Run: `ruff check evaluation/retrieval_eval.py tests/test_retrieval_eval.py`
Expected: exit 0.

---

### Task 3: Author and lock dev/test eval cases

**Files:**
- Modify: `evaluation/retrieval_cases.json`
- Create: `evaluation/retrieval_dev_cases.json`
- Modify: `tests/test_retrieval_eval.py`

**Interfaces:**
- `DEV_CASES_PATH = Path(__file__).parent / "retrieval_dev_cases.json"` in tests.
- Both files use existing schema: `{"version": 1, "corpus": "qalbu-kemenag-v1", "cases": [{"query": str, "expected": list[str], "tags": list[str]}]}`.

Requirements:
- Test file: total minimal **60 grounded + 10 refusal** (existing 33 grounded + 4 refusal; add minimal 27 grounded + 6 refusal, more welcome). Keep existing cases unchanged.
- Dev file: minimal **30 grounded + 5 refusal**.
- Every grounded case has 1–3 valid verse keys in the local corpus; refusal expected `[]`.
- Queries must be Indonesian, varied, non-duplicate, and not copied from chunk text; include varied emotional/reflection and Quranic information intents.
- Author/verification is done by agent per approved design; record one-line rationale per new grounded case? Use `tags` plus keep queries self-explanatory; no extra schema.

- [ ] **Step 1: Add validation tests** in `tests/test_retrieval_eval.py`:
  - parametrize `(path, min_grounded, min_refusal)` for test/dev.
  - assert grounded `1 <= len(expected) <= 3`, refusals empty, all expected keys in `load_corpus()[2]` values, no duplicate query within or across both files, all new queries unique vs existing.
  - keep existing `test_every_label_is_answerable_in_the_local_corpus` passing.

- [ ] **Step 2: Run to fail**

Run: `pytest tests/test_retrieval_eval.py -q`
Expected: FAIL because dev file missing and test file below 60/10.

- [ ] **Step 3: Author data** using local corpus (`data/raw/kemenag_corpus_verses_scrape.json`) and `scripts.kemenag` rebuild. Ensure every expected key exists; use `rg`/python to inspect matching verses/tafsir before adding. Deviate only with valid, verified labels.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_retrieval_eval.py -q`
Expected: PASS.

Lock both files; do not edit them after training/eval starts.

---

### Task 4: Training data core, prompt, and validation

**Files:**
- Create: `training/__init__.py`, `training/prompts.py`, `training/data.py`
- Test: `tests/test_training_data.py`

**Interfaces:**
- `prompts.py`:
  - `QUERY_PROMPT_VERSION = "qalbu-query-gen-v1"`
  - `SYNTHETIC_QUERY_SYSTEM_PROMPT: str`
  - `strip_chunk_heading(content: str) -> str` (remove `Surah ..., ayat ...` heading and label prefix, keep tafsir/translation body)
  - `build_query_prompt(chunk_type: str, content: str, count: int) -> tuple[str, str]` returns `(system, user)` and puts only stripped body in user prompt.
- `data.py`:
  - `REQUIRED_QUERY_FIELDS = {"raw_query","processed_query","positive_chunk_id","positive_text","target_parent_id","source_chunk_type","split"}`
  - `REQUIRED_TRIPLET_FIELDS = REQUIRED_QUERY_FIELDS | {"negative_chunk_id","negative_text","negative_parent_id"}`
  - `read_jsonl(path: Path) -> list[dict[str, Any]]`
  - `write_jsonl(path: Path, rows: Sequence[dict[str, Any]]) -> None`
  - `load_locked_parents(paths: Sequence[Path]) -> set[str]`
  - `eligible_training_chunks(chunks: Sequence[dict[str, Any]], locked_verse_keys: set[str]) -> list[dict[str, Any]]`
  - `is_near_duplicate(a: str, b: str, threshold: float = 0.8) -> bool` (char 5-gram Jaccard, normalized lowercase/whitespace)
  - `dedupe_query_rows(rows: Sequence[dict], eval_queries: Sequence[str], threshold: float = 0.8) -> list[dict]`
  - `validate_query_row(row: dict) -> None`; `validate_triplet(row: dict) -> None`.

- [ ] **Step 1: Write failing tests** in `tests/test_training_data.py`:
  - `test_prompt_strips_surah_heading_and_requires_no_numbers`: input content with `Surah 39, ayat 53\nTafsir Kemenag:\n...`; assert body contains tafsir, not `Surah`/`39:53`; system prompt mentions Indonesian first-person reflection and forbids verse citations.
  - `test_eligible_chunks_excludes_locked_parents_and_keeps_only_translation_tafsir`: fixture chunks with metadata `verse_key`; assert excluded keys and chunk types.
  - `test_dedupe_drops_exact_near_duplicate_and_eval_duplicate`: near duplicate with swapped whitespace/case or high n-gram overlap removed; eval query removed.
  - `test_validate_query_row_requires_processed_query_from_enrich`: valid row `processed_query = enrich_query(raw)[0]` passes; stale/wrong processed query raises `ValueError`.
  - `test_validate_triplet_rejects_negative_same_chunk_or_parent`: valid triplet passes; same chunk id or same parent id as target raises `ValueError`; missing field raises `ValueError`.

- [ ] **Step 2: Run to fail**

Run: `pytest tests/test_training_data.py -q`
Expected: FAIL because modules/functions missing.

- [ ] **Step 3: Implement**
  - `prompts.py` system prompt: generate standalone queries from a chunk; Indonesian; first-person user voice; short (1–2 sentences); no surah/verse numbers; no diagnosis; no copying >4 consecutive words; output JSON schema described in user prompt (`{"queries": [...]}`).
  - `data.py` uses `app.rag.query_processing.enrich_query` in validation; duplicate logic normalizes with `re.sub(r"\s+", " ", text.casefold()).strip()`; char 5-grams; Jaccard = intersection/union (empty union => equal only).
  - `eligible_training_chunks` reads `chunk["metadata"]["verse_key"]`; keeps `chunk_type in {"translation","tafsir"}`; excludes locked keys.
  - `validate_triplet` checks negative parent differs from `target_parent_id` and negative id differs from positive id, plus `validate_query_row`.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_training_data.py -q`
Expected: PASS.
Run: `ruff check training tests/test_training_data.py`
Expected: exit 0.

---

### Task 5: OpenCode synthetic query generator with cache/budget

**Files:**
- Create: `training/generate_queries.py`
- Test: `tests/test_generate_queries.py`

**Interfaces:**
- `class OpenCodeQueryGenerator`:
  - `__init__(api_key, model="deepseek-v4.1-flash", base_url="https://opencode.ai/inference", timeout_seconds=120, max_retries=3, client: httpx.AsyncClient | None = None)`
  - `async generate(chunk_type: str, content: str, count: int) -> tuple[list[str], dict[str, int]]` returns valid queries and usage `{"prompt_tokens": int, "completion_tokens": int}`.
- Helpers:
  - `response_cache_key(model: str, version: str, chunk_id: str, chunk_type: str, count: int) -> str`
  - `parse_queries_content(content: str, count: int) -> list[str]`
  - `estimate_cost_usd(prompt_tokens: int, completion_tokens: int, input_price_per_million: float, output_price_per_million: float) -> float`
- CLI flags: `--out` default `data/training/query_pairs.jsonl`, `--cache` default `data/training/query_cache.json`, `--locked-test evaluation/retrieval_cases.json`, `--locked-dev evaluation/retrieval_dev_cases.json`, `--per-translation 3`, `--per-tafsir 4`, `--max-cost-usd 5.0`, `--input-price-per-million 0.15`, `--output-price-per-million 0.60`.

Requirements:
- Call OpenCode OpenAI-compatible endpoint `{base_url}/openai/v1/chat/completions` with Authorization header and `x-opencode-session: ses_qalbu`, JSON response format object, same retry style as `app/providers/llm/opencode.py`.
- Prompt includes only stripped chunk body, never verse key/heading.
- For each returned query: strip, reject empty, reject if contains a verse/surah citation pattern (`\b\d+:\d+\b`, `surah`, `surat`, `ayat`), `enrich_query(raw)[0]`, dedupe.
- Cache raw API response by cache key; cache JSON stores entries + accumulated prompt/completion tokens and estimated cost. Persist after each chunk; on resume reuse cached responses without spending budget.
- Stop before a new API call that would exceed `--max-cost-usd`; print total usage/cost and exit nonzero if cap hit before completion.
- Output query rows with all `REQUIRED_QUERY_FIELDS` except negative fields; `positive_text` is full chunk `content`.

- [ ] **Step 1: Write failing tests**:
  - `test_generator_posts_expected_payload_and_parses_queries` using `httpx.MockTransport`, assert path `/inference/openai/v1/chat/completions`, auth header, model, `response_format`, user prompt excludes `Surah 2, ayat 45`; return JSON content `{"queries":["Aku merasa hampa...", "Aku capek..."]}`; assert queries and usage.
  - `test_parse_queries_content_drops_empty_duplicates_and_citations`: returns at most `count`, removes duplicates, removes `QS 2:45`.
  - `test_estimate_cost_usd`: 1M/1M tokens at prices 0.15/0.60 => `0.75`.
  - `test_response_cache_key_changes_with_model_version_chunk_and_count`.

- [ ] **Step 2: Run to fail**

Run: `pytest tests/test_generate_queries.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement** generator and CLI. Use settings `opencode_api_key`, `opencode_model`, `opencode_base_url`; raise clear `RuntimeError` if key missing. Cache file shape `{"version":1,"entries":{key:{"content":str,"usage":{...}}},"totals":{"prompt_tokens":int,"completion_tokens":int,"cost_usd":float}}`. CLI prints chunk progress and saved output path.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_generate_queries.py -q`
Expected: PASS.
Run: `ruff check training/generate_queries.py tests/test_generate_queries.py`
Expected: exit 0.

---

### Task 6: Hard-negative mining

**Files:**
- Create: `training/mine_negatives.py`
- Test: `tests/test_mine_negatives.py`

**Interfaces:**
- `def mine_negatives(rows: Sequence[dict[str, Any]], chunks: Sequence[dict[str, Any]], encode: Callable[[list[str]], list[list[float]]], *, negatives_per_query: int = 2, candidate_top_k: int = 50) -> list[dict[str, Any]]`
  - `encode` receives strings already prefixed (`query: ` or `passage: `), returns vectors same length.
  - For each row: cosine-similarity query vs all chunks; scan top `candidate_top_k`; skip chunk id == positive id and `parent_id` == `target_parent_id`; take up to `negatives_per_query` as separate triplet rows (one negative per row) or pick first into the row? **Decide: emit one triplet row per selected negative.** Keep all fields of query row, add negative fields, validate triplet.
- CLI: `python -m training.mine_negatives --pairs data/training/query_pairs.jsonl --out data/training/triplets.jsonl --base-model intfloat/multilingual-e5-base --negatives 2`.
  - Loads corpus via `evaluation.retrieval_eval.load_corpus`, lazy imports `SentenceTransformer`, encodes with `normalize_embeddings=True`, batch size 32.
- If a row has zero valid negatives, omit it and print count; fail if zero triplets total.

- [ ] **Step 1: Write failing tests** with fake `encode` mapping text to simple vectors:
  - `test_mine_negatives_skips_same_parent_and_positive_chunk`: positive parent p1, nearest chunk p2 chosen, sibling in p1 skipped; output has negative id p2 and validates.
  - `test_mine_negatives_emits_requested_count_and_respects_candidate_limit`: 3 chunks, negatives_per_query=1 returns 1 row per query; `candidate_top_k=1` only inspects top candidate and omits query if that candidate is same parent.
  - `test_mine_negatives_passes_e5_prefixes_to_encoder`: recorded encoder inputs include `query: ` and `passage: `.

- [ ] **Step 2: Run to fail**

Run: `pytest tests/test_mine_negatives.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement** cosine math in pure Python/numpy, lazy training imports in CLI only; validate output triplet; preserve provenance.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_mine_negatives.py -q`
Expected: PASS.
Run: `ruff check training/mine_negatives.py tests/test_mine_negatives.py`
Expected: exit 0.

---

### Task 7: Training and ONNX export scripts

**Files:**
- Create: `training/st_provider.py`, `training/train_e5.py`, `training/export_onnx.py`, `requirements-train.txt`
- Test: `tests/test_training_scripts.py`

**Interfaces:**
- `training/st_provider.py`:
  - `class SentenceTransformerEmbeddingProvider(model_obj: Any, model_name: str, dimensions: int = 768)` implementing `EmbeddingProvider` (`name="st"`, `manifest_version="qalbu-e5-st-v1"`, prefixes, `embed_query`, `embed_documents`, `fingerprint`). `model.encode(...)` called via `asyncio.to_thread`; returns plain `list[list[float]]`.
- `training/train_e5.py`:
  - lazy imports `sentence_transformers`, `torch`.
  - helpers importable without training deps: `build_input_examples(rows)` returns list of objects with `texts == [processed_query, positive_text, negative_text]` (can use a small tuple/list or local dataclass; no torch import at module import time); `validate_training_rows(rows)` calls `validate_triplet`.
  - CLI: `--train-file`, `--dev-cases`, `--output-dir`, `--base-model intfloat/multilingual-e5-base`, `--epochs 3`, `--batch-size 16`, `--lr 1.5e-5`, `--warmup-ratio 0.1`, `--weight-decay 0.01`, `--seed 42`.
  - Use `MultipleNegativesRankingLoss` with triplet examples; `model.max_seq_length = 512`; evaluate dev after each epoch with `evaluation.retrieval_eval.evaluate(cases_path=..., provider=SentenceTransformerEmbeddingProvider(...), thresholds=(0.0,))`; save best checkpoint by dev `ceiling.recall_at_10` then `ceiling.mrr`; save `training_config.json`.
  - If `gradient_accumulation` unsupported by chosen ST version, use `--batch-size 32` on larger GPU / `16` on 16 GB and record actual effective batch in config.
- `training/export_onnx.py`:
  - CLI `--model-dir` (ST checkpoint or HF encoder dir), `--output-dir` default `models/qalbu-e5-base-v1`.
  - lazy imports; extract encoder + tokenizer; export feature-extraction ONNX; write `model.onnx` and tokenizer files (`tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json` when present); verify with `LocalOnnxEmbeddingProvider` embedding a sample and output dim 768; write `artifact.json` with model name, base model, sha256 of `model.onnx`, export timestamp.
  - Support exporting base E5 without fine-tune (`--model-dir intfloat/multilingual-e5-base --base-only`) for baseline comparison.
- `requirements-train.txt`: pinned training/export deps (`torch`, `sentence-transformers`, `transformers`, `optimum[onnxruntime]`, `datasets`, `accelerate`) chosen at implementation time.

- [ ] **Step 1: Write failing tests**:
  - `test_st_provider_uses_prefixes_and_normalizes`: fake model with `encode` returning numpy arrays or lists; assert prefixes, output list of lists.
  - `test_build_input_examples_uses_processed_query_positive_negative`: rows -> `texts` order; lazy imports mean test runs without torch.
  - `test_validate_training_rows_rejects_bad_triplet`: same parent negative raises.
  - `test_export_validates_artifact_files`: helper `validate_onnx_artifact(dir)` fails on missing `model.onnx`/`tokenizer.json` and succeeds with both files.

- [ ] **Step 2: Run to fail**

Run: `pytest tests/test_training_scripts.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement** with lazy training imports. Document GPU commands in module docstrings. Do not add training libs to runtime requirements.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_training_scripts.py -q`
Expected: PASS.
Run: `ruff check training tests/test_training_scripts.py`
Expected: exit 0.

---

### Task 8: Gate comparator and threshold selection

**Files:**
- Create: `evaluation/model_gate.py`
- Test: `tests/test_model_gate.py`

**Interfaces:**
- `def select_threshold(sweep: dict[str, dict[str, float]], baseline_empty_rate: float) -> float`
  - parse float threshold keys; keep `empty_rate <= baseline_empty_rate`; choose max `recall_at_4`; tie-break higher threshold; raise `ValueError` if no candidate.
- `def paired_bootstrap(left: Sequence[float], right: Sequence[float], samples: int = 1000, seed: int = 0) -> dict[str, float]`
  - left = candidate per-case metric, right = baseline per-case metric; resample paired differences; return `mean_difference`, `ci_low`, `ci_high` (95% percentile).
- `def case_metrics(report: dict[str, Any]) -> dict[str, list[float]] | ...` internal helper.
- `def evaluate_gate(baseline: dict, e5_base: dict, finetuned: dict, samples: int = 1000) -> dict[str, Any]`
  - align grounded routed cases by query; raise if query sets differ.
  - `checks`: finetuned mean `wide_recall_at_10` > baseline and > e5_base; finetuned mean `wide_mrr` > baseline and > e5_base; finetuned mean `recall_at_4` >= baseline; finetuned empty rate <= baseline + 0.02.
  - return `passed = all(checks.values())`, metrics means, `bootstrap` for primary metrics.
- CLI subcommands:
  - `python -m evaluation.model_gate select-threshold --report DEV_CANDIDATE.json --baseline-report DEV_BASELINE.json`
  - `python -m evaluation.model_gate compare --baseline TEST_BASE.json --e5-base TEST_E5.json --finetune TEST_FT.json --out evaluation/model-comparison.json`
  - compare exits 0 if pass, 1 if fail.

- [ ] **Step 1: Write failing tests** in `tests/test_model_gate.py` with synthetic report rows:
  - `test_select_threshold_maximizes_recall_without_worse_empty_rate`: sweep with thresholds 0.2/0.4/0.6; choose expected; tie higher threshold; raise if all empty worse.
  - `test_evaluate_gate_passes_when_finetune_beats_both_on_primary_metrics`: synthetic per-query rows where FT wide recall/MRR higher, recall@4 >= baseline, empty <= baseline+0.02; assert passed.
  - `test_evaluate_gate_fails_on_mrr_drop_or_empty_rate_regression`: one failing check toggles passed false.
  - `test_evaluate_gate_rejects_mismatched_query_sets`.
  - `test_paired_bootstrap_identical_is_zero` and all-positive-difference CI positive.

- [ ] **Step 2: Run to fail**

Run: `pytest tests/test_model_gate.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement** using stdlib `random.Random(seed)` for bootstrap (deterministic tests) and `evaluation/retrieval_eval.py` metric helpers where suitable; write JSON with ensure_ascii=False indent 2.

- [ ] **Step 4: Run checks**

Run: `pytest tests/test_model_gate.py -q`
Expected: PASS.
Run: `ruff check evaluation/model_gate.py tests/test_model_gate.py`
Expected: exit 0.

---

### Task 9: Run pipeline, train, export, gate, and document

**Files:**
- Create: `evaluation/model-comparison.json`, `docs/training-e5.md` (or update `README.md`/`docs/ARCHITECTURE.md` section only after gate pass)
- Artifacts (ignored): `data/training/query_pairs.jsonl`, `data/training/triplets.jsonl`, `data/training/query_cache.json`, `training_artifacts/`, `models/qalbu-e5-base-v1/`.

**Preconditions / blockers to record:**
- `OPENCODE_API_KEY` should be available in environment; **never print it**.
- GPU environment (Colab/Kaggle/RunPod with >=16 GB VRAM) needed for full fine-tune; local machine is CPU 8 GB and cannot be the final training host.
- If either is unavailable, implement/verify Tasks 1–8 and stop before generation/training; report exactly which precondition is missing.

- [ ] **Step 1: Run unit checks**

Run: `pytest -q && ruff check . && mypy app`
Expected: PASS; record any pre-existing failures separately (do not hide them).

- [ ] **Step 2: Generate query dataset**

Run: `python -m training.generate_queries --out data/training/query_pairs.jsonl`
Expected: JSONL > 0 rows; `processed_query == enrich_query(raw_query)[0]`; no locked eval verse keys as `target_parent_id`; no duplicate/near-duplicate eval queries.
Then agent reviews a random 10% sample with the checklist (positive supports query, query first-person Indonesian, no verse citation/copying, valid labels); record failures/rejections in `data/training/review_report.json`; remove failed rows and re-check counts.

- [ ] **Step 3: Mine hard negatives**

Run: `python -m training.mine_negatives --pairs data/training/query_pairs.jsonl --out data/training/triplets.jsonl --negatives 2`
Expected: triplets > 0; every row passes `validate_triplet`; no negative shares positive parent/chunk; print dropped-row count.

- [ ] **Step 4: Baseline evaluation**

Export base E5 ONNX (requires training env):
`python -m training.export_onnx --model-dir intfloat/multilingual-e5-base --base-only --output-dir models/qalbu-e5-base-baseline`
Run dev/test reports:
- OpenCode baseline: `python -m evaluation.retrieval_eval --cases evaluation/retrieval_dev_cases.json --thresholds "0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8" --json evaluation/dev-baseline.json`
- E5 base: set `LOCAL_EMBEDDING_DIR=models/qalbu-e5-base-baseline`, `LOCAL_EMBEDDING_MODEL=qalbu-e5-base-baseline` for the eval command; write `evaluation/dev-e5base.json`.
- Repeat exact commands with `evaluation/retrieval_cases.json` for test reports (`-test` suffix) only after dev thresholds chosen.
Expected: reports written; baseline qwen3 uses current OpenCode config.

- [ ] **Step 5: Train on GPU**

On GPU host with `requirements-train.txt` installed:
`python -m training.train_e5 --train-file data/training/triplets.jsonl --dev-cases evaluation/retrieval_dev_cases.json --output-dir training_artifacts/e5-finetuned --epochs 3`
Expected: checkpoints saved; `training_config.json` records seed, lr, batch, best epoch/dev metrics. Select best checkpoint; export:
`python -m training.export_onnx --model-dir training_artifacts/e5-finetuned/best --output-dir models/qalbu-e5-base-v1`
Expected: `model.onnx`, tokenizer files, `artifact.json`; provider smoke embed returns 768.

- [ ] **Step 6: Choose thresholds and run final test**

For each model, run dev report if not already (fine-tuned dev report with `LOCAL_EMBEDDING_DIR=models/qalbu-e5-base-v1`). Use:
`python -m evaluation.model_gate select-threshold --report evaluation/dev-e5ft.json --baseline-report evaluation/dev-baseline.json`
Repeat for E5 base; record thresholds. Re-run dev/test reports with selected `MIN_RETRIEVAL_SCORE` env per model to get per-case production metrics. Then run final test reports for all three with frozen thresholds and:
`python -m evaluation.model_gate compare --baseline evaluation/test-baseline.json --e5-base evaluation/test-e5base.json --finetune evaluation/test-e5ft.json --out evaluation/model-comparison.json`
Expected: JSON contains pass/fail and bootstrap; exit 0 only on lulus.

- [ ] **Step 7: Decide and document**
  - If gate fails: do not set `LOCAL_EMBEDDING_DIR`; document failure and stop.
  - If gate passes: update `docs/training-e5.md` with commands, artifact checksum, usage/cost, eval table, chosen thresholds, model size, and rollback. Update README/ARCHITECTURE provider notes only if model is actually deployed. Run `python -m scripts.kemenag.sync --reembed` only after explicit user confirmation because it rewrites corpus vectors in DB.
  - If fp32 ONNX cannot fit memory or misses the p95 budget on the target VPS, test an int8 dynamic-quantized candidate only if it still passes the same eval gate; otherwise do not deploy it.
  - Run final `pytest -q && ruff check . && mypy app`.

**Interfaces produced for deployment:** `LOCAL_EMBEDDING_DIR=models/qalbu-e5-base-v1`, `LOCAL_EMBEDDING_MODEL=qalbu-e5-base-v1`; unset to rollback to OpenCode; then `sync --reembed`.
