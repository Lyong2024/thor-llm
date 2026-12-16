#!/usr/bin/env bash
# Restore the legacy pico services. Does not delete thor-llm state.
set -euo pipefail
[[ "$(id -u)" -eq 0 ]] || { echo "run as root" >&2; exit 1; }
systemctl stop thor-llm.service thor-engine.service thor-caddy.service 2>/dev/null || true
systemctl disable thor-llm.service thor-engine.service thor-caddy.service 2>/dev/null || true
rm -f /etc/systemd/system/thor-caddy.service /etc/systemd/system/multi-user.target.wants/thor-caddy.service
for unit in qwen4 pico-gateway dsh caddy; do
    systemctl enable --now "${unit}.service"
done
echo "[thor-rollback] legacy services restored"
