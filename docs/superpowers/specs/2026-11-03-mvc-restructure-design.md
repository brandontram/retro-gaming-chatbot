# MVC Restructure Design

Date: 2026-11-03
Status: Approved 2026-12-21

## Goal

Make the code easier to test by reorganizing `src/n64bot/` into model / view /
controller layers plus a service layer, and by passing the ingest pipeline's
collaborators in as arguments (dependency injection) instead of building or
calling them directly inside the pipeline.

**Behavior stays exactly the same.** Code is moved or split and gets new
constructor/function signatures. No user-visible behavior, JSON shape, CLI
output, command name or environment variable changes. The change is meant to be
mechanical and land quickly, because the follow-up rename PR touches every
moved file again.

## Why

The chat side is already easy to test: `create_app` takes its dependencies as
arguments, and `FakeLLM` stands in for Gemini. The ingest side is not:
`run_ingest` builds its own `ManualStore` and calls `load_catalog`, `download`
and `transcribe_manual` directly. As a result its tests mock every HTTP call with
`respx` and monkeypatch module internals (`transcribe.RETRY_BASE_DELAY`,
`ingest.transcribe_manual`). Folders alone would not fix that. Dependency
injection does, and the MVC + service layout gives every piece an obvious home.

## Out of scope

- Renaming the `n64bot` package, the `n64-*` commands, the `N64_*` env vars or the
  UI title. That is a separate PR before the multi-console work.
- Any behavior change, bug fix or new feature.
- Frontend changes (`app.js`, `index.html`, `style.css`).
- Ingesting the 5 missing manuals.
- Designing for multi-console now. The `CatalogSource` and `Answerer`
  signatures are expected to change in the multi-console PR (a console per
  game, one sheet per console, console-aware prompts); don't over-engineer them
  here.

## Layers and dependency rule

| Layer | Purpose | May import (inside `n64bot`) |
|---|---|---|
| `models/` | Data types and persistence (Chroma, JSON files on disk). Any remote work goes through a Protocol that is passed in, never a service import | `config`, other models |
| `services/` | Talking to the outside world (archive.org, Gemini, PDFs) and LLM work | `config`, models, other services |
| `controllers/` | Coordinating models and services for a use case | `config`, models, services, views |
| `views/` | What users see: HTTP request/response shapes, CLI parsing and output, static files | `config`, models |
| `main.py` | Builds the real objects and wires them together | everything |

`config.py` stays at the top level and imports nothing from the package.
`n64bot/__init__.py` and `main.py` are exempt from the rule.

All internal imports are converted to absolute `n64bot.*` form during the move
(today the code mixes `from .catalog import ...` and `from n64bot.config import ...`).

## Module map

| Current | New location | Contents |
|---|---|---|
| `config.py` | `config.py` | unchanged |
| `store.py` | `models/store.py` | `ManualStore`, `Chunk`, `chunk_pages`, plus a new `Embedder` Protocol (see below) |
| `state.py` | `models/state.py` | unchanged: `StateStore`, `Exchange` |
| `catalog.py` | `models/catalog.py` | `ManualRef`, `slugify`, `parse_sheet`, reading/writing `catalog.json` |
| | `services/archive.py` | `SHEET_CSV_URL`, metadata lookups, `resolve`, `ArchiveCatalog`, `ArchiveDownloader` |
| `pages.py` | `services/pdf.py` | `render_pages`, `parse_hocr`, `page_count` |
| | `services/archive.py` | `download` logic, now inside `ArchiveDownloader` |
| `transcribe.py` | `models/pages.py` | `PageText`, `page_path`, the page JSON cache on disk (write/load/list) |
| | `services/transcriber.py` | prompts, retries, thread pool, `transcribe_manual`, `GeminiTranscriber`, `estimate_cost` |
| `llm.py` | `services/llm.py` | unchanged: `LLM`, `GeminiLLM`, `BlockedResponse`, `response_text` |
| `answer.py` | `services/answerer.py` | `rewrite_question`, `answer` (unchanged functions), `Answerer` Protocol, `GroundedAnswerer`, `NOT_IN_MANUAL`, `ANSWER_ERROR`, `AnswerError` |
| `web.py` | `controllers/chat.py` | `create_app` and the routes |
| | `views/schemas.py` | `GameBody`, `AskBody`, `game_json`, `state_json` |
| | `main.py` | `serve`, `build_app`, `lan_ip` |
| `ingest.py` | `models/ingest_report.py` | `IngestReport` dataclass |
| | `controllers/ingest.py` | `run_ingest`, `_select` |
| | `views/cli.py` | `parse_args` (argparse) and `print_report` (the summary printed after ingest) |
| | `main.py` | `ingest`, `build_ingest` |
| `static/` | `views/static/` | unchanged files; `views/__init__.py` exports `STATIC_DIR = Path(__file__).parent / "static"` |

