"""Reads and checks a book's manifest, book.toml. docs/books.md#the-manifest describes the schema."""

from __future__ import annotations

import re
import tomllib
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

MANIFEST = "book.toml"

# The directory of a book that its Senior text is in, which is qslex.books.build.SENIOR.directory, and the book's stylesheet. qslex.books.site and qslex.books.epub read both, and cannot import qslex.books.build, which imports the converter. tests/test_books.py checks that the two names of the text directory agree.
TEXT = "text"
LOCAL_STYLESHEET = "local.css"

# The directory of a book that holds the pictures of its illustrations, kept by hand, and the generated directory the build copies them to with the cover. qslex.books.site and qslex.books.epub read the copies.
ILLUSTRATIONS = "illustrations"
IMAGES = "images"

# The generated directory of a book that holds the decisions file of each file of its text (docs/books.md#the-decisions-files).
DECISIONS = "decisions"

# The picture formats an illustration can be in, by suffix, with their media types. EPUB 3 reading systems must support these.
PICTURES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}

KEYS = frozenset(
    {
        "title",
        "author",
        "upstream",
        "edition-url",
        "description",
        "released",
        "revised",
        "convert-languages",
        "language",
        "additions",
        "source",
    }
)
REQUIRED = (
    "title",
    "author",
    "upstream",
    "edition-url",
    "description",
    "released",
    "revised",
    "source",
)
SOURCE_KEYS = frozenset({"file", "extract", "illustration"})
ILLUSTRATION_KEYS = frozenset({"file", "alt", "after", "before"})
LANGUAGE_KEYS = frozenset({"file", "lang", "words"})

# The files of the matter that a book can add paragraphs to, by the placeholder their templates mark the place with (docs/books.md#additions-to-the-matter).
ADDITIONS = {
    "colophon": "__QS_COLOPHON_ADDITION__",
    "uncopyright": "__QS_UNCOPYRIGHT_ADDITION__",
}

# The imprint and colophon link to the Standard Ebooks edition. The build checks the URL against the upstream content.opf; this prefix is checked here so the site command, which cannot read the upstream repository, can rely on it.
EDITION_URL = "https://standardebooks.org/ebooks/"

# The address GitHub Pages serves the site at. A book's web edition is at books/<author>/<title>/ under it, and that URL is the identifier of its EPUB.
LIBRARY_URL = "https://library.quikscript.net/"

# The front and back matter the build writes from books/templates/matter/ for every book, by file name without .xhtml, in the order a reader meets them: the front matter before the sources, the back matter after them.
FRONT_MATTER = ("titlepage", "imprint")
BACK_MATTER = ("colophon", "uncopyright")
MATTER = FRONT_MATTER + BACK_MATTER

# The file of a book's endnotes, by name without .xhtml. The build writes it only for a book whose stories refer to a note, from the notes they refer to, and it comes before the back matter, where Standard Ebooks puts it (docs/books.md#endnotes).
ENDNOTES = "endnotes"


class ManifestError(ValueError):
    """A book.toml that cannot be read or does not follow the schema. The message begins with the file's path."""


def shown(path: Path) -> str:
    """`path` as reports show it: relative to the working directory when it is inside it."""
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def slug(text: str) -> str:
    """`text` as one segment of a URL, as Standard Ebooks writes an author or title in its URLs: lowercase ASCII letters and digits, with a hyphen for each run of other characters, accents removed and apostrophes dropped. "H. G. Wells" gives h-g-wells."""
    decomposed = unicodedata.normalize("NFKD", text)
    letters = "".join(c for c in decomposed if not unicodedata.combining(c))
    letters = re.sub(r"['’]", "", letters.lower())
    return re.sub(r"[^a-z0-9]+", "-", letters).strip("-")


