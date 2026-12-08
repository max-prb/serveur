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


def roles_et_choix(parties, roles, minimum=3):
    """Victoires par rôle, et pour chaque carte l'agent qui te réussit le mieux (au moins `minimum` parties) : conseil de pick."""
    avec = [p for p in parties if p["rounds"] and p["victoire"] is not None]  # pas le deathmatch

    def bilan(groupe):
        v = sum(p["victoire"] for p in groupe)
        return {"parties": len(groupe), "victoires": v, "pct": pct(v, len(groupe)),
                "acs": round(sum(p["points"] for p in groupe) / sum(p["rounds"] for p in groupe))}
    par_role, par_carte = {}, {}
    for p in avec:
        par_role.setdefault(roles.get(p["agent"], "?"), []).append(p)
        par_carte.setdefault(p["carte"], {}).setdefault(p["agent"], []).append(p)
    cartes = []
    for carte, agents in par_carte.items():
        lignes = sorted(({"agent": a, "role": roles.get(a, "?"), **bilan(g)} for a, g in agents.items()), key=lambda l: -l["parties"])
        assez = [l for l in lignes if l["parties"] >= minimum and l["pct"] >= 50]  # pas de conseil sur un agent qui perd
        conseil = max(assez, key=lambda l: (l["pct"], l["acs"]), default=None)
        cartes.append({"carte": carte, "parties": sum(l["parties"] for l in lignes), "agents": lignes, "conseil": conseil})
    return {"roles": sorted(({"role": r, **bilan(g)} for r, g in par_role.items()), key=lambda l: -l["parties"]),
            "cartes": sorted(cartes, key=lambda c: -c["parties"])}


def ouvertures(details):
    """Duels d'ouverture : le premier kill du round, quand c'est toi qui tues ou toi qui meurs."""
    duels = [{"gagne": True, "cote": k.get("cote", "?"), "lieu": k["lieu"], "adversaire": k.get("victime_agent", "?")}
             for a in details for k in a["kills"] if k.get("premier_sang")]
    duels += [{"gagne": False, "cote": m.get("cote", "?"), "lieu": m["lieu"], "adversaire": m.get("tueur_agent", "?")}
              for a in details for m in a["morts"] if m.get("premiere")]
    rounds = sum(len(a["rounds"]) for a in details)

    def par(cle):
        t = {}
        for d in duels:
            t.setdefault(d[cle], [0, 0])[0 if d["gagne"] else 1] += 1
        return sorted(({"nom": n, "gagnes": g, "perdus": p, "pct": pct(g, g + p)} for n, (g, p) in t.items()), key=lambda l: -(l["gagnes"] + l["perdus"]))
    g = sum(d["gagne"] for d in duels)
    return {"total": len(duels), "gagnes": g, "pct": pct(g, len(duels)), "pct_rounds": pct(len(duels), rounds),
            "cotes": par("cote"), "lieux": par("lieu")[:8], "adversaires": par("adversaire")[:8]}


def competences(details):
    """Compétences lancées par round, touche par touche (C, Q, E, ultime)."""
    avec = [a for a in details if a.get("casts")]
    rounds = sum(len(a["rounds"]) for a in avec)
    noms = {"c_cast": "C", "q_cast": "Q", "e_cast": "E", "x_cast": "Ultime"}
    return [{"touche": n, "par_round": ratio(sum(a["casts"].get(k) or 0 for a in avec), rounds)} for k, n in noms.items()] if rounds else []


