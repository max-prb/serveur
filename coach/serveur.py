"""Coach Valorant : appli à part d'Anna. Analyse chaque partie terminée (données de Riot via HenrikDev), écrit un rapport
avec le modèle d'Ollama, l'envoie sur le téléphone (ntfy), et commente la vidéo des morts avec un modèle vision.
Analyse APRÈS la partie uniquement : aucune aide pendant le jeu (règles de Riot).
Même mot de passe que le tableau de bord. Lancer : python serveur.py (port 8002)."""
import base64
import hmac
import io
import json
import logging
import os
import re
import threading
import time
import urllib.parse
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

import analyse as cv

ICI = Path(__file__).resolve().parent
DONNEES = Path(os.environ.get("COACH_DONNEES", Path.home() / ".local" / "share" / "coach-valorant"))
CONF_HOMELAB = Path.home() / ".config" / "homelab"
OLLAMA = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
MODELE = os.environ.get("COACH_MODELE", "")
MODELE_VISION = os.environ.get("COACH_VISION", "qwen2.5vl:7b")
TABLEAU = os.environ.get("COACH_TABLEAU", "")      # ex. http://127.0.0.1:8080 ; vide = pas de mot de passe (essais en local)
CONNEXION = os.environ.get("COACH_CONNEXION", "")  # page de connexion du tableau de bord, vue depuis tes appareils
ADRESSE = os.environ.get("COACH_ADRESSE", "")      # adresse de cette appli vue du téléphone, pour le lien des notifications
GARDER = "10m"
SANS_CACHE = {"Cache-Control": "no-cache"}
MODES_ANALYSES = {"competitive", "unrated", "premier", "swiftplay"}  # pas le deathmatch : rien à coacher sur l'économie
RE_MATCH = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
VERROU = threading.Lock()  # une analyse à la fois (elles se partagent les cartes graphiques)
CONSIGNE_COACH = (
    "Tu es un coach Valorant exigeant mais bienveillant. À partir des FAITS ci-dessous (données officielles de la partie) "
    "et seulement d'eux, sans rien inventer, écris en français un rapport court (250 mots max), en texte simple :\n"
    "1. Résumé : 2 phrases.\n2. Points forts : 2 ou 3, chiffrés.\n"
    "3. Erreurs à corriger : les 3 plus coûteuses, chacune avec les rounds concernés et un conseil concret "
    "(placement, échange avec un coéquipier, timing, utilitaires).\n4. Économie : achats bien ou mal synchronisés avec l'équipe.\n"
    "5. Pour la prochaine partie : UN exercice ou objectif précis.\nTutoie le joueur.")

app = FastAPI(title="Coach Valorant")


# ---------- Réglages : Riot ID et région dans reglages.json, clé HenrikDev à part (lisible par ce compte seul) ----------
def reglages():
    f = DONNEES / "reglages.json"
    r = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return {"riot_id": r.get("riot_id", ""), "region": r.get("region", "eu")}


def cle_henrik():
    f = DONNEES / "cle-henrikdev"
    return f.read_text().strip() if f.exists() else ""


def riot():
    r = reglages()
    nom, _, tag = r["riot_id"].partition("#")
    if not nom.strip() or not tag.strip():
        raise RuntimeError("Riot ID non configuré (format Pseudo#TAG) : bouton Réglages du coach.")
    return r["region"], nom.strip(), tag.strip()


def henrik(chemin, **params):
    cle = cle_henrik()
    if not cle:
        raise RuntimeError("Clé HenrikDev manquante : bouton Réglages du coach.")
    r = httpx.get(f"https://api.henrikdev.xyz/valorant/{chemin}", params=params, headers={"Authorization": cle}, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"HenrikDev a refusé ({r.status_code}) : {r.text[:200]}")
    return r.json()["data"]


