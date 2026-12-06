#!/usr/bin/env bash
# Transforme Ubuntu Server en bureau simple : XFCE + Firefox + Terminal + Claude Code + pilotes NVIDIA.
# Usage : sudo bash install.sh
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash install.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte, pas en root direct}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"

echo "==> Mise à jour du système"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get -y upgrade

echo "==> Bureau XFCE (léger) + écran de connexion"
DEBIAN_FRONTEND=noninteractive apt-get -y install --no-install-recommends \
  xfce4 xfce4-terminal xfce4-whiskermenu-plugin thunar lightdm lightdm-gtk-greeter \
  xserver-xorg dbus-x11 fonts-dejavu curl git ubuntu-drivers-common
systemctl set-default graphical.target

echo "==> Pilotes NVIDIA (RTX 4070 + RTX 5050)"
ubuntu-drivers install || echo "!! Pilotes NVIDIA non installés, relance plus tard : sudo ubuntu-drivers install"

echo "==> Firefox"
snap install firefox

echo "==> Claude Code (pour $USER_NAME)"
sudo -u "$USER_NAME" -H bash -c 'curl -fsSL https://claude.ai/install.sh | bash'

echo "==> Raccourcis sur le bureau et dans le menu"
for dir in "$HOME_DIR/Desktop" "$HOME_DIR/.local/share/applications"; do
  sudo -u "$USER_NAME" mkdir -p "$dir"
  cat > "$dir/terminal.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Terminal
Exec=xfce4-terminal
Icon=utilities-terminal
EOF
  cat > "$dir/firefox.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Firefox
Exec=firefox
Icon=firefox
EOF
  cat > "$dir/claude-code.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Claude Code
Exec=xfce4-terminal --working-directory=$HOME_DIR --title="Claude Code" -x bash -lc "$HOME_DIR/.local/bin/claude; exec bash"
Icon=utilities-terminal
EOF
  chown "$USER_NAME:" "$dir"/*.desktop
  chmod +x "$dir"/*.desktop
done

echo
echo "Terminé. Redémarre avec : sudo reboot"
echo "Au démarrage tu verras un écran de connexion, puis le bureau avec Terminal, Firefox et Claude Code."
