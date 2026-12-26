"""Tests de l'appli Coach Valorant. Lancer : python3 -m pytest -q coach/ (ffmpeg nécessaire)."""
import asyncio
import io
import subprocess
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import serveur
import test_analyse as tv

client = TestClient(serveur.app)


def test_de_bout_en_bout(monkeypatch, tmp_path):
    """Nouvelle partie → rapport écrit par le modèle, carte, notification ; puis vidéo → clips des morts."""
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    monkeypatch.setattr(serveur, "MODELE", "qwen")
    monkeypatch.setattr(serveur, "riot", lambda: ("eu", "moi", "TAG"))
    m = tv.match()
    m["metadata"]["matchid"] = "11111111-2222-3333-4444-555555555555"
    for p in m["players"]["all_players"]:
        p["name"], p["tag"] = p["puuid"], "TAG"
    m["metadata"]["game_start"] = time.mktime(time.strptime("2026-12-06 21:14:03", "%Y-%m-%d %H:%M:%S")) - 95  # partie commencée avant l'enregistrement
    monkeypatch.setattr(serveur, "cartes_valorant", lambda: {"ascent": {"uuid": "u", "callouts": tv.CALLOUTS, "displayIcon": "x",
                                                                         "xMultiplier": 1e-4, "xScalarToAdd": .5, "yMultiplier": -1e-4, "yScalarToAdd": .5}})
    tampon = io.BytesIO(); Image.new("RGB", (256, 256), "gray").save(tampon, "PNG")
    monkeypatch.setattr(serveur, "minimap", lambda carte: tampon.getvalue())
    demandes, notifs = [], []
    monkeypatch.setattr(serveur, "ollama_texte", lambda modele, messages, **k: demandes.append((modele, messages)) or "Rapport du coach.")
    monkeypatch.setattr(serveur, "notifier", lambda texte, image=None, **k: notifs.append((texte, image)) or True)
    r = serveur.analyser_et_notifier(m)
    assert r["texte"] == "Rapport du coach." and "Round 3" in demandes[0][1][1]["content"]
    assert notifs[0][0].startswith("Victoire 2-1 sur Ascent") and notifs[0][1][:2] == b"\xff\xd8"
    mid = m["metadata"]["matchid"]
    assert client.get(f"/valorant/fichiers/{mid}/carte.png").status_code == 200
    assert client.get("/api/valorant/parties").json()[0]["carte"] == "Ascent"

    # vidéo : morts à 120 s et 130 s de partie → 25 s et 35 s dans l'enregistrement (commencé 95 s après le début)
    video = tmp_path / "2026-12-06 21-14-03.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=40:size=320x180:rate=15", str(video)], check=True)
    monkeypatch.setattr(serveur, "modele_present", lambda modele: True)
    monkeypatch.setattr(serveur.httpx, "post", lambda *a, **k: None)
    with open(video, "rb") as f:
        rep = client.put(f"/api/valorant/{mid}/video", params={"nom": video.name, "fin": 0}, content=f.read())
    assert rep.status_code == 200
    for _ in range(100):
        v = client.get(f"/api/valorant/parties/{mid}").json()["video"]
        if v and (v["etat"] == "terminé" or v["etat"].startswith("erreur")):
            break
        time.sleep(0.2)
    assert v["etat"] == "terminé", v["etat"]
    assert [round(x["t"]) for x in v["morts"]] == [25, 35]
    assert all(x["clip"] and len(x["images"]) == 4 and x["commentaire"] for x in v["morts"]) and v["bilan"]
    assert client.get(f"/valorant/fichiers/{mid}/mort-0.mp4").status_code == 200
    assert client.get(f"/api/valorant/{mid}/apercu", params={"decalage": 0}).content[:2] == b"\xff\xd8"
    vision = [d for d in demandes if d[0] == serveur.MODELE_VISION]
    assert len(vision) == 2 and len(vision[0][1][0]["images"]) == 4  # 4 images avant chaque mort, envoyées au modèle vision

    # ce qu'Anna lit
    monkeypatch.setattr(serveur, "derniere_partie", lambda: m)
    assert "Rapport du coach." in client.get("/api/texte/derniere").json()["texte"]


