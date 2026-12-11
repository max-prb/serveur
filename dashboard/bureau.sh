#!/usr/bin/env bash
# Bureau virtuel pour l'accès à distance : écran :1, indépendant de l'écran branché (marche même sans écran),
# servi dans le navigateur par noVNC (relayé par le tableau de bord sous /bureau/).
# Tout passe par des prises Unix dans /run/homelab-bureau (0700, créé par systemd) : aucun port, même local,
# donc aucun autre programme du serveur (Home Assistant, AdGuard…) ne peut prendre la main sur le bureau.
set -u
R="${RUNTIME_DIRECTORY:-/run/homelab-bureau}"
rm -f /tmp/.X1-lock /tmp/.X11-unix/X1   # restes d'un arrêt brutal
# Pas de mot de passe VNC : seul ce compte peut ouvrir la prise, et le tableau de bord exige le sien
# -nolisten local : pas de prise X « abstraite », que les conteneurs en réseau hôte pourraient joindre sans mot de passe
Xtigervnc :1 -geometry 1600x900 -depth 24 -localhost -nolisten tcp -nolisten local -rfbport -1 -rfbunixpath "$R/vnc.sock" -SecurityTypes None -AlwaysShared -AcceptSetDesktopSize &
websockify --web /usr/share/novnc --unix-listen="$R/novnc.sock" --unix-target="$R/vnc.sock" &
for _ in $(seq 20); do [ -e /tmp/.X11-unix/X1 ] && break; sleep 0.5; done
export DISPLAY=:1
exec dbus-run-session -- startxfce4
