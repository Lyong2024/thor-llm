#!/bin/bash
# Compatibility entry for manual recovery.
# The canonical cold-boot chain is deploy/persist/thor-restore.sh
# (installed at /zeekr_data/llm/persist/thor-restore.sh).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
exec bash "$HERE/../deploy/persist/thor-restore.sh" "$@"
