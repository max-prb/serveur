#!/usr/bin/env bash
# Chaque dimanche à 6 h (homelab-verif-sauvegarde.timer) : rouvre la dernière sauvegarde comme pour une vraie
# restauration, sans rien toucher sur le serveur. Une sauvegarde qui ne se rouvre pas ne sert à rien.
# Vérifie : l'archive, les bases (Vaultwarden avec au moins un compte, Anna…), la copie chiffrée du PC.
# En cas de problème : alerte sur le téléphone (tableau de bord). À la main : sudo bash verif-sauvegarde.sh
set -uo pipefail
DEST=${VERIF_DEST:-/srv/sauvegardes} CLE=${VERIF_CLE:-/etc/homelab/cle-sauvegarde} ALERTE=${VERIF_ALERTE:-/etc/homelab/alerte-sauvegarde}
PC=${1:-}  # dossier perso, pour la copie chiffrée (~/sauvegarde-pc)
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
erreurs=()
DERNIERE=$(ls -1t "$DEST"/*.tar.gz 2>/dev/null | head -1)
if [ -z "$DERNIERE" ]; then
  erreurs+=("aucune sauvegarde dans $DEST")
elif ! tar -xzf "$DERNIERE" -C "$TMP" 2>/dev/null; then
  erreurs+=("$(basename "$DERNIERE") ne se rouvre pas (archive abîmée)")
else
  for db in "$TMP"/*/*.sqlite3 "$TMP"/*/*.db "$TMP"/*/*.sqlite; do
    [ -f "$db" ] || continue
    python3 -c 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); sys.exit(c.execute("PRAGMA integrity_check").fetchone()[0] != "ok")' "$db" 2>/dev/null \
      || erreurs+=("base abîmée : ${db#"$TMP"/}")
  done
  if [ -d /opt/homelab/apps/vaultwarden ] || [ -n "${VERIF_VAULTWARDEN:-}" ]; then
    python3 -c 'import sqlite3,sys; sys.exit(sqlite3.connect(sys.argv[1]).execute("SELECT count(*) FROM users").fetchone()[0] == 0)' \
      "$TMP/vaultwarden/db.sqlite3" 2>/dev/null || erreurs+=("les mots de passe Vaultwarden manquent dans la sauvegarde")
  fi
  GPG="$PC/sauvegarde-pc/serveur.tar.gz.gpg"
  if [ -n "$PC" ] && [ -s "$CLE" ] && [ -f "$GPG" ]; then
    gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$CLE" -d "$GPG" 2>/dev/null | cmp -s - "$DERNIERE" \
      || erreurs+=("la copie chiffrée du PC ne correspond pas à la dernière sauvegarde")
  fi
fi
if [ ${#erreurs[@]} -gt 0 ]; then
  msg=$(printf '%s ; ' "${erreurs[@]}")
  echo "Test de la sauvegarde raté : ${msg% ; }" | tee "$ALERTE"
  exit 1
fi
rm -f "$ALERTE"
echo "Sauvegarde $(basename "$DERNIERE") : se rouvre bien, bases intactes."
