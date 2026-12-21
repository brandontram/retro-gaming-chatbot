"""HTTP request shapes."""
from __future__ import annotations

from pydantic import BaseModel


class GameBody(BaseModel):
    slug: str


class AskBody(BaseModel):
    question: str
