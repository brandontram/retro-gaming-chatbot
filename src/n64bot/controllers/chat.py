"""Chat routes of the web app."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from n64bot.models.state import StateStore
from n64bot.models.store import ManualStore
from n64bot.services.answerer import ANSWER_ERROR, Answerer, AnswerError
from n64bot.views import STATIC_DIR
from n64bot.views.schemas import AskBody, GameBody, game_json, state_json

MAX_QUESTION = 500


def create_app(store: ManualStore, state: StateStore, answerer: Answerer) -> FastAPI:
    app = FastAPI()

    def active() -> tuple[str, str] | None:
        slug = state.active_game()
        if slug is None:
            return None
        title = dict(store.games()).get(slug)
        return (slug, title) if title is not None else None

    def state_payload() -> dict:
        return state_json(active(), state.history())

    @app.get("/api/games")
    def games(q: str = ""):
        needle = q.strip().lower()
        return [
            game_json(s, t)
            for s, t in store.games()
            if needle in t.lower()
        ]

    @app.get("/api/state")
    def get_state():
        return state_payload()

    @app.put("/api/game")
    def set_game(body: GameBody):
        if body.slug not in dict(store.games()):
            raise HTTPException(404, "Unknown game.")
        state.set_game(body.slug)
        return state_payload()

    @app.post("/api/ask")
    def ask(body: AskBody):
        question = body.question.strip()
        if not question or len(question) > MAX_QUESTION:
            raise HTTPException(422, f"Question must be 1-{MAX_QUESTION} characters.")
        game = active()
        if game is None:
            raise HTTPException(409, "Pick a game first.")
        slug, title = game
        try:
            reply = answerer.answer(
                question, slug=slug, title=title, history=state.history()
            )
        except AnswerError:
            raise HTTPException(502, ANSWER_ERROR)
        state.append_if(slug, question, reply)
        return {"answer": reply}

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
