"""The EPUB edition of the books: an EPUB 3 file for each book, made from the same committed files as the web edition, and the record of each EPUB's revision (docs/books.md#the-epub-edition).

Like qslex.books.site, this module imports nothing that loads qslex.latin2qs, qslex.fixups or any third-party package, because the Pages workflow builds the EPUBs with the site command on a Python that has no packages installed. qslex/books/__main__.py runs it for `python -m qslex.books epub` before the build command's modules are imported.

The package follows the layout of Standard Ebooks' EPUBs. The zip file is written so that two builds from the same commit are the same bytes on any machine: every entry is stored uncompressed, because deflate's output differs between zlib implementations and some Python builds link zlib-ng; and every entry has the book's revision as its timestamp, the same permissions, and no extra fields.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import re
import sys
import tomllib
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from qslex.books.manifest import (
    ENDNOTES,
    IMAGES,
    LOCAL_STYLESHEET,
    MANIFEST,
    PICTURES,
    TEXT,
    Book,
    ManifestError,
    discover,
    load_book,
    shown,
)
from qslex.books.markup import (
    EPUB,
    GLOSS,
    HEADING,
    Tag,
    TransformError,
    attribute_value,
    end_tag,
    find,
    for_edition,
    markup,
    plain,
)
from qslex.books.matter import COMMENT_LINES, COVER_NAME, TEMPLATES
from qslex.desk import FONT_DIR, FONT_LICENSE, FONTS, PageError, asset, substitute
from qslex.readlex import repo_root

BOOKS = "books"

# books/templates/epub/ holds the templates of the package document and the navigation document, and the EPUB's own stylesheet. core.css is books/templates/core.css, which the web edition loads too.
EPUB_TEMPLATES = "epub"
PACKAGE_TEMPLATE = "content.opf"
NAVIGATION_TEMPLATE = "toc.xhtml"
EPUB_STYLESHEET = "epub.css"
CORE_STYLESHEET = "core.css"

# The fonts of the web edition (qslex.books.site.WEB_FONTS), by their keys in qslex.desk.FONTS and in the placeholders of epub.css. tests/test_books_epub.py checks that the two agree.
EPUB_FONTS = ("SANS_SENIOR_REGULAR", "SANS_SENIOR_BOLD", "MONO_REGULAR")

# The file in a book's directory that records the revision of its EPUB (docs/books.md#the-revision-record).
RECORD = "revision.toml"
RECORD_KEYS = frozenset({"revised", "contents-sha256"})

# The zip file's entries, after Standard Ebooks' EPUBs: mimetype first, the container, and the package in epub/.
MIMETYPE = "mimetype"
MEDIA_TYPE = b"application/epub+zip"
CONTAINER = "META-INF/container.xml"
PACKAGE = "epub"
PACKAGE_DOCUMENT = "content.opf"
NAVIGATION = "toc.xhtml"
CONTAINER_XML = f"""<?xml version="1.0" encoding="utf-8"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
\t<rootfiles>
\t\t<rootfile full-path="{PACKAGE}/{PACKAGE_DOCUMENT}" media-type="application/oebps-package+xml"/>
\t</rootfiles>
</container>
"""

MEDIA_TYPES = {
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
    ".woff2": "font/woff2",
    ".xhtml": "application/xhtml+xml",
    **PICTURES,
}

# The revision a book's record digests its EPUB with, so the digest changes only when something other than the revision does. A zip entry's timestamp cannot be earlier than 1980.
PLACEHOLDER = datetime(1980, 1, 1, tzinfo=UTC)

# ZipInfo's defaults depend on the platform, so each entry is marked as made on Unix (3), whose external attributes are a file's mode: a regular file its owner can write and everyone can read.
CREATE_SYSTEM = 3
ZIP_VERSION = 20
PERMISSIONS = 0o100644 << 16

# The web edition's stylesheets select data-epub-type, which the EPUB's XHTML does not have.
DATA_EPUB_TYPE = re.compile(r"\[data-epub-type(?=[~|^$*]?=|\])")
NAMESPACE = (
    "/* qslex.books.epub writes each selector on data-epub-type, which the web "
    "edition's HTML has, as a selector on epub:type, which the EPUB's XHTML has, "
    "and adds this @namespace rule. */\n"
    '@namespace epub "http://www.idpf.org/2007/ops";\n'
)

# Exit status for an EPUB that cannot be built.
NOT_BUILT = 2


class EpubError(ValueError):
    """A book whose EPUB cannot be made, or whose record of its revision does not match it. The message names the file at fault."""


class RevisionError(EpubError):
    """A book whose EPUB changed while the revision in its book.toml is not later than the one its record holds, or whose revision is earlier than the recorded one. The message names the files and the field to change."""


def timestamp(moment: datetime) -> str:
    """`moment` in UTC, to the second, such as 2026-12-14T18:30:00Z: the form of `dcterms:modified`, which TOML also reads as an offset date-time. Formatted without strftime, so the locale cannot change it."""
    m = moment.astimezone(UTC)
    return (
        f"{m.year:04d}-{m.month:02d}-{m.day:02d}"
        f"T{m.hour:02d}:{m.minute:02d}:{m.second:02d}Z"
    )


def file_name(book: Book) -> str:
    """The name of `book`'s EPUB: its author and title as its site path writes them, joined by an underscore, as Standard Ebooks names its EPUBs, such as h-p-lovecraft_short-fiction.epub."""
    return book.path.replace("/", "_") + ".epub"