@dataclass(frozen=True)
class Illustration:
    """One `[[source.illustration]]` table: a picture the build puts into its source's text (docs/books.md#illustrations).

    - `file`: the picture's file name in the book's illustrations/ directory, which the build copies to images/ under the same name.
    - `alt`: the picture's alt text, in English, kept in Latin letters.
    - `place`: text of the paragraph or heading the picture goes next to, which must be in exactly one paragraph or heading of the source.
    - `before`: True when the picture goes before that paragraph or heading, and False when it goes after it.
    """

    file: str
    alt: str
    place: str
    before: bool


@dataclass(frozen=True)
class Language:
    """One `[[language]]` table: words of an upstream file that Standard Ebooks does not mark with their language, and the language the build marks them with (docs/books.md#words-in-another-language).

    - `file`: the upstream file's path inside the repository: a source's file, or the endnotes file the sources refer to.
    - `lang`: the language tag, such as x-martian.
    - `words`: the words, each matched as a whole word with its case.
    """

    file: str
    lang: str
    words: tuple[str, ...]


@dataclass(frozen=True)
class Source:
    """One `[[source]]` table: a file of the upstream repository, and how it becomes one file of the book's text.

    - `file`: the file's path inside the upstream repository, with forward slashes, such as src/epub/text/the-call-of-cthulhu.xhtml.
    - `extract`: the `id` of the element that holds the story, for a book of one story from a collection file. The build keeps only that element's content in `<body>` and promotes its headings. None converts the whole file with its structure as it is.
    - `illustrations`: the pictures the build puts into the file's text, in manifest order.
    """

    file: str
    extract: str | None = None
    illustrations: tuple[Illustration, ...] = ()

    @property
    def output(self) -> str:
        """The name the converted file is written under in the book's text directory: the source file's own name."""
        return PurePosixPath(self.file).name

    @property
    def stem(self) -> str:
        """The output's name without .xhtml, which names the source's story tier of fix-ups and its page in the web edition."""
        return PurePosixPath(self.file).stem


