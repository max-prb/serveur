#!/bin/sh
# Terminal web : ttyd n'ouvre aucun port, seulement une prise dans /run/homelab-ttyd (0700, créé par systemd),
# que seul ce compte (donc le tableau de bord, qui demande le mot de passe) peut ouvrir. Rien de secret dans la ligne de commande.
# -a : « ?arg=claude » ouvre Claude Code (voir launch.sh)
exec /usr/local/bin/ttyd -i /run/homelab-ttyd/ttyd.sock -b /term -a -W -t fontSize=15 bash /opt/homelab/dashboard/launch.sh
