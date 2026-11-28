from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import Enum
from typing import Optional


class ChapterFlag(str, Enum):
    NEW = "New"
    CONTINUE = "Continue"


class SessionOutcome(str, Enum):
    DONE = "Done"
    PARTIAL = "Partial"
    MISSED = "Missed"


@dataclass
class Chapter:
    number: int
    title: str
    minutes: float  # estimated reading time at the reader's pace
    # Optional part/Book grouping from EPUB TOC hierarchy. None = no section
    # (flat books never stop for section boundaries).
    section_id: Optional[str] = None
    section_title: str = ""

    def __post_init__(self) -> None:
        if self.minutes < 0:
            raise ValueError("chapter minutes must be non-negative")


@dataclass
class Book:
    title: str
    chapters: list[Chapter]
    author: str = ""

    @property
    def total_minutes(self) -> float:
        return sum(c.minutes for c in self.chapters)

    @property
    def has_sections(self) -> bool:
        return any(c.section_id is not None for c in self.chapters)


@dataclass
class ReadingWindow:
    """A recurring weekday window when the reader can read."""

    weekday: int  # Monday=0 … Sunday=6
    start: time
    end: time

    def __post_init__(self) -> None:
        if not 0 <= self.weekday <= 6:
            raise ValueError("weekday must be 0–6 (Mon–Sun)")
        if self.end <= self.start:
            raise ValueError("window end must be after start")

    @property
    def duration_minutes(self) -> float:
        start_dt = datetime.combine(date.today(), self.start)
        end_dt = datetime.combine(date.today(), self.end)
        return (end_dt - start_dt).total_seconds() / 60


@dataclass
class Settings:
    words_per_minute: float = 250.0
    windows: list[ReadingWindow] = field(default_factory=list)
    calendar_name: str = "Reading"
    session_buffer_minutes: float = 5.0

    def __post_init__(self) -> None:
        if self.words_per_minute <= 0:
            raise ValueError("words_per_minute must be positive")


@dataclass
class SessionSegment:
    """One chapter (or part of a chapter) inside a session."""

    chapter_number: int
    chapter_title: str
    minutes: float
    remaining_after: float  # minutes left in that chapter after this segment
    is_partial: bool = False


@dataclass
class Session:
    index: int
    segments: list[SessionSegment]
    flag_after: ChapterFlag
    scheduled_start: Optional[datetime] = None
    scheduled_end: Optional[datetime] = None
    calendar_event_id: Optional[str] = None

    @property
    def minutes(self) -> float:
        return sum(s.minutes for s in self.segments)

    @property
    def chapter_summary(self) -> str:
        nums = [s.chapter_number for s in self.segments]
        if len(nums) == 1:
            seg = self.segments[0]
            if seg.is_partial:
                return f"Ch {seg.chapter_number} (partial, {seg.minutes:.0f} min)"
            return f"Ch {seg.chapter_number}"
        return f"Ch {nums[0]} to {nums[-1]}"

    def describe(self) -> str:
        parts = []
        for seg in self.segments:
            label = f"Ch {seg.chapter_number}"
            if seg.chapter_title:
                label += f" “{seg.chapter_title}”"
            if seg.is_partial:
                label += (
                    f" — {seg.minutes:g} min "
                    f"(stop; {seg.remaining_after:g} min left)"
                )
            else:
                label += f" — {seg.minutes:g} min"
            parts.append(label)
        return "; ".join(parts)


@dataclass
class ReadingState:
    """Where the reader actually is in the book (for reschedule)."""

    flag: ChapterFlag = ChapterFlag.NEW
    chapter_index: int = 0  # 0-based index into book.chapters
    minutes_into_chapter: float = 0.0
    short_chapter_counter: int = 0  # unused (My Reading is time-based; kept for state clone)

    def clone(self) -> ReadingState:
        return ReadingState(
            flag=self.flag,
            chapter_index=self.chapter_index,
            minutes_into_chapter=self.minutes_into_chapter,
            short_chapter_counter=self.short_chapter_counter,
        )


@dataclass
class Plan:
    book: Book
    sessions: list[Session]
    finish_date: Optional[date] = None
    settings: Optional[Settings] = None

    @property
    def total_session_minutes(self) -> float:
        return sum(s.minutes for s in self.sessions)
