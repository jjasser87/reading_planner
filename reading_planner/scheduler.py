"""Session-building rules from the Reading app plan.

Rules (flag is New or Continue):

- New, chapter ≥ 60 min: read 30 min, stop, flag → Continue.
- New, chapter < 60: counter starts at 0 each session. Read the chapter,
  counter += 1. If that chapter took ≥ 10 min, stop. If under 10, peek at
  the next chapter against the 60-minute rule (60+: read 30 of it, flag
  Continue). Keep going while the counter is under 3. Within a session the
  counter does not reset.
- Continue, ≥ 60 remaining: read 30, stop, keep Continue.
- Continue, < 60 remaining: read the rest, stop, flag → New.
- Section boundary: prefer stopping before a chapter whose section_id
  differs from the chapter just finished. Soft-cross into the next section
  only when (1) the session so far is still under the short-chapter
  threshold (under 10 min) and (2) the *entire* next section (sum of all
  chapters sharing that section_id from the entry point) is also under
  that threshold. A long incoming section must not be pulled in just
  because the leftover crumb is short. Once the session already has 10+
  minutes, the boundary is hard. Books without section_id keep the rules
  above.
- Section-end short chapter: when a chapter under 10 minutes ends a
  section (last chapter of its part/Book), break the short-chapter
  counter (reset to 0). The 3-short cap must not leave that same-section
  trailing crumb alone — absorb it into the current session first, then
  apply soft-cross rules for the next section.
"""

from __future__ import annotations

from reading_planner.models import (
    Book,
    Chapter,
    ChapterFlag,
    ReadingState,
    Session,
    SessionSegment,
)


LONG_CHAPTER_MINUTES = 60.0
LONG_CHUNK_MINUTES = 30.0
SHORT_CHAPTER_THRESHOLD = 10.0
MAX_SHORT_CHAPTERS = 3


def build_sessions(
    book: Book,
    start_state: ReadingState | None = None,
) -> tuple[list[Session], ReadingState]:
    """Run the rules over the rest of the book from *start_state*.

    Returns every planned session and the terminal reading state (end of book).
    """
    if not book.chapters:
        return [], (start_state or ReadingState()).clone()

    state = (start_state or ReadingState()).clone()
    sessions: list[Session] = []

    while state.chapter_index < len(book.chapters):
        session = _next_session(book, state, len(sessions) + 1)
        if session is None:
            break
        sessions.append(session)

    return sessions, state


def _remaining_in_chapter(book: Book, state: ReadingState) -> float:
    chapter = book.chapters[state.chapter_index]
    return max(0.0, chapter.minutes - state.minutes_into_chapter)


def _crosses_section(current: Chapter, nxt: Chapter) -> bool:
    """True when moving from *current* to *nxt* would enter a new section.

    Flat books (all section_id None) never cross — both ids are None so they
    compare equal. A change of section_id means a part/Book boundary.
    """
    return current.section_id != nxt.section_id


def _ends_section(book: Book, chapter_index: int) -> bool:
    """True if *chapter_index* is the last chapter of a real section.

    Requires ``book.has_sections`` so flat books keep the plain 3-cap.
    End of the book counts as ending the current section.
    """
    if not book.has_sections:
        return False
    if chapter_index < 0 or chapter_index >= len(book.chapters):
        return False
    if chapter_index + 1 >= len(book.chapters):
        return True
    return book.chapters[chapter_index].section_id != book.chapters[
        chapter_index + 1
    ].section_id


def _absorb_section_end_crumb(book: Book, state: ReadingState) -> bool:
    """True when the 3-cap should yield to a same-section trailing short.

    If the next chapter is still in the current section, under 10 minutes,
    and ends that section, keep packing so the crumb is not left alone.
    """
    if not book.has_sections or state.chapter_index >= len(book.chapters):
        return False
    nxt = book.chapters[state.chapter_index]
    if nxt.minutes >= SHORT_CHAPTER_THRESHOLD:
        return False
    if not _ends_section(book, state.chapter_index):
        return False
    # Same section as the chapter just finished (index - 1).
    if state.chapter_index == 0:
        return False
    prev = book.chapters[state.chapter_index - 1]
    return not _crosses_section(prev, nxt)


def _section_length_from(book: Book, start_index: int) -> float:
    """Total minutes of the section that begins at *start_index*.

    Sums consecutive chapters that share ``chapters[start_index].section_id``
    from that index forward. At a section boundary this is the entire next
    section; used to decide whether a soft-cross is allowed.
    """
    if start_index >= len(book.chapters):
        return 0.0
    section_id = book.chapters[start_index].section_id
    total = 0.0
    for i in range(start_index, len(book.chapters)):
        if book.chapters[i].section_id != section_id:
            break
        total += book.chapters[i].minutes
    return total


