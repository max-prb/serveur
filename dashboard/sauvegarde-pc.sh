#!/usr/bin/env bash
# Copie chiffrée de la sauvegarde de chaque nuit vers ton PC, par Syncthing (à travers Tailscale) :
# si le SSD du serveur lâche, la sauvegarde existe encore ailleurs. Sans la phrase secrète, le fichier est illisible.
# Usage : sudo bash dashboard/sauvegarde-pc.sh                     (le PC du 2e cerveau reçoit aussi les sauvegardes)
#         sudo bash dashboard/sauvegarde-pc.sh IDENTIFIANT-DU-PC   (un autre PC, ou si le 2e cerveau n'est pas installé)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash dashboard/sauvegarde-pc.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
SRC="$(cd "$(dirname "$0")" && pwd)"
CLE=/etc/homelab/cle-sauvegarde
DOSSIER="$HOME_DIR/sauvegarde-pc"
PC="${1:-}"
en_user() { sudo -u "$USER_NAME" -H bash -c "$1"; }

echo "==> Paquets"
command -v gpg >/dev/null && command -v syncthing >/dev/null || { apt-get update; DEBIAN_FRONTEND=noninteractive apt-get -y install gnupg syncthing; }
install -o root -g root -m 755 "$SRC/sauvegarde.sh" /opt/homelab/dashboard/sauvegarde.sh

echo "==> Phrase secrète (root seul)"
mkdir -p /etc/homelab
NOUVELLE=""
if [ ! -s "$CLE" ]; then
  (umask 077; python3 -c "import secrets; print('-'.join(secrets.token_hex(3) for _ in range(6)))" > "$CLE")
  NOUVELLE=1
fi

echo "==> Dossier $DOSSIER, envoyé par Syncthing (le PC ne peut rien y changer)"
en_user "mkdir -p '$DOSSIER' && chmod 700 '$DOSSIER' && printf '.en-cours.gpg\n' > '$DOSSIER/.stignore'"
systemctl enable --now "syncthing@$USER_NAME" >/dev/null
for _ in $(seq 30); do en_user "syncthing cli show system" >/dev/null 2>&1 && break; sleep 1; done
MOI=$(en_user "syncthing cli show system" | python3 -c "import json,sys; print(json.load(sys.stdin)['myID'])")
en_user "syncthing cli config folders list" | grep -qx sauvegardes \
  || en_user "syncthing cli config folders add --id sauvegardes --label 'Sauvegardes du serveur' --path '$DOSSIER' --type sendonly"
if [ -n "$PC" ]; then
  en_user "syncthing cli config devices list" | grep -qx "$PC" || en_user "syncthing cli config devices add --device-id '$PC' --name PC"
  APPAREILS="$PC"
else  # les appareils qui reçoivent déjà le 2e cerveau
  APPAREILS=$(en_user "syncthing cli config folders cerveau devices list" 2>/dev/null | grep -vx "$MOI" || true)
fi
[ -n "$APPAREILS" ] || { echo "Aucun PC connu : relance avec l'identifiant Syncthing du PC (sudo bash dashboard/sauvegarde-pc.sh IDENTIFIANT)"; exit 1; }
for a in $APPAREILS; do
  en_user "syncthing cli config folders sauvegardes devices list" | grep -qx "$a" \
    || en_user "syncthing cli config folders sauvegardes devices add --device-id '$a'"
done

echo "==> Première copie (sauvegarde complète, puis chiffrement)"
systemctl start homelab-sauvegarde
ls -lh "$DOSSIER/serveur.tar.gz.gpg"

echo
echo "Terminé. Sur ton PC, dans Syncthing : accepte le dossier « Sauvegardes du serveur »,"
echo "puis dans ses options : Type « Réception seule », et Gestion des versions « Simple » (garde 14 versions)."
if [ -n "$NOUVELLE" ]; then
  echo
  echo "PHRASE SECRÈTE (indispensable pour restaurer, affichée une seule fois) :"
  echo "    $(cat "$CLE")"
  echo "Note-la sur papier ET dans l'appli Bitwarden de ton téléphone. Elle n'est pas dans le fichier envoyé au PC."
  echo "Pour la revoir plus tard sur le serveur : sudo cat $CLE"
fi
echo "Pour restaurer sur un PC (Gpg4win sous Windows) : gpg -d serveur.tar.gz.gpg > serveur.tar.gz"
