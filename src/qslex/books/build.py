"""Builds each book's text from its upstream files: the structural edits, the conversion to Quikscript, the gloss spans, and the checks a book has to pass (docs/books.md)."""

from __future__ import annotations

import bisect
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import NamedTuple

from qslex.books.manifest import Book
from qslex.books.markup import (
    KeepLatin,
    TransformError,
    attribute_value,
    latin_letters,
    transform,
)
from qslex.fixups import Fixups, Rule, load_fixups
from qslex.latin2qs import (
    UNRESOLVED,
    MarkupRules,
    Options,
    Piece,
    Run,
    Status,
    Transliteration,
    Transliterator,
    excerpt,
    lang_is_not_english,
)

UPSTREAM = "upstream"
FIXUPS = "fixups"
COLLECTION_TIER = 0
BOOK_TIER = 1

ROMAN = "z3998:roman"

# The statuses of a piece written in Quikscript, which gets a gloss span.
QUIKSCRIPT = frozenset({Status.MATCHED, Status.AMBIGUOUS, Status.CONSTRUCTED})

# The tokenizer splits a compound the lexicon lacks at its hyphen, so these join the words on either side back into one glossed word.
HYPHENS = frozenset({"-", "‐"})

LINES_SHOWN = 5


class BookError(ValueError):
    """A book that cannot be built: its upstream repository is not checked out, or a source file is missing, is not UTF-8, or has markup the build cannot edit. The message names the file or directory at fault."""


@dataclass(frozen=True)
class Edition:
    """A grade a book is written in, and the directory of the book its text is written to.

    Every book has the Senior edition, `SENIOR`. A Junior edition would be another `Edition`, with `Options(junior=True)` and a directory of its own, built by the same code.
    """

    options: Options
    directory: str


SENIOR = Edition(Options(), "text")


def keep_latin(convert: frozenset[str]) -> KeepLatin:
    """The `MarkupRules.keep_latin` for a book whose manifest lists the casefolded language tags `convert`.

    An element whose `epub:type` includes z3998:roman is kept in Latin letters, so a Roman numeral is written as it is. An element whose `xml:lang`, or `lang` without `xml:lang`, is in `convert` is converted. Any other element is decided by `lang_is_not_english`: an element in a language other than English is kept, and one in English is converted.
    """

    def keep(name: str, attributes: Mapping[str, str]) -> bool | None:
        if ROMAN in attributes.get("epub:type", "").split():
            return True
        lang = attributes.get("xml:lang", attributes.get("lang"))
        if lang is not None and lang.strip().casefold() in convert:
            return False
        return lang_is_not_english(name, attributes)

    return keep


def markup_rules(book: Book) -> MarkupRules:
    """The markup rules a book is converted with: `<head>` is copied unchanged, and `keep_latin()` decides which elements stay in Latin letters."""
    return MarkupRules(
        skip=frozenset({"head"}), keep_latin=keep_latin(book.convert_languages)
    )


# --- gloss spans --------------------------------------------------------------


class _Kind(Enum):
    WORD = "a word written in Quikscript, which gets a span"
    HYPHEN = "a hyphen, which joins the words on either side of it"
    LATIN = "an unmatched word, written in Latin letters"
    RAW = "input that is written out as it is"


WORD, HYPHEN, LATIN, RAW = _Kind.WORD, _Kind.HYPHEN, _Kind.LATIN, _Kind.RAW


class _Item(NamedTuple):
    kind: _Kind
    text: str
    latin: str = ""


def _items(piece: Piece) -> list[_Item]:
    if piece.status in QUIKSCRIPT:
        # A phrase the converter writes word by word gets a span for each word. An ambiguous phrase's marked spelling joins whole alternatives with ⬌, so it is written as one span, and the build fails on it anyway.
        if piece.words and len(piece.alternatives) == 1:
            last = len(piece.words) - 1
            items = []
            for k, word in enumerate(piece.words):
                dot = piece.dot if k == 0 else ""
                mark = piece.mark if k == last else ""
                written = dot + word.alternatives[0] + mark
                items += [_Item(WORD, written, word.text), _Item(RAW, word.after)]
        else:
            written = piece.dot + piece.spelling + piece.mark
            items = [_Item(WORD, written, " ".join(piece.text.split()))]
        return [*items, _Item(RAW, piece.markup), _Item(RAW, piece.after)]
    if piece.status is Status.COPIED and piece.text in HYPHENS:
        return [_Item(HYPHEN, piece.spelling, piece.text), _Item(RAW, piece.after)]
    if piece.status is Status.UNMATCHED:
        return [
            _Item(LATIN, piece.spelling + piece.mark),
            _Item(RAW, piece.markup),
            _Item(RAW, piece.after),
        ]
    return [
        _Item(RAW, piece.dot + piece.spelling + piece.mark + piece.markup),
        _Item(RAW, piece.after),
    ]


