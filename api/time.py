import email.utils
import http.client
import json
import socket
import statistics
import time
from http.server import BaseHTTPRequestHandler

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def sync_google_time(num_samples: int = 3) -> dict:
    """Sinkronisasi jam presisi ke docs.google.com dengan median multi-sampel."""
    conn = None
    try:
        conn = http.client.HTTPSConnection("docs.google.com", 443, timeout=5)
        conn.connect()
        if conn.sock:
            conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        headers = {"User-Agent": USER_AGENT, "Connection": "keep-alive"}

        conn.request("HEAD", "/generate_204", headers=headers)
        resp = conn.getresponse()
        resp.read()
        date_hdr = resp.getheader("Date")
        if not date_hdr:
            raise RuntimeError("Header Date tidak ditemukan")
        last_sec = int(email.utils.parsedate_to_datetime(date_hdr).timestamp())

        offsets = []
        rtts = []
        deadline = time.monotonic() + (num_samples + 1.8)

        while len(offsets) < num_samples and time.monotonic() < deadline:
            t0 = time.time()
            conn.request("HEAD", "/generate_204", headers=headers)
            resp = conn.getresponse()
            resp.read()
            t1 = time.time()

            date_hdr = resp.getheader("Date")
            if not date_hdr:
                break
            cur_sec = int(email.utils.parsedate_to_datetime(date_hdr).timestamp())
            rtt_ms = (t1 - t0) * 1000.0

            if cur_sec > last_sec:
                t_mid = (t0 + t1) / 2.0
                offsets.append(cur_sec * 1000.0 - t_mid * 1000.0)
                rtts.append(rtt_ms)
                last_sec = cur_sec
                if len(offsets) < num_samples:
                    time.sleep(0.82)
            else:
                time.sleep(0.012)

        if offsets:
            return {
                "offset_ms": round(statistics.median(offsets), 1),
                "rtt_ms": round(statistics.median(rtts)),
                "samples": len(offsets),
            }

        t0 = time.time()
        conn.request("HEAD", "/generate_204", headers=headers)
        resp = conn.getresponse()
        resp.read()
        t1 = time.time()
        date_hdr = resp.getheader("Date")
        if not date_hdr:
            raise RuntimeError("Header Date tidak ditemukan")
        sec = int(email.utils.parsedate_to_datetime(date_hdr).timestamp())
        rtt_ms = (t1 - t0) * 1000.0
        return {
            "offset_ms": round((sec * 1000.0 + 500.0) - ((t0 + t1) / 2.0) * 1000.0, 1),
            "rtt_ms": round(rtt_ms),
            "samples": 1,
        }
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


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
        req_start = time.perf_counter()
        try:
            info = sync_google_time(num_samples=1)
            now_ms = time.time() * 1000.0 + info["offset_ms"]
            proc_ms = max(0, round((time.perf_counter() - req_start) * 1000))
            self._send_json(
                200,
                {
                    "ok": True,
                    "serverTimeMs": round(now_ms),
                    "offsetMs": info["offset_ms"],
                    "rttMs": info["rtt_ms"],
                    "samples": info["samples"],
                    "procMs": proc_ms,
                    "turboAvailable": False,
                },
            )
        except Exception as e:
            self._send_json(502, {"ok": False, "error": str(e)})
