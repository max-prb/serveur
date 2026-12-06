"""Choisit le modèle de Nova dans les réglages d'Anna s'il manque ou n'est pas installé (ex. réglages venus du PC Windows).
Usage : python3 regler-modele.py ~/anna/config.json orcarouter/Qwen3.8-27B-Uncensored:iq4_xs"""
import json
import subprocess
import sys
from pathlib import Path

fichier, modele = Path(sys.argv[1]), sys.argv[2]
c = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {"moteur_voix": "chatterbox"}
installes = {l.split()[0] for l in subprocess.run(["ollama", "list"], capture_output=True, text=True).stdout.splitlines()[1:] if l.strip()}
if c.get("modele") not in installes:
    c["modele"] = modele
for cle in ("modele_texte", "modele_voix"):  # choix automatiques par mode : vidés s'ils visent un modèle absent
    if c.get(cle) and c[cle] not in installes:
        c[cle] = ""
fichier.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
print("Modèle d'Anna :", c["modele"])
