"""The edits a book's manifest makes to its upstream files before their words are converted: words marked with their language, and illustrations put into a source's text (docs/books.md#words-in-another-language, docs/books.md#illustrations).

Like the structural edits in qslex.books.markup, these are made on the text of the tags, so the rest of Standard Ebooks' file stays as written. A marked word stays on its line, and the lines of an illustration are added to the document's LineMap, so every report still gives the line in the upstream file.
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass

from qslex.books.manifest import IMAGES, Illustration
from qslex.books.markup import (
    Document,
    Tag,
    TransformError,
    attribute_value,
    end_tag,
    find,
    line_at,
    line_map,
    markup,
)

BLOCK = re.compile(r"p|h[1-6]")
LINE_BREAK = re.compile(r"\r\n|\r|\n")

# The epub:type Standard Ebooks gives the picture of an illustration, and the id it gives its <figure>, numbered through the file.
ILLUSTRATION_TYPE = "z3998:illustration"
FIGURE_ID = "illustration-{}"


class EditError(ValueError):
    """An illustration the build cannot put into its source: its place is not in exactly one paragraph or heading, the paragraph or heading cannot hold a figure next to it, or the figure's id is taken."""


def _body(text: str) -> tuple[Tag, Tag]:
    body = find(text, lambda t: t.name == "body")
    if body is None or not body.opening:
        raise TransformError("no <body> element")
    return body, end_tag(text, body)


# --- words in another language -----------------------------------------------


def mark_language(
    document: Document, lang: str, words: Sequence[str]
) -> tuple[Document, list[str]]:
    """`document` with each whole-word occurrence of `words` in the text of `<body>` put in `<span xml:lang="lang">`, and the words that occur nowhere.

    A word is matched with its case, and not where a letter, digit, underscore or apostrophe is directly before or after it, so Sar is not matched inside Sarfalddavas. An occurrence inside an element whose language is already `lang` is left as it is, and so is text inside a character reference. The span adds no line break.
    """
    text = document.text
    body, body_end = _body(text)
    pattern = re.compile(
        r"(?<![\w’'&#])("
        + "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))
        + r")(?![\w’'])"
    )
    found = dict.fromkeys(words, 0)
    edits: list[tuple[int, int, str]] = []
    languages: list[str | None] = [None]
    tag_value = attribute_value(lang)

    def scan(start: int, end: int) -> None:
        current = next((code for code in reversed(languages) if code), "")
        if current.casefold() == lang.casefold():
            return
        for match in pattern.finditer(text, start, end):
            found[match.group()] += 1
            edits.append(
                (
                    match.start(),
                    match.end(),
                    f'<span xml:lang="{tag_value}">{match.group()}</span>',
                )
            )

    position = body.end
    for tag in markup(text, body.end, body_end.start):
        scan(position, tag.start)
        position = tag.end
        if not tag.name or tag.empty:
            continue
        if tag.closing:
            if len(languages) > 1:
                languages.pop()
            continue
        languages.append(tag.attributes.get("xml:lang"))
    scan(position, body_end.start)

    out: list[str] = []
    at = 0
    for start, end, replacement in edits:
        out += [text[at:start], replacement]
        at = end
    out.append(text[at:])
    return Document("".join(out), document.lines), [
        word for word, count in found.items() if count == 0
    ]


# --- illustrations ---------------------------------------------------------------


def place_text(markup_text: str) -> str:
    """The text of a paragraph or heading as an illustration's place is matched against: tags removed, with `<br/>` as a space, character references decoded, word joiners and soft hyphens removed, and each run of whitespace made one space."""
    text = re.sub(r"<br\s*/?>", " ", markup_text)
    text = re.sub(r"<[^>]*>", "", text)
    text = html.unescape(text).replace("⁠", "").replace("­", "")
    return " ".join(text.split())


@dataclass(frozen=True)
class _Block:
    start: Tag
    end: Tag
    text: str
    parent: str


def _blocks(text: str) -> list[_Block]:
    """Every `<p>` and heading in `<body>`, with its text and the name of the element it is in."""
    body, body_end = _body(text)
    names: list[str] = ["body"]
    blocks: list[_Block] = []
    for tag in markup(text, body.end, body_end.start):
        if not tag.name or tag.empty:
            continue
        if tag.closing:
            if len(names) > 1:
                names.pop()
            continue
        if BLOCK.fullmatch(tag.name):
            close = end_tag(text, tag)
            blocks.append(
                _Block(tag, close, place_text(text[tag.end : close.start]), names[-1])
            )
        names.append(tag.name)
    return blocks


