#!/usr/bin/env python3
"""Lumières RGB du serveur (carte mère, ventilateurs, carte graphique) avec OpenRGB.
Lancé en root par admin.sh : rgb.py detecter | appliquer <groupe> <on|off> <RRGGBB> | restaurer.
L'état choisi est gardé dans /etc/homelab/rgb.json et remis à chaque démarrage (service homelab-rgb)."""
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

DOSSIER = Path("/etc/homelab")
ETAT, APPAREILS = DOSSIER / "rgb.json", DOSSIER / "rgb-appareils.json"
GROUPES = ("carte-mere", "ventilateurs", "carte-graphique")
# Les ventilateurs branchés sur la carte mère sont des « zones » de la carte mère (prises ARGB) ; ceux d'un boîtier de
# contrôle (Corsair, NZXT, Lian Li…) sont des appareils à part, de type Cooler ou LED Strip.
ZONE_VENTILATEUR = re.compile(r"addressable|argb|d_led|jrainbow|jrgb|header|fan|rgb ?\d|led ?strip", re.I)
TYPES = {"GPU": "carte-graphique", "Cooler": "ventilateurs", "LED Strip": "ventilateurs", "Case": "ventilateurs", "Motherboard": "carte-mere"}


def lire_liste(texte):
    """La sortie de « openrgb --list-devices » en appareils : index, nom, type, modes, zones."""
    appareils = []
    for ligne in texte.splitlines():
        if m := re.match(r"^(\d+): (.+)$", ligne):
            appareils.append({"index": int(m[1]), "nom": m[2].strip(), "type": "", "modes": [], "zones": []})
        elif appareils and (m := re.match(r"^\s+(Type|Modes|Zones):\s*(.*)$", ligne)):
            a = appareils[-1]
            if m[1] == "Type":
                a["type"] = m[2].strip()
            else:
                a[m[1].lower()] = [x.strip("[]") for x in shlex.split(m[2])]  # [Direct] = mode actuel
    return appareils


def groupe_zone(appareil, zone):
    g = TYPES.get(appareil["type"])
    return "ventilateurs" if g == "carte-mere" and ZONE_VENTILATEUR.search(zone) else g


def resume(appareils):
    """Pour la page : quels appareils et prises sont dans chaque groupe."""
    out = {g: [] for g in GROUPES}
    for a in appareils:
        for z in a["zones"] or [""]:
            g = groupe_zone(a, z)
            if g:
                nom = a["nom"] + (f" ({z})" if z and len({groupe_zone(a, x) for x in a["zones"]}) > 1 else "")
                if nom not in out[g]:
                    out[g].append(nom)
    return out


def commande(appareils, etat):
    """Les options d'openrgb pour tout mettre dans l'état voulu, en un seul lancement. Éteint = noir."""
    args = []
    for a in appareils:
        mode = next((m for m in ("Static", "Direct") if m in a["modes"]), None)
        zones = a["zones"] or [""]
        groupes = [groupe_zone(a, z) for z in zones]
        if not mode or not any(groupes):
            continue  # pas pilotable en couleur fixe, ou pas un des 3 groupes (mémoire, clavier…)
        couleur = lambda g: etat[g]["couleur"] if etat[g]["allume"] else "000000"
        if len(set(groupes)) == 1:
            args += ["-d", str(a["index"]), "-m", mode, "-c", couleur(groupes[0])]
        else:  # carte mère + ventilateurs sur la même puce : prise par prise
            for i, g in enumerate(groupes):
                if g:
                    args += ["-d", str(a["index"]), "-z", str(i), "-m", mode, "-c", couleur(g)]
    return args


def lire_etat():
    defaut = {g: {"allume": True, "couleur": "FFFFFF"} for g in GROUPES}
    return defaut | (json.loads(ETAT.read_text()) if ETAT.exists() else {})


def openrgb(*args):
    return subprocess.run(["openrgb", *args], capture_output=True, text=True, timeout=120)


def detecter():
    r = openrgb("--noautoconnect", "--list-devices")
    appareils = lire_liste(r.stdout)
    DOSSIER.mkdir(parents=True, exist_ok=True)
    APPAREILS.write_text(json.dumps({"appareils": appareils, "groupes": resume(appareils)}, ensure_ascii=False))
    APPAREILS.chmod(0o644)
    return appareils


def appliquer(etat):
    appareils = detecter()  # la liste peut changer (index) : toujours relue avant d'agir
    args = commande(appareils, etat)
    if not args:
        sys.exit("Aucune lumière RGB pilotable trouvée par OpenRGB.")
    r = openrgb("--noautoconnect", *args)
    if r.returncode:
        sys.exit((r.stderr or r.stdout)[-1500:])


def principal(argv):
    if not argv:
        sys.exit("usage : rgb.py detecter | appliquer <groupe> <on|off> <RRGGBB> | restaurer")
    if argv[0] == "detecter":
        detecter()
    elif argv[0] == "restaurer":  # rien de choisi dans le tableau de bord : on ne touche pas aux lumières
        appliquer(lire_etat()) if ETAT.exists() else detecter()
    elif argv[0] == "appliquer" and len(argv) == 4 and argv[1] in GROUPES + ("tout",) and argv[2] in ("on", "off") \
            and re.fullmatch(r"[0-9A-Fa-f]{6}", argv[3]):
        etat = lire_etat()
        for g in GROUPES if argv[1] == "tout" else (argv[1],):
            etat[g] = {"allume": argv[2] == "on", "couleur": argv[3].upper() if argv[1] != "tout" else etat[g]["couleur"]}
        appliquer(etat)
        DOSSIER.mkdir(parents=True, exist_ok=True)
        ETAT.write_text(json.dumps(etat))
        ETAT.chmod(0o644)
    else:
        sys.exit(f"refusé : {' '.join(argv)}")


if __name__ == "__main__":
    principal(sys.argv[1:])
