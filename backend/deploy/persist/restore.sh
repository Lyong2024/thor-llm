#!/bin/bash
# Task10 restore: full recovery from /zeekr_data golden copies.
# Run after any cold boot: sudo bash /zeekr_data/llm/persist/restore.sh
PD=/zeekr_data/llm/persist
cp -f $PD/llama.service /etc/systemd/system/
cp -f $PD/set-ip-mount.service /etc/systemd/system/
cp -f $PD/set-ip /etc/init.d/
cp -f $PD/99-nv_enx_default.network /etc/systemd/network/99-nv_enx_default.network
chmod 644 /etc/systemd/network/99-nv_enx_default.network
cp -f $PD/lxc-webui.service /etc/systemd/system/

chown root:root /etc/systemd/system/llama.service
chown root:root /etc/systemd/system/set-ip-mount.service
chown root:root /etc/init.d/set-ip
chown root:root /etc/systemd/system/lxc-webui.service

chmod 755 /etc/systemd/system/llama.service
chmod 755 /etc/init.d/set-ip
chmod 755 /etc/systemd/system/set-ip-mount.service
chmod 755 /etc/systemd/system/lxc-webui.service
chown nvidia:nvidia /zeekr_data

systemctl daemon-reload
systemctl enable set-ip-mount 2>/dev/null
systemctl add-wants multi-user.target set-ip-mount.service 2>/dev/null
systemctl enable lxc-webui 2>/dev/null
systemctl add-wants multi-user.target lxc-webui.service 2>/dev/null

sleep 3
systemctl stop set-ip-mount 2>/dev/null
systemctl start set-ip-mount 2>/dev/null
systemctl stop lxc-webui 2>/dev/null
systemctl start lxc-webui 2>/dev/null

cp -f $PD/sysctl.conf /etc/sysctl.conf
cp -f $PD/resolv.conf /etc/
chown root:root /etc/resolv.conf
chmod 644 /etc/resolv.conf
systemctl daemon-reload
systemctl restart systemd-resolved

sed -i 's/^vm\.nr_hugepages\s*=.*/vm.nr_hugepages = 0/' /etc/sysctl.conf
sysctl -p

mv /etc/systemd/system/alpha-zdi-ota.service /etc/systemd/system/alpha-zdi-ota.service.backup
systemctl daemon-reload

# stabilizer: networkd may strip the foreign addr once while settling; re-apply in background
networkctl reload || true
echo RESTORE_DONE

# persistent developer tools installed under /zeekr_data/apps
cp -f /zeekr_data/llm/persist/zeekr-apps.sh /etc/profile.d/zeekr-apps.sh
chmod 644 /etc/profile.d/zeekr-apps.sh
cp -f /zeekr_data/llm/persist/zeekr-apps.sudoers /etc/sudoers.d/zeekr-apps
chmod 440 /etc/sudoers.d/zeekr-apps
if ! grep -q /zeekr_data/apps/bin /etc/environment; then
    sed -i 's|^PATH="|PATH="/zeekr_data/apps/bin:|' /etc/environment
fi

# thor-llm cold-boot chain
bash /zeekr_data/llm/persist/thor-restore.sh || true
