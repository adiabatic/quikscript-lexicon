"""The command line: `python -m qslex.books`, which builds one or more books, or checks their committed text (docs/books.md#running-it)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from qslex.books.build import (
    COLLECTION_TIER,
    FIXUPS,
    SENIOR,
    UPSTREAM,
    BookBuild,
    BookError,
    Edition,
    build_book,
    checked_out,
    not_checked_out,
    shown,
)
from qslex.books.manifest import MANIFEST, Book, ManifestError, load_book
from qslex.fixups import FixupError, Rule, load_fixups
from qslex.latin2qs import Transliterator
from qslex.readlex import repo_root

BOOKS = "books"

# Exit statuses: a book failed a check, or a file on disk differs from a fresh build; or a book could not be built at all.
FAILED = 1
NOT_BUILT = 2


def discover(books: Path) -> list[str]:
    """The names of the directories in `books` that have a book.toml, sorted."""
    if not books.is_dir():
        return []
    return sorted(p.name for p in books.iterdir() if (p / MANIFEST).is_file())


def _target(book: Book, edition: Edition, out: Path | None) -> Path:
    return (out / book.name if out is not None else book.directory) / edition.directory


def _stale(build: BookBuild, target: Path) -> list[str]:
    stale = []
    for name, text in build.files.items():
        path = target / name
        if not path.is_file():
            stale.append(f"{shown(path)} is missing")
        elif path.read_bytes() != text.encode("utf-8"):
            stale.append(f"{shown(path)} differs from a fresh build")
    stale.extend(
        f"{shown(path)} is not produced by the build"
        for path in _orphans(build, target)
    )
    return stale


def _orphans(build: BookBuild, target: Path) -> list[Path]:
    if not target.is_dir():
        return []
    return sorted(p for p in target.glob("*.xhtml") if p.name not in build.files)


def _write(build: BookBuild, target: Path, draft: bool) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name, text in build.files.items():
        path = target / name
        # Written as bytes, so the upstream file's line endings are kept on every platform.
        path.write_bytes(text.encode("utf-8"))
        note = " (draft, with proofreading marks)" if draft and not build.ok else ""
        print(f"wrote {shown(path)}{note}")
    for path in _orphans(build, target):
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
        description="Build the Quikscript text of the books under books/"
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
        help="write each book's text even when it fails a check, with proofreading marks on unresolved words, and still exit with status 1",
    )
    parser.add_argument(
        "--books-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="the directory that holds the books, upstream/ and fixups/ (default: books/ in the repository)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        metavar="DIR",
        help="write each book's text to DIR/<book>/text/, and with --check compare it there, instead of in the book's directory",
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
    if ready:
        # The collection tier is loaded alone first, so an error in it is reported once rather than for every book, and before spaCy is loaded.
        try:
            collection = list(load_fixups([Path(shown(root / FIXUPS))]).rules)
        except FixupError as error:
            print(f"collection tier: {error}")
            return NOT_BUILT
        transliterator = Transliterator(args.lexicon)
    for book in ready:
        try:
            build = build_book(book, transliterator, root, SENIOR)
        except (BookError, FixupError) as error:
            print(f"{book.name} cannot be built: {error}")
            worst(NOT_BUILT)
            continue
        builds.append(build)
        target = _target(book, build.edition, args.out)
        if not build.ok:
            print(f"FAILED: {book.name}")
            for line in build.failures():
                print(f"  {line}")
            worst(FAILED)
        if args.check:
            if build.ok:
                stale.extend(_stale(build, target))
                files += len(build.files)
        elif build.ok or args.draft:
            _write(build, target, args.draft)
        print(f"{book.name}: {build.summary()}")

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
