"""Tests du coach Valorant. Lancer : python -m pytest coach/test_analyse.py"""
import io
import subprocess
import time

import pytest
from PIL import Image

import analyse as cv

MOI, AMI, ENNEMI = "moi", "ami", "ennemi"
CALLOUTS = [{"regionName": "Main", "superRegionName": "A", "location": {"x": 0, "y": 0}},
            {"regionName": "Courtyard", "superRegionName": "Mid", "location": {"x": 5000, "y": 5000}}]


def joueur(puuid, equipe):
    return {"puuid": puuid, "team": equipe, "character": "Jett", "currenttier_patched": "Gold 2", "damage_made": 3000,
            "stats": {"score": 4800, "kills": 2, "deaths": 2, "assists": 1, "headshots": 5, "bodyshots": 15, "legshots": 0},
            "economy": {"spent": {"overall": 40000, "average": 3333}, "loadout_value": {"overall": 0, "average": 0}},
            "ability_casts": {"c_cast": 3, "q_cast": 4, "e_cast": 5, "x_cast": 0}}


def kill(t, tueur, tueur_eq, victime, victime_eq, loc, vivants=()):
    return {"kill_time_in_round": t, "kill_time_in_match": 100000 + t, "killer_puuid": tueur, "killer_display_name": tueur,
            "killer_team": tueur_eq, "victim_puuid": victime, "victim_display_name": victime, "victim_team": victime_eq,
            "victim_death_location": loc, "damage_weapon_name": "Vandal",
            "player_locations_on_kill": [{"player_puuid": p, "player_team": e, "location": l} for p, e, l in vivants]}


def stats(puuid, equipe, valeur, kills=(), reste=0):
    return {"player_puuid": puuid, "player_team": equipe, "kill_events": list(kills),
            "economy": {"loadout_value": valeur, "remaining": reste, "spent": valeur, "weapon": {"name": "Vandal"}}}


def match():
    rounds = [
        # round 1 (pistolet) : je meurs en premier à A Main, mon ami tue mon tueur 2 s après (échangée)
        {"winning_team": "Red", "end_type": "Eliminated", "player_stats": [
            stats(ENNEMI, "Blue", 800, [kill(20000, ENNEMI, "Blue", MOI, "Red", {"x": 100, "y": 100}, [(AMI, "Red", {"x": 300, "y": 300})])]),
            stats(AMI, "Red", 800, [kill(22000, AMI, "Red", ENNEMI, "Blue", {"x": 200, "y": 200})]),
            stats(MOI, "Red", 800)]},
        # round 2 : je fais le premier sang au mid
        {"winning_team": "Red", "end_type": "Eliminated", "player_stats": [
            stats(MOI, "Red", 4500, [kill(15000, MOI, "Red", ENNEMI, "Blue", {"x": 5100, "y": 4900})]),
            stats(AMI, "Red", 4500), stats(ENNEMI, "Blue", 4000)]},
        # round 3 : moi en éco avec 3500 crédits gardés, l'équipe en achat complet ; mort isolé au mid, pas échangée
        {"winning_team": "Blue", "end_type": "Detonate", "player_stats": [
            stats(AMI, "Red", 4500, [kill(10000, AMI, "Red", ENNEMI, "Blue", {"x": 0, "y": 0})]),
            stats(ENNEMI, "Blue", 4000, [kill(30000, ENNEMI, "Blue", MOI, "Red", {"x": 5000, "y": 5000}, [(AMI, "Red", {"x": 0, "y": 0})])]),
            stats(MOI, "Red", 1000, reste=3500)]},
    ]
    return {"metadata": {"matchid": "m1", "map": "Ascent", "mode": "Competitive", "game_start": 1_700_000_000},
            "players": {"all_players": [joueur(MOI, "Red"), joueur(AMI, "Red"), joueur(ENNEMI, "Blue")]},
            "teams": {"red": {"has_won": True, "rounds_won": 2}, "blue": {"has_won": False, "rounds_won": 1}}, "rounds": rounds}


