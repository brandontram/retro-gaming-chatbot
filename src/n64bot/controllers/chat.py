"""Chat routes of the web app."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from n64bot.config import Settings
from n64bot.models.state import StateStore
from n64bot.models.store import ManualStore
from n64bot.services.answerer import ANSWER_ERROR, AnswerError, answer
from n64bot.services.llm import LLM
from n64bot.views import STATIC_DIR
from n64bot.views.schemas import AskBody, GameBody

MAX_QUESTION = 500


def create_app(settings: Settings, llm: LLM, store: ManualStore, state: StateStore) -> FastAPI:
    app = FastAPI()

    def active() -> tuple[str, str] | None:
        slug = state.active_game()
        if slug is None:
            return None
        title = dict(store.games()).get(slug)
        return (slug, title) if title is not None else None

    def state_payload() -> dict:
        game = active()
        if game is None:
            return {"game": None, "history": []}
        return {
            "game": {"slug": game[0], "title": game[1]},
            "history": [
                {"question": e.question, "answer": e.answer} for e in state.history()
            ],
        }

    @app.get("/api/games")
    def games(q: str = ""):
        needle = q.strip().lower()
        return [
            {"slug": s, "title": t}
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
            reply = answer(
                question,
                slug=slug,
                title=title,
                history=state.history(),
                store=store,
                llm=llm,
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
