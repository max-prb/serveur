"""Tests des progrès sur plusieurs parties. Lancer : python3 -m pytest -q coach/"""
import io

from PIL import Image

import analyse as cv
import progres
import test_analyse as tv


def analyses():
    a = cv.analyser(tv.match(), tv.MOI, tv.CALLOUTS)
    b = cv.analyser(tv.match(), tv.MOI, tv.CALLOUTS) | {"match": "m2", "debut": a["debut"] + 86400}
    return [a, b]


def test_economie_et_duels():
    e = progres.economie(analyses())
    assert e["rounds"] == 6 and e["desynchro"] == 2 and e["argent_garde"] == 2
    assert [l["achat"] for l in e["achats"]] == ["pistolet", "éco", "achat complet"]
    pistolet = e["achats"][0]
    assert (pistolet["rounds"], pistolet["gagnes"], pistolet["pct_survie"]) == (2, 2, 0.0)  # mort aux 2 rounds pistolet
    d = progres.duels(analyses())
    assert d["armes"] == [{"nom": "Vandal", "gagnes": 2, "perdus": 4, "pct": 33.3}]  # tout le monde a acheté un Vandal
    assert d["agents"][0]["nom"] == "Jett" and d["mes_armes"] == [{"nom": "Vandal", "kills": 2}]


def test_comparaison_objectif_et_entrainement():
    c = {m["cle"]: m for m in progres.comparaison(analyses())}
    assert c["hs"]["moi"] == 25 and c["hs"]["niveau"] == 25 and c["hs"]["ecart"] == 0
    assert c["premieres_morts"]["moi"] == round(10 * 1 / 3, 2) and c["premieres_morts"]["ecart"] < 0  # 1 round sur 3 : bien trop souvent
    o = progres.choisir_objectif(analyses())
    assert o["cle"] == "premieres_morts" and o["cible"] == 1.0 and not o["haut"]
    s = progres.suivi(o, analyses())
    assert len(s["parties"]) == 2 and s["moyenne"] == round(10 / 3, 2) and not s["atteint"]
    ex = progres.entrainement(analyses(), progres.economie(analyses()))
    assert ex[0]["pour"] == "Premières morts / 10 rounds" and any(x["pour"] == "Économie" for x in ex) and ex[-1]["pour"] == "Routine"


def test_ouvertures_competences_et_semaine():
    o = progres.ouvertures(analyses())
    assert o["total"] == o["gagnes"] + 2 and o["pct_rounds"] == round(100 * o["total"] / 6, 1)  # 1 première mort par partie
    assert {l["nom"] for l in o["cotes"]} <= {"attaque", "défense"} and o["lieux"] and o["adversaires"][0]["nom"] == "Jett"
    assert progres.competences(analyses())[0] == {"touche": "C", "par_round": 1.0}  # 3 lancers en 3 rounds
    c = {m["cle"]: m for m in progres.comparaison(analyses())}
    assert c["utilitaires"]["moi"] == 4.0 and c["utilitaires"]["niveau"] == 4.0 and c["assists"]["moi"] == round(1 / 3, 2)
    stats = {"parties": 5, "victoires": 3, "defaites": 2, "pct_victoires": 60.0, "kd": 1.2, "hs": 22.0, "adr": 140}
    avant = stats | {"pct_victoires": 50.0, "kd": 1.0, "hs": 20.0, "adr": 150}
    obj = {"nom": "Headshots", "suffixe": " %", "cible": 25, "haut": True}
    t = progres.texte_semaine(stats, avant, obj, {"atteint": False, "moyenne": 22.0}, obj | {"cible": 24})
    assert "60.0 % de victoires (+10.0 %)" in t and "adr" not in t and "(-10)" in t and "pas atteint (22.0 % pour 25 %" in t
    assert t.endswith("Nouvel objectif : Headshots au moins 24 %.")
    assert progres.texte_semaine({"parties": 0}, None).startswith("Pas de partie")


def test_roles_et_choix():
    p = lambda agent, carte, v: {"agent": agent, "carte": carte, "victoire": v, "rounds": 20, "points": 4000 if v else 3000}
    l = [p("Jett", "Ascent", True)] * 3 + [p("Omen", "Ascent", False)] * 3 + [p("Omen", "Bind", True)] * 2 \
        + [{"agent": "Jett", "carte": "Ascent", "victoire": None, "rounds": 0, "points": 0}]  # deathmatch ignoré
    r = progres.roles_et_choix(l, cv.ROLES)
    assert [x["role"] for x in r["roles"]] == ["Contrôleur", "Duelliste"] and r["roles"][1]["pct"] == 100.0
    ascent = r["cartes"][0]
    assert ascent["carte"] == "Ascent" and ascent["conseil"]["agent"] == "Jett" and r["cartes"][1]["conseil"] is None  # Bind : 2 parties seulement
    assert progres.roles_et_choix([p("Omen", "Ascent", False)] * 3, cv.ROLES)["cartes"][0]["conseil"] is None  # 0 % : pas de conseil


