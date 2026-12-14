"""The front and back matter of a book, and what the build reads from the upstream repository besides the sources: the edition's URL in content.opf, the credits in its colophon, and its cover (docs/books.md#the-front-and-back-matter).

Each file of the matter is filled in from a template in books/templates/matter/ and then converted as a source is. The credits are read from Standard Ebooks' colophon, so the producers' names and the sources are never typed into this repository.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from dataclasses import dataclass

from qslex.books.manifest import ADDITIONS, Book
from qslex.books.markup import (
    LineMap,
    TransformError,
    attribute_value,
    end_tag,
    find,
    line_at,
    markup,
    with_attribute,
)

TEMPLATES = "templates"
MATTER = "matter"
CONTENT_OPF = "src/epub/content.opf"
COLOPHON = "src/epub/text/colophon.xhtml"
COVER = "src/epub/images/cover.svg"

# The name of the cover's copy in the book's images/ directory (qslex.books.manifest.IMAGES). qslex.books.site reads it from there.
COVER_NAME = "cover.svg"

# The attribute that keeps an element in Latin letters (qslex.books.build.keep_latin), and the language of the text the templates are written in, which the names copied from the colophon are given as well.
TRANSLATE = "translate"
LATIN_LANGUAGE = "en-US"

PLACEHOLDER = re.compile(r"__QS_[A-Z_]+__")

# A comment on lines of its own in a template is a note for the template's editor, and is not copied into the books.
COMMENT_LINES = re.compile(
    r"^[ \t]*<!--.*?-->[ \t]*(?:\r\n|\r|\n)", re.MULTILINE | re.DOTALL
)

# A placeholder on a line of its own, which is removed with its line when the book gives it no text, so a book that adds nothing to a file of the matter has the file as the template has it.
PLACEHOLDER_LINE = re.compile(
    r"^[ \t]*(__QS_[A-Z_]+__)[ \t]*(?:\r\n|\r|\n)", re.MULTILINE
)

# A personal name in Standard Ebooks' colophon can hold an <abbr> for its initials, as in <b epub:type="z3998:personal-name"><abbr epub:type="z3998:given-name">L. N.</abbr> Yaddanapudi</b>.
PERSONAL_NAME = (
    r'<b epub:type="z3998:personal-name">(?:[^<]|<abbr[^>]*>[^<]*</abbr>)+</b>'
)

# A person Standard Ebooks credits in a colophon: a link to their page, or their name marked as a personal name.
NAME = rf'<a href="[^"]*">[^<]+</a>|{PERSONAL_NAME}'

PRODUCED = re.compile(
    r'This ebook was produced for <a href="https://standardebooks\.org/?">Standard '
    r"Ebooks</a> by (?P<producers>.+?), and is based on (?P<sources>.+)\."
)
COVER_CREDIT = re.compile(
    r"The cover page is adapted from "
    r'(?P<painting><i epub:type="se:name\.visual-art\.painting">[^<]+</i>), '
    r"a painting completed in (?P<year><time>[0-9]+</time>) by "
    rf"(?P<artist>{NAME})\. "
    r"The cover and title pages feature the .+? typefaces? created in .+? by .+\."
)

# The patterns as messages show them.
PRODUCED_FORM = (
    "This ebook was produced for Standard Ebooks by NAMES, and is based on SOURCES."
)
COVER_FORM = (
    "The cover page is adapted from TITLE, a painting completed in YEAR by ARTIST. "
    "The cover and title pages feature the … typefaces created in … by …."
)


class MatterError(ValueError):
    """A template, colophon, content.opf or cover the build cannot use. The message says what was expected."""


@dataclass(frozen=True)
class Credits:
    """What a book's colophon takes from Standard Ebooks' colophon, as markup on one line.

    - `producers`: the name of each producer, as a link or a `<b>` personal name, in order, marked to be kept in Latin letters.
    - `sources`: what the edition is based on, the words after "and is based on", with their links.
    - `painting`: the `<i>` element with the title of the painting the cover is adapted from.
    - `year`: the `<time>` element with the year the painting was completed.
    - `artist`: the painter's name, as a link or a `<b>` personal name, marked to be kept in Latin letters.
    """

    producers: tuple[str, ...]
    sources: str
    painting: str
    year: str
    artist: str

    def producers_list(self) -> str:
        """The producers joined as an English list: "A", "A and B", or "A, B, and C"."""
        names = self.producers
        if len(names) <= 2:
            return " and ".join(names)
        return ", ".join(names[:-1]) + ", and " + names[-1]


def _flattened(text: str) -> str:
    """`text` with its `<br/>` tags removed and each run of whitespace made one space, as a paragraph of a colophon is matched."""
    text = re.sub(r"\s*<br\s*/>\s*", " ", text)
    return " ".join(text.split())


def _kept(element: str, language: str) -> str:
    """The element `element`, whose start tag begins it, with the attributes that keep it in Latin letters."""
    end = element.index(">") + 1
    start = with_attribute(element[:end], TRANSLATE, "no")
    start = with_attribute(start, "xml:lang", language)
    return start + element[end:]


def _paragraphs(text: str) -> list[str]:
    """The content of each `<p>` in `text`, flattened."""
    found = []
    for tag in markup(text):
        if tag.name == "p" and tag.opening:
            found.append(_flattened(text[tag.end : end_tag(text, tag).start]))
    return found


def colophon_credits(text: str, where: str) -> Credits:
    """The credits in Standard Ebooks' colophon `text`, from the file `where`.

    Standard Ebooks writes them in a fixed form: a paragraph that begins "This ebook was produced for Standard Ebooks by", with the producers' names and the sources, and a paragraph that begins with the cover's credit and ends with a sentence about the cover's typefaces. Raises MatterError, naming `where` and the form, when either paragraph is missing or does not have that form, or when the producers are not a list of names in Standard Ebooks' markup.
    """
    root = find(text, lambda t: t.name == "html")
    language = root.attributes.get("xml:lang", "") if root is not None else ""
    if not language:
        raise MatterError(f"{where}: the <html> element has no xml:lang attribute")
    try:
        paragraphs = _paragraphs(text)
    except TransformError as error:
        raise MatterError(f"{where}: {error}") from error

    def paragraph(begins: str, form: str) -> str:
        found = [p for p in paragraphs if p.startswith(begins)]
        if len(found) != 1:
            raise MatterError(
                f"{where}: expected one paragraph in the form “{form}”, and found "
                f"{len(found)} that begin “{begins}”"
            )
        return found[0]

    produced = paragraph("This ebook was produced for", PRODUCED_FORM)
    match = PRODUCED.fullmatch(produced)
    if match is None:
        raise MatterError(
            f"{where}: the paragraph “{produced}” is not in the form “{PRODUCED_FORM}”"
        )
    producers = _names(match.group("producers"), where)
    sources = re.sub(
        PERSONAL_NAME, lambda m: _kept(m.group(), language), match.group("sources")
    )

    credit = paragraph("The cover page is adapted from", COVER_FORM)
    cover = COVER_CREDIT.fullmatch(credit)
    if cover is None:
        raise MatterError(
            f"{where}: the paragraph “{credit}” is not in the form “{COVER_FORM}”"
        )
    return Credits(
        tuple(_kept(name, language) for name in producers),
        sources,
        cover.group("painting"),
        cover.group("year"),
        _kept(cover.group("artist"), language),
    )


def _names(text: str, where: str) -> list[str]:
    """The names in the list of names `text`: "A", "A and B", or "A, B, and C", each name in the markup of `NAME`."""
    names = [m.group() for m in re.finditer(NAME, text)]
    if len(names) <= 2:
        expected = " and ".join(names)
    else:
        expected = ", ".join(names[:-1]) + ", and " + names[-1]
    if not names or text != expected:
        raise MatterError(
            f"{where}: the producers “{text}” are not a list of names, each a link "
            f'or a <b epub:type="z3998:personal-name">, in the form “A”, “A and B” '
            f"or “A, B, and C”"
        )
    return names


def edition_identifier(text: str, where: str) -> str:
    """The `<dc:identifier>` that the `unique-identifier` of the `<package>` in the content.opf `text` names. Raises MatterError, naming `where`, when there is none."""
    package = find(text, lambda t: t.name == "package")
    uid = package.attributes.get("unique-identifier") if package is not None else None
    tag = find(
        text,
        lambda t: t.name == "dc:identifier" and t.attributes.get("id") == uid,
    )
    if uid is None or tag is None or not tag.opening:
        raise MatterError(
            f"{where}: no <dc:identifier> named by the <package>'s unique-identifier"
        )
    try:
        return html.unescape(text[tag.end : end_tag(text, tag).start]).strip()
    except TransformError as error:
        raise MatterError(f"{where}: {error}") from error


def check_cover(data: bytes, where: str) -> None:
    """Raise MatterError, naming `where`, unless the SVG `data` is self-contained: every `href` or `xlink:href` in it is a `data:` URL or a place in the file, so the copy needs no other file."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise MatterError(f"{where}: not UTF-8: {error.reason}") from error
    for tag in markup(text):
        for name in ("href", "xlink:href"):
            link = tag.attributes.get(name)
            if link is not None and not link.startswith(("data:", "#")):
                raise MatterError(
                    f"{where}: <{tag.name}> refers to {link}, which a copy of the "
                    f"cover would not have"
                )


