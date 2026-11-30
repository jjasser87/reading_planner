"""Import a DRM-free EPUB as a Book with per-chapter minute estimates.

EPUB is a ZIP of XHTML. We walk the TOC (nav/NCX) when present, otherwise the
spine, count words in each content document, and convert with the reader's pace.

Nested TOC entries become sections only when the parent looks like a real
structural marker (Book / Part / Volume / Section). Accidental nesting — empty
NCX labels wrapping a fragment, decorative separators, chapter-with-subentry —
is flattened so those parents stay ordinary chapters.

When the TOC has structural sections, book start is the first such parent
(e.g. Book One). Top-level leaves before that (epigraph, ads) and after the
last section (bio, bonus title pages) are treated as front/back matter and
dropped. Flat TOCs keep name-based skip hints only.

Encrypted/DRM titles are rejected with a clear error — Kindle DRM files cannot
be read this way.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

from reading_planner.models import Book, Chapter

# Strip namespaces so we can use plain tag names.
_NS_RE = re.compile(r"\{[^}]+\}")
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?")

# Parent TOC labels that mark multi-chapter Books/Parts (My Reading sections).
_STRUCTURAL_SECTION_RE = re.compile(
    r"^\s*(book|part|volume|section)\b",
    re.IGNORECASE,
)

_SKIP_NAME_HINTS = (
    "cover",
    "titlepage",
    "title-page",
    "copyright",
    "toc",
    "contents",
    "nav",
    "colophon",
    "dedication",
    "halftitle",
    "also-by",
    "also by",
    "epigraph",
    "foreword",
    "preface",
    "acknowledgment",
    "acknowledgement",
    "afterword",
    "about the author",
    "about-the-author",
    "from the author",
    "authorbio",
    "biography",
    "praise for",
)


@dataclass
class EpubChapterRaw:
    title: str
    href: str
    words: int
    section_id: str | None = None
    section_title: str = ""


@dataclass
class TocEntry:
    """One TOC leaf (chapter) or section parent with nested children."""

    title: str
    href: str
    children: list["TocEntry"] = field(default_factory=list)

    @property
    def is_section(self) -> bool:
        return bool(self.children)

    @property
    def is_structural_section(self) -> bool:
        """True when nesting marks a Book/Part/Volume/Section, not TOC noise."""
        return bool(self.children) and bool(
            _STRUCTURAL_SECTION_RE.match(self.title or "")
        )


class EpubImportError(ValueError):
    """Raised when an EPUB cannot be imported."""


def book_from_epub(
    path: str | Path,
    *,
    words_per_minute: float = 250.0,
    min_words: int = 40,
    include_short: bool = False,
) -> Book:
    """Load *path* and return a Book with minutes = words / wpm.

    Short front/back-matter documents (< *min_words*) are dropped unless
    *include_short* is True.
    """
    if words_per_minute <= 0:
        raise ValueError("words_per_minute must be positive")

    epub_path = Path(path).expanduser()
    if not epub_path.is_file():
        raise EpubImportError(f"file not found: {epub_path}")

    try:
        with zipfile.ZipFile(epub_path) as zf:
            _reject_drm(zf)
            opf_path = _opf_path(zf)
            opf_dir = posixpath.dirname(opf_path)
            opf_root = _parse_xml(zf.read(opf_path))
            title, author = _metadata(opf_root)
            manifest = _manifest(opf_root, opf_dir)
            spine_ids = _spine_ids(opf_root)
            toc_entries = _toc_entries(zf, manifest, opf_root)

            raw_chapters = _chapters_from_toc(zf, toc_entries, min_words, include_short)
            if not raw_chapters:
                raw_chapters = _chapters_from_spine(
                    zf, spine_ids, manifest, min_words, include_short
                )
    except zipfile.BadZipFile as exc:
        raise EpubImportError(
            f"not a valid EPUB (expected a ZIP): {epub_path}"
        ) from exc

    if not raw_chapters:
        raise EpubImportError(
            "no readable chapters found — file may be empty, image-only, or DRM-protected"
        )

    chapters = [
        Chapter(
            number=i,
            title=ch.title or f"Chapter {i}",
            minutes=round(ch.words / words_per_minute, 1),
            section_id=ch.section_id,
            section_title=ch.section_title,
        )
        for i, ch in enumerate(raw_chapters, start=1)
    ]
    return Book(title=title or epub_path.stem, author=author, chapters=chapters)


def words_to_minutes(words: int, words_per_minute: float) -> float:
    if words_per_minute <= 0:
        raise ValueError("words_per_minute must be positive")
    return words / words_per_minute


# --- ZIP / OPF helpers -------------------------------------------------------


def _reject_drm(zf: zipfile.ZipFile) -> None:
    names = set(zf.namelist())
    if "META-INF/encryption.xml" not in names:
        return
    try:
        root = _parse_xml(zf.read("META-INF/encryption.xml"))
    except ET.ParseError as exc:
        raise EpubImportError(
            "EPUB has encryption.xml but it could not be parsed — likely DRM-protected"
        ) from exc
    # Font obfuscation is common and OK; EncryptedData targeting content XHTML is not.
    encrypted = []
    for el in root.iter():
        tag = _local(el.tag)
        if tag == "EncryptionMethod":
            alg = el.attrib.get("Algorithm", "")
            # Adobe/IDPF font obfuscation URIs are fine; others suggest DRM.
            if "font" in alg.lower() or "obfuscation" in alg.lower():
                continue
            if alg:
                encrypted.append(alg)
        if tag == "CipherReference":
            uri = el.attrib.get("URI", "")
            if uri.lower().endswith((".xhtml", ".html", ".htm", ".xml")):
                encrypted.append(uri)
    if encrypted:
        raise EpubImportError(
            "this EPUB appears DRM-protected (encrypted content). "
            "Only DRM-free EPUBs can be imported."
        )


def _opf_path(zf: zipfile.ZipFile) -> str:
    try:
        data = zf.read("META-INF/container.xml")
    except KeyError as exc:
        raise EpubImportError("missing META-INF/container.xml — not a valid EPUB") from exc
    root = _parse_xml(data)
    for el in root.iter():
        if _local(el.tag) == "rootfile":
            full = el.attrib.get("full-path")
            if full:
                return full
    raise EpubImportError("container.xml has no rootfile")


def _parse_xml(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise EpubImportError(f"invalid XML in EPUB: {exc}") from exc


def _local(tag: str) -> str:
    return _NS_RE.sub("", tag)


def _metadata(opf_root: ET.Element) -> tuple[str, str]:
    title = ""
    author = ""
    for el in opf_root.iter():
        name = _local(el.tag)
        if name == "title" and el.text and not title:
            title = el.text.strip()
        elif name == "creator" and el.text and not author:
            author = el.text.strip()
    return title, author


def _manifest(opf_root: ET.Element, opf_dir: str) -> dict[str, dict[str, str]]:
    """id → {href, media-type, properties} with href resolved relative to OPF."""
    items: dict[str, dict[str, str]] = {}
    for el in opf_root.iter():
        if _local(el.tag) != "item":
            continue
        item_id = el.attrib.get("id")
        href = el.attrib.get("href")
        if not item_id or not href:
            continue
        items[item_id] = {
            "href": _join(opf_dir, href),
            "media-type": el.attrib.get("media-type", ""),
            "properties": el.attrib.get("properties", ""),
        }
    return items


def _spine_ids(opf_root: ET.Element) -> list[str]:
    ids: list[str] = []
    for el in opf_root.iter():
        if _local(el.tag) == "itemref":
            idref = el.attrib.get("idref")
            if idref:
                ids.append(idref)
    return ids


def _join(base: str, rel: str) -> str:
    if not base:
        return posixpath.normpath(rel)
    return posixpath.normpath(posixpath.join(base, rel))


# --- TOC ---------------------------------------------------------------------


def _toc_entries(
    zf: zipfile.ZipFile,
    manifest: dict[str, dict[str, str]],
    opf_root: ET.Element,
) -> list[TocEntry]:
    """Return ordered TOC tree from nav or NCX (preserves nesting)."""
    nav_href = None
    ncx_href = None
    fallback_nav_href = None
    for item in manifest.values():
        props = item.get("properties", "")
        media = item.get("media-type", "")
        href = item["href"]
        if "nav" in props.split():
            nav_href = href
        if media == "application/x-dtbncx+xml":
            ncx_href = href
        # EPUB2 packages often ship a nav XHTML without properties="nav".
        base = posixpath.basename(href).lower()
        if fallback_nav_href is None and base in (
            "nav.xhtml",
            "nav.html",
            "toc.xhtml",
            "toc.html",
        ):
            fallback_nav_href = href
    if not nav_href:
        nav_href = fallback_nav_href
    # Also check spine toc= attribute on OPF package/spine
    if not ncx_href:
        for el in opf_root.iter():
            if _local(el.tag) == "spine":
                toc_id = el.attrib.get("toc")
                if toc_id and toc_id in manifest:
                    ncx_href = manifest[toc_id]["href"]

    if nav_href and nav_href in zf.namelist():
        entries = _parse_nav(zf.read(nav_href), posixpath.dirname(nav_href))
        if entries:
            return entries
    if ncx_href and ncx_href in zf.namelist():
        entries = _parse_ncx(zf.read(ncx_href), posixpath.dirname(ncx_href))
        if entries:
            return entries
    return []


def _parse_nav(data: bytes, base: str) -> list[TocEntry]:
    """EPUB3 navigation document: preserve nested <ol>/<li> as sections."""
    text = data.decode("utf-8", errors="replace")
    # Prefer toc nav
    nav_match = re.search(
        r'<nav[^>]*epub:type=["\']toc["\'][^>]*>(.*?)</nav>',
        text,
        flags=re.I | re.S,
    )
    if not nav_match:
        nav_match = re.search(r"<nav[^>]*>(.*?)</nav>", text, flags=re.I | re.S)
    chunk = nav_match.group(1) if nav_match else text
    # Wrap so ElementTree has a single root; strip namespaces for simplicity.
    wrapped = f"<root>{chunk}</root>"
    wrapped = re.sub(r'\sxmlns(:\w+)?="[^"]*"', "", wrapped)
    wrapped = re.sub(r"\sxmlns(:\w+)?='[^']*'", "", wrapped)
    try:
        root = ET.fromstring(wrapped)
    except ET.ParseError:
        # Fallback: flat list of links (no section hierarchy).
        return _parse_nav_flat(chunk, base)

    # Find the outermost ol (or walk all top-level li).
    top_ol = None
    for el in root.iter():
        if _local(el.tag).lower() == "ol":
            top_ol = el
            break
    if top_ol is None:
        return _parse_nav_flat(chunk, base)
    return _nav_lis_to_entries(top_ol, base)


def _parse_nav_flat(chunk: str, base: str) -> list[TocEntry]:
    entries: list[TocEntry] = []
    for m in re.finditer(
        r'<a\s+[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', chunk, re.I | re.S
    ):
        href, label_html = m.group(1), m.group(2)
        title = _strip_tags(label_html).strip() or "Chapter"
        file_href = href.split("#", 1)[0]
        if not file_href:
            continue
        entries.append(TocEntry(title=title, href=_join(base, file_href)))
    return entries


def _nav_lis_to_entries(ol: ET.Element, base: str) -> list[TocEntry]:
    entries: list[TocEntry] = []
    for li in ol:
        if _local(li.tag).lower() != "li":
            continue
        title = ""
        href = ""
        child_ol = None
        for child in li:
            name = _local(child.tag).lower()
            if name == "a":
                href_raw = child.attrib.get("href", "")
                title = "".join(child.itertext()).strip() or "Chapter"
                file_href = href_raw.split("#", 1)[0]
                if file_href:
                    href = _join(base, file_href)
            elif name == "ol":
                child_ol = child
            elif name == "span" and not title:
                title = "".join(child.itertext()).strip()
        children = _nav_lis_to_entries(child_ol, base) if child_ol is not None else []
        if not href and not children:
            continue
        entries.append(
            TocEntry(title=title or "Chapter", href=href or "", children=children)
        )
    return entries


def _parse_ncx(data: bytes, base: str) -> list[TocEntry]:
    """EPUB2 NCX: nested navPoints become sections with chapter children."""
    root = _parse_xml(data)

    def walk(nav_point: ET.Element) -> TocEntry:
        label = ""
        src = ""
        children: list[TocEntry] = []
        for child in nav_point:
            name = _local(child.tag)
            if name == "navLabel":
                for text_el in child:
                    if _local(text_el.tag) == "text" and text_el.text:
                        label = text_el.text.strip()
            elif name == "content":
                src = child.attrib.get("src", "")
            elif name == "navPoint":
                children.append(walk(child))
        file_href = src.split("#", 1)[0] if src else ""
        href = _join(base, file_href) if file_href else ""
        return TocEntry(title=label or "Chapter", href=href, children=children)

    entries: list[TocEntry] = []
    for el in root.iter():
        if _local(el.tag) == "navMap":
            for child in el:
                if _local(child.tag) == "navPoint":
                    entries.append(walk(child))
            break
    return entries


# --- Chapter assembly --------------------------------------------------------


def _body_toc_range(toc_entries: list[TocEntry]) -> tuple[int, int] | None:
    """Return inclusive [first, last] indices of structural section parents.

    Only Book/Part/Volume/Section parents count. Accidental nesting (empty NCX
    wrappers, decorative **** entries) must not truncate the body range.
    Returns None when there are no structural sections (flat TOC).
    """
    section_indexes = [
        i for i, e in enumerate(toc_entries) if e.is_structural_section
    ]
    if not section_indexes:
        return None
    return section_indexes[0], section_indexes[-1]


def _chapters_from_toc(
    zf: zipfile.ZipFile,
    toc_entries: list[TocEntry],
    min_words: int,
    include_short: bool,
) -> list[EpubChapterRaw]:
    """Flatten TOC leaves into chapters, preserving section_id from parents.

    Structural parents (e.g. \"Book One\") are section boundaries — their own
    href is skipped even if it has enough words (usually a part title page).
    Non-structural nesting is flattened so the parent remains a chapter.

    When structural sections exist, only entries from the first through the
    last are imported (front/back matter outside that span is dropped).
    """
    chapters: list[EpubChapterRaw] = []
    seen: set[str] = set()
    section_seq = 0
    body_range = _body_toc_range(toc_entries)

    def add_leaf(
        title: str,
        href: str,
        section_id: str | None,
        section_title: str,
    ) -> None:
        if not href or href in seen:
            return
        seen.add(href)
        if _should_skip(title, href):
            return
        words = _word_count_in_zip(zf, href)
        if words < min_words and not include_short:
            return
        chapters.append(
            EpubChapterRaw(
                title=title,
                href=href,
                words=words,
                section_id=section_id,
                section_title=section_title,
            )
        )

    def walk(
        entry: TocEntry,
        section_id: str | None,
        section_title: str,
    ) -> None:
        nonlocal section_seq
        if entry.is_structural_section:
            section_seq += 1
            sid = f"section-{section_seq}"
            stitle = entry.title
            # Do not add the parent href as a chapter; children carry the section.
            for child in entry.children:
                walk(child, sid, stitle)
            return
        if entry.is_section:
            # TOC noise nesting: keep parent as a chapter when its file is not
            # already covered by a child, then walk children as ordinary leaves.
            child_hrefs = {c.href for c in entry.children if c.href}
            if entry.href and entry.href not in child_hrefs:
                add_leaf(entry.title, entry.href, section_id, section_title)
            for child in entry.children:
                walk(child, section_id, section_title)
            return
        add_leaf(entry.title, entry.href, section_id, section_title)

    if body_range is not None:
        start, end = body_range
        entries = toc_entries[start : end + 1]
    else:
        entries = toc_entries

    for entry in entries:
        walk(entry, None, "")
    return chapters


def _chapters_from_spine(
    zf: zipfile.ZipFile,
    spine_ids: list[str],
    manifest: dict[str, dict[str, str]],
    min_words: int,
    include_short: bool,
) -> list[EpubChapterRaw]:
    chapters: list[EpubChapterRaw] = []
    n = 1
    for item_id in spine_ids:
        item = manifest.get(item_id)
        if not item:
            continue
        media = item["media-type"]
        props = item.get("properties", "")
        href = item["href"]
        if media and "html" not in media and "xml" not in media:
            continue
        if "nav" in props.split() or "cover-image" in props.split():
            continue
        if _should_skip("", href):
            continue
        words = _word_count_in_zip(zf, href)
        if words < min_words and not include_short:
            continue
        chapters.append(
            EpubChapterRaw(title=f"Chapter {n}", href=href, words=words)
        )
        n += 1
    return chapters


def _should_skip(title: str, href: str) -> bool:
    blob = f"{title} {posixpath.basename(href)}".lower()
    return any(hint in blob for hint in _SKIP_NAME_HINTS)


def _word_count_in_zip(zf: zipfile.ZipFile, href: str) -> int:
    # Try exact path, then common alternates
    candidates = [href, href.lstrip("/")]
    data = None
    for name in candidates:
        if name in zf.namelist():
            data = zf.read(name)
            break
    if data is None:
        # Case-insensitive fallback
        lower_map = {n.lower(): n for n in zf.namelist()}
        for name in candidates:
            real = lower_map.get(name.lower())
            if real:
                data = zf.read(real)
                break
    if data is None:
        return 0
    text = _html_to_text(data.decode("utf-8", errors="replace"))
    return len(_WORD_RE.findall(text))


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in ("script", "style", "svg", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "svg", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data:
            self.parts.append(data)


def _html_to_text(html: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return _strip_tags(html)
    return " ".join(parser.parts)


def _strip_tags(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", html)
