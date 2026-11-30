from __future__ import annotations

from pathlib import Path

import pytest

from reading_planner.epub_import import EpubImportError, book_from_epub, words_to_minutes
from reading_planner.scheduler import build_sessions
from tests.epub_fixtures import (
    write_drm_stub_epub,
    write_false_section_ncx_only_epub,
    write_messy_nav_epub,
    write_sample_epub,
    write_sectioned_ncx_epub,
)


def test_book_from_epub_counts_chapters(tmp_path: Path):
    epub = write_sample_epub(tmp_path / "sample.epub")
    book = book_from_epub(epub, words_per_minute=250.0)
    assert book.title == "Sample Test Book"
    assert book.author == "Test Author"
    assert len(book.chapters) == 2
    assert book.chapters[0].title == "First Chapter"
    assert book.chapters[1].title == "Second Chapter"
    # Flat nav → no sections
    assert not book.has_sections
    assert book.chapters[0].section_id is None
    # ~102 and ~52 words at 250 wpm → ~0.4 and ~0.2 min
    assert book.chapters[0].minutes == pytest.approx(0.4, abs=0.1)
    assert book.chapters[1].minutes == pytest.approx(0.2, abs=0.1)


def test_ncx_preserves_section_grouping(tmp_path: Path):
    epub = write_sectioned_ncx_epub(tmp_path / "sectioned.epub")
    book = book_from_epub(epub, words_per_minute=250.0)
    assert book.title == "Sectioned Test Book"
    assert book.has_sections
    assert len(book.chapters) == 4
    assert [c.title for c in book.chapters] == ["One", "Two", "Three", "Four"]
    assert book.chapters[0].section_id == book.chapters[1].section_id == "section-1"
    assert book.chapters[0].section_title == "Book One: Genesis"
    assert book.chapters[2].section_id == book.chapters[3].section_id == "section-2"
    assert book.chapters[2].section_title == "Book Two: Exodus"
    assert book.chapters[0].section_id != book.chapters[2].section_id


def test_sectioned_epub_skips_front_and_back_matter(tmp_path: Path):
    """Epigraph before Book One and bio after last Book are not chapters."""
    epub = write_sectioned_ncx_epub(tmp_path / "sectioned.epub")
    book = book_from_epub(epub, words_per_minute=250.0)
    titles = [c.title for c in book.chapters]
    assert "Epigraph" not in titles
    assert not any("Biography" in t for t in titles)
    assert titles[0] == "One"
    assert titles[-1] == "Four"


def test_book_from_epub_respects_pace(tmp_path: Path):
    epub = write_sample_epub(tmp_path / "sample.epub")
    slow = book_from_epub(epub, words_per_minute=100.0)
    fast = book_from_epub(epub, words_per_minute=500.0)
    assert slow.chapters[0].minutes > fast.chapters[0].minutes


def test_epub_builds_a_schedule(tmp_path: Path):
    epub = write_sample_epub(tmp_path / "sample.epub")
    # Use a low wpm so chapters clear the 10-minute session stop threshold
    book = book_from_epub(epub, words_per_minute=5.0)
    sessions, _ = build_sessions(book)
    assert len(sessions) >= 1
    assert sum(s.minutes for s in sessions) == pytest.approx(book.total_minutes)


def test_drm_epub_rejected(tmp_path: Path):
    epub = write_drm_stub_epub(tmp_path / "locked.epub")
    with pytest.raises(EpubImportError, match="DRM"):
        book_from_epub(epub)


def test_messy_nav_without_properties_imports_full_body(tmp_path: Path):
    """Freeze-Frame-style: unlabeled NCX + nav.xhtml without properties=nav.

    Must not truncate at the first nested TOC entry; must use nav titles;
    must skip acknowledgements / from-the-author back matter.
    """
    epub = write_messy_nav_epub(tmp_path / "messy.epub")
    book = book_from_epub(epub, words_per_minute=250.0)
    titles = [c.title for c in book.chapters]
    assert titles == [
        "Back When We",
        "Occasional Demons",
        "HOW DO YOU EVEN DO IT?",
        "Dinosaur Day",
        "I Found my Eighth Note",
    ]
    assert not book.has_sections
    assert "Acknowledgements" not in titles
    assert "From the Author" not in titles


def test_false_ncx_nesting_does_not_truncate_body(tmp_path: Path):
    """Non-Book nesting must not trigger front/back body_range clipping."""
    epub = write_false_section_ncx_only_epub(tmp_path / "false-sec.epub")
    book = book_from_epub(epub, words_per_minute=250.0)
    assert [c.title for c in book.chapters] == [
        "Early Chapter",
        "Nested Title",
        "Later Chapter",
    ]
    assert not book.has_sections


def test_messy_nav_builds_my_reading_schedule(tmp_path: Path):
    epub = write_messy_nav_epub(tmp_path / "messy.epub")
    # Low wpm so each ~80-word chapter clears the 10-minute stop alone.
    book = book_from_epub(epub, words_per_minute=5.0)
    sessions, _ = build_sessions(book)
    assert len(sessions) == len(book.chapters)
    assert sum(s.minutes for s in sessions) == pytest.approx(book.total_minutes)


def test_missing_file():
    with pytest.raises(EpubImportError, match="not found"):
        book_from_epub("/no/such/file.epub")


def test_words_to_minutes():
    assert words_to_minutes(500, 250) == 2.0
