# MVC Restructure Design

Date: 2026-11-03
Status: Draft, awaiting review

## Goal

Make the code easier to test by reorganizing `src/n64bot/` into model / view /
controller layers plus a service layer, and by passing the ingest pipeline's
collaborators in as arguments (dependency injection) instead of building or
calling them directly inside the pipeline.

**Behavior stays exactly the same.** Code is moved or split and gets new
constructor/function signatures. No user-visible behavior, JSON shape, CLI
output, command name or environment variable changes.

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

## Layers and dependency rule

| Layer | Purpose | May import |
|---|---|---|
| `models/` | Data types and local storage (Chroma, JSON files on disk) | `config`, other models |
| `services/` | Talking to the outside world (archive.org, Gemini, PDFs) and LLM work | `config`, models, other services |
| `controllers/` | Coordinating models and services for a use case | `config`, models, services, views |
| `views/` | What users see: HTTP request/response shapes, CLI parsing and output, static files | `config`, models |
| `main.py` | Builds the real objects and wires them together | everything |

`config.py` stays at the top level and imports nothing from the package.

## Module map

| Current | New location | Contents |
|---|---|---|
| `config.py` | `config.py` | unchanged |
| `store.py` | `models/store.py` | unchanged: `ManualStore`, `Chunk`, `chunk_pages` |
| `state.py` | `models/state.py` | unchanged: `StateStore`, `Exchange` |
| `catalog.py` | `models/catalog.py` | `ManualRef`, `slugify`, `parse_sheet`, reading/writing `catalog.json` |
| | `services/archive.py` | `SHEET_CSV_URL`, metadata lookups, `resolve`, `ArchiveCatalog`, `ArchiveDownloader` |
| `pages.py` | `services/pdf.py` | `render_pages`, `parse_hocr`, page counting |
| | `services/archive.py` | `download` logic, now inside `ArchiveDownloader` |
| `transcribe.py` | `models/pages.py` | `PageText`, `page_path`, the page JSON cache on disk (write/load/list) |
| | `services/transcriber.py` | prompts, retries, thread pool, `GeminiTranscriber`, `estimate_cost` |
| `llm.py` | `services/llm.py` | unchanged: `LLM`, `GeminiLLM`, `BlockedResponse`, `response_text` |
| `answer.py` | `services/answerer.py` | `Answerer` Protocol, `GroundedAnswerer`, `NOT_IN_MANUAL`, `ANSWER_ERROR`, `AnswerError` |
| `web.py` | `controllers/chat.py` | `create_app` and the routes |
| | `views/schemas.py` | `GameBody`, `AskBody`, `game_json`, `state_json` |
| | `main.py` | `serve`, `lan_ip` |
| `ingest.py` | `controllers/ingest.py` | `run_ingest`, `IngestReport`, `_select` |
| | `views/cli.py` | `parse_args` (argparse) and `print_report` (the summary printed after ingest) |
| | `main.py` | `ingest` (builds real objects, calls `run_ingest`) |
| `static/` | `views/static/` | unchanged files; `views/__init__.py` exports `STATIC_DIR` |

Entry points in `pyproject.toml`:

```toml
n64-ingest = "n64bot.main:ingest"
n64-serve = "n64bot.main:serve"
```

## Ingest: dependency injection

Each Protocol is defined in the service module that provides the real
implementation, following the existing `LLM` Protocol in `services/llm.py`.

| Protocol | Method | Real implementation |
|---|---|---|
| `CatalogSource` | `load() -> list[ManualRef]` | `ArchiveCatalog(settings, client)`: today's `load_catalog` (fetch the sheet, resolve URLs, cache `catalog.json`, retry unresolved entries) |
| `Downloader` | `download(url: str, dest: Path) -> Path` | `ArchiveDownloader(client)`: today's `download` (stream to `.part`, skip if `dest` exists) |
| `Transcriber` | `transcribe(slug: str, pdf: Path, hocr: dict[int, str] \| None) -> tuple[list[PageText], list[int]]` | `GeminiTranscriber(llm, settings, *, retry_base_delay=1.0, workers=8)`: today's `transcribe_manual` |

`ATTEMPTS = 3` stays a module constant. `RETRY_BASE_DELAY` becomes the
`retry_base_delay` constructor argument with the same default.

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
transcribe, chunk and index) and its error handling stay the same.

Not abstracted, on purpose:
- `ManualStore` is passed in but has no Protocol. The real store running on
  `FakeLLM` is fast enough for tests.
