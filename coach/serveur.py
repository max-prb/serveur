"""Coach Valorant : appli à part d'Anna. Analyse chaque partie terminée (données de Riot via HenrikDev), écrit un rapport
avec le modèle d'Ollama, l'envoie sur le téléphone (ntfy), et commente la vidéo des morts avec un modèle vision.
Analyse APRÈS la partie uniquement : aucune aide pendant le jeu (règles de Riot).
Même mot de passe que le tableau de bord. Lancer : python serveur.py (port 8002)."""
import base64
import datetime
import hmac
import io
import json
import logging
import os
import re
import shutil
import threading
import time
import urllib.parse
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

import analyse as cv
import progres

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
LIBRE_MIN = 10 * 1024**3  # place gardée libre sur le disque pendant l'envoi d'une vidéo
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
    return {"riot_id": r.get("riot_id", ""), "region": r.get("region", "eu")} | {n: r.get(n, True) for n in NOTIFS}


NOTIFS = ("notif_partie", "notif_session", "notif_semaine")  # notifications coupables dans les réglages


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
    try:
        r = httpx.get(f"https://api.henrikdev.xyz/valorant/{chemin}", params=params, headers={"Authorization": cle}, timeout=20)
    except httpx.HTTPError as e:
        raise RuntimeError(f"HenrikDev injoignable : {e}")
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


# ---------- Historique de toutes tes parties, comme un tracker ----------
RANGS = ["Non classé", "", ""] + [f"{r} {i}" for r in ("Fer", "Bronze", "Argent", "Or", "Platine", "Diamant", "Ascendant", "Immortel")
                                  for i in (1, 2, 3)] + ["Radiant"]
VERROU_HISTO = threading.Lock()
PAGE = 25


def mode_normal(mode):
    return re.sub(r"[^a-z]", "", (mode or "").lower())  # « Team Deathmatch » → teamdeathmatch


def resume_partie(m):
    """Une partie de l'historique HenrikDev (stored-matches) en une ligne compacte."""
    s, meta = m["stats"], m["meta"]
    equipe = (s.get("team") or "").lower()
    teams = m.get("teams") or {}
    nous = teams.get(equipe)
    eux = sum(v or 0 for k, v in teams.items() if k != equipe) if nous is not None else None
    debut = datetime.datetime.fromisoformat(meta["started_at"].replace("Z", "+00:00")).timestamp()
    return {"id": meta["id"], "debut": debut, "mode": mode_normal(meta.get("mode")), "carte": meta["map"]["name"],
            "agent": s["character"]["name"], "acte": (meta.get("season") or {}).get("short") or "", "rang": s.get("tier") or 0,
            "victoire": None if nous is None or nous == eux else nous > eux, "score": [nous, eux] if nous is not None else None,
            "rounds": (nous + eux) or None if nous is not None else None, "k": s["kills"], "d": s["deaths"], "a": s["assists"],
            "tete": s["shots"]["head"], "corps": s["shots"]["body"], "jambes": s["shots"]["leg"],
            "degats": s["damage"]["made"], "recus": s["damage"].get("received") or 0, "points": s.get("score") or 0}


def historique():
    f = DONNEES / "historique.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"parties": {}, "rang": None, "maj": 0, "complet": False}


def synchroniser(tout=False):
    """Récupère tes parties chez HenrikDev. Sans `tout` : seulement les nouvelles (1 ou 2 requêtes).
    Avec : remonte tout ton historique, page par page (30 requêtes par minute au plus avec une clé de base)."""
    with VERROU_HISTO:
        region, nom, tag = riot()
        q = urllib.parse.quote
        h = historique()
        page = 1
        while True:
            try:
                lot = henrik(f"v1/stored-matches/{region}/{q(nom)}/{q(tag)}", page=page, size=PAGE) or []
            except RuntimeError:
                if page == 1:
                    raise
                break
            nouvelles = 0
            for m in lot:
                try:
                    r = resume_partie(m)
                except (KeyError, TypeError, ValueError):
                    continue  # partie incomplète chez HenrikDev
                nouvelles += r["id"] not in h["parties"]
                h["parties"][r["id"]] = r
            if len(lot) < PAGE or (not tout and nouvelles < len(lot)):
                h["complet"] = h["complet"] or tout or len(lot) < PAGE
                break
            page += 1
            time.sleep(2.5)
        try:
            h["rang"] = henrik(f"v3/mmr/{region}/pc/{q(nom)}/{q(tag)}")
            h.setdefault("rr", {}).update({str(x.get("match_id") or x["date_raw"]): {
                "date": x["date_raw"], "elo": x["elo"], "rang": x.get("currenttierpatched"), "rr": x.get("ranking_in_tier"),
                "delta": x.get("mmr_change_to_last_game") or 0, "match": x.get("match_id"), "carte": (x.get("map") or {}).get("name")}
                for x in henrik(f"v1/mmr-history/{region}/{q(nom)}/{q(tag)}") or []})
        except (RuntimeError, KeyError, TypeError) as e:
            logging.warning("Rang indisponible : %s", e)
        h["maj"] = time.time()
        DONNEES.mkdir(parents=True, exist_ok=True)
        tmp = DONNEES / "historique.json.tmp"
        tmp.write_text(json.dumps(h, ensure_ascii=False), encoding="utf-8")
        tmp.replace(DONNEES / "historique.json")
    completer_details(h)
    return h


