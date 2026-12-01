#!/usr/bin/env python3
"""
War GForm Timer - Local Server (Zero Dependencies, Python 3 stdlib only)
Menyajikan index.html sekaligus proxy lokal /api/fetch-form untuk mengambil
HTML Google Form langsung dari link tanpa terkena blokir CORS.

Jalankan:
    python3 server.py [port]   (default port: 5500)
"""

import json
import sys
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
        super().do_GET()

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
                            "error": "Form ini mewajibkan login akun Google. Gunakan Mode Manual (Paste Source HTML) di bawah.",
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
