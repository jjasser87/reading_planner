from __future__ import annotations

from datetime import date, datetime, time, timedelta

from reading_planner.calendar_place import format_calendar_event, place_sessions
from reading_planner.demo_data import FELLOWSHIP_EXAMPLE, default_settings
from reading_planner.models import ReadingWindow, Session, SessionSegment, ChapterFlag, Settings
from reading_planner.scheduler import build_sessions


def test_place_sessions_assigns_times_and_finish_date():
    sessions, _ = build_sessions(FELLOWSHIP_EXAMPLE)
    settings = default_settings()
    # Use a fixed Monday so the test is stable
    monday = date(2026, 11, 30)  # Monday
    finish = place_sessions(sessions, settings, from_date=monday)
    assert finish is not None
    assert all(s.scheduled_start and s.scheduled_end for s in sessions)
    assert sessions[0].scheduled_start.date() == monday
    assert sessions[0].calendar_event_id is not None
    # Sessions should not overlap
    for a, b in zip(sessions, sessions[1:]):
        assert a.scheduled_end <= b.scheduled_start


def test_busy_block_skips_window():
    segments = [
        SessionSegment(1, "x", 30, 0.0),
    ]
    sessions = [
        Session(1, segments, ChapterFlag.NEW),
        Session(2, list(segments), ChapterFlag.NEW),
    ]
    settings = Settings(
        windows=[ReadingWindow(0, time(19, 0), time(21, 0))],  # Mon 2h
    )
    monday = date(2026, 11, 30)
    busy = [
        (
            datetime.combine(monday, time(19, 0)),
            datetime.combine(monday, time(21, 0)),
        )
    ]
    finish = place_sessions(sessions, settings, from_date=monday, busy=busy)
    assert sessions[0].scheduled_start.date() == monday + timedelta(days=7)
    assert finish == sessions[-1].scheduled_end.date()


def test_event_title():
    sessions, _ = build_sessions(FELLOWSHIP_EXAMPLE)
    title = format_calendar_event("Fellowship", sessions[0])
    assert title.startswith("Read: Fellowship")
    assert "Ch 1" in title
