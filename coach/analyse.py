"""Coach Valorant : analyse d'une partie terminée à partir des données de Riot (via HenrikDev, format v3).
Calculs seulement (pas de réseau ni d'IA ici) : statistiques, lieux des morts, économie, carte des morts,
et calage de la vidéo de la partie (OBS, ShadowPlay) sur les morts."""
import io
import re
import subprocess
import time
from pathlib import Path

ACHATS = ((3900, "achat complet"), (2000, "achat partiel"), (0, "éco"))  # valeur de l'équipement en début de round
ECHANGE_MS = 5000      # ta mort est « échangée » si un coéquipier tue ton tueur dans les 5 s
ISOLE = 2500           # unités de jeu (~25 m) : plus loin que ça, aucun coéquipier ne pouvait t'aider


def mi_temps(mode):
    """Rounds par mi-temps : on change de côté (et on repart au pistolet) après 12 rounds, après 4 en Swiftplay."""
    return 4 if (mode or "").lower() == "swiftplay" else 12


def type_achat(valeur, n_round, mi=12):
    if n_round in (0, mi):
        return "pistolet"
    return next(nom for seuil, nom in ACHATS if valeur >= seuil)


def cote(equipe, n_round, mi=12):
    """Rouge attaque en 1re mi-temps ; on change à la 13e manche (5e en Swiftplay), puis à chaque manche en prolongation."""
    attaque = equipe.lower() == "red"
    if n_round >= 24:
        attaque ^= (n_round - 24) % 2 == 0
    elif n_round >= mi:
        attaque = not attaque
    return "attaque" if attaque else "défense"


def lieu(loc, callouts):
    """Nom de l'endroit le plus proche (ex. « A Main ») d'après les repères de la carte."""
    if not loc or not callouts:
        return "?"
    c = min(callouts, key=lambda c: (c["location"]["x"] - loc["x"]) ** 2 + (c["location"]["y"] - loc["y"]) ** 2)
    sup = c.get("superRegionName") or ""
    reg = c.get("regionName") or ""
    if sup and not reg.lower().startswith(sup.lower()):
        return f"{sup} {reg}".strip()
    return reg or sup or "?"


def distance(a, b):
    return ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5


