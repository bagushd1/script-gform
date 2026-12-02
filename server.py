#!/usr/bin/env python3
"""
War GForm Timer - Pro Local Server (Zero Dependencies, Python 3 stdlib only)
Fitur:
  1. Menyajikan index.html
  2. /api/fetch-form  : Proxy lokal bebas CORS untuk ekstrak Google Form dari link
  3. /api/time        : Google TrueTime 3-sample median edge-sync (±5ms WIB)
  4. /api/war/fire    : Server-side Turbo Engine: N koneksi TCP+TLS pre-warmed
                        paralel (TCP_NODELAY) + busy-wait perf_counter presisi sub-ms
  5. /api/war/status  : Status & laporan HTTP per tembakan secara real-time
  6. /api/war/cancel  : Batalkan jadwal war yang sedang standby

Jalankan:
    python3 server.py [port]   (default port: 5500)
"""

import email.utils
import http.client
import json
import os
import socket
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ALLOWED_HOSTS = {"docs.google.com", "forms.gle"}
WIB_TZ = timezone(timedelta(hours=7))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

_time_lock = threading.Lock()
_time_cache = {
    "offset_ms": 0.0,
    "rtt_ms": 0,
    "synced_at": 0.0,
    "samples": 0,
}

_jobs_lock = threading.Lock()
_war_jobs = {}


def get_google_now_ms() -> float:
    return time.time() * 1000.0 + _time_cache["offset_ms"]


def format_wib_ms(epoch_ms: float) -> str:
    dt = datetime.fromtimestamp(epoch_ms / 1000.0, tz=WIB_TZ)
    return dt.strftime("%H:%M:%S.") + f"{dt.microsecond // 1000:03d}"


def sync_google_time(force: bool = False, num_samples: int = 3) -> dict:
    """Sinkronisasi jam super-presisi (±5ms) langsung ke docs.google.com dengan median multi-sampel."""
    now_mono = time.monotonic()
    with _time_lock:
        if not force and _time_cache["synced_at"] > 0 and (now_mono - _time_cache["synced_at"]) < 45:
            return dict(_time_cache)

        conn = None
        try:
            conn = http.client.HTTPSConnection("docs.google.com", 443, timeout=5)
            conn.connect()
            if conn.sock:
                conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            headers = {"User-Agent": USER_AGENT, "Connection": "keep-alive"}

            # Warmup + baca detik awal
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
                    # Langsung tidur ~820ms mendekati transisi detik berikutnya (hemat request & cepat)
                    if len(offsets) < num_samples:
                        time.sleep(0.82)
                else:
                    time.sleep(0.012)

            if offsets:
                median_offset = round(statistics.median(offsets), 1)
                median_rtt = round(statistics.median(rtts))
                _time_cache["offset_ms"] = median_offset
                _time_cache["rtt_ms"] = median_rtt
                _time_cache["synced_at"] = time.monotonic()
                _time_cache["samples"] = len(offsets)
            else:
                t_mid = time.time()
                _time_cache["offset_ms"] = round((last_sec + 0.5) * 1000.0 - t_mid * 1000.0, 1)
                _time_cache["rtt_ms"] = 50
                _time_cache["synced_at"] = time.monotonic()
                _time_cache["samples"] = 1

            return dict(_time_cache)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass


def measure_google_ping_ms() -> int:
    conn = None
    try:
        conn = http.client.HTTPSConnection("docs.google.com", 443, timeout=3)
        conn.connect()
        if conn.sock:
            conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        t0 = time.perf_counter()
        conn.request("HEAD", "/generate_204", headers={"User-Agent": USER_AGENT, "Connection": "close"})
        resp = conn.getresponse()
        resp.read()
        t1 = time.perf_counter()
        return max(1, round((t1 - t0) * 1000))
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
    if "/formResponse" in url:
        url = url.replace("/formResponse", "/viewform")
    return url


def build_raw_post_bytes(host: str, path: str, body_str: str) -> bytes:
    body_bytes = body_str.encode("utf-8")
    req_lines = [
        f"POST {path} HTTP/1.1",
        f"Host: {host}",
        f"User-Agent: {USER_AGENT}",
        "Content-Type: application/x-www-form-urlencoded",
        f"Content-Length: {len(body_bytes)}",
        "Accept: text/html,application/xhtml+xml,*/*;q=0.8",
        "Connection: keep-alive",
        "",
        "",
    ]
    return "\r\n".join(req_lines).encode("ascii") + body_bytes


def open_prewarmed_socket(host: str) -> http.client.HTTPSConnection:
    conn = http.client.HTTPSConnection(host, 443, timeout=10)
    conn.connect()
    if conn.sock:
        conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    # Warmup TLS + HTTP keep-alive agar socket benar-benar siap di edge Google
    conn.request("HEAD", "/generate_204", headers={"User-Agent": USER_AGENT, "Connection": "keep-alive"})
    resp = conn.getresponse()
    resp.read()
    return conn


