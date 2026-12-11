#!/usr/bin/env bash
# Démarrage sans mot de passe : Wi-Fi et Tailscale dès l'allumage, session ouverte toute seule sur l'écran,
# et page Wi-Fi du tableau de bord.
# Usage : sudo bash dashboard/reseau.sh   (devant le serveur : le Wi-Fi peut couper quelques secondes)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash dashboard/reseau.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
SRC="$(cd "$(dirname "$0")" && pwd)"

if lsblk -rno TYPE | grep -qx crypt; then
  echo "ATTENTION : ton disque est chiffré. Sa phrase de passe est demandée au démarrage, AVANT le réseau :"
  echo "tant qu'elle n'est pas tapée sur le serveur, Tailscale ne peut pas démarrer. Ce script n'y change rien."
fi

echo "==> NetworkManager (gère le Wi-Fi dès l'allumage, pour tout le système)"
DEBIAN_FRONTEND=noninteractive apt-get -y install network-manager iputils-ping
systemctl enable --now NetworkManager
internet() { for _ in $(seq 30); do ping -c1 -W2 1.1.1.1 >/dev/null 2>&1 && return 0; sleep 2; done; return 1; }
if nmcli -t -f TYPE,STATE dev | grep -Eq '^(wifi|ethernet):unmanaged'; then
  # Le réseau est encore géré par netplan/networkd : on confie tout à NetworkManager, avec retour arrière si ça coupe
  printf 'network:\n  version: 2\n  renderer: NetworkManager\n' > /etc/netplan/99-homelab-networkmanager.yaml
  chmod 600 /etc/netplan/99-homelab-networkmanager.yaml
  netplan apply
  if ! internet; then
    echo "Plus d'internet avec NetworkManager : retour à l'ancien réglage."
    rm /etc/netplan/99-homelab-networkmanager.yaml
    netplan apply
    exit 1
  fi
  # networkd ne gère plus rien : son attente ferait patienter le démarrage 2 minutes pour rien
  systemctl disable systemd-networkd-wait-online.service 2>/dev/null || true
fi

echo "==> Wi-Fi enregistrés : valables pour tout le système, sans session ouverte"
for u in $(nmcli -g UUID,TYPE con show | awk -F: '$2=="802-11-wireless"{print $1}'); do
  nom=$(nmcli -g connection.id con show "$u")
  nmcli con mod "$u" connection.permissions "" connection.autoconnect yes
  flags=$(nmcli -g 802-11-wireless-security.psk-flags con show "$u" 2>/dev/null || true)
  if [ -n "$flags" ] && [ "${flags%% *}" != 0 ]; then
    # le mot de passe est dans le trousseau de ta session : il faut le ranger dans le système
    read -rsp "Mot de passe du Wi-Fi « $nom » (Entrée pour passer) : " PW; echo
    [ -n "$PW" ] && nmcli con mod "$u" 802-11-wireless-security.psk-flags 0 802-11-wireless-security.psk "$PW"
  fi
  echo "  $nom : OK"
done

echo "==> Le tableau de bord ($USER_NAME) peut changer de Wi-Fi sans sudo"
cat > /etc/polkit-1/rules.d/50-homelab-wifi.rules <<RULES
polkit.addRule(function(action, subject) {
  if (action.id.indexOf("org.freedesktop.NetworkManager.") == 0 && subject.user == "$USER_NAME")
    return polkit.Result.YES;
});
RULES

echo "==> Tailscale démarre avec le serveur"
systemctl enable --now tailscaled

if [ -d /etc/lightdm ]; then
  echo "==> Session ouverte toute seule sur l'écran du serveur"
  groupadd -f autologin
  usermod -aG autologin "$USER_NAME"
  mkdir -p /etc/lightdm/lightdm.conf.d
  printf '[Seat:*]\nautologin-user=%s\nautologin-user-timeout=0\n' "$USER_NAME" > /etc/lightdm/lightdm.conf.d/50-homelab-autologin.conf
fi

echo "==> Tableau de bord mis à jour"
cp "$SRC"/{server.py,index.html,login.html,launch.sh,terminal.sh} /opt/homelab/dashboard/
systemctl restart homelab-dashboard

echo
echo "Vérification :"
sudo -u "$USER_NAME" nmcli -t -f IN-USE,SSID,SIGNAL dev wifi list | head -5 || echo "  La liste des Wi-Fi ne marche pas encore : envoie-moi ce message."
echo "Internet : $(internet && echo OK || echo 'PAS DE CONNEXION')"
echo "Tailscale : $(tailscale status --self --peers=false 2>/dev/null | head -1 || echo 'pas connecté')"
echo
echo "Terminé. Redémarre (sudo reboot) puis vérifie depuis ton PC que le tableau de bord répond, sans rien toucher au serveur."
