#!/usr/bin/env bash
# Répare Terminal et Claude Code (page vide + 404) et met à jour le tableau de bord.
# Usage : sudo bash dashboard/reparer-terminal.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash dashboard/reparer-terminal.sh"; exit 1; }
SRC="$(cd "$(dirname "$0")" && pwd)"
echo "Avant : $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:7681/term/) (200 = le terminal répond)"
echo "Programme sur le port 7681 : $(ss -ltnpH 'sport = :7681' | grep -o 'users:.*' || echo aucun)"
# Le paquet ttyd d'Ubuntu lance son propre service sur le port 7681, sans /term : c'est lui qui répond 404
systemctl disable --now ttyd 2>/dev/null || true
DEBIAN_FRONTEND=noninteractive apt-get -y remove ttyd || true
bash "$SRC/ttyd.sh"
sed -i 's|ExecStart=/usr/bin/ttyd |ExecStart=/usr/local/bin/ttyd |' /etc/systemd/system/homelab-ttyd.service
cp "$SRC"/{server.py,index.html,login.html,launch.sh,terminal.sh} /opt/homelab/dashboard/
systemctl daemon-reload
systemctl restart homelab-ttyd homelab-dashboard
sleep 2
systemctl --no-pager --lines=3 status homelab-ttyd | tail -4
echo "Après : $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:7681/term/) (200 = réparé)"