def analyser(match, puuid, callouts=()):
    """Tout ce qu'un coach regarde, calculé pour le joueur `puuid`."""
    meta = match["metadata"]
    joueurs = match["players"]["all_players"]
    moi = next(p for p in joueurs if p["puuid"] == puuid)
    equipe = moi["team"]
    nb_rounds, mi = len(match["rounds"]), mi_temps(meta["mode"])
    teams = match["teams"]
    nous, eux = teams[equipe.lower()], teams["blue" if equipe.lower() == "red" else "red"]
    taille = {}
    for p in joueurs:
        taille[p["team"]] = taille.get(p["team"], 0) + 1
    agents = {p["puuid"]: p["character"] for p in joueurs}
    rounds, morts, kills, highlights = [], [], [], []
    for n, r in enumerate(match["rounds"]):
        stats = r["player_stats"]
        evenements = sorted((k for s in stats for k in s["kill_events"]), key=lambda k: k["kill_time_in_round"])
        mes_stats = next((s for s in stats if s["player_puuid"] == puuid), None)
        armes = {s["player_puuid"]: ((s.get("economy") or {}).get("weapon") or {}).get("name") or "?" for s in stats}  # arme achetée ce round
        eco_moi = (mes_stats or {}).get("economy") or {}
        eco_equipe = [s["economy"]["loadout_value"] for s in stats  # tes coéquipiers seulement, pour comparer ton achat au leur
                      if s["player_team"] == equipe and s["player_puuid"] != puuid and s.get("economy")]
        moyenne_equipe = sum(eco_equipe) / len(eco_equipe) if eco_equipe else 0
        info = {"n": n + 1, "cote": cote(equipe, n, mi), "gagne": r["winning_team"] == equipe, "fin": r.get("end_type"),
                "achat": type_achat(eco_moi.get("loadout_value", 0), n, mi), "valeur": eco_moi.get("loadout_value", 0),
                "reste": eco_moi.get("remaining", 0), "arme": ((eco_moi.get("weapon") or {}).get("name")) or "?",
                "achat_equipe": type_achat(moyenne_equipe, n, mi), "valeur_equipe": round(moyenne_equipe),
                "kills": 0, "mort": None}
        for i, k in enumerate(evenements):
            if k.get("killer_puuid") == puuid and k["victim_puuid"] != puuid:
                info["kills"] += 1
                kills.append({"round": n + 1, "temps": k["kill_time_in_round"] / 1000, "temps_match": k["kill_time_in_match"] / 1000,
                              "victime": k["victim_display_name"], "victime_agent": agents.get(k["victim_puuid"], "?"),
                              "victime_arme": armes.get(k["victim_puuid"], "?"), "cote": info["cote"],
                              "arme": k.get("damage_weapon_name") or "?", "loc": k["victim_death_location"],
                              "lieu": lieu(k["victim_death_location"], callouts), "premier_sang": i == 0})
            if k["victim_puuid"] == puuid:
                vivants = [p for p in k.get("player_locations_on_kill") or []
                           if p["player_team"] == equipe and p["player_puuid"] != puuid]
                proche = min((distance(p["location"], k["victim_death_location"]) for p in vivants), default=None)
                echange = any(e["victim_puuid"] == k.get("killer_puuid") and e.get("killer_team") == equipe
                              and 0 <= e["kill_time_in_round"] - k["kill_time_in_round"] <= ECHANGE_MS for e in evenements)
                mort = {"round": n + 1, "temps": k["kill_time_in_round"] / 1000, "temps_match": k["kill_time_in_match"] / 1000,
                        "tueur": k.get("killer_display_name") or "?", "arme": k.get("damage_weapon_name") or "?",
                        "tueur_agent": agents.get(k.get("killer_puuid"), "?"),
                        "loc": k["victim_death_location"], "lieu": lieu(k["victim_death_location"], callouts),
                        "premiere": i == 0, "echangee": echange, "isolee": proche is None or proche > ISOLE,
                        "coequipiers_vivants": len(vivants), "cote": info["cote"], "achat": info["achat"]}
                info["mort"] = mort
                morts.append(mort)
        rounds.append(info)
        h = moment_fort(evenements, puuid, equipe, taille, info)
        if h:
            highlights.append(h)

    def compte(liste, cle):
        out = {}
        for x in liste:
            out[x[cle]] = out.get(x[cle], 0) + 1
        return dict(sorted(out.items(), key=lambda i: -i[1]))

    par_achat = {}
    for r in rounds:
        a = par_achat.setdefault(r["achat"], [0, 0])
        a[0] += 1; a[1] += r["gagne"]
    desynchro = [r["n"] for r in rounds if r["achat"] not in ("pistolet",) and
                 {r["achat"], r["achat_equipe"]} == {"achat complet", "éco"}]
    argent_garde = [r["n"] for r in rounds if r["mort"] and r["reste"] >= 3000 and r["valeur"] < 2500 and r["achat_equipe"] == "achat complet"]
    s = moi["stats"]
    tirs = (s.get("headshots") or 0) + (s.get("bodyshots") or 0) + (s.get("legshots") or 0)
    return {
        "match": meta["matchid"], "carte": meta["map"], "mode": meta["mode"], "debut": meta["game_start"] / (1000 if meta["game_start"] > 1e11 else 1),  # secondes (certaines versions : ms)
        "agent": moi["character"], "rang": moi.get("currenttier_patched"), "equipe": equipe,
        "score": [nous.get("rounds_won", 0), eux.get("rounds_won", 0)], "victoire": bool(nous.get("has_won")),
        "kda": [s["kills"], s["deaths"], s["assists"]], "hs": round(100 * (s.get("headshots") or 0) / tirs) if tirs else None,
        "adr": round((moi.get("damage_made") or 0) / max(1, nb_rounds)), "acs": round(s["score"] / max(1, nb_rounds)),
        "premiers_sangs": sum(k["premier_sang"] for k in kills), "premieres_morts": sum(m["premiere"] for m in morts),
        "morts_echangees": sum(m["echangee"] for m in morts), "morts_isolees": sum(m["isolee"] for m in morts),
        "morts_par_lieu": compte(morts, "lieu"), "kills_par_lieu": compte(kills, "lieu"), "kills_par_arme": compte(kills, "arme"),
        "morts_par_cote": compte(morts, "cote"), "achats": par_achat, "desynchro": desynchro, "argent_garde": argent_garde,
        "depense_moyenne": round(moi["economy"]["spent"]["average"]), "rounds": rounds, "morts": morts, "kills": kills,
        "highlights": highlights, "lobby": lobby(joueurs, puuid, nb_rounds), "role": ROLES.get(moi["character"], "?"),
        "utilitaires": round(utilitaires(moi) / max(1, nb_rounds), 2) if utilitaires(moi) is not None else None,
        "casts": moi.get("ability_casts") or {},
    }


