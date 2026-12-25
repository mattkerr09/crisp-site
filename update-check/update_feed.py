"""Serve one Crisp update from this throwaway runner under https://crispvideo.app, so the released app can be watched
updating itself. The app still checks the update's signature with its own key.
    update_feed.py <dir with cert.pem key.pem> <feed name> <platform> <version> <file> <sig>"""
import http.server, json, os, ssl, sys, time
if os.environ.get("GITHUB_ACTIONS") != "true": sys.exit("refused: runs on a GitHub runner only")
d, feed, platform, version, file, sig = sys.argv[1:7]
body = json.dumps({"version": version, "notes": "Unlock Pro while a video is being made, and one click exports the whole length. License keys can be pasted straight from your receipt email.", "pub_date": "2026-12-22T12:00:00Z",
    "platforms": {platform: {"signature": open(sig).read().strip(), "url": "https://crispvideo.app/" + os.path.basename(file)}}}).encode()
data = open(file, "rb").read()
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        p = self.path.split("?")[0]
        out = body if p == "/" + feed else data if p == "/" + os.path.basename(file) else None
        print(time.strftime("%H:%M:%S", time.gmtime()), p, "ok" if out else 404, flush=True)
        self.send_response(200 if out else 404); self.send_header("Content-Length", str(len(out or b""))); self.end_headers()
        if out: self.wfile.write(out)
    def log_message(self, *a): pass
s = http.server.ThreadingHTTPServer(("0.0.0.0", 443), H)
c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(d + "/cert.pem", d + "/key.pem")
s.socket = c.wrap_socket(s.socket, server_side=True); print("serving", version, flush=True); s.serve_forever()