DETAILS_MAX = 40   # parties récentes gardées en détail (morts, kills, économie) pour les cartes, les duels et les progrès
PAR_PASSAGE = 10   # parties détaillées par synchronisation : reste sous la limite de HenrikDev


def completer_details(h):
    """Télécharge le détail des parties récentes qui ne l'ont pas encore (une requête chacune)."""
    deja = {f.stem for f in (DONNEES / "details").glob("*.json")} if (DONNEES / "details").exists() else set()
    recentes = sorted((p for p in h["parties"].values() if p["mode"] in MODES_ANALYSES), key=lambda p: -p["debut"])[:DETAILS_MAX]
    for p in [p for p in recentes if p["id"] not in deja][:PAR_PASSAGE]:
        try:
            ecrire_details(analyse_complete(henrik(f"v2/match/{p['id']}")))
        except (RuntimeError, KeyError, TypeError, StopIteration, ZeroDivisionError) as e:
            logging.warning("Détail de la partie %s impossible : %s", p["id"], e)
        time.sleep(2.5)


def ecrire_details(a):
    d = DONNEES / "details"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{a['match']}.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")


def lire_details(periode="tout", mode="", agent="", carte=""):
    """Parties détaillées, avec les mêmes filtres que les stats."""
    dossier = DONNEES / "details"
    tout = [json.loads(f.read_text(encoding="utf-8")) for f in dossier.glob("*.json")] if dossier.exists() else []
    actes = {i: p["acte"] for i, p in historique()["parties"].items()}
    lignes = [{"id": a["match"], "debut": a["debut"], "mode": mode_normal(a["mode"]), "agent": a["agent"], "carte": a["carte"],
               "acte": actes.get(a["match"], "")} for a in tout]
    gardees = {p["id"] for p in filtrer(lignes, periode, mode, agent, carte)}
    return [a for a in tout if a["match"] in gardees]


def filtrer(parties, periode="30j", mode="", agent="", carte="", maintenant=None):
    parties = sorted(parties, key=lambda p: -p["debut"])
    jours = {"7j": 7, "30j": 30, "90j": 90}.get(periode)
    acte = parties[0]["acte"] if periode == "acte" and parties else None
    maintenant = maintenant or time.time()
    return [p for p in parties if (not jours or maintenant - jours * 86400 <= p["debut"] < maintenant) and (acte is None or p["acte"] == acte)
            and (not mode or p["mode"] == mode) and (not agent or p["agent"] == agent) and (not carte or p["carte"] == carte)]


def agreger(liste):
    """Les chiffres d'un tracker pour un groupe de parties."""
    pct = lambda a, b: round(100 * a / b, 1) if b else None
    somme = lambda cle, l=liste: sum(p[cle] for p in l)
    v, d = sum(p["victoire"] is True for p in liste), sum(p["victoire"] is False for p in liste)
    tirs = somme("tete") + somme("corps") + somme("jambes")
    avec_rounds = [p for p in liste if p["rounds"]]  # pas le deathmatch : pas de rounds
    rounds = somme("rounds", avec_rounds)
    k, m, a = somme("k"), somme("d"), somme("a")
    return {"parties": len(liste), "victoires": v, "defaites": d, "pct_victoires": pct(v, v + d), "kills": k, "morts": m, "assists": a,
            "kd": round(k / max(1, m), 2), "kda": round((k + a) / max(1, m), 2), "hs": pct(somme("tete"), tirs),
            "corps": pct(somme("corps"), tirs), "jambes": pct(somme("jambes"), tirs),
            "adr": round(somme("degats", avec_rounds) / rounds) if rounds else None,
            "acs": round(somme("points", avec_rounds) / rounds) if rounds else None,
            "dd": round((somme("degats", avec_rounds) - somme("recus", avec_rounds)) / rounds) if rounds else None,
            "kills_partie": round(k / len(liste), 1) if liste else None}