def lobby(joueurs, puuid, nb_rounds):
    """Moyennes des 9 autres joueurs de la partie : des joueurs de ton niveau, avec les mêmes conditions."""
    autres = [p for p in joueurs if p["puuid"] != puuid]
    somme = lambda f: sum(f(p) or 0 for p in autres)
    tirs = somme(lambda p: p["stats"].get("headshots")) + somme(lambda p: p["stats"].get("bodyshots")) + somme(lambda p: p["stats"].get("legshots"))
    morts = max(1, somme(lambda p: p["stats"]["deaths"]))
    n, r = max(1, len(autres)), max(1, nb_rounds)
    role = ROLES.get(next(p["character"] for p in joueurs if p["puuid"] == puuid))
    meme_role = [u for p in autres if ROLES.get(p["character"]) == role and (u := utilitaires(p)) is not None]  # un duelliste lance moins qu'un contrôleur
    return {"utilitaires": round(sum(meme_role) / len(meme_role) / r, 2) if meme_role else None,
            "assists": round(somme(lambda p: p["stats"]["assists"]) / n / r, 2),"hs": round(100 * somme(lambda p: p["stats"].get("headshots")) / tirs, 1) if tirs else None,
            "adr": round(somme(lambda p: p.get("damage_made")) / n / r), "acs": round(somme(lambda p: p["stats"]["score"]) / n / r),
            "kd": round(somme(lambda p: p["stats"]["kills"]) / morts, 2),
            "kda": round((somme(lambda p: p["stats"]["kills"]) + somme(lambda p: p["stats"]["assists"])) / morts, 2)}


ROLES = {**dict.fromkeys(("Jett", "Reyna", "Raze", "Phoenix", "Yoru", "Neon", "Iso", "Waylay"), "Duelliste"),
         **dict.fromkeys(("Sova", "Breach", "Skye", "KAY/O", "Fade", "Gekko", "Tejo"), "Initiateur"),
         **dict.fromkeys(("Brimstone", "Omen", "Viper", "Astra", "Harbor", "Clove"), "Contrôleur"),
         **dict.fromkeys(("Sage", "Cypher", "Killjoy", "Chamber", "Deadlock", "Vyse", "Veto"), "Sentinelle")}


def utilitaires(p):
    """Compétences lancées dans la partie (C, Q, E et ultime), ou None si HenrikDev ne les donne pas."""
    c = p.get("ability_casts") or {}
    return sum(v or 0 for v in c.values()) if c else None


MULTI = {3: "3K", 4: "4K", 5: "ACE"}


def moment_fort(evenements, puuid, equipe, taille, info):
    """Round à montrer : 3 kills ou plus (3K, 4K, ACE), ou clutch (dernier en vie de ton équipe, et le round est gagné)."""
    vivants = {e: taille.get(e, 5) for e in taille}
    clutch = None
    for k in evenements:
        vivants[k["victim_team"]] = vivants.get(k["victim_team"], 5) - 1
        if k["victim_puuid"] == puuid:
            clutch = None
            break
        if clutch is None and k["victim_team"] == equipe and vivants[equipe] == 1:  # il ne reste que toi
            ennemis = sum(v for e, v in vivants.items() if e != equipe)
            clutch = ennemis if ennemis > 0 else None
    noms = [MULTI[min(info["kills"], 5)]] if info["kills"] >= 3 else []
    if clutch and info["gagne"] and not info["mort"]:
        noms.append(f"Clutch 1v{clutch}")
    mes_kills = [k["kill_time_in_match"] / 1000 for k in evenements if k.get("killer_puuid") == puuid and k["victim_puuid"] != puuid]
    if not noms or not mes_kills:
        return None
    return {"round": info["n"], "type": " · ".join(noms), "kills": info["kills"], "debut": min(mes_kills), "fin": max(mes_kills)}


