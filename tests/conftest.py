import pytest
from fakes import FakeLLM

from n64bot.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(
        gemini_api_key="test-key",
        chat_model="gemini-3.8-flash",
        embed_model="gemini-embedding-001",
        data_dir=tmp_path / "data",
        price_in_per_mtok=0.30,
        price_out_per_mtok=2.50,
    )


@pytest.fixture
def fake_llm():
    return FakeLLM()


def make_pdf(path, pages: int):
    """Write a simple PDF with one line of text per page; return path."""
    import pymupdf

    doc = pymupdf.open()
    for i in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i} text")
    doc.save(str(path))
    doc.close()
    return path
