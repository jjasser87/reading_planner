"""Tests for My Reading scheduling rules."""

from __future__ import annotations

from reading_planner.demo_data import FELLOWSHIP_EXAMPLE
from reading_planner.models import Book, Chapter, ChapterFlag, ReadingState, SessionOutcome
from reading_planner.scheduler import apply_session_outcome, build_sessions


def test_flat_example_session_minutes():
    """45, 8, 6, 70, 20 → 45 / 14 / 30 / 40 / 20 (time-based packing)."""
    sessions, end = build_sessions(FELLOWSHIP_EXAMPLE)
    assert len(sessions) == 5
    assert [round(s.minutes) for s in sessions] == [45, 14, 30, 40, 20]
    assert end.chapter_index == 5
    assert end.flag is ChapterFlag.NEW


def test_flat_example_structure():
    sessions, _ = build_sessions(FELLOWSHIP_EXAMPLE)

    s1 = sessions[0]
    assert [seg.chapter_number for seg in s1.segments] == [1]
    assert s1.flag_after is ChapterFlag.NEW
    assert not s1.segments[0].is_partial

    # 8 + 6 = 14 ≥ 10 → stop before folding 30 of the long chapter
    s2 = sessions[1]
    assert [seg.chapter_number for seg in s2.segments] == [2, 3]
    assert s2.minutes == 14
    assert s2.flag_after is ChapterFlag.NEW

    s3 = sessions[2]
    assert [seg.chapter_number for seg in s3.segments] == [4]
    assert s3.segments[0].minutes == 30
    assert s3.segments[0].is_partial
    assert s3.segments[0].remaining_after == 40
    assert s3.flag_after is ChapterFlag.CONTINUE

    s4 = sessions[3]
    assert [seg.chapter_number for seg in s4.segments] == [4]
    assert s4.minutes == 40
    assert s4.flag_after is ChapterFlag.NEW

    s5 = sessions[4]
    assert [seg.chapter_number for seg in s5.segments] == [5]
    assert s5.minutes == 20
    assert s5.flag_after is ChapterFlag.NEW


def test_long_new_chapter_alone():
    book = Book(
        title="Long",
        chapters=[Chapter(1, "Epic", 90), Chapter(2, "Short", 15)],
    )
    sessions, _ = build_sessions(book)
    assert sessions[0].minutes == 30
    assert sessions[0].flag_after is ChapterFlag.CONTINUE
    assert sessions[0].segments[0].remaining_after == 60
    assert sessions[1].minutes == 30
    assert sessions[1].flag_after is ChapterFlag.CONTINUE
    assert sessions[2].minutes == 30
    assert sessions[2].flag_after is ChapterFlag.NEW
    assert sessions[3].minutes == 15


