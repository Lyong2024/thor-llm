#!/bin/bash
# thor-llm cold-boot restore.
# Safe to run at any time; idempotent. Called from /zeekr_data/llm/persist/restore.sh.
set -u
exec 9>/run/thor-restore.lock
flock -n 9 || { echo '[thor-restore] another run is active'; exit 0; }

DATA=/zeekr_data/thor-llm
BACKUP=/zeekr_map/thor-llm-backup/thor-llm.tgz
LEGACY_NODE=/zeekr_data/node
LEGACY_DSH=/zeekr_data/dsh

log() { echo "[thor-restore] $*"; }

# 1. Stop the storage quota cleaner before it can purge anything else.
for unit in om-partition-manager.service; do
    systemctl stop "$unit" 2>/dev/null || true
    systemctl mask "$unit" 2>/dev/null || true
done
for unit in ap.service ctx_store.service du_auth.service du_decomp.service \
             dubhc_plugin.service dulink_router.service dumaster.service \
             dutii.service nv_nvlog_mgr_daemon.service mcu_log.service \
             logrotate.service logrotate.timer fwupd-refresh.service alpha-zdi-ota.service; do
    systemctl stop "$unit" 2>/dev/null || true
    systemctl mask "$unit" 2>/dev/null || true
done

# 2. Restore the tree from the snapshot on /zeekr_map when it is gone.
if [[ ! -x "$DATA/engine/serve.sh" ]]; then
    if [[ -f "$BACKUP" ]]; then
        log "restoring $DATA from $BACKUP"
        mkdir -p /zeekr_data
        rm -rf "$DATA"
        tar -xzf "$BACKUP" -C /zeekr_data || { log "backup extract failed"; exit 1; }
    else
        log "no backup at $BACKUP; cannot restore"
        exit 1
    fi
    rm -f "$DATA/state.sqlite-wal" "$DATA/state.sqlite-shm"
fi
mkdir -p "$DATA/dsh/workspace" "$DATA/dsh/home" "$DATA/runtime/dsh"
if [[ ! -e "$DATA/models" && -d /zeekr_data/pico-models ]]; then
    ln -s /zeekr_data/pico-models "$DATA/models"
fi

# 3. Re-link runtimes that the snapshot keeps outside the tree.
mkdir -p "$DATA/runtime/dsh"
if [[ ! -x "$DATA/runtime/node/bin/node" && -d "$LEGACY_NODE" ]]; then
    mkdir -p "$DATA/runtime/node"
    cp -al "$LEGACY_NODE/." "$DATA/runtime/node/" 2>/dev/null || cp -a "$LEGACY_NODE/." "$DATA/runtime/node/"
fi
if [[ ! -x "$LEGACY_DSH/prefix/bin/dsh" && -f "$LEGACY_DSH/prefix/lib/node_modules/@deepseek-ai/dsh/lib/bin.js" ]]; then
    mkdir -p "$LEGACY_DSH/prefix/bin"
    ln -sf ../lib/node_modules/@deepseek-ai/dsh/lib/bin.js "$LEGACY_DSH/prefix/bin/dsh"
    chmod +x "$LEGACY_DSH/prefix/lib/node_modules/@deepseek-ai/dsh/lib/bin.js"
fi
if [[ ! -x "$DATA/runtime/dsh/prefix/bin/dsh" && -f "$LEGACY_DSH/prefix/lib/node_modules/@deepseek-ai/dsh/lib/bin.js" ]]; then
    mkdir -p "$DATA/runtime/dsh/prefix"
    cp -al "$LEGACY_DSH/prefix/." "$DATA/runtime/dsh/prefix/" 2>/dev/null || cp -a "$LEGACY_DSH/prefix/." "$DATA/runtime/dsh/prefix/"
fi

# 4. Reinstall units; /etc is an overlay that a cold boot resets.
rm -f /etc/systemd/system/thor-caddy.service /etc/systemd/system/multi-user.target.wants/thor-caddy.service
for unit in thor-engine thor-llm; do
    src="$DATA/deploy/units/${unit}.service"
    [[ -f "$src" ]] || { log "missing unit template $src"; exit 1; }
    sed -e "s|/zeekr_data/thor-llm|$DATA|g" \
        -e "s|http://192.168.50.88/|http://192.168.50.88/|g" \
        -e "s|--trusted-host 192.168.50.88|--trusted-host 192.168.50.88|g" \
        "$src" > "/etc/systemd/system/${unit}.service"
    chmod 0644 "/etc/systemd/system/${unit}.service"
done
systemctl daemon-reload
chmod 0644 /etc/systemd/system/set-ip-mount.service 2>/dev/null || true

mkdir -p "$DATA/config"
chown nvidia:nvidia "$DATA" 2>/dev/null || true
chown -R nvidia:nvidia "$DATA/backend" "$DATA/frontend" "$DATA/py" "$DATA/dsh" "$DATA/config" 2>/dev/null || true
for f in state.sqlite secret.key bootstrap.txt; do
    [[ -e "$DATA/$f" ]] && chown nvidia:nvidia "$DATA/$f" && chmod 0600 "$DATA/$f"
done

# 5. Start in dependency order.
systemctl enable thor-engine.service thor-llm.service 2>/dev/null || true
systemctl restart thor-engine.service
for _ in $(seq 1 180); do
    if python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8091/health',timeout=2).status==200 else 1)" 2>/dev/null; then
        break
    fi
    sleep 2
done
systemctl restart thor-llm.service
log "done"
