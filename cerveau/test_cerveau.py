"""Tests du 2e cerveau, avec un faux modèle à la place d'Ollama : python3 -m pytest -q cerveau/"""
import datetime
import json
import sqlite3

import pytest

import cerveau


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = tmp_path / "cerveau"
    for d in ("boite", "sources", *cerveau.CATEGORIES):
        (v / d).mkdir(parents=True)
    monkeypatch.setattr(cerveau, "CERVEAU", v)
    monkeypatch.setattr(cerveau, "ETAT", v / ".etat.json")
    monkeypatch.setattr(cerveau, "ANNA_BDD", tmp_path / "historique.db")
    return v


def faux_modele(monkeypatch, pages):
    vus = []

    def llm(messages, json_attendu=False):
        vus.append(messages[-1]["content"])
        return json.dumps({"pages": pages})
    monkeypatch.setattr(cerveau, "llm", llm)
    return vus


def test_boite_rangee_puis_archivee(vault, monkeypatch):
    faux_modele(monkeypatch, [
        {"chemin": "personnes/jonathan", "titre": "Jonathan", "resume": "Ingénieur, travaille sur [[projets/lifebot]]", "ajout": "- Ingénieur"},
        {"chemin": "../../etc/passwd", "ajout": "pirate"},          # hors des dossiers prévus : ignoré
        {"chemin": "projets/Lifebot!", "ajout": "- nom invalide"},  # majuscule et ponctuation : ignoré
    ])
    (vault / "boite" / "chatgpt.md").write_text("Jonathan est ingénieur.")
    bilan, erreurs = cerveau.nuit(datetime.date(2026, 12, 8))  # un mardi : pas de ménage
    assert erreurs == [] and bilan == ["chatgpt.md : 1 pages"]
    assert not (vault / "boite" / "chatgpt.md").exists() and (vault / "sources" / "2026-12-08-chatgpt.md").exists()
    page = (vault / "personnes" / "jonathan.md").read_text()
    assert page.startswith("# Jonathan") and "## 2026-12-08 · [[sources/2026-12-08-chatgpt]]\n- Ingénieur" in page
    assert cerveau.lire_index() == {"personnes/jonathan": "Ingénieur, travaille sur [[projets/lifebot]]"}
    assert not list(vault.glob("**/passwd*")) and not (vault / "projets" / "Lifebot!.md").exists()
    assert "rangement de la nuit" in cerveau.git("log", "--oneline").stdout


def test_json_invalide_garde_la_source_pour_demain(vault, monkeypatch):
    monkeypatch.setattr(cerveau, "llm", lambda *a, **k: "pas du json")
    (vault / "boite" / "note.md").write_text("texte")
    _, erreurs = cerveau.nuit(datetime.date(2026, 12, 8))
    assert len(erreurs) == 1 and (vault / "boite" / "note.md").exists()
    assert "retenté demain" in (vault / "journal.md").read_text()


def test_conversations_anna_seulement_les_nouveaux_messages(vault, monkeypatch):
    db = sqlite3.connect(cerveau.ANNA_BDD)
    db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, titre TEXT, messages TEXT, maj REAL, bureau TEXT)")
    msgs = [{"role": "user", "content": "Je bosse sur Lifebot"}, {"role": "assistant", "content": "Super"}]
    db.execute("INSERT INTO conversations VALUES ('a', 'Lifebot', ?, 0, '')", (json.dumps(msgs),))
    db.commit()
    vus = faux_modele(monkeypatch, [{"chemin": "projets/lifebot", "titre": "Lifebot", "resume": "Projet", "ajout": "- En cours"}])
    cerveau.nuit(datetime.date(2026, 12, 8))
    assert "Utilisateur : Je bosse sur Lifebot\nAnna : Super" in vus[0]

    msgs += [{"role": "tool", "content": "sortie d'outil"}, {"role": "user", "content": "Jonathan m'aide"}]
    db.execute("UPDATE conversations SET messages=?", (json.dumps(msgs),))
    db.commit()
    cerveau.nuit(datetime.date(2026, 12, 9))
    assert "Jonathan m'aide" in vus[1] and "Lifebot\nAnna" not in vus[1] and "sortie d'outil" not in vus[1]
    cerveau.nuit(datetime.date(2026, 12, 10))
    assert len(vus) == 2  # rien de nouveau : le modèle n'est pas rappelé


def test_menage_refuse_une_page_trop_raccourcie(vault, monkeypatch):
    longue = "# Lifebot\n" + "- un fait\n" * 400
    (vault / "projets" / "lifebot.md").write_text(longue)
    monkeypatch.setattr(cerveau, "llm", lambda *a, **k: "# Lifebot\n- tout a disparu")
    assert cerveau.menage() == [] and (vault / "projets" / "lifebot.md").read_text() == longue
    monkeypatch.setattr(cerveau, "llm", lambda *a, **k: "# Lifebot\n" + "- fait resserré\n" * 200)
    assert cerveau.menage() == ["projets/lifebot.md"]


def test_chercher_sans_accents_et_par_nom_de_page(vault):
    (vault / "personnes" / "jonathan.md").write_text("# Jonathan\n- Ingénieur sur [[projets/lifebot]]")
    (vault / "projets" / "lifebot.md").write_text("# Lifebot\n- Robot")
    (vault / "projets" / "autre.md").write_text("# Autre\n- rien")
    trouves = [c for c, _ in cerveau.chercher("Qui est l'ingenieur Jonathan ?")]
    assert trouves[0] == "personnes/jonathan" and "projets/autre" not in trouves
    assert cerveau.extraits("xyzzy") == "Rien dans le cerveau sur ce sujet."


def test_boite_rien_ecrase_et_pas_de_binaire(vault, monkeypatch):
    faux_modele(monkeypatch, [])
    for nom, contenu in (("note.md", b"premier"), ("note.txt", b"second"), ("scan.pdf", b"%PDF\0\1")):
        (vault / "boite" / nom).write_bytes(contenu)
    _, erreurs = cerveau.nuit(datetime.date(2026, 12, 8))
    assert {f.read_text() for f in (vault / "sources").iterdir()} == {"premier", "second"}
    assert len(erreurs) == 1 and (vault / "boite" / "scan.pdf").exists()  # le PDF n'est pas envoyé au modèle, ni renommé


def test_source_retentee_sans_doublon(vault, monkeypatch):
    reponses = [json.dumps({"pages": [{"chemin": "projets/lifebot", "ajout": "- un fait"}]}), "coupé"] * 2
    monkeypatch.setattr(cerveau, "llm", lambda *a, **k: reponses.pop(0))
    (vault / "boite" / "long.md").write_text("a" * (cerveau.MORCEAU + 1))  # lu en 2 fois, la 2e rate
    for jour in (8, 9):
        assert len(cerveau.nuit(datetime.date(2026, 12, jour))[1]) == 1
    assert not (vault / "projets" / "lifebot.md").exists()
