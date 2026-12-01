#!/usr/bin/env python3
"""
War GForm Timer - Local Server (Zero Dependencies, Python 3 stdlib only)
Menyajikan index.html sekaligus proxy lokal /api/fetch-form untuk mengambil
HTML Google Form langsung dari link tanpa terkena blokir CORS.

Jalankan:
    python3 server.py [port]   (default port: 5500)
"""

import email.utils
import http.client
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ALLOWED_HOSTS = {"docs.google.com", "forms.gle"}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

_time_lock = threading.Lock()
_time_cache = {"offset_ms": 0, "rtt_ms": 0, "synced_at": 0.0}


def sync_google_time(force: bool = False) -> dict:
    """Sinkronisasi jam presisi (~±25ms) langsung ke docs.google.com dengan deteksi perpindahan detik."""
    now_mono = time.monotonic()
    with _time_lock:
        if not force and _time_cache["synced_at"] > 0 and (now_mono - _time_cache["synced_at"]) < 60:
            return dict(_time_cache)

        conn = None
        try:
            conn = http.client.HTTPSConnection("docs.google.com", timeout=5)
            headers = {"User-Agent": USER_AGENT, "Connection": "keep-alive"}

            # Warmup TLS + baca detik awal
            conn.request("HEAD", "/generate_204", headers=headers)
            resp = conn.getresponse()
            resp.read()
            date_hdr = resp.getheader("Date")
            if not date_hdr:
                raise RuntimeError("Header Date tidak ditemukan")
            first_sec = int(email.utils.parsedate_to_datetime(date_hdr).timestamp())

            # Deteksi tepat saat detik server Google berpindah dari S -> S+1
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                t0 = time.time()
                conn.request("HEAD", "/generate_204", headers=headers)
                resp = conn.getresponse()
                resp.read()
                t1 = time.time()

                date_hdr = resp.getheader("Date")
                if not date_hdr:
                    break
                cur_sec = int(email.utils.parsedate_to_datetime(date_hdr).timestamp())
                rtt_ms = round((t1 - t0) * 1000)

                if cur_sec > first_sec:
                    t_mid = (t0 + t1) / 2.0
                    offset_ms = round(cur_sec * 1000 - t_mid * 1000)
                    _time_cache["offset_ms"] = offset_ms
                    _time_cache["rtt_ms"] = rtt_ms
                    _time_cache["synced_at"] = time.monotonic()
                    return dict(_time_cache)

                time.sleep(0.02)

            # Fallback jika tidak tertangkap perpindahan detik dalam 1.5s (pakai midpoint +500ms)
            t_mid = time.time()
            _time_cache["offset_ms"] = round((first_sec + 0.5) * 1000 - t_mid * 1000)
            _time_cache["rtt_ms"] = 50
            _time_cache["synced_at"] = time.monotonic()
            return dict(_time_cache)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass


def is_allowed_gform_url(raw_url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(raw_url)
        return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in ALLOWED_HOSTS
    except Exception:
        return False


def normalize_fetch_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    # Jika user paste link /formResponse, ubah ke /viewform agar bisa diekstrak
    if "/formResponse" in url:
        url = url.replace("/formResponse", "/viewform")
    return url


class GFormHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        parsed_path = urllib.parse.urlparse(self.path)
        if parsed_path.path == "/api/fetch-form":
            self.handle_fetch_form(parsed_path.query)
            return
        if parsed_path.path == "/api/time":
            self.handle_time(parsed_path.query)
            return
        super().do_GET()

    def handle_time(self, query_string: str):
        params = urllib.parse.parse_qs(query_string)
        force = (params.get("force") or ["0"])[0] == "1"
        try:
            info = sync_google_time(force=force)
            server_time_ms = round(time.time() * 1000 + info["offset_ms"])
            self.send_json(
                200,
                {
                    "ok": True,
                    "serverTimeMs": server_time_ms,
                    "googleOffsetMs": info["offset_ms"],
                    "rttMs": info["rtt_ms"],
                },
            )
        except Exception as e:
            self.send_json(502, {"ok": False, "error": f"Gagal sinkronisasi waktu Google: {e}"})

    def send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_fetch_form(self, query_string: str):
        params = urllib.parse.parse_qs(query_string)
        raw_url = (params.get("url") or [""])[0].strip()

        if not raw_url:
            self.send_json(400, {"ok": False, "error": "Parameter url wajib diisi."})
            return

        target_url = normalize_fetch_url(raw_url)
        if not is_allowed_gform_url(target_url):
            self.send_json(
                400,
                {
                    "ok": False,
                    "error": "URL tidak valid. Hanya link docs.google.com/forms atau forms.gle yang didukung.",
                },
            )
            return

        req = urllib.request.Request(
            target_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                final_url = resp.geturl()
                final_host = (urllib.parse.urlparse(final_url).hostname or "").lower()

                if "accounts.google.com" in final_host:
                    self.send_json(
                        403,
                        {
                            "ok": False,
                            "login_required": True,
                            "error": "Form ini mewajibkan login akun Google sehingga tidak dapat diekstrak secara otomatis.",
                        },
                    )
                    return

                if final_host not in ALLOWED_HOSTS:
                    self.send_json(
                        400,
                        {"ok": False, "error": f"Redirect ke host tidak diizinkan: {final_host}"},
                    )
                    return

                charset = resp.headers.get_content_charset() or "utf-8"
                html = resp.read().decode(charset, errors="replace")
                self.send_json(200, {"ok": True, "url": final_url, "html": html})

        except urllib.error.HTTPError as e:
            self.send_json(
                502,
                {"ok": False, "error": f"Google Form mengembalikan HTTP {e.code} ({e.reason})."},
            )
        except urllib.error.URLError as e:
            self.send_json(502, {"ok": False, "error": f"Gagal terhubung ke Google Form: {e.reason}"})
        except Exception as e:
            self.send_json(500, {"ok": False, "error": f"Terjadi error saat mengambil form: {e}"})


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5500
    host = "127.0.0.1"
    try:
        server = ReusableThreadingHTTPServer((host, port), GFormHandler)
    except OSError as e:
        print(f"Gagal menjalankan server di port {port}: {e}")
        print(f"Coba port lain, contoh: python3 server.py {port + 1}")
        sys.exit(1)

    print(f"War GForm Timer berjalan di: http://{host}:{port}")
    print("Tekan Ctrl+C untuk berhenti.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
        server.server_close()


if __name__ == "__main__":
    main()
