#!/usr/bin/env bash
# Bureau virtuel pour l'accès à distance : écran :1, indépendant de l'écran branché (marche même sans écran),
# servi dans le navigateur par noVNC sur 127.0.0.1:6080 (relayé par le tableau de bord sous /bureau/).
set -u
rm -f /tmp/.X1-lock /tmp/.X11-unix/X1   # restes d'un arrêt brutal
# VNC sans mot de passe mais sur un fichier socket lisible par ce compte seul (pas de port réseau) ;
# websockify exige le mot de passe que seul le tableau de bord connaît : aucun autre programme du serveur ne voit l'écran.
# -nolisten local : pas de prise X « abstraite », que les conteneurs en réseau hôte (Home Assistant, AdGuard) joindraient sans mot de passe
SOCK="$XDG_RUNTIME_DIR/homelab-vnc.sock"
Xtigervnc :1 -geometry 1600x900 -depth 24 -nolisten tcp -nolisten local -rfbport -1 -rfbunixpath "$SOCK" -rfbunixmode 0600 -SecurityTypes None -AlwaysShared -AcceptSetDesktopSize &
websockify --web /usr/share/novnc --unix-target="$SOCK" --auth-plugin BasicHTTPAuth \
  --auth-source "homelab:$(cat "$HOME/.config/homelab/relais")" 127.0.0.1:6080 &
for _ in $(seq 20); do [ -e /tmp/.X11-unix/X1 ] && break; sleep 0.5; done
export DISPLAY=:1
exec dbus-run-session -- startxfce4
