#!/usr/bin/env bash
# Chaque dimanche à 5 h 30 (maj-applis.timer) : nouvelles versions des applis Docker (correctifs de sécurité).
# Une appli en marche est redémarrée sur la nouvelle version ; une appli arrêtée est seulement téléchargée
# (elle reste arrêtée : Minecraft fermé reste fermé). En cas d'échec : alerte sur le téléphone (tableau de bord).
set -uo pipefail
A=/opt/homelab/apps
ALERTE=/etc/homelab/alerte-applis
echecs=""
for d in "$A"/*/; do
  [ -O "$d" ] || continue  # seulement les dossiers de root : ComfyUI est au compte, et ce script lance ce qu'il trouve en root
  n=$(basename "$d")
  ls "$d"*compose*.y*ml >/dev/null 2>&1 || continue
  cd "$d" || continue
  if docker compose ps -q --status running | grep -q .; then
    docker compose pull -q && docker compose up -d --remove-orphans || echecs+=" $n"
    sleep 30  # puis : l'appli tourne-t-elle encore sur la nouvelle version ?
    [ -n "$(docker compose ps -q --status restarting)" ] && echecs+=" $n"
  else
    docker compose pull -q || echecs+=" $n"
  fi
done
docker image prune -f >/dev/null  # les anciennes versions prennent de la place sur le SSD
if [ -n "$echecs" ]; then
  echo "Mise à jour ratée pour :$echecs (tableau de bord > Services > Journal)" | tee "$ALERTE"
  exit 1
fi
rm -f "$ALERTE"
echo "Applis à jour."