def resume_texte(a):
    """Les faits, en clair, pour que le modèle écrive le rapport sans rien inventer."""
    pct = lambda x, n: f"{round(100 * x / n)} %" if n else "–"
    d = len(a["morts"])
    l = [f"Partie {a['mode']} sur {a['carte']} avec {a['agent']} ({a['rang']}) : {'victoire' if a['victoire'] else 'défaite'} {a['score'][0]}-{a['score'][1]}.",
         f"K/D/A {'/'.join(map(str, a['kda']))}, ACS {a['acs']}, {a['adr']} dégâts par round, headshots {a['hs'] if a['hs'] is not None else '?'} %.",
         f"Premiers sangs (kill qui ouvre le round) : {a['premiers_sangs']}. Premières morts du round : {a['premieres_morts']}.",
         f"Morts échangées par un coéquipier dans les 5 s : {a['morts_echangees']}/{d} ({pct(a['morts_echangees'], d)}). "
         f"Morts isolé (aucun coéquipier à moins de ~25 m) : {a['morts_isolees']}/{d}.",
         "Morts par endroit : " + ", ".join(f"{k} ×{v}" for k, v in a["morts_par_lieu"].items()),
         "Kills par endroit : " + ", ".join(f"{k} ×{v}" for k, v in a["kills_par_lieu"].items()),
         "Kills par arme : " + ", ".join(f"{k} ×{v}" for k, v in a["kills_par_arme"].items()),
         "Morts par côté : " + ", ".join(f"{k} ×{v}" for k, v in a["morts_par_cote"].items()),
         "Rounds gagnés selon ton achat : " + ", ".join(f"{k} {v[1]}/{v[0]}" for k, v in a["achats"].items()),
         f"Dépense moyenne par round : {a['depense_moyenne']} crédits."]
    if a["desynchro"]:
        l.append(f"Achat pas synchronisé avec l'équipe (toi en achat complet et eux en éco, ou l'inverse) aux rounds : {', '.join(map(str, a['desynchro']))}.")
    if a["argent_garde"]:
        l.append(f"Mort avec 3000+ crédits non dépensés et une arme légère pendant que l'équipe achetait, rounds : {', '.join(map(str, a['argent_garde']))}.")
    l.append("Détail de tes morts :")
    for m in a["morts"]:
        l.append(f"- Round {m['round']} ({m['cote']}, {m['achat']}) à {m['temps']:.0f} s : tué par {m['tueur']} ({m['arme']}) à {m['lieu']}"
                 + (", première mort du round" if m["premiere"] else "") + (", échangée" if m["echangee"] else ", pas échangée")
                 + (", isolé" if m["isolee"] else f", {m['coequipiers_vivants']} coéquipiers en vie"))
    return "\n".join(l)


# ---------- Carte des morts et des kills ----------

def vers_image(loc, info, taille):
    """Coordonnées du jeu → pixels de la minimap (formule de valorant-api.com : x et y sont croisés)."""
    x = (loc["y"] * info["xMultiplier"] + info["xScalarToAdd"]) * taille
    y = (loc["x"] * info["yMultiplier"] + info["yScalarToAdd"]) * taille
    return x, y


