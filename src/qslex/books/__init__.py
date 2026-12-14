"""Builds the books under books/: Standard Ebooks XHTML converted to Quikscript, either a whole collection or one story taken out of one, with front and back matter and Standard Ebooks' cover (docs/books.md).

`python -m qslex.books` is the command line (`qslex.books.cli`). `qslex.books.manifest` reads book.toml, `qslex.books.markup` makes the structural edits on the upstream XHTML, `qslex.books.matter` fills in the templates of the front and back matter and reads the credits from the upstream colophon, and `qslex.books.build` converts each file, writes the gloss spans and runs the checks. `python -m qslex.books site` runs `qslex.books.site`, which writes the web edition from the committed text and cover and imports neither the converter nor spaCy.

This package uses only the public API of `qslex.latin2qs` and `qslex.fixups`. tests/test_books.py checks that it imports no name that begins with an underscore from either module.
"""