# ---------- Stats sur plusieurs parties (pour Anna) ----------
def resume_stats(rang, matchs):
    pct = lambda a, b: f"{100 * a / b:.0f} %" if b else "?"
    cur = (rang or {}).get("current") or {}
    pic = (rang or {}).get("peak") or {}
    lignes = [f"Rang : {(cur.get('tier') or {}).get('name', '?')} ({cur.get('rr', '?')} RR)"
              + (f", meilleur rang : {(pic.get('tier') or {}).get('name')}" if pic else "")]
    tot = dict(v=0, k=0, d=0, a=0, tete=0, tirs=0, degats=0, rounds=0)
    groupes = {"agent": {}, "carte": {}}
    detail = []
    for m in matchs:
        s, meta = m["stats"], m["meta"]
        equipe = (s.get("team") or "").lower()
        nous = m["teams"].get(equipe, 0)
        eux = sum(v for k, v in m["teams"].items() if k != equipe)
        res = "V" if nous > eux else "D" if nous < eux else "N"
        tirs = sum(s["shots"].values())
        rounds = max(1, nous + eux)
        for cle, val in dict(v=res == "V", k=s["kills"], d=s["deaths"], a=s["assists"], tete=s["shots"]["head"], tirs=tirs,
                              degats=s["damage"]["made"], rounds=rounds).items():
            tot[cle] += val
        for g, nom in (("agent", s["character"]["name"]), ("carte", meta["map"]["name"])):
            x = groupes[g].setdefault(nom, [0, 0, 0, 0])  # parties, victoires, kills, morts
            x[0] += 1; x[1] += res == "V"; x[2] += s["kills"]; x[3] += s["deaths"]
        detail.append(f"- {meta['started_at'][:10]} {meta['map']['name']} {s['character']['name']} : {res} {nous}-{eux}, "
                      f"{s['kills']}/{s['deaths']}/{s['assists']}, HS {pct(s['shots']['head'], tirs)}, {s['damage']['made'] / rounds:.0f} dégâts/round")
    n = len(matchs)
    if not n:
        return lignes[0] + "\nAucune partie trouvée."
    lignes.append(f"Sur {n} parties : {pct(tot['v'], n)} de victoires, K/D {tot['k'] / max(1, tot['d']):.2f}, "
                  f"HS {pct(tot['tete'], tot['tirs'])}, {tot['degats'] / tot['rounds']:.0f} dégâts/round")
    for g, titre in (("agent", "Par agent"), ("carte", "Par carte")):
        lignes.append(f"{titre} : " + ", ".join(f"{nom} {x[0]} p. ({pct(x[1], x[0])} V, K/D {x[2] / max(1, x[3]):.2f})"
                                               for nom, x in sorted(groupes[g].items(), key=lambda i: -i[1][0])))
    return "\n".join(lignes + ["Parties (récentes d'abord) :"] + detail)


def stats(nombre=10):
    region, nom, tag = riot()
    q = urllib.parse.quote
    n = max(1, min(20, nombre))
    base = f"{region}/{q(nom)}/{q(tag)}"
    rang = henrik(f"v3/mmr/{region}/pc/{q(nom)}/{q(tag)}")
    matchs = henrik(f"v1/stored-matches/{base}", mode="competitive", size=n) or henrik(f"v1/stored-matches/{base}", size=n)
    return resume_stats(rang, matchs)


# ---------- Analyse d'une partie ----------
def dossier_partie(mid):
    if not RE_MATCH.fullmatch(mid):
        raise HTTPException(404)
    return DONNEES / mid


def cartes_valorant():
    """Repères (callouts) et calage des minimaps, publiés par valorant-api.com ; gardés en cache."""
    f = DONNEES / "cartes.json"
    if not f.exists() or time.time() - f.stat().st_mtime > 7 * 86400:
        DONNEES.mkdir(parents=True, exist_ok=True)
        try:
            d = httpx.get("https://valorant-api.com/v1/maps", params={"language": "fr-FR"}, timeout=30).json()["data"]
            f.write_text(json.dumps(d), encoding="utf-8")
        except Exception as e:
            if not f.exists():
                logging.warning("Cartes Valorant indisponibles : %s", e)
                return {}
    cartes = {}
    for m in json.loads(f.read_text(encoding="utf-8")):
        cartes[m["displayName"].lower()] = m
        cartes[m["mapUrl"].rsplit("/", 1)[-1].lower()] = m  # nom interne (Ascent, Duality…)
    return cartes


