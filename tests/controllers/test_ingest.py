import json

import pytest
from conftest import make_pdf
from fakes import FakeCatalog, FakeDownloader, FakeLLM, FakeTranscriber

from n64bot.controllers.ingest import run_ingest
from n64bot.models.catalog import ManualRef
from n64bot.models.pages import PageText, page_path, write_page
from n64bot.models.store import ManualStore, chunk_pages
from n64bot.services.transcriber import estimate_cost

ALPHA = ManualRef("Alpha Quest", "alpha-quest", "src-a", pdf_url="alpha.pdf")
TET = ManualRef("Tetrisphere", "tetrisphere", "src-t", pdf_url="tet.pdf")
TET_HOCR = ManualRef(
    "Tetrisphere", "tetrisphere", "src-t", pdf_url="tet.pdf", hocr_url="tet_hocr.html"
)
HOCR = (
    b"<div class='ocr_page'><span class='ocr_line'>"
    b"<span class='ocrx_word'>Hi</span></span></div>"
)
OK = ([PageText(1, "Press **A** to jump", "gemini")], [])


@pytest.fixture
def pdf(tmp_path):
    return make_pdf(tmp_path / "src.pdf", 2).read_bytes()


def _run(settings, refs, files, results, store=None, out=None, **kw):
    transcriber = FakeTranscriber(results)
    store = store or ManualStore(settings, FakeLLM())
    report = run_ingest(
        catalog=FakeCatalog(refs),
        downloader=FakeDownloader(files),
        transcriber=transcriber,
        store=store,
        settings=settings,
        out=out or (lambda m: None),
        **kw,
    )
    return report, store, transcriber


def _saved_report(settings):
    return json.loads((settings.data_dir / "ingest_failures.json").read_text())


def test_ingest_prints_cost_before_transcribing(settings, pdf):
    log = []

    class LoggingTranscriber(FakeTranscriber):
        def transcribe(self, *a):
            log.append("TRANSCRIBE")
            return super().transcribe(*a)

    run_ingest(
        catalog=FakeCatalog([ALPHA, TET]),
        downloader=FakeDownloader({"alpha.pdf": pdf, "tet.pdf": pdf}),
        transcriber=LoggingTranscriber({"alpha-quest": OK, "tetrisphere": OK}),
        store=ManualStore(settings, FakeLLM()),
        settings=settings,
        out=log.append,
    )
    cost_idx = next(i for i, m in enumerate(log) if "Estimated Gemini cost: $" in m)
    assert cost_idx < log.index("TRANSCRIBE")
    assert "4 pages" in log[cost_idx]


def test_ingest_estimate_counts_only_pending_pages(settings, pdf):
    # Page 1 is finished; page 2 fell back to OCR, so Gemini retries it.
    write_page(page_path(settings, "tetrisphere", 1), PageText(1, "done", "gemini"))
    write_page(page_path(settings, "tetrisphere", 2), PageText(2, "scan", "ocr"))
    log = []
    _run(
        settings,
        [ALPHA, TET],
        {"alpha.pdf": pdf, "tet.pdf": pdf},
        {"alpha-quest": OK, "tetrisphere": OK},
        out=log.append,
    )
    assert "4 pages, 3 to transcribe" in log[0]
    assert f"${estimate_cost(3, settings):.2f}" in log[0]


def test_ingest_continues_after_manual_failure(settings, pdf):
    report, store, _ = _run(
        settings,
        [ALPHA, TET],
        {"alpha.pdf": RuntimeError("404"), "tet.pdf": pdf},
        {"tetrisphere": OK},
    )
    assert report.indexed == ["tetrisphere"]
    assert report.failed_manuals == {"alpha-quest": "404"}
    assert store.games() == [("tetrisphere", "Tetrisphere")]


def test_ingest_continues_after_transcriber_error(settings, pdf):
    report, _, _ = _run(
        settings,
        [ALPHA, TET],
        {"alpha.pdf": pdf, "tet.pdf": pdf},
        {"alpha-quest": RuntimeError("boom"), "tetrisphere": OK},
    )
    assert report.indexed == ["tetrisphere"]
    assert report.failed_manuals == {"alpha-quest": "boom"}


def test_ingest_only_filters(settings, pdf):
    report, _, _ = _run(
        settings, [ALPHA, TET], {"tet.pdf": pdf}, {"tetrisphere": OK}, only="TETRIS"
    )
    assert report.indexed == ["tetrisphere"]
    assert report.failed_manuals == {}


def test_ingest_only_prefers_exact_slug(settings, pdf):
    quake = ManualRef("Quake", "quake", "src-q", pdf_url="q.pdf")
    quake2 = ManualRef("Quake II", "quake-ii", "src-q2", pdf_url="q2.pdf")
    report, _, _ = _run(
        settings, [quake2, quake], {"q.pdf": pdf}, {"quake": OK}, only="quake"
    )
    assert report.indexed == ["quake"]
    assert report.failed_manuals == {}


def test_ingest_limit(settings, pdf):
    report, _, _ = _run(
        settings, [ALPHA, TET], {"alpha.pdf": pdf}, {"alpha-quest": OK}, limit=1
    )
    assert report.indexed == ["alpha-quest"]
    assert report.failed_manuals == {}


def test_ingest_unresolved_ref_recorded(settings):
    ghost = ManualRef("Ghost", "ghost", "src-g")
    report, _, _ = _run(settings, [ghost], {}, {})
    assert report.failed_manuals == {"ghost": "could not resolve manual files"}
    assert report.indexed == []


def test_ingest_passes_parsed_hocr_to_transcriber(settings, pdf):
    _, _, transcriber = _run(
        settings, [TET_HOCR], {"tet.pdf": pdf, "tet_hocr.html": HOCR}, {"tetrisphere": OK}
    )
    assert [c["hocr"] for c in transcriber.calls] == [{1: "Hi"}]


def test_ingest_continues_without_hocr(settings, pdf):
    report, _, transcriber = _run(
        settings,
        [TET_HOCR],
        {"tet.pdf": pdf, "tet_hocr.html": RuntimeError("404")},
        {"tetrisphere": OK},
    )
    assert report.indexed == ["tetrisphere"]
    assert [c["hocr"] for c in transcriber.calls] == [None]


def test_ingest_reports_ocr_pages(settings, pdf):
    pages = [PageText(1, "text", "ocr"), PageText(2, "t", "gemini")]
    report, _, _ = _run(settings, [TET], {"tet.pdf": pdf}, {"tetrisphere": (pages, [])})
    assert report.ocr_pages == {"tetrisphere": [1]}
    assert _saved_report(settings)["ocr_pages"] == {"tetrisphere": [1]}


def test_ingest_no_chunks_does_not_wipe_index(settings, pdf):
    store = ManualStore(settings, FakeLLM())
    store.replace_game(
        "tetrisphere",
        chunk_pages("tetrisphere", "Tetrisphere", [PageText(1, "old text", "gemini")]),
    )
    report, _, _ = _run(
        settings, [TET], {"tet.pdf": pdf}, {"tetrisphere": ([], [1, 2])}, store=store
    )
    assert report.indexed == []
    assert report.failed_manuals == {"tetrisphere": "no pages transcribed"}
    assert report.failed_pages == {"tetrisphere": [1, 2]}
    assert store.games() == [("tetrisphere", "Tetrisphere")]
