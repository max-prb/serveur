#!/usr/bin/env bash
# Coach Valorant, appli à part d'Anna : analyse après chaque partie, rapport sur le téléphone, vidéo des morts.
# Accès https par Tailscale (port 8444) avec le mot de passe du tableau de bord.
# Usage : sudo bash coach/install.sh   (à relancer après chaque git pull pour mettre à jour)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash coach/install.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
ICI="$(cd "$(dirname "$0")" && pwd)"
CODE=/opt/homelab/coach
DONNEES="$HOME_DIR/.local/share/coach-valorant"
ANNA="$HOME_DIR/anna"
UV="$HOME_DIR/.local/bin/uv"
en_user() { sudo -u "$USER_NAME" -H bash -c "$1"; }

echo "==> Paquets"
command -v ffmpeg >/dev/null || { apt-get update; DEBIAN_FRONTEND=noninteractive apt-get -y install ffmpeg; }

echo "==> Code du coach"
mkdir -p "$CODE"
cp "$ICI"/{serveur.py,analyse.py,progres.py,index.html,requirements.txt} "$CODE/"
chown -R "$USER_NAME:" "$CODE"
en_user "command -v '$UV' >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh"
en_user "cd '$CODE' && '$UV' venv --python 3.12 --allow-existing venv && '$UV' pip install --python venv/bin/python -r requirements.txt"

echo "==> Reprise des parties et des réglages qu'Anna avait (une seule fois)"
en_user "mkdir -p '$DONNEES' && chmod 700 '$DONNEES'"
if [ -d "$ANNA/valorant" ] && [ ! -e "$DONNEES/reglages.json" ]; then
  en_user "cp -a '$ANNA/valorant/.' '$DONNEES/'"
fi
if [ -f "$ANNA/config.json" ] && [ ! -e "$DONNEES/reglages.json" ]; then
  en_user "python3 -c \"import json,sys; c=json.load(open(sys.argv[1])); json.dump({'riot_id': c.get('riot_id',''), 'region': c.get('valo_region','eu')}, open(sys.argv[2],'w'))\" '$ANNA/config.json' '$DONNEES/reglages.json'"
fi
if [ -x "$ANNA/venv/bin/python" ] && [ ! -e "$DONNEES/cle-henrikdev" ]; then
  en_user "umask 077; PYTHON_KEYRING_BACKEND=keyrings.alt.file.PlaintextKeyring '$ANNA/venv/bin/python' -c \"import keyring; print(keyring.get_password('Nova','henrikdev') or '', end='')\" > '$DONNEES/cle-henrikdev' 2>/dev/null || true"
  [ -s "$DONNEES/cle-henrikdev" ] || rm -f "$DONNEES/cle-henrikdev"
fi

# Le même modèle qu'Anna pour écrire les rapports
MODELE=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('modele',''))" "$ANNA/config.json" 2>/dev/null || true)
MODELE=${MODELE:-orcarouter/Qwen3.8-27B-Uncensored:iq4_xs}

echo "==> Accès https par Tailscale"
DNS=$(tailscale status --json | python3 -c "import json,sys; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))")
tailscale serve --bg --https=8444 http://127.0.0.1:8002

echo "==> Service coach-valorant (démarre tout seul)"
cat > /etc/systemd/system/coach-valorant.service <<UNIT
[Unit]
Description=Coach Valorant
After=network-online.target ollama.service homelab-dashboard.service

[Service]
User=$USER_NAME
WorkingDirectory=$CODE
Environment=COACH_DONNEES=$DONNEES
Environment=COACH_MODELE=$MODELE
Environment=COACH_TABLEAU=http://127.0.0.1:8080
Environment=COACH_CONNEXION=https://$DNS/login
Environment=COACH_ADRESSE=https://$DNS:8444
ExecStart=$CODE/venv/bin/python serveur.py
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable coach-valorant >/dev/null
systemctl restart coach-valorant
sleep 5
if ! systemctl is-active --quiet coach-valorant; then
  echo "Le coach ne démarre pas. Voici pourquoi :"
  journalctl -u coach-valorant -n 20 --no-pager
  exit 1
fi

echo
echo "Coach Valorant prêt : https://$DNS:8444"
echo "Il apparaît aussi dans le tableau de bord (relance dashboard/ameliorations.sh si ce n'est pas encore le cas)."