def _line_start(text: str, offset: int) -> int:
    return max(text.rfind("\n", 0, offset), text.rfind("\r", 0, offset)) + 1


def _line_end(text: str, offset: int) -> int:
    """The offset after the line break that ends the line `offset` is on, or the end of `text`."""
    match = LINE_BREAK.search(text, offset)
    return match.end() if match is not None else len(text)


def put_illustrations(
    document: Document, illustrations: Sequence[Illustration], language: str
) -> Document:
    """`document` with a `<figure>` for each of `illustrations` on lines of its own, next to the paragraph or heading its place names, in Standard Ebooks' markup:

        <figure id="illustration-1">
            <img alt="…" src="../images/….png" xml:lang="en-US" epub:type="z3998:illustration"/>
        </figure>

    The figures are numbered through the file in reading order, and each is indented as the paragraph or heading it is next to. The alt text is an attribute, which the converter does not change, so it stays in Latin letters, and `xml:lang` gives its language, `language`. Each added line is mapped to the line of the paragraph or heading, so reports still give upstream lines.

    Raises EditError when an illustration's place is in no paragraph or heading of `<body>`, or in more than one; when the paragraph or heading is in an `<hgroup>`, which can hold nothing else, or does not stand on lines of its own; and when the file already has the id a figure would get.
    """
    text = document.text
    if not illustrations:
        return document
    newline = "\r\n" if "\r\n" in text else "\n"
    blocks = _blocks(text)
    inserts: list[tuple[int, int, Illustration, str]] = []
    for index, illustration in enumerate(illustrations):
        place = " ".join(illustration.place.replace("⁠", "").split())
        matched = [block for block in blocks if place in block.text]
        where = f"the illustration {illustration.file}"
        if len(matched) != 1:
            raise EditError(
                f"{where}: its place “{illustration.place}” is in {len(matched)} "
                f"paragraphs or headings, and must be in exactly one"
            )
        block = matched[0]
        line = line_at(text, block.start.start)
        if block.parent == "hgroup":
            raise EditError(
                f"{where}: its place is in an <hgroup>, on line {line}, which can "
                f"hold only headings and paragraphs"
            )
        begin = _line_start(text, block.start.start)
        indent = text[begin : block.start.start]
        finish = _line_end(text, block.end.end)
        if indent.strip() or text[block.end.end : finish].strip():
            raise EditError(
                f"{where}: the <{block.start.name}> on line {line} does not stand "
                f"on lines of its own"
            )
        inserts.append(
            (begin if illustration.before else finish, index, illustration, indent)
        )
    inserts.sort(key=lambda item: (item[0], item[1]))

    out: list[str] = []
    # The document line each line of the result comes from.
    lines: list[int] = []
    position = 0
    for number, (offset, _, illustration, indent) in enumerate(inserts, start=1):
        figure_id = FIGURE_ID.format(number)
        if re.search(rf"""\sid\s*=\s*["']{re.escape(figure_id)}["']""", text):
            raise EditError(
                f"the illustration {illustration.file}: the file already has an "
                f"element with the id {figure_id}, which its <figure> would have"
            )
        # Each offset is at the start of a line, so the chunk before it is whole lines, counted as line_at() counts them.
        chunk = text[position:offset]
        first = line_at(text, position)
        lines += range(first, first + len(chunk.splitlines()))
        out.append(chunk)
        position = offset
        src = attribute_value(f"../{IMAGES}/{illustration.file}")
        figure = (
            f'{indent}<figure id="{figure_id}">{newline}'
            f'{indent}\t<img alt="{attribute_value(illustration.alt)}" src="{src}" '
            f'xml:lang="{attribute_value(language)}" epub:type="{ILLUSTRATION_TYPE}"/>'
            f"{newline}{indent}</figure>{newline}"
        )
        out.append(figure)
        # Each line of the figure is reported at the line of the paragraph or heading it is next to.
        near = line_at(text, offset if illustration.before else offset - 1)
        lines += [near] * 3
    rest = text[position:]
    first = line_at(text, position)
    lines += range(first, first + max(len(rest.splitlines()), 1))
    mapped = [document.lines(line) for line in lines]
    return Document("".join(out) + rest, line_map(mapped))
