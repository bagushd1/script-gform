import http.client
import json
import time
from http.server import BaseHTTPRequestHandler

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


class handler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        conn = None
        try:
            t0 = time.perf_counter()
            conn = http.client.HTTPSConnection("docs.google.com", 443, timeout=4)
            conn.request("HEAD", "/generate_204", headers={"User-Agent": USER_AGENT})
            resp = conn.getresponse()
            resp.read()
            ping_ms = max(1, round((time.perf_counter() - t0) * 1000))
            self._send_json(200, {"ok": True, "pingMs": ping_ms})
        except Exception as e:
            self._send_json(502, {"ok": False, "error": str(e)})
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
