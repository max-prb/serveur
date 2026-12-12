#!/usr/bin/env bash
# Bureau virtuel pour l'accès à distance : écran :1, indépendant de l'écran branché (marche même sans écran),
# servi dans le navigateur par noVNC (relayé par le tableau de bord sous /bureau/).
# VNC et noVNC n'ouvrent aucun port : seulement des prises dans /run/homelab-bureau (0700, créé par systemd),
# que seul ce compte (donc le tableau de bord, qui demande le mot de passe) peut ouvrir. Rien de secret dans la ligne de commande.
# -nolisten local : pas de prise X « abstraite », que les conteneurs en réseau hôte (Home Assistant, AdGuard) joindraient sans mot de passe
set -u
R="${RUNTIME_DIRECTORY:-/run/homelab-bureau}"
rm -f /tmp/.X1-lock /tmp/.X11-unix/X1   # restes d'un arrêt brutal
Xtigervnc :1 -geometry 1600x900 -depth 24 -nolisten tcp -nolisten local -rfbport -1 -rfbunixpath "$R/vnc.sock" -rfbunixmode 0600 \
  -SecurityTypes None -AlwaysShared -AcceptSetDesktopSize &
websockify --web /usr/share/novnc --unix-listen="$R/novnc.sock" --unix-target="$R/vnc.sock" &
for _ in $(seq 20); do [ -e /tmp/.X11-unix/X1 ] && break; sleep 0.5; done
export DISPLAY=:1
exec dbus-run-session -- startxfce4
