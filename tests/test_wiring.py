"""The real services wired together, with only HTTP and the LLM faked."""
import json

import httpx
import respx
from conftest import make_pdf
from fakes import FakeLLM
from fastapi.testclient import TestClient

from n64bot.controllers.ingest import run_ingest
from n64bot.main import build_app, build_ingest
from n64bot.models.pages import PageText
from n64bot.models.store import ManualStore, chunk_pages
from n64bot.services.archive import SHEET_CSV_URL

BASE = "https://ia800206.us.archive.org/22/items/Nintendo64GameManuals/"


@respx.mock
def test_ingest_wiring_indexes_games(settings, tmp_path):
    pdf = make_pdf(tmp_path / "src.pdf", 2).read_bytes()
    respx.get(SHEET_CSV_URL).respond(
        text=f"Alpha Quest,{BASE}Alpha_Quest.pdf\nTetrisphere,{BASE}Tetrisphere.pdf\n"
    )
    respx.get("https://archive.org/metadata/Nintendo64GameManuals").respond(json={"files": []})
    respx.get(f"{BASE}Alpha_Quest.pdf").respond(content=pdf)
    respx.get(f"{BASE}Tetrisphere.pdf").respond(content=pdf)
    llm = FakeLLM(default="Press **A** to jump")
    with httpx.Client(follow_redirects=True) as client:
        report = run_ingest(
            **build_ingest(settings, llm, client), settings=settings, out=lambda m: None
        )
    assert sorted(report.indexed) == ["alpha-quest", "tetrisphere"]
    assert [s for s, _ in ManualStore(settings, llm).games()] == ["alpha-quest", "tetrisphere"]
    assert json.loads((settings.data_dir / "ingest_failures.json").read_text())["indexed"]


def test_serve_wiring_answers_from_indexed_game(settings):
    llm = FakeLLM(["Press **A**."])
    ManualStore(settings, llm).replace_game(
        "banjo", chunk_pages("banjo", "Banjo", [PageText(1, "Press A to jump.", "gemini")])
    )
    client = TestClient(build_app(settings, llm))
    client.put("/api/game", json={"slug": "banjo"})
    r = client.post("/api/ask", json={"question": "how do I jump?"})
    assert r.json() == {"answer": "Press **A**."}
    assert "Press A to jump." in llm.generate_calls[0]["prompt"]
    assert settings.state_path.exists()
