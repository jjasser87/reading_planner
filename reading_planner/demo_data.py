"""Sample books and defaults for interactive testing."""

from __future__ import annotations

from datetime import time

from reading_planner.models import Book, Chapter, ReadingWindow, Settings


# Flat-book demo (made-up chapter times) exercising My Reading packing.
FELLOWSHIP_EXAMPLE = Book(
    title="The Fellowship of the Ring (example)",
    author="J.R.R. Tolkien",
    chapters=[
        Chapter(1, "A Long-expected Party", 45),
        Chapter(2, "The Shadow of the Past", 8),
        Chapter(3, "Three is Company", 6),
        Chapter(4, "A Short Cut to Mushrooms", 70),
        Chapter(5, "A Conspiracy Unmasked", 20),
    ],
)


def default_settings() -> Settings:
    """Weeknight evenings + weekend mornings — enough room for demos."""
    evening = (time(19, 0), time(21, 0))
    morning = (time(9, 0), time(11, 0))
    windows = [
        ReadingWindow(0, *evening),  # Mon
        ReadingWindow(1, *evening),
        ReadingWindow(2, *evening),
        ReadingWindow(3, *evening),
        ReadingWindow(4, *evening),
        ReadingWindow(5, *morning),  # Sat
        ReadingWindow(6, *morning),  # Sun
    ]
    return Settings(words_per_minute=250.0, windows=windows, calendar_name="Reading")


def pages_to_minutes(
    page_count: float,
    *,
    words_per_page: float = 300.0,
    words_per_minute: float = 250.0,
) -> float:
    """Rough conversion used when entering page spans manually."""
    if words_per_minute <= 0:
        raise ValueError("words_per_minute must be positive")
    return (page_count * words_per_page) / words_per_minute


def book_from_page_ranges(
    title: str,
    ranges: list[tuple[int, int, int, str]],
    *,
    words_per_page: float = 300.0,
    words_per_minute: float = 250.0,
    author: str = "",
) -> Book:
    """Build a book from (chapter_number, start_page, end_page, title) tuples."""
    chapters = []
    for number, start, end, ch_title in ranges:
        pages = max(0, end - start + 1)
        minutes = pages_to_minutes(
            pages,
            words_per_page=words_per_page,
            words_per_minute=words_per_minute,
        )
        chapters.append(Chapter(number, ch_title, round(minutes, 1)))
    return Book(title=title, author=author, chapters=chapters)
