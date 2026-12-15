"""`python -m qslex.books reach`: what the collection tier and a book's tier decide in the stories of the book's upstream repository that the book does not build yet, and how much work each of those stories will take (docs/books.md#the-reach-report).

A rule of the collection tier or the book tier is written while one story is read, and it decides the words of every story added later. This report converts those stories now, in memory, so that a rule can be read against them before it is committed. It writes nothing and is not part of `make check`.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path

from qslex.books.build import (
    FIXUPS,
    SENIOR,
    STORY_TIER,
    UPSTREAM,
    BookError,
    checked_out,
    markup_rules,
    not_checked_out,
    story_tiers,
)
from qslex.books.checks import (
    CHECKS,
    Lexicon,
    root_spellings,
    text_findings,
    waived,
)
from qslex.books.decisions import decide, excerpt, letter_names
from qslex.books.manifest import (
    ENDNOTES,
    MATTER,
    Book,
    ManifestError,
    discover,
    load_book,
    shown,
)
from qslex.books.markup import TransformError, transform
from qslex.books.second import (
    SKIP,
    TRANSFORMER,
    SecondOpinion,
    SecondOpinionError,
    not_loaded,
)
from qslex.fixups import FixupError, Fixups, Kind, Rule, load_fixups
from qslex.latin2qs import UNRESOLVED, CompiledFixups, Status, Transliterator
from qslex.readlex import repo_root

BOOKS = "books"

# The number of excerpts shown for each rule, unless --excerpts gives another.
EXCERPTS = 3

# The most worker processes used, unless --jobs gives another number: without the second readings, and with them, where each process also loads the transformer model and PyTorch.
JOBS = 8
JOBS_WITH_READINGS = 6

NOT_RUN = 2

# The statuses of a piece that is a word of the text: written in Quikscript, or left in Latin letters with a mark.
WRITTEN = UNRESOLVED | {Status.MATCHED}


@dataclass(frozen=True)
class Hit:
    """One word of an unbuilt story that a rule decided: its line in the upstream file, its excerpt as a decisions file writes it, and what was written."""

    line: int
    excerpt: str
    written: str


@dataclass(frozen=True)
class StoryReach:
    """What one unbuilt story gives the report.

    - `story`: the file's name without .xhtml.
    - `words`: the number of words written in Quikscript or left unresolved.
    - `unresolved` and `occurrences`: the number of unresolved words, counted as the build counts them, by status and lookup key, and the number of their occurrences.
    - `doubtful`: the number of occurrences of doubtful words, or None when the story was converted without the second readings.
    - `findings`: the number of failures of each check about a place in the text that no exception of the two tiers waives, by the check's id.
    - `counts`: for each rule of the two tiers that decided a word of the story, by `Rule.location`, the number of words it decided.
    - `hits`: the first of those words for each rule, as many as were asked for.
    """

    story: str
    words: int
    unresolved: int
    occurrences: int
    doubtful: int | None
    findings: Mapping[str, int]
    counts: Mapping[str, int]
    hits: Mapping[str, tuple[Hit, ...]]


@dataclass
class _Worker:
    """What a worker process keeps between stories: the transliterator, the second readings when they are wanted, and each book with its two tiers compiled."""

    books: Path
    transliterator: Transliterator
    second: SecondOpinion | None
    compiled: dict[str, tuple[Book, CompiledFixups]] = field(default_factory=dict)

    def book(self, name: str) -> tuple[Book, CompiledFixups]:
        if name not in self.compiled:
            book = load_book(self.books / name)
            self.compiled[name] = (
                book,
                self.transliterator.compile(
                    load_fixups(tiers(self.books, book), CHECKS)
                ),
            )
        return self.compiled[name]


_worker: _Worker | None = None


def _start(books: str, lexicon: str | None, doubt: bool) -> None:
    """Load the models of a worker process. With the transformer model, each process is given one thread, because several processes that each use every core are slower than one."""
    global _worker
    second = None
    if doubt:
        import torch

        torch.set_num_threads(1)
        second = SecondOpinion()
    _worker = _Worker(
        Path(books), Transliterator(Path(lexicon) if lexicon else None), second
    )


def tiers(books: Path, book: Book) -> list[Path]:
    """The two tiers an unbuilt story is converted with: the collection tier and the book tier."""
    return [Path(shown(books / FIXUPS)), Path(shown(book.directory / FIXUPS))]


def unbuilt(books: Path, book: Book) -> list[Path]:
    """The text files of `book`'s upstream repository that the book does not build, in name order: every .xhtml file in a directory that holds one of its sources, but for the sources, the four files of the front and back matter, which the build writes from its own templates, and the endnotes file, of which the build writes the notes its stories refer to."""
    upstream = books / UPSTREAM / book.upstream
    built = {upstream / source.file for source in book.sources}
    skipped = {f"{name}.xhtml" for name in (*MATTER, ENDNOTES)}
    found: list[Path] = []
    for directory in sorted({path.parent for path in built}):
        found += [
            path
            for path in sorted(directory.glob("*.xhtml"))
            if path not in built and path.name not in skipped
        ]
    return found


