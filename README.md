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

The suite includes the plan’s worked example (chapter times 45, 8, 6, 70, 20 → four sessions of 45 / 44 / 40 / 20 minutes) and EPUB import fixtures.

## Scheduling rules (summary)

Each book carries a flag: **New** or **Continue**.

- **New**, chapter ≥ 60 min → read 30, stop, flag → Continue
- **New**, chapter &lt; 60 → read it, counter +1; stop if ≥ 10 min; if &lt; 10 keep going while counter &lt; 3 (and may take 30 of a following long chapter)
- **Continue**, ≥ 60 remaining → read 30, keep Continue
- **Continue**, &lt; 60 remaining → finish chapter, flag → New
- **Section boundary** → prefer stopping before the next part/Book. Soft-cross only when the session so far is under 10 min *and* the entire next section is also under 10 min; a long incoming section always starts its own session. Flat books (no TOC hierarchy) ignore this.

EPUB import preserves NCX / nested nav hierarchy: parent entries (e.g. “Book One”) become `section_id` / `section_title` on their child chapters.
