## Summary

Describe what changed and why.

## Verification

- [ ] `cd backend && python -m unittest discover -s tests -v`
- [ ] `cd frontend && pnpm run typecheck && pnpm run build`
- [ ] Shell scripts checked with `bash -n`; Python checked with `python -m py_compile`
- [ ] UI changes verified locally (or explain why not applicable)
- [ ] Docs updated (`README.md`, `README.en.md`, `docs/`) when behavior changed

## Checklist

- [ ] No secrets, real API keys, `state.sqlite`, `secret.key`, `bootstrap.txt`, or `temp/` files
- [ ] Build outputs (`backend/static/ui`, `backend/templates`) regenerated from `frontend/src`
- [ ] Related issue: #
