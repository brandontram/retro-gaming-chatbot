from collections.abc import Iterator
from pathlib import Path

import pymupdf
from bs4 import BeautifulSoup


def render_pages(pdf_path: Path, dpi: int = 150) -> Iterator[tuple[int, bytes]]:
    """Yield (1-based page number, PNG bytes) for each page of the PDF."""
    with pymupdf.open(str(pdf_path)) as doc:
        for i, page in enumerate(doc, start=1):
            yield i, page.get_pixmap(dpi=dpi).tobytes("png")


def parse_hocr(html: str) -> dict[int, str]:
    """Map 1-based page number -> text (lines joined by newline)."""
    soup = BeautifulSoup(html, "html.parser")
    pages: dict[int, str] = {}
    for n, page in enumerate(soup.find_all(class_="ocr_page"), start=1):
        lines = []
        for line in page.find_all(class_="ocr_line"):
            words = [w.get_text(" ", strip=True) for w in line.find_all(class_="ocrx_word")]
            text = " ".join(w for w in words if w)
            if text:
                lines.append(text)
        pages[n] = "\n".join(lines)
    return pages


def page_count(pdf: Path) -> int:
    with pymupdf.open(str(pdf)) as doc:
        return doc.page_count
