"""Tests for the Notion plan scheduling rules."""

from __future__ import annotations

from reading_planner.demo_data import FELLOWSHIP_EXAMPLE
from reading_planner.models import Book, Chapter, ChapterFlag, ReadingState, SessionOutcome
from reading_planner.scheduler import apply_session_outcome, build_sessions


def test_worked_example_session_count_and_minutes():
    sessions, end = build_sessions(FELLOWSHIP_EXAMPLE)
    assert len(sessions) == 4
    assert [round(s.minutes) for s in sessions] == [45, 44, 40, 20]
    assert end.chapter_index == 5  # past last chapter
    assert end.flag is ChapterFlag.NEW


def test_worked_example_structure():
    sessions, _ = build_sessions(FELLOWSHIP_EXAMPLE)

    s1 = sessions[0]
    assert [seg.chapter_number for seg in s1.segments] == [1]
    assert s1.flag_after is ChapterFlag.NEW
    assert not s1.segments[0].is_partial

    s2 = sessions[1]
    assert [seg.chapter_number for seg in s2.segments] == [2, 3, 4]
    assert s2.segments[0].minutes == 8
    assert s2.segments[1].minutes == 6
    assert s2.segments[2].minutes == 30
    assert s2.segments[2].is_partial
    assert s2.segments[2].remaining_after == 40
    assert s2.flag_after is ChapterFlag.CONTINUE

    s3 = sessions[2]
    assert [seg.chapter_number for seg in s3.segments] == [4]
    assert s3.minutes == 40
    assert s3.flag_after is ChapterFlag.NEW

    s4 = sessions[3]
    assert [seg.chapter_number for seg in s4.segments] == [5]
    assert s4.minutes == 20
    assert s4.flag_after is ChapterFlag.NEW


def test_long_new_chapter_alone():
    book = Book(
        title="Long",
        chapters=[Chapter(1, "Epic", 90), Chapter(2, "Short", 15)],
    )
    sessions, _ = build_sessions(book)
    assert sessions[0].minutes == 30
    assert sessions[0].flag_after is ChapterFlag.CONTINUE
    assert sessions[0].segments[0].remaining_after == 60
    # Continue with 60 remaining → another 30
    assert sessions[1].minutes == 30
    assert sessions[1].flag_after is ChapterFlag.CONTINUE
    # Continue with 30 remaining (<60) → finish, New
    assert sessions[2].minutes == 30
    assert sessions[2].flag_after is ChapterFlag.NEW
    assert sessions[3].minutes == 15


def test_three_short_chapters_cap():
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
    # Counter hits 3 → stop after three shorts in one session
    assert len(sessions[0].segments) == 3
    assert sessions[0].minutes == 15
    assert len(sessions[1].segments) == 1
    assert sessions[1].minutes == 5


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
    assert sessions[0].minutes == 40  # rest of Ch 4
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
    # Read only 20 of the 45-minute first session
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


def test_session_stops_at_section_boundary():
    """Short chapters that would pack across a Book boundary must not."""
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
    # Without sections, all four shorts would pack into two sessions of 3+1
    # (counter cap). With sections: stop after Book One (2 shorts), then Book Two.
    assert [ [seg.chapter_number for seg in s.segments] for s in sessions ] == [
        [1, 2],
        [3, 4],
    ]
    assert all(s.flag_after is ChapterFlag.NEW for s in sessions)


def test_section_boundary_blocks_long_chapter_fold_in():
    """Under-10 shorts must not fold 30 min of a long chapter in the next Book."""
    book = Book(
        title="Boundary long",
        chapters=[
            Chapter(1, "a", 5, section_id="section-1", section_title="Book One"),
            Chapter(2, "b", 5, section_id="section-1", section_title="Book One"),
            Chapter(3, "c", 70, section_id="section-2", section_title="Book Two"),
        ],
    )
    sessions, _ = build_sessions(book)
    assert [seg.chapter_number for seg in sessions[0].segments] == [1, 2]
    assert sessions[0].flag_after is ChapterFlag.NEW
    # Next session starts Book Two's long chapter alone
    assert sessions[1].segments[0].chapter_number == 3
    assert sessions[1].segments[0].minutes == 30
    assert sessions[1].flag_after is ChapterFlag.CONTINUE


def test_flat_book_unchanged_without_sections():
    """No section_id → original packing (worked example still holds)."""
    assert not FELLOWSHIP_EXAMPLE.has_sections
    sessions, _ = build_sessions(FELLOWSHIP_EXAMPLE)
    assert [round(s.minutes) for s in sessions] == [45, 44, 40, 20]