@dataclass(frozen=True)
class Book:
    """A book's manifest, checked.

    - `directory`: the book's directory, named with Standard Ebooks' author_title slug.
    - `title` and `author`: in Latin letters, as the manifest gives them.
    - `upstream`: the name of the upstream repository's directory under books/upstream/.
    - `edition_url`: the URL of the Standard Ebooks edition the book is made from.
    - `description`: what the book is, as the colophon's first sentence gives it after the title and "is", such as "a collection of short stories and novellas".
    - `released`: the date the book's EPUB was first released, which is its `dc:date`.
    - `revised`: the date and time, in UTC, of the EPUB's current revision, which is its `dcterms:modified` and the timestamp of every file in it. It is no earlier than `released`.
    - `convert_languages`: the `xml:lang` tags, casefolded, whose text is converted to Quikscript instead of being kept in Latin letters.
    - `sources`: the files the book is built from, in manifest order. Their output names are distinct, and none is the name of a file of the front or back matter or of the endnotes.
    - `languages`: the words of upstream files that the build marks with a language, in manifest order.
    - `additions`: the markup each file of the matter named in `ADDITIONS` adds at its placeholder, by the file's name without .xhtml. A file the manifest adds nothing to is not in it.
    """

    directory: Path
    title: str
    author: str
    upstream: str
    edition_url: str
    description: str
    released: date
    revised: datetime
    convert_languages: frozenset[str]
    sources: tuple[Source, ...]
    languages: tuple[Language, ...] = ()
    additions: Mapping[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        """The book's directory name, which names the book on the command line and in reports."""
        return self.directory.name

    @property
    def path(self) -> str:
        """The book's directory under books/ on the site, author/title, each written as Standard Ebooks writes it in its URLs (`slug()`), such as h-g-wells/the-time-machine."""
        return f"{slug(self.author)}/{slug(self.title)}"

    @property
    def url(self) -> str:
        """The URL of the book's contents page in the web edition, which is also the identifier of its EPUB."""
        return f"{LIBRARY_URL}books/{self.path}/"

    @property
    def texts(self) -> tuple[str, ...]:
        """The name, without .xhtml, of every file of the book's text but the endnotes, in reading order: the front matter, the sources in manifest order, and the back matter."""
        return self.reading_order(endnotes=False)

    def reading_order(self, endnotes: bool) -> tuple[str, ...]:
        """The name, without .xhtml, of every file of the book's text, in reading order: the front matter, the sources in manifest order, the endnotes when `endnotes` is True, and the back matter. Whether a book has endnotes depends on its text, so the build decides it from the sources, and the site and EPUB commands from the committed text/ directory."""
        notes = (ENDNOTES,) if endnotes else ()
        return FRONT_MATTER + tuple(s.stem for s in self.sources) + notes + BACK_MATTER

    @property
    def illustrations(self) -> tuple[Illustration, ...]:
        """Every illustration of the book, in manifest order."""
        return tuple(i for source in self.sources for i in source.illustrations)


def _text(path: Path, where: str, key: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{path}: {where}{key} must be a non-empty string")
    if value != value.strip():
        raise ManifestError(
            f"{path}: {where}{key} {value!r} must not begin or end with whitespace"
        )
    return value


def _unknown(
    path: Path, where: str, table: dict[str, Any], known: frozenset[str]
) -> None:
    unknown = sorted(set(table) - known)
    if unknown:
        raise ManifestError(
            f"{path}: {where}unknown key {unknown[0]!r}; the keys are {sorted(known)}"
        )


def _source(path: Path, index: int, table: Any) -> Source:
    where = f"source {index}: "
    if not isinstance(table, dict):
        raise ManifestError(f"{path}: {where}must be a [[source]] table")
    _unknown(path, where, table, SOURCE_KEYS)
    if "file" not in table:
        raise ManifestError(f"{path}: {where}file is missing")
    file = _text(path, where, "file", table["file"])
    parts = PurePosixPath(file).parts
    if file.startswith("/") or "\\" in file or ".." in parts or "." in file.split("/"):
        raise ManifestError(
            f"{path}: {where}file {file!r} must be a path inside the upstream "
            f"repository, with forward slashes and no . or .. parts"
        )
    if not file.endswith(".xhtml"):
        raise ManifestError(f"{path}: {where}file {file!r} must be an .xhtml file")
    extract = table.get("extract")
    if extract is not None:
        extract = _text(path, where, "extract", extract)
        if re.search(r"\s", extract):
            raise ManifestError(
                f"{path}: {where}extract {extract!r} must be an element id, with no whitespace"
            )
    tables = table.get("illustration", [])
    if not isinstance(tables, list):
        raise ManifestError(
            f"{path}: {where}illustration must be [[source.illustration]] tables"
        )
    illustrations = tuple(
        _illustration(path, f"{where}illustration {i}: ", t)
        for i, t in enumerate(tables, start=1)
    )
    return Source(file, extract, illustrations)


def _illustration(path: Path, where: str, table: Any) -> Illustration:
    if not isinstance(table, dict):
        raise ManifestError(f"{path}: {where}must be a [[source.illustration]] table")
    _unknown(path, where, table, ILLUSTRATION_KEYS)
    for key in ("file", "alt"):
        if key not in table:
            raise ManifestError(f"{path}: {where}{key} is missing")
    file = _text(path, where, "file", table["file"])
    suffix = PurePosixPath(file).suffix.lower()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", file) or suffix not in PICTURES:
        raise ManifestError(
            f"{path}: {where}file {file!r} must be the name of a file in "
            f"{ILLUSTRATIONS}/, of letters, digits, dots, hyphens and underscores, "
            f"ending in {', '.join(PICTURES)}"
        )
    alt = _text(path, where, "alt", table["alt"])
    places = [key for key in ("after", "before") if key in table]
    if len(places) != 1:
        raise ManifestError(
            f"{path}: {where}give the picture's place as after or as before, "
            f"and not both"
        )
    place = _text(path, where, places[0], table[places[0]])
    return Illustration(file, alt, place, places[0] == "before")


def _language(path: Path, index: int, table: Any) -> Language:
    where = f"language {index}: "
    if not isinstance(table, dict):
        raise ManifestError(f"{path}: {where}must be a [[language]] table")
    _unknown(path, where, table, LANGUAGE_KEYS)
    for key in sorted(LANGUAGE_KEYS):
        if key not in table:
            raise ManifestError(f"{path}: {where}{key} is missing")
    file = _text(path, where, "file", table["file"])
    lang = _text(path, where, "lang", table["lang"])
    if re.search(r"[\s\"<>&]", lang):
        raise ManifestError(f"{path}: {where}lang {lang!r} must be a language tag")
    words = table["words"]
    if not isinstance(words, list) or not words:
        raise ManifestError(f"{path}: {where}words must be a list of one or more words")
    checked = tuple(_text(path, where, "words entry", word) for word in words)
    for word in checked:
        if re.search(r"[\s<>&]", word):
            raise ManifestError(
                f"{path}: {where}words entry {word!r} must be one word, without "
                f"whitespace or markup"
            )
    if len(set(checked)) != len(checked):
        raise ManifestError(f"{path}: {where}words lists a word twice")
    return Language(file, lang, checked)


def _additions(path: Path, value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ManifestError(f"{path}: additions must be a table")
    _unknown(path, "additions: ", value, frozenset(ADDITIONS))
    return {
        name: _text(path, "additions: ", name, value[name])
        for name in ADDITIONS
        if name in value
    }


def _languages(path: Path, value: Any) -> frozenset[str]:
    if not isinstance(value, list):
        raise ManifestError(
            f"{path}: convert-languages must be a list of language tags"
        )
    seen: set[str] = set()
    for tag in value:
        tag = _text(path, "", "convert-languages entry", tag)
        if re.search(r"\s", tag):
            raise ManifestError(
                f"{path}: convert-languages entry {tag!r} must not contain whitespace"
            )
        folded = tag.casefold()
        # The converter converts every English element already, so listing one is a mistake in the data.
        if re.split(r"[-_]", folded, maxsplit=1)[0] == "en":
            raise ManifestError(
                f"{path}: convert-languages entry {tag!r} is English, "
                f"which is always converted"
            )
        if folded in seen:
            raise ManifestError(f"{path}: convert-languages lists {tag!r} twice")
        seen.add(folded)
    return frozenset(seen)


def _released(path: Path, value: Any) -> date:
    # A TOML date-time is read as a datetime, which is a subclass of date.
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ManifestError(
            f"{path}: released must be a TOML date with no time, such as 2026-12-14"
        )
    return value


def _revised(path: Path, value: Any) -> datetime:
    # The EPUB's dcterms:modified is written to the second in UTC, so a fraction of a second or another offset could not be written as given.
    if (
        not isinstance(value, datetime)
        or value.utcoffset() != timedelta(0)
        or value.microsecond
    ):
        raise ManifestError(
            f"{path}: revised must be a TOML date-time in UTC to the second, "
            f"such as 2026-12-14T18:30:00Z"
        )
    return value


def discover(books: Path) -> list[str]:
    """The names of the directories in `books` that have a book.toml, sorted."""
    if not books.is_dir():
        return []
    return sorted(p.name for p in books.iterdir() if (p / MANIFEST).is_file())


def load_book(directory: Path) -> Book:
    """Read and check `directory`/book.toml.

    Raises ManifestError, with the file's path at the start of the message, when the file is missing or is not valid TOML; when a key is unknown or missing; when title, author, upstream, edition-url, description or a source's file is not a non-empty string; when title or author has no ASCII letter or digit for its URL segment; when released is not a date without a time, when revised is not a date-time in UTC to the second, or when revised is earlier than released; when upstream is not a single directory name; when edition-url is not a Standard Ebooks ebook URL; when a source's file is not a relative .xhtml path inside the upstream repository; when extract is empty or contains whitespace; when a convert-languages entry is English, contains whitespace or is repeated; when two sources have the same file name, so they would be written to the same output file; when a source has the name of a file of the front or back matter, which the build writes from a template, or of the endnotes; when an illustration's file is not a picture's file name, its alt text is empty, or it gives both or neither of after and before; when two illustrations are the same picture; when a [[language]] table is missing a key, or its words are not distinct single words; and when additions names a file that takes no additions, or adds an empty string.
    """
    path = directory / MANIFEST
    if not path.is_file():
        raise ManifestError(f"{path}: no such file")
    try:
        with path.open("rb") as handle:
            table = tomllib.load(handle)
    except tomllib.TOMLDecodeError as error:
        raise ManifestError(f"{path}: not valid TOML: {error}") from error
    except UnicodeDecodeError as error:
        raise ManifestError(f"{path}: not UTF-8: {error.reason}") from error
    _unknown(path, "", table, KEYS)
    for key in REQUIRED:
        if key not in table:
            raise ManifestError(f"{path}: {key} is missing")
    title = _text(path, "", "title", table["title"])
    author = _text(path, "", "author", table["author"])
    # The URL of the book's pages and the name of its EPUB are made from these.
    if not slug(title) or not slug(author):
        raise ManifestError(
            f"{path}: title and author must each have an ASCII letter or digit, "
            f"from which the book's URL is made"
        )
    upstream = _text(path, "", "upstream", table["upstream"])
    if "/" in upstream or "\\" in upstream or upstream in {".", ".."}:
        raise ManifestError(
            f"{path}: upstream {upstream!r} must be the name of a directory "
            f"under books/upstream/"
        )
    edition_url = _text(path, "", "edition-url", table["edition-url"])
    if not edition_url.startswith(EDITION_URL) or re.search(r"[\s\"<>]", edition_url):
        raise ManifestError(
            f"{path}: edition-url {edition_url!r} must be the URL of a Standard "
            f"Ebooks edition, beginning with {EDITION_URL}"
        )
    description = _text(path, "", "description", table["description"])
    released = _released(path, table["released"])
    revised = _revised(path, table["revised"])
    if revised.date() < released:
        raise ManifestError(
            f"{path}: revised {revised.date()} is earlier than released {released}"
        )
    languages = _languages(path, table.get("convert-languages", []))
    tables = table["source"]
    if not isinstance(tables, list) or not tables:
        raise ManifestError(f"{path}: source must be one or more [[source]] tables")
    sources = tuple(_source(path, i, t) for i, t in enumerate(tables, start=1))
    outputs: dict[str, Source] = {}
    for source in sources:
        if source.output in outputs:
            raise ManifestError(
                f"{path}: {outputs[source.output].file!r} and {source.file!r} "
                f"would both be written to text/{source.output}"
            )
        if source.stem in MATTER:
            raise ManifestError(
                f"{path}: {source.file!r} would be written to text/{source.output}, "
                f"which the build writes from books/templates/matter/{source.output}"
            )
        if source.stem == ENDNOTES:
            raise ManifestError(
                f"{path}: {source.file!r} would be written to text/{source.output}, "
                f"which the build writes from the notes the stories refer to"
            )
        outputs[source.output] = source
    pictures: set[str] = set()
    for illustration in (i for s in sources for i in s.illustrations):
        if illustration.file in pictures:
            raise ManifestError(
                f"{path}: two illustrations are the picture {illustration.file!r}"
            )
        pictures.add(illustration.file)
    marks = table.get("language", [])
    if not isinstance(marks, list):
        raise ManifestError(f"{path}: language must be [[language]] tables")
    marked = tuple(_language(path, i, t) for i, t in enumerate(marks, start=1))
    additions = _additions(path, table.get("additions", {}))
    return Book(
        directory,
        title,
        author,
        upstream,
        edition_url,
        description,
        released,
        revised,
        languages,
        sources,
        marked,
        additions,
    )
