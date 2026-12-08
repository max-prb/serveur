"""Tests de l'appli Coach Valorant. Lancer : python3 -m pytest -q coach/ (ffmpeg nécessaire)."""
import io
import subprocess
import time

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