def test_analyse_d_une_partie():
    a = cv.analyser(match(), MOI, CALLOUTS)
    assert a["score"] == [2, 1] and a["victoire"] and a["kda"] == [2, 2, 1] and a["hs"] == 25
    assert len(a["morts"]) == 2 and len(a["kills"]) == 1
    m1, m3 = a["morts"]
    assert m1["premiere"] and m1["echangee"] and not m1["isolee"] and m1["lieu"] == "A Main" and m1["achat"] == "pistolet"
    assert not m3["premiere"] and not m3["echangee"] and m3["isolee"] and m3["lieu"] == "Mid Courtyard"
    assert a["premiers_sangs"] == 1 and a["premieres_morts"] == 1 and a["morts_echangees"] == 1 and a["morts_isolees"] == 1
    assert a["rounds"][2]["achat"] == "éco" and a["rounds"][2]["achat_equipe"] == "achat complet"
    assert a["desynchro"] == [3] and a["argent_garde"] == [3]
    assert a["achats"]["achat complet"] == [1, 1]
    texte = cv.resume_texte(a)
    assert "Round 3" in texte and "isolé" in texte and "3000+ crédits" in texte


def test_highlights():
    """Ton coéquipier meurt, tu restes seul contre 3 et tu les tues tous : 3K et clutch 1v3."""
    joueurs = [joueur(MOI, "Red"), joueur(AMI, "Red")] + [joueur(e, "Blue") for e in ("e1", "e2", "e3")]
    evts = [kill(10000, "e1", "Blue", AMI, "Red", {"x": 0, "y": 0}), kill(15000, MOI, "Red", "e1", "Blue", {"x": 0, "y": 0}),
            kill(18000, MOI, "Red", "e2", "Blue", {"x": 0, "y": 0}), kill(20000, MOI, "Red", "e3", "Blue", {"x": 0, "y": 0})]
    m = match()
    m["players"]["all_players"] = joueurs
    m["rounds"] = [{"winning_team": "Red", "end_type": "Eliminated", "player_stats": [
        stats(MOI, "Red", 4500, evts[1:]), stats("e1", "Blue", 4000, evts[:1]), stats(AMI, "Red", 4500)]}]
    h = cv.analyser(m, MOI, CALLOUTS)["highlights"]
    assert h == [{"round": 1, "type": "3K · Clutch 1v3", "kills": 3, "debut": 115.0, "fin": 120.0}]
    assert cv.analyser(match(), MOI, CALLOUTS)["highlights"] == []  # rien de spécial dans la partie de base


def test_cotes_et_prolongation():
    assert cv.cote("Red", 0) == "attaque" and cv.cote("Red", 12) == "défense" and cv.cote("Blue", 12) == "attaque"
    assert cv.cote("Red", 24) != cv.cote("Red", 25)
    mi = cv.mi_temps("Swiftplay")  # 4 rounds par mi-temps, jusqu'au 9e
    assert [cv.cote("Red", n, mi) for n in (3, 4, 8)] == ["attaque", "défense", "défense"] and cv.type_achat(800, 4, mi) == "pistolet"
    assert cv.mi_temps("Competitive") == 12


def test_carte_des_morts():
    tampon = io.BytesIO()
    Image.new("RGB", (512, 512), "gray").save(tampon, "PNG")
    info = {"xMultiplier": 0.0001, "xScalarToAdd": 0.5, "yMultiplier": -0.0001, "yScalarToAdd": 0.5}
    png = cv.carte_png(cv.analyser(match(), MOI, CALLOUTS), tampon.getvalue(), info)
    img = Image.open(io.BytesIO(png))
    assert img.size == (1024, 1024)
    x, y = cv.vers_image({"x": 100, "y": 100}, info, 1024)  # ma 1re mort : point rouge
    r, g, b = img.getpixel((int(x) + 6, int(y)))
    assert r > 200 and g < 150


def test_debut_de_la_video():
    attendu = time.mktime(time.strptime("2026-12-06 21:14:03", "%Y-%m-%d %H:%M:%S"))
    assert cv.debut_video("2026-12-06 21-14-03.mkv", 0, 0) == attendu  # OBS
    assert cv.debut_video("VALORANT 2026.12.06 - 21.14.03.02.DVR.mp4", 0, 0) == attendu  # ShadowPlay
    assert cv.debut_video("partie.mp4", 5_000_000, 1000) == 4000  # sinon : fin du fichier moins la durée
    mort = {"temps_match": 120.0}
    assert cv.instant(mort, 1000, 1030, decalage=2) == 92


@pytest.fixture
def video(tmp_path):
    f = tmp_path / "2026-12-06 21-14-03.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=20:size=640x360:rate=30",
                    "-f", "lavfi", "-i", "sine=duration=20", "-shortest", str(f)], check=True)
    return f


def test_images_et_clip(video, tmp_path):
    assert abs(cv.duree(video) - 20) < 0.5
    jpg = cv.image(video, 12)
    assert jpg and jpg[:2] == b"\xff\xd8"
    sortie = tmp_path / "mort.mp4"
    cv.clip(video, 12, sortie)
    assert 9 < cv.duree(sortie) < 11