def run_war_job(job: dict):
    cancel_evt: threading.Event = job["cancel_event"]
    target_url: str = job["target_url"]
    target_ms: float = job["target_ms"]
    shots: list = job["shots"]

    parsed = urllib.parse.urlparse(target_url)
    host = parsed.hostname
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")

    # Pre-encode semua HTTP payload sebelum standby agar 0ms CPU overhead saat tembak
    raw_requests = [build_raw_post_bytes(host, path, s["body"]) for s in shots]
    first_offset = min(s["offsetMs"] for s in shots)
    first_fire_ms = target_ms + first_offset

    job["state"] = "standby"
    while not cancel_evt.is_set():
        rem = first_fire_ms - get_google_now_ms()
        if rem <= 2500:
            break
        # Re-sync Google TrueTime sekali lagi di T - 15 detik agar nol drift
        if 12000 <= rem <= 16000 and not job.get("resynced"):
            job["resynced"] = True
            try:
                sync_google_time(force=True, num_samples=2)
            except Exception:
                pass
        time.sleep(min(0.1, max(0.01, (rem - 2500) / 1000.0)))

    if cancel_evt.is_set():
        job["state"] = "cancelled"
        return

    job["state"] = "prewarming"
    conns = [None] * len(shots)

    def _warm(idx):
        try:
            conns[idx] = open_prewarmed_socket(host)
        except Exception:
            conns[idx] = None

    warm_threads = [threading.Thread(target=_warm, args=(i,), daemon=True) for i in range(len(shots))]
    for t in warm_threads:
        t.start()
    for t in warm_threads:
        t.join(timeout=2.0)

    warmed_count = sum(1 for c in conns if c is not None)
    job["warmed_sockets"] = warmed_count

    if cancel_evt.is_set():
        for c in conns:
            if c:
                try:
                    c.close()
                except Exception:
                    pass
        job["state"] = "cancelled"
        return

    # Anchor monotonic perf_counter to Google time for sub-ms scheduling
    job["state"] = "armed"
    anchor_google_ms = get_google_now_ms()
    anchor_perf = time.perf_counter()

    results = [None] * len(shots)

    def _fire_shot(idx):
        shot = shots[idx]
        shot_target_ms = target_ms + shot["offsetMs"]
        target_perf = anchor_perf + (shot_target_ms - anchor_google_ms) / 1000.0

        while not cancel_evt.is_set():
            left = target_perf - time.perf_counter()
            if left <= 0.020:
                break
            time.sleep(min(0.02, left - 0.015))

        if cancel_evt.is_set():
            return

        # Busy-wait the final 20ms to avoid OS timer jitter
        while time.perf_counter() < target_perf:
            pass

        sent_google_ms = get_google_now_ms()
        t_send = time.perf_counter()
        conn = conns[idx]
        try:
            if conn is None or conn.sock is None:
                conn = open_prewarmed_socket(host)
            conn.sock.sendall(raw_requests[idx])
            resp = http.client.HTTPResponse(conn.sock)
            resp.begin()
            status = resp.status
            g_date = resp.getheader("Date") or ""
            resp.read()
            latency_ms = round((time.perf_counter() - t_send) * 1000)
            g_wib = ""
            if g_date:
                try:
                    g_dt = email.utils.parsedate_to_datetime(g_date).astimezone(WIB_TZ)
                    g_wib = g_dt.strftime("%H:%M:%S")
                except Exception:
                    g_wib = g_date
            results[idx] = {
                "index": idx + 1,
                "label": shot.get("label", ""),
                "offsetMs": shot["offsetMs"],
                "sentWib": format_wib_ms(sent_google_ms),
                "status": status,
                "latencyMs": latency_ms,
                "googleTimeWib": g_wib,
                "ok": 200 <= status < 400,
            }
        except Exception as e:
            results[idx] = {
                "index": idx + 1,
                "label": shot.get("label", ""),
                "offsetMs": shot["offsetMs"],
                "sentWib": format_wib_ms(sent_google_ms),
                "status": 0,
                "latencyMs": round((time.perf_counter() - t_send) * 1000),
                "googleTimeWib": "",
                "ok": False,
                "error": str(e),
            }
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    fire_threads = [threading.Thread(target=_fire_shot, args=(i,), daemon=True) for i in range(len(shots))]
    for t in fire_threads:
        t.start()
    for t in fire_threads:
        t.join(timeout=15)

    if cancel_evt.is_set():
        job["state"] = "cancelled"
        return

    job["results"] = [r for r in results if r is not None]
    job["state"] = "done"


class GFormHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        # Jangan spam log untuk polling /api/war/status atau /api/ping
        if args and isinstance(args[0], str) and ("/api/war/status" in args[0] or "/api/ping" in args[0]):
            return
        super().log_message(format, *args)

    def do_GET(self):
        parsed_path = urllib.parse.urlparse(self.path)
        if parsed_path.path == "/api/fetch-form":
            self.handle_fetch_form(parsed_path.query)
            return
        if parsed_path.path == "/api/time":
            self.handle_time(parsed_path.query)
            return
        if parsed_path.path == "/api/ping":
            self.handle_ping()
            return
        if parsed_path.path == "/api/war/status":
            self.handle_war_status(parsed_path.query)
            return
        super().do_GET()

    def do_POST(self):
        parsed_path = urllib.parse.urlparse(self.path)
        if parsed_path.path == "/api/war/fire":
            self.handle_war_fire()
            return
        if parsed_path.path == "/api/war/cancel":
            self.handle_war_cancel()
            return
        self.send_json(404, {"ok": False, "error": "Endpoint tidak ditemukan."})

    def read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_time(self, query_string: str):
        params = urllib.parse.parse_qs(query_string)
        force = (params.get("force") or ["0"])[0] == "1"
        req_start = time.perf_counter()
        try:
            info = sync_google_time(force=force)
            server_time_ms = round(time.time() * 1000.0 + info["offset_ms"])
            proc_ms = max(0, round((time.perf_counter() - req_start) * 1000))
            self.send_json(
                200,
                {
                    "ok": True,
                    "serverTimeMs": server_time_ms,
                    "googleOffsetMs": info["offset_ms"],
                    "rttMs": info["rtt_ms"],
                    "samples": info["samples"],
                    "procMs": proc_ms,
                    "wib": format_wib_ms(server_time_ms),
                },
            )
        except Exception as e:
            self.send_json(502, {"ok": False, "error": f"Gagal sinkronisasi waktu Google: {e}"})

    def handle_ping(self):
        try:
            ping_ms = measure_google_ping_ms()
            self.send_json(200, {"ok": True, "pingMs": ping_ms})
        except Exception as e:
            self.send_json(502, {"ok": False, "error": str(e)})

    def handle_war_fire(self):
        try:
            data = self.read_json_body()
            target_url = (data.get("targetUrl") or "").strip()
            target_ms = float(data.get("targetMs") or 0)
            shots = data.get("shots") or []

            if not is_allowed_gform_url(target_url):
                self.send_json(400, {"ok": False, "error": "URL target bukan Google Form yang valid."})
                return
            if not shots or len(shots) > 15:
                self.send_json(400, {"ok": False, "error": "Jumlah tembakan harus antara 1 sampai 15."})
                return

            sync_google_time(force=False)

            job_id = uuid.uuid4().hex[:10]
            job = {
                "id": job_id,
                "target_url": target_url,
                "target_ms": target_ms,
                "shots": shots,
                "state": "standby",
                "warmed_sockets": 0,
                "results": [],
                "cancel_event": threading.Event(),
            }
            with _jobs_lock:
                # Batalkan job lama yang masih jalan agar tidak bentrok
                for old in _war_jobs.values():
                    if old["state"] in ("standby", "prewarming", "armed"):
                        old["cancel_event"].set()
                _war_jobs[job_id] = job

            threading.Thread(target=run_war_job, args=(job,), daemon=True).start()
            self.send_json(200, {"ok": True, "jobId": job_id, "googleOffsetMs": _time_cache["offset_ms"]})
        except Exception as e:
            self.send_json(500, {"ok": False, "error": f"Gagal menjadwalkan war: {e}"})

    def handle_war_status(self, query_string: str):
        params = urllib.parse.parse_qs(query_string)
        job_id = (params.get("id") or [""])[0]
        with _jobs_lock:
            job = _war_jobs.get(job_id)
        if not job:
            self.send_json(404, {"ok": False, "error": "Job tidak ditemukan."})
            return
        self.send_json(
            200,
            {
                "ok": True,
                "id": job["id"],
                "state": job["state"],
                "warmedSockets": job["warmed_sockets"],
                "totalShots": len(job["shots"]),
                "results": job["results"],
            },
        )

    def handle_war_cancel(self):
        try:
            data = self.read_json_body()
            job_id = data.get("jobId")
            with _jobs_lock:
                if job_id and job_id in _war_jobs:
                    _war_jobs[job_id]["cancel_event"].set()
                else:
                    for job in _war_jobs.values():
                        job["cancel_event"].set()
            self.send_json(200, {"ok": True})
        except Exception as e:
            self.send_json(500, {"ok": False, "error": str(e)})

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
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "5500"))
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    try:
        server = ReusableThreadingHTTPServer((host, port), GFormHandler)
    except OSError as e:
        print(f"Gagal menjalankan server di port {port}: {e}", flush=True)
        print(f"Coba port lain, contoh: python3 server.py {port + 1}", flush=True)
        sys.exit(1)

    print(f"War GForm Pro Engine berjalan di: http://{host}:{port}", flush=True)

    def _bg_sync():
        print("Sinkronisasi awal Google TrueTime (WIB)...", flush=True)
        try:
            info = sync_google_time(force=True, num_samples=3)
            print(
                f"Google TrueTime siap! Offset: {info['offset_ms']:+.1f}ms | RTT: {info['rtt_ms']}ms ({info['samples']} sampel)",
                flush=True,
            )
        except Exception as e:
            print(f"Peringatan sync awal gagal (akan dicoba ulang otomatis): {e}", flush=True)

    threading.Thread(target=_bg_sync, daemon=True).start()
    print("Tekan Ctrl+C untuk berhenti.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
        server.server_close()


if __name__ == "__main__":
    main()
