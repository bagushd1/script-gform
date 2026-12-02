import threading
import unittest
from unittest.mock import patch

import server


class ServerTests(unittest.TestCase):
    def test_is_allowed_gform_url(self):
        self.assertTrue(server.is_allowed_gform_url("https://docs.google.com/forms/d/e/123/viewform"))
        self.assertTrue(server.is_allowed_gform_url("https://forms.gle/abc123"))
        self.assertTrue(server.is_allowed_gform_url("http://docs.google.com/forms/d/e/123/formResponse"))
        self.assertFalse(server.is_allowed_gform_url("https://evil.com/forms/d/e/123/viewform"))
        self.assertFalse(server.is_allowed_gform_url("ftp://docs.google.com/forms/d/e/123/viewform"))
        self.assertFalse(server.is_allowed_gform_url("javascript:alert(1)"))

    def test_normalize_fetch_url(self):
        self.assertEqual(
            server.normalize_fetch_url("  forms.gle/xyz "),
            "https://forms.gle/xyz",
        )
        self.assertEqual(
            server.normalize_fetch_url("https://docs.google.com/forms/d/e/123/formResponse"),
            "https://docs.google.com/forms/d/e/123/viewform",
        )

    def test_build_raw_post_bytes(self):
        body = "entry.1=Budi+%C3%A9"
        raw = server.build_raw_post_bytes("docs.google.com", "/forms/d/e/123/formResponse", body)
        header_bytes, body_bytes = raw.split(b"\r\n\r\n", 1)
        headers = header_bytes.decode("ascii")
        self.assertIn("POST /forms/d/e/123/formResponse HTTP/1.1", headers)
        self.assertIn("Host: docs.google.com", headers)
        self.assertIn(f"Content-Length: {len(body.encode('utf-8'))}", headers)
        self.assertEqual(body_bytes, body.encode("utf-8"))

    def test_format_wib_ms(self):
        # 2026-12-02 00:00:00.042 UTC == 07:00:00.042 WIB
        epoch_ms = 1796169600000.0 + 42.0
        self.assertEqual(server.format_wib_ms(epoch_ms), "07:00:00.042")

    def test_run_war_job_cancel_in_standby(self):
        cancel_evt = threading.Event()
        cancel_evt.set()
        job = {
            "id": "t1",
            "target_url": "https://docs.google.com/forms/d/e/123/formResponse",
            "target_ms": 9999999999999.0,
            "shots": [{"offsetMs": 0, "body": "entry.1=a", "label": ""}],
            "state": "standby",
            "warmed_sockets": 0,
            "results": [],
            "cancel_event": cancel_evt,
        }
        server.run_war_job(job)
        self.assertEqual(job["state"], "cancelled")

    def test_run_war_job_prewarms_at_2500ms(self):
        cancel_evt = threading.Event()
        job = {
            "id": "t2",
            "target_url": "https://docs.google.com/forms/d/e/123/formResponse",
            "target_ms": 10000.0,
            "shots": [{"offsetMs": 0, "body": "entry.1=a", "label": ""}],
            "state": "standby",
            "warmed_sockets": 0,
            "results": [],
            "cancel_event": cancel_evt,
        }
        # First call: 7000ms (rem = 3000ms > 2500ms -> stay standby)
        # Second call: 7600ms (rem = 2400ms <= 2500ms -> break to prewarming)
        times = iter([7000.0, 7600.0])

        def fake_now():
            return next(times, 7600.0)

        def fake_prewarm(_host):
            cancel_evt.set()
            return None

        with patch.object(server, "get_google_now_ms", side_effect=fake_now), \
             patch.object(server, "open_prewarmed_socket", side_effect=fake_prewarm), \
             patch.object(server.time, "sleep", return_value=None):
            server.run_war_job(job)

        self.assertEqual(job["state"], "cancelled")


if __name__ == "__main__":
    unittest.main()
