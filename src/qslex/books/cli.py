"""The command line: `python -m qslex.books`, which builds one or more books and records the revision of each one's EPUB, or checks their committed files (docs/books.md#running-it). `python -m qslex.books site` and `python -m qslex.books epub` run qslex.books.site and qslex.books.epub instead, without importing this module."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from qslex.books.build import (
    COLLECTION_TIER,
    FIXUPS,
    LIST_READINGS,
    SENIOR,
    UPSTREAM,
    BookBuild,
    BookError,
    build_book,
    checked_out,
    no_subdirectories,
    not_checked_out,
)
from qslex.books.checks import CHECKS
from qslex.books.epub import (
    RECORD,
    EpubError,
    Record,
    RevisionError,
    contents,
    read_record,
    revision,
)
from qslex.books.manifest import (
    DECISIONS,
    IMAGES,
    Book,
    ManifestError,
    discover,
    load_book,
    shown,
)
from qslex.books.second import SKIP, SecondOpinion, SecondOpinionError
from qslex.desk import PageError
from qslex.fixups import FixupError, Rule, load_fixups
from qslex.latin2qs import Transliterator
from qslex.readlex import repo_root

BOOKS = "books"

# The number of rows of a stale decisions file that the report shows from each side.
ROWS_SHOWN = 5

# Exit statuses: a book failed a check, or a file on disk differs from a fresh build; or a book could not be built at all.
FAILED = 1
NOT_BUILT = 2


def _root(build: BookBuild, out: Path | None) -> Path:
    """The directory the build writes `build`'s files in: the book's own, or its directory in `out`."""
    return out / build.book.name if out is not None else build.book.directory


def _outputs(build: BookBuild, out: Path | None) -> dict[Path, dict[str, bytes]]:
    """The directories the build writes for `build`, each with its files by name: the edition's text directory, images/ and decisions/."""
    root = _root(build, out)
    # Encoded as UTF-8 here and written as bytes, so the upstream file's line endings are kept on every platform.
    text = {name: data.encode("utf-8") for name, data in build.files.items()}
    decisions = {name: data.encode("utf-8") for name, data in build.decisions.items()}
    return {
        root / build.edition.directory: text,
        root / IMAGES: dict(build.images),
        root / DECISIONS: decisions,
    }


def _orphans(directory: Path, files: dict[str, bytes]) -> list[Path]:
    """The files in `directory` that the build does not produce. Hidden files, such as .DS_Store, are left alone."""
    if not directory.is_dir():
        return []
    return sorted(
        p
        for p in directory.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.name not in files
    )


def _stale(outputs: dict[Path, dict[str, bytes]]) -> list[str]:
    stale = []
    for directory, files in outputs.items():
        for name, data in files.items():
            path = directory / name
            if not path.is_file():
                stale.append(f"{shown(path)} is missing")
            elif (committed := path.read_bytes()) != data:
                stale.append(f"{shown(path)} differs from a fresh build")
                if directory.name == DECISIONS:
                    stale.extend(_changed_rows(committed, data))
        stale.extend(
            f"{shown(path)} is not produced by the build"
            for path in _orphans(directory, files)
        )
    return stale


def _changed_rows(committed: bytes, fresh: bytes) -> list[str]:
    """The first rows of a decisions file that differ from a fresh build's, for the report of a stale file. The text is a diff of Private Use Area letters, which says little; these rows say which decision changed."""
    old = committed.decode("utf-8", errors="replace").splitlines()
    new = fresh.decode("utf-8").splitlines()
    lines: list[str] = []
    for tag, rows, others in (("-", old, set(new)), ("+", new, set(old))):
        changed = [row for row in rows if row not in others]
        lines.extend(f"  {tag} {row}" for row in changed[:ROWS_SHOWN])
        if len(changed) > ROWS_SHOWN:
            lines.append(f"  {tag} and {len(changed) - ROWS_SHOWN} more rows")
    return lines


def _stale_record(path: Path, expected: Record) -> list[str]:
    try:
        recorded = read_record(path)
    except EpubError:
        recorded = None
        if path.is_file():
            return [f"{shown(path)} differs from a fresh build"]
    if recorded is None:
        return [f"{shown(path)} is missing"]
    if recorded != expected:
        return [f"{shown(path)} differs from a fresh build"]
    return []


def _write(
    build: BookBuild, outputs: dict[Path, dict[str, bytes]], draft: bool
) -> None:
    for directory, files in outputs.items():
        directory.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            path = directory / name
            path.write_bytes(data)
            marked = draft and not build.ok and name in build.files
            note = " (draft, with proofreading marks)" if marked else ""
            print(f"wrote {shown(path)}{note}")
        for path in _orphans(directory, files):
            path.unlink()
            print(f"removed {shown(path)}, which the build no longer produces")


def _collection_report(collection: list[Rule], builds: list[BookBuild]) -> int:
    """Report the collection tier's rules that no book used, by file and line. A rule is identified by its location, because each book loads its own copy of the tier."""
    used = {
        rule.location
        for build in builds
        for rule in build.used
        if rule.tier == COLLECTION_TIER
    }
    unused = [rule for rule in collection if rule.location not in used]
    print(
        f"collection tier: {len(collection) - len(unused)} of {len(collection)} "
        f"fix-up rules used by at least one book"
    )
    if not unused:
        return 0
    print(
        f"FAILED: {len(unused)} collection-tier fix-up rules decided nothing in "
        f"any book; remove them or fix their keys:"
    )
    for rule in unused:
        print(f"  {rule.location}: unused {rule.describe()}")
    return FAILED


