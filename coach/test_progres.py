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


def partie(i, debut, victoire=True, points=5000):
    return {"id": f"p{i}", "debut": debut, "victoire": victoire, "rounds": 20, "points": points, "k": 15, "d": 15}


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
