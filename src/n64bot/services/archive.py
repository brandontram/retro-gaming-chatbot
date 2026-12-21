"""Finding and downloading manuals on archive.org."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, unquote, urlparse

import httpx

from n64bot.config import Settings
from n64bot.models.catalog import ManualRef, parse_sheet, read_catalog, write_catalog

log = logging.getLogger(__name__)

SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/11Vfmz3ySudOoBCh4z4VeSfEwyXMjeVVGCOoRFUve9Bg/export?format=csv"

PDF_FORMATS = {"Image Container PDF", "Text PDF"}


class CatalogSource(Protocol):
    def load(self) -> list[ManualRef]: ...


class Downloader(Protocol):
    def download(self, url: str, dest: Path) -> Path: ...


def _download_url(item: str, filename: str) -> str:
    return f"https://archive.org/download/{item}/{quote(filename)}"


def _files(item: str, client: httpx.Client, cache: dict | None) -> list[dict]:
    if cache is not None and item in cache:
        return cache[item]
    r = client.get(f"https://archive.org/metadata/{item}")
    r.raise_for_status()
    files = r.json().get("files", [])
    if cache is not None:
        cache[item] = files
    return files


def resolve(
    ref: ManualRef, client: httpx.Client, cache: dict | None = None
) -> ManualRef:
    parsed = urlparse(ref.source_url)
    parts = [p for p in parsed.path.split("/") if p]
    host = parsed.hostname or ""
    if not (host == "archive.org" or host.endswith(".archive.org")):
        raise LookupError(f"unsupported source URL for {ref.title!r}: {ref.source_url}")

    if parts and parts[0] == "details":
        if len(parts) < 2:
            raise LookupError(f"malformed archive.org URL: {ref.source_url}")
        item = parts[1]
        files = _files(item, client, cache)
        names = {f["name"]: f for f in files}
        if len(parts) > 2:
            base = unquote("/".join(parts[2:]))
            pdf_name = base + ".pdf"
            f = names.get(pdf_name)
            if not f or f.get("format") not in PDF_FORMATS:
                raise LookupError(f"no PDF {pdf_name!r} in archive.org item {item}")
        else:
            pdfs = [
                f for f in files
                if f["name"].endswith(".pdf") and f.get("format") in PDF_FORMATS
            ]
            if not pdfs:
                raise LookupError(f"no PDF found in archive.org item {item}")
            # prefer the main scan over the *_text.pdf derivative
            pdfs.sort(key=lambda f: (f["name"].endswith("_text.pdf"), f["name"]))
            pdf_name = pdfs[0]["name"]
            base = pdf_name[: -len(".pdf")]
        hocr_name = base + "_hocr.html"
    elif "items" in parts:
        i = parts.index("items")
        if len(parts) < i + 3:
            raise LookupError(f"malformed archive.org URL: {ref.source_url}")
        item = parts[i + 1]
        pdf_name = unquote("/".join(parts[i + 2 :]))
        if not pdf_name.endswith(".pdf"):
            raise LookupError(f"not a PDF URL: {ref.source_url}")
        hocr_name = pdf_name[: -len(".pdf")] + "_hocr.html"
        # metadata errors propagate so the ref stays unresolved and is retried
        names = {f["name"] for f in _files(item, client, cache)}
        hocr_url = _download_url(item, hocr_name) if hocr_name in names else None
        return ManualRef(
            ref.title, ref.slug, ref.source_url, pdf_url=ref.source_url, hocr_url=hocr_url
        )
    else:
        raise LookupError(f"unrecognised archive.org URL: {ref.source_url}")

    hocr_url = _download_url(item, hocr_name) if hocr_name in names else None
    return ManualRef(
        ref.title,
        ref.slug,
        ref.source_url,
        pdf_url=_download_url(item, pdf_name),
        hocr_url=hocr_url,
    )


def _try_resolve(ref: ManualRef, client: httpx.Client, cache: dict) -> ManualRef:
    try:
        return resolve(ref, client, cache)
    except (LookupError, httpx.HTTPError) as e:
        log.warning("could not resolve %s: %s", ref.title, e)
        return ref


def load_catalog(
    settings: Settings, client: httpx.Client, sheet_url: str = SHEET_CSV_URL
) -> list[ManualRef]:
    path = settings.catalog_path
    cache: dict = {}
    if path.exists():
        refs = read_catalog(path)
        if all(r.pdf_url for r in refs):
            return refs
        # retry entries that failed to resolve earlier (e.g. transient errors)
        refs = [r if r.pdf_url else _try_resolve(r, client, cache) for r in refs]
    else:
        r = client.get(sheet_url, follow_redirects=True)
        r.raise_for_status()
        refs = [_try_resolve(ref, client, cache) for ref in parse_sheet(r.text)]
    write_catalog(path, refs)
    return refs


def download(url: str, dest: Path, client: httpx.Client) -> Path:
    """Stream url to dest via a .part file; skip if dest exists."""
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with client.stream("GET", url, follow_redirects=True) as resp:
            resp.raise_for_status()
            with part.open("wb") as f:
                for chunk in resp.iter_bytes():
                    f.write(chunk)
        part.replace(dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return dest


class ArchiveCatalog:
    def __init__(
        self, settings: Settings, client: httpx.Client, *, sheet_url: str = SHEET_CSV_URL
    ):
        self._settings = settings
        self._client = client
        self._sheet_url = sheet_url

    def load(self) -> list[ManualRef]:
        return load_catalog(self._settings, self._client, self._sheet_url)


class ArchiveDownloader:
    def __init__(self, client: httpx.Client):
        self._client = client

    def download(self, url: str, dest: Path) -> Path:
        return download(url, dest, self._client)
