#!/usr/bin/env bash
# Applications du serveur : AdGuard Home (pubs), ComfyUI (images IA), Jellyfin (films), Navidrome (musique),
# Immich (photos), Vaultwarden (mots de passe), Paperless (papiers), Home Assistant (domotique), Actual (budget),
# Speedtest Tracker (débit internet). Accès https depuis tes appareils Tailscale ; rien n'est ouvert sur le réseau de la maison.
# Usage : sudo bash apps/install.sh                   toutes
#         sudo bash apps/install.sh jellyfin immich   seulement celles-là (adguard comfyui jellyfin navidrome immich vaultwarden
#                                                      paperless home-assistant actual speedtest)
#         sudo bash apps/install.sh minecraft         Minecraft Java, ouvert sur Internet (jamais installé sans être nommé)
#         sudo bash apps/install.sh fermer-inscriptions   Vaultwarden : plus de nouveaux comptes (après avoir créé le tien)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash apps/install.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
SRC="$(cd "$(dirname "$0")" && pwd)"
A=/opt/homelab/apps
UV="$HOME_DIR/.local/bin/uv"
en_user() { sudo -u "$USER_NAME" -H bash -c "$1"; }

if [ "${1:-}" = fermer-inscriptions ]; then
  sed -i 's/^INSCRIPTIONS=.*/INSCRIPTIONS=false/' "$A/vaultwarden/.env"
  (cd "$A/vaultwarden" && docker compose up -d)
  echo "Vaultwarden : inscriptions fermées."; exit 0
fi

CHOIX=" ${*:-adguard comfyui jellyfin navidrome immich vaultwarden paperless home-assistant actual speedtest} "
veut() { [[ $CHOIX == *" $1 "* ]]; }
DNS=$(tailscale status --json | python3 -c "import json,sys; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))")
gpu() { nvidia-smi --query-gpu=name,uuid --format=csv,noheader | grep -i "$1" | head -1 | cut -d, -f2 | xargs || true; }
GPU_4070=$(gpu 4070); GPU_5050=$(gpu 5050)
servir() { tailscale serve --bg --https="$1" "http://127.0.0.1:$2" >/dev/null; }
copier() { mkdir -p "$A/$1"; cp "$SRC/$1/"* "$A/$1/"; }
UID_USER=$(id -u "$USER_NAME"); GID_USER=$(id -g "$USER_NAME")
mdp() { openssl rand -base64 18 | tr -d '/+=' | cut -c1-20; }
# .env créé une seule fois (mots de passe gardés d'une installation à l'autre), lisible par root seulement
env_une_fois() { local f="$A/$1/.env"; shift; [ -f "$f" ] || (umask 077; printf '%s\n' "$@" > "$f"); chmod 600 "$f"; }
NOUVEAUX_COMPTES=""
demarrer() { (cd "$A/$1" && docker compose pull -q && docker compose up -d); }

echo "==> Docker"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get -y install docker.io docker-compose-v2 curl git openssl gpg
systemctl enable --now docker

echo "==> Mises à jour des applis chaque dimanche à 5 h 30 (alerte sur le téléphone si une appli ne repart pas)"
install -D -o root -g root -m 755 "$SRC/maj-applis.sh" /opt/homelab/maj-applis.sh
cat > /etc/systemd/system/maj-applis.service <<UNIT
[Unit]
Description=Mise à jour des applis Docker
After=docker.service

[Service]
Type=oneshot
ExecStart=/opt/homelab/maj-applis.sh
UNIT
cat > /etc/systemd/system/maj-applis.timer <<UNIT
[Unit]
Description=Mise à jour des applis Docker chaque dimanche

[Timer]
OnCalendar=Sun *-*-* 05:30
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now maj-applis.timer

if veut jellyfin; then
  echo "==> Accès des conteneurs aux cartes graphiques (NVIDIA Container Toolkit)"
  if ! command -v nvidia-ctk >/dev/null; then
    curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | gpg --dearmor --yes -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
    curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list |
      sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
      > /etc/apt/sources.list.d/nvidia-container-toolkit.list
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get -y install nvidia-container-toolkit
  fi
  nvidia-ctk runtime configure --runtime=docker
  systemctl restart docker

  echo "==> Jellyfin (films et séries)"
  mkdir -p /srv/medias/{films,series,musique}
  chown -R "$USER_NAME:" /srv/medias
  copier jellyfin
  printf 'DNS=%s\nGPU=%s\n' "$DNS" "${GPU_4070:-all}" > "$A/jellyfin/.env"
  demarrer jellyfin
  servir 8920 8096
fi

if veut navidrome; then
  echo "==> Navidrome (musique)"
  mkdir -p /srv/medias/musique
  chown "$USER_NAME:" /srv/medias /srv/medias/musique
  copier navidrome
  demarrer navidrome
  servir 4534 4533