def minimap(carte):
    f = DONNEES / "minimaps" / f"{carte['uuid']}.png"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(httpx.get(carte["displayIcon"], timeout=30).content)
    return f.read_bytes()


def ollama_texte(modele, messages, longueur=900, garder=GARDER):
    """Réponse complète (sans flux) d'un modèle Ollama, réflexion désactivée si le modèle en a une."""
    if not modele:
        raise RuntimeError("Aucun modèle choisi pour le coach (COACH_MODELE) : relance coach/install.sh.")
    corps = {"model": modele, "stream": False, "keep_alive": garder, "messages": messages,
             "options": {"temperature": 0.4, "num_ctx": 8192, "num_predict": longueur}}
    caps = httpx.post(f"{OLLAMA}/api/show", json={"model": modele}, timeout=30).json().get("capabilities", [])
    if "thinking" in caps:
        corps["think"] = False
    r = httpx.post(f"{OLLAMA}/api/chat", json=corps, timeout=900)
    if r.status_code != 200:
        raise RuntimeError(f"Ollama : {r.text[:300]}")
    texte = r.json()["message"]["content"]
    texte = re.sub(r"<think>.*?</think>", "", texte, flags=re.S)
    return re.sub(r"^\s*\[\w+\]\s*", "", texte).strip()  # balise d'émotion éventuelle en tête


def lire_rapport(mid):
    f = dossier_partie(mid) / "rapport.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def ecrire_rapport(r):
    d = dossier_partie(r["analyse"]["match"])
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "rapport.json.tmp"
    tmp.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    tmp.replace(d / "rapport.json")


def lien(mid=""):
    return f"{ADRESSE.rstrip('/')}/#{mid}" if ADRESSE else ""


def notifier(texte, image=None, titre="Coach Valorant", lien=""):
    """Notification sur le téléphone, avec l'appli ntfy et le même sujet secret que les alertes du serveur."""
    f = CONF_HOMELAB / "reglages.json"
    sujet = json.loads(f.read_text(encoding="utf-8")).get("ntfy") if f.exists() else None
    if not sujet:
        return False
    url = f"{os.environ.get('COACH_NTFY', 'https://ntfy.sh')}/{sujet}"
    h = {"Title": titre, "Tags": "video_game", **({"Click": lien} if lien else {})}
    try:
        httpx.post(url, content=texte[:3900].encode(), headers=h, timeout=20)
        if image:
            httpx.put(url, content=image, headers={**h, "Filename": "carte.jpg"}, timeout=60)
        return True
    except httpx.HTTPError as e:
        logging.warning("Notification impossible : %s", e)
        return False


def analyser_match(match):
    """Statistiques, rapport écrit par le modèle, carte des morts. Gardé dans <données>/<partie>/."""
    region, nom, tag = riot()
    moi = next((p for p in match["players"]["all_players"] if p["name"].lower() == nom.lower() and p["tag"].lower() == tag.lower()), None)
    if not moi:
        raise RuntimeError("Tu n'es pas dans cette partie (vérifie ton Riot ID dans les réglages du coach).")
    carte = cartes_valorant().get(match["metadata"]["map"].lower())
    a = cv.analyser(match, moi["puuid"], (carte or {}).get("callouts") or [])
    faits = cv.resume_texte(a)
    texte = ollama_texte(MODELE, [{"role": "system", "content": CONSIGNE_COACH}, {"role": "user", "content": "FAITS :\n" + faits}])
    d = dossier_partie(a["match"])
    d.mkdir(parents=True, exist_ok=True)
    if carte and carte.get("xMultiplier"):
        try:
            (d / "carte.png").write_bytes(cv.carte_png(a, minimap(carte), carte))
        except Exception as e:
            logging.warning("Carte des morts impossible : %s", e)
    r = {"analyse": a, "faits": faits, "texte": texte, "cree": time.time(), "video": None}
    ecrire_rapport(r)
    return r