def convert(job: tuple[str, str, int]) -> StoryReach:
    """Convert one unbuilt story in a worker process: `job` is the book's name, the story's path and the number of excerpts to keep for each rule."""
    name, path, excerpts = job
    assert _worker is not None
    return story_reach(
        _worker.transliterator,
        *_worker.book(name),
        Path(path),
        excerpts,
        _worker.second,
    )


def story_reach(
    transliterator: Transliterator,
    book: Book,
    fixups: CompiledFixups,
    path: Path,
    excerpts: int = EXCERPTS,
    second: SecondOpinion | None = None,
) -> StoryReach:
    """Convert the upstream file `path`, which `book` does not build, with `fixups`, the collection tier and the book tier compiled, as the build would convert it with no story tier, and return what the report says of it.

    Raises TransformError for a file the structural edits cannot be made on.
    """
    document = transform(path.read_bytes().decode("utf-8"), None)
    result = transliterator.transliteration(
        document.text,
        SENIOR.options,
        markup=True,
        rules=markup_rules(book),
        fixups=fixups,
    )

    def wide(rule: Rule) -> bool:
        return rule.tier < STORY_TIER

    words = 0
    keys: set[tuple[Status, str]] = set()
    occurrences = 0
    counts: dict[str, int] = {}
    hits: dict[str, list[Hit]] = {}
    for run in result.runs:
        for index, piece in enumerate(run.pieces):
            if piece.status in UNRESOLVED:
                keys.add((piece.status, piece.key))
                occurrences += 1
            if piece.status in WRITTEN and piece.spelling:
                words += 1
            for rule in piece.fixups:
                counts[rule.location] = counts.get(rule.location, 0) + 1
                found = hits.setdefault(rule.location, [])
                if len(found) < excerpts:
                    found.append(
                        Hit(
                            document.lines(piece.line),
                            excerpt(run, index),
                            ("dot " if piece.dot else "no dot ")
                            + letter_names(piece.spelling)
                            + piece.mark,
                        )
                    )
    failed, _ = waived(
        text_findings(
            transliterator, fixups, result, document.lines, shown(path), wide
        ),
        fixups.fixups.of_kind(Kind.EXCEPTION),
    )
    findings: dict[str, int] = {}
    for finding in failed:
        findings[finding.check] = findings.get(finding.check, 0) + 1
    doubtful = None
    if second is not None:
        decided = decide(
            transliterator,
            fixups,
            result,
            document.lines,
            SENIOR.options,
            wide,
            second,
        )
        doubtful = sum(found.doubtful for found in decided.disagreements)
    return StoryReach(
        path.stem,
        words,
        len(keys),
        occurrences,
        doubtful,
        findings,
        counts,
        {location: tuple(found) for location, found in hits.items()},
    )


def _selected(rule: Rule, wanted: Sequence[str]) -> bool:
    """Whether --rule names `rule`: by its word, or by its file and line, written as the end of `Rule.location`."""
    return not wanted or any(
        rule.word == name or rule.location.endswith(name) for name in wanted
    )


