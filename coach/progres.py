"""Progrès sur plusieurs parties : économie, duels, comparaison avec ton niveau, objectif de la semaine,
entraînement, sessions de jeu. Calculs seulement (ni réseau ni IA).
`details` : analyses complètes de parties (analyse.analyser) ; `parties` : lignes de l'historique (serveur.resume_partie)."""
import time

ORDRE_ACHATS = ("pistolet", "éco", "achat partiel", "achat complet")


def ratio(a, b, decimales=2):
    return round(a / b, decimales) if b else None


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def economie(details):
    """Rounds gagnés, kills et survie selon ce que tu as acheté."""
    lignes = {}
    for a in details:
        for r in a["rounds"]:
            l = lignes.setdefault(r["achat"], {"achat": r["achat"], "rounds": 0, "gagnes": 0, "kills": 0, "survie": 0})
            l["rounds"] += 1; l["gagnes"] += r["gagne"]; l["kills"] += r["kills"]; l["survie"] += not r["mort"]
    out = [l | {"pct_gagnes": pct(l["gagnes"], l["rounds"]), "kills_round": ratio(l["kills"], l["rounds"]), "pct_survie": pct(l["survie"], l["rounds"])}
           for l in lignes.values()]
    out.sort(key=lambda l: ORDRE_ACHATS.index(l["achat"]) if l["achat"] in ORDRE_ACHATS else 9)
    return {"achats": out, "desynchro": sum(len(a["desynchro"]) for a in details), "argent_garde": sum(len(a["argent_garde"]) for a in details),
            "rounds": sum(len(a["rounds"]) for a in details)}


def duels(details):
    """Contre quelles armes et quels agents tu gagnes ou perds tes duels."""
    def tableau(cle_kill, cle_mort):
        t = {}
        for a in details:
            for k in a["kills"]:
                t.setdefault(k.get(cle_kill) or "?", [0, 0])[0] += 1
            for m in a["morts"]:
                t.setdefault(m.get(cle_mort) or "?", [0, 0])[1] += 1
        return sorted(({"nom": n, "gagnes": g, "perdus": p, "pct": pct(g, g + p)} for n, (g, p) in t.items() if n != "?"),
                      key=lambda l: -(l["gagnes"] + l["perdus"]))
    mes_armes = {}
    for a in details:
        for k in a["kills"]:
            mes_armes[k["arme"]] = mes_armes.get(k["arme"], 0) + 1
    return {"armes": tableau("victime_arme", "arme"), "agents": tableau("victime_agent", "tueur_agent"),
            "mes_armes": sorted(({"nom": n, "kills": v} for n, v in mes_armes.items()), key=lambda l: -l["kills"])}


def mesures(details):
    """Tes chiffres et ceux des joueurs de tes parties (même niveau), sur les mêmes parties."""
    n = len(details)
    if not n:
        return []
    moy = lambda f: round(sum(f(a) or 0 for a in details) / n, 1)
    k, d, ast = (sum(a["kda"][i] for a in details) for i in range(3))
    rounds = sum(len(a["rounds"]) for a in details)
    morts = sum(len(a["morts"]) for a in details)
    # chaque round a une seule première mort parmi 10 joueurs : un joueur moyen meurt en premier 1 round sur 10
    return [
        {"cle": "hs", "nom": "Headshots", "suffixe": " %", "moi": moy(lambda a: a["hs"]), "niveau": moy(lambda a: a["lobby"]["hs"]), "haut": True},
        {"cle": "adr", "nom": "Dégâts / round", "suffixe": "", "moi": moy(lambda a: a["adr"]), "niveau": moy(lambda a: a["lobby"]["adr"]), "haut": True},
        {"cle": "acs", "nom": "ACS", "suffixe": "", "moi": moy(lambda a: a["acs"]), "niveau": moy(lambda a: a["lobby"]["acs"]), "haut": True},
        {"cle": "kd", "nom": "K/D", "suffixe": "", "moi": ratio(k, d), "niveau": moy(lambda a: a["lobby"]["kd"]), "haut": True},
        {"cle": "kda", "nom": "KDA", "suffixe": "", "moi": ratio(k + ast, d), "niveau": moy(lambda a: a["lobby"]["kda"]), "haut": True},
        {"cle": "premieres_morts", "nom": "Premières morts / 10 rounds", "suffixe": "",
         "moi": round(10 * sum(a["premieres_morts"] for a in details) / max(1, rounds), 2), "niveau": 1.0, "haut": False},
        {"cle": "echangees", "nom": "Morts échangées", "suffixe": " %", "moi": pct(sum(a["morts_echangees"] for a in details), morts),
         "niveau": None, "haut": True},
    ]