Entry points in `pyproject.toml`:

```toml
n64-ingest = "n64bot.main:ingest"
n64-serve = "n64bot.main:serve"
```

`python -m n64bot.ingest` stops working because the module is gone. Its
replacement is `python -m n64bot.main`, which runs ingest through an
`if __name__ == "__main__": ingest()` guard in `main.py`.

## Models: `Embedder` Protocol

`ManualStore` calls `llm.embed(...)` in `replace_game` and `query`, and today
imports `LLM` from `n64bot.llm`. Under the dependency rule `models/` can't import
`services/`, so `models/store.py` defines its own narrow Protocol:

```python
class Embedder(Protocol):
    def embed(self, texts: list[str], *, task: ...) -> list[list[float]]: ...

class ManualStore:
    def __init__(self, settings: Settings, embedder: Embedder): ...
```

`task` uses the same type as `LLM.embed` today. `GeminiLLM` and `FakeLLM`
already satisfy `Embedder`, so callers keep passing the same objects.

## Ingest: dependency injection

Each Protocol is defined in the service module that provides the real
implementation, following the existing `LLM` Protocol in `services/llm.py`.

| Protocol | Method | Real implementation |
|---|---|---|
| `CatalogSource` | `load() -> list[ManualRef]` | `ArchiveCatalog(settings, client, *, sheet_url=SHEET_CSV_URL)`: today's `load_catalog` (fetch the sheet, resolve URLs, cache `catalog.json`, retry unresolved entries) |
| `Downloader` | `download(url: str, dest: Path) -> Path` | `ArchiveDownloader(client)`: today's `download` (stream to `.part`, skip if `dest` exists) |
| `Transcriber` | `transcribe(slug: str, pdf: Path, hocr: dict[int, str] \| None) -> tuple[list[PageText], list[int]]` | `GeminiTranscriber(llm, settings, *, retry_base_delay=1.0, workers=8)` |

Implementation rules:
- `transcribe_manual` stays a module-level function with its current logic, plus
  a new `retry_base_delay` argument. `GeminiTranscriber.transcribe` is a thin
  delegate. The `failed` list, lock and semaphore stay local to each call, never
  instance attributes, so one shared transcriber can't leak state between
  manuals.
- `ATTEMPTS = 3` stays a module constant. The `RETRY_BASE_DELAY` module constant
  is removed; `1.0` becomes the constructor default.
- `ArchiveCatalog` and `ArchiveDownloader` wrap today's functions the same way.

New controller signature:

```python
def run_ingest(
    *,
    catalog: CatalogSource,
    downloader: Downloader,
    transcriber: Transcriber,
    store: ManualStore,
    settings: Settings,
    only: str | None = None,
    limit: int | None = None,
    out: Callable[[str], None] = print,
) -> IngestReport
```

The two-phase flow (download everything and print the cost estimate, then
transcribe, chunk and index) and its error handling stay the same. The
controller still downloads hOCR through the same `Downloader`, then reads it and
runs `parse_hocr`.

Not abstracted, on purpose:
- `ManualStore` is passed in but has no Protocol. The real store running on
  `FakeLLM` is fast enough for tests.
- `parse_hocr`, `page_count` and `estimate_cost` stay as plain function calls.
  They are pure functions on local data. Controller tests therefore still need
  real PDF files on disk, which `make_pdf` provides.
- Writing `ingest_failures.json` stays in the controller, at
  `settings.data_dir / "ingest_failures.json"`.

## Chat: dependency injection

```python
# services/answerer.py
class Answerer(Protocol):
    def answer(self, question: str, *, slug: str, title: str,
               history: list[Exchange]) -> str: ...

class GroundedAnswerer:
    def __init__(self, llm: LLM, store: ManualStore): ...
```

