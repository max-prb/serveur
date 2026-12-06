#!/usr/bin/env bash
# À lancer après avoir copié la mémoire d'Anna depuis le PC Windows (voir README).
# Usage : sudo bash nova/3-migrer.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash nova/3-migrer.sh"; exit 1; }
USER_NAME="${SUDO_USER:?}"
ANNA="$(getent passwd "$USER_NAME" | cut -d: -f6)/anna"
ICI="$(cd "$(dirname "$0")" && pwd)"
chown -R "$USER_NAME:" "$ANNA"
sudo -u "$USER_NAME" python3 "$ICI/regler-modele.py" "$ANNA/config.json" orcarouter/Qwen3.8-27B-Uncensored:iq4_xs
systemctl restart anna
ls -la "$ANNA"/historique.db "$ANNA"/config.json
echo "Mémoire d'Anna importée."
