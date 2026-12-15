#!/usr/bin/env bash
# Améliorations du tableau de bord : services, processus, IA, commandes favorites, système (alimentation, mode éco,
# mises à jour, alertes), historique et consommation, appli pour téléphone, bureau à distance.
# Usage : sudo bash dashboard/ameliorations.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash dashboard/ameliorations.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
USER_ID="$(id -u "$USER_NAME")"
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST=/opt/homelab/dashboard

echo "==> Paquets (bureau à distance, mises à jour automatiques)"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get -y install tigervnc-standalone-server novnc python3-websockify dbus-x11 unattended-upgrades
DEBIAN_FRONTEND=noninteractive apt-get -y install openrgb i2c-tools || echo "  OpenRGB indisponible dans apt : les lumières RGB ne marcheront pas (envoie-moi ce message)"

echo "==> Fichiers du tableau de bord"
mkdir -p "$DEST"
cp "$SRC"/{server.py,index.html,login.html,launch.sh,terminal.sh,admin.sh,rgb.py,bureau.sh,sauvegarde.sh,verif-sauvegarde.sh,firefox-auto.sh,manifest.webmanifest,sw.js,icon-192.png,icon-512.png} "$DEST/"
# admin.sh tourne en root : seul root doit pouvoir le modifier
chown -R root:root "$DEST"; chmod 755 "$DEST" "$DEST"/*.sh

echo "==> Terminal et bureau à distance : seulement à travers le tableau de bord (prises privées, aucun port)"
rm -f "$HOME_DIR/.config/homelab/relais"  # ancien mot de passe interne, remplacé par les prises privées
cat > /etc/systemd/system/homelab-ttyd.service <<UNIT
[Unit]
Description=Terminal web (prise privée, relayé par le tableau de bord)

[Service]
User=$USER_NAME
WorkingDirectory=$HOME_DIR
Environment=HOME=$HOME_DIR TERM=xterm-256color
RuntimeDirectory=homelab-ttyd
RuntimeDirectoryMode=0700
ExecStart=$DEST/terminal.sh
Restart=always

[Install]
WantedBy=multi-user.target
UNIT

echo "==> Actions administrateur sans mot de passe (uniquement via admin.sh)"
echo "$USER_NAME ALL=(root) NOPASSWD: $DEST/admin.sh" > /etc/sudoers.d/homelab
chmod 440 /etc/sudoers.d/homelab
visudo -cf /etc/sudoers.d/homelab

echo "==> Consommation du processeur lisible par le tableau de bord (à chaque démarrage)"
echo 'z /sys/class/powercap/intel-rapl:0/energy_uj 0444 - - -' > /etc/tmpfiles.d/homelab-rapl.conf
systemd-tmpfiles --create /etc/tmpfiles.d/homelab-rapl.conf || echo "  (compteur RAPL absent : consommation du processeur non mesurée)"

echo "==> Mode éco conservé après un redémarrage"
mkdir -p /etc/homelab
[ -f /etc/homelab/eco ] || echo off > /etc/homelab/eco
chmod 644 /etc/homelab/eco
cat > /etc/systemd/system/homelab-eco.service <<UNIT
[Unit]
Description=Remet le mode éco du serveur après un redémarrage

[Service]
Type=oneshot
ExecStart=$DEST/admin.sh eco restaurer

[Install]
WantedBy=multi-user.target
UNIT

echo "==> Lumières RGB (OpenRGB) : accès aux puces de la carte mère et de la carte graphique, état remis au démarrage"
printf 'i2c-dev\ni2c-piix4\ni2c-i801\n' > /etc/modules-load.d/homelab-rgb.conf
for m in i2c-dev i2c-piix4 i2c-i801; do modprobe "$m" 2>/dev/null || true; done
cat > /etc/systemd/system/homelab-rgb.service <<UNIT
[Unit]
Description=Remet les lumières RGB choisies dans le tableau de bord
After=systemd-modules-load.service

[Service]
Type=oneshot
ExecStart=$DEST/admin.sh rgb restaurer

[Install]
WantedBy=multi-user.target
UNIT
command -v openrgb >/dev/null && "$DEST/admin.sh" rgb detecter || true

echo "==> Correctifs de sécurité installés tout seuls chaque nuit (sans redémarrage automatique)"
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades

echo "==> Bureau à distance"
loginctl enable-linger "$USER_NAME"   # garde /run/user/… même sans session ouverte (Firefox snap en a besoin)
cat > /etc/systemd/system/homelab-bureau.service <<UNIT
[Unit]
Description=Bureau à distance (écran virtuel + noVNC, local uniquement, relayé par le tableau de bord)
After=network.target

[Service]
User=$USER_NAME
WorkingDirectory=$HOME_DIR
Environment=HOME=$HOME_DIR XDG_RUNTIME_DIR=/run/user/$USER_ID
RuntimeDirectory=homelab-bureau
RuntimeDirectoryMode=0700
ExecStart=$DEST/bureau.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
echo "==> Sauvegarde chaque nuit (mots de passe, Anna, réglages) dans /srv/sauvegardes"
cat > /etc/systemd/system/homelab-sauvegarde.service <<UNIT
[Unit]
Description=Sauvegarde du serveur

[Service]
Type=oneshot
ExecStart=$DEST/sauvegarde.sh $HOME_DIR
UNIT
cat > /etc/systemd/system/homelab-sauvegarde.timer <<UNIT
[Unit]
Description=Sauvegarde du serveur chaque nuit

[Timer]
OnCalendar=*-*-* 04:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
cat > /etc/systemd/system/homelab-verif-sauvegarde.service <<UNIT
[Unit]
Description=Test de la dernière sauvegarde (rouverte comme pour une restauration)

[Service]
Type=oneshot
ExecStart=$DEST/verif-sauvegarde.sh $HOME_DIR
UNIT
cat > /etc/systemd/system/homelab-verif-sauvegarde.timer <<UNIT
[Unit]
Description=Test de la sauvegarde chaque dimanche

[Timer]
OnCalendar=Sun *-*-* 06:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
# Firefox au démarrage d'une session : tableau de bord sur l'écran, Firefox à part sur le bureau à distance
sudo -u "$USER_NAME" mkdir -p "$HOME_DIR/.config/autostart"
cat > "$HOME_DIR/.config/autostart/tableau-de-bord.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Tableau de bord
Exec=$DEST/firefox-auto.sh
DESK
chown "$USER_NAME:" "$HOME_DIR/.config/autostart/tableau-de-bord.desktop"

systemctl daemon-reload
systemctl enable --now homelab-eco homelab-bureau homelab-sauvegarde.timer homelab-verif-sauvegarde.timer
systemctl enable homelab-rgb
systemctl start homelab-sauvegarde || echo "  Première sauvegarde ratée : sudo journalctl -u homelab-sauvegarde"
echo "  Test de la sauvegarde : $("$DEST/verif-sauvegarde.sh" "$HOME_DIR" 2>&1 | tail -1)"
systemctl restart homelab-dashboard homelab-bureau homelab-ttyd
sleep 4

echo
echo "Vérification :"
echo "  Tableau de bord : $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/login) (200 = OK)"
echo "  Terminal web : $(curl -s --unix-socket /run/homelab-ttyd/ttyd.sock -o /dev/null -w '%{http_code}' http://x/term/) (200 = OK)"
echo "  Bureau à distance : $(curl -s --unix-socket /run/homelab-bureau/novnc.sock -o /dev/null -w '%{http_code}' http://x/vnc.html) (200 = OK)"
echo "  Actions administrateur : $(sudo -u "$USER_NAME" sudo -n "$DEST/admin.sh" maj-journal >/dev/null 2>&1 && echo OK || echo 'ÉCHEC : envoie-moi ce message')"
echo "  Lumières RGB : $(python3 -c "import json; g=json.load(open('/etc/homelab/rgb-appareils.json'))['groupes']; print(', '.join(f'{k} {len(v)}' for k,v in g.items()))" 2>/dev/null || echo 'rien trouvé')"
echo "  Consommation processeur : $([ -r /sys/class/powercap/intel-rapl:0/energy_uj ] && echo OK || echo 'non mesurée')"
SUJET=$(python3 -c "import json; print(json.load(open('$HOME_DIR/.config/homelab/reglages.json'))['ntfy'])" 2>/dev/null || echo "voir la page Système")
echo
echo "Terminé ! Recharge le tableau de bord."
echo "Alertes : installe l'appli ntfy sur ton téléphone et abonne-toi au sujet : $SUJET"
echo "Appli téléphone : ouvre le tableau de bord dans Chrome (Android) ou Safari (iPhone) > « Ajouter à l'écran d'accueil »."
