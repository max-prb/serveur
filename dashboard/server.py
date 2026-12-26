#!/usr/bin/env python3
"""Tableau de bord du serveur : mesures et historique, services, IA, processus, commandes, système,
Wi-Fi, terminal web (/term/), bureau à distance (/bureau/) et alertes sur le téléphone."""
import hashlib, hmac, json, os, pwd, re, secrets, shlex, shutil, signal, socket, sqlite3, subprocess, threading, time
import urllib.request
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).parent
PASSWORD = os.environ["HL_PASS"]
PORT = int(os.environ.get("HL_PORT", "8080"))
# Prises dans des dossiers que seul ce compte peut ouvrir : un port, même local, serait ouvert à tous les programmes du serveur
TTYD = os.environ.get("HL_TTYD", "/run/homelab-ttyd/ttyd.sock")
BUREAU = os.environ.get("HL_BUREAU", "/run/homelab-bureau/novnc.sock")
OLLAMA = os.environ.get("HL_OLLAMA", "http://127.0.0.1:11434")
NTFY = os.environ.get("HL_NTFY", "https://ntfy.sh")
ADMIN = shlex.split(os.environ.get("HL_ADMIN", "sudo -n /opt/homelab/dashboard/admin.sh"))  # actions root, voir admin.sh
SAUVEGARDES = Path(os.environ.get("HL_SAUVEGARDES", "/srv/sauvegardes"))
NAS, FSTAB = Path("/srv/nas"), Path("/etc/fstab")  # disques du NAS (nas/install.sh)
ALERTES = Path("/etc/homelab")  # fichiers alerte-* des tâches root : disques (smartd, NAS), mises à jour des applis, test des sauvegardes
CONF = Path(os.environ.get("HL_CONF", Path.home() / ".config/homelab"))
CONF.mkdir(parents=True, exist_ok=True)
CONF.chmod(0o700)  # clé d'Anna, secret des cookies, sujet des alertes : ce compte seul


def _secret(nouveau=False):
    f = CONF / "secret"
    if nouveau or not f.exists():
        f.touch(mode=0o600); f.chmod(0o600); f.write_text(secrets.token_hex(32))
    return f.read_text().encode()


def _cle_locale():
    """Clé d'Anna (même compte, même serveur) pour utiliser l'API sans le mot de passe : fichier lisible par ce compte seul."""
    f = CONF / "cle-locale"
    if not f.exists():
        f.write_text(secrets.token_hex(32)); f.chmod(0o600)
    return f.read_text().strip()


CLE_LOCALE = _cle_locale()

# Le jeton reste le même après un redémarrage (pas besoin de se reconnecter) ; changer le mot de passe
# ou se déconnecter (nouveau secret) déconnecte tous les appareils : un cookie volé ne sert plus.
def jeton(secret):
    return hmac.new(secret, PASSWORD.encode(), hashlib.sha256).hexdigest()


TOKEN = jeton(_secret())


def deconnecter_tout():
    global TOKEN
    TOKEN = jeton(_secret(nouveau=True))

# id, nom, type, port https (Tailscale), port local : les applications ont des ports, les autres sont des services système
SERVICES = [
    ("homelab-dashboard", "Tableau de bord", "systemd", None, None),
    ("homelab-ttyd", "Terminal web", "systemd", None, None),
    ("homelab-bureau", "Bureau à distance", "systemd", None, None),
    ("tailscaled", "Tailscale", "systemd", None, None),
    ("NetworkManager", "Réseau Wi-Fi", "systemd", None, None),
    ("ollama", "Ollama (modèles IA)", "systemd", None, None),
    ("docker", "Docker", "systemd", None, None),
    ("anna", "Anna", "systemd", 8443, 8000),
    ("coach-valorant", "Coach Valorant", "systemd", 8444, 8002),
    ("homelab-comfyui", "ComfyUI", "systemd", 8189, 8188),
    ("jellyfin", "Jellyfin", "docker", 8920, 8096),
    ("immich", "Immich", "docker", 2284, 2283),
    ("vaultwarden", "Vaultwarden", "docker", 8223, 8222),
    ("adguard", "AdGuard Home", "docker", 3001, 3000),
    ("navidrome", "Navidrome", "docker", 4534, 4533),
    ("paperless", "Paperless", "docker", 8011, 8010),
    ("home-assistant", "Home Assistant", "docker", 8124, 8123),
    ("actual", "Actual", "docker", 5007, 5006),
    ("speedtest", "Speedtest Tracker", "docker", 8766, 8765),
    ("minecraft", "Minecraft", "docker", None, None),
]
SERVICE_IDS = {s[0] for s in SERVICES}

# Estimation du reste du PC (carte mère, RAM, SSD, ventilateurs) et du rendement de l'alimentation
BASE_W, RENDEMENT = 30, 0.9


# ---------- Réglages (prix de l'électricité, sujet des alertes, commandes favorites) ----------