def comparaison(details):
    out = []
    for m in mesures(details):
        if m["niveau"] and m["moi"] is not None:
            ecart = (m["moi"] - m["niveau"]) / m["niveau"] * (1 if m["haut"] else -1)
            m = m | {"ecart": round(100 * ecart)}  # en %, positif = mieux que ton niveau
        out.append(m)
    return out


CIBLE_ECHANGES = 50  # % : au moins une mort sur deux vengée par un coéquipier


def choisir_objectif(details):
    """Le point le plus en retard sur ton niveau devient l'objectif de la semaine."""
    candidats = [m for m in comparaison(details) if m.get("ecart") is not None and m["cle"] not in ("acs", "kda")]  # résultats, pas des gestes
    e = next((m for m in comparaison(details) if m["cle"] == "echangees"), None)
    if e and e["moi"] is not None:
        candidats.append(e | {"niveau": CIBLE_ECHANGES, "ecart": round(100 * (e["moi"] - CIBLE_ECHANGES) / CIBLE_ECHANGES)})
    if not candidats:
        return None
    m = min(candidats, key=lambda m: m["ecart"])
    cible = m["niveau"] if m["ecart"] < 0 else round(m["moi"] * (1.05 if m["haut"] else 0.95), 2)  # déjà au niveau : 5 % de mieux
    return {"cle": m["cle"], "nom": m["nom"], "suffixe": m["suffixe"], "haut": m["haut"], "depart": m["moi"], "cible": cible}


def valeur(cle, a):
    """La mesure d'un objectif sur une seule partie analysée."""
    k, d, _ = a["kda"]
    morts = len(a["morts"])
    return {"hs": a["hs"], "adr": a["adr"], "acs": a["acs"], "kd": ratio(k, d), "kda": ratio(k + a["kda"][2], d),
            "premieres_morts": round(10 * a["premieres_morts"] / max(1, len(a["rounds"])), 2),
            "echangees": pct(a["morts_echangees"], morts)}[cle]


def suivi(objectif, details_semaine):
    """Valeurs partie par partie cette semaine, et la moyenne comparée à la cible."""
    pts = [{"debut": a["debut"], "carte": a["carte"], "valeur": valeur(objectif["cle"], a)} for a in sorted(details_semaine, key=lambda a: a["debut"])]
    vals = [p["valeur"] for p in pts if p["valeur"] is not None]
    moyenne = round(sum(vals) / len(vals), 2) if vals else None
    atteint = moyenne is not None and (moyenne >= objectif["cible"] if objectif["haut"] else moyenne <= objectif["cible"])
    return {"parties": pts, "moyenne": moyenne, "atteint": atteint}


EXERCICES = {
    "hs": ["Stand de tir, bots en mode difficile : 3 séries de 30 en ne visant que la tête, viseur à hauteur de tête entre chaque cible.",
           "Deathmatch au Sheriff ou au Guardian : un seul tir par duel, la tête ou rien.",
           "En partie : garde ton viseur à hauteur de tête en te déplaçant, même quand personne n'est là."],
    "adr": ["Deathmatch complet en Vandal ou Phantom : tire en rafales de 2-3 balles, arrêté.",
            "Stand de tir, bots qui bougent : 50 kills en contre-strafe (relâche la touche, tire, repars)."],
    "kd": ["Rejoue tes morts dans l'onglet Clips : pour chacune, note ce que tu aurais pu faire autrement.",
           "En partie : après un kill, recule derrière un abri au lieu de chercher le suivant tout de suite."],
    "premieres_morts": ["En partie : n'entre pas en premier sans utilitaire ou sans ton duelliste ; prends le 2e contact.",
                        "En défense : change de position après ton premier contact au lieu de rejouer le même angle."],
    "echangees": ["En partie : joue à moins de 10 mètres d'un coéquipier, pour qu'il puisse venger ta mort.",
                  "Avant chaque entrée, annonce-la et attends que quelqu'un te suive."],
}
GENERAL = ["Échauffement de 10 minutes avant de jouer : stand de tir puis un deathmatch."]


