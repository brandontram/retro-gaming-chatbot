"""Command-line arguments and printed output of the ingest command."""
from __future__ import annotations

import argparse

from n64bot.config import Settings
from n64bot.models.ingest_report import IngestReport


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Ingest N64 manuals into the search index.")
    ap.add_argument("--game", help="exact slug, or title substring if no slug matches")
    ap.add_argument("--limit", type=int, help="only the first N matching manuals")
    return ap.parse_args(argv)


def print_report(report: IngestReport, settings: Settings) -> None:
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
