import importlib
import re
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from n64bot.main import CHAT_ATTEMPTS, CHAT_TIMEOUT_S, chat_llm, lan_ip
from n64bot.views import STATIC_DIR

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_lan_ip_returns_string():
    assert isinstance(lan_ip(), str) and lan_ip()


def test_entry_points_resolve():
    scripts = tomllib.loads(PYPROJECT.read_text())["project"]["scripts"]
    assert set(scripts) == {"n64-ingest", "n64-serve"}
    for target in scripts.values():
        module, attr = target.split(":")
        assert callable(getattr(importlib.import_module(module), attr))


def test_chat_gives_up_before_the_browser():
    js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    browser_s = int(re.search(r"ASK_TIMEOUT_MS = (\d+)", js).group(1)) / 1000
    assert 3 * CHAT_ATTEMPTS * CHAT_TIMEOUT_S < browser_s


def test_chat_llm_does_not_retry(settings, monkeypatch):
    timeouts = []

    class Unavailable(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            timeouts.append(self.headers["X-Server-Timeout"])
            self.send_response(503)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Unavailable) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setenv(
            "GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}"
        )
        with pytest.raises(Exception, match="503"):
            chat_llm(settings).generate("hi")
        server.shutdown()
    assert timeouts == [str(CHAT_TIMEOUT_S)]
