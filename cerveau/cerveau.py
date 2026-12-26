"""Le 2e cerveau : un wiki en fichiers Markdown (dossier ~/cerveau, ouvert dans Obsidian) tenu à jour par le modèle d'Anna.
Commandes :
  python3 cerveau.py nuit               range la boîte de dépôt et les conversations d'Anna du jour ; le dimanche, fait aussi le ménage
  python3 cerveau.py menage             resserre les longues pages (doublons, contradictions)
  python3 cerveau.py chercher QUESTION  extraits des pages les plus proches (sans IA, c'est ce qu'utilise Anna)
  python3 cerveau.py demander QUESTION  réponse du modèle, avec les pages citées
Aucune dépendance : seulement Python, Ollama et git."""
import datetime
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unicodedata
import urllib.request
from pathlib import Path

CERVEAU = Path(os.environ.get("CERVEAU", Path.home() / "cerveau"))
ANNA_BDD = Path(os.environ.get("CERVEAU_ANNA", Path.home() / "anna" / "historique.db"))
OLLAMA = os.environ.get("CERVEAU_OLLAMA", "http://127.0.0.1:11434")
try:  # lancé à la main : le modèle choisi dans les réglages d'Anna
    _anna = json.loads((ANNA_BDD.parent / "config.json").read_text(encoding="utf-8")).get("modele")
except (OSError, ValueError):
    _anna = None
MODELE = os.environ.get("CERVEAU_MODELE") or _anna or "orcarouter/Qwen3.8-27B-Uncensored:iq4_xs"
CATEGORIES = {"moi": "Moi", "projets": "Projets", "personnes": "Personnes", "sujets": "Sujets",
              "activites": "Activités", "comparaisons": "Comparaisons"}
CHEMIN_OK = re.compile(r"^(%s)/[a-z0-9][a-z0-9-]{0,60}\.md$" % "|".join(CATEGORIES))
LIGNE_INDEX = re.compile(r"^- \[\[([^\]]+)\]\] — (.*)$")
MORCEAU = 20000  # caractères d'une source envoyés en une fois au modèle
ETAT = CERVEAU / ".etat.json"


