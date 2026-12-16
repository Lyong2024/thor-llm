# CLAUDE.md

This file is a pointer for coding agents. The shared repository contract lives in
[`AGENTS.md`](AGENTS.md); read it before making changes.

Quick orientation:

- Product name: `thor-llm` (gateway + DeepSeek-style chat UI + console for a local CUDA engine).
- Layout: `frontend/` (TypeScript, builds into `backend/static/ui` and `backend/templates`),
  `backend/` (FastAPI + `engine/` + `deploy/` + `scripts/`), `docs/`, `.github/`, `temp/` (gitignored).
- Never hand-edit `backend/static/ui` or `backend/templates`; edit `frontend/src` and run:
  ```bash
  cd frontend && npm run typecheck && npm run build
  ```
- Backend tests:
  ```bash
  cd backend && python -m unittest discover -s tests -v
  ```
- Local end-to-end:
  ```bash
  python backend/scripts/dev.py --reset --fake-engine --fake-tegra
  ```
- Deploy: `sudo bash backend/deploy/install.sh` (or the unpacked one-click package's `./install.sh`).
  Package: `bash backend/scripts/package.sh <version>`; CI: `.github/workflows/ci-package.yml`.
- Admin-configurable brand logo/icon lives in `backend/branding.py` (SQLite `branding` table).
- Never commit `state.sqlite`, `secret.key`, `bootstrap.txt`, `temp/`, or real credentials.
- License: MIT (see `LICENSE`). Privacy / terms: `docs/PRIVACY.md`, `docs/TERMS.md`.