def jpeg_leger(png):
    from PIL import Image
    tampon = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").resize((768, 768)).save(tampon, "JPEG", quality=82)
    return tampon.getvalue()


def derniere_partie():
    region, nom, tag = riot()
    q = urllib.parse.quote
    matchs = henrik(f"v3/matches/{region}/{q(nom)}/{q(tag)}", size=3)
    return next((m for m in matchs if (m["metadata"].get("mode") or "").lower() in MODES_ANALYSES), None)


def analyser_et_notifier(match):
    with VERROU:
        r = analyser_match(match)
    a = r["analyse"]
    carte = dossier_partie(a["match"]) / "carte.png"
    titre = f"{'Victoire' if a['victoire'] else 'Défaite'} {a['score'][0]}-{a['score'][1]} sur {a['carte']} ({a['agent']})"
    notifier(f"{titre}\n\n{r['texte']}", jpeg_leger(carte.read_bytes()) if carte.exists() else None, lien=lien(a["match"]))
    return r


def surveiller():
    """Toutes les 5 minutes : une nouvelle partie terminée ? → analyse et notification. La première fois, retient
    seulement la dernière partie (pas d'avalanche de rapports sur les anciennes)."""
    vu = DONNEES / "derniere.txt"
    while True:
        try:
            if reglages()["riot_id"] and cle_henrik() and MODELE:
                m = derniere_partie()
                if m and (not vu.exists() or vu.read_text().strip() != m["metadata"]["matchid"]):
                    premiere_fois = not vu.exists()
                    DONNEES.mkdir(parents=True, exist_ok=True)
                    vu.write_text(m["metadata"]["matchid"])
                    if not premiere_fois:
                        analyser_et_notifier(m)
        except Exception as e:
            logging.warning("Coach Valorant : %s", e)
        time.sleep(300)


def rapport_derniere():
    """Texte du rapport de la dernière partie (calculé s'il n'existe pas encore) : ce qu'Anna lit."""
    m = derniere_partie()
    if not m:
        return "Aucune partie compétitive, non classée, Premier ou Swiftplay récente."
    r = lire_rapport(m["metadata"]["matchid"])
    if not r:
        with VERROU:
            r = analyser_match(m)
    video = (r.get("video") or {}).get("bilan")
    return (f"Rapport du coach (page : {lien(m['metadata']['matchid']) or 'Coach Valorant'}) :\n{r['texte']}\n\nFaits :\n{r['faits']}"
            + (f"\n\nBilan de la vidéo :\n{video}" if video else ""))


# ---------- Vidéo : clips des morts et analyse des images par un modèle vision ----------
def modele_present(modele):
    noms = [m["name"] for m in httpx.get(f"{OLLAMA}/api/tags", timeout=10).json().get("models", [])]
    return modele in noms or f"{modele}:latest" in noms


