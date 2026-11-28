"""Place planned sessions into reading windows (mock calendar)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Iterable

from reading_planner.models import Plan, Session, Settings


def place_sessions(
    sessions: list[Session],
    settings: Settings,
    *,
    from_date: date | None = None,
    busy: Iterable[tuple[datetime, datetime]] | None = None,
) -> date | None:
    """Assign start/end times to sessions using reading windows.

    Skips intervals that overlap *busy* free/busy blocks.
    Mutates sessions in place. Returns the finish date (last session day),
    or None if nothing could be placed.
    """
    if not sessions:
        return None
    if not settings.windows:
        raise ValueError("no reading windows configured")

    busy_list = list(busy or [])
    cursor_day = from_date or date.today()
    # Don't start searching too far into the past relative to "today"
    session_i = 0
    safety = 0
    max_days = 366 * 2

    while session_i < len(sessions) and safety < max_days:
        safety += 1
        day_windows = [w for w in settings.windows if w.weekday == cursor_day.weekday()]
        for window in sorted(day_windows, key=lambda w: w.start):
            if session_i >= len(sessions):
                break
            slot_start = datetime.combine(cursor_day, window.start)
            slot_end = datetime.combine(cursor_day, window.end)
            available = _free_slices(slot_start, slot_end, busy_list)

            for free_start, free_end in available:
                if session_i >= len(sessions):
                    break
                session = sessions[session_i]
                need = session.minutes + settings.session_buffer_minutes
                free_minutes = (free_end - free_start).total_seconds() / 60
                if free_minutes + 1e-9 < need:
                    continue
                session.scheduled_start = free_start
                session.scheduled_end = free_start + timedelta(minutes=need)
                session.calendar_event_id = (
                    f"reading-{session.index}-{free_start.strftime('%Y%m%d%H%M')}"
                )
                # Mark this slice busy so later sessions don't collide
                busy_list.append((session.scheduled_start, session.scheduled_end))
                session_i += 1
                # One session per free slice; remaining time in window may
                # hold another session if it fits.
                # Continue with leftover of this free slice:
                leftover_start = session.scheduled_end
                if leftover_start < free_end and session_i < len(sessions):
                    # Recurse leftover by injecting a synthetic free slice loop
                    # — handled by checking remaining free time via busy_list
                    # on the next iteration of available... but available was
                    # computed once. Recompute for this window.
                    available = _free_slices(slot_start, slot_end, busy_list)
                    # Restart available iteration with updated busy
                    break

        cursor_day += timedelta(days=1)

    if session_i < len(sessions):
        raise RuntimeError(
            f"could only place {session_i}/{len(sessions)} sessions "
            f"within {max_days} days — check windows and busy times"
        )

    last = sessions[-1].scheduled_end
    return last.date() if last else None


def _free_slices(
    start: datetime,
    end: datetime,
    busy: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    """Return free intervals inside [start, end] after subtracting busy blocks."""
    overlaps = []
    for b0, b1 in busy:
        if b1 <= start or b0 >= end:
            continue
        overlaps.append((max(b0, start), min(b1, end)))
    overlaps.sort()
    free: list[tuple[datetime, datetime]] = []
    cursor = start
    for b0, b1 in overlaps:
        if b0 > cursor:
            free.append((cursor, b0))
        cursor = max(cursor, b1)
    if cursor < end:
        free.append((cursor, end))
    return free


def apply_plan_to_calendar(plan: Plan, settings: Settings, **kwargs) -> Plan:
    finish = place_sessions(plan.sessions, settings, **kwargs)
    plan.finish_date = finish
    plan.settings = settings
    return plan


def format_calendar_event(book_title: str, session: Session) -> str:
    """Google-Calendar-style title from the plan."""
    return f"Read: {book_title}, {session.chapter_summary}"