fi

if veut vaultwarden; then
  echo "==> Vaultwarden (mots de passe)"
  copier vaultwarden
  INSCR=$(grep -s '^INSCRIPTIONS=' "$A/vaultwarden/.env" | cut -d= -f2 || true)
  printf 'DNS=%s\nINSCRIPTIONS=%s\n' "$DNS" "${INSCR:-true}" > "$A/vaultwarden/.env"
  demarrer vaultwarden
  servir 8223 8222
fi

if veut adguard; then
  echo "==> AdGuard Home (bloqueur de pubs)"
  copier adguard
  demarrer adguard
  servir 3001 3000
fi

if veut immich; then
  echo "==> Immich (photos)"
  mkdir -p "$A/immich" /srv/immich/photos /srv/immich/postgres
  cd "$A/immich"
  curl -fsSL -o docker-compose.yml https://github.com/immich-app/immich/releases/latest/download/docker-compose.yml
  if [ ! -f .env ]; then
    curl -fsSL -o .env https://github.com/immich-app/immich/releases/latest/download/example.env
    sed -i "s|^UPLOAD_LOCATION=.*|UPLOAD_LOCATION=/srv/immich/photos|; s|^DB_DATA_LOCATION=.*|DB_DATA_LOCATION=/srv/immich/postgres|; s|^DB_PASSWORD=.*|DB_PASSWORD=$(openssl rand -hex 16)|" .env
    chmod 600 .env
  fi
  cp "$SRC/immich/docker-compose.override.yml" .
  cd - >/dev/null
  demarrer immich
  servir 2284 2283
fi

if veut paperless; then
  echo "==> Paperless (papiers : OCR, classement, recherche)"
  mkdir -p /srv/paperless/{data,documents,a-classer,export}
  chown -R "$USER_NAME:" /srv/paperless
  copier paperless
  if [ ! -f "$A/paperless/.env" ]; then
    M=$(mdp)
    env_une_fois paperless "DNS=$DNS" "SECRET=$(openssl rand -hex 32)" "ADMIN=$USER_NAME" "MOT_DE_PASSE=$M" "UID_USER=$UID_USER" "GID_USER=$GID_USER"
    NOUVEAUX_COMPTES+="  Paperless   : compte $USER_NAME / $M\n"
  fi
  demarrer paperless
  servir 8011 8010
fi

if veut home-assistant; then
  echo "==> Home Assistant (domotique)"
  copier home-assistant
  mkdir -p "$A/home-assistant/config"
  # accès par Tailscale (relais local) : sans ça, Home Assistant refuse les pages relayées
  [ -f "$A/home-assistant/config/configuration.yaml" ] || printf 'default_config:\n\nhttp:\n  use_x_forwarded_for: true\n  trusted_proxies:\n    - 127.0.0.1\n    - ::1\n' \
    > "$A/home-assistant/config/configuration.yaml"
  demarrer home-assistant
  servir 8124 8123
fi

if veut actual; then
  echo "==> Actual (budget)"
  copier actual
  demarrer actual
  servir 5007 5006
fi

if veut speedtest; then
  echo "==> Speedtest Tracker (débit internet, chaque heure)"
  copier speedtest
  if [ ! -f "$A/speedtest/.env" ]; then
    M=$(mdp)
    env_une_fois speedtest "DNS=$DNS" "APP_KEY=base64:$(openssl rand -base64 32)" "ADMIN=$USER_NAME" "EMAIL=$USER_NAME@serveur.local" \
      "MOT_DE_PASSE=$M" "UID_USER=$UID_USER" "GID_USER=$GID_USER"
    NOUVEAUX_COMPTES+="  Speedtest   : $USER_NAME@serveur.local / $M\n"
  fi
  demarrer speedtest
  servir 8766 8765
fi

if veut comfyui; then
  echo "==> ComfyUI (images IA, sur la RTX 5050 : la 4070 reste pour la voix d'Anna)"
  C="$A/comfyui"
  en_user "command -v '$UV' >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh"
  if [ -d "$C/.git" ]; then en_user "git -C '$C' pull -q"
  else mkdir -p "$C"; chown "$USER_NAME:" "$C"; en_user "git clone -q https://github.com/Comfy-Org/ComfyUI '$C'"; fi
  en_user "'$UV' venv --allow-existing --python 3.12 '$C/venv'"
  # PyTorch CUDA 12.8 : le premier à gérer les cartes RTX 50 (Blackwell)
  en_user "'$UV' pip install -q --python '$C/venv/bin/python' torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128"
  en_user "'$UV' pip install -q --python '$C/venv/bin/python' -r '$C/requirements.txt'"
  M="$C/models/checkpoints/sd_xl_base_1.0.safetensors"
  if [ ! -f "$M" ]; then
    echo "  Téléchargement du modèle d'images SDXL (7 Go)…"
    en_user "curl -fL --progress-bar -o '$M.part' https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors && mv '$M.part' '$M'"
  fi
  cat > /etc/systemd/system/homelab-comfyui.service <<UNIT
