"""Builds the books under books/: Standard Ebooks XHTML converted to Quikscript, one story per book (docs/books.md).

`python -m qslex.books` is the command line (`qslex.books.cli`). `qslex.books.manifest` reads book.toml, `qslex.books.markup` makes the structural edits on the upstream XHTML, and `qslex.books.build` converts it, writes the gloss spans and runs the checks.

This package uses only the public API of `qslex.latin2qs` and `qslex.fixups`. tests/test_books.py checks that it imports no name that begins with an underscore from either module.
"""
