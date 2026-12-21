"""Manual catalog entries and the catalog.json file."""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class ManualRef:
    title: str
    slug: str
    source_url: str
    pdf_url: str | None = None
    hocr_url: str | None = None


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def parse_sheet(csv_text: str) -> list[ManualRef]:
    refs: list[ManualRef] = []
    seen: set[str] = set()
    for row in csv.reader(io.StringIO(csv_text)):
        if len(row) < 2 or not row[0].strip() or not row[1].strip():
            continue
        title, url = row[0].strip(), row[1].strip()
        slug = slugify(title)
        if slug in seen:
            raise ValueError(f"duplicate slug {slug!r} for title {title!r}")
        seen.add(slug)
        refs.append(ManualRef(title=title, slug=slug, source_url=url))
    return refs


def read_catalog(path: Path) -> list[ManualRef]:
    return [ManualRef(**d) for d in json.loads(path.read_text())]


def write_catalog(path: Path, refs: list[ManualRef]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps([asdict(x) for x in refs], indent=1))
    tmp.replace(path)
