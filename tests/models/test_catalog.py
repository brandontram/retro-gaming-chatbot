from pathlib import Path

import pytest

from n64bot.models.catalog import (
    ManualRef,
    parse_sheet,
    read_catalog,
    slugify,
    write_catalog,
)

FIX = Path(__file__).parent.parent / "fixtures"


def sheet_text():
    return (FIX / "sheet_sample.csv").read_text()


def test_slugify():
    assert slugify("Yoshi's Story") == "yoshi-s-story"
    assert slugify("Armorines: Project S.W.A.R.M.") == "armorines-project-s-w-a-r-m"


def test_parse_sheet_counts_and_titles():
    refs = parse_sheet(sheet_text() + "\n\n")
    assert [r.title for r in refs] == [
        "1080 Snowboarding",
        "Armorines: Project S.W.A.R.M.",
        "Banjo-Kazooie",
        "Tetrisphere",
        "WWF: No Mercy",
        "Yoshi's Story",
    ]
    assert refs[0].slug == "1080-snowboarding"
    assert refs[0].source_url.startswith("https://archive.org/details/")


def test_parse_sheet_duplicate_slug_raises():
    with pytest.raises(ValueError):
        parse_sheet("A B,http://x/1\na-b,http://x/2\n")


def test_catalog_file_round_trip(tmp_path):
    path = tmp_path / "data" / "catalog.json"
    refs = [ManualRef("A", "a", "src", pdf_url="a.pdf"), ManualRef("B", "b", "src")]
    write_catalog(path, refs)
    assert read_catalog(path) == refs
    assert list(path.parent.iterdir()) == [path]