def analyse_video(mid, video, nom, fin_ms, decalage=0.0):
    with VERROU:
        r = lire_rapport(mid)
        a = r["analyse"]
        d = dossier_partie(mid)
        etat = r["video"] = {"nom": nom, "fin": fin_ms, "decalage": decalage, "etat": "découpage des morts", "morts": [], "bilan": None}
        ecrire_rapport(r)
        try:
            longueur = cv.duree(video)
            debut = cv.debut_video(nom, fin_ms, longueur)
            etat["debut"] = debut
            for i, m in enumerate(a["morts"]):
                t = cv.instant(m, a["debut"], debut, decalage)
                info = {"round": m["round"], "lieu": m["lieu"], "t": round(t, 1), "clip": None, "images": [], "commentaire": None}
                if 2 < t < longueur:
                    cv.clip(video, t, d / f"mort-{i}.mp4")
                    info["clip"] = f"mort-{i}.mp4"
                    for j, avant in enumerate((4, 2.5, 1, 0.3)):
                        jpg = cv.image(video, t - avant, 768)
                        if jpg:
                            (d / f"mort-{i}-{j}.jpg").write_bytes(jpg)
                            info["images"].append(f"mort-{i}-{j}.jpg")
                etat["morts"].append(info)
            if not any(x["clip"] for x in etat["morts"]):
                etat["etat"] = "aucune mort dans la vidéo : vérifie que c'est la bonne partie, ou règle le décalage"
                return ecrire_rapport(r)
            httpx.post(f"{OLLAMA}/api/generate", json={"model": MODELE, "keep_alive": 0}, timeout=60)  # place au modèle vision
            if not modele_present(MODELE_VISION):
                etat["etat"] = f"téléchargement du modèle vision {MODELE_VISION} (~6 Go, une seule fois)"
                ecrire_rapport(r)
                httpx.post(f"{OLLAMA}/api/pull", json={"model": MODELE_VISION, "stream": False}, timeout=7200)
            faites = 0
            for info, m in zip(etat["morts"], a["morts"]):
                if not info["images"]:
                    continue
                etat["etat"] = f"analyse des images ({faites + 1}/{sum(1 for x in etat['morts'] if x['images'])})"
                ecrire_rapport(r)
                images = [base64.b64encode((d / f).read_bytes()).decode() for f in info["images"]]
                contexte = (f"round {m['round']} ({m['cote']}, {m['achat']}), tué par {m['tueur']} ({m['arme']}) à {m['lieu']}, "
                            + ("seul, aucun coéquipier proche" if m["isolee"] else f"{m['coequipiers_vivants']} coéquipiers en vie")
                            + (", première mort du round" if m["premiere"] else ""))
                info["commentaire"] = ollama_texte(MODELE_VISION, [{"role": "user", "images": images, "content":
                    "Voici 4 images d'une partie Valorant de ce joueur, prises 4 s, 2,5 s, 1 s et juste avant sa mort "
                    f"({contexte}). En 2 ou 3 phrases concrètes, en français : où est son viseur (hauteur de tête, sur l'angle d'où vient "
                    "l'ennemi ?), sa position (à découvert, exposé à plusieurs angles, trop avancé ?), son mouvement (court en tirant, recharge ?), "
                    "et ce qu'il aurait dû faire. Si les images ne permettent pas de juger, dis-le simplement."}], longueur=250, garder="2m")
                faites += 1
            httpx.post(f"{OLLAMA}/api/generate", json={"model": MODELE_VISION, "keep_alive": 0}, timeout=60)
            etat["etat"] = "bilan"
            ecrire_rapport(r)
            notes = "\n".join(f"- Round {x['round']} à {x['lieu']} : {x['commentaire']}" for x in etat["morts"] if x["commentaire"])
            etat["bilan"] = ollama_texte(MODELE, [{"role": "system", "content": "Tu es un coach Valorant. En français, 150 mots max, "
                "en t'appuyant seulement sur les notes : les 3 habitudes qui reviennent dans ses morts (visée, placement, mouvement) et "
                "un conseil concret pour chacune. Si les notes se contredisent ou sont vagues, dis-le. Tutoie-le."},
                {"role": "user", "content": f"Notes sur les images avant chaque mort :\n{notes}\n\nFaits de la partie :\n{r['faits']}"}], longueur=500)
            etat["etat"] = "terminé"
            ecrire_rapport(r)
            notifier(f"Vidéo analysée ({a['carte']}, {a['agent']}) :\n\n{etat['bilan']}", lien=lien(mid))
        except Exception as e:
            logging.exception("Analyse vidéo")
            etat["etat"] = f"erreur : {e}"
            ecrire_rapport(r)