# --- the revision record ------------------------------------------------------


@dataclass(frozen=True)
class Record:
    """What a book's revision.toml records: `revised`, the revision in its book.toml when `make books` last wrote the record, and `contents`, the SHA-256 of its EPUB's files made with the revision `PLACEHOLDER` (`digest()`)."""

    revised: datetime
    contents: str

    def text(self) -> str:
        """The record as `make books` writes it."""
        return (
            "# Written by `make books`; do not edit it by hand. It records the EPUB's "
            "revision and a SHA-256 of the EPUB's files made without it "
            "(docs/books.md#the-revision-record).\n"
            f"revised = {timestamp(self.revised)}\n"
            f'contents-sha256 = "{self.contents}"\n'
        )


def read_record(path: Path) -> Record | None:
    """The record in the file `path`, or None when there is no such file. Raises EpubError when the file is not a record as `make books` writes it."""
    if not path.is_file():
        return None
    form = "a revision record as `make books` writes it; restore it from git"
    try:
        table = tomllib.loads(path.read_bytes().decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise EpubError(f"{shown(path)}: not {form}: {error}") from error
    revised = table.get("revised")
    contents = table.get("contents-sha256")
    if (
        set(table) != RECORD_KEYS
        or not isinstance(revised, datetime)
        or revised.utcoffset() != timedelta(0)
        or not isinstance(contents, str)
        or not re.fullmatch(r"[0-9a-f]{64}", contents)
    ):
        raise EpubError(f"{shown(path)}: not {form}")
    return Record(revised, contents)


def revision(book: Book, record: Record | None, contents: str, path: Path) -> Record:
    """The record `make books` writes for `book`, whose EPUB's files have the digest `contents`, in place of `record`, which was read from `path` and is None when there was none.

    Raises RevisionError when the revision in book.toml is earlier than the recorded one, or when the EPUB has changed and the revision in book.toml is not later than the recorded one, so that every change to a book's EPUB comes with a later revision.
    """
    if record is None:
        return Record(book.revised, contents)
    manifest = shown(book.directory / MANIFEST)
    if book.revised < record.revised:
        raise RevisionError(
            f"revised in {manifest}, {timestamp(book.revised)}, is earlier than the "
            f"revision recorded in {shown(path)}, {timestamp(record.revised)}; set "
            f"revised to the date and time of this revision"
        )
    if contents != record.contents and book.revised == record.revised:
        raise RevisionError(
            f"the EPUB has changed since the revision recorded in {shown(path)}, "
            f"{timestamp(record.revised)}; set revised in {manifest} to the date and "
            f"time of this revision, which is later"
        )
    return Record(book.revised, contents)


# --- the files of the package -------------------------------------------------


def _decoded(path: Path, what: str) -> str:
    if not path.is_file():
        raise EpubError(f"{path}: no such {what}")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise EpubError(f"{path}: not UTF-8: {error.reason}") from error


def _template(path: Path) -> str:
    """The template at `path`, without the comments that stand on lines of their own, which are notes for its editor."""
    return COMMENT_LINES.sub("", _decoded(path, "template"))


def _filled(text: str, chunks: Mapping[str, str], where: Path) -> str:
    try:
        return substitute(text, chunks)
    except PageError as error:
        raise EpubError(f"{where}: {error}") from error


def epub_stylesheet(text: str) -> str:
    """The stylesheet `text`, written for the web edition, as the EPUB has it: each selector on data-epub-type selects epub:type instead, with the @namespace rule those selectors need, after the @charset rule. Comments are left as written."""
    pieces = re.split(r"(/\*.*?\*/)", text, flags=re.DOTALL)
    rules = "".join(
        piece if index % 2 else DATA_EPUB_TYPE.sub("[epub|type", piece)
        for index, piece in enumerate(pieces)
    )
    charset = re.match(r'@charset "[^"]*";\r?\n', rules)
    at = charset.end() if charset is not None else 0
    return rules[:at] + NAMESPACE + rules[at:]


def _with_stylesheets(text: str, hrefs: Sequence[str], where: str) -> str:
    """`text` with each stylesheet `<link>` in its `<head>` replaced by one for each of `hrefs`, in order, before `</head>`. A link that stands on a line of its own is removed with its line."""
    head = find(text, lambda t: t.name == "head")
    if head is None or not head.opening:
        raise EpubError(f"{where}: no <head> element")
    try:
        close = end_tag(text, head)
    except TransformError as error:
        raise EpubError(f"{where}: {error}") from error
    newline = "\r\n" if "\r\n" in text else "\n"
    out = [text[: head.end]]
    position = head.end
    for tag in markup(text, head.end, close.start):
        rel = tag.attributes.get("rel", "").split()
        if tag.name != "link" or tag.closing or "stylesheet" not in rel:
            continue
        start, end = tag.start, tag.end
        line_start = text.rfind("\n", 0, start) + 1
        line_end = text.find("\n", end)
        line_end = len(text) if line_end < 0 else line_end + 1
        if not text[line_start:start].strip() and not text[end:line_end].strip():
            start, end = line_start, line_end
        out.append(text[position:start])
        position = end
    at = text.rfind("\n", 0, close.start) + 1
    indent = text[at : close.start]
    if indent.strip() or at < position:
        at, indent, newline = close.start, "", ""
    out.append(text[position:at])
    out.extend(
        f'{indent}\t<link href="{attribute_value(href)}" rel="stylesheet" '
        f'type="text/css"/>{newline}'
        for href in hrefs
    )
    out.append(text[at:])
    return "".join(out)


@dataclass(frozen=True)
class Section:
    """A section of a story that the table of contents lists: the `id` it links to, its `label` in Latin letters, and the `sections` it lists under it."""

    id: str
    label: str
    sections: tuple[Section, ...]


@dataclass
class _Open:
    id: str
    depth: int
    label: str | None = None
    sections: list[Section] = field(default_factory=list)


def _label(text: str, tag: Tag, close: Tag) -> str:
    """The Latin text of the heading or `<hgroup>` between `tag` and `close`. The parts of an `<hgroup>`, such as a chapter's number and its title, are joined with a colon, as Standard Ebooks' tables of contents join them."""
    if tag.name != "hgroup":
        return plain(text[tag.end : close.start])
    parts = []
    skip = tag.end
    for child in markup(text, tag.end, close.start):
        if child.start < skip or not child.opening:
            continue
        child_close = end_tag(text, child)
        parts.append(plain(text[child.end : child_close.start]))
        skip = child_close.end
    return ": ".join(part for part in parts if part)


def _sections(text: str, start: int, end: int) -> tuple[Section, ...]:
    """The sections of a story in `text[start:end]` that the table of contents lists: each `<section>` with an `id` and a heading or `<hgroup>` of its own, directly in it or in its `<header>`, nested as the sections are. A section without a heading is not listed, and the sections inside it are listed in its place."""
    top: list[Section] = []
    names: list[str] = []
    nodes: list[_Open] = []
    skip = start
    for tag in markup(text, start, end):
        if tag.start < skip or not tag.name or tag.empty:
            continue
        if tag.closing:
            if names:
                names.pop()
            if nodes and len(names) == nodes[-1].depth:
                node = nodes.pop()
                parent = nodes[-1].sections if nodes else top
                if node.label:
                    parent.append(Section(node.id, node.label, tuple(node.sections)))
                else:
                    parent.extend(node.sections)
            continue
        if tag.name == "section" and tag.attributes.get("id"):
            nodes.append(_Open(tag.attributes["id"], len(names)))
        elif (
            nodes
            and nodes[-1].label is None
            and (tag.name == "hgroup" or HEADING.fullmatch(tag.name))
            and names[nodes[-1].depth + 1 :] in ([], ["header"])
        ):
            close = end_tag(text, tag)
            nodes[-1].label = _label(text, tag, close)
            skip = close.end
            continue
        names.append(tag.name)
    return tuple(top)


@dataclass(frozen=True)
class Document:
    """One file of a book's text as the EPUB has it.

    - `name`: its file name, such as imprint.xhtml.
    - `text`: its XHTML.
    - `title`: the text of its `<title>`, in Latin letters.
    - `language`: the `xml:lang` of its `<title>`, which the book build gives the language of the upstream file, the language of the text kept in Latin letters.
    - `sections`: the sections the table of contents lists under it. Only a story's are listed.
    """

    name: str
    text: str
    title: str
    language: str
    sections: tuple[Section, ...]


def epub_document(
    source: str,
    name: str,
    where: str,
    stylesheets: Sequence[str],
    files: frozenset[str],
    story: bool,
) -> Document:
    """The file of a book's text `source`, which the book build wrote, as the EPUB has it.

    The elements that only the web edition has are removed (`for_edition()`), each gloss span is replaced by the Quikscript it holds, and the stylesheet links in `<head>` are replaced by links to `stylesheets`. Everything else is copied as written. The labels of a story's sections are read from the gloss spans before they are removed. Raises EpubError when the file has no `<title>` with an `xml:lang` or no `<body>`, when its markup cannot be read, and when it links to anything but a place in the file, an https: URL or another file of the book, which `files` names as the text links to them: another file of the text by its name, and a picture by ../images/ and its name.
    """
    try:
        glossed = for_edition(source, EPUB)
        title = find(glossed, lambda t: t.name == "title")
        body = find(glossed, lambda t: t.name == "body")
        if title is None or body is None or not body.opening:
            raise EpubError(f"{where}: no <title> or no <body> element")
        title_text = glossed[title.end : end_tag(glossed, title).start]
        language = title.attributes.get("xml:lang")
        if not language:
            raise EpubError(f"{where}: the <title> has no xml:lang attribute")
        body_end = end_tag(glossed, body)
        sections = _sections(glossed, body.end, body_end.start) if story else ()

        text = GLOSS.sub(lambda m: m.group(2), glossed)
        text = _with_stylesheets(text, stylesheets, where)
        body = find(text, lambda t: t.name == "body")
        assert body is not None
        body_end = end_tag(text, body)
        for tag in markup(text, body.end, body_end.start):
            for attribute in ("href", "src"):
                link = tag.attributes.get(attribute)
                if link is None or link.startswith(("#", "https://")):
                    continue
                if link.partition("#")[0] not in files:
                    line = text.count("\n", 0, tag.start) + 1
                    raise EpubError(
                        f"{where}, line {line}: <{tag.name}> links to {link}, which "
                        f"is not in the book"
                    )
    except TransformError as error:
        raise EpubError(f"{where}: {error}") from error
    return Document(name, text, plain(title_text), language, sections)


def _entry(
    href: str,
    label: str,
    sections: Sequence[Section],
    file: str,
    level: int,
    language: str = "",
) -> list[str]:
    """The lines of one `<li>` of the table of contents, `level` tabs in, with an `<ol>` of `sections` under it."""
    tabs = "\t" * level
    lang = f' xml:lang="{attribute_value(language)}"' if language else ""
    lines = [
        f"{tabs}<li>",
        f'{tabs}\t<a href="{attribute_value(href)}"{lang}>{html.escape(label, quote=False)}</a>',
    ]
    if sections:
        lines.append(f"{tabs}\t<ol>")
        for section in sections:
            lines += _entry(
                f"{file}#{section.id}", section.label, section.sections, file, level + 2
            )
        lines.append(f"{tabs}\t</ol>")
    lines.append(f"{tabs}</li>")
    return lines


def navigation(
    template: str, book: Book, documents: Sequence[Document], where: Path
) -> str:
    """The navigation document of `book`'s EPUB, from `template`: a table of contents with an entry for each file of the text, in reading order, and an entry under each story for each of its sections; and the landmarks, as Standard Ebooks gives them: the first story, where the body matter begins, and the endnotes, when the book has them. Every label is in Latin letters: a file's `<title>`, a section's heading read from its gloss spans, and the book's title."""
    language = documents[0].language
    entries: list[str] = []
    for document in documents:
        href = f"{TEXT}/{document.name}"
        other = document.language if document.language != language else ""
        entries += _entry(href, document.title, document.sections, href, 4, other)
    marks = [(f"{TEXT}/{book.sources[0].output}", "bodymatter", book.title, "")]
    for document in documents:
        if document.name == f"{ENDNOTES}.xhtml":
            other = document.language if document.language != language else ""
            marks.append(
                (
                    f"{TEXT}/{document.name}",
                    "backmatter endnotes",
                    document.title,
                    other,
                )
            )
    landmarks = []
    for href, kind, label, other in marks:
        lang = f' xml:lang="{attribute_value(other)}"' if other else ""
        landmarks += [
            "\t\t\t\t<li>",
            f'\t\t\t\t\t<a href="{attribute_value(href)}" epub:type="{kind}"{lang}>'
            f"{html.escape(label, quote=False)}</a>",
            "\t\t\t\t</li>",
        ]
    return _filled(
        template,
        {
            "__QS_LANGUAGE__": attribute_value(language),
            "__QS_TOC__": "\n".join(entries),
            "__QS_LANDMARKS__": "\n".join(landmarks),
        },
        where,
    )


def _item_id(href: str) -> str:
    # Every name in the package is made of letters, digits, dots, hyphens and slashes, and begins with a letter, so this is an XML name, unique to each file.
    return href.replace("/", "-")


def package_document(
    template: str,
    book: Book,
    files: Sequence[str],
    spine: Sequence[str],
    language: str,
    revised: datetime,
    where: Path,
) -> str:
    """The package document of `book`'s EPUB, from `template`, with an item in its manifest for each of `files`, their paths under epub/, in path order, and an item in its spine for each of `spine`, in order."""
    items = []
    for href in sorted(files):
        suffix = href[href.rfind(".") :]
        if suffix not in MEDIA_TYPES:
            raise EpubError(f"{where}: no media type for {href}")
        properties = ""
        if href == f"images/{COVER_NAME}":
            properties = ' properties="cover-image"'
        elif href == NAVIGATION:
            properties = ' properties="nav"'
        items.append(
            f'\t\t<item href="{attribute_value(href)}" id="{_item_id(href)}" '
            f'media-type="{MEDIA_TYPES[suffix]}"{properties}/>'
        )
    itemrefs = [f'\t\t<itemref idref="{_item_id(href)}"/>' for href in spine]
    return _filled(
        template,
        {
            "__QS_LANGUAGE__": attribute_value(language),
            "__QS_WEB_URL__": attribute_value(book.url),
            "__QS_TITLE__": attribute_value(book.title),
            "__QS_AUTHOR__": attribute_value(book.author),
            "__QS_RELEASED__": book.released.isoformat(),
            "__QS_REVISED__": timestamp(revised),
            "__QS_EDITION_URL__": attribute_value(book.edition_url),
            "__QS_MANIFEST__": "\n".join(items),
            "__QS_SPINE__": "\n".join(itemrefs),
        },
        where,
    )


def epub_files(
    book: Book,
    texts: Mapping[str, str],
    images: Mapping[str, bytes],
    books: Path,
    root: Path,
    revised: datetime,
) -> dict[str, bytes]:
    """Every file of `book`'s EPUB but mimetype, by its path in the zip file.

    `texts` holds the files of the book's text by name, such as imprint.xhtml, as the book build writes them, and `images` the files of its images/ directory by name: its cover, cover.svg, and the picture of each of its illustrations. The book has endnotes when `texts` holds endnotes.xhtml. `books` is the directory that holds the books and templates/, and `root` the repository, which holds the vendored fonts. `revised` is the revision the package document gives.

    Raises EpubError for a template, text file, picture or stylesheet that is missing or cannot be used, and qslex.desk.PageError for a font that does not match its SHA-256.
    """
    templates = books / TEMPLATES
    files: dict[str, bytes] = {CONTAINER: CONTAINER_XML.encode("utf-8")}

    placeholders: dict[str, str] = {}
    for key in EPUB_FONTS:
        name = FONTS[key]
        files[f"{PACKAGE}/fonts/{name}"] = asset(FONT_DIR / name, root)
        placeholders[f"__QS_FONT_{key}__"] = f"../fonts/{name}"
    files[f"{PACKAGE}/fonts/{FONT_LICENSE}"] = (
        root / FONT_DIR / FONT_LICENSE
    ).read_bytes()

    # The order of the cascade is the web edition's: core.css, then the edition's own layer, then the book's local.css.
    sheet = templates / EPUB_TEMPLATES / EPUB_STYLESHEET
    sheets = {
        CORE_STYLESHEET: _decoded(templates / CORE_STYLESHEET, "template"),
        EPUB_STYLESHEET: _filled(_template(sheet), placeholders, sheet),
    }
    local = book.directory / LOCAL_STYLESHEET
    if local.is_file():
        sheets[LOCAL_STYLESHEET] = _decoded(local, "stylesheet")
    for name, text in sheets.items():
        files[f"{PACKAGE}/css/{name}"] = epub_stylesheet(text).encode("utf-8")
    hrefs = [f"../css/{name}" for name in sheets]

    pictures = [COVER_NAME] + [i.file for i in book.illustrations]
    for name in pictures:
        if name not in images:
            where = book.directory / IMAGES / name
            raise EpubError(f"{where}: no such file; build the book with `make books`")
        files[f"{PACKAGE}/{IMAGES}/{name}"] = images[name]

    endnotes = f"{ENDNOTES}.xhtml" in texts
    names = [f"{name}.xhtml" for name in book.reading_order(endnotes)]
    stories = {source.output for source in book.sources}
    # A file of the text links to another by its name, and to a picture in images/, which is beside text/ in the EPUB as in the book's directory.
    targets = frozenset(names) | {f"../{IMAGES}/{name}" for name in pictures}
    documents = []
    for name in names:
        where = book.directory / TEXT / name
        if name not in texts:
            raise EpubError(f"{where}: no such file; build the book with `make books`")
        document = epub_document(
            texts[name], name, str(where), hrefs, targets, name in stories
        )
        files[f"{PACKAGE}/{TEXT}/{name}"] = document.text.encode("utf-8")
        documents.append(document)

    nav = templates / EPUB_TEMPLATES / NAVIGATION_TEMPLATE
    files[f"{PACKAGE}/{NAVIGATION}"] = navigation(
        _template(nav), book, documents, nav
    ).encode("utf-8")

    opf = templates / EPUB_TEMPLATES / PACKAGE_TEMPLATE
    resources = [
        path.removeprefix(f"{PACKAGE}/") for path in files if path != CONTAINER
    ]
    files[f"{PACKAGE}/{PACKAGE_DOCUMENT}"] = package_document(
        _template(opf),
        book,
        resources,
        [f"{TEXT}/{name}" for name in names],
        documents[0].language,
        revised,
        opf,
    ).encode("utf-8")
    return files


def entries(files: Mapping[str, bytes]) -> list[tuple[str, bytes]]:
    """The entries of the zip file of `files`, in order: mimetype first, as EPUB requires, then the files by the UTF-8 bytes of their paths."""
    ordered = sorted(files.items(), key=lambda item: item[0].encode("utf-8"))
    return [(MIMETYPE, MEDIA_TYPE), *ordered]


def digest(files: Mapping[str, bytes]) -> str:
    """The SHA-256 of the entries of the zip file of `files`, each one's path, length and bytes. It is computed from the entries rather than the zip file's bytes, so it does not change if zipfile changes how it writes the same entries."""
    hash = hashlib.sha256()
    for name, data in entries(files):
        hash.update(f"{name}\0{len(data)}\0".encode())
        hash.update(data)
    return hash.hexdigest()


def zipped(files: Mapping[str, bytes], revised: datetime) -> bytes:
    """The EPUB of `files`: a zip file of `entries(files)`, each stored uncompressed, with the timestamp `revised` in UTC, the same permissions, and no extra fields or comments."""
    m = revised.astimezone(UTC)
    when = (m.year, m.month, m.day, m.hour, m.minute, m.second)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED, allowZip64=False) as archive:
        for name, data in entries(files):
            info = zipfile.ZipInfo(name, when)
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = CREATE_SYSTEM
            info.create_version = ZIP_VERSION
            info.extract_version = ZIP_VERSION
            info.external_attr = PERMISSIONS
            archive.writestr(info, data)
    return buffer.getvalue()