# ---------- Modèle ----------
def llm(messages, json_attendu=False):
    corps = {"model": MODELE, "messages": messages, "stream": False, "think": False, "options": {"num_ctx": 32768, "temperature": 0.2}}
    if json_attendu:
        corps["format"] = "json"
    req = urllib.request.Request(f"{OLLAMA}/api/chat", json.dumps(corps).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.load(r)["message"]["content"]


# ---------- Index : une ligne par page, « - [[chemin]] — résumé » ----------
def lire_index():
    f = CERVEAU / "index.md"
    lignes = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
    return {m[1]: m[2] for l in lignes if (m := LIGNE_INDEX.match(l))}


def ecrire_index(resumes):
    for p in CERVEAU.glob("*/*.md"):  # une page créée à la main dans Obsidian entre aussi dans l'index
        chemin = p.relative_to(CERVEAU).with_suffix("").as_posix()
        if p.parent.name in CATEGORIES:
            resumes.setdefault(chemin, "")
    texte = ["# Index", "", "Toutes les pages du cerveau, mises à jour chaque nuit.", ""]
    for cat, titre in CATEGORIES.items():
        pages = sorted(c for c in resumes if c.startswith(cat + "/") and (CERVEAU / f"{c}.md").exists())
        if pages:
            texte += [f"## {titre}", *(f"- [[{c}]] — {resumes[c]}" for c in pages), ""]
    (CERVEAU / "index.md").write_text("\n".join(texte), encoding="utf-8")


# ---------- Rangement d'une source ----------
CONSIGNE = """Tu tiens à jour un wiki personnel sur l'utilisateur (son « 2e cerveau »).
Lis la source et garde seulement ce qui est durable et utile plus tard : qui il est, ses préférences et sa façon de travailler,
ses projets (but, état, décisions), les personnes qu'il connaît (lien avec lui, ce qu'elles font), les sujets qui l'intéressent,
ce qu'il a fait (activités), les comparaisons qu'il a faites. Ignore les banalités, les essais et le bavardage.
Ne note jamais de mot de passe, de clé, de code d'accès, ni de numéro de carte.

Pages existantes (chemin — résumé) :
{index}

Réponds en JSON : {{"pages": [{{"chemin": "personnes/jonathan", "titre": "Jonathan", "resume": "une ligne", "ajout": "- fait 1\\n- fait 2"}}]}}
- chemin : une page existante si elle correspond, sinon une nouvelle, dans {categories}, nom en minuscules sans accents avec des tirets.
- Le profil de l'utilisateur va dans moi/profil, ses préférences de travail dans moi/preferences.
- ajout : seulement les faits NOUVEAUX par rapport au résumé de la page, en puces courtes, en français, avec la date si elle est connue.
- Relie les pages entre elles avec [[chemin]] (ex. « travaille avec [[personnes/jonathan]] sur [[projets/lifebot]] »).
- Rien d'utile : {{"pages": []}}"""


def ranger(texte, origine, jour):
    """Ajoute à chaque page concernée les faits nouveaux tirés du texte. Renvoie le nombre de pages touchées.
    Lève une exception si le modèle ne répond pas en JSON valide (la source sera retentée la nuit suivante)."""
    resumes, ajouts = lire_index(), []
    for debut in range(0, len(texte), MORCEAU):
        index = "\n".join(f"{c} — {r}" for c, r in sorted(resumes.items())) or "(aucune)"
        rep = json.loads(llm([{"role": "system", "content": CONSIGNE.format(index=index, categories=", ".join(CATEGORIES))},
                              {"role": "user", "content": f"Source : {origine} ({jour})\n\n{texte[debut:debut + MORCEAU]}"}], True))
        for p in rep.get("pages", []):
            chemin = str(p.get("chemin", "")).strip().removesuffix(".md")
            ajout = str(p.get("ajout", "")).strip()
            if not CHEMIN_OK.match(chemin + ".md") or not ajout:  # le modèle écrit des fichiers : rien hors des dossiers prévus
                continue
            resumes[chemin] = " ".join(str(p.get("resume") or resumes.get(chemin, "")).split())[:200]
            ajouts.append((chemin, p.get("titre"), ajout))
    for chemin, titre, ajout in ajouts:  # écrit seulement quand toute la source est lue : une source retentée ne laisse pas de doublons
        f = CERVEAU / f"{chemin}.md"
        if not f.exists():
            f.write_text(f"# {str(titre or chemin.split('/')[1]).strip()[:80]}\n", encoding="utf-8")
        with f.open("a", encoding="utf-8") as sortie:
            sortie.write(f"\n## {jour} · {origine}\n{ajout}\n")
    ecrire_index(resumes)
    return len({c for c, _, _ in ajouts})


def conversations_anna(deja):
    """Nouveaux messages des conversations d'Anna depuis la dernière fois : [(id, titre, nb_messages, texte)]."""
    if not ANNA_BDD.exists():
        return []
    db = sqlite3.connect(f"file:{ANNA_BDD}?mode=ro", uri=True)  # lecture seule : on ne touche jamais à la base d'Anna
    try:
        lignes = db.execute("SELECT id, titre, messages FROM conversations").fetchall()
    finally:
        db.close()
    sortie = []
    for cid, titre, brut in lignes:
        messages = json.loads(brut or "[]")
        nouveaux = messages[deja.get(cid, 0):]
        texte = "\n".join(f"{'Utilisateur' if m['role'] == 'user' else 'Anna'} : {m['content']}" for m in nouveaux
                          if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip())
        if texte:
            sortie.append((cid, titre or "sans titre", len(messages), texte))
        elif len(messages) != deja.get(cid, 0):
            deja[cid] = len(messages)  # seulement des outils ou des images : rien à lire, mais on avance
    return sortie


def git(*args):
    return subprocess.run(["git", "-C", str(CERVEAU), *args], capture_output=True, text=True)


def sauver_version(message):
    """Chaque passage est une version git : un mauvais rangement s'annule avec git revert."""
    if not (CERVEAU / ".git").exists():
        git("init", "-q")
    git("add", "-A")
    git("-c", "user.name=cerveau", "-c", "user.email=cerveau@localhost", "commit", "-q", "-m", message)


def nuit(aujourdhui=None):
    aujourdhui = aujourdhui or datetime.date.today()
    jour = aujourdhui.isoformat()
    sauver_version(f"{jour} : modifications à la main")  # garde ce que tu as changé dans Obsidian avant que le modèle écrive
    etat = json.loads(ETAT.read_text()) if ETAT.exists() else {"conversations": {}}
    bilan, erreurs = [], []

    for f in sorted((CERVEAU / "boite").glob("*")):
        if not f.is_file() or f.name.startswith("."):
            continue
        source, i = f"{jour}-{f.stem}", 1
        while (CERVEAU / "sources" / f"{source}.md").exists():  # note.md et note.txt le même jour : la 2e n'écrase pas la 1re
            source, i = f"{jour}-{f.stem}-{i + 1}", i + 1
        try:
            brut = f.read_bytes()
            if b"\0" in brut:
                raise ValueError("pas un fichier texte (PDF, image ?) : dépose plutôt le texte")
            n = ranger(brut.decode("utf-8", errors="replace"), f"[[sources/{source}]]", jour)
        except Exception as e:
            erreurs.append(f"{f.name} : {e}")
            continue
        (CERVEAU / "sources").mkdir(exist_ok=True)
        shutil.move(f, CERVEAU / "sources" / f"{source}.md")  # la source brute reste, citée par les pages
        bilan.append(f"{f.name} : {n} pages")

    deja = etat["conversations"]
    for cid, titre, total, texte in conversations_anna(deja):
        try:
            n = ranger(texte, f"conversation avec Anna « {titre[:60]} »", jour)
        except Exception as e:
            erreurs.append(f"conversation {titre} : {e}")
            continue
        deja[cid] = total
        bilan.append(f"conversation « {titre} » : {n} pages")

    ETAT.write_text(json.dumps(etat))
    journal = CERVEAU / "journal.md"
    with journal.open("a", encoding="utf-8") as j:
        j.write(f"\n## {jour}\n" + "".join(f"- {b}\n" for b in bilan or ["rien de nouveau"])
                + "".join(f"- erreur, retenté demain : {e}\n" for e in erreurs))
    sauver_version(f"{jour} : rangement de la nuit")
    if aujourdhui.weekday() == 6:
        menage()
    return bilan, erreurs


MENAGE = """Voici une page du wiki personnel de l'utilisateur, remplie au fil des jours. Réécris-la plus courte et claire :
fusionne les doublons ; si deux faits se contredisent, garde le plus récent et dis ce qui a changé ; garde tous les faits,
les dates utiles et les liens [[...]] ; regroupe par thème avec des titres « ## ». Commence par la ligne « # titre ».
Réponds seulement avec la page en Markdown."""


def menage():
    """Le dimanche : resserre les pages devenues longues. Refuse une réécriture qui perdrait trop de texte."""
    faites = []
    for f in sorted(CERVEAU.glob("*/*.md")):
        if f.parent.name not in CATEGORIES:
            continue
        ancien = f.read_text(encoding="utf-8")
        if len(ancien) < 3000:
            continue
        try:
            nouveau = llm([{"role": "system", "content": MENAGE}, {"role": "user", "content": ancien}]).strip()
        except Exception:
            continue
        if nouveau.startswith("# ") and len(nouveau) >= 0.4 * len(ancien):
            f.write_text(nouveau + "\n", encoding="utf-8")
            faites.append(f.relative_to(CERVEAU).as_posix())
    ecrire_index(lire_index())
    sauver_version(f"{datetime.date.today()} : ménage ({len(faites)} pages)")
    return faites


# ---------- Recherche ----------
def mots(texte):
    sans_accents = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    return [m for m in re.findall(r"[a-z0-9]+", sans_accents) if len(m) >= 3]


def chercher(question, nombre=5):
    """Les pages qui contiennent le plus de mots de la question (le nom de la page compte triple)."""
    cherches = set(mots(question))
    notes = []
    for f in CERVEAU.glob("**/*.md"):
        if ".git" in f.parts or f.name in ("journal.md",):
            continue
        texte = f.read_text(encoding="utf-8", errors="replace")
        contenu, nom = mots(texte), mots(f.stem)
        score = sum(contenu.count(m) for m in cherches) + 3 * sum(m in nom for m in cherches)
        if score:
            notes.append((score, f.relative_to(CERVEAU).with_suffix("").as_posix(), texte))
    notes.sort(key=lambda n: -n[0])
    return [(chemin, texte[:2500]) for _, chemin, texte in notes[:nombre]]


def extraits(question):
    trouves = chercher(question)
    if not trouves:
        return "Rien dans le cerveau sur ce sujet."
    return "\n\n".join(f"=== [[{c}]] ===\n{t}" for c, t in trouves)


def demander(question):
    return llm([{"role": "system", "content": "Réponds à la question avec seulement ces pages du 2e cerveau de l'utilisateur. "
                 "Si elles ne suffisent pas, dis-le. Termine par « Sources : » et les [[pages]] utilisées."},
                {"role": "user", "content": f"{extraits(question)}\n\nQuestion : {question}"}])


if __name__ == "__main__":
    commande, reste = (sys.argv[1] if len(sys.argv) > 1 else ""), " ".join(sys.argv[2:])
    if commande == "nuit":
        b, e = nuit()
        print("\n".join(b + [f"Erreur : {x}" for x in e]) or "Rien de nouveau.")
    elif commande == "menage":
        print("Pages resserrées :", ", ".join(menage()) or "aucune")
    elif commande == "chercher" and reste:
        print(extraits(reste))
    elif commande == "demander" and reste:
        print(demander(reste))
    else:
        print(__doc__)
        sys.exit(1)