FAVORIS = [
    {"nom": "Espace disque", "commande": "df -h /"},
    {"nom": "Cartes graphiques", "commande": "nvidia-smi"},
    {"nom": "Mémoire vive", "commande": "free -h"},
    {"nom": "Modèles IA", "commande": "ollama list"},
    {"nom": "Appareils Tailscale", "commande": "tailscale status"},
    {"nom": "Derniers démarrages", "commande": "last -x reboot | head -5"},
]
_verrou_reglages = threading.Lock()


def reglages():
    f = CONF / "reglages.json"
    with _verrou_reglages:
        r = json.loads(f.read_text()) if f.exists() else {}
        defaut = {"prix_kwh": 0.30, "ntfy": "homelab-" + secrets.token_hex(8), "favoris": FAVORIS}
        if any(k not in r for k in defaut):
            r = {**defaut, **r}
            f.write_text(json.dumps(r, ensure_ascii=False, indent=1))
        return r


def sauver_reglages(maj):
    r = reglages()
    with _verrou_reglages:
        r.update(maj)
        tmp = CONF / "reglages.json.tmp"  # écrit à côté puis renommé : une coupure de courant ne laisse pas un fichier à moitié écrit
        tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1))
        tmp.replace(CONF / "reglages.json")
    return r


# ---------- Mesures ----------

_prev_cpu, _prev_rapl = {}, {}


def cpu_percent(cle="page"):
    """Usage du processeur depuis le dernier appel avec la même clé (la page et l'historique ont chacun la leur)."""
    vals = list(map(int, Path("/proc/stat").read_text().split("\n")[0].split()[1:]))
    idle, total = vals[3] + vals[4], sum(vals)
    prev, _prev_cpu[cle] = _prev_cpu.get(cle), (idle, total)
    if not prev or total == prev[1]:
        return 0.0
    return round(100 * (1 - (idle - prev[0]) / (total - prev[1])), 1)


def cpu_watts(cle="page"):
    """Consommation du processeur (compteur RAPL d'Intel, rendu lisible par ameliorations.sh)."""
    try:
        e, t = int(Path("/sys/class/powercap/intel-rapl:0/energy_uj").read_text()), time.monotonic()
    except (OSError, ValueError):
        return None
    prev, _prev_rapl[cle] = _prev_rapl.get(cle), (e, t)
    if not prev or e < prev[0] or t == prev[1]:  # premier appel ou compteur revenu à zéro
        return None
    return round((e - prev[0]) / 1e6 / (t - prev[1]), 1)


def hwmon_temp(name):
    """Température la plus haute d'un capteur (coretemp = CPU, nvme = SSD), en °C."""
    for d in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            if (d / "name").read_text().strip() == name:
                temps = [int(f.read_text()) / 1000 for f in d.glob("temp*_input")]
                return round(max(temps), 1) if temps else None
        except OSError:
            pass
    return None


def num(v):
    try:
        return float(v)
    except ValueError:  # "[N/A]" sur certaines cartes
        return None


def parse_gpus(csv):
    gpus = []
    for line in csv.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) == 7:
            gpus.append({"name": p[1], "usage": num(p[2]), "temp": num(p[3]),
                         "mem_used": num(p[4]), "mem_total": num(p[5]), "power": num(p[6])})
    return gpus


def run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def gpus():
    return parse_gpus(run(["nvidia-smi", "--query-gpu=index,name,utilization.gpu,temperature.gpu,"
                           "memory.used,memory.total,power.draw", "--format=csv,noheader,nounits"]))


def stats(cle="page"):
    mem = {l.split(":")[0]: int(l.split()[1]) for l in Path("/proc/meminfo").read_text().splitlines()}
    disk = shutil.disk_usage("/")
    g = gpus()
    cw = cpu_watts(cle)
    total = (cw or 0) + sum(x["power"] or 0 for x in g) + BASE_W
    return {
        "host": socket.gethostname(),
        "uptime": int(float(Path("/proc/uptime").read_text().split()[0])),
        "cpu": {"usage": cpu_percent(cle), "temp": hwmon_temp("coretemp"), "threads": os.cpu_count(), "power": cw},
        "ram": {"used": (mem["MemTotal"] - mem["MemAvailable"]) * 1024, "total": mem["MemTotal"] * 1024},
        "disk": {"used": disk.used, "total": disk.total, "temp": hwmon_temp("nvme")},
        "gpus": g,
        "nas": nas_place(),
        "watts": round(total / RENDEMENT),
    }


def nas_place():
    if not os.path.ismount(NAS):
        return None
    u = shutil.disk_usage(NAS)
    return {"used": u.used, "total": u.total}


# ---------- Historique (une mesure par minute, 30 jours) ----------