def has_endnotes(book: Book) -> bool:
    """True when `make books` wrote an endnotes file for `book`, which it does only when a story refers to a note."""
    return (book.directory / TEXT / f"{ENDNOTES}.xhtml").is_file()


def committed(book: Book) -> tuple[dict[str, str], dict[str, bytes]]:
    """The files of `book`'s text, by name, and the files of its images/ directory that the EPUB has, its cover and the pictures of its illustrations, by name, as `make books` wrote them to its directory. Raises EpubError for a file that is missing or is not UTF-8."""
    texts = {}
    for name in book.reading_order(has_endnotes(book)):
        path = book.directory / TEXT / f"{name}.xhtml"
        if not path.is_file():
            raise EpubError(f"{path}: no such file; build the book with `make books`")
        texts[path.name] = _decoded(path, "file")
    images = {}
    for name in [COVER_NAME] + [i.file for i in book.illustrations]:
        path = book.directory / IMAGES / name
        if not path.is_file():
            raise EpubError(f"{path}: no such file; build the book with `make books`")
        images[name] = path.read_bytes()
    return texts, images


def contents(
    book: Book,
    texts: Mapping[str, str],
    images: Mapping[str, bytes],
    books: Path,
    root: Path,
) -> str:
    """The digest a book's record holds: `digest()` of its EPUB's files made with the revision `PLACEHOLDER`."""
    return digest(epub_files(book, texts, images, books, root, PLACEHOLDER))