def balanced(fragment: str, where: str) -> None:
    """Raise MatterError, naming `where`, unless the markup `fragment` is well formed on its own: every start tag has its end tag, and every < and & in its text begins a tag or a character reference. An addition to a file of the matter is put into the template as it is, so this keeps it from changing the elements around it."""
    names: list[str] = []
    text: list[str] = []
    position = 0
    for tag in markup(fragment):
        text.append(fragment[position : tag.start])
        position = tag.end
        if not tag.name or tag.empty:
            continue
        if not tag.closing:
            names.append(tag.name)
        elif not names or names.pop() != tag.name:
            raise MatterError(f"{where}: </{tag.name}> closes no element it opened")
    text.append(fragment[position:])
    if names:
        raise MatterError(f"{where}: <{names[-1]}> has no end tag")
    loose = re.search(
        r"<|&(?!#[0-9]+;|#[xX][0-9A-Fa-f]+;|[A-Za-z][A-Za-z0-9]*;)", "".join(text)
    )
    if loose is not None:
        raise MatterError(
            f"{where}: a “{loose.group()}” that begins no tag or character reference"
        )


def values(book: Book, credits: Credits) -> dict[str, str]:
    """The text each placeholder of the templates stands for, for `book`. The manifest's strings are escaped; the credits and the manifest's additions are markup. A file of the matter that the manifest adds nothing to has the empty string at its placeholder."""
    additions = {
        placeholder: book.additions.get(name, "")
        for name, placeholder in ADDITIONS.items()
    }
    return {
        **additions,
        "__QS_TITLE__": attribute_value(book.title),
        "__QS_AUTHOR__": attribute_value(book.author),
        "__QS_DESCRIPTION__": attribute_value(book.description),
        "__QS_EDITION_URL__": attribute_value(book.edition_url),
        "__QS_WEB_PATH__": attribute_value(book.path),
        "__QS_PRODUCERS__": credits.producers_list(),
        "__QS_SOURCES__": credits.sources,
        "__QS_PAINTING__": credits.painting,
        "__QS_YEAR__": credits.year,
        "__QS_ARTIST__": credits.artist,
    }


