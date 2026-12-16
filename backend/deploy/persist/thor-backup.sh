#!/bin/bash
# Build a code+state snapshot on /zeekr_map so a cold boot can rebuild thor-llm.
# Models stay where they are; this only carries what the services need to start.
set -euo pipefail

DATA=/zeekr_data/thor-llm
BACKUP_DIR=/zeekr_map/thor-llm-backup
TMP="$BACKUP_DIR/thor-llm.tgz.tmp"

[[ -x "$DATA/engine/serve.sh" ]] || { echo "[thor-backup] missing $DATA/engine/serve.sh" >&2; exit 1; }
mkdir -p "$BACKUP_DIR"
rm -f "$TMP"

if [[ -f "$DATA/state.sqlite" ]]; then
    python3 - "$DATA/state.sqlite" <<'PY'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
con.close()
PY
fi

items=(
    thor-llm/backend
    thor-llm/frontend
    thor-llm/deploy
    thor-llm/docs
    thor-llm/py
    thor-llm/runtime
    thor-llm/dsh/mcp.env
    thor-llm/dsh/home
    thor-llm/README.md
    thor-llm/AGENTS.md
    thor-llm/engine
)
if [[ -d "$DATA/config" ]]; then
    items+=("thor-llm/config")
fi
for extra in state.sqlite secret.key bootstrap.txt; do
    [[ -e "$DATA/$extra" ]] && items+=("thor-llm/$extra")
done

tar -czf "$TMP" -C /zeekr_data \
    --exclude='thor-llm/frontend/node_modules' \
    --exclude='thor-llm/backend/__pycache__' \
    --exclude='*/__pycache__' \
    "${items[@]}"

mv "$TMP" "$BACKUP_DIR/thor-llm.tgz"
echo "[thor-backup] wrote $BACKUP_DIR/thor-llm.tgz"
