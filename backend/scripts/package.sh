#!/usr/bin/env bash
# Build a one-click deployment tarball for thor-llm.
# Usage: bash backend/scripts/package.sh [version]
# Output: temp/dist/thor-llm-deploy-<version>.tar.gz (+ .sha256)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_DIR="$(cd "$BACKEND_DIR/.." && pwd)"
VERSION="${1:-${GITHUB_REF_NAME:-$(date -u +%Y%m%d%H%M%S)}}"
SAFE_VERSION="$(printf '%s' "$VERSION" | sed 's#[^A-Za-z0-9._-]#-#g')"

if [[ "${SKIP_FRONTEND_BUILD:-0}" != "1" ]]; then
  if command -v pnpm >/dev/null 2>&1 && [[ -d "$REPO_DIR/frontend/node_modules" ]]; then
    echo "[package] building frontend with pnpm"
    (cd "$REPO_DIR/frontend" && pnpm run build)
  fi
fi

[[ -f "$BACKEND_DIR/static/ui/chat.js" && -f "$BACKEND_DIR/templates/chat.html" ]] || {
  echo "[package] frontend build output missing; run 'cd frontend && pnpm install --frozen-lockfile && pnpm run build' first" >&2
  exit 1
}

STAGE_ROOT="$REPO_DIR/temp/package"
STAGE="$STAGE_ROOT/thor-llm"
DIST="$REPO_DIR/temp/dist"
OUT="$DIST/thor-llm-deploy-${SAFE_VERSION}.tar.gz"

rm -rf "$STAGE"
mkdir -p "$STAGE/backend" "$STAGE/frontend" "$DIST"

# Backend app + engine sources + deployment tooling; heavy build dirs are excluded.
tar -C "$BACKEND_DIR" \
  --exclude='__pycache__' --exclude='*.pyc' \
  --exclude='./engine/build' --exclude='./engine/cuda13' --exclude='./engine/models' \
  --exclude='./tests' \
  -cf - . | tar -C "$STAGE/backend" -xf -

# Frontend TypeScript sources (built templates/assets already live in backend/).
tar -C "$REPO_DIR" \
  --exclude='frontend/node_modules' --exclude='node_modules' --exclude='__pycache__' \
  -cf - frontend | tar -C "$STAGE" -xf -

tar -C "$REPO_DIR" -cf - docs README.md README.en.md AGENTS.md CLAUDE.md CONTRIBUTING.md CODE_OF_CONDUCT.md SECURITY.md CHANGELOG.md CITATION.cff LICENSE THIRD_PARTY_LICENSES .editorconfig | tar -C "$STAGE" -xf -
printf '%s\n' "$VERSION" > "$STAGE/VERSION"

cat > "$STAGE/install.sh" <<'EOF'
#!/usr/bin/env bash
# One-click installer for the unpacked thor-llm deployment package.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
exec bash "$here/backend/deploy/install.sh" "$@"
EOF

chmod 0755 "$STAGE/install.sh" \
  "$STAGE/backend/deploy/install.sh" \
  "$STAGE/backend/deploy/rollback.sh" \
  "$STAGE/backend/deploy/persist/"*.sh \
  "$STAGE/backend/deploy/persist/set-ip" \
  "$STAGE/backend/engine/serve.sh" \
  "$STAGE/backend/engine/ensure_hugepages.sh" 2>/dev/null || true

rm -f "$OUT" "$OUT.sha256"
tar -C "$STAGE_ROOT" -czf "$OUT" thor-llm
(cd "$DIST" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
echo "[package] $OUT"
cat "$OUT.sha256"
