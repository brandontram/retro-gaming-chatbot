"""Transcribed pages and their JSON cache on disk."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from n64bot.config import Settings


@dataclass
class PageText:
    page: int
    text: str
    source: Literal["gemini", "ocr"]


def page_path(settings: Settings, slug: str, page: int) -> Path:
    return settings.pages_dir / slug / f"p{page:03d}.json"


def write_page(path: Path, pt: PageText) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(asdict(pt)), encoding="utf-8")
    os.replace(tmp, path)


def load_page(path: Path) -> PageText | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return PageText(page=int(d["page"]), text=d["text"], source=d["source"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def is_finished(pt: PageText | None) -> bool:
    """Whether a cached page needs no further Gemini transcription."""
    return pt is not None and pt.source != "ocr"


def count_pending(settings: Settings, slug: str, page_count: int) -> int:
    """How many of a manual's pages still have to go to Gemini."""
    return sum(
        not is_finished(load_page(page_path(settings, slug, page)))
        for page in range(1, page_count + 1)
    )


def list_pages(settings: Settings, slug: str) -> list[PageText]:
    """All readable cached pages of a manual, in page order."""
    pages = []
    for p in sorted(page_path(settings, slug, 1).parent.glob("p*.json")):
        pt = load_page(p)
        if pt is not None:
            pages.append(pt)
    pages.sort(key=lambda x: x.page)
    return pages