# ---------- Accès : mot de passe du tableau de bord, ou clé locale (Anna, sur ce serveur) ----------
SESSIONS: dict[str, float] = {}  # cookie -> fin de validité


def cle_locale_ok(requete):
    f = CONF_HOMELAB / "cle-locale"
    cle = requete.headers.get("authorization", "").removeprefix("Bearer ")
    # tailscale serve arrive aussi de 127.0.0.1 : c'est la clé, pas l'adresse, qui protège
    return bool(cle) and requete.client and requete.client.host == "127.0.0.1" and f.exists() \
        and hmac.compare_digest(cle.encode(), f.read_text().strip().encode())


@app.middleware("http")
async def mot_de_passe(requete: Request, suite):
    # Une autre page (même une autre appli du serveur, sur un autre port) ne peut rien modifier ici
    origine = requete.headers.get("origin")
    if origine and requete.method not in ("GET", "HEAD") and \
            urllib.parse.urlsplit(origine).netloc not in (requete.headers.get("host"), requete.headers.get("x-forwarded-host")):
        return JSONResponse({"detail": "Requête venue d'une autre page : refusée."}, 403)
    if TABLEAU and not cle_locale_ok(requete):
        cookie = requete.headers.get("cookie", "")
        if SESSIONS.get(cookie, 0) < time.time():
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    ok = (await client.get(f"{TABLEAU}/api/auth", headers={"Cookie": cookie})).status_code == 204
            except httpx.HTTPError:
                ok = False
            if not ok:
                if requete.url.path.startswith("/api/"):
                    return JSONResponse({"detail": "Connecte-toi d'abord au tableau de bord."}, 401)
                local = requete.url.hostname in ("localhost", "127.0.0.1")
                return RedirectResponse("http://localhost:8080/login" if local or not CONNEXION else CONNEXION, 303)
            SESSIONS[cookie] = time.time() + 600  # revérifié toutes les 10 min
    return await suite(requete)


# ---------- Pages et API ----------
@app.get("/")
@app.get("/valorant")
def page():
    return FileResponse(ICI / "index.html", headers=SANS_CACHE)


class Reglages(BaseModel):
    riot_id: str = ""
    region: str = "eu"
    cle: str = ""


@app.get("/api/reglages")
def lire_reglages():
    return reglages() | {"cle": bool(cle_henrik()), "modele": MODELE}


@app.post("/api/reglages")
def ecrire_reglages(r: Reglages):
    if r.riot_id.strip() and not re.fullmatch(r"[^#]{1,32}#[^#]{1,8}", r.riot_id.strip()):
        raise HTTPException(400, "Riot ID au format Pseudo#TAG")
    if r.region not in {"eu", "na", "ap", "kr", "latam", "br"}:
        raise HTTPException(400, "Région inconnue")
    DONNEES.mkdir(parents=True, exist_ok=True)
    (DONNEES / "reglages.json").write_text(json.dumps({"riot_id": r.riot_id.strip(), "region": r.region}), encoding="utf-8")
    if r.cle.strip():
        f = DONNEES / "cle-henrikdev"
        f.touch(mode=0o600)
        f.chmod(0o600)
        f.write_text(r.cle.strip())
    return lire_reglages()


@app.get("/api/valorant/parties")
def parties():
    out = []
    for f in DONNEES.glob("*/rapport.json") if DONNEES.exists() else []:
        r = json.loads(f.read_text(encoding="utf-8"))
        a = r["analyse"]
        out.append({k: a[k] for k in ("match", "carte", "agent", "mode", "score", "victoire", "kda", "debut")}
                   | {"video": (r.get("video") or {}).get("etat")})
    return sorted(out, key=lambda x: -x["debut"])


@app.get("/api/valorant/parties/{mid}")
def partie(mid: str):
    r = lire_rapport(mid)
    if not r:
        raise HTTPException(404)
    return r