def book_report(
    book: Book,
    fixups: Fixups,
    stories: Sequence[StoryReach],
    wanted: Sequence[str] = (),
    excerpts: int = EXCERPTS,
) -> list[str]:
    """The report of one book: a heading, then each rule of the collection tier and the book tier that decided a word in an unbuilt story, with the number of words and stories and its first excerpts, then one line for each story with its counts. `wanted` limits the rules to those --rule names."""
    rules = [
        rule
        for rule in fixups.rules
        if rule.kind is not Kind.EXCEPTION and _selected(rule, wanted)
    ]
    reaching = [
        rule for rule in rules if any(rule.location in s.counts for s in stories)
    ]
    lines = [
        f"{book.name}: {len(stories)} unbuilt stories, converted with the "
        f"collection tier and the book tier; {len(reaching)} of {len(rules)} "
        f"rules decide a word in one"
    ]
    for rule in reaching:
        where = [s for s in stories if rule.location in s.counts]
        total = sum(s.counts[rule.location] for s in where)
        listed = ", ".join(
            f"{s.story} ×{s.counts[rule.location]}"
            for s in sorted(where, key=lambda s: (-s.counts[rule.location], s.story))
        )
        lines.append(
            f"  {rule.location}: {rule.describe()}: {total} words in "
            f"{len(where)} stories: {listed}"
        )
        # One excerpt from each story before a second from any, so that a rule is shown in as many stories as there are excerpts.
        shown_hits: list[tuple[str, Hit]] = []
        for depth in range(excerpts):
            for story in where:
                found = story.hits.get(rule.location, ())
                if depth < len(found) and len(shown_hits) < excerpts:
                    shown_hits.append((story.story, found[depth]))
        lines.extend(
            f"    {story}:{hit.line}: “{hit.excerpt}” written {hit.written}"
            for story, hit in shown_hits
        )
    if stories:
        doubt = stories[0].doubtful is not None
        checks = [c for c, place in CHECKS.items() if place]
        lines.append(
            "  story: words, unresolved words (occurrences)"
            + (", doubtful words" if doubt else "")
            + "".join(f", {check}" for check in checks)
        )
        for story in stories:
            lines.append(
                f"    {story.story}: {story.words}, {story.unresolved} "
                f"({story.occurrences})"
                + (f", {story.doubtful}" if doubt else "")
                + "".join(f", {story.findings.get(check, 0)}" for check in checks)
            )
        lines.append(
            f"    total: {sum(s.words for s in stories)}, "
            f"{sum(s.unresolved for s in stories)} "
            f"({sum(s.occurrences for s in stories)})"
            + (f", {sum(s.doubtful or 0 for s in stories)}" if doubt else "")
            + "".join(
                f", {sum(s.findings.get(check, 0) for s in stories)}"
                for check in checks
            )
        )
    return lines


def advice(
    transliterator: Transliterator,
    loaded: Sequence[Fixups],
    wanted: Sequence[str] = (),
) -> list[str]:
    """The advice about the pronunciation rows of `loaded`, each row once by its location: the rows that spell a part of their word another way than the lexicon spells that part (`qslex.books.checks.root_spellings()`). It is advice and not a check, because most of what it lists is right."""
    lexicon = Lexicon(transliterator)
    seen: set[str] = set()
    lines: list[str] = []
    for fixups in loaded:
        for rule, message in root_spellings(lexicon, fixups, fixups.rules):
            key = f"{rule.location}: {message}"
            if key not in seen and _selected(rule, wanted):
                seen.add(key)
                lines.append(f"  {key}")
    if not lines:
        return []
    return [
        f"advice, not a check: {len(lines)} places where a pronunciation row "
        f"spells a part of its word another way than the lexicon spells a word "
        f"its note names, or the longest lexicon word at its start or end; "
        f"most are right, and each is worth one look:",
        *lines,
    ]


