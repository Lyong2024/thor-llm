# Contributing to thor-llm

Thanks for helping improve thor-llm. Please read [`AGENTS.md`](AGENTS.md) and
[`docs/architecture.md`](docs/architecture.md) first.

## Development setup

Requirements: Python 3.12+, Node.js 22+ and npm. A GPU / Thor board is only needed for real
inference; UI and backend tests run on any laptop.

```bash
# Backend tests
cd backend
python -m unittest discover -s tests -v

# Frontend typecheck and static build
cd ../frontend
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run build

# Local demo with fake engine and fake tegrastats (data goes to temp/dev/)
cd ..
python backend/scripts/dev.py --reset --fake-engine --fake-tegra
# open http://127.0.0.1:8092/
```

`temp/` is gitignored for scratch files, local databases and packaged artifacts.

## Pull request checklist

- [ ] Backend tests pass (`cd backend && python -m unittest discover -s tests -v`).
- [ ] Frontend passes `pnpm run typecheck` and `pnpm run build`; commit both source and the
      regenerated `backend/static/ui` + `backend/templates` when UI changes.
- [ ] Changed behavior is documented in `README.md`, `README.en.md` and `docs/`.
- [ ] No secrets, tokens, real API keys, `state.sqlite`, `secret.key`, `bootstrap.txt` or
      `temp/` files are committed.
- [ ] Shell scripts stay LF and pass `bash -n`; Python files pass `python -m py_compile`.
- [ ] New routes or proxy/header changes include a backend test.

## Coding conventions

- Frontend source is strict TypeScript in `frontend/src`; never edit build output by hand.
- Backend is FastAPI + SQLite; keep routes under `/api/ui/` permission-checked on the server.
- Brand name stays `thor-llm`; do not reintroduce legacy `pico-thor-qwen4` product branding.
- Keep changes focused; delete dead code rather than leaving compatibility shims.

## Reporting issues

Use the GitHub issue templates and include steps to reproduce, expected vs actual behavior,
and the commit or package version. Security issues must follow [`SECURITY.md`](SECURITY.md)
instead of public issues.

By contributing you agree that your contributions are licensed under the MIT License
(`LICENSE`).