def db():
    c = sqlite3.connect(CONF / "historique.db", timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS mesures (t INTEGER PRIMARY KEY, d TEXT)")
    return c


def enregistrer(s, t=None):
    d = {"cpu": s["cpu"]["usage"], "cpu_t": s["cpu"]["temp"], "w": s["watts"],
         "ram": round(100 * s["ram"]["used"] / s["ram"]["total"], 1),
         "gpus": [[g["usage"], g["temp"]] for g in s["gpus"]]}
    t = int(t or time.time())
    with db() as c:
        c.execute("INSERT OR REPLACE INTO mesures VALUES (?, ?)", (t, json.dumps(d)))
        c.execute("DELETE FROM mesures WHERE t < ?", (t - 30 * 86400,))


def historique(secondes, points=240):
    """Moyennes par tranche : au plus `points` points pour la période demandée."""
    debut = int(time.time()) - secondes
    with db() as c:
        lignes = c.execute("SELECT t, d FROM mesures WHERE t >= ? ORDER BY t", (debut,)).fetchall()
    pas = max(60, secondes // points)
    tranches = {}
    for t, d in lignes:
        tranches.setdefault((t - debut) // pas, []).append(json.loads(d))

    def moy(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 1) if vals else None
    out = []
    for k in sorted(tranches):
        ds = tranches[k]
        n = max(len(d["gpus"]) for d in ds)
        out.append({"t": debut + k * pas, **{c: moy([d[c] for d in ds]) for c in ("cpu", "cpu_t", "w", "ram")},
                    "gpus": [[moy([d["gpus"][i][j] for d in ds if len(d["gpus"]) > i]) for j in (0, 1)] for i in range(n)]})
    return out


def kwh_jour():
    """Énergie consommée sur les dernières 24 h (moyenne des watts enregistrés × 24 h)."""
    with db() as c:
        w = [json.loads(d)["w"] for (d,) in c.execute("SELECT d FROM mesures WHERE t >= ?", (int(time.time()) - 86400,))]
    w = [x for x in w if x]
    return round(sum(w) / len(w) * 24 / 1000, 2) if w else None


# ---------- Alertes sur le téléphone (application ntfy) ----------

def envoyer_alerte(message):
    req = urllib.request.Request(f"{NTFY}/{reglages()['ntfy']}", data=message.encode(),
                                 headers={"Title": "Serveur maison", "Tags": "warning"})
    try:
        urllib.request.urlopen(req, timeout=10).close()
        return True
    except OSError:
        return False


def alertes(s, etats):
    a = []
    if (s["cpu"]["temp"] or 0) >= 95:
        a.append(("cpu", f"Processeur à {s['cpu']['temp']:.0f} °C"))
    for i, g in enumerate(s["gpus"]):
        if (g["temp"] or 0) >= 85:
            a.append((f"gpu{i}", f"{g['name']} à {g['temp']:.0f} °C"))
    if s["disk"]["used"] / s["disk"]["total"] >= 0.9:
        a.append(("disque", f"SSD rempli à {100 * s['disk']['used'] / s['disk']['total']:.0f} %"))
    if (age := age_sauvegarde()) is not None and age > 2 * 86400:
        a.append(("sauvegarde", f"Pas de sauvegarde depuis {age // 86400} jours"))
    for f in sorted(ALERTES.glob("alerte-*")):
        a.append((f.name, f.read_text().strip()[:300]))
    if FSTAB.exists() and f" {NAS} " in FSTAB.read_text():
        if not os.path.ismount(NAS):
            a.append(("nas", "Les disques du NAS ne sont pas montés : films, photos et sauvegardes sont inaccessibles"))
        elif (u := shutil.disk_usage(NAS)).used / u.total >= 0.9:
            a.append(("nas-plein", f"NAS rempli à {100 * u.used / u.total:.0f} %"))
    for e in etats:
        if e["etat"] == "failed":
            a.append(("svc-" + e["id"], f"Le service « {e['nom']} » est en panne"))
    return a


def age_sauvegarde():
    """Secondes depuis la dernière sauvegarde (None si les sauvegardes ne sont pas installées)."""
    fichiers = list(SAUVEGARDES.glob("*.tar.gz")) if SAUVEGARDES.is_dir() else []
    return int(time.time() - max(f.stat().st_mtime for f in fichiers)) if fichiers else None


def surveiller():
    """Toutes les minutes : enregistre une mesure et envoie les alertes (au plus une fois toutes les 6 h chacune)."""
    envoyes = {}
    demarrage = float(Path("/proc/uptime").read_text().split()[0]) < 600
    cpu_percent("fond"); cpu_watts("fond")
    while True:
        time.sleep(60)
        try:
            if demarrage:
                demarrage = not envoyer_alerte("Le serveur vient de démarrer.")  # pas encore d'internet : réessayé à la minute suivante
            s = stats("fond")
            enregistrer(s)
            for cle, msg in alertes(s, etats_services()):
                if time.time() - envoyes.get(cle, 0) > 6 * 3600 and envoyer_alerte(msg):
                    envoyes[cle] = time.time()
        except Exception as e:  # la surveillance ne doit jamais s'arrêter
            print("surveillance :", e, flush=True)


# ---------- Services et actions administrateur ----------

def admin(*args, timeout=60):
    try:
        return subprocess.run([*ADMIN, *map(str, args)], capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 1, "", str(e))


def etats_services():
    systemd = [s[0] for s in SERVICES if s[2] == "systemd"]
    etats = {}
    for bloc in run(["systemctl", "show", "-p", "Id,LoadState,ActiveState", *(u + ".service" for u in systemd)]).split("\n\n"):
        p = dict(l.split("=", 1) for l in bloc.splitlines() if "=" in l)
        if p.get("LoadState") == "loaded":
            etats[p["Id"].removesuffix(".service")] = p["ActiveState"]
    for l in admin("docker-etat").stdout.splitlines():  # « nom nombre_de_conteneurs_actifs », seulement les applis installées
        nom, n = l.split()
        etats[nom] = "active" if int(n) else "inactive"
    if etats.get("minecraft") == "inactive" and run(["systemctl", "is-active", "minecraft.socket"]).strip() == "active":
        etats["minecraft"] = "veille"  # arrêté faute de joueurs, mais la prochaine connexion le réveille
    return [{"id": i, "nom": nom, "type": t, "https": h, "local": lo, "etat": etats[i]}
            for i, nom, t, h, lo in SERVICES if i in etats]


def systeme():
    eco = Path("/etc/homelab/eco")
    r = reglages()
    return {"eco": eco.exists() and eco.read_text().strip() == "on",
            "maj_en_cours": run(["systemctl", "is-active", "homelab-maj"]).strip() == "active",
            "redemarrage": Path("/run/reboot-required").exists(),
            "journal_maj": admin("maj-journal").stdout[-4000:],
            "ntfy": f"{NTFY}/{r['ntfy']}", "prix_kwh": r["prix_kwh"], "kwh_jour": kwh_jour(),
            "sauvegarde": age_sauvegarde(), "rgb": rgb()}


def rgb():
    """Lumières RGB : l'état choisi et ce qu'OpenRGB a trouvé dans chaque groupe (écrits par rgb.py, lisibles par tous)."""
    etat, app = Path("/etc/homelab/rgb.json"), Path("/etc/homelab/rgb-appareils.json")
    if not app.exists():
        return None
    defaut = {g: {"allume": True, "couleur": "FFFFFF"} for g in ("carte-mere", "ventilateurs", "carte-graphique")}
    return {"etat": defaut | (json.loads(etat.read_text()) if etat.exists() else {}), "groupes": json.loads(app.read_text())["groupes"]}


# ---------- IA (Ollama) ----------

TELECHARGEMENT = {}
MODELE_RE = re.compile(r"^[\w.\-/:]{1,200}$")


def ollama(chemin, data=None, methode=None, timeout=10):
    req = urllib.request.Request(OLLAMA + chemin, data=json.dumps(data).encode() if data is not None else None,
                                 method=methode, headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def ia():
    try:
        tags = json.load(ollama("/api/tags"))["models"]
        ps = json.load(ollama("/api/ps"))["models"]
    except (OSError, ValueError, KeyError):
        return {"erreur": "Ollama ne répond pas (service arrêté ?)", "installes": [], "charges": [], "telechargement": TELECHARGEMENT}
    return {"installes": [{"nom": m["name"], "taille": m["size"]} for m in tags],
            "charges": [{"nom": m["name"], "taille": m["size"], "vram": m.get("size_vram", 0), "jusqua": m.get("expires_at")} for m in ps],
            "telechargement": TELECHARGEMENT}


def telecharger(modele):
    TELECHARGEMENT.update(modele=modele, statut="démarrage", pourcent=0)
    try:
        with ollama("/api/pull", {"model": modele}, timeout=3600) as r:
            for ligne in r:
                d = json.loads(ligne)
                if "error" in d:
                    raise ValueError(d["error"])
                TELECHARGEMENT.update(statut=d.get("status", ""),
                                      pourcent=round(100 * d["completed"] / d["total"]) if d.get("total") and d.get("completed") else TELECHARGEMENT["pourcent"])
        if TELECHARGEMENT["statut"] != "success":  # dernier message d'Ollama ; absent s'il s'est arrêté en route
            raise ValueError("téléchargement coupé, relance-le (il reprend où il en était)")
        TELECHARGEMENT.update(statut="terminé", pourcent=100)
    except (OSError, ValueError, HTTPException) as e:
        TELECHARGEMENT.update(statut=f"erreur : {e}")


def liberer_ia():
    """Décharge tous les modèles d'Ollama pour rendre la mémoire des cartes graphiques (par ex. avant ComfyUI)."""
    for m in ia()["charges"]:
        try:
            ollama("/api/generate", {"model": m["nom"], "keep_alive": 0}, timeout=30).close()
        except OSError:
            pass


# ---------- Bureau des IA : l'état de chaque IA du serveur, pour les personnages en pixel art ----------

def procs_gpu():
    """Programmes qui utilisent une carte graphique : [(ligne de commande, numéro de carte)]."""
    uuids = {u.strip(): i for i, u in enumerate(run(["nvidia-smi", "--query-gpu=uuid", "--format=csv,noheader"]).split())}
    out = []
    for l in run(["nvidia-smi", "--query-compute-apps=pid,gpu_uuid", "--format=csv,noheader"]).splitlines():
        p = [x.strip() for x in l.split(",")]
        if len(p) == 2 and p[0].isdigit():
            try:
                cmd = Path(f"/proc/{p[0]}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            except OSError:
                cmd = ""
            out.append((cmd, uuids.get(p[1])))
    return out


def agents(etats, gpus_, charges, procs):
    """travaille / pret / pause / absent, à partir de ce que le serveur sait vraiment (services, modèles, cartes)."""
    etat = {e["id"]: e["etat"] for e in etats}
    usage = lambda mot: max((g["usage"] or 0 for g in gpus_ if mot in g["name"]), default=0)
    ollama_charge = bool(charges)
    anna_travaille = ollama_charge and sum(g["usage"] or 0 for g in gpus_) / max(len(gpus_), 1) >= 20
    voix = any("chatterbox" in c for c, _ in procs)
    out = []

    def ajoute(id, nom, role, e, detail):
        out.append({"id": id, "nom": nom, "role": role, "etat": e, "detail": detail})
    if "anna" not in etat:
        ajoute("anna", "Anna", "Qwen 27B", "absent", "pas installée")
    elif etat["anna"] != "active":
        ajoute("anna", "Anna", "Qwen 27B", "pause", "service arrêté")
    elif anna_travaille:
        ajoute("anna", "Anna", "Qwen 27B", "travaille", "réfléchit")
    elif ollama_charge:
        ajoute("anna", "Anna", "Qwen 27B", "pret", "modèle chargé, prête")
    else:
        ajoute("anna", "Anna", "Qwen 27B", "pause", "modèle en veille")
    if etat.get("anna") != "active":
        ajoute("voix", "Voix", "Chatterbox", "pause", "Anna est arrêtée")
    elif voix:
        ajoute("voix", "Voix", "Chatterbox", "travaille" if usage("4070") >= 30 and not anna_travaille else "pret",
               "parle" if usage("4070") >= 30 and not anna_travaille else "prête à parler")
    else:
        ajoute("voix", "Voix", "Piper / Chatterbox", "pause", "se charge au premier message")
    for id, nom, role, mot, verbe in (("homelab-comfyui", "ComfyUI", "images", "5050", "dessine"),
                                      ("jellyfin", "Jellyfin", "vidéos", None, "convertit une vidéo"),
                                      ("immich", "Immich", "photos", None, "range les photos")):
        if id not in etat:
            ajoute(id, nom, role, "absent", "pas installé")
        elif etat[id] != "active":
            ajoute(id, nom, role, "pause", "arrêté")
        elif (mot and usage(mot) >= 30) or (id == "jellyfin" and any("ffmpeg" in c for c, _ in procs)):
            ajoute(id, nom, role, "travaille", verbe)
        else:
            ajoute(id, nom, role, "pret", "en attente")
    return out


def bureau():
    etats, g = etats_services(), gpus()
    s = stats("bureau")
    return {"agents": agents(etats, g, ia()["charges"], procs_gpu()),
            "alertes": [m for _, m in alertes(s, etats)],
            "services": {"actifs": sum(e["etat"] == "active" for e in etats), "total": len(etats),
                         "pannes": [e["nom"] for e in etats if e["etat"] == "failed"]}}


# ---------- Processus ----------

def _lire_procs():
    r = {}
    for d in Path("/proc").iterdir():
        if d.name.isdigit():
            try:
                st = (d / "stat").read_text()
                f = st[st.rindex(")") + 2:].split()  # après le nom : champs à partir de l'état (n° 3)
                r[int(d.name)] = (st[st.index("(") + 1:st.rindex(")")], int(f[11]) + int(f[12]), int(f[21]), d.stat().st_uid)
            except (OSError, ValueError, IndexError):
                pass
    return r


def processus(n=25):
    a, t0 = _lire_procs(), time.monotonic()
    time.sleep(0.5)
    b, dt = _lire_procs(), time.monotonic() - t0
    hz, page, cpus = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE"), os.cpu_count()
    vram = {}
    for l in run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"]).splitlines():
        p = [x.strip() for x in l.split(",")]
        if len(p) == 2 and p[0].isdigit():
            vram[int(p[0])] = vram.get(int(p[0]), 0) + (num(p[1]) or 0)

    def user(uid):
        try:
            return pwd.getpwuid(uid).pw_name
        except KeyError:
            return str(uid)
    lst = [{"pid": p, "nom": nom, "user": user(uid), "cpu": round(100 * (t - a[p][1]) / hz / dt / cpus, 1),
            "ram": rss * page, "vram": vram.get(p)} for p, (nom, t, rss, uid) in b.items() if p in a and rss]  # rss 0 = fil du noyau
    lst.sort(key=lambda x: (x["cpu"], x["vram"] or 0, x["ram"]), reverse=True)
    return lst[:n] + [x for x in lst[n:] if x["vram"]]


# ---------- Wi-Fi ----------

WIFI = {"message": ""}  # résultat du dernier changement de réseau, affiché par la page


def nm_fields(line):
    """Découpe une ligne de « nmcli -t » : champs séparés par « : », avec « \\: » et « \\\\ » échappés."""
    out, cur, i = [], "", 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line):
            cur += line[i + 1]; i += 2; continue
        if line[i] == ":":
            out.append(cur); cur = ""
        else:
            cur += line[i]
        i += 1
    return out + [cur]


def parse_wifi(out):
    """Sortie de « nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY dev wifi list » -> un réseau par nom, le meilleur signal."""
    reseaux = {}
    for line in out.splitlines():
        f = nm_fields(line)
        if len(f) != 4 or not f[1]:  # réseaux cachés : pas de nom
            continue
        r = reseaux.setdefault(f[1], {"ssid": f[1], "signal": 0, "securise": False, "actif": False})
        r["signal"] = max(r["signal"], int(f[2]) if f[2].isdigit() else 0)
        r["actif"] |= f[0] == "*"
        r["securise"] |= f[3] not in ("", "--")
    return sorted(reseaux.values(), key=lambda r: (not r["actif"], -r["signal"]))


def nmcli(*args, timeout=30):
    return subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)


def wifi():
    try:
        r = nmcli("-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "auto")
    except (OSError, subprocess.TimeoutExpired):
        return {"erreur": "NetworkManager ne répond pas : lance « sudo bash ~/serveur/dashboard/reseau.sh ».",
                "reseaux": [], "message": WIFI["message"]}
    if r.returncode:
        return {"erreur": r.stderr.strip(), "reseaux": [], "message": WIFI["message"]}
    return {"reseaux": parse_wifi(r.stdout), "message": WIFI["message"]}


def changer_wifi(ssid, mdp):
    """Se connecte à un autre Wi-Fi ; en cas d'échec, efface l'essai et revient sur l'ancien réseau."""
    WIFI["message"] = f"Connexion à « {ssid} »…"
    try:
        connus = [nm_fields(l) for l in nmcli("-t", "-f", "NAME,TYPE,ACTIVE", "con", "show").stdout.splitlines()]
        ancien = next((f[0] for f in connus if len(f) == 3 and f[1] == "802-11-wireless" and f[2] == "yes"), None)
        existait = any(f[0] == ssid for f in connus)
        r = nmcli("dev", "wifi", "connect", ssid, *(["password", mdp] if mdp else []), timeout=90)
        if r.returncode == 0:
            WIFI["message"] = f"Connecté à « {ssid} »."
            return
        if not existait:
            nmcli("con", "delete", "id", ssid)
        if ancien:
            nmcli("con", "up", "id", ancien, timeout=90)
        WIFI["message"] = (f"Impossible de se connecter à « {ssid} » (mot de passe faux ?)."
                           + (f" Le serveur est revenu sur « {ancien} »." if ancien else ""))
    except (OSError, subprocess.TimeoutExpired) as e:
        WIFI["message"] = f"Erreur pendant le changement de Wi-Fi : {e}"


# ---------- Serveur web ----------

def pipe(src, dst):
    try:
        while data := src.recv(65536):
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


# Fichiers de l'appli pour téléphone : lus par le navigateur sans cookie, donc publics (rien de privé dedans)
PUBLICS = {"/manifest.webmanifest": "application/manifest+json", "/sw.js": "text/javascript",
           "/icon-192.png": "image/png", "/icon-512.png": "image/png"}


DUREE_COMMANDE = 120  # secondes, page Commandes
_verrou_login = threading.Lock()  # un seul essai de mot de passe à la fois, même en parallèle


class Handler(BaseHTTPRequestHandler):
    timeout = 60  # un appareil qui disparaît sans prévenir ne garde pas un fil du serveur pour toujours

    def log_message(self, *a):
        pass

    def meme_origine(self):
        """Refuse les requêtes envoyées par une autre page, y compris les autres applis du serveur (autre port)."""
        o = self.headers.get("Origin")
        return o is None or urlsplit(o).netloc in (self.headers.get("Host"), self.headers.get("X-Forwarded-Host"))

    def logged_in(self):
        cle = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if cle and self.client_address[0] == "127.0.0.1" and hmac.compare_digest(cle.encode(), CLE_LOCALE.encode()):
            return True  # Anna, sur ce serveur
        cookies = dict(c.strip().split("=", 1) for c in self.headers.get("Cookie", "").split(";") if "=" in c)
        return hmac.compare_digest(cookies.get("hl", "").encode(), TOKEN.encode())

    def send(self, code, body=b"", ctype="text/html; charset=utf-8", headers=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "same-origin")
        if ctype.startswith("text/html"):
            self.send_header("Cache-Control", "no-cache")  # une mise à jour du tableau de bord se voit tout de suite
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json(self, data, code=200):
        self.send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_POST(self):
        try:
            body = self.rfile.read(max(0, min(int(self.headers.get("Content-Length", 0)), 1 << 20)))
        except ValueError:
            return self.send(400)
        if not self.meme_origine():
            return self.send(403)
        if self.path == "/login":
            form = parse_qs(body.decode(errors="replace"))
            with _verrou_login:
                if hmac.compare_digest(form.get("password", [""])[0].encode(), PASSWORD.encode()):
                    cookie = f"hl={TOKEN}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000"
                    return self.send(303, headers=[("Location", "/"), ("Set-Cookie", cookie)])
                time.sleep(1)  # au plus un essai raté par seconde : deviner le mot de passe devient très long
            return self.send(303, headers=[("Location", "/login?erreur")])
        if self.path == "/logout":
            if self.logged_in():  # sans cookie valide, on ne déconnecte pas les autres
                deconnecter_tout()
            return self.send(303, headers=[("Location", "/login"), ("Set-Cookie", "hl=; Path=/; Max-Age=0")])
        if not self.logged_in():
            return self.send(401)
        # Les formulaires d'un autre site ne peuvent pas envoyer du JSON : protection en plus du cookie SameSite
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send(415)
        try:
            d = json.loads(body)
            assert isinstance(d, dict)
            route = POST_ROUTES[self.path]
        except (ValueError, AssertionError):
            return self.send(400)
        except KeyError:
            return self.send(404)
        try:
            return route(self, d)
        except (KeyError, TypeError, ValueError):
            return self.send(400)

    def do_GET(self):
        chemin = urlsplit(self.path).path
        if chemin.startswith("/login"):
            return self.send(200, (HERE / "login.html").read_bytes())
        if chemin in PUBLICS:
            return self.send(200, (HERE / chemin[1:]).read_bytes(), PUBLICS[chemin])
        if chemin == "/api/auth":  # demandé par Anna : le même mot de passe protège les deux
            return self.send(204 if self.logged_in() else 401)
        if not self.logged_in():
            return self.send(303, headers=[("Location", "/login")])
        if self.headers.get("Upgrade") and not self.meme_origine():
            return self.send(403)  # websocket du terminal ouvert depuis une autre page
        if chemin.startswith("/term/"):
            return self.proxy(TTYD, self.path)
        if chemin.startswith("/bureau/"):
            return self.proxy(BUREAU, self.path.removeprefix("/bureau"))
        if chemin in GET_ROUTES:
            try:
                return self.json(GET_ROUTES[chemin](self))
            except Exception as e:  # une mesure qui plante ne doit pas laisser la page sans réponse
                return self.json({"erreur": str(e)}, 500)
        if chemin in ("/", "/index.html"):
            return self.send(200, (HERE / "index.html").read_bytes())
        self.send(404)

    def proxy(self, cible, chemin):
        """Relaie une page + websocket vers un service qui n'écoute qu'en local (ttyd, noVNC)."""
        up = socket.socket(socket.AF_UNIX)
        try:
            up.settimeout(5)
            up.connect(cible)
        except OSError:
            up.close()
            return self.send(502, "Service indisponible (arrêté ?) : regarde la page Services.".encode())
        up.settimeout(None)
        self.connection.settimeout(None)  # un terminal peut rester ouvert sans rien dire
        ws = self.headers.get("Upgrade", "").lower() == "websocket"
        lines = [f"{k}: {v}" for k, v in self.headers.items()
                 if k.lower() not in ("cookie", "authorization") and (ws or k.lower() != "connection")]
        if not ws:
            lines.append("Connection: close")
        up.sendall((f"GET {chemin} HTTP/1.1\r\n" + "".join(l + "\r\n" for l in lines) + "\r\n").encode())
        threading.Thread(target=pipe, args=(self.connection, up), daemon=True).start()
        pipe(up, self.connection)
        self.close_connection = True

    # --- actions (POST) ---

    def post_wifi(self, d):
        ssid, mdp = d["ssid"], d.get("password", "")
        # limites du Wi-Fi : nom de 1 à 32 octets, mot de passe WPA de 8 à 63 caractères (vide = réseau ouvert ou déjà connu)
        if not (isinstance(ssid, str) and isinstance(mdp, str) and 0 < len(ssid.encode()) <= 32
                and (not mdp or 8 <= len(mdp) <= 63)):
            return self.send(400)
        # en tâche de fond : si le réseau change, la réponse n'arriverait jamais
        threading.Thread(target=changer_wifi, args=(ssid, mdp), daemon=True).start()
        self.send(202)

    def post_service(self, d):
        if d["id"] not in SERVICE_IDS or d["action"] not in ("start", "stop", "restart"):
            return self.send(400)
        if d["id"] == "homelab-comfyui" and d["action"] != "stop":
            liberer_ia()  # ComfyUI et le modèle d'Anna ne tiennent pas ensemble dans les cartes graphiques
        r = admin("service", d["action"], d["id"], timeout=180)
        self.json({"ok": r.returncode == 0, "sortie": (r.stdout + r.stderr)[-2000:]})

    def post_journal(self, d):
        if d["id"] not in SERVICE_IDS:
            return self.send(400)
        r = admin("journal", d["id"])
        self.json({"sortie": (r.stdout + r.stderr)[-20000:]})

    def post_alimentation(self, d):
        if d["action"] not in ("reboot", "poweroff", "suspend"):
            return self.send(400)
        threading.Timer(1, admin, args=("alimentation", d["action"])).start()  # laisse partir la réponse d'abord
        self.send(202)

    def post_eco(self, d):
        r = admin("eco", "on" if d["actif"] else "off")
        self.json({"ok": r.returncode == 0, "sortie": r.stderr[-2000:]})

    def post_rgb(self, d):
        if d.get("groupe") == "detecter":
            r = admin("rgb", "detecter", timeout=150)
        else:
            if d.get("groupe") not in ("carte-mere", "ventilateurs", "carte-graphique", "tout") or not re.fullmatch(r"[0-9A-Fa-f]{6}", str(d.get("couleur", ""))):
                return self.send(400)
            r = admin("rgb", "appliquer", d["groupe"], "on" if d.get("actif") else "off", d["couleur"], timeout=150)
        self.json({"ok": r.returncode == 0, "sortie": r.stderr[-2000:], "rgb": rgb()})

    def post_maj(self, d):
        r = admin("maj")
        self.json({"ok": r.returncode == 0, "sortie": r.stderr[-2000:]})

    def post_sauvegarde(self, d):
        r = admin("sauvegarde")
        self.json({"ok": r.returncode == 0, "sortie": r.stderr[-2000:]})

    def post_reglages(self, d):
        maj = {}
        if "prix_kwh" in d:
            maj["prix_kwh"] = max(0.0, min(5.0, float(d["prix_kwh"])))
        if "favoris" in d:
            favs = d["favoris"]
            if not (isinstance(favs, list) and len(favs) <= 50 and all(
                    isinstance(f, dict) and isinstance(f.get("nom"), str) and isinstance(f.get("commande"), str)
                    and 0 < len(f["nom"]) <= 60 and 0 < len(f["commande"]) <= 2000 for f in favs)):
                return self.send(400)
            maj["favoris"] = [{"nom": f["nom"], "commande": f["commande"]} for f in favs]
        self.json(sauver_reglages(maj))

    def post_commande(self, d):
        """Lance une commande comme dans le terminal (même compte, mêmes droits), sortie renvoyée à la page."""
        cmd = d["commande"]
        if not isinstance(cmd, str) or not 0 < len(cmd) <= 2000:
            return self.send(400)
        with subprocess.Popen(["bash", "-lc", cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                              text=True, errors="replace", cwd=Path.home(), start_new_session=True) as p:
            try:
                sortie, erreurs = p.communicate(timeout=DUREE_COMMANDE)
                rep = {"code": p.returncode, "sortie": (sortie + erreurs)[-100000:]}
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)  # bash et tout ce qu'il a lancé
                rep = {"code": -1, "sortie": "Arrêtée après 2 minutes : lance-la plutôt dans le Terminal."}
        self.json(rep)

    def post_tuer(self, d):
        pid = d["pid"]
        if not isinstance(pid, int) or pid <= 1:
            return self.send(400)
        r = admin("tuer", pid)
        self.json({"ok": r.returncode == 0, "sortie": r.stderr[-500:]})

    def post_ia(self, d):
        modele, action = d["modele"], d["action"]
        if not (isinstance(modele, str) and MODELE_RE.match(modele)):
            return self.send(400)
        try:
            if action == "liberer":
                ollama("/api/generate", {"model": modele, "keep_alive": 0}, timeout=30).close()
            elif action == "supprimer":
                ollama("/api/delete", {"model": modele}, methode="DELETE").close()
            elif action == "telecharger":
                if TELECHARGEMENT.get("statut") not in (None, "terminé") and not TELECHARGEMENT["statut"].startswith("erreur"):
                    return self.json({"ok": False, "sortie": "Un téléchargement est déjà en cours."})
                threading.Thread(target=telecharger, args=(modele,), daemon=True).start()
            else:
                return self.send(400)
        except OSError as e:
            return self.json({"ok": False, "sortie": str(e)})
        self.json({"ok": True})

    def post_alerte_test(self, d):
        self.json({"ok": envoyer_alerte("Test : les alertes du serveur arrivent bien sur ton téléphone.")})


GET_ROUTES = {
    "/api/stats": lambda h: stats(),
    "/api/services": lambda h: etats_services(),
    "/api/systeme": lambda h: systeme(),
    "/api/ia": lambda h: ia(),
    "/api/bureau": lambda h: bureau(),
    "/api/processus": lambda h: processus(),
    "/api/wifi": lambda h: wifi(),
    "/api/favoris": lambda h: reglages()["favoris"],
    "/api/historique/24h": lambda h: historique(86400),
    "/api/historique/7j": lambda h: historique(7 * 86400),
}
POST_ROUTES = {
    "/api/wifi": Handler.post_wifi, "/api/service": Handler.post_service, "/api/journal": Handler.post_journal,
    "/api/alimentation": Handler.post_alimentation, "/api/eco": Handler.post_eco, "/api/rgb": Handler.post_rgb, "/api/maj": Handler.post_maj,
    "/api/sauvegarde": Handler.post_sauvegarde,
    "/api/reglages": Handler.post_reglages, "/api/commande": Handler.post_commande, "/api/tuer": Handler.post_tuer,
    "/api/ia": Handler.post_ia, "/api/alerte-test": Handler.post_alerte_test,
}

if __name__ == "__main__":
    reglages()
    threading.Thread(target=surveiller, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
