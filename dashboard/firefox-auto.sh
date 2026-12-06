#!/bin/sh
# Lancé à l'ouverture d'une session XFCE. Écran du serveur (:0) : le tableau de bord.
# Bureau à distance : un Firefox à part (profil « bureau »), sinon il entrerait en conflit avec celui de l'écran.
case "$DISPLAY" in
  :0|:0.*) exec firefox http://localhost:8080 ;;
esac
grep -qs '^Name=bureau$' "$HOME/snap/firefox/common/.mozilla/firefox/profiles.ini" || firefox --headless -CreateProfile bureau
exec firefox --new-instance -P bureau https://www.google.com
