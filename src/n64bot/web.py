"""FastAPI web app for the N64 manual chatbot."""
from __future__ import annotations

import socket

import uvicorn

from n64bot.config import load_settings
from n64bot.controllers.chat import create_app
from n64bot.models.state import StateStore
from n64bot.models.store import ManualStore
from n64bot.services.answerer import GroundedAnswerer
from n64bot.services.llm import GeminiLLM


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def serve() -> None:
    settings = load_settings()
    llm = GeminiLLM(settings)
    store = ManualStore(settings, llm)
    state = StateStore(settings.state_path)
    app = create_app(store, state, GroundedAnswerer(llm, store))
    print(f"N64 Manual Bot on your Wi-Fi: http://{lan_ip()}:{settings.port}")
    uvicorn.run(app, host=settings.host, port=settings.port)