def _joined(items: list[_Item]) -> list[_Item]:
    """`items` with each word joined to the word directly after it, and to a word after a hyphen directly after it. Empty items are dropped first, so only input that is written out separates two words."""
    joined: list[_Item] = []
    for item in items:
        if not item.text and item.kind is not WORD:
            continue
        if item.kind is WORD and joined and joined[-1].kind is WORD:
            last = joined.pop()
            joined.append(_Item(WORD, last.text + item.text, last.latin + item.latin))
        elif (
            item.kind is WORD
            and len(joined) >= 2
            and joined[-1].kind is HYPHEN
            and joined[-2].kind is WORD
        ):
            hyphen, last = joined.pop(), joined.pop()
            joined.append(
                _Item(
                    WORD,
                    last.text + hyphen.text + item.text,
                    last.latin + hyphen.latin + item.latin,
                )
            )
        else:
            joined.append(item)
    return joined


@dataclass(frozen=True)
class Rendered:
    """A converted file with its gloss spans.

    - `text`: the output.
    - `words`: the number of gloss spans, which is the number of words written in Quikscript.
    - `unmatched`: the spans of `text` that hold an unmatched word, which is written in Latin letters and reported as unresolved.
    """

    text: str
    words: int
    unmatched: tuple[tuple[int, int], ...]


def render(result: Transliteration) -> Rendered:
    """The output of `result`, with each word written in Quikscript inside `<span title="…">`, whose title is the word in Latin letters (docs/books.md#gloss-spans).

    Each piece is written as `Piece.marked()` writes it, so an unresolved word keeps its proofreading mark. A word is the run of pieces written in Quikscript with no input between them, such as granduncle and ’s, and a hyphen directly between two such pieces joins them into one word. A lexicon phrase that the converter writes word by word gets one span for each word, with the input between the words outside the spans. Punctuation, whitespace, markup, and text in Latin letters are not wrapped, and a word whose spelling is empty, such as the apostrophe of a plural possessive on its own, gets no span.
    """
    out: list[str] = []
    length = 0
    words = 0
    unmatched: list[tuple[int, int]] = []

    def write(text: str) -> None:
        nonlocal length
        out.append(text)
        length += len(text)

    for segment in result.segments:
        if not isinstance(segment, Run):
            write(segment.source)
            continue
        write(segment.before)
        items = [item for piece in segment.pieces for item in _items(piece)]
        for item in _joined(items):
            if item.kind is WORD:
                if item.text:
                    write(f'<span title="{attribute_value(item.latin)}">')
                    write(item.text)
                    write("</span>")
                    words += 1
            elif item.kind is LATIN:
                unmatched.append((length, length + len(item.text)))
                write(item.text)
            else:
                write(item.text)
    return Rendered("".join(out), words, tuple(unmatched))


# --- reports ------------------------------------------------------------------


def shown(path: Path) -> str:
    """`path` as reports show it: relative to the working directory when it is inside it."""
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def _line_starts(text: str) -> list[int]:
    starts = [0]
    for line in text.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    return starts