def tableau_stats(parties, **filtres):
    l = filtrer(parties, **filtres)

    def par(cle):
        groupes = {}
        for p in l:
            groupes.setdefault(p[cle], []).append(p)
        return sorted(({"nom": nom, **agreger(g)} for nom, g in groupes.items()), key=lambda x: -x["parties"])

    # sur une longue période, une partie par jour fait une courbe illisible : on regroupe par semaine (lundi)
    semaine = filtres.get("periode") in ("90j", "acte", "tout")
    jours = {}
    for p in l:
        t = p["debut"] - (time.localtime(p["debut"]).tm_wday * 86400 if semaine else 0)
        jours.setdefault(time.strftime("%Y-%m-%d", time.localtime(t)), []).append(p)
    avec_rounds = [p for p in l if p["rounds"]]  # records sans le deathmatch : pas comparable
    meilleure = lambda cle: max(avec_rounds, key=lambda p: p[cle] / p["rounds"] if cle == "points" else p[cle], default=None)
    return {"total": agreger(l), "par_agent": par("agent"), "par_carte": par("carte"), "par_mode": par("mode"),
            "pas": "semaine" if semaine else "jour", "evolution": [{"jour": j, **agreger(g)} for j, g in sorted(jours.items())],
            "records": {"kills": meilleure("k"), "acs": meilleure("points"), "degats": meilleure("degats")}}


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
        f.write_bytes(httpx.get(carte["displayIcon"], timeout=30).raise_for_status().content)  # une page d'erreur ne doit pas être gardée comme image
    return f.read_bytes()


def ollama_texte(modele, messages, longueur=900, garder=GARDER):
    """Réponse complète (sans flux) d'un modèle Ollama, réflexion désactivée si le modèle en a une."""
    if not modele:
        raise RuntimeError("Aucun modèle choisi pour le coach (COACH_MODELE) : relance coach/install.sh.")
    corps = {"model": modele, "stream": False, "keep_alive": garder, "messages": messages,
             "options": {"temperature": 0.4, "num_ctx": 8192, "num_predict": longueur}}
    try:
        caps = httpx.post(f"{OLLAMA}/api/show", json={"model": modele}, timeout=30).json().get("capabilities", [])
        if "thinking" in caps:
            corps["think"] = False
        r = httpx.post(f"{OLLAMA}/api/chat", json=corps, timeout=900)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Ollama ne répond pas (service arrêté ?) : {e}")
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


def analyse_complete(match):
    """Tous les calculs d'une partie (sans le rapport écrit)."""
    region, nom, tag = riot()
    moi = next((p for p in match["players"]["all_players"] if p["name"].lower() == nom.lower() and p["tag"].lower() == tag.lower()), None)
    if not moi:
        raise RuntimeError("Tu n'es pas dans cette partie (vérifie ton Riot ID dans les réglages du coach).")
    carte = cartes_valorant().get(match["metadata"]["map"].lower())
    return cv.analyser(match, moi["puuid"], (carte or {}).get("callouts") or [])


def analyser_match(match):
    """Statistiques, rapport écrit par le modèle, carte des morts. Gardé dans <données>/<partie>/."""
    a = analyse_complete(match)
    ecrire_details(a)
    carte = cartes_valorant().get(a["carte"].lower())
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


def analyser_et_notifier(match, prevenir=True):
    with VERROU:
        r = analyser_match(match)
    a = r["analyse"]
    if not prevenir or not reglages()["notif_partie"]:
        return r
    carte = dossier_partie(a["match"]) / "carte.png"
    titre = f"{'Victoire' if a['victoire'] else 'Défaite'} {a['score'][0]}-{a['score'][1]} sur {a['carte']} ({a['agent']})"
    notifier(f"{titre}\n\n{r['texte']}", jpeg_leger(carte.read_bytes()) if carte.exists() else None, lien=lien(a["match"]))
    return r


