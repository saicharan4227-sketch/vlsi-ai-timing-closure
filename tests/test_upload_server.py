import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from scripts.upload_server import DashboardHandler


class UploadServerTests(unittest.TestCase):
    def test_serves_dashboard_assets_with_browser_content_types(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dashboard = root / "dashboard"
            dashboard.mkdir()
            (dashboard / "index.html").write_text("<h1>Dashboard</h1>", encoding="utf-8")
            (dashboard / "app.js").write_text("console.log('ready');", encoding="utf-8")
            server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)

            with patch("scripts.upload_server.ROOT", root):
                thread.start()
                try:
                    base = f"http://127.0.0.1:{server.server_port}"
                    with urllib.request.urlopen(f"{base}/dashboard/") as response:
                        self.assertEqual(response.status, 200)
                        self.assertIn("text/html", response.headers["Content-Type"])
                        self.assertIn("Dashboard", response.read().decode("utf-8"))
                    with urllib.request.urlopen(f"{base}/dashboard/app.js") as response:
                        self.assertEqual(response.status, 200)
                        self.assertIn("javascript", response.headers["Content-Type"])
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=3)

    def test_blocks_paths_outside_the_dashboard_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dashboard = root / "dashboard"
            dashboard.mkdir()
            (root / "private.txt").write_text("not served", encoding="utf-8")
            server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)

            with patch("scripts.upload_server.ROOT", root):
                thread.start()
                try:
                    base = f"http://127.0.0.1:{server.server_port}"
                    request = urllib.request.Request(
                        f"{base}/dashboard/../private.txt",
                        headers={"Connection": "close"},
                    )
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(request)
                    self.assertEqual(error.exception.code, 404)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