@dataclass(frozen=True)
class Unresolved:
    """The occurrences of one unresolved word in one upstream file: an ambiguous, constructed or unmatched word with one lookup key.

    - `file`: the upstream file, as reports show it.
    - `status`: the word's status.
    - `word`: the word as its first occurrence writes it.
    - `lines`: the upstream line of each occurrence, in order.
    - `excerpt`: the text around the first occurrence.
    """

    file: str
    status: Status
    word: str
    lines: tuple[int, ...]
    excerpt: str

    def __str__(self) -> str:
        """The entry as the report writes it: the status, the word, the number of occurrences, the first few distinct lines, and the excerpt."""
        lines = list(dict.fromkeys(self.lines))
        listed = ", ".join(str(line) for line in lines[:LINES_SHOWN])
        more = (
            f" and {len(lines) - LINES_SHOWN} more" if len(lines) > LINES_SHOWN else ""
        )
        where = f"line {listed}" if len(lines) == 1 else f"lines {listed}{more}"
        count = len(self.lines)
        times = f" ×{count}" if count > 1 else ""
        return f"{self.status.value} “{self.word}”{times}, {where}: “{self.excerpt}”"


@dataclass(frozen=True)
class Place:
    """A place in an upstream file that a check reports, and what is wrong there."""

    file: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.message}"


@dataclass(frozen=True)
class BookBuild:
    """The result of building one book.

    - `book` and `edition`: what was built.
    - `files`: each output file's name in the edition's directory, and its text, in manifest order. An unresolved word is written with its proofreading mark.
    - `words`: the number of words written in Quikscript, over all the files.
    - `unresolved`: the unresolved words of each file, grouped by status and lookup key, in order of first occurrence.
    - `rewritten`: each place where the converter moved markup out of a word or replaced the input between the words of a phrase (`Transliteration.rewritten()`).
    - `latin`: each line with a Latin letter in the text of `<body>` that is not in an element kept in Latin letters and not in an unmatched word.
    - `unused`: the book tier's fix-up rules that decided nothing.
    - `fixups`: the fix-up rules in effect, from the collection tier (0) and the book tier (1).
    - `used`: the rules that decided at least one piece.
    """

    book: Book
    edition: Edition
    files: Mapping[str, str]
    words: int
    unresolved: tuple[Unresolved, ...]
    rewritten: tuple[Place, ...]
    latin: tuple[Place, ...]
    unused: tuple[Rule, ...]
    fixups: Fixups
    used: frozenset[Rule]

    @property
    def ok(self) -> bool:
        """True when the book passes every check, so its text can be written."""
        return not (self.unresolved or self.rewritten or self.latin or self.unused)

    def failures(self) -> list[str]:
        """The report of every failed check, one line each, with a heading line for each kind of failure. Empty when `ok`."""
        lines: list[str] = []
        if self.unresolved:
            occurrences = sum(len(u.lines) for u in self.unresolved)
            lines.append(
                f"{len(self.unresolved)} unresolved words ({occurrences} occurrences); "
                f"resolve them with fix-ups:"
            )
            file = ""
            for entry in self.unresolved:
                if entry.file != file:
                    file = entry.file
                    lines.append(f"  {file}")
                lines.append(f"    {entry}")
        if self.unused:
            lines.append(
                f"{len(self.unused)} book-tier fix-up rules decided nothing; "
                f"remove them or fix their keys:"
            )
            lines.extend(
                f"  {rule.location}: unused {rule.describe()}" for rule in self.unused
            )
        if self.rewritten:
            lines.append(
                f"{len(self.rewritten)} places where the converter moved markup "
                f"or replaced the input between words:"
            )
            lines.extend(f"  {place}" for place in self.rewritten)
        if self.latin:
            lines.append(
                f"{len(self.latin)} lines with Latin letters outside the elements "
                f"kept in Latin letters:"
            )
            lines.extend(f"  {place}" for place in self.latin)
        return lines

    def summary(self) -> str:
        """One line: the words written in Quikscript, and the fix-up rules used in each tier."""
        tiers = []
        for tier, name in ((COLLECTION_TIER, "collection"), (BOOK_TIER, "book")):
            total = sum(1 for rule in self.fixups.rules if rule.tier == tier)
            used = sum(1 for rule in self.used if rule.tier == tier)
            tiers.append(f"{used} of {total} in the {name} tier")
        return (
            f"{self.words} words in Quikscript; fix-up rules used: {', '.join(tiers)}"
        )


def checked_out(directory: Path) -> bool:
    """True when `directory` exists and is not empty. git leaves an empty directory for a submodule that is not checked out."""
    return directory.is_dir() and any(directory.iterdir())