def test_reglages(monkeypatch, tmp_path):
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    assert client.get("/api/reglages").json()["cle"] is False
    assert client.post("/api/reglages", json={"riot_id": "sans-tag", "region": "eu"}).status_code == 400
    r = client.post("/api/reglages", json={"riot_id": "Pseudo#EUW", "region": "eu", "cle": "HDEV-x"}).json()
    assert r["riot_id"] == "Pseudo#EUW" and r["cle"] is True and "HDEV" not in str(r)  # la clé ne ressort jamais
    assert (tmp_path / "cle-henrikdev").stat().st_mode & 0o777 == 0o600
    assert serveur.riot() == ("eu", "Pseudo", "EUW")
    assert client.post("/api/reglages", json={"riot_id": "Pseudo#EUW", "region": "eu"}).json()["cle"] is True  # vide : clé gardée
    assert client.get("/api/reglages").json()["notif_semaine"] is True  # notifications activées par défaut
    client.post("/api/reglages", json={"riot_id": "Pseudo#EUW", "region": "eu", "notif_partie": False})
    assert serveur.reglages()["notif_partie"] is False and serveur.reglages()["notif_session"] is True
    notifs = []
    monkeypatch.setattr(serveur, "notifier", lambda *a, **k: notifs.append(a))
    monkeypatch.setattr(serveur, "analyser_match", lambda m: {"analyse": {"match": "x"}})
    serveur.analyser_et_notifier({})
    assert notifs == []  # coupée dans les réglages


def test_acces(monkeypatch, tmp_path):
    monkeypatch.setattr(serveur, "TABLEAU", "http://127.0.0.1:1")  # tableau de bord injoignable : personne n'entre sans clé
    monkeypatch.setattr(serveur, "CONF_HOMELAB", tmp_path)
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    assert client.get("/api/reglages").status_code == 401
    assert client.get("/", follow_redirects=False).status_code == 303
    (tmp_path / "cle-locale").write_text("secret")
    assert client.get("/api/reglages", headers={"Authorization": "Bearer faux"}).status_code == 401
    monkeypatch.setattr(serveur, "TABLEAU", "")
    assert client.post("/api/reglages", json={"region": "eu"}, headers={"Origin": "https://ailleurs.example"}).status_code == 403


def partie_stockee(i, jour, mode="Competitive", agent="Jett", gagne=True, k=20, d=10):
    return {"meta": {"id": f"id-{i}", "map": {"name": "Ascent"}, "mode": mode, "started_at": f"2026-12-{jour:02d}T20:00:00.000Z",
                     "season": {"short": "e10a1"}},
            "stats": {"team": "Red", "character": {"name": agent}, "tier": 15, "score": 5000, "kills": k, "deaths": d, "assists": 5,
                      "shots": {"head": 25, "body": 70, "leg": 5}, "damage": {"made": 3000, "received": 2000}},
            "teams": {"red": 13 if gagne else 7, "blue": 7 if gagne else 13} if mode != "Deathmatch" else {"red": None, "blue": None}}


