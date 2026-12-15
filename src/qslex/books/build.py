"""Builds each book's text from its upstream files: the structural edits, the conversion to Quikscript, the gloss spans, and the checks a book has to pass (docs/books.md)."""

from __future__ import annotations

import bisect
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import NamedTuple

from qslex.books.checks import (
    CHECKS,
    Finding,
    Lexicon,
    report,
    rule_findings,
    text_findings,
    waived,
)
from qslex.books.decisions import TRF, TRF_ENTITY, Disagreement, decide, table
from qslex.books.edits import EditError, mark_language, put_illustrations
from qslex.books.endnotes import (
    NotesError,
    Reference,
    Selected,
    endnotes,
    references,
    renumbered,
)
from qslex.books.manifest import (
    BACK_MATTER,
    ENDNOTES,
    FRONT_MATTER,
    ILLUSTRATIONS,
    MANIFEST,
    Book,
    shown,
)
from qslex.books.markup import (
    Document,
    KeepLatin,
    TransformError,
    attribute_value,
    find,
    latin_letters,
    line_at,
    transform,
)
from qslex.books.matter import (
    COLOPHON,
    CONTENT_OPF,
    COVER,
    COVER_NAME,
    MATTER,
    TEMPLATES,
    TRANSLATE,
    MatterError,
    balanced,
    check_cover,
    colophon_credits,
    edition_identifier,
    fill,
    values,
)
from qslex.books.second import SecondOpinion
from qslex.fixups import Kind, Rule, load_fixups
from qslex.latin2qs import (
    UNRESOLVED,
    CompiledFixups,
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
STORY_TIER = 2
TIER_NAMES = {COLLECTION_TIER: "collection", BOOK_TIER: "book", STORY_TIER: "story"}

ROMAN = "z3998:roman"

# The statuses of a piece written in Quikscript, which gets a gloss span.
QUIKSCRIPT = frozenset({Status.MATCHED, Status.AMBIGUOUS, Status.CONSTRUCTED})

# The tokenizer splits a compound the lexicon lacks at its hyphen, so these join the words on either side back into one glossed word.
HYPHENS = frozenset({"-", "‐"})

LINES_SHOWN = 5

# The report of doubtful words ends with this, because the second readings are the one part of a build that another machine can compute differently.
MACHINES = (
    "The second readings come from statistical models (en_core_web_trf on "
    "PyTorch, and the parser of en_core_web_sm), whose output can differ "
    "between machines, such as a Mac and the Linux runner of CI, so they are "
    "reported here and are in no committed file. A word that is doubtful on "
    "one machine and not on another still needs its respelling."
)

# The option of `python -m qslex.books` that lists every disagreement of the second readings that fails nothing.
LIST_READINGS = "--second-readings"


class BookError(ValueError):
    """A book that cannot be built: its upstream repository is not checked out; a source file, template, endnotes file, picture or the cover is missing, is not UTF-8, or has markup the build cannot edit; its edition-url is not the upstream edition's; the upstream colophon is not in Standard Ebooks' form; an edit the manifest asks for cannot be made; or a fix-up directory is not where a tier can be. The message names the file or directory at fault."""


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

    An element with `translate="no"` is kept in Latin letters, as the front and back matter mark names, URLs and license identifiers. An element whose `epub:type` includes z3998:roman is kept too, so a Roman numeral is written as it is. An element whose `xml:lang`, or `lang` without `xml:lang`, is in `convert` is converted. Any other element is decided by `lang_is_not_english`: an element in a language other than English is kept, and one in English is converted.
    """

    def keep(name: str, attributes: Mapping[str, str]) -> bool | None:
        if attributes.get(TRANSLATE, "").strip().casefold() == "no":
            return True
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
class Doubtful:
    """The doubtful occurrences of one word in one upstream file that were written the same way and flagged for the same reason (docs/books.md#doubtful-words).

    - `file`: the upstream file, as reports show it.
    - `word`: the word as its first occurrence writes it.
    - `written`: what was written, as the decisions file's `chosen` column gives it.
    - `evidence`: the tag that chose it and what each signal says, as the decisions file's `evidence` column gives them.
    - `places`: the upstream line and the excerpt of each occurrence, in order.
    """

    file: str
    word: str
    written: str
    evidence: str
    places: tuple[tuple[int, str], ...]

    def lines(self) -> list[str]:
        """The entry as the report writes it: one line for the word, and one for each occurrence."""
        count = len(self.places)
        times = f" ×{count}" if count > 1 else ""
        head = f"“{self.word}”{times}, written {self.written}: {self.evidence}"
        return [head, *(f"  line {line}: “{shown}”" for line, shown in self.places)]


def _doubtful(file: str, disagreements: list[Disagreement]) -> list[Doubtful]:
    """The doubtful words among one file's disagreements, grouped by the word in lowercase, what was written and the evidence, in order of first occurrence."""
    groups: dict[tuple[str, str, str], list[Disagreement]] = {}
    for decision in disagreements:
        if decision.doubtful:
            key = (decision.word.lower(), decision.chosen, decision.evidence)
            groups.setdefault(key, []).append(decision)
    return [
        Doubtful(
            file,
            found[0].word,
            found[0].chosen,
            found[0].evidence,
            tuple((d.line, d.excerpt) for d in found),
        )
        for found in groups.values()
    ]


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
    - `files`: each text file's name in the edition's directory, and its text, in reading order: the front matter, the sources in manifest order, the endnotes when a source refers to a note, and the back matter. An unresolved word is written with its proofreading mark.
    - `images`: each file the build copies to the book's images/ directory, by name, and its bytes: the cover, and the picture of each illustration.
    - `words`: the number of words written in Quikscript, over all the files.
    - `unresolved`: the unresolved words of each file, grouped by status and lookup key, in order of first occurrence.
    - `decisions`: the decisions file of each text file, by the text file's name with .tsv in place of .xhtml, and its text (docs/books.md#the-decisions-files). It is the same with and without the second readings.
    - `doubtful`: the doubtful words of each file: the words a tag decided that the transformer model's tag or the dependency parse would write another way. Empty when the book was built without the second readings.
    - `disagreements`: the other places where a second reading disagrees with a decision, each with the file it is in, which fail nothing: a word that a respelling decided, a letter, and a namer dot that the transformer model's entities would change. Empty without the second readings.
    - `findings`: the failures of the convention checks that no exceptions.tsv row waives (docs/books.md#the-convention-checks).
    - `rewritten`: each place where the converter moved markup out of a word or replaced the input between the words of a phrase (`Transliteration.rewritten()`).
    - `latin`: each line with a Latin letter in the text of `<body>` that is not in an element kept in Latin letters and not in an unmatched word.
    - `unused`: the book tier's fix-up rules that decided nothing in any file of the book, then the story tiers' rules that decided nothing in their file. An exceptions.tsv row is such a rule when it waived nothing.
    - `rules`: every fix-up rule read for the book, in tier order: the rows of the collection tier (0), of the book tier (1), and of each story tier (2), the rows a later tier replaces included.
    - `used`: the rules that decided at least one piece, and the exceptions that waived at least one finding. Each file is converted with the fix-ups of its own tiers, so one row is a different `Rule` in the fix-ups of each file; rules are compared by `Rule.location`.
    """

    book: Book
    edition: Edition
    files: Mapping[str, str]
    images: Mapping[str, bytes]
    words: int
    unresolved: tuple[Unresolved, ...]
    decisions: Mapping[str, str]
    doubtful: tuple[Doubtful, ...]
    disagreements: tuple[tuple[str, Disagreement], ...]
    findings: tuple[Finding, ...]
    rewritten: tuple[Place, ...]
    latin: tuple[Place, ...]
    unused: tuple[Rule, ...]
    rules: tuple[Rule, ...]
    used: frozenset[Rule]

    @property
    def ok(self) -> bool:
        """True when the book passes every check, so its text can be written."""
        return not (
            self.unresolved
            or self.doubtful
            or self.findings
            or self.rewritten
            or self.latin
            or self.unused
        )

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
        if self.doubtful:
            occurrences = sum(len(d.places) for d in self.doubtful)
            lines.append(
                f"{len(self.doubtful)} doubtful words ({occurrences} occurrences); "
                f"decide each occurrence with a respelling that has a phrase, in "
                f"the story tier:"
            )
            file = ""
            for doubt in self.doubtful:
                if doubt.file != file:
                    file = doubt.file
                    lines.append(f"  {file}")
                lines.extend(f"    {line}" for line in doubt.lines())
            lines.append(f"  {MACHINES}")
        lines.extend(report(self.findings))
        for tier, where in (
            (BOOK_TIER, "in any file of the book"),
            (STORY_TIER, "in their story"),
        ):
            unused = [rule for rule in self.unused if rule.tier == tier]
            if unused:
                lines.append(
                    f"{len(unused)} {TIER_NAMES[tier]}-tier fix-up rules decided "
                    f"nothing {where}; remove them or fix their keys:"
                )
                lines.extend(
                    f"  {rule.location}: unused {rule.describe()}" for rule in unused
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

    def second_readings(self) -> list[str]:
        """The disagreements of the second readings that fail nothing, as `LIST_READINGS` prints them: a heading line, the file of each group, and one line for each place with its upstream line, the word, its excerpt, the kind of the decision, what was written and the evidence. Empty when there is none."""
        if not self.disagreements:
            return []
        lines = [
            f"{len(self.disagreements)} places where a second reading disagrees "
            f"with a decision and nothing fails:"
        ]
        file = ""
        for where, found in self.disagreements:
            if where != file:
                file = where
                lines.append(f"  {file}")
            lines.append(
                f"    line {found.line}: “{found.word}” in “{found.excerpt}”: "
                f"{found.kind}, {found.chosen}; {found.evidence}"
            )
        return lines

    def readings_summary(self) -> str:
        """One line that counts the disagreements of the second readings that fail nothing, by what they are about, and names the option that lists them, or "" when there is none."""
        if not self.disagreements:
            return ""
        dots = sum(TRF_ENTITY in d.signals for _, d in self.disagreements)
        letters = sum(
            d.signals == (TRF,) and d.chosen.startswith("the letter ")
            for _, d in self.disagreements
        )
        decided = len(self.disagreements) - dots - letters
        return (
            f"second readings that fail nothing: {dots} namer dots that "
            f"en_core_web_trf’s entities would change, {decided} words that a "
            f"respelling decided, {letters} letters that could be words; "
            f"{LIST_READINGS} lists them"
        )

    def summary(self) -> str:
        """One line: the words written in Quikscript, and the fix-up rules used in each tier."""
        used = {rule.location for rule in self.used}
        tiers = []
        for tier, name in TIER_NAMES.items():
            rules = {rule.location for rule in self.rules if rule.tier == tier}
            plural = "s" if tier == STORY_TIER else ""
            tiers.append(
                f"{len(rules & used)} of {len(rules)} in the {name} tier{plural}"
            )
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


def _read(path: Path) -> str:
    if not path.is_file():
        raise BookError(f"{shown(path)}: no such file")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise BookError(f"{shown(path)}: not UTF-8: {error.reason}") from error


def no_subdirectories(directory: Path, tier: str) -> None:
    """Raise BookError for a directory inside the fix-up directory `directory`, which is `tier`. load_fixups() reads only the .tsv files directly in a directory, so the rows in a misplaced directory would never be read."""
    if not directory.is_dir():
        return
    for path in sorted(directory.iterdir()):
        if path.is_dir() and not path.name.startswith("."):
            raise BookError(
                f"{shown(path)}: {tier} cannot have directories; story tiers are "
                f"directories of a book's fixups/ directory"
            )


def story_tiers(book: Book, books: Path, endnotes: bool = False) -> dict[str, Path]:
    """The story tier of each file of `book`'s text that has one, by the file's name without .xhtml: the directory books/<book>/fixups/<name>/. `endnotes` says whether the book has an endnotes file, which can have a story tier too.

    Raises BookError for a directory in the book tier that is not named after a file of the book's text, and for a directory inside a story tier or inside the collection tier, because their rows would never be read.
    """
    no_subdirectories(books / FIXUPS, "the collection tier")
    directory = book.directory / FIXUPS
    if not directory.is_dir():
        return {}
    names = book.reading_order(endnotes)
    found: dict[str, Path] = {}
    for path in sorted(directory.iterdir()):
        if not path.is_dir() or path.name.startswith("."):
            continue
        if path.name not in names:
            raise BookError(
                f"{shown(path)}: no file of the book's text is named "
                f"{path.name}.xhtml; a story tier's directory has the name of its "
                f"file without .xhtml, and the files are {list(names)}"
            )
        no_subdirectories(path, "a story tier")
        found[path.name] = path
    return found


@dataclass(frozen=True)
class _Text:
    """One file of a book's text after the structural edits and the manifest's edits, before its words are converted: its output name, the file reports name, and the document, whose LineMap maps its lines to the reported file's."""

    name: str
    file: str
    document: Document


def _transformed(text: str, extract: str | None, where: str) -> Document:
    try:
        return transform(text, extract)
    except TransformError as error:
        raise BookError(f"{where}: {error}") from error


def _texts(book: Book, books: Path, upstream: Path) -> list[_Text]:
    """Every file of `book`'s text, in reading order, read from the upstream repository and the templates, with the structural edits and the manifest's edits made: the front matter, the sources, the endnotes when a source refers to a note, and the back matter.

    Raises BookError for a file that cannot be read or edited, an edition-url that is not the upstream edition's, an upstream colophon or cover the build cannot use, an addition whose markup is not balanced, a [[language]] table whose file the book is not built from or whose words are not in it, an illustration whose place is not exactly one paragraph or heading, and note references or an endnotes file the build cannot use.
    """
    try:
        opf = upstream / CONTENT_OPF
        identifier = edition_identifier(_read(opf), shown(opf))
        if identifier != book.edition_url:
            raise BookError(
                f"{shown(book.directory / MANIFEST)}: edition-url "
                f"{book.edition_url} is not the URL of the upstream edition, "
                f"{identifier}, which is the <dc:identifier> in {shown(opf)}"
            )
        for name, addition in book.additions.items():
            balanced(addition, f"{shown(book.directory / MANIFEST)}: additions.{name}")
        colophon = upstream / COLOPHON
        chunks = values(book, colophon_credits(_read(colophon), shown(colophon)))
        front = [_matter(books, name, chunks) for name in FRONT_MATTER]
        back = [_matter(books, name, chunks) for name in BACK_MATTER]
    except MatterError as error:
        raise BookError(str(error)) from error

    marks = _Marks(book)
    sources: list[_Text] = []
    for source in book.sources:
        path = upstream / source.file
        if not path.is_file():
            raise BookError(f"{shown(path)}: no such file in {shown(upstream)}")
        where = shown(path)
        document = _transformed(_read(path), source.extract, where)
        document = marks.apply(document, source.file, where)
        try:
            document = put_illustrations(
                document, source.illustrations, _title_language(document)
            )
        except (EditError, TransformError) as error:
            raise BookError(
                f"{shown(book.directory / MANIFEST)}: {source.file}: {error}"
            ) from error
        sources.append(_Text(source.output, where, document))
    notes = _endnotes(book, upstream, sources, marks)
    marks.check(book)
    return front + sources + notes + back


def _title_language(document: Document) -> str:
    """The language of the text kept in Latin letters, which the structural edits give the `<title>`."""
    title = find(document.text, lambda t: t.name == "title")
    return title.attributes.get("xml:lang", "") if title is not None else ""


class _Marks:
    """The manifest's [[language]] tables, applied to the files they name, with the record of which words each file had."""

    def __init__(self, book: Book) -> None:
        self.languages = book.languages
        self.files: set[str] = set()
        self.missing: dict[tuple[int, str], bool] = {
            (index, word): True
            for index, language in enumerate(book.languages)
            for word in language.words
        }

    def apply(self, document: Document, file: str, where: str) -> Document:
        """`document`, made from the upstream file `file`, with the words each [[language]] table for `file` names marked with its language."""
        self.files.add(file)
        for index, language in enumerate(self.languages):
            if language.file != file:
                continue
            try:
                document, absent = mark_language(
                    document, language.lang, language.words
                )
            except TransformError as error:
                raise BookError(f"{where}: {error}") from error
            for word in language.words:
                if word not in absent:
                    self.missing[(index, word)] = False
        return document

    def check(self, book: Book) -> None:
        """Raise BookError for a [[language]] table whose file the book is not built from, or a word of one that is not in its file, because the table would decide nothing."""
        manifest = shown(book.directory / MANIFEST)
        for index, language in enumerate(self.languages, start=1):
            if language.file not in self.files:
                raise BookError(
                    f"{manifest}: language {index}: the book is not built from "
                    f"{language.file}; the files are its sources and the endnotes "
                    f"file they refer to"
                )
        absent = [
            (index, word) for (index, word), missing in self.missing.items() if missing
        ]
        if absent:
            index, word = absent[0]
            raise BookError(
                f"{manifest}: language {index + 1}: “{word}” is not a word of "
                f"{self.languages[index].file} outside text already in "
                f"{self.languages[index].lang}"
            )


def _endnotes(
    book: Book, upstream: Path, sources: list[_Text], marks: _Marks
) -> list[_Text]:
    """The book's endnotes file, as a list of one, when a source refers to a note, and an empty list otherwise. The note references in `sources` are renumbered in place, in reading order (docs/books.md#endnotes)."""
    found: list[tuple[int, Reference]] = []
    try:
        for index, (source, text) in enumerate(zip(book.sources, sources, strict=True)):
            found += [
                (index, reference)
                for reference in references(text.document.text, source.file, text.file)
            ]
    except (NotesError, TransformError) as error:
        raise BookError(str(error)) from error
    if not found:
        return []
    files = sorted({reference.file for _, reference in found})
    if len(files) > 1:
        raise BookError(
            f"the sources refer to notes in more than one file, {files}; a book's "
            f"notes are in one endnotes file"
        )
    seen: dict[str, str] = {}
    selected: list[Selected] = []
    numbered: list[list[tuple[Reference, int]]] = [[] for _ in sources]
    for number, (index, reference) in enumerate(found, start=1):
        text = sources[index]
        line = text.document.lines(line_at(text.document.text, reference.tag.start))
        if reference.note in seen:
            raise BookError(
                f"{text.file}:{line}: the note “{reference.note}” is referred to "
                f"again, after {seen[reference.note]}; each note has one reference"
            )
        seen[reference.note] = f"{text.file}:{line}"
        selected.append(Selected(reference.note, number, text.name))
        numbered[index].append((reference, number))
    for index, text in enumerate(sources):
        if numbered[index]:
            try:
                renumbered_text = renumbered(
                    text.document.text, numbered[index], text.file
                )
            except (NotesError, TransformError) as error:
                raise BookError(str(error)) from error
            sources[index] = _Text(
                text.name, text.file, Document(renumbered_text, text.document.lines)
            )

    path = upstream / files[0]
    where = shown(path)
    if not path.is_file():
        raise BookError(f"{where}: no such file; the sources refer to notes in it")
    try:
        document = endnotes(_read(path), selected, where)
    except (NotesError, TransformError) as error:
        raise BookError(
            str(error) if isinstance(error, NotesError) else f"{where}: {error}"
        ) from error
    document = marks.apply(document, files[0], where)
    return [_Text(f"{ENDNOTES}.xhtml", where, document)]


def _matter(books: Path, name: str, chunks: Mapping[str, str]) -> _Text:
    """The file `name` of the front or back matter, filled in from its template with `chunks`. Raises BookError for a template that is missing or not UTF-8 or whose markup the build cannot edit, and MatterError for a placeholder that `chunks` does not have."""
    path = books / TEMPLATES / MATTER / f"{name}.xhtml"
    where = shown(path)
    filled = fill(_read(path), chunks, where)
    document = _transformed(filled.text, None, where)
    return _Text(f"{name}.xhtml", where, Document(document.text, filled.lines))


def _pictures(book: Book) -> dict[str, bytes]:
    """The picture of each of `book`'s illustrations, by its file name, read from the book's illustrations/ directory. Raises BookError for a picture that is missing, and for a file in the directory that no illustration names, which the build would not copy. Hidden files are not checked."""
    directory = book.directory / ILLUSTRATIONS
    pictures: dict[str, bytes] = {}
    for illustration in book.illustrations:
        path = directory / illustration.file
        if not path.is_file():
            raise BookError(
                f"{shown(path)}: no such file, which {shown(book.directory / MANIFEST)} "
                f"names as an illustration"
            )
        pictures[illustration.file] = path.read_bytes()
    if directory.is_dir():
        for path in sorted(directory.iterdir()):
            if not path.name.startswith(".") and path.name not in pictures:
                raise BookError(
                    f"{shown(path)}: no illustration in "
                    f"{shown(book.directory / MANIFEST)} names this file"
                )
    return pictures


def _cover(upstream: Path) -> bytes:
    path = upstream / COVER
    if not path.is_file():
        raise BookError(f"{shown(path)}: no such file; the build copies the cover")
    data = path.read_bytes()
    try:
        check_cover(data, shown(path))
    except MatterError as error:
        raise BookError(str(error)) from error
    return data


def build_book(
    book: Book,
    transliterator: Transliterator,
    books: Path,
    edition: Edition = SENIOR,
    second: SecondOpinion | None = None,
) -> BookBuild:
    """Build every file of `book` in memory, and run the checks on them. Nothing is written.

    `second` is the second readings that the check of doubtful words compares the converter's tags with (docs/books.md#doubtful-words). Without it the check is not run: `BookBuild.doubtful` and `BookBuild.disagreements` are empty. The text and the decisions files are the same either way. `python -m qslex.books` passes it unless it is run with `--no-doubt-check`, and a test that is not about the check leaves it out, because the transformer model takes several seconds to load and to read a story.

    `books` is the directory that holds the books, with the upstream repositories in its upstream/ directory, the collection tier of fix-ups in its fixups/ directory, and the templates of the front and back matter in templates/matter/. Each file of the text is converted with the fix-up tiers in that fixups/ directory, the book's own fixups/ directory, and the file's story tier, the directory in the book's fixups/ named after the file without .xhtml, in that order.

    Raises BookError when the upstream repository is not checked out, when a source file, template, the upstream content.opf, colophon, endnotes file or cover, or a picture of an illustration, is missing, is not UTF-8, or has markup the build cannot use, when the manifest's edition-url is not the upstream edition's, when an edit the manifest asks for cannot be made (`_texts()`), and for a fix-up directory that is not a tier (`story_tiers()`). Raises FixupError, naming the file and line, for a fix-up file that cannot be loaded or compiled, and for two respellings that disagree.
    """
    upstream = books / UPSTREAM / book.upstream
    if not checked_out(upstream):
        raise BookError(not_checked_out(upstream))
    texts = _texts(book, books, upstream)
    images = {COVER_NAME: _cover(upstream), **_pictures(book)}
    has_endnotes = any(text.name == f"{ENDNOTES}.xhtml" for text in texts)

    tiers = [Path(shown(books / FIXUPS)), Path(shown(book.directory / FIXUPS))]
    shared = load_fixups(tiers, CHECKS)
    compiled: dict[str | None, CompiledFixups] = {None: transliterator.compile(shared)}
    every_rule = sorted((*shared.rules, *shared.overridden), key=lambda rule: rule.tier)
    lexicon = Lexicon(transliterator)
    findings: list[Finding] = []
    used: set[Rule] = set()

    def wide(rule: Rule) -> bool:
        return rule.tier < STORY_TIER

    # The checks about a rule read each tier once: the collection tier and the book tier here, and each story tier with its story. An exception to one is in the rule's own tier.
    kept, waiving = waived(
        rule_findings(lexicon, shared, shared.rules, wide),
        shared.of_kind(Kind.EXCEPTION),
    )
    findings += kept
    used.update(waiving)
    stories = story_tiers(book, books, has_endnotes)
    story_waiving: dict[str, set[Rule]] = {}
    for name, directory in stories.items():
        loaded = load_fixups([*tiers, Path(shown(directory))], CHECKS)
        compiled[name] = transliterator.compile(loaded)
        own = [rule for rule in loaded.rules if rule.tier == STORY_TIER]
        every_rule.extend(own)
        kept, story_waiving[name] = waived(
            rule_findings(lexicon, loaded, own, wide),
            [rule for rule in own if rule.kind is Kind.EXCEPTION],
        )
        findings += kept
    rules = markup_rules(book)
    keep = keep_latin(book.convert_languages)

    files: dict[str, str] = {}
    decisions: dict[str, str] = {}
    doubtful: list[Doubtful] = []
    disagreements: list[tuple[str, Disagreement]] = []
    words = 0
    unresolved: list[Unresolved] = []
    rewritten: list[Place] = []
    latin: list[Place] = []
    story_unused: list[Rule] = []
    for text in texts:
        file = text.file
        document = text.document
        lines = document.lines

        stem = text.name.removesuffix(".xhtml")
        fixups = compiled[stem if stem in stories else None]
        result = transliterator.transliteration(
            document.text, edition.options, markup=True, rules=rules, fixups=fixups
        )
        rendered = render(result)
        files[text.name] = rendered.text
        words += rendered.words
        kept, waiving = waived(
            text_findings(transliterator, fixups, result, lines, file, wide),
            fixups.fixups.of_kind(Kind.EXCEPTION),
        )
        findings += kept
        here = result.used_fixups() | waiving | story_waiving.get(stem, set())
        used.update(here)
        decided = decide(
            transliterator, fixups, result, lines, edition.options, wide, second
        )
        decisions[f"{stem}.tsv"] = table(decided.decisions)
        doubtful.extend(_doubtful(file, decided.disagreements))
        disagreements.extend(
            (file, found) for found in decided.disagreements if not found.doubtful
        )
        if stem in stories:
            story_unused.extend(
                rule for rule in fixups.unused(here) if rule.tier == STORY_TIER
            )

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
                    tuple(lines(p.line) for _, p in occurrences),
                    excerpt(
                        source_text[:offset],
                        first.text,
                        source_text[offset + len(first.source) :],
                        markup=result.markup,
                    ),
                )
            )

        for piece in result.rewritten():
            line = lines(piece.line)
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
            latin.append(Place(file, lines(line), f"Latin letters in “{around}”"))

    used_locations = {rule.location for rule in used}
    unused = [
        rule
        for rule in shared.rules
        if rule.tier == BOOK_TIER and rule.location not in used_locations
    ]
    return BookBuild(
        book,
        edition,
        files,
        images,
        words,
        tuple(unresolved),
        decisions,
        tuple(doubtful),
        tuple(disagreements),
        tuple(findings),
        tuple(rewritten),
        tuple(latin),
        tuple(unused + story_unused),
        tuple(every_rule),
        frozenset(used),
    )
