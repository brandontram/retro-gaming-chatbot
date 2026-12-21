"""HTTP request and response shapes."""
from __future__ import annotations

from pydantic import BaseModel

from n64bot.models.state import Exchange


class GameBody(BaseModel):
    slug: str


class AskBody(BaseModel):
    question: str


def game_json(slug: str, title: str) -> dict:
    return {"slug": slug, "title": title}


def state_json(game: tuple[str, str] | None, history: list[Exchange]) -> dict:
    if game is None:
        return {"game": None, "history": []}
    return {
        "game": game_json(*game),
        "history": [{"question": e.question, "answer": e.answer} for e in history],
    }