def test_historique_et_stats(monkeypatch, tmp_path):
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    monkeypatch.setattr(serveur, "riot", lambda: ("eu", "moi", "TAG"))
    monkeypatch.setattr(serveur.time, "sleep", lambda s: None)
    monkeypatch.setattr(serveur, "PAGE", 2)
    pages = {1: [partie_stockee(1, 7), partie_stockee(2, 6, "Unrated", "Reyna", False, 10, 20)],
             2: [partie_stockee(3, 5, "Swiftplay"), partie_stockee(4, 4, "Deathmatch", k=30, d=25)],
             3: [partie_stockee(5, 1, gagne=False)]}
    appels = []
    def henrik(chemin, **p):
        appels.append(p.get("page"))
        if "stored-matches" in chemin:
            return pages.get(p["page"], [])
        if "mmr-history" in chemin:
            return [{"match_id": "id-1", "date_raw": 1796000000, "elo": 1547, "currenttierpatched": "Platinum 1", "ranking_in_tier": 47,
                     "mmr_change_to_last_game": 18, "map": {"name": "Ascent"}}]
        if "v2/match" in chemin:
            raise RuntimeError("pas dans ce test")
        return {"current": {"tier": {"name": "Platinum 1"}}}
    monkeypatch.setattr(serveur, "henrik", henrik)
    h = serveur.synchroniser(tout=True)
    assert len(h["parties"]) == 5 and h["complet"] and appels[:3] == [1, 2, 3]
    assert h["rr"]["id-1"]["delta"] == 18 and h["rr"]["id-1"]["elo"] == 1547
    appels.clear()
    serveur.synchroniser()  # rien de neuf : une seule page demandée (puis rang, RR et détails)
    assert appels.count(1) == 1 and 2 not in appels

    maintenant = serveur.datetime.datetime(2026, 12, 8, 21, tzinfo=serveur.datetime.timezone.utc).timestamp()
    parties = list(h["parties"].values())
    assert len(serveur.filtrer(parties, "7j", maintenant=maintenant)) == 4  # le 1er décembre est trop vieux
    assert [p["id"] for p in serveur.filtrer(parties, "tout", mode="unrated")] == ["id-2"]
    t = serveur.tableau_stats(parties, periode="tout")["total"]
    assert t["parties"] == 5 and (t["victoires"], t["defaites"]) == (2, 2)  # le deathmatch ne compte ni en victoire ni en défaite
    assert t["pct_victoires"] == 50.0 and t["kills"] == 100 and t["kd"] == round(100 / 75, 2) and t["kda"] == round(125 / 75, 2)
    assert t["hs"] == 25.0 and t["adr"] == 150 and t["acs"] == 250 and t["dd"] == 50  # 4 parties à 20 rounds, sans le deathmatch
    s = client.get("/api/stats", params={"periode": "tout", "agent": "Reyna"}).json()
    assert s["total"]["parties"] == 1 and s["choix"]["modes"] == ["competitive", "deathmatch", "swiftplay", "unrated"]
    assert s["rang"]["current"]["tier"]["name"] == "Platinum 1"
    assert client.get("/api/historique", params={"periode": "tout"}).json()[0]["id"] == "id-1"
    assert s["agents"]["roles"][0]["role"] == "Duelliste"
    b = client.get("/api/texte/bilan", params={"periode": "tout"}).json()["texte"]
    assert "Par carte" in b and "Ascent : 5 parties" in b and "Reyna" in b
    assert "Ascent : 5 parties" in client.get("/api/texte/bilan", params={"periode": "tout", "carte": "ascent"}).json()["texte"]
    assert client.get("/api/texte/bilan", params={"periode": "n'importe"}).status_code == 400
    lundi = serveur.datetime.datetime(2026, 12, 7, 9).timestamp()  # semaine passée : 1er au 6 décembre
    t = serveur.texte_semaine(lundi)
    assert t.startswith("4 parties : 1 V / 2 D") and "écart avec la semaine d'avant" not in t  # semaine d'avant vide


def test_progres_analyse_et_cartes(monkeypatch, tmp_path):
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    a = serveur.cv.analyser(tv.match(), tv.MOI, tv.CALLOUTS)
    for i, debut in enumerate((time.time() - 10 * 86400, time.time() - 3600)):
        serveur.ecrire_details(a | {"match": f"{i}1111111-2222-3333-4444-555555555555", "debut": debut})
    p = client.get("/api/progres").json()
    assert p["objectif"]["cle"] == "premieres_morts" and len(p["suivi"]["parties"]) >= 1 and p["entrainement"]
    assert client.get("/api/progres").json()["objectif"] == p["objectif"]
    assert p["phases"] is None  # pas d'historique dans ce test : pas de courbe

    # discussion : le ressenti est gardé et part au modèle avec la situation et l'intensité
    vus = []
    monkeypatch.setattr(serveur, "MODELE", "qwen")
    monkeypatch.setattr(serveur, "ollama_texte", lambda modele, messages, longueur: vus.append(messages) or "Courage, une chose simple :")
    r = client.post("/api/discussion", json={"message": "je stagne, ça m'énerve", "moral": 2}).json()
    assert r["reponse"].startswith("Courage") and r["intensite"] == "douce"
    assert "moral 2/5" in vus[0][1]["content"] and "INTENSITÉ : douce" in vus[0][1]["content"] and vus[0][-1]["content"] == "je stagne, ça m'énerve"
    client.post("/api/discussion", json={"message": "et maintenant ?", "confiance": 4})
    d = client.get("/api/discussion").json()
    assert len(d["messages"]) == 4 and d["ressenti"]["moral"] == 2 and d["ressenti"]["confiance"] == 4  # le moral d'avant est gardé
    assert len(vus[1]) == 5  # consigne, situation, les 2 messages d'avant, le nouveau
    assert client.post("/api/discussion", json={"message": "x", "moral": 9}).status_code == 422
    client.delete("/api/discussion")
    assert client.get("/api/discussion").json()["messages"] == []  # garde le même objectif toute la semaine
    assert client.get("/api/analyse", params={"periode": "7j"}).json()["parties"] == 1
    c = client.get("/api/cartes", params={"periode": "tout"}).json()
    assert c[0]["nom"] == "Ascent" and c[0]["parties"] == 2 and c[0]["total_morts"] == 4
    assert client.get("/api/cartes", params={"periode": "tout", "cote": "défense"}).json()[0]["total_morts"] == 0  # 3 rounds : tous en attaque
    tampon = io.BytesIO(); Image.new("RGB", (64, 64), "gray").save(tampon, "PNG")
    monkeypatch.setattr(serveur, "cartes_valorant", lambda: {"ascent": {"uuid": "u", "xMultiplier": 1e-4, "xScalarToAdd": .5, "yMultiplier": -1e-4, "yScalarToAdd": .5}})
    monkeypatch.setattr(serveur, "minimap", lambda info: tampon.getvalue())
    assert client.get("/api/chaleur/Ascent.png", params={"periode": "tout", "cote": "attaque"}).content[:4] == b"\x89PNG"
    assert client.get("/api/chaleur/Ascent.png", params={"quoi": "rien"}).status_code == 400


