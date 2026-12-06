#!/usr/bin/env python3
"""Tableau de bord du serveur : page web, mesures des composants (/api/stats) et terminal web (/term/)."""
import hashlib, hmac, json, os, secrets, shutil, socket, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).parent
PASSWORD = os.environ["HL_PASS"]
PORT = int(os.environ.get("HL_PORT", "8080"))
TTYD = ("127.0.0.1", int(os.environ.get("HL_TTYD_PORT", "7681")))
TOKEN = hashlib.sha256((secrets.token_hex(16) + PASSWORD).encode()).hexdigest()  # change à chaque redémarrage

_prev_cpu = None


def cpu_percent():
    global _prev_cpu
    vals = list(map(int, Path("/proc/stat").read_text().split("\n")[0].split()[1:]))
    idle, total = vals[3] + vals[4], sum(vals)
    prev, _prev_cpu = _prev_cpu, (idle, total)
    if not prev or total == prev[1]:
        return 0.0
    return round(100 * (1 - (idle - prev[0]) / (total - prev[1])), 1)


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


def parse_gpus(csv):
    def num(v):
        try:
            return float(v)
        except ValueError:  # "[N/A]" sur certaines cartes
            return None
    gpus = []
    for line in csv.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) == 7:
            gpus.append({"name": p[1], "usage": num(p[2]), "temp": num(p[3]),
                         "mem_used": num(p[4]), "mem_total": num(p[5]), "power": num(p[6])})
    return gpus


def gpus():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=index,name,utilization.gpu,temperature.gpu,"
                              "memory.used,memory.total,power.draw", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_gpus(out)


def stats():
    mem = {l.split(":")[0]: int(l.split()[1]) for l in Path("/proc/meminfo").read_text().splitlines()}
    disk = shutil.disk_usage("/")
    return {
        "host": socket.gethostname(),
        "uptime": int(float(Path("/proc/uptime").read_text().split()[0])),
        "cpu": {"usage": cpu_percent(), "temp": hwmon_temp("coretemp"), "threads": os.cpu_count()},
        "ram": {"used": (mem["MemTotal"] - mem["MemAvailable"]) * 1024, "total": mem["MemTotal"] * 1024},
        "disk": {"used": disk.used, "total": disk.total, "temp": hwmon_temp("nvme")},
        "gpus": gpus(),
    }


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


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def logged_in(self):
        cookies = dict(c.strip().split("=", 1) for c in self.headers.get("Cookie", "").split(";") if "=" in c)
        return hmac.compare_digest(cookies.get("hl", ""), TOKEN)

    def send(self, code, body=b"", ctype="text/html; charset=utf-8", headers=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/login":
            return self.send(404)
        form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
        if hmac.compare_digest(form.get("password", [""])[0].encode(), PASSWORD.encode()):
            cookie = f"hl={TOKEN}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000"
            return self.send(303, headers=[("Location", "/"), ("Set-Cookie", cookie)])
        time.sleep(1)  # ralentit les essais au hasard
        self.send(303, headers=[("Location", "/login?erreur")])

    def do_GET(self):
        if self.path.startswith("/login"):
            return self.send(200, (HERE / "login.html").read_bytes())
        if self.path == "/api/auth":  # demandé par Anna : le même mot de passe protège les deux
            return self.send(204 if self.logged_in() else 401)
        if not self.logged_in():
            return self.send(303, headers=[("Location", "/login")])
        if self.path.startswith("/term/"):
            return self.proxy_ttyd()
        if self.path == "/api/stats":
            return self.send(200, json.dumps(stats()).encode(), "application/json")
        if self.path in ("/", "/index.html"):
            return self.send(200, (HERE / "index.html").read_bytes())
        self.send(404)

    def proxy_ttyd(self):
        """Relaie /term/ (page + websocket) vers ttyd, qui n'écoute qu'en local."""
        try:
            up = socket.create_connection(TTYD, timeout=5)
        except OSError:
            return self.send(502, "Terminal indisponible (service ttyd arrêté ?)".encode())
        up.settimeout(None)
        ws = self.headers.get("Upgrade", "").lower() == "websocket"
        lines = [f"{k}: {v}" for k, v in self.headers.items()
                 if k.lower() not in ("cookie",) and (ws or k.lower() != "connection")]
        if not ws:
            lines.append("Connection: close")
        up.sendall((f"GET {self.path} HTTP/1.1\r\n" + "".join(l + "\r\n" for l in lines) + "\r\n").encode())
        threading.Thread(target=pipe, args=(self.connection, up), daemon=True).start()
        pipe(up, self.connection)
        self.close_connection = True


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