`rewrite_question` and `answer` stay module-level functions with their current
signatures and logic; `GroundedAnswerer.answer` delegates to `answer(...)`.
Errors are unchanged: `AnswerError` on rewrite, retrieval or generation failures.

```python
# controllers/chat.py
def create_app(store: ManualStore, state: StateStore, answerer: Answerer) -> FastAPI
```

`settings` and `llm` are dropped from `create_app` because no route uses them
directly. Routes, status codes (404, 409, 422, 502), `MAX_QUESTION = 500` and
error messages don't change.

`views/schemas.py` builds the JSON:
- `game_json(slug, title) -> {"slug": ..., "title": ...}`
- `state_json(game: tuple[str, str] | None, history: list[Exchange])` returns
  `{"game": None, "history": []}` when no game is active, otherwise
  `{"game": game_json(...), "history": [{"question": ..., "answer": ...}, ...]}`

The controller decides what to return; the view decides how it looks. The JSON
shape is identical to today's, so `app.js` is untouched.

## Wiring (`main.py`)

Building the real objects is factored into helpers so a test can check the
wiring without starting a server or calling Gemini:

- `build_app(settings, llm) -> FastAPI`: `ManualStore(settings, llm)` →
  `StateStore(settings.state_path)` → `GroundedAnswerer(llm, store)` →
  `create_app(store, state, answerer)`.
- `serve()`: `load_settings()` → `GeminiLLM` → `build_app`, prints
  `N64 Manual Bot on your Wi-Fi: http://<lan_ip>:<port>`, runs uvicorn on
  `settings.host` and `settings.port`.
- `build_ingest(settings, llm, client) -> dict` with `catalog`, `downloader`,
  `transcriber` and `store` keys, holding `ArchiveCatalog`, `ArchiveDownloader`,
  `GeminiTranscriber` and `ManualStore`.
- `ingest()`: `views.cli.parse_args()` (`--game`, `--limit`), logging and
  line-buffered stdout set up as today (INFO level; `httpx`, `httpcore` and
  `google_genai` at WARNING), `load_settings()` → `GeminiLLM` →
  `httpx.Client(timeout=60, follow_redirects=True)` → `build_ingest` →
  `run_ingest(**collaborators, settings=..., only=..., limit=...)` →
  `views.cli.print_report(report, settings)`. The printed summary is identical
  to today's `ingest.main`.

## Tests

Baseline before the change: `uv run pytest -q` → 91 passed.

```
tests/
  fakes.py            FakeLLM (moved from conftest), FakeCatalog, FakeDownloader,
                      FakeTranscriber, FakeAnswerer
  conftest.py         settings fixture, make_pdf
  test_config.py
  test_main.py        lan_ip (moved from test_web.py), entry-point resolution
  test_wiring.py      one real-wiring integration test each for ingest and serve
  test_architecture.py
  models/             test_catalog.py, test_store.py, test_state.py, test_pages.py
  services/           test_archive.py, test_pdf.py, test_transcriber.py,
                      test_answerer.py, test_llm.py
  controllers/        test_chat.py, test_ingest.py
```

### Fakes
- `FakeCatalog(refs)` returns the given refs.
- `FakeDownloader(files: dict[str, bytes | Exception])` writes exactly the bytes
  given for each URL to `dest` (or raises), so a PDF URL gets PDF bytes (from a
  `make_pdf` helper) and an hOCR URL gets real hOCR HTML. URLs not in the dict
  raise.
- `FakeTranscriber(results: dict[str, tuple[list[PageText], list[int]] | Exception])`
  returns or raises per slug.
- `FakeAnswerer(reply: str | Exception | Callable[..., str])` returns the reply,
  raises it, or calls it with the `answer` arguments. The callable form lets the
  late-answer race test switch games mid-answer.

### Where existing tests go
- `services/test_archive.py`: the `respx` catalog-resolution tests from
  `test_catalog.py` and the download tests from `test_pages.py`.
- `models/test_catalog.py`: `parse_sheet`, `slugify` and `catalog.json` tests.
- `services/test_pdf.py`: `render_pages` and `parse_hocr` tests.
- `models/test_pages.py`: the page JSON cache (today tested inside
  `test_transcribe.py`).
- `services/test_transcriber.py`: builds `GeminiTranscriber(..., retry_base_delay=0)`
  instead of monkeypatching.
- `controllers/test_ingest.py`: fakes only, no `respx`, no monkeypatch. Covers
  every scenario in today's `test_ingest.py`.