def test_video_refusee_si_disque_presque_plein(monkeypatch, tmp_path):
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    monkeypatch.setattr(serveur, "lire_rapport", lambda mid: {"analyse": {}})
    monkeypatch.setattr(serveur, "LIBRE_MIN", 1 << 62)  # plus que n'importe quel disque
    mid = "11111111-2222-3333-4444-555555555555"
    rep = client.put(f"/api/valorant/{mid}/video", params={"nom": "partie.mp4", "fin": 0}, content=b"x" * 1000)
    assert rep.status_code == 507
    assert not list((tmp_path / "videos").iterdir())  # le début de la vidéo est effacé
    monkeypatch.setattr(serveur, "LIBRE_MIN", 0)

    class Coupee:
        async def stream(self):
            yield b"debut"
            raise ConnectionError
    with pytest.raises(ConnectionError):
        asyncio.run(serveur.envoyer_video(mid, "partie.mp4", 0, Coupee()))
    assert not list((tmp_path / "videos").iterdir())  # envoi coupé : pas de moitié de vidéo
    (tmp_path / "videos" / "ancienne.mp4").write_bytes(b"x")
    with serveur.VERROU:  # une analyse lit peut-être la vidéo d'avant : on ne l'efface pas
        assert client.put(f"/api/valorant/{mid}/video", params={"nom": "partie.mp4", "fin": 0}, content=b"x").status_code == 409
    assert (tmp_path / "videos" / "ancienne.mp4").exists()


def test_partie_retentee_si_l_analyse_rate(monkeypatch, tmp_path):
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    monkeypatch.setattr(serveur, "derniere_partie", lambda: {"metadata": {"matchid": "nouvelle"}})
    faites = []
    monkeypatch.setattr(serveur, "analyser_et_notifier", faites.append)
    serveur.analyser_nouvelle()
    assert faites == [] and (tmp_path / "derniere.txt").read_text() == "nouvelle"  # la 1re fois : pas de rapport sur une vieille partie
    (tmp_path / "derniere.txt").write_text("avant")

    def ratee(m):
        raise RuntimeError("Ollama ne répond pas")
    monkeypatch.setattr(serveur, "analyser_et_notifier", ratee)
    with pytest.raises(RuntimeError):
        serveur.analyser_nouvelle()
    assert (tmp_path / "derniere.txt").read_text() == "avant"  # pas marquée vue
    monkeypatch.setattr(serveur, "analyser_et_notifier", faites.append)
    serveur.analyser_nouvelle(); serveur.analyser_nouvelle()
    assert len(faites) == 1 and (tmp_path / "derniere.txt").read_text() == "nouvelle"


def test_pannes_des_autres_services(monkeypatch, tmp_path):
    monkeypatch.setattr(serveur, "DONNEES", tmp_path)
    monkeypatch.setattr(serveur, "MODELE", "qwen")
    monkeypatch.setattr(serveur, "OLLAMA", "http://127.0.0.1:1")
    r = client.post("/api/discussion", json={"message": "salut"})
    assert r.status_code == 400 and "Ollama ne répond pas" in r.json()["detail"]
    monkeypatch.setattr(serveur.httpx, "get", lambda url, **k: serveur.httpx.Response(503, content=b"<html>", request=serveur.httpx.Request("GET", url)))
    with pytest.raises(serveur.httpx.HTTPError):
        serveur.minimap({"uuid": "u", "displayIcon": "https://x/y.png"})
    assert not list((tmp_path / "minimaps").iterdir())  # la page d'erreur n'est pas gardée comme image