def test_flexible_short_then_medium():
    """8 + 59 → one 67-minute session when packing to reach 10."""
    book = Book(
        title="Flex",
        chapters=[
            Chapter(1, "a", 8),
            Chapter(2, "b", 59),
            Chapter(3, "c", 12),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [3],
    ]
    assert sessions[0].minutes == 67


def test_pack_until_ten_no_three_cap():
    """Time-based packing: 4×5 → two sessions of 10 (no 3-short cap)."""
    book = Book(
        title="Shorts",
        chapters=[
            Chapter(1, "a", 5),
            Chapter(2, "b", 5),
            Chapter(3, "c", 5),
            Chapter(4, "d", 5),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [3, 4],
    ]
    assert sessions[0].minutes == 10
    assert sessions[1].minutes == 10


def test_medium_chapter_stops_session():
    book = Book(
        title="Medium",
        chapters=[Chapter(1, "a", 12), Chapter(2, "b", 12)],
    )
    sessions, _ = build_sessions(book)
    assert len(sessions) == 2
    assert sessions[0].minutes == 12
    assert sessions[1].minutes == 12


def test_build_from_continue_mid_chapter():
    book = FELLOWSHIP_EXAMPLE
    state = ReadingState(
        flag=ChapterFlag.CONTINUE,
        chapter_index=3,  # Ch 4
        minutes_into_chapter=30,
    )
    sessions, _ = build_sessions(book, state)
    assert sessions[0].minutes == 40
    assert sessions[0].flag_after is ChapterFlag.NEW
    assert sessions[1].minutes == 20


def test_missed_leaves_state_unchanged():
    book = FELLOWSHIP_EXAMPLE
    sessions, _ = build_sessions(book)
    state = ReadingState()
    after = apply_session_outcome(
        book, state, sessions[0], SessionOutcome.MISSED.value
    )
    assert after.chapter_index == 0
    assert after.minutes_into_chapter == 0
    assert after.flag is ChapterFlag.NEW


def test_done_advances_through_session():
    book = FELLOWSHIP_EXAMPLE
    sessions, _ = build_sessions(book)
    state = ReadingState()
    after = apply_session_outcome(
        book, state, sessions[0], SessionOutcome.DONE.value
    )
    assert after.chapter_index == 1
    assert after.minutes_into_chapter == 0
    assert after.flag is ChapterFlag.NEW


def test_partial_stops_mid_session():
    book = FELLOWSHIP_EXAMPLE
    sessions, _ = build_sessions(book)
    state = ReadingState()
    after = apply_session_outcome(
        book,
        state,
        sessions[0],
        SessionOutcome.PARTIAL.value,
        stopped_after_minutes=20,
    )
    assert after.chapter_index == 0
    assert after.minutes_into_chapter == 20
    assert after.flag is ChapterFlag.CONTINUE


def test_session_stops_at_section_boundary_when_over_ten():
    """Once a session already has 10+ min, do not pack across a Book boundary."""
    book = Book(
        title="Parts",
        chapters=[
            Chapter(1, "One", 5, section_id="section-1", section_title="Book One"),
            Chapter(2, "Two", 5, section_id="section-1", section_title="Book One"),
            Chapter(3, "Three", 5, section_id="section-2", section_title="Book Two"),
            Chapter(4, "Four", 5, section_id="section-2", section_title="Book Two"),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [3, 4],
    ]


def test_under_ten_carries_into_next_section():
    """A session under 10 continues into the next section (even if that section is long)."""
    book = Book(
        title="Carry",
        chapters=[
            Chapter(1, "Only", 7, section_id="section-1", section_title="Book One"),
            Chapter(2, "Next", 15, section_id="section-2", section_title="Book Two"),
            Chapter(3, "More", 20, section_id="section-2", section_title="Book Two"),
        ],
    )
    sessions, _ = build_sessions(book)
    # 7 < 10 → carry into Book Two; read 15 → session 22 ≥ 10 → stop.
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [3],
    ]
    assert sessions[0].minutes == 22


def test_short_section_carries_when_under_ten():
    """One 7-min section starts a session that continues into the next section."""
    book = Book(
        title="Short part",
        chapters=[
            Chapter(1, "Only", 7, section_id="section-1", section_title="Book One"),
            Chapter(2, "Tiny", 5, section_id="section-2", section_title="Book Two"),
            Chapter(3, "After", 12, section_id="section-3", section_title="Book Three"),
        ],
    )
    sessions, _ = build_sessions(book)
    # 7 + 5 = 12 ≥ 10; Book Two ends → stop before Book Three.
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [3],
    ]
    assert sessions[0].minutes == 12


def test_short_section_ender_after_flexible_pack():
    """8 + 59 + section-ending 9 → one 76-minute session."""
    book = Book(
        title="Ender",
        chapters=[
            Chapter(1, "a", 8, section_id="s1", section_title="Book One"),
            Chapter(2, "b", 59, section_id="s1", section_title="Book One"),
            Chapter(3, "c", 9, section_id="s1", section_title="Book One"),
            Chapter(4, "d", 12, section_id="s2", section_title="Book Two"),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2, 3],
        [4],
    ]
    assert sessions[0].minutes == 76


def test_short_section_ender_after_medium_chapter():
    """After a 12-min chapter, absorb a under-10 section-ending crumb."""
    book = Book(
        title="Crumb",
        chapters=[
            Chapter(1, "Longish", 12, section_id="s1", section_title="Book One"),
            Chapter(2, "Crumb", 2, section_id="s1", section_title="Book One"),
            Chapter(3, "Next", 15, section_id="s2", section_title="Book Two"),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [3],
    ]
    assert sessions[0].minutes == 14


def test_mid_section_short_not_absorbed_unless_section_ender():
    """After reaching ≥10, a mid-section short that does not end the section stays for next session."""
    book = Book(
        title="Mid",
        chapters=[
            Chapter(1, "a", 8, section_id="s1", section_title="Book One"),
            Chapter(2, "b", 8, section_id="s1", section_title="Book One"),
            Chapter(3, "c", 4, section_id="s1", section_title="Book One"),
            Chapter(4, "d", 4, section_id="s1", section_title="Book One"),
            Chapter(5, "e", 12, section_id="s2", section_title="Book Two"),
        ],
    )
    sessions, _ = build_sessions(book)
    # 8+8=16 ≥10; next (c) under 10 but does not end section → stop.
    # Then 4+4=8 <10 → carry into Book Two → +12 = 20.
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [3, 4, 5],
    ]


def test_short_book_ender_flat_after_medium():
    """After ≥10 on a flat book, absorb a under-10 last chapter into this session."""
    book = Book(
        title="Flat ender",
        chapters=[
            Chapter(1, "a", 12),
            Chapter(2, "last", 5),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [[1, 2]]
    assert sessions[0].minutes == 17


def test_short_book_ender_flat_after_flexible_pack():
    """8 + 59 + book-ending 9 → one 76-minute session (flat TOC)."""
    book = Book(
        title="Flat pack ender",
        chapters=[
            Chapter(1, "a", 8),
            Chapter(2, "b", 59),
            Chapter(3, "last", 9),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [[1, 2, 3]]
    assert sessions[0].minutes == 76


def test_mid_book_short_not_absorbed_on_flat():
    """On a flat book, a mid-book short after ≥10 is not absorbed unless it ends the book."""
    book = Book(
        title="Flat mid",
        chapters=[
            Chapter(1, "a", 12),
            Chapter(2, "mid", 5),
            Chapter(3, "after", 15),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1],
        [2, 3],
    ]
    assert sessions[0].minutes == 12
    assert sessions[1].minutes == 20


def test_flat_book_ignores_section_rules():
    assert not FELLOWSHIP_EXAMPLE.has_sections
    sessions, _ = build_sessions(FELLOWSHIP_EXAMPLE)
    assert [round(s.minutes) for s in sessions] == [45, 14, 30, 40, 20]


def test_under_ten_then_long_chapter_takes_thirty():
    """Session still under 10 peeks next: ≥60 → read 30 and Continue."""
    book = Book(
        title="Peek long",
        chapters=[
            Chapter(1, "a", 8),
            Chapter(2, "b", 70),
            Chapter(3, "c", 12),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [[seg.chapter_number for seg in s.segments] for s in sessions] == [
        [1, 2],
        [2],
        [3],
    ]
    assert sessions[0].minutes == 38  # 8 + 30
    assert sessions[0].flag_after is ChapterFlag.CONTINUE
    assert sessions[1].minutes == 40
    assert sessions[1].flag_after is ChapterFlag.NEW