- `parse_hocr`, page counting and `estimate_cost` stay as plain function calls.
  They are pure functions on local data.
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

`GroundedAnswerer` holds today's `answer` and `rewrite_question` logic, unchanged,
and still raises `AnswerError` on rewrite, retrieval or generation failures.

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
shape is byte-for-byte compatible with today's, so `app.js` is untouched.

`main.serve()` builds `load_settings()` → `GeminiLLM` → `ManualStore` →
`StateStore` → `GroundedAnswerer` → `create_app`, prints
`N64 Manual Bot on your Wi-Fi: http://<lan_ip>:<port>`, and runs uvicorn on
`settings.host` and `settings.port`.

`main.ingest()` parses arguments with `views/cli.py` (`--game`, `--limit`), sets
up logging and line-buffered stdout (same settings as today: INFO level, with
`httpx`, `httpcore` and `google_genai` at WARNING), builds `load_settings()` →
`GeminiLLM` → `httpx.Client(timeout=60, follow_redirects=True)` →
`ArchiveCatalog`, `ArchiveDownloader`, `GeminiTranscriber`, `ManualStore`, calls
`run_ingest`, and passes the report to `views/cli.print_report`. The printed
summary is identical to today's `ingest.main`.

## Tests

```
tests/
  fakes.py            FakeLLM (moved from conftest), FakeCatalog, FakeDownloader,
                      FakeTranscriber, FakeAnswerer
  conftest.py         settings fixture, make_pdf
  test_config.py
  test_main.py        lan_ip (moved from test_web.py)
  test_architecture.py
  models/             test_catalog.py, test_store.py, test_state.py, test_pages.py
  services/           test_archive.py, test_pdf.py, test_transcriber.py,
                      test_answerer.py, test_llm.py
  controllers/        test_chat.py, test_ingest.py
```

- `FakeCatalog(refs)` returns the given refs. `FakeDownloader` writes a PDF made
  with `make_pdf` (or raises a configured error for a given URL).
  `FakeTranscriber` returns configured `(pages, failed)` per slug, or raises.
  `FakeAnswerer` returns a configured reply, or raises `AnswerError`.
- `test_transcriber.py` builds `GeminiTranscriber(..., retry_base_delay=0)`
  instead of monkeypatching.
- `controllers/test_ingest.py` uses only fakes: no `respx`, no monkeypatch.
- `controllers/test_chat.py` uses `FakeAnswerer` for route behavior.
  `services/test_answerer.py` keeps covering the answer logic with `FakeLLM`.
- `services/test_archive.py` keeps the existing `respx` tests for real HTTP
  handling (catalog resolution from `test_catalog.py`, download tests from
  `test_pages.py`). `parse_sheet`/`slugify` tests go to
  `models/test_catalog.py`; `render_pages`/`parse_hocr` tests go to
  `services/test_pdf.py`; `models/test_pages.py` covers the page JSON cache
  (today tested inside `test_transcribe.py`).
- `test_architecture.py` parses every module under `src/n64bot/` with `ast` and
  fails if any import breaks the dependency rule above.

Every existing test case is moved or rewritten to cover the same behavior;
none are deleted without a replacement.

## Migration

One PR from a dedicated worktree branch. Each commit leaves `uv run pytest`
passing:

1. Move the unchanged modules (`store.py`, `state.py`, `llm.py`) with `git mv`
   and update imports.
2. Split `catalog.py`, `pages.py`, `transcribe.py` and `web.py` into their new
   locations, without logic changes. Move `static/` to `views/static/`.
3. Add `CatalogSource`, `Downloader`, `Transcriber` and their implementations;
   change `run_ingest` to take them as arguments.
4. Add `Answerer` and `GroundedAnswerer`, the new `create_app` signature and the
   view JSON functions.
5. Add `main.py`, move the entry points to it, and delete the old top-level
   modules.
6. Reorganize tests into the layout above, add `fakes.py`, remove monkeypatching
   and controller-level `respx`, and add `test_architecture.py`.

## Success criteria

- `uv run pytest` passes after every commit, with no lost test coverage.
- No `monkeypatch.setattr` on module internals anywhere in `tests/`.
- `respx` is used only in `tests/services/test_archive.py`.
- `test_architecture.py` enforces the dependency rule.
- Manual check: `uv run n64-serve` starts and answers a question for an indexed
  game; `uv run n64-ingest --game <already-indexed slug>` finishes without
  calling Gemini or re-downloading.