def not_checked_out(directory: Path) -> str:
    """The message for an upstream repository that is not checked out, with the command that checks it out."""
    where = shown(directory)
    return (
        f"{where} is not checked out. Check it out with:\n"
        f"    git submodule update --init {where}"
    )


def build_book(
    book: Book,
    transliterator: Transliterator,
    books: Path,
    edition: Edition = SENIOR,
) -> BookBuild:
    """Build every file of `book` in memory, and run the checks on them. Nothing is written.

    `books` is the directory that holds the books, with the upstream repositories in its upstream/ directory and the collection tier of fix-ups in its fixups/ directory. The fix-up tiers are that directory and the book's own fixups/ directory, in that order.

    Raises BookError when the upstream repository is not checked out, or a source file is missing, is not UTF-8, or has markup `qslex.books.markup.transform()` cannot edit. Raises FixupError, naming the file and line, for a fix-up file that cannot be loaded or compiled, and for two respellings that disagree.
    """
    upstream = books / UPSTREAM / book.upstream
    if not checked_out(upstream):
        raise BookError(not_checked_out(upstream))
    fixups = load_fixups(
        [Path(shown(books / FIXUPS)), Path(shown(book.directory / FIXUPS))]
    )
    compiled = transliterator.compile(fixups)
    rules = markup_rules(book)
    keep = keep_latin(book.convert_languages)

    files: dict[str, str] = {}
    words = 0
    unresolved: list[Unresolved] = []
    rewritten: list[Place] = []
    latin: list[Place] = []
    used: set[Rule] = set()
    for source in book.sources:
        path = upstream / source.file
        file = shown(path)
        if not path.is_file():
            raise BookError(f"{file}: no such file in {shown(upstream)}")
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as error:
            raise BookError(f"{file}: not UTF-8: {error.reason}") from error
        try:
            document = transform(text, source.extract)
        except TransformError as error:
            raise BookError(f"{file}: {error}") from error
        result = transliterator.transliteration(
            document.text, edition.options, markup=True, rules=rules, fixups=compiled
        )
        rendered = render(result)
        files[source.output] = rendered.text
        words += rendered.words
        used.update(result.used_fixups())

        # One fix-up row keyed by the lowercase word resolves every occurrence, whatever its case, so the occurrences are grouped by key.
        groups: dict[tuple[Status, str], list[tuple[Run, Piece]]] = {}
        for run in result.runs:
            for piece in run.pieces:
                if piece.status in UNRESOLVED:
                    groups.setdefault((piece.status, piece.key), []).append(
                        (run, piece)
                    )
        for occurrences in groups.values():
            run, first = occurrences[0]
            offset = first.start - run.start
            source_text = run.source
            unresolved.append(
                Unresolved(
                    file,
                    first.status,
                    first.text,
                    tuple(document.lines(p.line) for _, p in occurrences),
                    excerpt(
                        source_text[:offset],
                        first.text,
                        source_text[offset + len(first.source) :],
                        markup=result.markup,
                    ),
                )
            )

        for piece in result.rewritten():
            line = document.lines(piece.line)
            if piece.markup:
                rewritten.append(
                    Place(
                        file,
                        line,
                        f"the markup {piece.markup!r} inside “{piece.text}” "
                        f"was moved after the word",
                    )
                )
            if piece.replaced:
                rewritten.append(
                    Place(
                        file,
                        line,
                        f"the input {piece.replaced!r} between the words of "
                        f"“{piece.text}” was replaced by the phrase's spelling",
                    )
                )

        output = rendered.text
        starts = _line_starts(output)
        reported: set[int] = set()
        for offset in latin_letters(output, keep, rendered.unmatched):
            line = bisect.bisect_right(starts, offset)
            if line in reported:
                continue
            reported.add(line)
            begin, end = starts[line - 1], starts[min(line, len(starts) - 1)]
            around = excerpt(output[begin:offset], "", output[offset:end], markup=True)
            latin.append(
                Place(file, document.lines(line), f"Latin letters in “{around}”")
            )

    unused = tuple(rule for rule in compiled.unused(used) if rule.tier == BOOK_TIER)
    return BookBuild(
        book,
        edition,
        files,
        words,
        tuple(unresolved),
        tuple(rewritten),
        tuple(latin),
        unused,
        fixups,
        frozenset(used),
    )