def texte_semaine(stats, avant, objectif=None, suivi_=None, nouveau=None):
    """Le bilan du lundi, envoyé sur le téléphone."""
    if not stats["parties"]:
        l = ["Pas de partie la semaine dernière."]
    else:
        ecart = lambda cle, suf="": "" if not avant or not avant["parties"] or stats[cle] is None or avant[cle] is None else \
            f" ({'+' if stats[cle] >= avant[cle] else ''}{round(stats[cle] - avant[cle], 2)}{suf})"
        l = [f"{stats['parties']} parties : {stats['victoires']} V / {stats['defaites']} D, {stats['pct_victoires']} % de victoires{ecart('pct_victoires', ' %')}.",
             f"K/D {stats['kd']}{ecart('kd')}, headshots {stats['hs']} %{ecart('hs', ' %')}, {stats['adr']} dégâts par round{ecart('adr')}."]
        if avant and avant["parties"]:
            l.append("(entre parenthèses : l'écart avec la semaine d'avant)")
    if objectif and suivi_ is not None:
        l.append(f"Objectif « {objectif['nom']} » : {'atteint' if suivi_['atteint'] else 'pas atteint'}"
                 + (f" ({suivi_['moyenne']}{objectif['suffixe']} pour {objectif['cible']}{objectif['suffixe']} visé)." if suivi_["moyenne"] is not None else "."))
    if nouveau:
        l.append(f"Nouvel objectif : {nouveau['nom']} {'au moins' if nouveau['haut'] else 'au plus'} {nouveau['cible']}{nouveau['suffixe']}.")
    return "\n".join(l)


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
        {"cle": "assists", "nom": "Assists / round", "suffixe": "", "moi": ratio(ast, rounds), "niveau": moy_si(details, lambda a: a["lobby"].get("assists")), "haut": True},
        # comparé aux joueurs du même rôle que toi dans la partie : un duelliste lance moins de compétences qu'un contrôleur
        {"cle": "utilitaires", "nom": "Compétences / round (même rôle)", "suffixe": "", "moi": moy_si(details, lambda a: a.get("utilitaires")),
         "niveau": moy_si(details, lambda a: a["lobby"].get("utilitaires")), "haut": True},
    ]


def moy_si(details, f):
    """Moyenne sur les parties qui ont la donnée (les anciennes analyses ne l'ont pas toujours)."""
    vals = [v for a in details if (v := f(a)) is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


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
    candidats = [m for m in comparaison(details) if m.get("ecart") is not None and m["cle"] not in ("acs", "kda", "assists")]  # résultats, pas des gestes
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
            "echangees": pct(a["morts_echangees"], morts), "utilitaires": a.get("utilitaires"),
            "assists": ratio(a["kda"][2], len(a["rounds"]))}[cle]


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
    "utilitaires": ["En partie : lance au moins une compétence avant chaque contact (flash, fumée, repérage), et ton ultime dès qu'il est prêt.",
                    "En partie personnalisée : 15 minutes par carte pour apprendre 2 lancers utiles par site."],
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


FENETRE = 8   # parties regardées pour situer ta forme
SEUIL = 0.2    # au-dessus : progression ; en dessous de -SEUIL : régression ; entre les deux : stagnation


def series(victoires):
    """[(+3), (-5), (+1)…] : séries de victoires (positif) et de défaites (négatif), dans l'ordre."""
    out = []
    for v in victoires:
        if out and (out[-1] > 0) == v:
            out[-1] += 1 if v else -1
        else:
            out.append(1 if v else -1)
    return out


def forme(liste, avant):
    """Score de -1 (régression) à +1 (progression) sur les dernières parties : bilan V/D, série en cours, ACS comparé à d'habitude."""
    bilan = sum(1 if p["victoire"] else -1 for p in liste) / len(liste)
    serie = max(-1, min(1, series([p["victoire"] for p in liste])[-1] / 6))  # 6 de suite : le maximum
    acs = lambda l: sum(p["points"] for p in l) / max(1, sum(p["rounds"] for p in l))
    jeu = max(-1, min(1, 5 * (acs(liste) / acs(avant) - 1))) if avant and acs(avant) else 0  # ±20 % d'ACS : le maximum
    return round(0.4 * bilan + 0.4 * serie + 0.2 * jeu, 2), {"bilan": bilan, "serie": serie, "jeu": jeu}


