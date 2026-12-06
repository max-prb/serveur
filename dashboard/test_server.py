"""Auto-vérification : python3 test_server.py"""
import json, os, socket, subprocess, sys, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PORT, FAKE_TTYD = 18080, 17681


def fake_ttyd():
    """Faux ttyd : répond 101 à un websocket puis renvoie tout ce qu'il reçoit."""
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", FAKE_TTYD)); srv.listen()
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


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fake_ttyd()
        env = dict(os.environ, HL_PASS='m"p\\ass', HL_PORT=str(PORT), HL_TTYD_PORT=str(FAKE_TTYD))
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

    def test_term_websocket(self):
        c = socket.create_connection(("127.0.0.1", PORT))
        c.sendall(f"GET /term/ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Cookie: {self.cookie}\r\n\r\n".encode())
        self.assertIn(b"101", c.recv(4096))
        c.sendall(b"bonjour")
        self.assertEqual(c.recv(4096), b"bonjour")
        c.close()


if __name__ == "__main__":
    unittest.main()
