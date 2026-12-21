"""Entry points: build the real objects and wire them together."""
from __future__ import annotations

import logging
import socket
import sys

import httpx
import uvicorn
from fastapi import FastAPI

from n64bot.config import Settings, load_settings
from n64bot.controllers.chat import create_app
from n64bot.controllers.ingest import run_ingest
from n64bot.models.state import StateStore
from n64bot.models.store import ManualStore
from n64bot.services.answerer import GroundedAnswerer
from n64bot.services.archive import ArchiveCatalog, ArchiveDownloader
from n64bot.services.llm import LLM, GeminiLLM
from n64bot.services.transcriber import GeminiTranscriber
from n64bot.views.cli import parse_args, print_report

# A question makes up to 3 Gemini calls (rewrite, embed, answer). Together they must
# finish before the browser gives up (ASK_TIMEOUT_MS in views/static/app.js).
CHAT_TIMEOUT_S = 20
CHAT_ATTEMPTS = 1


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def build_app(settings: Settings, llm: LLM) -> FastAPI:
    store = ManualStore(settings, llm)
    state = StateStore(settings.state_path)
    return create_app(store, state, GroundedAnswerer(llm, store))


def chat_llm(settings: Settings) -> GeminiLLM:
    return GeminiLLM(settings, timeout_s=CHAT_TIMEOUT_S, attempts=CHAT_ATTEMPTS)


def serve() -> None:
    settings = load_settings()
    app = build_app(settings, chat_llm(settings))
    print(f"N64 Manual Bot on your Wi-Fi: http://{lan_ip()}:{settings.port}")
    uvicorn.run(app, host=settings.host, port=settings.port)


def build_ingest(settings: Settings, llm: LLM, client: httpx.Client) -> dict:
    """The collaborators `run_ingest` needs, keyed by argument name."""
    return {
        "catalog": ArchiveCatalog(settings, client),
        "downloader": ArchiveDownloader(client),
        "transcriber": GeminiTranscriber(llm, settings),
        "store": ManualStore(settings, llm),
    }


def ingest() -> None:
    args = parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # progress shows up when piped to a log
    logging.basicConfig(level=logging.INFO)
    for noisy in ("httpx", "httpcore", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    settings = load_settings()
    llm = GeminiLLM(settings)
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        collaborators = build_ingest(settings, llm, client)
        report = run_ingest(
            **collaborators, settings=settings, only=args.game, limit=args.limit
        )
    print_report(report, settings)


if __name__ == "__main__":
    ingest()
