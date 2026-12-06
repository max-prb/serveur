#!/usr/bin/env bash
# Bureau virtuel pour l'accès à distance : écran :1, indépendant de l'écran branché (marche même sans écran),
# servi dans le navigateur par noVNC sur 127.0.0.1:6080 (relayé par le tableau de bord sous /bureau/).
set -u
rm -f /tmp/.X1-lock /tmp/.X11-unix/X1   # restes d'un arrêt brutal
# Pas de mot de passe VNC : n'écoute qu'en local, et le tableau de bord exige le sien
Xtigervnc :1 -geometry 1600x900 -depth 24 -localhost -nolisten tcp -rfbport 5901 -SecurityTypes None -AlwaysShared -AcceptSetDesktopSize &
websockify --web /usr/share/novnc 127.0.0.1:6080 127.0.0.1:5901 &
for _ in $(seq 20); do [ -e /tmp/.X11-unix/X1 ] && break; sleep 0.5; done
export DISPLAY=:1
exec dbus-run-session -- startxfce4