def _allow_soft_section_cross(
    session_minutes: float,
    next_section_minutes: float,
) -> bool:
    """Soft-cross only for short leftovers into a short next section.

    Both the session so far and the entire incoming section must be under
    the short-chapter threshold. A long Book/Part must start its own session
    even when the prior leftover is under 10 minutes.
    """
    return (
        session_minutes < SHORT_CHAPTER_THRESHOLD
        and next_section_minutes < SHORT_CHAPTER_THRESHOLD
    )


def _next_session(
    book: Book,
    state: ReadingState,
    session_index: int,
) -> Session | None:
    if state.chapter_index >= len(book.chapters):
        return None

    if state.flag is ChapterFlag.CONTINUE:
        return _continue_session(book, state, session_index)
    return _new_session(book, state, session_index)


def _continue_session(
    book: Book,
    state: ReadingState,
    session_index: int,
) -> Session | None:
    remaining = _remaining_in_chapter(book, state)
    if remaining <= 0:
        # Defensive: nothing left in this chapter — advance as New.
        state.chapter_index += 1
        state.minutes_into_chapter = 0.0
        state.flag = ChapterFlag.NEW
        return _next_session(book, state, session_index)

    chapter = book.chapters[state.chapter_index]
    if remaining >= LONG_CHAPTER_MINUTES:
        minutes = LONG_CHUNK_MINUTES
        state.minutes_into_chapter += minutes
        remaining_after = _remaining_in_chapter(book, state)
        state.flag = ChapterFlag.CONTINUE
        segment = SessionSegment(
            chapter_number=chapter.number,
            chapter_title=chapter.title,
            minutes=minutes,
            remaining_after=remaining_after,
            is_partial=True,
        )
        return Session(
            index=session_index,
            segments=[segment],
            flag_after=ChapterFlag.CONTINUE,
        )

    # Finish the rest of the chapter, then New.
    minutes = remaining
    segment = SessionSegment(
        chapter_number=chapter.number,
        chapter_title=chapter.title,
        minutes=minutes,
        remaining_after=0.0,
        is_partial=False,
    )
    state.chapter_index += 1
    state.minutes_into_chapter = 0.0
    state.flag = ChapterFlag.NEW
    # Counter does not reset across Continue→New transitions either.
    return Session(
        index=session_index,
        segments=[segment],
        flag_after=ChapterFlag.NEW,
    )


def _new_session(
    book: Book,
    state: ReadingState,
    session_index: int,
) -> Session | None:
    segments: list[SessionSegment] = []
    # Counter gates how many under-60 chapters pack into *this* session.
    # It does not carry across session boundaries (required by the worked
    # example: after a 45-min chapter, the next session still packs two
    # shorts + 30 min of a long chapter). Within a session it never resets.
    state.short_chapter_counter = 0

    while state.chapter_index < len(book.chapters):
        remaining = _remaining_in_chapter(book, state)
        if remaining <= 0:
            state.chapter_index += 1
            state.minutes_into_chapter = 0.0
            continue

        chapter = book.chapters[state.chapter_index]

        # Long new chapter: take 30 and Continue.
        if remaining >= LONG_CHAPTER_MINUTES:
            minutes = LONG_CHUNK_MINUTES
            state.minutes_into_chapter += minutes
            remaining_after = _remaining_in_chapter(book, state)
            state.flag = ChapterFlag.CONTINUE
            segments.append(
                SessionSegment(
                    chapter_number=chapter.number,
                    chapter_title=chapter.title,
                    minutes=minutes,
                    remaining_after=remaining_after,
                    is_partial=True,
                )
            )
            return Session(
                index=session_index,
                segments=segments,
                flag_after=ChapterFlag.CONTINUE,
            )

        # Short/medium new chapter: read whole chapter, bump counter.
        minutes = remaining
        segments.append(
            SessionSegment(
                chapter_number=chapter.number,
                chapter_title=chapter.title,
                minutes=minutes,
                remaining_after=0.0,
                is_partial=False,
            )
        )
        state.chapter_index += 1
        state.minutes_into_chapter = 0.0
        state.short_chapter_counter += 1
        state.flag = ChapterFlag.NEW

        if minutes >= SHORT_CHAPTER_THRESHOLD:
            # Stop after a chapter of 10+ minutes.
            return Session(
                index=session_index,
                segments=segments,
                flag_after=ChapterFlag.NEW,
            )

        # Under 10 minutes and this chapter ends its section → break the
        # short-chapter counter so a soft-cross (when allowed) packs the
        # next short section with a fresh count.
        finished_index = state.chapter_index - 1
        if _ends_section(book, finished_index):
            state.short_chapter_counter = 0

        # Keep going while counter < 3, peeking at next. Exception: absorb a
        # same-section section-ending short rather than stranding it alone
        # after the 3-cap (Forever Free Ch 27 / Twenty-seven).
        if state.short_chapter_counter >= MAX_SHORT_CHAPTERS:
            if not _absorb_section_end_crumb(book, state):
                return Session(
                    index=session_index,
                    segments=segments,
                    flag_after=ChapterFlag.NEW,
                )

        if state.chapter_index >= len(book.chapters):
            return Session(
                index=session_index,
                segments=segments,
                flag_after=ChapterFlag.NEW,
            )

        nxt = book.chapters[state.chapter_index]
        session_so_far = sum(s.minutes for s in segments)
        # Prefer stopping at a section / part boundary. Soft-cross only when
        # the leftover session is short *and* the entire next section is short.
        if _crosses_section(chapter, nxt):
            next_section_minutes = _section_length_from(book, state.chapter_index)
            if not _allow_soft_section_cross(session_so_far, next_section_minutes):
                return Session(
                    index=session_index,
                    segments=segments,
                    flag_after=ChapterFlag.NEW,
                )

        # Peek next: if ≥ 60, the next loop iteration takes 30 and Continues.
        # If < 60, we continue packing into this same session.
        # Soft section cross: same — fold a long next chapter's 30-min chunk
        # only when the soft-cross gate above already passed.
        if nxt.minutes >= LONG_CHAPTER_MINUTES:
            # Fold the 30-min chunk into this session (plan example session 2).
            continue
        # else: loop and add the next short/medium chapter

    if not segments:
        return None
    return Session(
        index=session_index,
        segments=segments,
        flag_after=state.flag,
    )


