"""The real services wired together, with only HTTP and the LLM faked."""
import json

import httpx
import respx
from conftest import make_pdf
from fakes import FakeLLM

from n64bot.controllers.ingest import run_ingest
from n64bot.models.store import ManualStore
from n64bot.services.archive import SHEET_CSV_URL, ArchiveCatalog, ArchiveDownloader
from n64bot.services.transcriber import GeminiTranscriber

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
    store = ManualStore(settings, llm)
    with httpx.Client(follow_redirects=True) as client:
        report = run_ingest(
            catalog=ArchiveCatalog(settings, client),
            downloader=ArchiveDownloader(client),
            transcriber=GeminiTranscriber(llm, settings),
            store=store,
            settings=settings,
            out=lambda m: None,
        )
    assert sorted(report.indexed) == ["alpha-quest", "tetrisphere"]
    assert [s for s, _ in store.games()] == ["alpha-quest", "tetrisphere"]
    assert json.loads((settings.data_dir / "ingest_failures.json").read_text())["indexed"]