def surveiller():
    """Toutes les 5 minutes : une nouvelle partie terminée ? → analyse et notification. La première fois, retient
    seulement la dernière partie (pas d'avalanche de rapports sur les anciennes)."""
    pret = lambda: reglages()["riot_id"] and cle_henrik()
    while True:  # chaque étape à part : une analyse ratée n'empêche pas les bilans
        en_fond(lambda: pret() and synchroniser(tout=not historique()["complet"]))  # la 1re fois : tout ton historique
        en_fond(lambda: pret() and MODELE and analyser_nouvelle())
        en_fond(prevenir_fin_de_session)
        en_fond(bilan_du_lundi)
        time.sleep(300)


def analyser_nouvelle():
    vu = DONNEES / "derniere.txt"
    m = derniere_partie()
    if m and (not vu.exists() or vu.read_text().strip() != m["metadata"]["matchid"]):
        if vu.exists():
            analyser_et_notifier(m)  # ratée (Ollama arrêté…) : la partie n'est pas marquée vue, elle est retentée 5 minutes après
        DONNEES.mkdir(parents=True, exist_ok=True)
        vu.write_text(m["metadata"]["matchid"])


def prevenir_fin_de_session():
    """Une soirée de jeu est finie (90 min sans nouvelle partie) : son bilan arrive sur le téléphone, une seule fois."""
    h = historique()
    s = progres.sessions(h["parties"].values())
    if not s or not progres.session_terminee(s[-1]):
        return
    vu = DONNEES / "derniere-session.txt"
    deja = vu.read_text().strip() if vu.exists() else None
    vu.write_text(s[-1][-1]["id"])
    if deja is not None and deja != s[-1][-1]["id"] and len(s[-1]) >= 2:  # la 1re fois : pas de bilan sur une vieille session
        b = progres.bilan_session(s[-1], list((h.get("rr") or {}).values()))
        if reglages()["notif_session"]:
            notifier(b["texte"], titre="Bilan de ta session", lien=lien("progres"))


def texte_semaine(maintenant=None):
    """Bilan de la semaine passée (lundi → dimanche) : chiffres, objectif atteint ou pas, nouvel objectif."""
    maintenant = maintenant or time.time()
    lt = time.localtime(maintenant)
    lundi = maintenant - (lt.tm_wday * 86400 + lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec)
    parties = list(historique()["parties"].values())
    semaine = agreger(filtrer(parties, "7j", maintenant=lundi))
    avant = agreger(filtrer(parties, "7j", maintenant=lundi - 7 * 86400))
    tous = json.loads((DONNEES / "objectifs.json").read_text(encoding="utf-8")) if (DONNEES / "objectifs.json").exists() else {}
    ancien = tous.get(time.strftime("%G-W%V", time.localtime(lundi - 86400)))
    details = lire_details()
    suivi = progres.suivi(ancien, [a for a in details if ancien["depuis"] <= a["debut"] < lundi]) if ancien else None
    nouveau, _ = objectif_semaine(details)
    return progres.texte_semaine(semaine, avant, ancien, suivi, nouveau)


def bilan_du_lundi():
    """Le lundi, une fois : le bilan de la semaine sur le téléphone."""
    if time.localtime().tm_wday != 0:
        return
    vu, semaine = DONNEES / "derniere-semaine.txt", time.strftime("%G-W%V")
    if vu.exists() and vu.read_text().strip() == semaine:
        return
    DONNEES.mkdir(parents=True, exist_ok=True)
    vu.write_text(semaine)
    if reglages()["notif_semaine"] and historique()["parties"]:
        notifier(texte_semaine(), titre="Ta semaine sur Valorant", lien=lien("progres"))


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
            etat["highlights"] = []
            for i, h in enumerate(a.get("highlights") or []):
                t = cv.instant({"temps_match": h["fin"]}, a["debut"], debut, decalage)
                info = {**h, "clip": None}
                if 2 < t < longueur:
                    cv.clip(video, t, d / f"highlight-{i}.mp4", avant=min(40, h["fin"] - h["debut"] + 5), apres=3)
                    info["clip"] = f"highlight-{i}.mp4"
                etat["highlights"].append(info)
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
            if reglages()["notif_partie"]:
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
            SESSIONS[cookie] = time.time() + 60  # revérifié chaque minute : « Se déconnecter » du tableau de bord ferme aussi le coach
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
    notif_partie: bool = True
    notif_session: bool = True
    notif_semaine: bool = True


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
    (DONNEES / "reglages.json").write_text(json.dumps({"riot_id": r.riot_id.strip(), "region": r.region} | {n: getattr(r, n) for n in NOTIFS}), encoding="utf-8")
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


def filtres(periode="30j", mode="", agent="", carte=""):
    return {"periode": periode, "mode": mode, "agent": agent, "carte": carte}