def build_epub(book: Book, books: Path, root: Path) -> bytes:
    """The bytes of `book`'s EPUB, made from its committed files, with the revision in its book.toml.

    Raises EpubError when a file the EPUB is made from is missing or cannot be used, and when the book's revision.toml is missing or does not hold the revision in book.toml and the digest of this EPUB, which `make books` writes there. So an EPUB that changed without a new revision is not published.
    """
    texts, images = committed(book)
    path = book.directory / RECORD
    record = read_record(path)
    if record is None:
        raise EpubError(f"{path}: no such file; run `make books`, which writes it")
    if record != Record(book.revised, contents(book, texts, images, books, root)):
        raise EpubError(
            f"{path} does not record the revision in {book.directory / MANIFEST} and "
            f"the EPUB made from the committed files; run `make books`"
        )
    return zipped(
        epub_files(book, texts, images, books, root, book.revised), book.revised
    )


def main(argv: list[str] | None = None) -> int:
    """Run `python -m qslex.books epub` with `argv`, the arguments after `epub`, and return the exit status: 0 when every book's EPUB is written, and 2 when one cannot be built."""
    parser = argparse.ArgumentParser(
        prog="python -m qslex.books epub",
        description=(
            "Write the EPUB of each book to DIR/<author>_<title>.epub, made from "
            "the committed files as the site command makes it"
        ),
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        metavar="DIR",
        help="the directory to write the EPUBs in; it is made if it does not exist",
    )
    parser.add_argument(
        "--books-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="the directory that holds the books and templates/ (default: books/ in the repository)",
    )
    args = parser.parse_args(argv)

    root = repo_root()
    books = args.books_dir if args.books_dir is not None else root / BOOKS
    written: dict[str, bytes] = {}
    try:
        names = discover(books)
        if not names:
            raise EpubError(f"{books}: no books")
        for name in names:
            book = load_book(books / name)
            if file_name(book) in written:
                raise EpubError(
                    f"{book.directory}: another book's EPUB is named {file_name(book)}"
                )
            written[file_name(book)] = build_epub(book, books, root)
    except (EpubError, ManifestError, PageError) as error:
        print(f"the EPUBs cannot be built: {error}")
        return NOT_BUILT
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in written.items():
        path = args.out / name
        path.write_bytes(data)
        print(f"wrote {path}: {len(data)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