[Unit]
Description=ComfyUI (images IA, local uniquement, https par Tailscale)
After=network.target

[Service]
User=$USER_NAME
WorkingDirectory=$C
Environment=CUDA_DEVICE_ORDER=PCI_BUS_ID
Environment=CUDA_VISIBLE_DEVICES=${GPU_5050:-$GPU_4070}
# rend la mémoire de la carte après chaque image, pour qu'Anna puisse recharger son modèle
ExecStart=$C/venv/bin/python main.py --listen 127.0.0.1 --port 8188 --disable-smart-memory
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload   # pas démarré tout seul : bouton « Démarrer » dans Applications
  servir 8189 8188
fi

if veut minecraft; then
  echo "==> Minecraft Java (Paper), ouvert sur Internet avec liste blanche"
  copier minecraft
  if [ ! -f "$A/minecraft/.env" ]; then
    read -rp "  Ton pseudo Minecraft (tu seras admin du serveur) : " PSEUDO
    [[ $PSEUDO =~ ^[A-Za-z0-9_]{3,16}$ ]] || { echo "  Pseudo invalide (3 à 16 lettres, chiffres ou _)"; exit 1; }
    env_une_fois minecraft "PSEUDO=$PSEUDO" "UID_USER=$UID_USER" "GID_USER=$GID_USER"
  fi
  mkdir -p "$A/minecraft/data"; chown "$USER_NAME:" "$A/minecraft/data"
  command -v socat >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get -y install socat
  demarrer minecraft
  # Le port 25565 est tenu par systemd : chaque connexion réveille Minecraft s'il dort, puis est relayée au conteneur
  cat > /etc/systemd/system/minecraft.socket <<UNIT
[Unit]
Description=Minecraft : port 25565, réveille le serveur à la connexion

[Socket]
ListenStream=25565
Accept=yes
MaxConnections=40
MaxConnectionsPerSource=6

[Install]
WantedBy=sockets.target
UNIT
  cat > /etc/systemd/system/minecraft@.service <<UNIT
[Unit]
Description=Minecraft : une connexion relayée au conteneur
After=docker.service
# une connexion ratée (Minecraft démarre encore, robot qui scanne) est oubliée, au lieu de s'accumuler dans systemd
CollectMode=inactive-or-failed

[Service]
StandardInput=socket
StandardOutput=socket
StandardError=journal
ExecStartPre=+$A/minecraft/reveil.sh
ExecStart=/usr/bin/socat STDIO TCP:127.0.0.1:25566
# le relais est ouvert sur Internet : compte jetable, sans droits
DynamicUser=yes
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
RuntimeMaxSec=12h
UNIT
  systemctl daemon-reload
  systemctl enable --now minecraft.socket
  ufw allow 25565/tcp comment Minecraft >/dev/null  # le pare-feu ouvre le port ; la box décide pour Internet
fi

sleep 5
echo
echo "Terminé ! Tout se gère depuis le tableau de bord > Applications. Adresses (appareils avec Tailscale) :"
veut jellyfin    && echo "  Jellyfin    : https://$DNS:8920  (films dans /srv/medias)"
veut navidrome   && echo "  Navidrome   : https://$DNS:4534  (musique dans /srv/medias/musique)"
veut immich      && echo "  Immich      : https://$DNS:2284"
veut vaultwarden && echo "  Vaultwarden : https://$DNS:8223"
veut adguard     && echo "  AdGuard     : https://$DNS:3001"
veut comfyui     && echo "  ComfyUI     : https://$DNS:8189  (le démarrer d'abord dans Applications)"
veut paperless   && echo "  Paperless   : https://$DNS:8011  (dépose tes scans dans /srv/paperless/a-classer)"
veut home-assistant && echo "  Home Assistant : https://$DNS:8124  (crée ton compte à la 1re visite)"
veut actual      && echo "  Actual      : https://$DNS:5007  (choisis un mot de passe à la 1re visite)"
veut speedtest   && echo "  Speedtest   : https://$DNS:8766"
veut minecraft   && echo "  Minecraft   : $DNS (Tailscale), ou ton adresse publique une fois le port 25565 redirigé sur la box (voir GUIDE.md)"
if [ -n "$NOUVEAUX_COMPTES" ]; then
  echo; echo "Comptes créés (note-les dans Vaultwarden ; retrouvables avec sudo cat $A/<appli>/.env) :"
  printf "$NOUVEAUX_COMPTES"
fi
echo
docker ps --format '  {{.Names}} : {{.Status}}'
