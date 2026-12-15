import sys

# The site and epub commands are chosen before qslex.books.cli is imported, because the build command imports qslex.latin2qs and spaCy, and the Pages workflow runs the site command where neither is installed.
if sys.argv[1:2] == ["site"]:
    from qslex.books.site import main as site

    sys.exit(site(sys.argv[2:]))

if sys.argv[1:2] == ["epub"]:
    from qslex.books.epub import main as epub

    sys.exit(epub(sys.argv[2:]))

if sys.argv[1:2] == ["reach"]:
    from qslex.books.reach import main as reach

    sys.exit(reach(sys.argv[2:]))

from qslex.books.cli import main

sys.exit(main())
