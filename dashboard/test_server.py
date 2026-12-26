"""Auto-vérification : python3 test_server.py"""
import json, os, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PORT = 18080
FAKE_TTYD = os.path.join(tempfile.mkdtemp(), "ttyd.sock")
os.environ.setdefault("HL_CONF", tempfile.mkdtemp())  # jamais les vrais réglages pendant les tests


def fake_ttyd():
    """Faux ttyd : répond 101 à un websocket puis renvoie tout ce qu'il reçoit."""
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(FAKE_TTYD); srv.listen()
    def handle(c):
        req = b""
        while b"\r\n\r\n" not in req:
            req += c.recv(4096)
        if b"Upgrade: websocket" in req:
            c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
            while d := c.recv(4096):
                c.sendall(d)
        else:
            assert b"Cookie" not in req, "le cookie ne doit pas partir vers ttyd"
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\nConnection: close\r\n\r\nttyd")
        c.close()
    def loop():
        while True:
            threading.Thread(target=handle, args=(srv.accept()[0],), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()


FAKE_NMCLI = r"""#!/bin/sh
echo "$@" >> "$(dirname "$0")/appels"
case "$*" in
  *"dev wifi list"*) printf '*:Maison:72:WPA2\n:Maison:40:WPA2\n:Caf\\:e:55:\n::30:WPA2\n' ;;
  *"con show"*) printf 'Maison:802-11-wireless:yes\n' ;;
  *"dev wifi connect Voisin"*) exit 4 ;;
esac
"""

FAKE_ADMIN = r"""#!/bin/sh
echo "$@" >> "$(dirname "$0")/admin-appels"
case "$1" in docker-etat) echo "jellyfin 1"; echo "immich 0" ;; esac
"""


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fake_ttyd()
        cls.bin = tempfile.mkdtemp()
        for nom, contenu in (("nmcli", FAKE_NMCLI), ("admin", FAKE_ADMIN)):
            Path(cls.bin, nom).write_text(contenu); Path(cls.bin, nom).chmod(0o755)
        env = dict(os.environ, HL_PASS='m"p\\ass', HL_PORT=str(PORT), HL_TTYD=FAKE_TTYD,
                   HL_ADMIN=str(Path(cls.bin, "admin")), HL_OLLAMA="http://127.0.0.1:1", HL_NTFY="http://127.0.0.1:1",
                   PATH=cls.bin + os.pathsep + os.environ["PATH"])
        cls.p = subprocess.Popen([sys.executable, str(HERE / "server.py")], env=env)
        time.sleep(0.8)
        # le cookie est posé sur la réponse 303 : on le relit sans suivre la redirection
        conn = socket.create_connection(("127.0.0.1", PORT))
        body = b"password=m%22p%5Cass"
        conn.sendall(b"POST /login HTTP/1.1\r\nHost: x\r\nContent-Type: application/x-www-form-urlencoded\r\n"
                     b"Content-Length: %d\r\n\r\n%s" % (len(body), body))
        resp = conn.recv(4096).decode(); conn.close()
        cls.cookie = resp.split("Set-Cookie: ")[1].split(";")[0]

    @classmethod
    def tearDownClass(cls):
        cls.p.terminate()

    def get(self, path, cookie=True):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers={"Cookie": self.cookie} if cookie else {})
        return urllib.request.urlopen(req)

    def test_parse_gpus(self):
        sys.path.insert(0, str(HERE)); os.environ.setdefault("HL_PASS", "x")
        import server
        g = server.parse_gpus("0, NVIDIA GeForce RTX 4070, 12, 45, 800, 12282, 30.5\n"
                              "1, NVIDIA GeForce RTX 5050, 0, 38, 2, 8151, [N/A]\n")
        self.assertEqual(len(g), 2)
        self.assertEqual(g[0]["temp"], 45.0)
        self.assertIsNone(g[1]["power"])

    def test_needs_login(self):
        r = self.get("/api/stats", cookie=False)
        self.assertTrue(r.url.endswith("/login"))

    def test_wrong_password(self):
        r = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/login", data=b"password=faux")
        self.assertIn("erreur", r.url)

    def test_auth_pour_anna(self):
        self.assertEqual(self.get("/api/auth").status, 204)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/api/auth", cookie=False)
        self.assertEqual(e.exception.code, 401)

    def test_stats(self):
        s = json.load(self.get("/api/stats"))
        self.assertGreater(s["ram"]["total"], 0)
        self.assertIn("usage", s["cpu"])

    def test_term_page(self):
        self.assertEqual(self.get("/term/").read(), b"ttyd")

    def test_zz_deconnexion_annule_le_cookie(self):
        ancien = self.cookie
        conn = socket.create_connection(("127.0.0.1", PORT))
        conn.sendall(f"POST /logout HTTP/1.1\r\nHost: x\r\nCookie: {ancien}\r\nContent-Length: 0\r\n\r\n".encode())
        conn.recv(4096); conn.close()
        self.assertTrue(self.get("/api/stats").url.endswith("/login"))  # même renvoyé par un voleur, le cookie ne sert plus

    def test_term_websocket(self):
        c = socket.create_connection(("127.0.0.1", PORT))
        c.sendall(f"GET /term/ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Cookie: {self.cookie}\r\n\r\n".encode())
        self.assertIn(b"101", c.recv(4096))
        c.sendall(b"bonjour")
        self.assertEqual(c.recv(4096), b"bonjour")
        c.close()

    def post(self, path, data, cookie=True, ctype="application/json"):
        """Renvoie (code, JSON ou None)."""
        h = {"Content-Type": ctype, **({"Cookie": self.cookie} if cookie else {})}
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(data).encode(), headers=h)
        try:
            r = urllib.request.urlopen(req)
            body = r.read()
            return r.status, json.loads(body) if body else None
        except urllib.error.HTTPError as e:
            return e.code, None

    def post_wifi(self, data, cookie=True):
        return self.post("/api/wifi", data, cookie)[0]

    def test_post_exige_json(self):
        self.assertEqual(self.post("/api/commande", {"commande": "true"}, ctype="text/plain")[0], 415)

    def test_autre_origine_refusee(self):
        h = {"Content-Type": "application/json", "Cookie": self.cookie, "Origin": "https://homelab:8920"}
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/commande", data=b'{"commande":"true"}', headers=h)
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 403)
        h["Origin"] = f"http://127.0.0.1:{PORT}"  # même page : accepté
        self.assertEqual(urllib.request.urlopen(urllib.request.Request(req.full_url, data=req.data, headers=h)).status, 200)
        c = socket.create_connection(("127.0.0.1", PORT))
        c.sendall(f"GET /term/ws HTTP/1.1\r\nHost: x\r\nOrigin: http://evil\r\nUpgrade: websocket\r\n"
                  f"Connection: Upgrade\r\nCookie: {self.cookie}\r\n\r\n".encode())
        self.assertIn(b"403", c.recv(4096)); c.close()

    def test_cle_locale_pour_anna(self):
        cle = (Path(os.environ["HL_CONF"]) / "cle-locale").read_text().strip()
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/stats", headers={"Authorization": "Bearer " + cle})
        self.assertGreater(json.load(urllib.request.urlopen(req))["ram"]["total"], 0)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/stats", headers={"Authorization": "Bearer faux"})
        self.assertTrue(urllib.request.urlopen(req).url.endswith("/login"))

    def test_longueur_negative(self):
        c = socket.create_connection(("127.0.0.1", PORT)); c.settimeout(3)
        c.sendall(b"POST /login HTTP/1.1\r\nHost: x\r\nContent-Length: -1\r\n\r\n")
        self.assertTrue(c.recv(4096).startswith(b"HTTP/1.0 303")); c.close()

    def test_commande(self):
        code, r = self.post("/api/commande", {"commande": "echo salut; exit 3"})
        self.assertEqual((code, r["sortie"], r["code"]), (200, "salut\n", 3))
        self.assertEqual(self.post("/api/commande", {"commande": "echo x"}, cookie=False)[0], 401)

    def test_commande_arretee_en_entier_et_sortie_pas_utf8(self):
        sys.path.insert(0, str(HERE)); os.environ.setdefault("HL_PASS", "x")
        import server
        reponses = []
        h = type("H", (), {"json": lambda s, d, code=200: reponses.append(d)})()
        server.Handler.post_commande(h, {"commande": r"printf 'caf\351'"})
        self.assertEqual(reponses[-1], {"code": 0, "sortie": "caf\ufffd"})
        avant, server.DUREE_COMMANDE = server.DUREE_COMMANDE, 0.5
        try:
            server.Handler.post_commande(h, {"commande": "sleep 98.7; echo fin"})
        finally:
            server.DUREE_COMMANDE = avant
        self.assertEqual(reponses[-1]["code"], -1)
        time.sleep(0.2)
        self.assertEqual(subprocess.run(["pgrep", "-f", "sleep 98[.]7"], capture_output=True).stdout, b"")  # rien ne continue en cachette

    def test_telechargement_coupe_pas_annonce_termine(self):
        sys.path.insert(0, str(HERE)); os.environ.setdefault("HL_PASS", "x")
        import server
        from http.client import IncompleteRead
        class Flux(list):
            __enter__ = lambda s: s
            __exit__ = lambda s, *a: None
        def coupe():
            yield b'{"status":"pulling","total":100,"completed":42}'
            raise IncompleteRead(b"")
        vrai = server.ollama
        try:
            for flux, fin in ((Flux([b'{"status":"pulling","total":100,"completed":42}']), "erreur"), (coupe(), "erreur"),
                              (Flux([b'{"status":"pulling"}', b'{"status":"success"}']), "terminé")):
                if not isinstance(flux, Flux):
                    flux = type("F", (), {"__enter__": lambda s, f=flux: f, "__exit__": lambda s, *a: None})()
                server.ollama = lambda *a, **k: flux
                server.telecharger("qwen")
                self.assertTrue(server.TELECHARGEMENT["statut"].startswith(fin), server.TELECHARGEMENT)
        finally:
            server.ollama = vrai; server.TELECHARGEMENT.clear()

    def test_connexion_muette_fermee_mais_pas_le_terminal(self):
        sys.path.insert(0, str(HERE)); os.environ.setdefault("HL_PASS", "x")
        import server
        H = type("H", (server.Handler,), {"timeout": 0.5, "logged_in": lambda s: True})
        ttyd, server.TTYD = server.TTYD, FAKE_TTYD
        srv = server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            muette = socket.create_connection(srv.server_address, timeout=5)
            term = socket.create_connection(srv.server_address, timeout=5)
            term.sendall(b"GET /term/ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
            self.assertIn(b"101", term.recv(4096))
            self.assertEqual(muette.recv(1), b"")  # fermée par le serveur
            time.sleep(0.7)
            term.sendall(b"encore la"); self.assertEqual(term.recv(4096), b"encore la")
            muette.close(); term.close()
        finally:
            srv.shutdown(); srv.server_close(); server.TTYD = ttyd

    def test_favoris(self):
        self.assertTrue(json.load(self.get("/api/favoris")))
        self.assertEqual(self.post("/api/reglages", {"favoris": [{"nom": "", "commande": "x"}]})[0], 400)
        code, r = self.post("/api/reglages", {"favoris": [{"nom": "Heure", "commande": "date"}], "prix_kwh": 0.27})
        self.assertEqual((code, r["favoris"], r["prix_kwh"]), (200, [{"nom": "Heure", "commande": "date"}], 0.27))

    def test_services(self):
        etats = {s["id"]: s["etat"] for s in json.load(self.get("/api/services"))}
        self.assertEqual((etats["jellyfin"], etats["immich"]), ("active", "inactive"))
        self.assertNotIn("vaultwarden", etats)  # pas installé
        self.assertEqual(self.post("/api/service", {"id": "sshd; rm -rf /", "action": "restart"})[0], 400)
        self.assertEqual(self.post("/api/service", {"id": "jellyfin", "action": "rm"})[0], 400)
        self.assertEqual(self.post("/api/service", {"id": "jellyfin", "action": "restart"})[0], 200)
        self.assertIn("service restart jellyfin", Path(self.bin, "admin-appels").read_text())

    def test_tuer(self):
        self.assertEqual(self.post("/api/tuer", {"pid": 1})[0], 400)
        self.assertEqual(self.post("/api/tuer", {"pid": "12; reboot"})[0], 400)
        self.assertEqual(self.post("/api/tuer", {"pid": 4242})[0], 200)
        self.assertIn("tuer 4242", Path(self.bin, "admin-appels").read_text())

    def test_alimentation(self):
        self.assertEqual(self.post("/api/alimentation", {"action": "rm"})[0], 400)
        self.assertEqual(self.post("/api/alimentation", {"action": "reboot"})[0], 202)
        time.sleep(1.5)
        self.assertIn("alimentation reboot", Path(self.bin, "admin-appels").read_text())

    def test_processus(self):
        p = json.load(self.get("/api/processus"))
        self.assertTrue(p and {"pid", "nom", "user", "cpu", "ram"} <= p[0].keys())

    def test_ia_sans_ollama(self):
        self.assertIn("erreur", json.load(self.get("/api/ia")))
        self.assertEqual(self.post("/api/ia", {"action": "telecharger", "modele": "a b;c"})[0], 400)

    def test_appli_telephone_publique(self):
        r = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/manifest.webmanifest")
        self.assertEqual(json.load(r)["start_url"], "/")

    def test_agents_du_bureau(self):
        sys.path.insert(0, str(HERE)); os.environ.setdefault("HL_PASS", "x")
        import server
        g = [{"name": "NVIDIA GeForce RTX 4070", "usage": 60}, {"name": "NVIDIA GeForce RTX 5050", "usage": 40}]
        etats = [{"id": "anna", "etat": "active"}, {"id": "homelab-comfyui", "etat": "inactive"}, {"id": "jellyfin", "etat": "active"}]
        a = {x["id"]: x["etat"] for x in server.agents(etats, g, [{"nom": "qwen"}], [("python chatterbox.py", 0), ("/usr/lib/jellyfin-ffmpeg/ffmpeg", 0)])}
        self.assertEqual(a, {"anna": "travaille", "voix": "pret", "homelab-comfyui": "pause", "jellyfin": "travaille", "immich": "absent"})
        calme = [{"name": "RTX 4070", "usage": 0}, {"name": "RTX 5050", "usage": 0}]
        a = {x["id"]: x["etat"] for x in server.agents(etats, calme, [], [])}
        self.assertEqual((a["anna"], a["voix"], a["jellyfin"]), ("pause", "pause", "pret"))
        self.assertIn("agents", json.load(self.get("/api/bureau")))

    def test_historique_et_alertes(self):
        sys.path.insert(0, str(HERE)); os.environ.setdefault("HL_PASS", "x")
        import server
        now = time.time()
        for i, cpu in enumerate([10, 30, 50]):
            server.enregistrer({"cpu": {"usage": cpu, "temp": 40}, "watts": 200, "ram": {"used": 1, "total": 4},
                                "gpus": [{"usage": 5, "temp": 50}]}, t=now - 300 + i * 60)
        h = server.historique(3600, points=1)
        self.assertEqual((h[-1]["cpu"], h[-1]["gpus"]), (30, [[5, 50]]))
        self.assertEqual(server.kwh_jour(), 4.8)  # 200 W × 24 h
        s = {"cpu": {"temp": 99}, "gpus": [{"name": "RTX 4070", "temp": 60}], "disk": {"used": 95, "total": 100}}
        cles = [c for c, _ in server.alertes(s, [{"id": "anna", "nom": "Anna", "etat": "failed"}])]
        self.assertEqual(cles, ["cpu", "disque", "svc-anna"])
        # NAS prévu dans fstab mais pas monté, et un disque signalé par smartd
        d = Path(tempfile.mkdtemp())
        (d / "fstab").write_text(f"UUID=x {d / 'nas'} btrfs defaults,nofail 0 0\n")
        (d / "alerte-disques").write_text("Disque en danger : /dev/sdb (Health)\n")
        server.NAS, server.FSTAB, server.ALERTES = d / "nas", d / "fstab", d
        a = dict(server.alertes(s, []))
        self.assertEqual(a["alerte-disques"], "Disque en danger : /dev/sdb (Health)")
        self.assertIsNone(server.nas_place())
        self.assertIn("nas", a)
        server.NAS = Path("/")  # monté : seulement l'alerte de place (jamais pleine ici)
        (d / "fstab").write_text("UUID=x / btrfs defaults 0 0\n")
        self.assertNotIn("nas", dict(server.alertes(s, [])))
        self.assertGreater(server.nas_place()["total"], 0)

    def test_wifi_liste(self):
        w = json.load(self.get("/api/wifi"))
        self.assertEqual(w["reseaux"], [
            {"ssid": "Maison", "signal": 72, "securise": True, "actif": True},
            {"ssid": "Caf:e", "signal": 55, "securise": False, "actif": False}])

    def test_wifi_changer(self):
        self.assertEqual(self.post_wifi({"ssid": "Voisin", "password": "12345678"}, cookie=False), 401)
        self.assertEqual(self.post_wifi({"ssid": "Voisin", "password": "court"}), 400)
        self.assertEqual(self.post_wifi({"ssid": "x" * 33}), 400)
        self.assertEqual(self.post_wifi({"ssid": "Voisin", "password": "mauvais-mdp"}), 202)
        time.sleep(0.5)
        appels = Path(self.bin, "appels").read_text()
        self.assertIn("dev wifi connect Voisin password mauvais-mdp", appels)
        self.assertIn("con delete id Voisin", appels)   # l'essai raté est effacé
        self.assertIn("con up id Maison", appels)       # et on revient sur l'ancien réseau
        self.assertIn("revenu sur « Maison »", json.load(self.get("/api/wifi"))["message"])


if __name__ == "__main__":
    unittest.main()
