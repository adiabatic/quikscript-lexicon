import sys

# The site command is chosen before qslex.books.cli is imported, because the build command imports qslex.latin2qs and spaCy, and the Pages workflow runs the site command where neither is installed.
if sys.argv[1:2] == ["site"]:
    from qslex.books.site import main as site

    sys.exit(site(sys.argv[2:]))

from qslex.books.cli import main

sys.exit(main())
