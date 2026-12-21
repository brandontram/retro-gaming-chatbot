"""Ingest flow: download, transcribe, chunk and index manuals."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Callable

import httpx

from n64bot.config import Settings
from n64bot.models.catalog import ManualRef
from n64bot.models.ingest_report import IngestReport
from n64bot.models.store import ManualStore, chunk_pages
from n64bot.services.archive import download, load_catalog
from n64bot.services.llm import LLM
from n64bot.services.pdf import page_count, parse_hocr
from n64bot.services.transcriber import estimate_cost, transcribe_manual

log = logging.getLogger(__name__)


def _select(refs: list[ManualRef], only: str | None, limit: int | None) -> list[ManualRef]:
    if only:
        needle = only.lower()
        refs = [r for r in refs if r.slug == only or needle in r.title.lower()]
    if limit is not None:
        refs = refs[:limit]
    return refs


def run_ingest(
    settings: Settings,
    llm: LLM,
    client: httpx.Client,
    *,
    only: str | None = None,
    limit: int | None = None,
    out: Callable[[str], None] = print,
) -> IngestReport:
    report = IngestReport()
    refs = _select(load_catalog(settings, client), only, limit)

    # Phase 1: download everything so pages can be counted for the estimate.
    ready: list[tuple[ManualRef, Path, dict[int, str] | None]] = []
    total_pages = 0
    for ref in refs:
        if ref.pdf_url is None:
            report.failed_manuals[ref.slug] = "could not resolve manual files"
            continue
        try:
            pdf = download(ref.pdf_url, settings.pdf_dir / f"{ref.slug}.pdf", client)
            hocr = None
            if ref.hocr_url:
                try:
                    h = download(ref.hocr_url, settings.hocr_dir / f"{ref.slug}.html", client)
                    hocr = parse_hocr(h.read_text(encoding="utf-8", errors="replace"))
                except Exception as e:
                    log.warning("%s: hOCR unavailable: %s", ref.slug, e)
            total_pages += page_count(pdf)
            ready.append((ref, pdf, hocr))
        except Exception as e:
            log.error("%s: download failed: %s", ref.slug, e)
            report.failed_manuals[ref.slug] = str(e)

    out(
        f"{len(ready)} manuals, {total_pages} pages. "
        f"Estimated Gemini cost: ${estimate_cost(total_pages, settings):.2f}"
    )

    # Phase 2: transcribe, chunk, index.
    store = ManualStore(settings, llm)
    for ref, pdf, hocr in ready:
        try:
            out(f"Ingesting {ref.title} ...")
            pages, failed = transcribe_manual(ref.slug, pdf, hocr, llm, settings)
            if failed:
                report.failed_pages[ref.slug] = failed
            ocr = [pt.page for pt in pages if pt.source == "ocr"]
            if ocr:
                report.ocr_pages[ref.slug] = ocr
            chunks = chunk_pages(ref.slug, ref.title, pages)
            if not chunks:
                report.failed_manuals[ref.slug] = "no pages transcribed"
                continue
            store.replace_game(ref.slug, chunks)
            report.indexed.append(ref.slug)
        except Exception as e:
            log.exception("%s: ingest failed", ref.slug)
            report.failed_manuals[ref.slug] = str(e)

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "ingest_failures.json").write_text(
        json.dumps(asdict(report), indent=2), encoding="utf-8"
    )
    return report