def apply_session_outcome(
    book: Book,
    state: ReadingState,
    session: Session,
    outcome: str,
    stopped_after_minutes: float | None = None,
) -> ReadingState:
    """Advance *state* as if the reader marked the session Done/Partial/Missed.

    For Partial, *stopped_after_minutes* is how many minutes of the session
    were actually read (from the start of the session).
    Missed leaves state unchanged. Done advances through the whole session.
    """
    from reading_planner.models import SessionOutcome

    outcome_norm = SessionOutcome(outcome)
    new_state = state.clone()

    if outcome_norm is SessionOutcome.MISSED:
        return new_state

    if outcome_norm is SessionOutcome.DONE:
        # Replay the session's planned progress onto state.
        return _advance_through_session(book, new_state, session, limit=None)

    # PARTIAL
    if stopped_after_minutes is None:
        raise ValueError("Partial outcome requires stopped_after_minutes")
    return _advance_through_session(
        book, new_state, session, limit=max(0.0, stopped_after_minutes)
    )


def _advance_through_session(
    book: Book,
    state: ReadingState,
    session: Session,
    limit: float | None,
) -> ReadingState:
    """Apply session segments to state, optionally stopping after *limit* minutes."""
    budget = limit if limit is not None else float("inf")
    # Re-derive flag/counter behaviour by replaying from current state is hard;
    # instead walk the planned segments and update position + flag_after when done.
    consumed = 0.0
    for i, seg in enumerate(session.segments):
        if budget <= 0:
            break
        take = min(seg.minutes, budget)
        # Find chapter index by number
        ch_idx = next(
            (j for j, c in enumerate(book.chapters) if c.number == seg.chapter_number),
            None,
        )
        if ch_idx is None:
            raise ValueError(f"unknown chapter {seg.chapter_number}")

        state.chapter_index = ch_idx
        state.minutes_into_chapter += take
        chapter_len = book.chapters[ch_idx].minutes
        if state.minutes_into_chapter >= chapter_len - 1e-9:
            state.minutes_into_chapter = 0.0
            state.chapter_index = ch_idx + 1
            if take >= SHORT_CHAPTER_THRESHOLD or not seg.is_partial:
                # Finished a chapter that was fully in the plan
                if not seg.is_partial:
                    state.short_chapter_counter += 1
            state.flag = ChapterFlag.NEW
        else:
            state.flag = ChapterFlag.CONTINUE

        consumed += take
        budget -= take

        if limit is not None and budget <= 0 and take < seg.minutes:
            # Stopped mid-segment → Continue with remaining
            state.flag = ChapterFlag.CONTINUE
            break
    else:
        # Completed every segment as planned
        state.flag = session.flag_after
        if session.flag_after is ChapterFlag.NEW and state.chapter_index < len(book.chapters):
            # Position already advanced for finished chapters
            pass

    return state