- `controllers/test_chat.py`: `FakeAnswerer` for route behavior. Must keep
  `test_late_answer_not_appended_to_new_game` (it covers `StateStore.append_if`),
  plus `test_root_serves_html` and `test_manifest_served` on the real
  `create_app`.
- `services/test_answerer.py`: answer logic with `FakeLLM`, including the
  direct `rewrite_question` tests.

### New tests
- **Entry points** (`test_main.py`): read `[project.scripts]` from
  `pyproject.toml` with `tomllib` and resolve each `module:attr` with
  `importlib`, so a typo in an entry point fails the suite.
- **Wiring** (`test_wiring.py`):
  - Ingest: `run_ingest(**build_ingest(settings, FakeLLM(), client), ...)` with
    real `ArchiveCatalog`, `ArchiveDownloader` and `GeminiTranscriber` under
    `respx`. It covers the success path, so no retry delay applies. Replaces today's
    `test_ingest_end_to_end_indexes_games` as the end-to-end check.
  - Serve: `build_app(settings, FakeLLM(...))` under FastAPI's `TestClient`,
    one question answered from an indexed game.
- **Architecture** (`test_architecture.py`): parses every module under
  `src/n64bot/` with `ast`, resolves relative imports (`ImportFrom.level`)
  against the module's package, and counts every import, including those inside
  functions and `if TYPE_CHECKING:` blocks. Fails if any import breaks the
  dependency rule. `n64bot/__init__.py` and `main.py` are exempt. A negative
  test feeds the checker a violating snippet to prove it can fail.

### Proving no lost coverage
- The implementation plan includes a table mapping every existing test to its
  new location and name (or to the test that replaces it).
- The final test count must be at least 91 plus the new tests.
- Before and after the change, run
  `uv run --with pytest-cov pytest --cov=n64bot` and compare line coverage per
  module. `pytest-cov` is not added as a dependency.

## Migration

One PR from a dedicated worktree branch. **Every commit leaves `uv run pytest`
passing: each commit updates the tests it breaks and adds the fakes it first
needs.**

1. **Move unchanged modules.** `git mv` `store.py`, `state.py`, `llm.py` into
   `models/` and `services/`; add the `Embedder` Protocol; convert imports to
   absolute; update test imports.
2. **Split mixed modules, no logic changes.** `catalog.py`, `pages.py`,
   `transcribe.py`, `answer.py` and `web.py` into their new locations; move
   `IngestReport` to `models/`; move `static/` to `views/static/`. `serve`,
   `lan_ip` and ingest's `main` stay where they are (in what's left of
   `web.py` and `ingest.py`) until step 5. Update test imports.
3. **Ingest DI.** Add `CatalogSource`, `Downloader`, `Transcriber` and their
   implementations; remove `RETRY_BASE_DELAY`; change `run_ingest`'s signature.
   Add `FakeCatalog`, `FakeDownloader`, `FakeTranscriber` to `tests/fakes.py`
   and rewrite the ingest and transcriber tests that this breaks.
4. **Chat DI.** Add `Answerer`/`GroundedAnswerer`, the new `create_app`
   signature and the view JSON functions. Add `FakeAnswerer` and rewrite the
   web tests that this breaks.
5. **`main.py`.** Add `main.py` (`serve`, `build_app`, `lan_ip`, `ingest`,
   `build_ingest`, `__main__` guard) and `views/cli.py`; move the entry points;
   delete the old top-level modules. Add the entry-point and wiring tests. Run
   `uv sync` so the console scripts are regenerated.
6. **Test layout.** Move test files into `models/`, `services/` and
   `controllers/`; add `test_architecture.py`.

## Success criteria

- `uv run pytest` passes after every commit.
- Final test count ≥ 91 plus the new tests, every old test is accounted for in
  the mapping table, and per-module coverage does not drop.
- No `monkeypatch.setattr` on module attributes anywhere in `tests/`.
- `respx` is used only in `tests/services/test_archive.py` and
  `tests/test_wiring.py`.
- `test_architecture.py` enforces the dependency rule.
- Manual check after `uv sync`: `uv run n64-serve` starts and answers a question
  for an indexed game; `uv run n64-ingest --game <already-indexed slug>`
  finishes without re-transcribing or re-downloading. It still calls Gemini to
  embed the chunks, because `replace_game` always re-embeds.
