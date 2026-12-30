# Streamlit deployment

This directory contains the Streamlit UI for Qalbu. It supports two modes.

## Mode A: external Qalbu API (thin client)

Set `QALBU_API_URL` to a deployed FastAPI backend. Streamlit calls
`POST /api/v1/chat` over SSE.

## Mode B: embedded backend (default on Streamlit Community Cloud)

When `QALBU_API_URL` is unset, the Streamlit process starts the repository's
FastAPI app on `127.0.0.1` in a background thread and calls it locally. This
lets Streamlit Community Cloud run the full Qalbu demo without a separate
backend host.

Secrets required in Streamlit Cloud **Advanced settings -> Secrets**:

```toml
SUPABASE_DB_URL = "postgresql://..."
OPENCODE_API_KEY = "oc_sk_..."
```

Non-secret defaults are applied by `streamlit_app.py`: OpenCode LLM/embedding
providers, `qwen3-embedding-8b` 768 dimensions, corpus `qalbu-kemenag-v1`, and
open chat without Google login.

## Run locally

```powershell
pip install -r deploy/streamlit/requirements.txt
# set SUPABASE_DB_URL and OPENCODE_API_KEY, or use the repo .env
streamlit run deploy/streamlit/streamlit_app.py
```

To use an external backend instead, set `QALBU_API_URL`:

```powershell
$env:QALBU_API_URL = "http://127.0.0.1:8000"
streamlit run deploy/streamlit/streamlit_app.py
```

## Deploy to Streamlit Community Cloud

1. Push this repository to GitHub.
2. Go to <https://share.streamlit.io>, sign in with GitHub, click **Create app**.
3. Repository: `Irfandroid/qalbu-rag`. Branch: `main`. Main file path:
   `deploy/streamlit/streamlit_app.py`.
4. Open **Advanced settings -> Secrets** and add the two secrets above.
5. Deploy. Streamlit Cloud uses `deploy/streamlit/requirements.txt` because it
   sits next to the entrypoint file.

## Caveats

- Embedded mode keeps one process and sleeps on idle like any free Streamlit app.
- FastAPI and Streamlit share CPU/RAM; this is a demo deployment, not a
  high-throughput API host.
- Chat rate limiting stays in memory and resets when the app sleeps.
- If Google login is enabled in a separate backend, add a `QALBU_SESSION_COOKIE`
  secret with a valid `qalbu_session` value. Embedded mode leaves login off.
