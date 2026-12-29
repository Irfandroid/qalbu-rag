# Hugging Face Space deployment

`qalbu-rag` uses FastAPI, static HTML/CSS/JS, and external Supabase plus
OpenCode providers. Hugging Face Spaces with the Docker SDK is the matching
host. Streamlit Community Cloud is not a fit because this repository is not a
Streamlit app.

## 1. Prepare a clean Space tree

```powershell
python deploy/huggingface/prepare_space.py
```

The script writes `dist/huggingface-space`. Only runtime files are copied:
`app/`, `certs/`, `frontend/`, `data/manifests/`, `requirements.txt`,
`LICENSE`, `THIRD_PARTY_NOTICES.md`, the Space README, and the Dockerfile.
Tests, docs, raw data, caches, `.env`, and evaluation artifacts are excluded.
The Space `requirements.txt` contains only the runtime dependencies, not test
and lint tools.

## 2. Smoke test the image locally

```powershell
docker build -t qalbu-hf-space dist/huggingface-space
docker run --rm -p 7860:7860 `
  -e LLM_PROVIDER=opencode `
  -e EMBEDDING_PROVIDER=opencode `
  -e OLLAMA_WARMUP=0 `
  qalbu-hf-space
```

Open `http://127.0.0.1:7860/api/health`. Without database credentials,
`rag` stays unconfigured; that is expected for the smoke test.

## 3. Authenticate and create the Space

```powershell
hf auth login
hf repo create <owner>/qalbu-rag --repo-type space --space_sdk docker --exist-ok
```

Use the Hugging Face account that owns the Space. The repository name can be
different from `qalbu-rag`; the Space ID must match.

## 4. Set Space variables and secrets

In the Space page, open **Settings → Variables and secrets**.

Secrets:

- `OPENCODE_API_KEY`
- `SUPABASE_DB_URL`

Variables from `deploy/huggingface/env.example`:

- `LLM_PROVIDER=opencode`
- `EMBEDDING_PROVIDER=opencode`
- `OPENCODE_BASE_URL=https://opencode.ai/inference/go`
- `OPENCODE_MODEL=deepseek-v4.1-flash`
- `OPENCODE_EMBEDDING_MODEL=qwen3-embedding-8b`
- `EMBEDDING_DIMENSIONS=768`
- `QALBU_CORPUS=qalbu-kemenag-v1`
- `QALBU_PROFILE=huggingface`
- `APP_ENV=production`
- `PORT=7860`
- `MIN_RETRIEVAL_SCORE=0.32`
- `TOP_K_RETRIEVAL=15`
- `RETRIEVAL_PARENT_K=4`
- `MAX_CONTEXT_TOKENS=1800`
- `REQUEST_TIMEOUT_SECONDS=45`
- `CHAT_RATE_LIMIT_PER_MINUTE=10`
- `ALLOWED_ORIGINS=https://<owner>-<space>.hf.space`

## 5. Upload and verify

```powershell
hf upload <owner>/qalbu-rag dist/huggingface-space . `
  --repo-type space `
  --commit-message "Deploy Qalbu FastAPI Space"
```

The Space README declares `sdk: docker` and `app_port: 7860`. After the build
finishes, verify:

```powershell
curl.exe https://<owner>-<space>.hf.space/api/health
```

Expected health shape includes `status=ok`, `rag=configured`, `llm=opencode`,
and `embeddings=opencode`.

## Notes

- Do not upload `.env` or any secret. Use Space settings.
- Supabase must contain the same 768-dimensional embedding corpus used at runtime.
- Without Google OAuth variables, chat remains open and rate limited in memory.
- The Space runs one Uvicorn worker. The in-memory cache and rate limiter are
  process-local.
