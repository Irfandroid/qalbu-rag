# Security policy

Qalbu is an experimental portfolio project and does not currently publish a supported production release.

## Implemented controls

- **Sign-in and sessions:** optional Google OAuth with a signed `state` token and
  HttpOnly, SameSite=Lax session cookie. Cookies are marked Secure on HTTPS, the
  session secret must be at least 32 characters, and post-login redirects accept
  only same-site paths.
- **Browser hardening:** the API and the lighttpd frontend send a restrictive
  Content-Security-Policy, `X-Frame-Options: DENY`, `X-Content-Type-Options:
  nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and
  `Cross-Origin-Opener-Policy`. HSTS is added when the API is reached over HTTPS.
  Chat responses use `Cache-Control: no-store`.
- **Input and abuse limits:** Pydantic caps chat messages at 1500 characters,
  request bodies are capped at 16 KiB with `413`, and the chat endpoint is
  rate-limited per client IP (IPv6 collapsed to `/64`). Client IPs come from
  `Forwarded` only when `TRUST_PROXY_HEADERS=1`, otherwise from the socket peer.
  Generation and request timeouts are bounded.
- **Output and data handling:** chat failures return generic error codes and
  request IDs without stack traces. SQL uses asyncpg parameters, never string
  interpolation. Provider API keys stay server-side, never enter prompts, logs,
  or browser responses, and are not cached as plaintext.
- **Local history restore:** stored chat snapshots are sanitized on restore:
  executable/embed tags, inline event handler attributes, and `javascript:`,
  `vbscript:`, or `data:` URLs are removed.
- **Deployment hygiene:** the container runs as non-root user `qalbu`.
  `.gitignore` and `.dockerignore` exclude `.env` files, keys, deploy SSH files,
  and logs. Supabase TLS verification uses the bundled root CA.

## Verification

```powershell
python -m pytest -q tests/test_security.py tests/test_auth.py tests/test_rate_limit_proxy.py
python -m pytest -q
python -m ruff check .
python -m mypy app
```

`tests/test_security.py` covers response security headers, HSTS over HTTPS,
request-size rejection, and `no-store` on chat responses.

## Reporting

Do not open a public issue containing API keys, personal conversations, database credentials, exploit payloads, or private health information. Contact the repository owner privately through the GitHub profile until a dedicated security contact is published.

## Secret handling

- Keep real credentials only in untracked `.env` files or a deployment secret store.
- Never expose `SUPABASE_SECRET_KEY` or `SUPABASE_SERVICE_ROLE_KEY` to browser code.
- Rotate any credential pasted into chat, logs, screenshots, issues, or commits.
- Review staged changes for tokens before every push.

## Public repository hygiene

- Use placeholders such as `SERVER_IP`, `example.com`, and `<PROJECT_REF>` in README, issues, and screenshots.
- Do not publish VPS addresses, SSH commands containing private paths, `.env` contents, deployment logs,
  database dumps, backups, or personal conversations.
- Run a staged diff review before pushing and redact sensitive values from any diagnostic output.
- A secret found in Git history must be revoked and rotated; deleting it from the latest file is not enough.

## Known non-production properties

- Rate limiting and caches are process-local.
- The development Compose file uses a bind mount and auto-reload.
- Corpus licenses and upstream redistribution permissions are not fully verified.
- The configured crisis contact is a release gate and must not be invented.
- The application is not a clinical or emergency-response system.