def etat(score):
    return "progression" if score > SEUIL else "régression" if score < -SEUIL else "stagnation"


def phases(parties, maintenant=None):
    """Ta courbe de progression : niveau cumulé (victoires − défaites) partie par partie, découpé en phases de
    progression, stagnation et régression ; et où tu en es maintenant, avec les raisons."""
    l = sorted((p for p in parties if p.get("rounds") and p.get("victoire") is not None), key=lambda p: p["debut"])
    if len(l) < FENETRE:
        return None
    pts, niveau = [], 0
    for i, p in enumerate(l):
        niveau += 1 if p["victoire"] else -1
        score = forme(l[max(0, i - FENETRE + 1):i + 1], l[max(0, i - 60):max(0, i - FENETRE + 1)])[0] if i >= 4 else 0
        pts.append({"id": p["id"], "debut": p["debut"], "carte": p["carte"], "agent": p["agent"], "victoire": p["victoire"],
                    "niveau": niveau, "score": score, "etat": etat(score)})
    # une phase de moins de 3 parties n'en est pas une : elle prend l'état de la précédente
    morceaux = []
    for x in pts:
        if morceaux and morceaux[-1][0]["etat"] == x["etat"]:
            morceaux[-1].append(x)
        else:
            morceaux.append([x])
    for i in range(1, len(morceaux) - 1):  # la dernière reste : c'est là où tu es maintenant
        if len(morceaux[i]) < 3:
            for x in morceaux[i]:
                x["etat"] = morceaux[i - 1][0]["etat"]
    liste_phases = []
    for x in pts:
        if liste_phases and liste_phases[-1]["etat"] == x["etat"]:
            liste_phases[-1]["parties"] += 1
            liste_phases[-1]["fin"] = x["debut"]
        else:
            liste_phases.append({"etat": x["etat"], "parties": 1, "debut": x["debut"], "fin": x["debut"]})
    # où tu en es : sur les 10 dernières parties, comparées aux 50 d'avant
    score, d = forme(l[-FENETRE:], l[-60:-FENETRE])
    s = series([p["victoire"] for p in l])
    maintenant = maintenant or time.time()
    semaine = sum(maintenant - p["debut"] < 7 * 86400 for p in l)
    v = sum(p["victoire"] for p in l[-FENETRE:])
    raisons = [f"{v} victoires et {FENETRE - v} défaites sur tes {FENETRE} dernières parties."]
    raisons.append(f"En ce moment : {abs(s[-1])} {'victoire' if s[-1] > 0 else 'défaite'}{'s' if abs(s[-1]) > 1 else ''} de suite"
                   + (f", juste après {abs(s[-2])} {'victoires' if s[-2] > 0 else 'défaites'} de suite." if len(s) > 1 and abs(s[-2]) >= 3 else "."))
    if abs(d["jeu"]) >= 0.15:  # moins de 3 % d'écart : pas la peine d'en parler
        raisons.append(f"Ton ACS est {'au-dessus' if d['jeu'] > 0 else 'en dessous'} de ton habitude ({'+' if d['jeu'] > 0 else ''}{round(d['jeu'] * 20)} %).")
    raisons.append(f"{semaine} partie{'s' if semaine > 1 else ''} ces 7 derniers jours"
                   + (" : en jouant peu, la courbe bouge lentement." if semaine < 5 else "."))
    return {"points": pts, "phases": liste_phases, "score": score, "etat": etat(score), "raisons": raisons,
            "depuis": liste_phases[-1]["parties"], "detail": d}


HORIZON = 10  # parties prédites


