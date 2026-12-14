"""A book's endnotes: the notes of Standard Ebooks' endnotes file that the book's stories refer to, numbered from 1 in reading order (docs/books.md#endnotes).

A Standard Ebooks repository has one endnotes file for the whole collection, and its notes are numbered through the collection. A book that has some of the collection's stories keeps only the notes those stories refer to, so the build renumbers the note references in the stories and the notes and their backlinks in the endnotes file. Like the other edits, these are made on the text of the tags, and no line is added, so reports give the upstream lines.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Sequence
from dataclasses import dataclass

from qslex.books.manifest import ENDNOTES
from qslex.books.markup import (
    Document,
    Tag,
    end_tag,
    find,
    line_at,
    line_map,
    markup,
    transform,
    with_attribute,
)

# The epub:type tokens of Standard Ebooks' notes: a reference in the text, the section of the notes, one note, and the link from a note back to its reference. Standard Ebooks' source files give the <li> of a note no epub:type, and the build gives it endnote.
NOTEREF = "noteref"
SECTION = "endnotes"
NOTE = "endnote"
BACKLINK = "backlink"

OUTPUT = f"{ENDNOTES}.xhtml"
NOTE_ID = "note-{}"
NOTEREF_ID = "noteref-{}"

LINE_BREAK = re.compile(r"\r\n|\r|\n")


class NotesError(ValueError):
    """Note references or an endnotes file the build cannot use. The message names the file and line."""


def _types(tag: Tag) -> list[str]:
    return tag.attributes.get("epub:type", "").split()


@dataclass(frozen=True)
class Reference:
    """A note reference in a source: its start tag, the upstream path of the endnotes file it links to, relative to the repository, and the `id` of the note."""

    tag: Tag
    file: str
    note: str


def references(text: str, source: str, where: str) -> list[Reference]:
    """Every note reference in the text of `source`, the upstream path of the file `text` was made from, in order: each `<a>` whose epub:type includes noteref. Raises NotesError, naming `where` and the line, for a reference whose href does not name a note in another file."""
    found = []
    for tag in markup(text):
        if tag.name != "a" or tag.closing or NOTEREF not in _types(tag):
            continue
        href = tag.attributes.get("href", "")
        file, _, note = href.partition("#")
        if not file or not note:
            raise NotesError(
                f"{where}:{line_at(text, tag.start)}: the note reference links to "
                f"“{href}”, which is not a note in an endnotes file"
            )
        path = posixpath.normpath(posixpath.join(posixpath.dirname(source), file))
        found.append(Reference(tag, path, note))
    return found


def renumbered(text: str, numbered: Sequence[tuple[Reference, int]], where: str) -> str:
    """`text` with each note reference in `numbered` linked to the note with its new number in the book's endnotes file, given that number as its `id` and its text. Raises NotesError for a reference with no `id`, which the note's backlink needs, or whose text is not its number."""
    edits: list[tuple[int, int, str]] = []
    for reference, number in numbered:
        tag = reference.tag
        line = line_at(text, tag.start)
        if "id" not in tag.attributes:
            raise NotesError(
                f"{where}:{line}: the note reference has no id, which the note's "
                f"backlink links to"
            )
        close = end_tag(text, tag)
        if not re.fullmatch(r"[0-9]+", text[tag.end : close.start]):
            raise NotesError(
                f"{where}:{line}: the note reference’s text is not its number"
            )
        start = with_attribute(
            text[tag.start : tag.end], "href", f"{OUTPUT}#{NOTE_ID.format(number)}"
        )
        start = with_attribute(start, "id", NOTEREF_ID.format(number))
        edits += [(tag.start, tag.end, start), (tag.end, close.start, str(number))]
    out: list[str] = []
    at = 0
    for start_at, end_at, replacement in sorted(edits):
        out += [text[at:start_at], replacement]
        at = end_at
    out.append(text[at:])
    return "".join(out)


@dataclass(frozen=True)
class Selected:
    """A note the book keeps: the `id` it has in the upstream endnotes file, its new number, and the file of the book's text its reference is in, which its backlink links to."""

    note: str
    number: int
    story: str


