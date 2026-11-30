"""Session-building rules from My Reading (canonical).

Rules (flag is New or Continue):

- Continue, ≥ 60 remaining: read 30, stop, keep Continue.
- Continue, < 60 remaining: read the rest, stop, flag → New.
- New, next chapter ≥ 60: read 30, stop, flag → Continue.
- New, next chapter < 60: read the whole chapter. Keep reading until
  the session reaches 10 minutes (e.g. 8 + 59 → one 67-minute session).
- Section boundary: once the session has 10+ minutes, ending a section
  stops it. A session still under 10 carries on into the next section.
- Short section ender: once the session has 10+, if the next chapter is
  under 10 minutes and ends the section, read it too and stop
  (e.g. 8 + 59 + 9 → 76).
- Short book ender: same absorb when the next chapter is under 10 and
  ends the book (last chapter), including flat books with no sections.
- Flat books (no section_id) ignore section stops; packing is time-only
  except for the short book-ender absorb above.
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
    compare equal.
    """
    return current.section_id != nxt.section_id


def _ends_section(book: Book, chapter_index: int) -> bool:
    """True if *chapter_index* is the last chapter of a real section.

    Flat books never end a section. End of the book counts as ending the
    current section when the book has sections.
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


def _ends_book(book: Book, chapter_index: int) -> bool:
    """True if *chapter_index* is the last chapter of the book."""
    return chapter_index >= 0 and chapter_index == len(book.chapters) - 1


def _is_short_ender(book: Book, chapter_index: int) -> bool:
    """Under-10 chapter that ends the current section or the whole book."""
    if chapter_index < 0 or chapter_index >= len(book.chapters):
        return False
    if book.chapters[chapter_index].minutes >= SHORT_CHAPTER_THRESHOLD:
        return False
    return _ends_section(book, chapter_index) or _ends_book(book, chapter_index)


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
    return Session(
        index=session_index,
        segments=[segment],
        flag_after=ChapterFlag.NEW,
    )


def _append_whole_chapter(
    book: Book,
    state: ReadingState,
    segments: list[SessionSegment],
) -> float:
    """Read the remainder of the current chapter; return minutes added."""
    remaining = _remaining_in_chapter(book, state)
    chapter = book.chapters[state.chapter_index]
    segments.append(
        SessionSegment(
            chapter_number=chapter.number,
            chapter_title=chapter.title,
            minutes=remaining,
            remaining_after=0.0,
            is_partial=False,
        )
    )
    state.chapter_index += 1
    state.minutes_into_chapter = 0.0
    state.flag = ChapterFlag.NEW
    return remaining


def _new_session(
    book: Book,
    state: ReadingState,
    session_index: int,
) -> Session | None:
    segments: list[SessionSegment] = []
    # short_chapter_counter is unused under My Reading (time-based packing).
    state.short_chapter_counter = 0

    while state.chapter_index < len(book.chapters):
        remaining = _remaining_in_chapter(book, state)
        if remaining <= 0:
            state.chapter_index += 1
            state.minutes_into_chapter = 0.0
            continue

        chapter = book.chapters[state.chapter_index]

        # New, chapter ≥ 60: take 30 and Continue.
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

        # New, chapter < 60: read the whole chapter.
        _append_whole_chapter(book, state, segments)
        session_so_far = sum(s.minutes for s in segments)

        # Keep reading until the session reaches 10 minutes.
        if session_so_far < SHORT_CHAPTER_THRESHOLD:
            continue

        # Session ≥ 10. Stop at a section end, or absorb a short
        # section/book ender (< 10 that ends the section or the book).
        finished_index = state.chapter_index - 1
        if _ends_section(book, finished_index):
            return Session(
                index=session_index,
                segments=segments,
                flag_after=ChapterFlag.NEW,
            )

        if state.chapter_index < len(book.chapters):
            finished = book.chapters[finished_index]
            nxt = book.chapters[state.chapter_index]
            if _is_short_ender(book, state.chapter_index) and not _crosses_section(
                finished, nxt
            ):
                _append_whole_chapter(book, state, segments)
                return Session(
                    index=session_index,
                    segments=segments,
                    flag_after=ChapterFlag.NEW,
                )

        return Session(
            index=session_index,
            segments=segments,
            flag_after=ChapterFlag.NEW,
        )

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
        return _advance_through_session(book, new_state, session, limit=None)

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
    for seg in session.segments:
        if budget <= 0:
            break
        take = min(seg.minutes, budget)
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
            state.flag = ChapterFlag.NEW
        else:
            state.flag = ChapterFlag.CONTINUE

        budget -= take

        if limit is not None and budget <= 0 and take < seg.minutes:
            state.flag = ChapterFlag.CONTINUE
            break
    else:
        state.flag = session.flag_after

    return state
