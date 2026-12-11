#!/bin/sh
# Terminal web : ttyd n'écoute qu'en local et exige un mot de passe que seul le tableau de bord connaît (relayé sous /term/).
# Sans lui, n'importe quel programme du serveur (Home Assistant, une page web ouverte sur le serveur…) aurait un terminal.
exec /usr/local/bin/ttyd -i lo -p 7681 -b /term -c "homelab:$(cat "$HOME/.config/homelab/relais")" -W -t fontSize=15 \
  bash /opt/homelab/dashboard/launch.sh
