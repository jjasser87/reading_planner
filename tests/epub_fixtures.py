"""Build tiny DRM-free EPUBs in memory / on disk for tests."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path


def write_sample_epub(path: Path) -> Path:
    """Two-chapter EPUB with known word counts (~100 and ~50 words)."""
    ch1_words = " ".join(["alpha"] * 100)
    ch2_words = " ".join(["beta"] * 50)

    files = {
        "mimetype": b"application/epub+zip",
        "META-INF/container.xml": b"""<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf"
              media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
""",
        "OEBPS/content.opf": b"""<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">test-epub-001</dc:identifier>
    <dc:title>Sample Test Book</dc:title>
    <dc:creator>Test Author</dc:creator>
    <dc:language>en</dc:language>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="c1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>
    <item id="c2" href="chapter2.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="nav"/>
    <itemref idref="c1"/>
    <itemref idref="c2"/>
  </spine>
</package>
""",
        "OEBPS/nav.xhtml": b"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
  <head><title>Nav</title></head>
  <body>
    <nav epub:type="toc">
      <ol>
        <li><a href="chapter1.xhtml">First Chapter</a></li>
        <li><a href="chapter2.xhtml">Second Chapter</a></li>
      </ol>
    </nav>
  </body>
</html>
""",
        "OEBPS/chapter1.xhtml": f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
  <head><title>First</title></head>
  <body><h1>First Chapter</h1><p>{ch1_words}</p></body>
</html>
""".encode(),
        "OEBPS/chapter2.xhtml": f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
  <head><title>Second</title></head>
  <body><h1>Second Chapter</h1><p>{ch2_words}</p></body>
</html>
""".encode(),
    }

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        # mimetype must be first and uncompressed for strict EPUB, but ZipFile
        # default is fine for our importer.
        for name, data in files.items():
            zf.writestr(name, data)
    return path


def write_sectioned_ncx_epub(path: Path) -> Path:
    """EPUB2-style NCX with two nested Books (sections) and short chapters.

    Structure mirrors Forever Free: front-matter leaf (Epigraph), part title
    pages nesting chapter navPoints, then back-matter bio. Part pages are
    near-empty so default min_words drops them; chapters keep the parent's
    section_id. Front/back leaves are long enough to import if not skipped.
    """
    # ~50 words each → under the 10-min stop at 250 wpm; useful for packing tests
    # when wpm is lowered in a test.
    ch_body = " ".join(["word"] * 50)
    front_body = " ".join(["front"] * 80)
    bio_body = " ".join(["bio"] * 80)
    files = {
        "mimetype": b"application/epub+zip",
        "META-INF/container.xml": b"""<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf"
              media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
""",
        "OEBPS/content.opf": b"""<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">sectioned-epub-001</dc:identifier>
    <dc:title>Sectioned Test Book</dc:title>
    <dc:creator>Section Author</dc:creator>
    <dc:language>en</dc:language>
  </metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="epi" href="epigraph.html" media-type="application/xhtml+xml"/>
    <item id="p1" href="part1.html" media-type="application/xhtml+xml"/>
    <item id="c1" href="ch1.html" media-type="application/xhtml+xml"/>
    <item id="c2" href="ch2.html" media-type="application/xhtml+xml"/>
    <item id="p2" href="part2.html" media-type="application/xhtml+xml"/>
    <item id="c3" href="ch3.html" media-type="application/xhtml+xml"/>
    <item id="c4" href="ch4.html" media-type="application/xhtml+xml"/>
    <item id="bio" href="authorbio.html" media-type="application/xhtml+xml"/>
  </manifest>
  <spine toc="ncx">
    <itemref idref="epi"/>
    <itemref idref="p1"/>
    <itemref idref="c1"/>
    <itemref idref="c2"/>
    <itemref idref="p2"/>
    <itemref idref="c3"/>
    <itemref idref="c4"/>
    <itemref idref="bio"/>
  </spine>
</package>
""",
        "OEBPS/toc.ncx": b"""<?xml version="1.0"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="sectioned-epub-001"/>
    <meta name="dtb:depth" content="2"/>
  </head>
  <docTitle><text>Sectioned Test Book</text></docTitle>
  <navMap>
    <navPoint id="epi" playOrder="1">
      <navLabel><text>Epigraph</text></navLabel>
      <content src="epigraph.html"/>
    </navPoint>
    <navPoint id="part1" playOrder="2">
      <navLabel><text>Book One: Genesis</text></navLabel>
      <content src="part1.html"/>
      <navPoint id="c1" playOrder="3">
        <navLabel><text>One</text></navLabel>
        <content src="ch1.html"/>
      </navPoint>
      <navPoint id="c2" playOrder="4">
        <navLabel><text>Two</text></navLabel>
        <content src="ch2.html"/>
      </navPoint>
    </navPoint>
    <navPoint id="part2" playOrder="5">
      <navLabel><text>Book Two: Exodus</text></navLabel>
      <content src="part2.html"/>
      <navPoint id="c3" playOrder="6">
        <navLabel><text>Three</text></navLabel>
        <content src="ch3.html"/>
      </navPoint>
      <navPoint id="c4" playOrder="7">
        <navLabel><text>Four</text></navLabel>
        <content src="ch4.html"/>
      </navPoint>
    </navPoint>
    <navPoint id="bio" playOrder="8">
      <navLabel><text>A Biography of the Author</text></navLabel>
      <content src="authorbio.html"/>
    </navPoint>
  </navMap>
</ncx>
""",
        "OEBPS/epigraph.html": f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Epigraph</h1><p>{front_body}</p></body></html>
""".encode(),
        "OEBPS/part1.html": b"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Book One</h1></body></html>
""",
        "OEBPS/part2.html": b"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Book Two</h1></body></html>
""",
        "OEBPS/ch1.html": f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>One</h1><p>{ch_body}</p></body></html>
""".encode(),
        "OEBPS/ch2.html": f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Two</h1><p>{ch_body}</p></body></html>
""".encode(),
        "OEBPS/ch3.html": f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Three</h1><p>{ch_body}</p></body></html>
""".encode(),
        "OEBPS/ch4.html": f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Four</h1><p>{ch_body}</p></body></html>
""".encode(),
        "OEBPS/authorbio.html": f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Bio</h1><p>{bio_body}</p></body></html>
""".encode(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return path


def write_drm_stub_epub(path: Path) -> Path:
    """EPUB that declares encrypted XHTML content (should be rejected)."""
    files = {
        "mimetype": b"application/epub+zip",
        "META-INF/container.xml": b"""<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
""",
        "META-INF/encryption.xml": b"""<?xml version="1.0"?>
<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container"
            xmlns:enc="http://www.w3.org/2001/04/xmlenc#">
  <enc:EncryptedData>
    <enc:EncryptionMethod Algorithm="http://ns.adobe.com/pdf/enc#RC"/>
    <enc:CipherData>
      <enc:CipherReference URI="OEBPS/chapter1.xhtml"/>
    </enc:CipherData>
  </enc:EncryptedData>
</encryption>
""",
        "OEBPS/content.opf": b"""<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">drm-stub</dc:identifier>
    <dc:title>Locked Book</dc:title>
    <dc:language>en</dc:language>
  </metadata>
  <manifest>
    <item id="c1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="c1"/>
  </spine>
</package>
""",
        "OEBPS/chapter1.xhtml": b"<html><body>secret</body></html>",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return path