@dataclass(frozen=True)
class Filled:
    """A template with its placeholders filled in: the text, and the map from its lines to the template's."""

    text: str
    lines: LineMap


def fill(template: str, chunks: Mapping[str, str], where: str) -> Filled:
    """`template` with each placeholder replaced by its text in `chunks`, each comment that stands on lines of its own removed, and each placeholder that stands on a line of its own removed with its line when its text is empty.

    A value is put on one line, with each run of whitespace made one space, so each line of the result maps to one line of the template. Raises MatterError, naming `where`, for a placeholder that `chunks` does not have.
    """
    unknown = sorted(set(PLACEHOLDER.findall(template)) - set(chunks))
    if unknown:
        raise MatterError(
            f"{where}: unknown placeholders {unknown}; the placeholders are "
            f"{sorted(chunks)}"
        )
    removed = [m.span() for m in COMMENT_LINES.finditer(template)] + [
        m.span()
        for m in PLACEHOLDER_LINE.finditer(template)
        if not chunks[m.group(1)].strip()
    ]
    out: list[str] = []
    segments = [(1, 1)]
    position = 0
    for start, end in sorted(removed):
        if start < position:
            continue
        out.append(template[position:start])
        position = end
        written = "".join(out)
        segments.append((line_at(written, len(written)), line_at(template, position)))
    out.append(template[position:])
    text = PLACEHOLDER.sub(lambda m: " ".join(chunks[m.group()].split()), "".join(out))
    return Filled(text, LineMap(tuple(segments)))