def _whole_lines(text: str, start: Tag, close: Tag) -> tuple[int, int] | None:
    """The span of the lines from the one `start` begins on to the one `close` ends on, line breaks included, or None when something besides whitespace shares those lines."""
    begin = max(text.rfind("\n", 0, start.start), text.rfind("\r", 0, start.start)) + 1
    match = LINE_BREAK.search(text, close.end)
    finish = match.end() if match is not None else len(text)
    if text[begin : start.start].strip() or text[close.end : finish].strip():
        return None
    return begin, finish


def endnotes(source: str, notes: Sequence[Selected], where: str) -> Document:
    """The book's endnotes file, from Standard Ebooks' endnotes file `source`, read from `where`: the file with the structural edits of a source without extract (qslex.books.markup.transform), whose list of notes holds only `notes`, in the order of their numbers.

    Each kept note's `<li>` gets the id note-N, where N is its number, and the epub:type endnote, the EPUB Structural Semantics term for one note of a list of endnotes. Its backlink links to noteref-N in the file of the book's text that refers to it. The document's LineMap maps each line to the upstream file.

    Raises NotesError, naming `where`, when there is no section whose epub:type includes endnotes with an `<ol>`, when a note does not stand on lines of its own, and when a note in `notes` is not in the list.
    """
    document = transform(source, None)
    text = document.text
    section = find(text, lambda t: t.opening and SECTION in _types(t))
    if section is None:
        raise NotesError(
            f'{where}: no element with epub:type="{SECTION}", which holds the notes'
        )
    ol = find(text, lambda t: t.name == "ol" and t.opening, section.end)
    if ol is None:
        raise NotesError(f"{where}: no <ol> of notes in the endnotes section")
    ol_end = end_tag(text, ol)

    items: dict[str, tuple[int, int]] = {}
    skip = ol.end
    for tag in markup(text, ol.end, ol_end.start):
        if tag.start < skip or not tag.opening:
            continue
        close = end_tag(text, tag)
        skip = close.end
        if tag.name != "li":
            continue
        span = _whole_lines(text, tag, close)
        if span is None or "id" not in tag.attributes:
            raise NotesError(
                f"{where}:{line_at(text, tag.start)}: a note must have an id and "
                f"stand on lines of its own"
            )
        items[tag.attributes["id"]] = span
    if not items:
        raise NotesError(f"{where}: the list of notes is empty")
    first = min(start for start, _ in items.values())
    last = max(end for _, end in items.values())

    pieces: list[tuple[int, str]] = [(0, text[:first])]
    for note in sorted(notes, key=lambda n: n.number):
        if note.note not in items:
            raise NotesError(
                f"{where}: no note with the id “{note.note}”, which a note reference "
                f"in {note.story} links to"
            )
        start, end = items[note.note]
        pieces.append((start, _note(text[start:end], note)))
    pieces.append((last, text[last:]))

    # Each piece is whole lines, and no edit adds or removes a line break, so each line maps to the upstream line it came from.
    lines: list[int] = []
    for start, piece in pieces:
        first_line = line_at(text, start)
        lines += range(first_line, first_line + len(piece.splitlines()))
    return Document("".join(piece for _, piece in pieces), line_map(lines))


def _note(block: str, note: Selected) -> str:
    """The lines of one note's `<li>`, `block`, with its new id and epub:type, and its backlinks linked to its reference."""
    edits: list[tuple[int, int, str]] = []
    item = find(block, lambda t: t.name == "li")
    assert item is not None
    tag = with_attribute(
        block[item.start : item.end], "id", NOTE_ID.format(note.number)
    )
    types = _types(item)
    if NOTE not in types:
        tag = with_attribute(tag, "epub:type", " ".join([*types, NOTE]))
    edits.append((item.start, item.end, tag))
    for link in markup(block, item.end):
        if link.name == "a" and not link.closing and BACKLINK in _types(link):
            href = f"{note.story}#{NOTEREF_ID.format(note.number)}"
            edits.append(
                (
                    link.start,
                    link.end,
                    with_attribute(block[link.start : link.end], "href", href),
                )
            )
    out: list[str] = []
    at = 0
    for start, end, replacement in edits:
        out += [block[at:start], replacement]
        at = end
    out.append(block[at:])
    return "".join(out)
