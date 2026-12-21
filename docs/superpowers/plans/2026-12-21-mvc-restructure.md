# MVC Restructure Implementation Plan

Spec: `docs/superpowers/specs/2026-11-03-mvc-restructure-design.md`

One commit per step of the spec's Migration section. `uv run pytest` passes after
every commit.

1. Move unchanged modules (`store`, `state`, `llm`), add `Embedder`.
2. Split mixed modules without logic changes.
3. Ingest dependency injection.
4. Chat dependency injection.
5. `main.py`, `views/cli.py`, entry points, wiring tests; delete the old modules.
6. Test layout and `test_architecture.py`.

Afterwards: compare per-module coverage with the baseline and run the manual checks.

## Baseline

91 tests passed, 89% line coverage.

| Module | Coverage |
|---|---|
| `answer.py` | 100% |
| `catalog.py` | 96% |
| `config.py` | 93% |
| `ingest.py` | 70% |
| `llm.py` | 54% |
| `pages.py` | 100% |
| `state.py` | 88% |
| `store.py` | 100% |
| `transcribe.py` | 99% |
| `web.py` | 89% |

## Test mapping

Names are unchanged unless noted. Every test not listed individually is covered by
an "all" row.

| Old file | Tests | New location |
|---|---|---|
| `test_config.py` | all | `test_config.py` |
| `test_state.py` | all | `models/test_state.py` |
| `test_store.py` | all | `models/test_store.py` |
| `test_llm.py` | all | `services/test_llm.py` |
| `test_answer.py` | all | `services/test_answerer.py` |
| `test_catalog.py` | `test_slugify`, `test_parse_sheet_counts_and_titles`, `test_parse_sheet_duplicate_slug_raises` | `models/test_catalog.py` |
| `test_catalog.py` | `test_resolve_*` (5), `test_load_catalog_*` (2), `test_direct_pdf_metadata_error_propagates_and_is_retried`, `test_malformed_urls_raise_lookup_error` | `services/test_archive.py` |
| `test_pages.py` | `test_render_pages_yields_png_per_page`, `test_parse_hocr_pages`, `test_parse_hocr_empty_page` | `services/test_pdf.py` |
| `test_pages.py` | `test_download_*` (3) | `services/test_archive.py` |
| `test_transcribe.py` | all | `services/test_transcriber.py` |
| `test_ingest.py` | `test_ingest_end_to_end_indexes_games` | `test_wiring.py::test_ingest_wiring_indexes_games` |
| `test_ingest.py` | all others | `controllers/test_ingest.py` |
| `test_web.py` | `test_lan_ip_returns_string` | `test_main.py` |
| `test_web.py` | all others | `controllers/test_chat.py` |