def en_400(fn, *args):
    try:
        return fn(*args)
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@app.post("/api/valorant/analyser")
def analyser():
    """Bouton « Analyser ma dernière partie » (sans attendre la vérification des 5 minutes)."""
    m = en_400(derniere_partie)
    if not m:
        raise HTTPException(404, "Aucune partie compétitive, non classée, Premier ou Swiftplay récente.")
    return {"match": en_400(analyser_et_notifier, m)["analyse"]["match"]}


@app.get("/api/texte/derniere")
def texte_derniere():
    """Pour Anna : le rapport de la dernière partie, en texte."""
    return {"texte": en_400(rapport_derniere)}


@app.get("/api/texte/stats")
def texte_stats(nombre: int = 10):
    """Pour Anna : rang et stats des dernières parties, en texte."""
    return {"texte": en_400(stats, nombre)}


@app.get("/valorant/fichiers/{mid}/{nom}")
def fichier(mid: str, nom: str):
    if not re.fullmatch(r"carte\.png|mort-\d+\.mp4|mort-\d+-\d\.jpg", nom) or not (dossier_partie(mid) / nom).exists():
        raise HTTPException(404)
    return FileResponse(dossier_partie(mid) / nom)


def video_de(mid):
    return next((f for f in (DONNEES / "videos").glob(f"{mid}.*")), None) if (DONNEES / "videos").exists() else None


@app.put("/api/valorant/{mid}/video")
async def envoyer_video(mid: str, nom: str, fin: int, requete: Request):
    """La vidéo arrive en flux (plusieurs Go) : écrite sur le disque au fur et à mesure, jamais en mémoire.
    Une seule vidéo est gardée à la fois (les clips des morts restent) : le disque ne se remplit pas."""
    if not lire_rapport(mid):
        raise HTTPException(404, "Analyse d'abord cette partie.")
    ext = Path(nom).suffix.lower()
    if ext not in {".mp4", ".mkv", ".mov", ".webm"}:
        raise HTTPException(400, "Envoie une vidéo MP4, MKV, MOV ou WEBM.")
    dossier = DONNEES / "videos"
    dossier.mkdir(parents=True, exist_ok=True)
    for ancienne in dossier.iterdir():
        ancienne.unlink()
    chemin = dossier / f"{mid}{ext}"
    with open(chemin, "wb") as f:
        async for morceau in requete.stream():
            f.write(morceau)
    threading.Thread(target=analyse_video, args=(mid, chemin, Path(nom).name, fin), daemon=True).start()
    return {"ok": True}


class Decalage(BaseModel):
    secondes: float


@app.get("/api/valorant/{mid}/apercu")
def apercu(mid: str, decalage: float = 0.0, mort: int = 0):
    """Image de la vidéo au moment calculé d'une mort : sert à régler le décalage d'horloge."""
    r, video = lire_rapport(mid), video_de(mid)
    if not r or not video or not r.get("video") or mort >= len(r["analyse"]["morts"]):
        raise HTTPException(404, "Pas de vidéo pour cette partie.")
    t = cv.instant(r["analyse"]["morts"][mort], r["analyse"]["debut"], r["video"]["debut"], decalage)
    jpg = cv.image(video, t)
    if not jpg:
        raise HTTPException(404, "Ce moment n'est pas dans la vidéo.")
    return Response(jpg, media_type="image/jpeg")


@app.post("/api/valorant/{mid}/video/relancer")
def relancer_video(mid: str, d: Decalage):
    r, video = lire_rapport(mid), video_de(mid)
    if not r or not video or not r.get("video"):
        raise HTTPException(404, "La vidéo n'est plus sur le serveur : renvoie-la.")
    threading.Thread(target=analyse_video, args=(mid, video, r["video"]["nom"], r["video"]["fin"], d.secondes), daemon=True).start()
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    threading.Thread(target=surveiller, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("COACH_PORT", "8002")))