def main(argv: list[str] | None = None) -> int:
    """Run `python -m qslex.books reach` with `argv`, and return the exit status: 0 when the report is printed, and 2 when a book, its upstream repository or a fix-up file cannot be read, or the second readings cannot be loaded."""
    parser = argparse.ArgumentParser(
        prog="python -m qslex.books reach",
        description="Report what the collection tier and each book's tier decide in the stories the book does not build yet",
    )
    parser.add_argument(
        "books",
        nargs="*",
        metavar="BOOK",
        help="the name of a book's directory under books/; with none, every book is read",
    )
    parser.add_argument(
        "--rule",
        action="append",
        default=[],
        metavar="RULE",
        help="report only this rule: a rule's word, such as mate, or its file and line, such as respellings.tsv:2; repeat it for more",
    )
    parser.add_argument(
        "--story",
        action="append",
        default=[],
        metavar="STORY",
        help="convert only this unbuilt story, named by its file without .xhtml; repeat it for more",
    )
    parser.add_argument(
        "--excerpts",
        type=int,
        default=EXCERPTS,
        metavar="N",
        help=f"the number of excerpts shown for each rule (default: {EXCERPTS})",
    )
    parser.add_argument(
        SKIP,
        dest="doubt_check",
        action="store_false",
        help="convert without the second readings, which need en_core_web_trf and PyTorch and take most of the time: no doubtful word is counted",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=None,
        metavar="N",
        help=f"the number of worker processes (default: the number of processors, at most {JOBS})",
    )
    parser.add_argument("--books-dir", type=Path, default=None, metavar="DIR")
    parser.add_argument("--lexicon", type=Path, default=None, metavar="DIR")
    args = parser.parse_args(argv)

    root = args.books_dir if args.books_dir is not None else repo_root() / BOOKS
    names = args.books or discover(root)
    if not names:
        print(f"no books in {shown(root)}")
        return 0
    jobs: list[tuple[str, str, int]] = []
    books: list[tuple[Book, Fixups, list[Fixups], list[Path]]] = []
    try:
        for name in (Path(name).name for name in names):
            book = load_book(root / name)
            upstream = root / UPSTREAM / book.upstream
            if not checked_out(upstream):
                raise BookError(not_checked_out(upstream))
            shared = load_fixups(tiers(root, book), CHECKS)
            every = [shared] + [
                load_fixups([Path(shown(directory))], CHECKS)
                for directory in story_tiers(book, root, True).values()
            ]
            stories = [
                path
                for path in unbuilt(root, book)
                if not args.story or path.stem in args.story
            ]
            books.append((book, shared, every, stories))
            jobs += [(book.name, str(path), max(args.excerpts, 0)) for path in stories]
    except (ManifestError, BookError, FixupError) as error:
        print(f"the reach report cannot be made: {error}")
        return NOT_RUN

    # The longest stories are started first, so that no worker is left with one of them at the end.
    order = sorted(range(len(jobs)), key=lambda i: -os.path.getsize(jobs[i][1]))
    most = JOBS_WITH_READINGS if args.doubt_check else JOBS
    workers = max(1, min(args.jobs or most, os.cpu_count() or 1, len(jobs)))
    lexicon = str(args.lexicon) if args.lexicon is not None else None
    found: dict[int, StoryReach] = {}
    try:
        if args.doubt_check and jobs:
            # A worker that cannot load the transformer model only breaks the pool, so the two packages are looked for here first.
            for package in (TRANSFORMER, "torch"):
                if find_spec(package) is None:
                    raise not_loaded(f"{package} is not installed")
        with ProcessPoolExecutor(
            workers,
            initializer=_start,
            initargs=(str(root), lexicon, args.doubt_check),
        ) as pool:
            reached = pool.map(convert, [jobs[i] for i in order]) if jobs else ()
            # The advice reads only the fix-up rows and the lexicon, so it is made while the workers convert.
            advised = advice(
                Transliterator(args.lexicon),
                [fixups for _, _, every, _ in books for fixups in every],
                args.rule,
            )
            for index, story in zip(order, reached, strict=True):
                found[index] = story
    except (SecondOpinionError, FixupError, TransformError) as error:
        print(f"the reach report cannot be made: {error}")
        return NOT_RUN
    except BrokenProcessPool as error:
        print(f"the reach report cannot be made: a worker process stopped ({error})")
        return NOT_RUN

    position = 0
    for book, shared, _, stories in books:
        here = [found[position + k] for k in range(len(stories))]
        position += len(stories)
        for line in book_report(book, shared, here, args.rule, args.excerpts):
            print(line)
    for line in advised:
        print(line)
    return 0