@app.get("/api/stats")
def api_stats(periode: str = "30j", mode: str = "", agent: str = "", carte: str = ""):
    h = historique()
    parties = list(h["parties"].values())
    jours = {"7j": 7, "30j": 30, "90j": 90}.get(periode)
    avant = None
    if jours:
        avant = agreger(filtrer(parties, periode, mode, agent, carte, maintenant=time.time() - jours * 86400))
    return tableau_stats(parties, **filtres(periode, mode, agent, carte)) | {"avant": avant,
        "agents": progres.roles_et_choix(filtrer(parties, **filtres(periode, mode, agent, carte)), cv.ROLES),
        "rang": h["rang"], "maj": h["maj"], "complet": h["complet"], "en_cours": VERROU_HISTO.locked(),
        "choix": {"modes": sorted({p["mode"] for p in parties}), "agents": sorted({p["agent"] for p in parties}),
                  "cartes": sorted({p["carte"] for p in parties})}}


def objectif_semaine(details):
    """L'objectif est choisi au premier passage de la semaine, puis ne bouge plus jusqu'à lundi."""
    f = DONNEES / "objectifs.json"
    tous = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    semaine = time.strftime("%G-W%V")
    if semaine not in tous:
        debut_semaine = time.time() - (time.localtime().tm_wday * 86400 + time.localtime().tm_hour * 3600 + time.localtime().tm_min * 60)
        avant = sorted((a for a in details if a["debut"] < debut_semaine), key=lambda a: -a["debut"])[:20]
        o = progres.choisir_objectif(avant)
        if not o:
            return None, semaine
        tous[semaine] = o | {"semaine": semaine, "depuis": debut_semaine}
        DONNEES.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(tous, ensure_ascii=False), encoding="utf-8")
    return tous[semaine], semaine


@app.get("/api/progres")
def api_progres():
    """Objectif de la semaine, entraînement, comparaison avec ton niveau, courbe de RR, dernières sessions."""
    details = lire_details()
    recents = sorted(details, key=lambda a: -a["debut"])[:20]
    o, semaine = objectif_semaine(details)
    h = historique()
    rr = sorted((h.get("rr") or {}).values(), key=lambda x: x["date"])
    s = progres.sessions(h["parties"].values())
    return {"objectif": o, "suivi": progres.suivi(o, [a for a in details if a["debut"] >= o["depuis"]]) if o else None,
            "entrainement": progres.entrainement(recents, progres.economie(recents)), "comparaison": progres.comparaison(recents),
            "base": len(recents), "rr": rr, "sessions": [progres.bilan_session(x, rr) for x in reversed(s[-5:])]} | forme_et_prediction()


def forme_et_prediction():
    f = progres.phases(historique()["parties"].values())
    return {"phases": f, "prediction": progres.prediction(f, ressenti()) if f else None}


# ---------- Discussion avec le coach : ton ressenti compte pour les exercices et pour la prédiction ----------
def lire_json(nom, defaut):
    f = DONNEES / nom
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else defaut


def ecrire_json(nom, valeur):
    DONNEES.mkdir(parents=True, exist_ok=True)
    (DONNEES / nom).write_text(json.dumps(valeur, ensure_ascii=False), encoding="utf-8")


def ressenti():
    """Ton dernier ressenti s'il date de moins de 3 jours (après, il ne dit plus grand-chose)."""
    r = lire_json("ressentis.json", [])
    return r[-1] if r and time.time() - r[-1]["date"] < 3 * 86400 else None


CONSIGNE_DISCUSSION = (
    "Tu es le coach Valorant personnel du joueur. Tu parles français, tu le tutoies, tu es chaleureux et concret, réponses courtes "
    "(120 mots max sauf s'il demande plus). Tu tiens compte de son ressenti autant que de ses chiffres. Règle principale, selon "
    "l'INTENSITÉ indiquée : « douce » (stagnation, régression ou moral bas) = 1 ou 2 petites choses simples et faciles à réussir, "
    "pour solidifier les bases et ne pas le dégoûter, et rassure-le : stagner fait partie de la progression ; « normale » = un "
    "exercice précis ; « ambitieuse » (il progresse et se sent bien) = des objectifs plus poussés et chiffrés. Si sa confiance est "
    "très haute après une série de victoires, rappelle-lui de garder ses bases. Ne donne jamais d'aide pendant une partie en cours "
    "(règles de Riot) : seulement de l'entraînement et des conseils entre les parties. N'invente aucun chiffre : utilise seulement "
    "ceux de la SITUATION.")


