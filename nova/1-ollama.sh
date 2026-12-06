#!/usr/bin/env bash
# Étape 2a : agrandit la partition au SSD entier, installe Ollama et télécharge le modèle de Nova.
# Usage : sudo bash nova/1-ollama.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash nova/1-ollama.sh"; exit 1; }
MODEL=orcarouter/Qwen3.8-27B-Uncensored:iq4_xs

echo "==> Partition : utiliser tout le SSD (Ubuntu n'en prend que 100 Go par défaut)"
ROOT_DEV=$(findmnt -no SOURCE /)
if lvs "$ROOT_DEV" >/dev/null 2>&1 && [ "$(vgs --noheadings -o vg_free --units g "$(lvs --noheadings -o vg_name "$ROOT_DEV" | xargs)" | tr -dc '0-9.' | cut -d. -f1)" -gt 1 ]; then
  lvextend -r -l +100%FREE "$ROOT_DEV"
else
  echo "Rien à agrandir."
fi
df -h /

echo "==> Ollama"
curl -fsSL https://ollama.com/install.sh | sh
# Écoute sur le réseau (le pare-feu ne laisse passer que Tailscale) pour que le portable puisse l'utiliser plus tard.
mkdir -p /etc/systemd/system/ollama.service.d
cat > /etc/systemd/system/ollama.service.d/reseau.conf <<UNIT
[Service]
Environment=OLLAMA_HOST=0.0.0.0:11434
Environment=OLLAMA_CONTEXT_LENGTH=8192
Environment=OLLAMA_KEEP_ALIVE=10m
UNIT
systemctl daemon-reload
systemctl restart ollama
sleep 3

echo "==> Téléchargement du modèle (16 Go, ça peut être long)"
ollama pull "$MODEL"

echo "==> Test"
ollama run "$MODEL" "Bonjour, présente-toi en une phrase." --think=false || ollama run "$MODEL" "Bonjour, présente-toi en une phrase."
ollama ps
echo
echo "Terminé. La colonne PROCESSOR doit afficher « 100% GPU »."
