import json
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

ALLOWED_HOSTS = {"docs.google.com", "forms.gle"}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def is_allowed_gform_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in ALLOWED_HOSTS
    except Exception:
        return False


def normalize_fetch_url(url: str) -> str:
    clean = url.strip()
    if not clean.startswith(("http://", "https://")):
        clean = "https://" + clean
    if "/formResponse" in clean:
        clean = clean.replace("/formResponse", "/viewform")
    return clean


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
        parsed_req = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed_req.query)
        raw_url = (params.get("url") or [""])[0].strip()

        if not raw_url:
            self._send_json(400, {"ok": False, "error": "Parameter url wajib diisi."})
            return

        target_url = normalize_fetch_url(raw_url)
        if not is_allowed_gform_url(target_url):
            self._send_json(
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
                    self._send_json(
                        403,
                        {
                            "ok": False,
                            "login_required": True,
                            "error": "Form ini mewajibkan login akun Google sehingga tidak dapat diekstrak secara otomatis.",
                        },
                    )
                    return

                if final_host not in ALLOWED_HOSTS:
                    self._send_json(
                        400,
                        {"ok": False, "error": f"Redirect ke host tidak diizinkan: {final_host}"},
                    )
                    return

                charset = resp.headers.get_content_charset() or "utf-8"
                html = resp.read().decode(charset, errors="replace")
                self._send_json(200, {"ok": True, "url": final_url, "html": html})
        except urllib.error.HTTPError as e:
            self._send_json(
                502,
                {"ok": False, "error": f"Google Form mengembalikan HTTP {e.code} ({e.reason})."},
            )
        except urllib.error.URLError as e:
            self._send_json(502, {"ok": False, "error": f"Gagal terhubung ke Google Form: {e.reason}"})
        except Exception as e:
            self._send_json(500, {"ok": False, "error": f"Terjadi error saat mengambil form: {e}"})