def situation(r):
    """Ce que le coach sait de toi, en texte, pour le modèle."""
    f = progres.phases(historique()["parties"].values())
    details = sorted(lire_details(), key=lambda a: -a["debut"])[:20]
    l = []
    if f:
        p = progres.prediction(f, r)
        l += [f"Phase actuelle : {f['etat']} depuis {f['depuis']} parties (forme {f['score']} sur une échelle de -1 à 1).", *f["raisons"],
              f"Prédiction des 10 prochaines parties : progression {p['probas']['progression']} %, stagnation {p['probas']['stagnation']} %, "
              f"régression {p['probas']['régression']} %.", *p["raisons"]]
    else:
        l.append("Pas encore assez de parties pour situer sa progression.")
    if r:
        l.append(f"Son ressenti : moral {r.get('moral') or '?'}/5, confiance {r.get('confiance') or '?'}/5.")
    retards = [m for m in progres.comparaison(details) if (m.get("ecart") or 0) < 0]
    l += [f"Point faible : {m['nom']} {m['moi']}{m['suffixe']} contre {m['niveau']}{m['suffixe']} pour son niveau." for m in retards[:3]]
    o = objectif_semaine(lire_details())[0]
    if o:
        l.append(f"Objectif de la semaine : {o['nom']} {'au moins' if o['haut'] else 'au plus'} {o['cible']}{o['suffixe']}.")
    inten = progres.intensite(f["etat"] if f else "stagnation", (r or {}).get("moral"))
    return "\n".join(l), inten


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    moral: int | None = Field(None, ge=1, le=5)
    confiance: int | None = Field(None, ge=1, le=5)


@app.get("/api/discussion")
def lire_discussion():
    return {"messages": lire_json("discussion.json", [])[-40:], "ressenti": ressenti()}


@app.post("/api/discussion")
def discuter(m: Message):
    if m.moral or m.confiance:
        r = lire_json("ressentis.json", [])
        dernier = ressenti() or {}
        r.append({"date": time.time(), "moral": m.moral or dernier.get("moral"), "confiance": m.confiance or dernier.get("confiance")})
        ecrire_json("ressentis.json", r[-200:])
    texte, inten = situation(ressenti())
    histo = lire_json("discussion.json", [])
    messages = [{"role": "system", "content": CONSIGNE_DISCUSSION},
                {"role": "system", "content": f"SITUATION (calculée par le coach) :\n{texte}\nINTENSITÉ : {inten}"},
                *({"role": x["role"], "content": x["texte"]} for x in histo[-12:]), {"role": "user", "content": m.message.strip()}]
    reponse = en_400(ollama_texte, MODELE, messages, 600)
    histo += [{"role": "user", "texte": m.message.strip(), "date": time.time()},
              {"role": "assistant", "texte": reponse, "date": time.time(), "intensite": inten}]
    ecrire_json("discussion.json", histo[-200:])
    return {"reponse": reponse, "intensite": inten}


@app.delete("/api/discussion")
def effacer_discussion():
    ecrire_json("discussion.json", [])
    return {"ok": True}


@app.get("/api/analyse")
def api_analyse(periode: str = "30j", mode: str = "", agent: str = "", carte: str = ""):
    """Économie, duels et comparaison avec ton niveau, sur les parties détaillées de la période."""
    d = lire_details(periode, mode, agent, carte)
    return {"parties": len(d), "economie": progres.economie(d), "duels": progres.duels(d), "comparaison": progres.comparaison(d),
            "ouvertures": progres.ouvertures(d), "competences": progres.competences(d)}


@app.get("/api/cartes")
def api_cartes(periode: str = "30j", mode: str = "", agent: str = "", carte: str = "", cote: str = ""):
    """Par carte : nombre de parties détaillées, et les endroits où tu meurs et tues le plus."""
    out = {}
    for a in lire_details(periode, mode, agent, carte):
        c = out.setdefault(a["carte"], {"nom": a["carte"], "parties": 0, "morts": {}, "kills": {}})
        c["parties"] += 1
        for quoi in ("morts", "kills"):
            for e in a[quoi]:
                if not cote or e.get("cote") == cote:
                    c[quoi][e["lieu"]] = c[quoi].get(e["lieu"], 0) + 1
    top = lambda d: sorted(({"lieu": k, "n": v} for k, v in d.items()), key=lambda x: -x["n"])[:6]
    return sorted(({**c, "morts": top(c["morts"]), "kills": top(c["kills"]), "total_morts": sum(c["morts"].values()),
                    "total_kills": sum(c["kills"].values())} for c in out.values()), key=lambda c: -c["parties"])


