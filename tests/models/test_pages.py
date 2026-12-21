import pytest

from n64bot.models.pages import PageText, list_pages, load_page, page_path, write_page


def test_write_then_load(settings):
    path = page_path(settings, "game", 7)
    assert path == settings.pages_dir / "game" / "p007.json"
    write_page(path, PageText(7, "Press A — jump", "gemini"))
    assert load_page(path) == PageText(7, "Press A — jump", "gemini")
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("content", ["{not json", "{}", "[]"])
def test_load_unreadable_page_returns_none(tmp_path, content):
    path = tmp_path / "p001.json"
    assert load_page(path) is None
    path.write_text(content)
    assert load_page(path) is None


def test_list_pages_sorted_and_skips_unreadable(settings):
    assert list_pages(settings, "game") == []
    for n in (1000, 2, 1):
        write_page(page_path(settings, "game", n), PageText(n, f"t{n}", "gemini"))
    page_path(settings, "game", 3).write_text("{not json")
    assert [p.page for p in list_pages(settings, "game")] == [1, 2, 1000]
