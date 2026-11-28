#!/usr/bin/env python3
"""Interactive terminal harness for Reading app flows.

Exercises the MVP paths from the Notion plan:
  setup → add book → chapter times → plan preview → approve → Done/Partial/Missed
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time, timedelta

from reading_planner.calendar_place import (
    apply_plan_to_calendar,
    format_calendar_event,
)
from reading_planner.demo_data import FELLOWSHIP_EXAMPLE, book_from_page_ranges, default_settings
from reading_planner.epub_import import EpubImportError, book_from_epub
from reading_planner.models import (
    Book,
    Chapter,
    ChapterFlag,
    Plan,
    ReadingState,
    ReadingWindow,
    SessionOutcome,
    Settings,
)
from reading_planner.scheduler import apply_session_outcome, build_sessions

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class AppState:
    def __init__(self) -> None:
        self.settings = default_settings()
        self.book: Book | None = None
        self.plan: Plan | None = None
        self.reading_state = ReadingState()
        self.approved = False
        self.completed_through = 0  # highest session index finished (Done)
        self.busy: list[tuple[datetime, datetime]] = []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reading-planner",
        description="Terminal testing interface for the Reading app plan",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Load the flat-book demo and print the plan, then exit",
    )
    parser.add_argument(
        "--epub",
        metavar="PATH",
        help="Import a DRM-free EPUB, print the plan, then exit",
    )
    parser.add_argument(
        "--wpm",
        type=float,
        default=None,
        help="Reading pace in words per minute (default: 250, or setup value)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="With --demo/--epub, emit the plan as JSON",
    )
    args = parser.parse_args(argv)

    if args.demo:
        return run_demo(as_json=args.json, wpm=args.wpm)
    if args.epub:
        return run_epub(args.epub, as_json=args.json, wpm=args.wpm)

    return run_interactive()


def run_demo(as_json: bool = False, wpm: float | None = None) -> int:
    settings = default_settings()
    if wpm is not None:
        settings.words_per_minute = wpm
    book = FELLOWSHIP_EXAMPLE
    sessions, _ = build_sessions(book)
    plan = Plan(book=book, sessions=sessions)
    apply_plan_to_calendar(plan, settings, from_date=date.today())
    if as_json:
        print(json.dumps(_plan_to_dict(plan), indent=2))
    else:
        _print_banner()
        print("Demo: flat-book example (45, 8, 6, 70, 20 min → 45/14/30/40/20)\n")
        _print_plan(plan)
    return 0


def run_epub(path: str, as_json: bool = False, wpm: float | None = None) -> int:
    settings = default_settings()
    if wpm is not None:
        settings.words_per_minute = wpm
    try:
        book = book_from_epub(path, words_per_minute=settings.words_per_minute)
    except EpubImportError as exc:
        print(f"EPUB import failed: {exc}", file=sys.stderr)
        return 1
    sessions, _ = build_sessions(book)
    plan = Plan(book=book, sessions=sessions)
    apply_plan_to_calendar(plan, settings, from_date=date.today())
    if as_json:
        print(json.dumps(_plan_to_dict(plan), indent=2))
    else:
        _print_banner()
        print(
            f"Imported EPUB: “{book.title}”"
            + (f" — {book.author}" if book.author else "")
            + f"\nPace: {settings.words_per_minute:g} wpm · "
            f"{len(book.chapters)} chapters · {book.total_minutes:.0f} min total\n"
        )
        current_section = object()
        for ch in book.chapters:
            if ch.section_id != current_section:
                current_section = ch.section_id
                if ch.section_title:
                    print(f"\n  [{ch.section_title}]")
            print(f"  Ch {ch.number}: {ch.title} — {ch.minutes:g} min")
        _print_plan(plan)
    return 0


def run_interactive() -> int:
    app = AppState()
    _print_banner()
    print(
        "Testing harness for the Reading app flows.\n"
        "Type a number (or h for help). Settings start with sensible defaults.\n"
    )
    _print_status(app)

    actions = {
        "1": ("Setup: pace / windows / calendar", _cmd_setup),
        "2": ("Add book (example, manual minutes, or page ranges)", _cmd_add_book),
        "3": ("Edit chapter lengths", _cmd_edit_chapters),
        "4": ("Build / preview plan", _cmd_preview),
        "5": ("Approve → mock calendar", _cmd_approve),
        "6": ("Log session outcome (Done / Partial / Missed)", _cmd_outcome),
        "7": ("Show status", lambda a: (_print_status(a), None)[1]),
        "8": ("Run Notion worked-example check", _cmd_worked_example),
        "0": ("Quit", None),
        "h": ("Help", None),
        "q": ("Quit", None),
    }

    while True:
        try:
            raw = input("\nreading> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            return 0

        if raw in ("0", "q", "quit", "exit"):
            print("Bye.")
            return 0
        if raw in ("h", "help", "?"):
            _print_menu(actions)
            continue
        if raw not in actions or actions[raw][1] is None:
            if raw:
                print(f"Unknown command {raw!r}. Type h for help.")
            continue

        try:
            actions[raw][1](app)
        except Exception as exc:  # noqa: BLE001 — show errors in the REPL
            print(f"Error: {exc}")


def _print_banner() -> None:
    print("=" * 60)
    print("  Reading Planner — terminal test interface")
    print("  Pick a book. Get your sessions. Read on schedule.")
    print("=" * 60)


def _print_menu(actions: dict) -> None:
    print("\nCommands:")
    for key, (label, _) in actions.items():
        if key in ("h", "q"):
            continue
        print(f"  {key}) {label}")
    print("  h) Help")


def _print_status(app: AppState) -> None:
    s = app.settings
    print("\n— Status —")
    print(f"  Pace: {s.words_per_minute:g} wpm")
    print(f"  Calendar: {s.calendar_name!r} (+{s.session_buffer_minutes:g} min buffer)")
    if s.windows:
        by_day: dict[int, list[str]] = {}
        for w in s.windows:
            by_day.setdefault(w.weekday, []).append(
                f"{w.start.strftime('%H:%M')}–{w.end.strftime('%H:%M')}"
            )
        parts = [
            f"{WEEKDAY_NAMES[d]} {', '.join(slots)}"
            for d, slots in sorted(by_day.items())
        ]
        print(f"  Windows: {'; '.join(parts)}")
    else:
        print("  Windows: (none)")
    if app.book:
        print(
            f"  Book: {app.book.title} "
            f"({len(app.book.chapters)} chapters, {app.book.total_minutes:.0f} min)"
        )
    else:
        print("  Book: (none)")
    print(
        f"  Flag: {app.reading_state.flag.value}, "
        f"chapter index {app.reading_state.chapter_index}, "
        f"{app.reading_state.minutes_into_chapter:.0f} min into chapter, "
        f"flag={app.reading_state.flag.value}"
    )
    if app.plan:
        print(
            f"  Plan: {len(app.plan.sessions)} sessions"
            + (
                f", finish {app.plan.finish_date.isoformat()}"
                if app.plan.finish_date
                else ""
            )
            + (", approved" if app.approved else ", draft")
        )
        print(f"  Completed through session: {app.completed_through}")


def _cmd_setup(app: AppState) -> None:
    s = app.settings
    print("\n— Setup —")
    pace = _prompt(
        f"Words per minute [{s.words_per_minute:g}]",
        default=str(s.words_per_minute),
    )
    s.words_per_minute = float(pace)

    cal = _prompt(f"Calendar name [{s.calendar_name}]", default=s.calendar_name)
    s.calendar_name = cal

    buf = _prompt(
        f"Session buffer minutes [{s.session_buffer_minutes:g}]",
        default=str(s.session_buffer_minutes),
    )
    s.session_buffer_minutes = float(buf)

    edit = _prompt("Edit reading windows? [y/N]", default="n").lower()
    if edit == "y":
        s.windows = _prompt_windows(s.windows)

    print("Setup saved.")
    _print_status(app)


def _prompt_windows(existing: list[ReadingWindow]) -> list[ReadingWindow]:
    print(
        "Enter windows as: weekday start-end  (weekday Mon–Sun or 0–6).\n"
        "Example: Mon 19:00-21:00\n"
        "Blank line to finish. Leave empty on first line to keep current."
    )
    windows: list[ReadingWindow] = []
    while True:
        line = input("  window> ").strip()
        if not line:
            break
        windows.append(_parse_window(line))
    return windows or list(existing)


def _parse_window(line: str) -> ReadingWindow:
    parts = line.replace(",", " ").split()
    if len(parts) != 2:
        raise ValueError("expected: <weekday> <HH:MM>-<HH:MM>")
    day_raw, span = parts
    day_map = {name.lower(): i for i, name in enumerate(WEEKDAY_NAMES)}
    day_map.update({str(i): i for i in range(7)})
    if day_raw.lower() not in day_map:
        raise ValueError(f"unknown weekday {day_raw!r}")
    weekday = day_map[day_raw.lower()]
    start_s, end_s = span.split("-", 1)
    start = time.fromisoformat(start_s)
    end = time.fromisoformat(end_s)
    return ReadingWindow(weekday, start, end)


def _cmd_add_book(app: AppState) -> None:
    print(
        "\n— Add book —\n"
        "  a) Load flat-book demo (45, 8, 6, 70, 20 → 45/14/30/40/20)\n"
        "  b) Enter chapters as minutes\n"
        "  c) Enter chapters as page ranges\n"
        "  d) Import DRM-free EPUB\n"
    )
    choice = _prompt("Choice [a]", default="a").lower()
    if choice == "a":
        app.book = Book(
            title=FELLOWSHIP_EXAMPLE.title,
            author=FELLOWSHIP_EXAMPLE.author,
            chapters=[
                Chapter(c.number, c.title, c.minutes) for c in FELLOWSHIP_EXAMPLE.chapters
            ],
        )
    elif choice == "b":
        app.book = _book_from_minutes()
    elif choice == "c":
        app.book = _book_from_pages(app.settings.words_per_minute)
    elif choice == "d":
        app.book = _book_from_epub_prompt(app.settings.words_per_minute)
    else:
        print("Cancelled.")
        return

    app.reading_state = ReadingState()
    app.plan = None
    app.approved = False
    app.completed_through = 0
    print(f"Loaded “{app.book.title}” — {len(app.book.chapters)} chapters.")
    for ch in app.book.chapters:
        print(f"  Ch {ch.number}: {ch.title or '(untitled)'} — {ch.minutes:g} min")


def _book_from_epub_prompt(wpm: float) -> Book:
    path = _prompt("Path to .epub file")
    if not path:
        raise ValueError("need an EPUB path")
    pace = float(_prompt(f"Words per minute [{wpm:g}]", default=str(wpm)))
    print("Reading EPUB (DRM-free only)…")
    book = book_from_epub(path, words_per_minute=pace)
    return book


def _book_from_minutes() -> Book:
    title = _prompt("Book title", default="Untitled")
    author = _prompt("Author", default="")
    print("Enter chapters: <minutes> [title] — blank line to finish.")
    chapters: list[Chapter] = []
    n = 1
    while True:
        line = input(f"  ch {n}> ").strip()
        if not line:
            break
        bits = line.split(maxsplit=1)
        minutes = float(bits[0])
        ch_title = bits[1] if len(bits) > 1 else f"Chapter {n}"
        chapters.append(Chapter(n, ch_title, minutes))
        n += 1
    if not chapters:
        raise ValueError("need at least one chapter")
    return Book(title=title, author=author, chapters=chapters)


def _book_from_pages(wpm: float) -> Book:
    title = _prompt("Book title", default="Untitled")
    author = _prompt("Author", default="")
    wpp = float(_prompt("Words per page [300]", default="300"))
    print(
        "Enter chapters: <start_page> <end_page> [title] — blank line to finish."
    )
    ranges: list[tuple[int, int, int, str]] = []
    n = 1
    while True:
        line = input(f"  ch {n}> ").strip()
        if not line:
            break
        bits = line.split(maxsplit=2)
        start, end = int(bits[0]), int(bits[1])
        ch_title = bits[2] if len(bits) > 2 else f"Chapter {n}"
        ranges.append((n, start, end, ch_title))
        n += 1
    if not ranges:
        raise ValueError("need at least one chapter")
    return book_from_page_ranges(
        title,
        ranges,
        words_per_page=wpp,
        words_per_minute=wpm,
        author=author,
    )


def _cmd_edit_chapters(app: AppState) -> None:
    if not app.book:
        print("Add a book first.")
        return
    print("\n— Edit chapter lengths (minutes) —")
    for ch in app.book.chapters:
        raw = _prompt(
            f"Ch {ch.number} {ch.title!r} [{ch.minutes:g}]",
            default=str(ch.minutes),
        )
        ch.minutes = float(raw)
    app.plan = None
    app.approved = False
    print("Chapter times updated; rebuild the plan when ready.")


def _cmd_preview(app: AppState) -> None:
    if not app.book:
        print("Add a book first.")
        return
    sessions, end_state = build_sessions(app.book, app.reading_state)
    plan = Plan(book=app.book, sessions=sessions)
    try:
        apply_plan_to_calendar(
            plan,
            app.settings,
            from_date=date.today(),
            busy=app.busy,
        )
    except ValueError as exc:
        print(f"Could not place on calendar: {exc}")
        print("Showing unscheduled sessions.\n")
    app.plan = plan
    app.approved = False
    _print_plan(plan)
    print(
        f"\n(End state after full plan: flag={end_state.flag.value}, "
        f"chapter_index={end_state.chapter_index})"
    )


def _cmd_approve(app: AppState) -> None:
    if not app.plan or not app.plan.sessions:
        print("Build a plan first (option 4).")
        return
    print(f"\nWriting {len(app.plan.sessions)} events to mock calendar "
          f"{app.settings.calendar_name!r}:\n")
    for session in app.plan.sessions:
        title = format_calendar_event(app.plan.book.title, session)
        when = (
            f"{session.scheduled_start:%a %Y-%m-%d %H:%M}"
            f"–{session.scheduled_end:%H:%M}"
            if session.scheduled_start and session.scheduled_end
            else "(unscheduled)"
        )
        print(f"  [{session.calendar_event_id or '—'}] {title}")
        print(f"      {when}  ({session.minutes:.0f}+{app.settings.session_buffer_minutes:g} min)")
    app.approved = True
    if app.plan.finish_date:
        print(f"\nApproved. Finish date: {app.plan.finish_date.isoformat()}")
    else:
        print("\nApproved (no finish date — sessions not placed).")


def _cmd_outcome(app: AppState) -> None:
    if not app.plan or not app.plan.sessions:
        print("Build a plan first.")
        return
    pending = [s for s in app.plan.sessions if s.index > app.completed_through]
    if not pending:
        print("No remaining sessions — book finished.")
        return

    session = pending[0]
    print(f"\n— Next session {session.index}: {session.describe()}")
    if session.scheduled_start:
        print(
            f"  Scheduled {session.scheduled_start:%a %Y-%m-%d %H:%M} "
            f"({session.minutes:.0f} min)"
        )
    outcome_raw = _prompt("Outcome: Done / Partial / Missed [Done]", default="Done")
    try:
        outcome = SessionOutcome(outcome_raw.capitalize())
    except ValueError:
        # allow d/p/m shortcuts
        key = outcome_raw.lower()[:1]
        outcome = {
            "d": SessionOutcome.DONE,
            "p": SessionOutcome.PARTIAL,
            "m": SessionOutcome.MISSED,
        }.get(key)
        if outcome is None:
            raise ValueError("use Done, Partial, or Missed")

    stopped = None
    if outcome is SessionOutcome.PARTIAL:
        stopped = float(
            _prompt(
                f"Minutes actually read of this session [0–{session.minutes:g}]",
                default=str(max(0.0, session.minutes / 2)),
            )
        )

    # Capture state before this session by rebuilding from book start through
    # prior completed sessions — then apply outcome.
    state = ReadingState()
    # Replay completed sessions as Done to recover starting state
    prior_sessions, _ = build_sessions(app.book)
    for s in prior_sessions:
        if s.index > app.completed_through:
            break
        state = apply_session_outcome(app.book, state, s, SessionOutcome.DONE.value)

    # Rebuild the "next" session from that state so Partial/Missed match current plan
    rebuilt, _ = build_sessions(app.book, state)
    if not rebuilt:
        print("Nothing left to schedule.")
        return
    current = rebuilt[0]

    new_state = apply_session_outcome(
        app.book,
        state,
        current,
        outcome.value,
        stopped_after_minutes=stopped,
    )
    app.reading_state = new_state

    if outcome is SessionOutcome.DONE:
        app.completed_through = session.index
        print(f"Marked Done. Advanced to flag={new_state.flag.value}.")
    elif outcome is SessionOutcome.MISSED:
        print("Marked Missed. Position unchanged; rescheduling remaining sessions.")
        # Push this slot into busy so placement skips it
        if session.scheduled_start and session.scheduled_end:
            app.busy.append((session.scheduled_start, session.scheduled_end))
    else:
        print(
            f"Marked Partial ({stopped:g} min). "
            f"Now flag={new_state.flag.value}, "
            f"ch index={new_state.chapter_index}, "
            f"{new_state.minutes_into_chapter:.0f} min into chapter."
        )
        app.completed_through = session.index  # this slot consumed; rebuild rest

    # Reschedule remaining book from new_state
    rest, _ = build_sessions(app.book, app.reading_state)
    plan = Plan(book=app.book, sessions=rest)
    # Start placing from tomorrow if missed today's slot, else today
    start_from = date.today()
    if outcome is SessionOutcome.MISSED and session.scheduled_start:
        start_from = session.scheduled_start.date() + timedelta(days=0)
    apply_plan_to_calendar(plan, app.settings, from_date=start_from, busy=app.busy)
    # Renumber for display continuity
    for i, s in enumerate(plan.sessions, start=1):
        s.index = i
    app.plan = plan
    app.approved = False
    print("\nRescheduled remaining plan:")
    _print_plan(plan)


def _cmd_worked_example(app: AppState) -> None:
    """Assert the flat-book demo produces My Reading sessions."""
    book = FELLOWSHIP_EXAMPLE
    sessions, _ = build_sessions(book)
    expected = [45.0, 14.0, 30.0, 40.0, 20.0]
    print("\n— Flat demo check (My Reading) —")
    ok = True
    if len(sessions) != 5:
        print(f"FAIL: expected 5 sessions, got {len(sessions)}")
        ok = False
    for i, session in enumerate(sessions):
        print(f"  Session {session.index}: {session.describe()}  [{session.minutes:g} min]")
        if i < len(expected) and abs(session.minutes - expected[i]) > 0.01:
            print(f"    FAIL: expected ~{expected[i]:g} min")
            ok = False
    if sessions:
        if not (
            len(sessions[0].segments) == 1
            and sessions[0].segments[0].chapter_number == 1
            and sessions[0].flag_after is ChapterFlag.NEW
        ):
            print("  FAIL: session 1 should be Ch 1 only, flag New")
            ok = False
        if len(sessions) >= 2:
            nums = [s.chapter_number for s in sessions[1].segments]
            if nums != [2, 3] or sessions[1].flag_after is not ChapterFlag.NEW:
                print("  FAIL: session 2 should be Ch 2+3 (14), flag New")
                ok = False
        if len(sessions) >= 3:
            if (
                sessions[2].segments[0].chapter_number != 4
                or abs(sessions[2].minutes - 30) > 0.01
                or sessions[2].flag_after is not ChapterFlag.CONTINUE
            ):
                print("  FAIL: session 3 should be 30 of Ch 4, flag Continue")
                ok = False
        if len(sessions) >= 4:
            if (
                sessions[3].segments[0].chapter_number != 4
                or abs(sessions[3].minutes - 40) > 0.01
                or sessions[3].flag_after is not ChapterFlag.NEW
            ):
                print("  FAIL: session 4 should finish Ch 4 (40), flag New")
                ok = False
        if len(sessions) >= 5:
            if (
                sessions[4].segments[0].chapter_number != 5
                or abs(sessions[4].minutes - 20) > 0.01
            ):
                print("  FAIL: session 5 should be Ch 5 (20)")
                ok = False
    print("PASS" if ok else "FAIL")
    # Also load into app for further poking
    load = _prompt("Load this example into the harness? [Y/n]", default="y").lower()
    if load != "n":
        app.book = Book(
            title=book.title,
            author=book.author,
            chapters=[Chapter(c.number, c.title, c.minutes) for c in book.chapters],
        )
        app.reading_state = ReadingState()
        app.completed_through = 0
        app.approved = False
        sessions2, _ = build_sessions(app.book)
        app.plan = Plan(book=app.book, sessions=sessions2)
        apply_plan_to_calendar(app.plan, app.settings, from_date=date.today())


def _print_plan(plan: Plan) -> None:
    print(f"\nPlan for “{plan.book.title}” — {len(plan.sessions)} sessions")
    if plan.finish_date:
        print(f"Finish date: {plan.finish_date.isoformat()}")
    print("-" * 60)
    for session in plan.sessions:
        when = ""
        if session.scheduled_start and session.scheduled_end:
            when = (
                f"  @ {session.scheduled_start:%a %m/%d %H:%M}"
                f"–{session.scheduled_end:%H:%M}"
            )
        print(
            f"  S{session.index:02d}  {session.minutes:5.1f} min  "
            f"→ {session.flag_after.value:8s}{when}"
        )
        print(f"        {session.describe()}")
    print("-" * 60)
    print(f"Total reading time: {plan.total_session_minutes:.0f} min")


def _plan_to_dict(plan: Plan) -> dict:
    return {
        "book": {
            "title": plan.book.title,
            "author": plan.book.author,
            "has_sections": plan.book.has_sections,
            "chapters": [
                {
                    "number": c.number,
                    "title": c.title,
                    "minutes": c.minutes,
                    "section_id": c.section_id,
                    "section_title": c.section_title or None,
                }
                for c in plan.book.chapters
            ],
        },
        "finish_date": plan.finish_date.isoformat() if plan.finish_date else None,
        "sessions": [
            {
                "index": s.index,
                "minutes": s.minutes,
                "flag_after": s.flag_after.value,
                "summary": s.chapter_summary,
                "describe": s.describe(),
                "scheduled_start": s.scheduled_start.isoformat() if s.scheduled_start else None,
                "scheduled_end": s.scheduled_end.isoformat() if s.scheduled_end else None,
                "calendar_event_id": s.calendar_event_id,
                "segments": [
                    {
                        "chapter_number": seg.chapter_number,
                        "minutes": seg.minutes,
                        "remaining_after": seg.remaining_after,
                        "is_partial": seg.is_partial,
                    }
                    for seg in s.segments
                ],
            }
            for s in plan.sessions
        ],
    }


def _prompt(label: str, default: str | None = None) -> str:
    suffix = f" ({default})" if default is not None else ""
    raw = input(f"{label}{suffix}: ").strip()
    if not raw and default is not None:
        return default
    return raw


if __name__ == "__main__":
    sys.exit(main())
