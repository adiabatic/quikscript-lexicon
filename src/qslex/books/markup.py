"""Edits on Standard Ebooks XHTML that are made on the text of its tags.

The converter copies everything but words byte for byte, so the structural edits are made the same way: tags are found with a regular expression, and only the characters an edit changes are replaced. Parsing the file and serializing it again would reformat it. This needs no parser beyond the standard library's `re`, and it expects well-formed XHTML, as Standard Ebooks writes it.
"""

from __future__ import annotations

import bisect
import html
import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass

# The tag Quikscript text is written under (docs/conformance.md#the-language-tag).
BOOK_LANGUAGE = "en-Qaas"

MARKUP = re.compile(
    r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<![^>]*>"
    r"|<(?P<closing>/)?(?P<name>[A-Za-z_][^\s/>]*)"
    r"(?P<attributes>(?:\s+[^\s=/>]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*(?P<empty>/)?>",
    re.DOTALL,
)
ATTRIBUTE = re.compile(r"""([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
HEADING = re.compile(r"h([1-6])")
REFERENCE = re.compile(r"&(?:#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")

# A gloss span, as qslex.books.build.render writes it: the word in Latin letters, then the word as written in the text.
GLOSS = re.compile(r'<span title="([^"]*)">([^<]*)</span>')

# The attribute that marks an element of the front or back matter as true of one edition only, and the editions it can name (docs/books.md#sentences-for-one-edition).
EDITION = "data-edition"
WEB = "web"
EPUB = "epub"
EDITIONS = (WEB, EPUB)

KeepLatin = Callable[[str, Mapping[str, str]], bool | None]


class TransformError(ValueError):
    """An upstream file whose markup the build cannot edit: a missing element, attribute or end tag."""


@dataclass(frozen=True)
class Tag:
    """One item of markup in a text: a tag, or a comment, CDATA section, processing instruction or doctype.

    - `start` and `end`: its span in the text.
    - `name`: the element's name as written, or "" for an item that is not a tag.
    - `closing`: True for an end tag.
    - `empty`: True for a self-closing tag such as `<br/>`.
    - `attributes`: a start tag's attributes, with character references in the values decoded.
    """

    start: int
    end: int
    name: str
    closing: bool
    empty: bool
    attributes: Mapping[str, str]

    @property
    def opening(self) -> bool:
        """True for a start tag that is not self-closing."""
        return bool(self.name) and not self.closing and not self.empty


def markup(text: str, start: int = 0, end: int | None = None) -> Iterator[Tag]:
    """Every item of markup in `text[start:end]`, in order."""
    for match in MARKUP.finditer(text, start, len(text) if end is None else end):
        name = match.group("name") or ""
        attributes = {
            m.group(1): html.unescape(
                m.group(2) if m.group(2) is not None else m.group(3)
            )
            for m in ATTRIBUTE.finditer(match.group("attributes") or "")
        }
        yield Tag(
            match.start(),
            match.end(),
            name,
            bool(match.group("closing")),
            bool(match.group("empty")),
            attributes,
        )


def find(
    text: str, test: Callable[[Tag], bool], start: int = 0, end: int | None = None
) -> Tag | None:
    """The first start tag in `text[start:end]` for which `test` is true, or None."""
    for tag in markup(text, start, end):
        if tag.name and not tag.closing and test(tag):
            return tag
    return None


def end_tag(text: str, tag: Tag) -> Tag:
    """The end tag that closes the start tag `tag`. Raises TransformError when there is none or it closes another element."""
    depth = 0
    for item in markup(text, tag.end):
        if item.closing:
            if depth == 0:
                if item.name != tag.name:
                    break
                return item
            depth -= 1
        elif item.opening:
            depth += 1
    raise TransformError(f"<{tag.name}> at offset {tag.start} has no end tag")


def attribute_value(value: str) -> str:
    """`value` escaped for a double-quoted XML attribute."""
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def with_attribute(tag: str, name: str, value: str) -> str:
    """The start tag `tag`, as written, with the attribute `name` set to `value`. An attribute that is already there keeps its place and its quote character. A new one is added after the last attribute."""
    escaped = attribute_value(value)
    found = re.search(rf"""(\s{re.escape(name)}\s*=\s*)(["'])(.*?)\2""", tag, re.DOTALL)
    if found is not None:
        quote = found.group(2)
        written = escaped if quote == '"' else escaped.replace("'", "&apos;")
        return tag[: found.start(3)] + written + tag[found.end(3) :]
    close = re.search(r"\s*/?>$", tag)
    assert close is not None, tag
    return f'{tag[: close.start()]} {name}="{escaped}"{tag[close.start() :]}'


def line_at(text: str, offset: int) -> int:
    """The line of `text` that `offset` is on, counted from 1, with lines divided as `str.splitlines()` divides them, as the converter counts them."""
    return len((text[:offset] + "x").splitlines())


@dataclass(frozen=True)
class LineMap:
    """Maps a line of an edited document back to the line of the upstream file it came from.

    `segments` holds, for each part of the document copied from the upstream file, the document line it starts on and the upstream line that line came from, in order. The edits inside a part change no line breaks, so the lines of a part map one to one.
    """

    segments: tuple[tuple[int, int], ...]

    def __call__(self, line: int) -> int:
        """The upstream line of document line `line`. A line where two parts meet is mapped by the later part, which holds any text on it."""
        starts = [start for start, _ in self.segments]
        index = max(bisect.bisect_right(starts, line) - 1, 0)
        start, source = self.segments[index]
        return source + line - start


IDENTITY = LineMap(((1, 1),))


def line_map(lines: Sequence[int]) -> LineMap:
    """The LineMap that maps line n of a document, counted from 1, to `lines[n - 1]`, and each line after the last as the last line's part maps it. Runs of consecutive lines become one part each."""
    segments: list[tuple[int, int]] = []
    for line, source in enumerate(lines, start=1):
        if segments and source == segments[-1][1] + line - segments[-1][0]:
            continue
        segments.append((line, source))
    return LineMap(tuple(segments) or ((1, 1),))


@dataclass(frozen=True)
class Document:
    """An upstream file after the structural edits, before conversion: its text, and the map from its lines to the upstream file's."""

    text: str
    lines: LineMap


def _edited(text: str, edits: Sequence[tuple[int, int, str]]) -> str:
    out: list[str] = []
    position = 0
    for start, end, replacement in sorted(edits):
        out.append(text[position:start])
        out.append(replacement)
        position = end
    out.append(text[position:])
    return "".join(out)


def _promoted(text: str) -> str:
    """`text` with every heading raised by the same number of levels, so that its highest heading is h1."""
    headings = [
        tag
        for tag in markup(text)
        if tag.name and HEADING.fullmatch(tag.name) and not tag.empty
    ]
    levels = [int(tag.name[1]) for tag in headings if not tag.closing]
    shift = min(levels) - 1 if levels else 0
    if shift == 0:
        return text
    edits = []
    for tag in headings:
        level = int(tag.name[1])
        if level - shift < 1:
            raise TransformError(
                f"<{tag.name}> at offset {tag.start} cannot be promoted"
            )
        name_at = tag.start + (2 if tag.closing else 1)
        edits.append((name_at, name_at + 2, f"h{level - shift}"))
    return _edited(text, edits)


def _indent(text: str, offset: int) -> str | None:
    """The whitespace between the start of the line `offset` is on and `offset`, or None when something else is there."""
    line_start = max(text.rfind("\n", 0, offset), text.rfind("\r", 0, offset)) + 1
    indent = text[line_start:offset]
    return indent if not indent.strip() else None


def _dedented(text: str, extra: str) -> str:
    """`text` with `extra` removed from the start of every line but the first, on each line that begins with it."""
    if not extra:
        return text
    return re.sub(rf"(\r\n|\r|\n){re.escape(extra)}", r"\1", text)


def transform(source: str, extract: str | None) -> Document:
    """The edits that make an upstream file one file of a book, before its words are converted (docs/books.md#the-transformation).

    - The root element's `xml:lang` becomes `BOOK_LANGUAGE`, and so does its `lang` if it has one.
    - The `<title>` in `<head>` is given the root's original `xml:lang`, because its text stays in Latin letters.
    - With `extract`, the element with that `id` in `<body>` is taken out of its collection. Its content replaces the content of `<body>`, without the element's own tags, as a Standard Ebooks book of one work has its sections directly in `<body>`. Its lines lose the indentation the element added, and its headings are promoted so that the highest is h1.

    Nothing else changes, and no edit adds or removes a line break inside the parts it keeps, so `Document.lines` maps each line back to the upstream file. Raises TransformError when the root has no `xml:lang`, when there is no `<head>`, `<title>` or `<body>`, or when `extract` names no element in `<body>`.
    """
    root = find(source, lambda t: t.name == "html")
    if root is None:
        raise TransformError("no <html> start tag")
    language = root.attributes.get("xml:lang")
    if not language:
        raise TransformError("the <html> element has no xml:lang attribute")
    root_tag = with_attribute(source[root.start : root.end], "xml:lang", BOOK_LANGUAGE)
    if "lang" in root.attributes:
        root_tag = with_attribute(root_tag, "lang", BOOK_LANGUAGE)
    edits = [(root.start, root.end, root_tag)]

    head = find(source, lambda t: t.name == "head", root.end)
    if head is None:
        raise TransformError("no <head> element")
    head_end = end_tag(source, head)
    title = find(source, lambda t: t.name == "title", head.end, head_end.start)
    if title is None:
        raise TransformError("no <title> in <head>")
    edits.append(
        (
            title.start,
            title.end,
            with_attribute(source[title.start : title.end], "xml:lang", language),
        )
    )

    body = find(source, lambda t: t.name == "body", head_end.end)
    if body is None or not body.opening:
        raise TransformError("no <body> element")
    body_end = end_tag(source, body)
    if extract is None:
        return Document(_edited(source, edits), IDENTITY)

    element = find(
        source, lambda t: t.attributes.get("id") == extract, body.end, body_end.start
    )
    if element is None or not element.opening:
        raise TransformError(f"no element with id “{extract}” in <body>")
    element_end = end_tag(source, element)
    inner = _promoted(source[element.end : element_end.start])
    element_indent = _indent(source, element.start)
    body_indent = _indent(source, body.start)
    if (
        element_indent is not None
        and body_indent is not None
        and element_indent.startswith(body_indent)
    ):
        inner = _dedented(inner, element_indent[len(body_indent) :])
    prefix = _edited(source[: body.end], edits)
    text = prefix + inner + source[body_end.start :]
    lines = LineMap(
        (
            (1, 1),
            (line_at(text, len(prefix)), line_at(source, element.end)),
            (line_at(text, len(prefix) + len(inner)), line_at(source, body_end.start)),
        )
    )
    return Document(text, lines)


def plain(markup_text: str) -> str:
    """The Latin text of a piece of a book's text: each gloss span replaced by its title, other tags removed, character references decoded and whitespace collapsed. A heading's namer dots are inside its gloss spans, so they go with them."""
    text = GLOSS.sub(lambda m: m.group(1), markup_text)
    text = re.sub(r"<[^>]*>", " ", text)
    return " ".join(html.unescape(text).replace("⁠", "").split())


def for_edition(text: str, edition: str) -> str:
    """`text` as the edition `edition` has it. An element whose `data-edition` names another edition is removed with its content, and an element whose `data-edition` names `edition` is replaced by its content.

    The front and back matter mark a sentence that is true of only one edition this way, so each edition is made from the same file (docs/books.md#sentences-for-one-edition). Raises TransformError for a `data-edition` that names no edition, and for one on a self-closing tag, which has no content to keep.
    """
    edits: list[tuple[int, int, str]] = []
    removed_to = 0
    for tag in markup(text):
        if tag.start < removed_to or not tag.name or tag.closing:
            continue
        named = tag.attributes.get(EDITION)
        if named is None:
            continue
        if named not in EDITIONS:
            raise TransformError(
                f"<{tag.name}> at offset {tag.start} has {EDITION}=“{named}”; the "
                f"editions are {', '.join(EDITIONS)}"
            )
        if tag.empty:
            raise TransformError(
                f"<{tag.name}/> at offset {tag.start} has {EDITION} but no content"
            )
        close = end_tag(text, tag)
        if named == edition:
            edits += [(tag.start, tag.end, ""), (close.start, close.end, "")]
        else:
            edits.append((tag.start, close.end, ""))
            removed_to = close.end
    return _edited(text, edits)


def is_latin(character: str) -> bool:
    """True when `character` is a letter of the Latin script, accented and compatibility forms included."""
    return character.isalpha() and "LATIN" in unicodedata.name(character, "")


def latin_letters(
    text: str, keep: KeepLatin, ignore: Sequence[tuple[int, int]] = ()
) -> list[int]:
    """The offset of each Latin letter in the text of `<body>` that is not inside an element `keep` keeps in Latin letters, and not inside one of the `ignore` spans.

    Attribute values, comments and the other markup are not text, and a character reference counts as the character it stands for, at the offset of its `&`. An element that `keep` returns None for takes its parent's decision, and the root's parent converts, as in the converter.
    """
    body = find(text, lambda t: t.name == "body")
    if body is None:
        return []
    body_end = end_tag(text, body) if body.opening else body
    ignore = sorted(ignore)
    found: list[int] = []

    def check(start: int, end: int) -> None:
        for match in re.finditer(r"&[^&;\s]*;|[^&]+|&", text[start:end]):
            chunk = match.group()
            if REFERENCE.fullmatch(chunk):
                if any(is_latin(c) for c in html.unescape(chunk)):
                    found.append(start + match.start())
                continue
            for i, c in enumerate(chunk):
                if is_latin(c):
                    found.append(start + match.start() + i)

    keeping = [False]
    position = 0
    for tag in markup(text):
        if body.end <= position and tag.start <= body_end.start and not keeping[-1]:
            check(position, tag.start)
        position = tag.end
        if not tag.name or tag.empty:
            continue
        if tag.closing:
            if len(keeping) > 1:
                keeping.pop()
            continue
        decided = keep(tag.name, tag.attributes)
        keeping.append(keeping[-1] if decided is None else decided)

    starts = [start for start, _ in ignore]

    def ignored(offset: int) -> bool:
        index = bisect.bisect_right(starts, offset) - 1
        return index >= 0 and offset < ignore[index][1]

    return [offset for offset in found if not ignored(offset)]