def entrainement(details, economie_=None):
    """3 ou 4 exercices, choisis d'après tes plus gros retards."""
    retards = sorted((m for m in comparaison(details) if m.get("ecart") is not None and m["ecart"] < 0), key=lambda m: m["ecart"])
    out = [{"pour": m["nom"], "ecart": m["ecart"], "exercice": EXERCICES[m["cle"]][0]} for m in retards[:3] if m["cle"] in EXERCICES]
    e = next((m for m in comparaison(details) if m["cle"] == "echangees"), None)
    if e and e["moi"] is not None and e["moi"] < CIBLE_ECHANGES and len(out) < 3:
        out.append({"pour": "Morts échangées", "ecart": None, "exercice": EXERCICES["echangees"][0]})
    if economie_ and economie_["rounds"] and (economie_["desynchro"] + economie_["argent_garde"]) / economie_["rounds"] > 0.05:
        out.append({"pour": "Économie", "ecart": None, "exercice": "Avant d'acheter, regarde l'argent de ton équipe : achetez tous ensemble, ou économisez tous ensemble."})
    return (out or [{"pour": "Régularité", "ecart": None, "exercice": "Tu es au niveau partout : garde la même routine et vise les 5 % de mieux de l'objectif."}]) \
        + [{"pour": "Routine", "ecart": None, "exercice": GENERAL[0]}]


PAUSE = 45 * 60  # plus de 45 min sans partie : nouvelle session


def sessions(parties):
    """Regroupe les parties jouées à la suite (moins de 45 min entre deux débuts de partie, plus la durée d'une partie)."""
    out = []
    for p in sorted(parties, key=lambda p: p["debut"]):
        if out and p["debut"] - out[-1][-1]["debut"] < PAUSE + 50 * 60:
            out[-1].append(p)
        else:
            out.append([p])
    return out


def bilan_session(session, rr=()):
    """Résumé d'une soirée de jeu, avec l'alerte fatigue si la 2e moitié est nettement moins bonne que la 1re."""
    acs = lambda l: ratio(sum(p["points"] for p in l), sum(p["rounds"] or 0 for p in l), 0)
    avec_rounds = [p for p in session if p["rounds"]]
    moitie = len(avec_rounds) // 2
    debut, fin = avec_rounds[:moitie], avec_rounds[moitie:]
    v, d = sum(p["victoire"] is True for p in session), sum(p["victoire"] is False for p in session)
    ids = {p["id"] for p in session}
    delta_rr = sum(x["delta"] for x in rr if x.get("match") in ids)
    k, m = sum(p["k"] for p in session), sum(p["d"] for p in session)
    baisse = len(avec_rounds) >= 4 and acs(debut) and acs(fin) and acs(fin) < 0.85 * acs(debut)
    serie = 0
    for p in reversed(session):  # défaites d'affilée à la fin
        if p["victoire"] is not False:
            break
        serie += 1
    b = {"id": session[-1]["id"], "debut": session[0]["debut"], "fin": session[-1]["debut"], "parties": len(session), "victoires": v,
         "defaites": d, "kd": ratio(k, m), "acs_debut": acs(debut), "acs_fin": acs(fin), "rr": delta_rr, "fatigue": bool(baisse),
         "defaites_fin": serie}
    conseils = []
    if baisse:
        conseils.append(f"Ton ACS a baissé en fin de session ({b['acs_debut']:.0f} → {b['acs_fin']:.0f}) : la fatigue se voit. Arrête-toi plus tôt la prochaine fois.")
    if serie >= 3:
        conseils.append(f"Tu as fini sur {serie} défaites d'affilée : après 2 défaites de suite, fais une pause de 10 minutes.")
    b["texte"] = (f"{b['parties']} parties : {v} V / {d} D, K/D {b['kd']}" + (f", {'+' if delta_rr >= 0 else ''}{delta_rr} RR" if rr else "") + ".\n"
                  + ("\n".join(conseils) or "Session régulière, rien à signaler."))
    return b


def session_terminee(session, maintenant=None):
    return (maintenant or time.time()) - session[-1]["debut"] > 90 * 60  # une partie dure moins de 45 min, plus 45 min de pause
