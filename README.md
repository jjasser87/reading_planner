# Reading Planner

Terminal testing interface for the [Reading app plan](https://app.notion.com/p/42674eb042938127b539f3bb661f64e0).

Focused on exercising the MVP flows from that plan — not a full product:

1. **Setup** — pace (wpm), reading windows, calendar name
2. **Add a book** — EPUB import, worked example, manual chapter minutes, or page ranges
3. **Chapter lengths** — edit estimated minutes
4. **Plan preview** — session list from the scheduling rules + finish date
5. **Approve** — write mock “Reading” calendar events
6. **Outcomes** — Done / Partial / Missed with full reschedule of the rest

## Requirements

- Python 3.10+
- DRM-free `.epub` files for import (Kindle/Adobe DRM will be rejected)

## Install

```bash
pip install -e ".[dev]"
```

## Run

Interactive harness:

```bash
python3 -m reading_planner
# or
reading-planner
```

In the menu: **2 → d** and give a path to a `.epub`. Chapter word counts are converted to minutes with your pace (default 250 wpm). Then **4** preview / **5** approve.

One-shot commands:

```bash
python3 -m reading_planner --demo
python3 -m reading_planner --epub /path/to/book.epub
python3 -m reading_planner --epub /path/to/book.epub --wpm 220 --json
```

## Tests

```bash
python3 -m pytest
```

The suite includes a flat-book example (chapter times 45, 8, 6, 70, 20 → five sessions of 45 / 14 / 30 / 40 / 20 minutes) and EPUB import fixtures.

## Scheduling rules (summary)

Canonical source: [My Reading](https://app.notion.com/p/42474eb042938043bdd9c4bb14cda052). Each book carries a flag: **New** or **Continue**.

- **Continue**, ≥ 60 remaining → read 30, keep Continue
- **Continue**, &lt; 60 remaining → finish chapter, flag → New
- **New**, chapter ≥ 60 → read 30, stop, flag → Continue
- **New**, chapter &lt; 60 → read it; keep reading until the session reaches 10 min (e.g. 8 + 59 → 67). If the next chapter is still ≥ 60 while under 10, take 30 of it and Continue
- **Section boundary** → once the session has 10+ min, ending a section stops it. A session still under 10 carries into the next section
- **Short section ender** → once the session has 10+, if the next chapter is under 10 and ends the section, read it too and stop (e.g. 8 + 59 + 9 → 76)
- **Short book ender** → same absorb when the next chapter is under 10 and ends the book (last chapter), including flat books (e.g. 12 + last 5 → 17)
- Flat books (no TOC hierarchy) ignore section stops; the short book-ender absorb still applies

EPUB import preserves NCX / nested nav hierarchy: parent entries (e.g. “Book One”) become `section_id` / `section_title` on their child chapters.