COULEURS = {"morts": (229, 72, 77), "kills": (76, 195, 138)}


@app.get("/api/chaleur/{nom_carte}.png")
def api_chaleur(nom_carte: str, quoi: str = "morts", cote: str = "", periode: str = "30j", mode: str = "", agent: str = ""):
    """Carte de chaleur sur la vraie minimap de la carte."""
    if quoi not in COULEURS or cote not in ("", "attaque", "défense"):
        raise HTTPException(400)
    info = cartes_valorant().get(nom_carte.lower())
    if not info or not info.get("xMultiplier"):
        raise HTTPException(404, "Minimap indisponible pour cette carte.")
    locs = [e["loc"] for a in lire_details(periode, mode, agent, nom_carte) for e in a[quoi] if not cote or e.get("cote") == cote]
    return Response(cv.chaleur_png(locs, minimap(info), info, COULEURS[quoi]), media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.get("/api/historique")
def api_historique(periode: str = "30j", mode: str = "", agent: str = "", carte: str = ""):
    analysees = {f.parent.name for f in DONNEES.glob("*/rapport.json")} if DONNEES.exists() else set()
    return [p | {"analysee": p["id"] in analysees} for p in filtrer(historique()["parties"].values(), **filtres(periode, mode, agent, carte))]


@app.post("/api/synchroniser")
def api_synchroniser(tout: bool = False):
    if VERROU_HISTO.locked():
        return {"en_cours": True}
    en_400(riot)
    threading.Thread(target=lambda: en_fond(synchroniser, tout), daemon=True).start()
    return {"en_cours": True}


def en_fond(fn, *args):
    try:
        fn(*args)
    except Exception as e:
        logging.warning("Coach Valorant : %s", e)


@app.post("/api/valorant/analyser/{mid}")
def analyser_ancienne(mid: str):
    """Une ancienne partie de l'historique : rapport complet, sans notification."""
    dossier_partie(mid)  # refuse un identifiant bizarre
    m = en_400(henrik, f"v2/match/{mid}")
    if (m["metadata"].get("mode") or "").lower().replace(" ", "") not in MODES_ANALYSES:
        raise HTTPException(400, "Seules les parties classées, non classées, Premier et Swiftplay ont un rapport.")
    return {"match": en_400(analyser_et_notifier, m, False)["analyse"]["match"]}


@app.get("/api/clips")
def api_clips():
    """Tes highlights (3K, 4K, ACE, clutch) de toutes les parties analysées, et les clips de tes morts."""
    out = []
    for f in DONNEES.glob("*/rapport.json") if DONNEES.exists() else []:
        r = json.loads(f.read_text(encoding="utf-8"))
        a, v = r["analyse"], r.get("video") or {}
        partie = {"match": a["match"], "carte": a["carte"], "agent": a["agent"], "debut": a["debut"], "mode": a["mode"]}
        clips = {h["round"]: h["clip"] for h in v.get("highlights") or []}
        out += [partie | {"genre": "highlight", "titre": h["type"], "round": h["round"], "clip": clips.get(h["round"])}
                for h in a.get("highlights") or []]
        out += [partie | {"genre": "mort", "titre": "Mort", "round": m["round"], "lieu": m["lieu"], "clip": m["clip"],
                          "commentaire": m.get("commentaire")} for m in v.get("morts") or [] if m.get("clip")]
    return sorted(out, key=lambda x: (-x["debut"], x["genre"] != "highlight", x["round"]))


@app.get("/api/texte/derniere")
def texte_derniere():
    """Pour Anna : le rapport de la dernière partie, en texte."""
    return {"texte": en_400(rapport_derniere)}


@app.get("/api/texte/stats")
def texte_stats(nombre: int = 10):
    """Pour Anna : rang et stats des dernières parties, en texte."""
    return {"texte": en_400(stats, nombre)}


@app.get("/api/texte/bilan")
def texte_bilan(periode: str = "30j", mode: str = "", agent: str = "", carte: str = ""):
    """Pour Anna : tout ce qu'il faut pour répondre à « ma pire carte ? », « mes parties d'hier ? », « je progresse ? »."""
    if periode not in ("hier", "7j", "30j", "90j", "acte", "tout"):
        raise HTTPException(400, "Période : hier, 7j, 30j, 90j, acte ou tout")
    parties = list(historique()["parties"].values())
    vrai_nom = lambda cle, v: next((p[cle] for p in parties if p[cle].lower() == v.strip().lower()), v) if v else v  # « bind » → « Bind »
    carte, agent = vrai_nom("carte", carte), vrai_nom("agent", agent)
    if periode == "hier":
        minuit = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        liste = [p for p in filtrer(parties, "tout", mode, agent, carte) if minuit - 86400 <= p["debut"] < minuit]
        details = [a for a in lire_details("tout", mode, agent, carte) if minuit - 86400 <= a["debut"] < minuit]
    else:
        liste, details = filtrer(parties, periode, mode, agent, carte), lire_details(periode, mode, agent, carte)
    if not liste:
        return {"texte": f"Aucune partie sur cette période ({periode})."}
    t = tableau_stats(liste, periode="tout")
    ligne = lambda x: (f"{x['nom']} : {x['parties']} parties, {x['pct_victoires']} % de victoires, K/D {x['kd']}, "
                       f"ACS {x['acs']}, headshots {x['hs']} %")
    l = [f"Période : {periode}" + (f", mode {mode}" if mode else "") + (f", agent {agent}" if agent else "") + (f", carte {carte}" if carte else ""),
         "Total — " + ligne({"nom": "toutes", **t["total"]}),
         "Parties : " + " ; ".join(f"{time.strftime('%d/%m %H:%M', time.localtime(p['debut']))} {p['mode']} {p['carte']} {p['agent']} "
                                   f"{'V' if p['victoire'] else 'D' if p['victoire'] is False else '-'} {p['k']}/{p['d']}/{p['a']}" for p in liste[:15]),
         "Par carte (de la plus jouée) :", *[" - " + ligne(x) for x in t["par_carte"]],
         "Par agent :", *[" - " + ligne(x) for x in t["par_agent"]]]
    choix = [c for c in progres.roles_et_choix(liste, cv.ROLES)["cartes"] if c["conseil"]]
    if choix:
        l.append("Meilleur agent par carte : " + ", ".join(f"{c['carte']} → {c['conseil']['agent']} ({c['conseil']['pct']} %)" for c in choix))
    if details:
        l.append(f"Sur les {len(details)} parties détaillées :")
        l += [f" - {m['nom']} : toi {m['moi']}{m['suffixe']}" + (f", ton niveau {m['niveau']}{m['suffixe']}" if m.get("niveau") is not None else "")
              for m in progres.comparaison(details) if m["moi"] is not None]
        o = progres.ouvertures(details)
        if o["total"]:
            l.append(f" - Duels d'ouverture : {o['gagnes']} gagnés sur {o['total']} ({o['pct']} %), "
                     + ", ".join(f"{x['nom']} {x['pct']} %" for x in o["cotes"]))
        e = progres.economie(details)
        l.append(" - Économie : " + ", ".join(f"{x['achat']} {x['pct_gagnes']} % de rounds gagnés" for x in e["achats"]))
    o = objectif_semaine(lire_details())[0]
    if o:
        l.append(f"Objectif de la semaine : {o['nom']} {'au moins' if o['haut'] else 'au plus'} {o['cible']}{o['suffixe']}.")
    return {"texte": "\n".join(l)}


@app.get("/valorant/fichiers/{mid}/{nom}")
def fichier(mid: str, nom: str):
    if not re.fullmatch(r"carte\.png|(mort|highlight)-\d+\.mp4|mort-\d+-\d\.jpg", nom) or not (dossier_partie(mid) / nom).exists():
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
    if VERROU.locked():
        raise HTTPException(409, "Une analyse est en cours : renvoie la vidéo quand elle est finie.")  # elle lit peut-être l'ancienne vidéo
    dossier = DONNEES / "videos"
    dossier.mkdir(parents=True, exist_ok=True)
    for ancienne in dossier.iterdir():
        ancienne.unlink()
    chemin = dossier / f"{mid}{ext}"
    try:
        with open(chemin, "wb") as f:
            async for morceau in requete.stream():
                f.write(morceau)
                if shutil.disk_usage(dossier).free < LIBRE_MIN:  # le disque plein ferait tomber tous les services du serveur
                    raise HTTPException(507, "Plus assez de place sur le serveur pour cette vidéo.")
    except BaseException:  # disque plein ou envoi coupé : une moitié de vidéo prendrait la place et fausserait l'analyse
        chemin.unlink(missing_ok=True)
        raise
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
