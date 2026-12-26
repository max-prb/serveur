#!/usr/bin/env bash
# Sauvegarde quotidienne de ce qui ne se retélécharge pas : mots de passe (Vaultwarden), mémoire et réglages d'Anna,
# réglages du serveur et des applis. Les films, la musique et les photos n'y sont pas (trop gros : ce sera le rôle du NAS).
# Lancé chaque nuit par homelab-sauvegarde.timer ; à la main : sudo bash /opt/homelab/dashboard/sauvegarde.sh
# Les 14 dernières sont gardées dans /srv/sauvegardes (sur le NAS une fois nas/install.sh lancé), et la dernière, chiffrée, sur le PC.
set -euo pipefail
HOME_DIR="${1:?usage : sauvegarde.sh DOSSIER_PERSO}"
DEST=/srv/sauvegardes
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
umask 077  # contient des secrets : lisible seulement par root

# Bases SQLite copiées proprement même si l'appli tourne (une simple copie pourrait être corrompue)
base() { [ -f "$1" ] && mkdir -p "$TMP/$(dirname "$2")" && python3 -c 'import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()' "$1" "$TMP/$2"; true; }
copie() { [ -e "$1" ] && mkdir -p "$TMP/$(dirname "$2")" && cp -a "$1" "$TMP/$2"; true; }

A=/opt/homelab/apps
base "$A/vaultwarden/data/db.sqlite3" vaultwarden/db.sqlite3
for f in rsa_key.pem rsa_key.pub.pem config.json attachments sends; do copie "$A/vaultwarden/data/$f" "vaultwarden/$f"; done
base "$A/navidrome/data/navidrome.db" navidrome/navidrome.db
copie "$A/adguard/conf" adguard/conf
base /srv/paperless/data/db.sqlite3 paperless/db.sqlite3  # les documents eux-mêmes : trop gros, sur le futur NAS
copie "$A/actual/data" actual
base "$A/speedtest/config/database.sqlite" speedtest/database.sqlite
for f in configuration.yaml automations.yaml scripts.yaml scenes.yaml secrets.yaml .storage; do copie "$A/home-assistant/config/$f" "home-assistant/$f"; done
# Mondes Minecraft : enregistrement forcé puis pause des écritures pendant la copie (remises même en cas d'erreur)
if docker ps -q -f name=^minecraft$ 2>/dev/null | grep -q .; then
  docker exec minecraft rcon-cli save-off >/dev/null || true; trap 'docker exec minecraft rcon-cli save-on >/dev/null 2>&1 || true; rm -rf "$TMP"' EXIT
  docker exec minecraft rcon-cli save-all flush >/dev/null || true  # une console pas prête ne doit pas empêcher la sauvegarde
fi
for f in world world_nether world_the_end whitelist.json ops.json server.properties; do copie "$A/minecraft/data/$f" "minecraft/$f"; done
docker exec minecraft rcon-cli save-on >/dev/null 2>&1 || true
for f in "$A"/*/.env; do copie "$f" "apps/$(basename "$(dirname "$f")").env"; done

base "$HOME_DIR/anna/historique.db" anna/historique.db
for f in config.json avatars voix/clones animations; do copie "$HOME_DIR/anna/$f" "anna/$f"; done
copie "$HOME_DIR/cerveau" cerveau  # 2e cerveau, avec son historique git
C="$HOME_DIR/.local/share/coach-valorant"  # réglages et rapports ; pas les vidéos ni les clips (trop gros)
# historique.json garde la courbe de RR, que HenrikDev ne renvoie que sur 20 parties
for f in reglages.json cle-henrikdev historique.json objectifs.json ressentis.json discussion.json "$C"/*/rapport.json; do f=${f#"$C/"}; copie "$C/$f" "coach-valorant/$f"; done

copie /etc/homelab serveur/etc-homelab
copie "$HOME_DIR/.config/homelab/reglages.json" serveur/reglages.json

mkdir -p "$DEST"; chmod 755 "$DEST"  # le tableau de bord voit la date de la dernière ; les fichiers restent à root seul
tar -czf "$DEST/.en-cours.tar.gz" -C "$TMP" .
mv "$DEST/.en-cours.tar.gz" "$DEST/$(date +%F).tar.gz"
ls -1t "$DEST"/*.tar.gz | tail -n +15 | xargs -r rm --

# Copie chiffrée pour le PC (Syncthing, voir sauvegarde-pc.sh) : protège d'une panne du SSD
CLE=/etc/homelab/cle-sauvegarde PC="$HOME_DIR/sauvegarde-pc"
if [ -s "$CLE" ] && [ -d "$PC" ]; then
  # écrite sous un nom ignoré par Syncthing puis renommée : le PC ne reçoit jamais un fichier à moitié écrit
  # et avec les droits du compte : root suivrait un lien posé dans ce dossier et donnerait au compte n'importe quel fichier du système
  U=$(stat -c %U "$PC")
  gpg --batch --pinentry-mode loopback --passphrase-file "$CLE" --symmetric --cipher-algo AES256 \
    -o - "$DEST/$(date +%F).tar.gz" | runuser -u "$U" -- sh -c 'rm -f "$1"; cat > "$1"' _ "$PC/.en-cours.gpg"
  runuser -u "$U" -- mv "$PC/.en-cours.gpg" "$PC/serveur.tar.gz.gpg"
  echo "Copie chiffrée pour le PC : $PC/serveur.tar.gz.gpg"
fi
echo "Sauvegarde : $DEST/$(date +%F).tar.gz ($(du -h "$DEST/$(date +%F).tar.gz" | cut -f1))"
