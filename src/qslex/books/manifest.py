"""Reads and checks a book's manifest, book.toml. docs/books.md#the-manifest describes the schema."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

MANIFEST = "book.toml"

KEYS = frozenset(
    {
        "title",
        "author",
        "upstream",
        "edition-url",
        "description",
        "convert-languages",
        "source",
    }
)
REQUIRED = ("title", "author", "upstream", "edition-url", "description", "source")
SOURCE_KEYS = frozenset({"file", "extract"})

# The imprint and colophon link to the Standard Ebooks edition. The build checks the URL against the upstream content.opf; this prefix is checked here so the site command, which cannot read the upstream repository, can rely on it.
EDITION_URL = "https://standardebooks.org/ebooks/"

# The front and back matter the build writes from books/templates/matter/ for every book, by file name without .xhtml, in the order a reader meets them: the front matter before the sources, the back matter after them.
FRONT_MATTER = ("titlepage", "imprint")
BACK_MATTER = ("colophon", "uncopyright")
MATTER = FRONT_MATTER + BACK_MATTER


class ManifestError(ValueError):
    """A book.toml that cannot be read or does not follow the schema. The message begins with the file's path."""


@dataclass(frozen=True)
class Source:
    """One `[[source]]` table: a file of the upstream repository, and how it becomes one file of the book's text.

    - `file`: the file's path inside the upstream repository, with forward slashes, such as src/epub/text/the-call-of-cthulhu.xhtml.
    - `extract`: the `id` of the element that holds the story, for a book of one story from a collection file. The build keeps only that element's content in `<body>` and promotes its headings. None converts the whole file with its structure as it is.
    """

    file: str
    extract: str | None = None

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
    - `convert_languages`: the `xml:lang` tags, casefolded, whose text is converted to Quikscript instead of being kept in Latin letters.
    - `sources`: the files the book is built from, in manifest order. Their output names are distinct, and none is the name of a file of the front or back matter.
    """

    directory: Path
    title: str
    author: str
    upstream: str
    edition_url: str
    description: str
    convert_languages: frozenset[str]
    sources: tuple[Source, ...]

    @property
    def name(self) -> str:
        """The book's directory name, which names the book on the command line and in reports."""
        return self.directory.name

    @property
    def texts(self) -> tuple[str, ...]:
        """The name, without .xhtml, of every file of the book's text, in reading order: the front matter, the sources in manifest order, and the back matter."""
        return FRONT_MATTER + tuple(s.stem for s in self.sources) + BACK_MATTER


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
    return Source(file, extract)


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


def discover(books: Path) -> list[str]:
    """The names of the directories in `books` that have a book.toml, sorted."""
    if not books.is_dir():
        return []
    return sorted(p.name for p in books.iterdir() if (p / MANIFEST).is_file())


def load_book(directory: Path) -> Book:
    """Read and check `directory`/book.toml.

    Raises ManifestError, with the file's path at the start of the message, when the file is missing or is not valid TOML; when a key is unknown or missing; when title, author, upstream, edition-url, description or a source's file is not a non-empty string; when upstream is not a single directory name; when edition-url is not a Standard Ebooks ebook URL; when a source's file is not a relative .xhtml path inside the upstream repository; when extract is empty or contains whitespace; when a convert-languages entry is English, contains whitespace or is repeated; when two sources have the same file name, so they would be written to the same output file; and when a source has the name of a file of the front or back matter, which the build writes from a template.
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
        outputs[source.output] = source
    return Book(
        directory,
        title,
        author,
        upstream,
        edition_url,
        description,
        languages,
        sources,
    )
