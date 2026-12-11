#!/usr/bin/env bash
# Étape 1 : tableau de bord du serveur (composants, terminal, Claude Code) + Tailscale.
# Usage : sudo bash dashboard/install.sh
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash dashboard/install.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST=/opt/homelab/dashboard

echo "==> Logiciels"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get -y install python3 ufw curl
bash "$SRC/ttyd.sh"

echo "==> Mot de passe du tableau de bord"
while true; do
  read -rsp "Choisis un mot de passe : " PW; echo
  read -rsp "Répète-le : " PW2; echo
  [ -n "$PW" ] && [ "$PW" = "$PW2" ] && break
  echo "Les deux mots de passe sont différents (ou vides), recommence."
done
mkdir -p /etc/homelab
ESC=${PW//\\/\\\\}; ESC=${ESC//\"/\\\"}
printf 'HL_PASS="%s"\n' "$ESC" > /etc/homelab/env
chmod 600 /etc/homelab/env
# Mot de passe entre le tableau de bord et le terminal / bureau à distance (lisible par ton compte seul)
R="$HOME_DIR/.config/homelab/relais"
[ -s "$R" ] || { sudo -u "$USER_NAME" mkdir -p "$(dirname "$R")"; (umask 077; openssl rand -hex 24 > "$R"); chown "$USER_NAME:" "$R"; }

echo "==> Fichiers"
mkdir -p "$DEST"
cp "$SRC"/{server.py,index.html,login.html,launch.sh,terminal.sh} "$DEST/"
chmod +x "$DEST/launch.sh" "$DEST/terminal.sh"

echo "==> Services (démarrent tout seuls au démarrage)"
cat > /etc/systemd/system/homelab-dashboard.service <<UNIT
[Unit]
Description=Tableau de bord du serveur
After=network-online.target

[Service]
User=$USER_NAME
EnvironmentFile=/etc/homelab/env
ExecStart=/usr/bin/python3 $DEST/server.py
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/homelab-ttyd.service <<UNIT
[Unit]
Description=Terminal web (local uniquement, relayé par le tableau de bord)

[Service]
User=$USER_NAME
WorkingDirectory=$HOME_DIR
Environment=HOME=$HOME_DIR TERM=xterm-256color
ExecStart=$DEST/terminal.sh
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now homelab-ttyd homelab-dashboard
systemctl restart homelab-ttyd homelab-dashboard

echo "==> Firefox ouvre le tableau de bord à la connexion (écran du serveur)"
sudo -u "$USER_NAME" mkdir -p "$HOME_DIR/.config/autostart"
cat > "$HOME_DIR/.config/autostart/tableau-de-bord.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Tableau de bord
Exec=firefox http://localhost:8080
DESK
chown "$USER_NAME:" "$HOME_DIR/.config/autostart/tableau-de-bord.desktop"

echo "==> Pare-feu : tableau de bord accessible seulement via Tailscale (et sur l'écran du serveur)"
ufw allow OpenSSH
ufw allow in on tailscale0
ufw default deny incoming
ufw --force enable

echo "==> Tailscale"
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
echo
echo "Scanne le QR code avec ton téléphone (ou ouvre le lien) pour connecter le serveur à ton compte Tailscale :"
tailscale up --qr

echo
echo "Terminé !"
echo "  Sur l'écran du serveur : http://localhost:8080"
echo "  Depuis ton PC ou ton téléphone (avec Tailscale) : http://$(hostname):8080"