def main(argv: list[str] | None = None) -> int:
    """Run the command line with `argv`, and return the exit status: 0 when every book passes, 1 when a book fails a check or a file on disk differs from a fresh build, and 2 when a book cannot be built."""
    parser = argparse.ArgumentParser(
        description="Build the Quikscript text of the books under books/",
        epilog=(
            "`python -m qslex.books site --out DIR` writes the web edition of the "
            "books instead; see `python -m qslex.books site --help`."
        ),
    )
    parser.add_argument(
        "books",
        nargs="*",
        metavar="BOOK",
        help="the name of a book's directory under books/; with none, every book is built",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="build in memory and fail if any book fails a check or any file on disk differs; write nothing",
    )
    mode.add_argument(
        "--draft",
        action="store_true",
        help="write each book's text, decisions files and cover even when it fails a check, with proofreading marks on unresolved words, or when its EPUB changed without a later revision, and still exit with status 1",
    )
    parser.add_argument(
        SKIP,
        dest="doubt_check",
        action="store_false",
        help="build without the check of doubtful words, which needs en_core_web_trf and PyTorch: no doubtful word is reported; the text and the decisions files are the same",
    )
    parser.add_argument(
        LIST_READINGS,
        dest="list_readings",
        action="store_true",
        help="list every place where a second reading disagrees with a decision and nothing fails: a word a respelling decided, a letter, and a namer dot that en_core_web_trf's entities would change",
    )
    parser.add_argument(
        "--books-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="the directory that holds the books, upstream/, fixups/ and templates/ (default: books/ in the repository)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        metavar="DIR",
        help="write each book's text, decisions files, cover and revision record to DIR/<book>/text/, DIR/<book>/decisions/, DIR/<book>/images/ and DIR/<book>/revision.toml, and with --check compare them there, instead of in the book's directory",
    )
    parser.add_argument("--lexicon", type=Path, default=None, metavar="DIR")
    args = parser.parse_args(argv)

    root = args.books_dir if args.books_dir is not None else repo_root() / BOOKS
    every = not args.books
    names = discover(root) if every else [Path(name).name for name in args.books]
    status = 0

    def worst(code: int) -> None:
        nonlocal status
        status = max(status, code)

    books: list[Book] = []
    for name in names:
        try:
            books.append(load_book(root / name))
        except ManifestError as error:
            print(f"{name} cannot be built: {error}")
            worst(NOT_BUILT)
    ready: list[Book] = []
    for book in books:
        upstream = root / UPSTREAM / book.upstream
        if checked_out(upstream):
            ready.append(book)
        else:
            print(f"{book.name} cannot be built: {not_checked_out(upstream)}")
            worst(NOT_BUILT)

    builds: list[BookBuild] = []
    stale: list[str] = []
    files = 0
    collection: list[Rule] = []
    second: SecondOpinion | None = None
    if ready:
        # The collection tier is loaded alone first, so an error in it is reported once rather than for every book, and before spaCy is loaded.
        try:
            no_subdirectories(root / FIXUPS, "the collection tier")
            collection = list(load_fixups([Path(shown(root / FIXUPS))], CHECKS).rules)
        except (BookError, FixupError) as error:
            print(f"collection tier: {error}")
            return NOT_BUILT
        if args.doubt_check:
            try:
                second = SecondOpinion()
            except SecondOpinionError as error:
                print(f"the books cannot be built: {error}")
                return NOT_BUILT
        transliterator = Transliterator(args.lexicon)
    for book in ready:
        try:
            build = build_book(book, transliterator, root, SENIOR, second)
        except (BookError, FixupError) as error:
            print(f"{book.name} cannot be built: {error}")
            worst(NOT_BUILT)
            continue
        builds.append(build)
        outputs = _outputs(build, args.out)
        record_path = _root(build, args.out) / RECORD
        # The EPUB is made from the text as it would be written, so a book that fails a check has no EPUB to record.
        expected: Record | None = None
        record: Record | None = None
        unrevised: str | None = None
        if build.ok:
            try:
                digest = contents(book, build.files, build.images, root, repo_root())
                expected = Record(book.revised, digest)
                if not args.check:
                    record = revision(
                        book, read_record(record_path), digest, record_path
                    )
            except RevisionError as error:
                unrevised = str(error)
            except (EpubError, PageError) as error:
                print(f"{book.name} cannot be built: {error}")
                worst(NOT_BUILT)
                continue
        if not build.ok or unrevised:
            print(f"FAILED: {book.name}")
            for line in build.failures():
                print(f"  {line}")
            if unrevised:
                print(f"  {unrevised}")
            worst(FAILED)
        if args.check:
            if expected is not None:
                stale.extend(_stale(outputs))
                stale.extend(_stale_record(record_path, expected))
                files += sum(len(written) for written in outputs.values()) + 1
        elif (build.ok and not unrevised) or args.draft:
            _write(build, outputs, args.draft)
            if record is not None:
                record_path.write_text(record.text(), encoding="utf-8", newline="\n")
                print(f"wrote {shown(record_path)}")
        print(f"{book.name}: {build.summary()}")
        if args.list_readings:
            for line in build.second_readings():
                print(f"  {line}")
        elif summary := build.readings_summary():
            print(f"{book.name}: {summary}")

    if every and builds:
        if len(builds) == len(names):
            worst(_collection_report(collection, builds))
        else:
            print(
                "collection tier: not checked for unused rules, because not every "
                "book was built"
            )

    if stale:
        for line in stale:
            print(line)
        print(f"\nFAILED: {len(stale)} file(s) out of date; run `make books`")
        worst(FAILED)
    elif args.check and status == 0:
        print(f"OK: {files} file(s) of {len(builds)} book(s) match a fresh build")
    if not names:
        print(f"no books in {shown(root)}")
    return status


if __name__ == "__main__":
    sys.exit(main())
