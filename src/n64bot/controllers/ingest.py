"""Ingest flow: download, transcribe, chunk and index manuals."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from n64bot.config import Settings
from n64bot.models.catalog import ManualRef
from n64bot.models.ingest_report import IngestReport
from n64bot.models.pages import count_pending
from n64bot.models.store import ManualStore, chunk_pages
from n64bot.services.archive import CatalogSource, Downloader
from n64bot.services.pdf import page_count, parse_hocr
from n64bot.services.transcriber import Transcriber, estimate_cost

log = logging.getLogger(__name__)


def _select(refs: list[ManualRef], only: str | None, limit: int | None) -> list[ManualRef]:
    if only:
        needle = only.lower()
        exact = [r for r in refs if r.slug == only]
        refs = exact or [r for r in refs if needle in r.title.lower()]
    if limit is not None:
        refs = refs[:limit]
    return refs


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
) -> IngestReport:
    report = IngestReport()
    refs = _select(catalog.load(), only, limit)

    # Phase 1: download everything so pages can be counted for the estimate.
    ready: list[tuple[ManualRef, Path, dict[int, str] | None]] = []
    total_pages = pending_pages = 0
    for ref in refs:
        if ref.pdf_url is None:
            report.failed_manuals[ref.slug] = "could not resolve manual files"
            continue
        try:
            pdf = downloader.download(ref.pdf_url, settings.pdf_dir / f"{ref.slug}.pdf")
            hocr = None
            if ref.hocr_url:
                try:
                    h = downloader.download(ref.hocr_url, settings.hocr_dir / f"{ref.slug}.html")
                    hocr = parse_hocr(h.read_text(encoding="utf-8", errors="replace"))
                except Exception as e:
                    log.warning("%s: hOCR unavailable: %s", ref.slug, e)
            pages_in_pdf = page_count(pdf)
            total_pages += pages_in_pdf
            pending_pages += count_pending(settings, ref.slug, pages_in_pdf)
            ready.append((ref, pdf, hocr))
        except Exception as e:
            log.error("%s: download failed: %s", ref.slug, e)
            report.failed_manuals[ref.slug] = str(e)

    out(
        f"{len(ready)} manuals, {total_pages} pages, {pending_pages} to transcribe. "
        f"Estimated Gemini cost: ${estimate_cost(pending_pages, settings):.2f}"
    )

    # Phase 2: transcribe, chunk, index.
    for ref, pdf, hocr in ready:
        try:
            out(f"Ingesting {ref.title} ...")
            pages, failed = transcriber.transcribe(ref.slug, pdf, hocr)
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
