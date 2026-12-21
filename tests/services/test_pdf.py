from pathlib import Path

from conftest import make_pdf
from n64bot.services.pdf import parse_hocr, render_pages

FIXTURES = Path(__file__).parent.parent / "fixtures"


def test_render_pages_yields_png_per_page(tmp_path):
    pdf = make_pdf(tmp_path / "m.pdf", 3)
    result = list(render_pages(pdf))
    assert [n for n, _ in result] == [1, 2, 3]
    assert all(b.startswith(b"\x89PNG") for _, b in result)


def test_parse_hocr_pages():
    html = (FIXTURES / "sample_hocr.html").read_text()
    assert parse_hocr(html) == {
        1: "For more information\non how to operate",
        2: "Press the Control Stick\nto start.",
    }


def test_parse_hocr_empty_page():
    html = "<div class='ocr_page'></div><div class='ocr_page'><span class='ocr_line'><span class='ocrx_word'>Hi</span></span></div>"
    assert parse_hocr(html) == {1: "", 2: "Hi"}
