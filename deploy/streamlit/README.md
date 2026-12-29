# Streamlit deployment (thin client)

Streamlit Community Cloud hosts Streamlit scripts only. It cannot run the
`qalbu-rag` FastAPI server, Postgres/pgvector, or the Ollama/OpenCode providers.
This directory contains a thin Streamlit UI that calls an already deployed
Qalbu API over HTTP.

## Run locally

```powershell
pip install -r deploy/streamlit/requirements.txt
$env:QALBU_API_URL = "http://127.0.0.1:8000"
streamlit run deploy/streamlit/streamlit_app.py
```

## Deploy to Streamlit Community Cloud

1. Push this repository to GitHub.
2. Go to <https://share.streamlit.io>, sign in with GitHub, click **New app**.
3. Repository: `Irfandroid/qalbu-rag`. Main file path:
   `deploy/streamlit/streamlit_app.py`.
4. In **Advanced settings → Secrets**, add:

   ```toml
   QALBU_API_URL = "https://<owner>-qalbu-rag.hf.space"
   ```

5. Deploy. Streamlit Cloud reads `deploy/streamlit/requirements.txt` first
   because it sits next to the entrypoint file, so the backend dependencies in
   the repository root are not installed.

## Caveats

- The backend must be reachable from the public internet; `127.0.0.1` will not
  work on Streamlit Cloud.
- If the backend enables Google sign-in, `/api/v1/chat` returns 401 unless you
  add a `QALBU_SESSION_COOKIE` secret containing a valid `qalbu_session` value.
  Cookies expire, so the durable fix is to disable Google sign-in on the backend
  or run the Streamlit client against an unauthenticated backend.
- Streamlit Cloud's free tier sleeps on idle; the backend is not hosted here.
