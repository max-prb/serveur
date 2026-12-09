"""Tests des lumières RGB : python3 -m pytest -q dashboard/test_rgb.py"""
import rgb

LISTE = """0: ASUS ROG STRIX B550-F GAMING (WI-FI)
  Type:           Motherboard
  Description:    ASUS Aura USB Device
  Modes: [Direct] Off Static Breathing 'Spectrum Cycle' Rainbow
  Zones: Mainboard 'Addressable 1' 'Addressable 2'
  LEDs: 'Mainboard LED 0' 'Mainboard LED 1'

1: NVIDIA GeForce RTX 3080
  Type:           GPU
  Modes: Off [Static] Breathing Rainbow
  Zones: GPU

2: Corsair Commander Core
  Type:           Cooler
  Modes: [Direct] 'Spectrum Wave'
  Zones: 'Fan 1' 'Fan 2' Pump

3: Kingston Fury DDR4
  Type:           DRAM
  Modes: [Direct] Static Rainbow
  Zones: 'DRAM 1'
"""


def test_lecture_et_groupes():
    a = rgb.lire_liste(LISTE)
    assert [x["type"] for x in a] == ["Motherboard", "GPU", "Cooler", "DRAM"]
    assert a[0]["zones"] == ["Mainboard", "Addressable 1", "Addressable 2"] and "Spectrum Cycle" in a[0]["modes"] and "Direct" in a[0]["modes"]
    g = rgb.resume(a)
    assert g["carte-graphique"] == ["NVIDIA GeForce RTX 3080"] and g["ventilateurs"][-1] == "Corsair Commander Core"
    assert g["carte-mere"] == ["ASUS ROG STRIX B550-F GAMING (WI-FI) (Mainboard)"]  # les prises ARGB vont aux ventilateurs
    assert "ASUS ROG STRIX B550-F GAMING (WI-FI) (Addressable 1)" in g["ventilateurs"]


def test_commande():
    a = rgb.lire_liste(LISTE)
    etat = {g: {"allume": True, "couleur": "FF8800"} for g in rgb.GROUPES}
    etat["carte-mere"]["allume"] = False
    c = " ".join(rgb.commande(a, etat))
    # carte mère : prise par prise (la carte éteinte, ses ventilateurs allumés) ; la mémoire n'est pas touchée
    assert "-d 0 -z 0 -m Static -c 000000" in c and "-d 0 -z 1 -m Static -c FF8800" in c and "-d 0 -z 2 -m Static -c FF8800" in c
    assert "-d 1 -m Static -c FF8800" in c and "-d 2 -m Direct -c FF8800" in c and "-d 3" not in c


def test_refus(tmp_path, monkeypatch):
    monkeypatch.setattr(rgb, "DOSSIER", tmp_path)
    monkeypatch.setattr(rgb, "ETAT", tmp_path / "rgb.json")
    for argv in (["appliquer", "clavier", "on", "FFFFFF"], ["appliquer", "tout", "on", "rouge"], ["supprimer"], ["appliquer", "tout", "on", "FFFFFF; rm"]):
        try:
            rgb.principal(argv)
            assert False, argv
        except SystemExit as e:
            assert "refusé" in str(e)
    lances = []
    monkeypatch.setattr(rgb, "detecter", lambda: rgb.lire_liste(LISTE))
    monkeypatch.setattr(rgb, "openrgb", lambda *a: lances.append(a) or type("R", (), {"returncode": 0})())
    rgb.principal(["restaurer"])
    assert lances == []  # jamais réglé dans le tableau de bord : les lumières restent comme elles sont
    rgb.principal(["appliquer", "carte-graphique", "off", "00ff00"])
    assert rgb.lire_etat()["carte-graphique"] == {"allume": False, "couleur": "00FF00"} and "-c" in lances[-1]
    rgb.principal(["appliquer", "tout", "off", "000000"])
    assert not any(rgb.lire_etat()[g]["allume"] for g in rgb.GROUPES) and rgb.lire_etat()["carte-graphique"]["couleur"] == "00FF00"
