# The keyed status page on 8002: the boot phase and the log tail, since Nosana offers no log
# access to a deployment, and /mf/* forwarded to Music Flamingo on localhost.
import http.server, json, os, urllib.request, urllib.error
KEY = os.environ["ACESTEP_API_KEY"]
def tail(path, n):
    try: return "".join(open(path, errors="replace").readlines()[-n:])
    except OSError: return ""
class H(http.server.BaseHTTPRequestHandler):
    def keyed(self):
        if self.headers.get("Authorization", "") == "Bearer " + KEY: return True
        self.send_response(401); self.end_headers(); return False
    def reply(self, status, body, kind):
        self.send_response(status); self.send_header("Content-Type", kind); self.end_headers(); self.wfile.write(body)
    def forward(self):
        # /mf/<path> goes to the describer on localhost; while it installs, say which step it is on.
        size = int(self.headers.get("Content-Length") or 0)
        req = urllib.request.Request("http://127.0.0.1:8003" + self.path[3:], data=self.rfile.read(size) if size else None,
                                     method=self.command, headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
        try:
            with urllib.request.urlopen(req, timeout=60) as res: self.reply(res.status, res.read(), res.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e: self.reply(e.code, e.read(), "application/json")
        except OSError:
            self.reply(503, json.dumps({"status": open("/tmp/mf-phase").read().strip(), "log": tail("/var/log/mf.log", 20)}).encode(), "application/json")
    def do_GET(self):
        if not self.keyed(): return
        if self.path.startswith("/mf/"): return self.forward()
        body = open("/tmp/phase").read() + "mf: " + open("/tmp/mf-phase").read() + "\n" + tail("/var/log/acestep.log", 80)
        self.reply(200, body.encode(), "text/plain")
    def do_POST(self):
        if not self.keyed(): return
        if self.path.startswith("/mf/"): return self.forward()
        self.send_response(404); self.end_headers()
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("0.0.0.0", 8002), H).serve_forever()
