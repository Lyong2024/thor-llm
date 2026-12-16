# Security Policy

## Supported versions

Only the latest `main` branch and the most recent tagged deployment package are supported with
security fixes.

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Report them privately to the
deployment maintainer or through GitHub's private vulnerability reporting for this repository.
Include the affected version, reproduction steps, impact, and any suggested mitigation. We will
acknowledge the report and coordinate a fix and disclosure timeline.

## Security model and hardening notes

- `thor-llm` is designed for local or LAN deployment behind a trusted network boundary.
  `/api/ui/*` admin routes require an authenticated session with the matching RBAC permission
  (`users.write`, `roles.manage`, etc.); `/v1/*` requires `Authorization: Bearer sk-thor-...`.
  Inference and the CUDA engine listen on loopback (`127.0.0.1:8091`) only.
- Passwords are stored as salted hashes; API keys are shown once and stored as SHA-256 hashes;
  sessions use HttpOnly cookies. Do not reuse deployment credentials elsewhere.
- Never commit `state.sqlite`, `secret.key`, `bootstrap.txt`, generated local state, or real
  API keys. The `temp/` directory and `.env`-style state are gitignored.
- The board default deployment is HTTP on port 80 (private LAN, no trusted certificate). Enabling TLS
  requires a certificate/key pair and `/etc/thor-llm/backend.env`; see `docs/security.md`.
- Authentication hardening: scrypt password hashes, hashed session tokens, HttpOnly/SameSite=Lax
  cookies with automatic `Secure` over HTTPS, Origin/Referer CSRF checks for cookie writes,
  login/password/signup rate limits, `docs/test/api` feature gates, and strict CSP/security headers.
- Conversation URLs use DeepSeek's `/a/chat/s/<conversation_id>` shape; creating a chat generates
  the id and URL immediately, and history/back/forward and direct links resolve by id.
- Engine runtime parameters (context size, slots, GPU layers, batching, cache types, precision,
  alias) are validated and persisted to `/zeekr_data/thor-llm/config/engine.env` via the admin
  `/api/ui/engine/config` API and `engine_config.py`; the admin model page exposes them.
- Uploaded custom brand files are limited to 512 KB and allowed image MIME types; SVG is served
  with `Content-Security-Policy: default-src 'none'` and without inline execution.
- File attachments are parsed in the browser and included in messages to the local model only;
  enabling third-party web search sends the query text to the configured search provider.
- Administrator password recovery from the server shell uses
  `backend/scripts/reset_password.py <username>`; it clears existing sessions but does not revoke
  API keys. Revoke keys from the dashboard if compromise is suspected.
- Report exposed secrets immediately and rotate the affected API keys and passwords.
