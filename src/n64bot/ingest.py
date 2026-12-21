from __future__ import annotations

import argparse
import logging
import sys

import httpx

from n64bot.config import load_settings
from n64bot.controllers.ingest import run_ingest
from n64bot.models.store import ManualStore
from n64bot.services.archive import ArchiveCatalog, ArchiveDownloader
from n64bot.services.llm import GeminiLLM
from n64bot.services.transcriber import GeminiTranscriber


def main() -> None:
    ap = argparse.ArgumentParser(description="Ingest N64 manuals into the search index.")
    ap.add_argument("--game", help="exact slug or title substring")
    ap.add_argument("--limit", type=int, help="only the first N matching manuals")
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # progress shows up when piped to a log
    logging.basicConfig(level=logging.INFO)
    for noisy in ("httpx", "httpcore", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    settings = load_settings()
    llm = GeminiLLM(settings)
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        report = run_ingest(
            catalog=ArchiveCatalog(settings, client),
            downloader=ArchiveDownloader(client),
            transcriber=GeminiTranscriber(llm, settings),
            store=ManualStore(settings, llm),
            settings=settings,
            only=args.game,
            limit=args.limit,
        )
    print(f"\nIndexed: {len(report.indexed)}")
    print(f"Failed manuals: {len(report.failed_manuals)}")
    for slug, err in report.failed_manuals.items():
        print(f"  {slug}: {err}")
    print(f"Manuals with failed pages: {len(report.failed_pages)}")
    for slug, pg in report.failed_pages.items():
        print(f"  {slug}: pages {pg}")
    print(f"Manuals with OCR-fallback pages: {len(report.ocr_pages)} "
          f"({sum(len(v) for v in report.ocr_pages.values())} pages)")
    print(f"Details: {settings.data_dir / 'ingest_failures.json'}")


if __name__ == "__main__":
    main()