def carte_png(analyse, minimap, info):
    """Minimap avec tes morts (rouge) et tes kills (vert). Renvoie un PNG."""
    from PIL import Image, ImageDraw
    img = Image.open(io.BytesIO(minimap)).convert("RGBA").resize((1024, 1024))
    fond = Image.new("RGBA", img.size, (9, 9, 11, 255))
    fond.alpha_composite(img)
    d = ImageDraw.Draw(fond)
    for liste, couleur in ((analyse["kills"], (45, 212, 191)), (analyse["morts"], (248, 113, 113))):
        for e in liste:
            x, y = vers_image(e["loc"], info, 1024)
            d.ellipse((x - 11, y - 11, x + 11, y + 11), fill=couleur + (230,), outline=(255, 255, 255, 255), width=2)
            d.text((x - 6, y - 7), str(e["round"]), fill=(9, 9, 11, 255))
    tampon = io.BytesIO()
    fond.convert("RGB").save(tampon, "PNG", optimize=True)
    return tampon.getvalue()


def chaleur_png(locs, minimap, info, couleur, taille=1024):
    """Carte de chaleur sur la vraie minimap : plus la couleur est dense, plus il y a d'événements à cet endroit."""
    from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter
    img = ImageEnhance.Brightness(Image.open(io.BytesIO(minimap)).convert("RGBA").resize((taille, taille))).enhance(0.75)
    fond = Image.new("RGBA", img.size, (9, 9, 11, 255))
    fond.alpha_composite(img)
    r = taille // 28
    tache = Image.new("L", (4 * r, 4 * r), 0)
    ImageDraw.Draw(tache).ellipse((r, r, 3 * r, 3 * r), fill=70)
    tache = tache.filter(ImageFilter.GaussianBlur(r / 2))
    densite = Image.new("L", img.size, 0)
    points = [vers_image(loc, info, taille) for loc in locs]
    for x, y in points:
        boite = (int(x) - 2 * r, int(y) - 2 * r, int(x) + 2 * r, int(y) + 2 * r)
        densite.paste(ImageChops.add(densite.crop(boite), tache), boite)
    haut = densite.getextrema()[1] or 1
    alpha = densite.point(lambda v: min(255, int(v * 230 / haut)))
    calque = Image.new("RGBA", img.size, couleur + (0,))
    calque.putalpha(alpha)
    fond.alpha_composite(calque)
    d = ImageDraw.Draw(fond)
    for x, y in points:  # chaque événement, en petit, pour voir le détail
        d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(237, 237, 237, 200))
    tampon = io.BytesIO()
    fond.convert("RGB").save(tampon, "PNG", optimize=True)
    return tampon.getvalue()


# ---------- Vidéo de la partie ----------

RE_DATE = re.compile(r"(\d{4})[-.](\d{2})[-.](\d{2})\D{1,4}?(\d{2})[-.:h](\d{2})[-.:m](\d{2})")


def debut_video(nom, fin_ms, duree_s):
    """Heure de début de l'enregistrement : d'après le nom (OBS « 2026-12-06 21-14-03 », ShadowPlay
    « 2026.12.06 - 21.14.03 »), sinon fin du fichier moins sa durée."""
    m = RE_DATE.search(nom)
    if m:
        return time.mktime(time.strptime("-".join(m.groups()), "%Y-%m-%d-%H-%M-%S"))
    return fin_ms / 1000 - duree_s


def duree(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True, timeout=60)
    return float(r.stdout.strip() or 0)


def instant(mort, debut_partie, debut_enregistrement, decalage=0.0):
    """Seconde de la vidéo où tu meurs. Le décalage corrige l'écart d'horloge (réglable sur la page)."""
    return debut_partie + mort["temps_match"] - debut_enregistrement + decalage


def image(video, t, largeur=960):
    """Une image JPEG de la vidéo à la seconde t."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={largeur}:-2", "-q:v", "4", "-f", "image2", "-c:v", "mjpeg", "-"],
                       capture_output=True, timeout=60)
    return r.stdout or None


def clip(video, t, sortie: Path, avant=8, apres=2):
    """Les secondes avant ta mort, en petit MP4 lisible partout (540p)."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0, t - avant):.2f}", "-i", str(video), "-t", str(avant + apres),
                    "-vf", "scale=-2:540", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "96k",
                    "-movflags", "+faststart", str(sortie)], capture_output=True, timeout=300, check=True)
