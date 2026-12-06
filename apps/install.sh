#!/usr/bin/env bash
# Applications du serveur : AdGuard Home (pubs), ComfyUI (images IA), Jellyfin (films), Navidrome (musique),
# Immich (photos), Vaultwarden (mots de passe). Accès https depuis tes appareils Tailscale ; rien n'est ouvert sur le réseau de la maison.
# Usage : sudo bash apps/install.sh                   toutes
#         sudo bash apps/install.sh jellyfin immich   seulement celles-là (adguard comfyui jellyfin navidrome immich vaultwarden)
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

CHOIX=" ${*:-adguard comfyui jellyfin navidrome immich vaultwarden} "
veut() { [[ $CHOIX == *" $1 "* ]]; }
DNS=$(tailscale status --json | python3 -c "import json,sys; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))")
gpu() { nvidia-smi --query-gpu=name,uuid --format=csv,noheader | grep -i "$1" | head -1 | cut -d, -f2 | xargs || true; }
GPU_4070=$(gpu 4070); GPU_5050=$(gpu 5050)
servir() { tailscale serve --bg --https="$1" "http://127.0.0.1:$2" >/dev/null; }
copier() { mkdir -p "$A/$1"; cp "$SRC/$1/"* "$A/$1/"; }
demarrer() { (cd "$A/$1" && docker compose pull -q && docker compose up -d); }

echo "==> Docker"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get -y install docker.io docker-compose-v2 curl git openssl gpg
systemctl enable --now docker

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

sleep 5
echo
echo "Terminé ! Tout se gère depuis le tableau de bord > Applications. Adresses (appareils avec Tailscale) :"
veut jellyfin    && echo "  Jellyfin    : https://$DNS:8920  (films dans /srv/medias)"
veut navidrome   && echo "  Navidrome   : https://$DNS:4534  (musique dans /srv/medias/musique)"
veut immich      && echo "  Immich      : https://$DNS:2284"
veut vaultwarden && echo "  Vaultwarden : https://$DNS:8223"
veut adguard     && echo "  AdGuard     : https://$DNS:3001"
veut comfyui     && echo "  ComfyUI     : https://$DNS:8189  (le démarrer d'abord dans Applications)"
echo
docker ps --format '  {{.Names}} : {{.Status}}'