def prediction(f, ressenti=None, maintenant=None):
    """Les 10 prochaines parties : on cherche dans ton passé les moments où ta forme ressemblait à maintenant (courbes
    semblables) et ce qui a suivi, puis on corrige avec la durée de ta phase, l'excès de confiance, ton moral et la fatigue.
    `ressenti` : {"moral": 1-5, "confiance": 1-5} donné dans la discussion, ou None."""
    pts = f["points"]
    scores = [p["score"] for p in pts]
    courant = scores[-FENETRE:]
    proches = sorted((sum((scores[i - FENETRE + 1 + j] - courant[j]) ** 2 for j in range(FENETRE)), i)
                     for i in range(FENETRE - 1, len(pts) - HORIZON - 1))[:5]
    etats = ("progression", "stagnation", "régression")
    poids = {e: 1.0 for e in etats}  # +1 partout : quelques souvenirs ne décident pas seuls
    for _, i in proches:
        suite = [p["etat"] for p in pts[i + 1:i + 1 + HORIZON]]
        poids[max(etats, key=suite.count)] += 2
    if not proches:
        poids[f["etat"]] += 2
    raisons = [f"{len(proches)} moments de ton passé ressemblent à ta forme actuelle : voilà ce qui a suivi." if proches
               else "Pas encore assez d'historique pour trouver des courbes semblables."]

    meme = [x["parties"] for x in f["phases"][:-1] if x["etat"] == f["etat"]]
    moy = sum(meme) / len(meme) if meme else None
    if moy and f["depuis"] >= max(6, 1.5 * moy):
        poids[f["etat"]] *= 0.6
        raisons.append(f"Ta phase de {f['etat']} dure depuis {f['depuis']} parties, contre {round(moy)} d'habitude : un changement approche."
                       + (" Tu as sûrement besoin de changer quelque chose (agent, routine, échauffement) pour en sortir." if f["etat"] == "stagnation" else ""))
    serie = series([p["victoire"] for p in pts])[-1]
    confiance = (ressenti or {}).get("confiance")
    if serie >= 5 or (confiance == 5 and f["etat"] == "progression"):
        poids["régression"] *= 1.4
        raisons.append("Grosse série de victoires ou très grande confiance : c'est souvent là qu'on relâche. Reste concentré sur les bases.")
    moral = (ressenti or {}).get("moral")
    if moral is not None and moral <= 2:
        poids["régression"] *= 1.3
        poids["progression"] *= 0.8
        raisons.append("Ton moral est bas : ça pèse sur les prochaines parties. Des objectifs simples aideront.")
    elif moral is not None and moral >= 4:
        poids["progression"] *= 1.2
        raisons.append("Ton moral est bon : c'est le moment de viser un peu plus haut.")
    maintenant = maintenant or time.time()
    jour = sum(maintenant - p["debut"] < 86400 for p in pts)
    if jour >= 6:
        poids["régression"] *= 1.2
        raisons.append(f"{jour} parties en 24 h : la fatigue fait baisser le niveau. Une pause aide.")

    total = sum(poids.values())
    probas = {e: round(100 * poids[e] / total) for e in etats[:2]}
    probas["régression"] = 100 - sum(probas.values())  # le total fait toujours 100
    pente = (probas["progression"] - probas["régression"]) / 100 * 0.5  # crans par partie : +0,5 au mieux
    if proches:
        pente = (pente + sum(pts[min(i + HORIZON, len(pts) - 1)]["niveau"] - pts[i]["niveau"] for _, i in proches) / len(proches) / HORIZON) / 2
    depart = pts[-1]["niveau"]
    return {"probas": probas, "plus_probable": max(etats, key=probas.get), "delta": round(pente * HORIZON, 1),
            "suite": [round(depart + pente * t, 2) for t in range(1, HORIZON + 1)], "raisons": raisons}


def intensite(etat, moral=None):
    """Le niveau des exercices : doux quand ça stagne ou que le moral est bas (ne pas te dégoûter, solidifier les
    bases), ambitieux quand tout va bien."""
    if etat in ("stagnation", "régression") or (moral is not None and moral <= 2):
        return "douce"
    return "ambitieuse" if moral is None or moral >= 3 else "normale"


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