def partie(i, debut, victoire=True, points=5000):
    return {"id": f"p{i}", "debut": debut, "victoire": victoire, "rounds": 20, "points": points, "k": 15, "d": 15}


def test_phases_de_progression():
    h = 3600
    gagne = lambda i, v, pts=5000: {"id": f"p{i}", "debut": i * h, "victoire": v, "rounds": 20, "points": pts, "carte": "Ascent", "agent": "Jett"}
    # 10 parties à moitié gagnées (stagnation), 6 victoires de suite (progression), puis 5 défaites (régression)
    l = [gagne(i, i % 2 == 0) for i in range(10)] + [gagne(10 + i, True, 5600) for i in range(6)] + [gagne(16 + i, False, 4200) for i in range(5)]
    assert progres.series([True, True, False, True]) == [2, -1, 1]
    r = progres.phases(l, maintenant=21 * h)
    # au sommet, 3 défaites : on plafonne ; à la 4e, on redescend
    assert [(x["etat"], x["parties"]) for x in r["phases"]] == [("stagnation", 11), ("progression", 5), ("stagnation", 3), ("régression", 2)]
    assert r["points"][-1]["niveau"] == 0 + 6 - 5 and r["etat"] == "régression" and r["score"] < -0.2
    assert "5 défaites de suite, juste après 6 victoires de suite." in r["raisons"][1]
    assert progres.phases(l[:5]) is None  # pas assez de parties
    # même histoire deux fois : la 1re fois, après « 6 victoires puis 5 défaites », ça a stagné ; la prédiction s'en sert
    p = progres.prediction(progres.phases(l + [gagne(21 + i, i % 2 == 0) for i in range(12)] + [gagne(33 + i, True, 5600) for i in range(6)] + [gagne(39 + i, False, 4200) for i in range(5)]),
                           maintenant=44 * h)
    assert sum(p["probas"].values()) == 100 and len(p["suite"]) == 10 and "ressemblent" in p["raisons"][0]
    bas = progres.prediction(r, {"moral": 1}, maintenant=21 * h)
    assert bas["probas"]["régression"] > progres.prediction(r, maintenant=21 * h)["probas"]["régression"] and any("moral est bas" in x for x in bas["raisons"])
    assert (bas["delta"] < 0) == (bas["probas"]["régression"] > bas["probas"]["progression"])  # la ligne va dans le sens des pourcentages
    assert progres.intensite("stagnation", 5) == "douce" and progres.intensite("progression", 4) == "ambitieuse"
    assert progres.intensite("progression", 1) == "douce"


def test_sessions_et_bilan():
    h = 3600
    l = [partie(1, 0), partie(2, 0.8 * h), partie(3, 1.6 * h, False, 3500), partie(4, 2.4 * h, False, 3500), partie(5, 3.2 * h, False, 3000),
         partie(6, 30 * h)]
    s = progres.sessions(l)
    assert [len(x) for x in s] == [5, 1]
    b = progres.bilan_session(s[0], [{"match": "p1", "delta": 20}, {"match": "p5", "delta": -18}])
    assert (b["victoires"], b["defaites"], b["rr"], b["defaites_fin"]) == (2, 3, 2, 3)
    assert b["fatigue"] and "fatigue" in b["texte"] and "3 défaites d'affilée" in b["texte"]  # ACS 250 → 167
    b = progres.bilan_session([partie(i, i * h) for i in range(4)])
    assert not b["fatigue"] and b["texte"].endswith("rien à signaler.")
    assert progres.session_terminee(s[0], maintenant=3.2 * h + 91 * 60) and not progres.session_terminee(s[0], maintenant=3.3 * h)


def test_carte_de_chaleur():
    tampon = io.BytesIO()
    Image.new("RGB", (256, 256), "black").save(tampon, "PNG")
    info = {"xMultiplier": 0.0001, "xScalarToAdd": 0.5, "yMultiplier": -0.0001, "yScalarToAdd": 0.5}
    png = cv.chaleur_png([{"x": 0, "y": 0}] * 5 + [{"x": 2000, "y": 2000}], tampon.getvalue(), info, (229, 72, 77))
    img = Image.open(io.BytesIO(png)).convert("RGB")
    r, g, b = img.getpixel((512 + 15, 512))  # près du point le plus dense : rouge
    assert r > 150 and g < 100
    assert img.getpixel((50, 50)) == (0, 0, 0)  # loin de tout : la carte (noire ici), sans couleur
