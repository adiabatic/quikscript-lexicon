"""The web edition of the books (qslex.books.site), against fake books written under tmp_path with the repository's templates, and against a copy of the repository's books without books/upstream/. None of these tests needs spaCy.

The fake books have the two shapes the book build gives a story. The Cat is one story the build extracted from a collection: its title is an <h1> directly in <body>. Stories is a collection whose files keep Standard Ebooks' <article>, with each story's title an <h2> and its chapter headings <h3>. Each book has the front and back matter the build writes (a titlepage that names the book and its author, an imprint, a colophon and an Uncopyright) and a cover.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

import pytest

from qslex.books import epub, site
from qslex.books.manifest import (
    IMAGES,
    LOCAL_STYLESHEET,
    MANIFEST,
    MATTER,
    TEXT,
    discover,
    load_book,
    slug,
)
from qslex.books.markup import plain
from qslex.books.matter import COVER_NAME
from qslex.letters import parse, render_qs
from qslex.readlex import repo_root

REPO = repo_root()
EDITION = "https://standardebooks.org/ebooks/a-author/stories"

# The two addresses the site is served at. Every link in the books' pages is relative, so it works under both.
BASES = (
    "https://library.quikscript.net/",
    "https://adiabatic.github.io/quikscript-lexicon/",
)

SPAN = re.compile(r'<span title="[^"]*">[^<]*</span>')


def qs(names: str) -> str:
    return render_qs(parse(names))


def gloss(word: str, names: str) -> str:
    return f'<span title="{word}">{qs(names)}</span>'


THE = gloss("The", "·They·Utter")
CAT = gloss("Cat", "·Key·At·Tea")
DOG = gloss("Dog", "·Day·Ox·Gay")
BIRD = gloss("Bird", "·Bay·Utter·Roe·Day")
SAT = gloss("sat", "·See·At·Tea")
STORIES = gloss("Stories", "·See·Tea·Awe·Roe·Eat·Zoo")
AUTHOR = gloss("B.", "·Bay") + ". " + gloss("Author", "·Awe·Thaw·Utter")

HEAD = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/, se: https://standardebooks.org/vocab/1.0" xml:lang="en-Qaas">
\t<head>
\t\t<title xml:lang="en-US">{title}</title>
\t\t<link href="../css/core.css" rel="stylesheet" type="text/css"/>
\t</head>
"""

# A story the build extracted from a collection, with its headings promoted.
CAT_TEXT = (
    HEAD.format(title="The Cat")
    + f"""\t<body epub:type="bodymatter z3998:fiction">
\t\t<header>
\t\t\t<h1 epub:type="title">{THE} {CAT}</h1>
\t\t</header>
\t\t<section id="the-mat" epub:type="chapter">
\t\t\t<hgroup>
\t\t\t\t<h2 epub:type="z3998:ordinal z3998:roman">I</h2>
\t\t\t\t<p epub:type="title">{THE} {CAT}</p>
\t\t\t</hgroup>
\t\t\t<!-- A comment is kept. -->
\t\t\t<p>{THE} <i xml:lang="x-chthonic">{CAT}</i> {SAT}, <abbr epub:type="z3998:initialism">{gloss("A&amp;B", "·Utter")}</abbr><span/>.</p>
\t\t\t<hr/>
\t\t\t<blockquote epub:type="z3998:verse">
\t\t\t\t<p>
\t\t\t\t\t<span>{THE} {CAT}</span>
\t\t\t\t\t<br/>
\t\t\t\t\t<span>{SAT}.</span>
\t\t\t\t</p>
\t\t\t</blockquote>
\t\t</section>
\t</body>
</html>
"""
)


def titlepage(heading: str, author: str) -> str:
    """A titlepage as the book build writes it from its template."""
    return (
        HEAD.format(title="Titlepage")
        + f"""\t<body epub:type="frontmatter">
\t\t<section id="titlepage" epub:type="titlepage">
\t\t\t<h1 epub:type="title">{heading}</h1>
\t\t\t<p>{gloss("By", "·Bay·I")} <b epub:type="z3998:author z3998:personal-name">{author}</b>.</p>
\t\t</section>
\t</body>
</html>
"""
    )


KEPT = '<p translate="no" xml:lang="en-US">Kept in Latin letters.</p>'

# A paragraph with a sentence for each edition, as the repository's imprint has.
EDITIONS = (
    '<p translate="no" xml:lang="en-US">Read it.<span data-edition="web"> Tap a '
    'word.</span><span data-edition="epub"> See <a href="https://example.com/">the '
    "web</a>.</span> Done.</p>"
)

IMPRINT = (
    HEAD.format(title="Imprint")
    + f"""\t<body epub:type="frontmatter">
\t\t<section id="imprint" epub:type="imprint">
\t\t\t<h2 epub:type="title">{gloss("Imprint", "·It·May·Pea·Roe·It·No·Tea")}</h2>
\t\t\t{KEPT}
\t\t\t{EDITIONS}
\t\t\t<p>{THE} <a href="uncopyright.xhtml">{CAT}</a> {SAT}.</p>
\t\t</section>
\t</body>
</html>
"""
)

COLOPHON = (
    HEAD.format(title="Colophon")
    + f"""\t<body epub:type="backmatter">
\t\t<section id="colophon" epub:type="colophon">
\t\t\t<h2 epub:type="title">{gloss("Colophon", "·Key·Ox·Low·Utter·Fee·Ox·No")}</h2>
\t\t\t<p>{THE} <a href="{EDITION}">{DOG}</a> {SAT}, <a href="https://example.com/" translate="no" xml:lang="en-US">Ann Smith</a>.</p>
\t\t</section>
\t</body>
</html>
"""
)

UNCOPYRIGHT = (
    HEAD.format(title="Uncopyright")
    + f"""\t<body epub:type="backmatter">
\t\t<section id="uncopyright" epub:type="copyright-page">
\t\t\t<h2 epub:type="title">{BIRD}</h2>
\t\t\t<p>{THE} {BIRD} {SAT}.</p>
\t\t</section>
\t</body>
</html>
"""
)

COVER = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 21"><rect width="14" height="21"/></svg>\n'


def story(name: str, title: str, heading: str) -> str:
    """A story of a collection as Standard Ebooks writes it: in an <article>, with its title an <h2> and its chapter headings <h3>."""
    return (
        HEAD.format(title=title)
        + f"""\t<body epub:type="bodymatter z3998:fiction">
\t\t<article id="{name}" epub:type="se:short-story">
\t\t\t<header>
\t\t\t\t<h2 epub:type="title">{heading}</h2>
\t\t\t</header>
\t\t\t<section id="{name}-1" epub:type="chapter">
\t\t\t\t<hgroup>
\t\t\t\t\t<h3 epub:type="z3998:ordinal z3998:roman">I</h3>
\t\t\t\t\t<p epub:type="title">{heading}</p>
\t\t\t\t</hgroup>
\t\t\t\t<p>{heading} {SAT}.</p>
\t\t\t</section>
\t\t</article>
\t</body>
</html>
"""
    )


def manifest(title: str, author: str, files: list[str], extract: bool) -> str:
    sources = "".join(
        f'\n[[source]]\nfile = "src/epub/text/{file}"\n'
        + (f'extract = "{PurePosixPath(file).stem}"\n' if extract else "")
        for file in files
    )
    return (
        f'title = "{title}"\n'
        f'author = "{author}"\n'
        f'upstream = "a-author_stories"\n'
        f'edition-url = "{EDITION}"\n'
        f'description = "a book"\n'
        f"released = 2026-01-02\n"
        f"revised = 2026-01-02T03:04:05Z\n" + sources
    )


def add_book(
    books: Path, name: str, toml: str, texts: dict[str, str], heading: str
) -> None:
    """Write the book `name` with the stories `texts`, the front and back matter, whose titlepage has the title heading `heading`, and a cover."""
    directory = books / name
    (directory / TEXT).mkdir(parents=True)
    (directory / MANIFEST).write_text(toml, encoding="utf-8")
    matter = {
        "titlepage.xhtml": titlepage(heading, AUTHOR),
        "imprint.xhtml": IMPRINT,
        "colophon.xhtml": COLOPHON,
        "uncopyright.xhtml": UNCOPYRIGHT,
    }
    for file, text in {**texts, **matter}.items():
        (directory / TEXT / file).write_text(text, encoding="utf-8")
    (directory / IMAGES).mkdir()
    (directory / IMAGES / COVER_NAME).write_bytes(COVER)


def record(books: Path) -> None:
    """Write the revision record of each book in `books` that has an EPUB, as `make books` would. A book whose EPUB cannot be made, which a test of an error builds, gets none."""
    for name in discover(books):
        book = load_book(books / name)
        try:
            texts, images = epub.committed(book)
            digest = epub.contents(book, texts, images, books, REPO)
        except epub.EpubError:
            continue
        (books / name / epub.RECORD).write_text(
            epub.Record(book.revised, digest).text(), encoding="utf-8"
        )


def layout(tmp_path: Path, cat: str = CAT_TEXT) -> Path:
    """A books directory with the repository's templates and two books, and no upstream/ directory: The Cat, one extracted story whose text is `cat`, with a local.css; and Stories, two stories in Standard Ebooks' collection markup."""
    books = tmp_path / "books"
    shutil.copytree(REPO / "books" / site.TEMPLATES, books / site.TEMPLATES)
    add_book(
        books,
        "a-author_the-cat",
        manifest("The Cat", "A. Author", ["the-cat.xhtml"], extract=True),
        {"the-cat.xhtml": cat},
        f"{THE} {CAT}",
    )
    (books / "a-author_the-cat" / LOCAL_STYLESHEET).write_text(
        "p{\n\ttext-indent: 0;\n}\n", encoding="utf-8"
    )
    add_book(
        books,
        "b-author_stories",
        manifest(
            "Stories", "B. Author", ["the-dog.xhtml", "the-bird.xhtml"], extract=False
        ),
        {
            "the-dog.xhtml": story("the-dog", "The Dog", f"{THE} {DOG}"),
            "the-bird.xhtml": story("the-bird", "The Bird", f"{THE} {BIRD}"),
        },
        STORIES,
    )
    record(books)
    return books


CAT_PAGE = "books/a-author/the-cat/the-cat/index.html"
DOG_PAGE = "books/b-author/stories/the-dog/index.html"

# A note reference at the end of the Dog's paragraph, and the endnotes file the book build writes for it, in Standard Ebooks' markup with the epub:type the build gives a note.
NOTEREF = '<a href="endnotes.xhtml#note-1" id="noteref-1" epub:type="noteref">1</a>'
ENDNOTES = (
    HEAD.format(title="Endnotes")
    + f"""\t<body epub:type="backmatter z3998:non-fiction">
\t\t<section id="endnotes" epub:type="endnotes">
\t\t\t<h2 epub:type="title">{BIRD}</h2>
\t\t\t<ol>
\t\t\t\t<li id="note-1" epub:type="endnote">
\t\t\t\t\t<p>{THE} {CAT} {SAT}. <a href="the-dog.xhtml#noteref-1" epub:type="backlink">↩</a></p>
\t\t\t\t</li>
\t\t\t</ol>
\t\t</section>
\t</body>
</html>
"""
)


def add_endnotes(books: Path) -> None:
    """Give the Stories book a note: a reference in the Dog's story, and the endnotes file."""
    directory = books / "b-author_stories" / TEXT
    dog = directory / "the-dog.xhtml"
    dog.write_text(
        dog.read_text(encoding="utf-8").replace(
            f"<p>{THE} {DOG} {SAT}.</p>", f"<p>{THE} {DOG} {SAT}.{NOTEREF}</p>"
        ),
        encoding="utf-8",
    )
    (directory / "endnotes.xhtml").write_text(ENDNOTES, encoding="utf-8")
    record(books)


# The smallest PNG: one white pixel.
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x00"
    b"\x00\x00\x00:~\x9bU\x00\x00\x00\nIDATx\x9cc\xf8\x0f\x00\x01\x01\x01\x00\x18\xdd"
    b"\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)

# An illustration after The Cat's paragraph, as the book build writes it.
FIGURE = (
    '\t\t\t<figure id="illustration-1">\n'
    '\t\t\t\t<img alt="A cat on a mat." src="../images/cat.png" xml:lang="en-US" '
    'epub:type="z3998:illustration"/>\n'
    "\t\t\t</figure>\n"
)


def add_illustration(books: Path) -> None:
    """Give The Cat an illustration: its table in book.toml, its figure in the text, and its picture in images/, as the book build writes them."""
    directory = books / "a-author_the-cat"
    toml = directory / MANIFEST
    toml.write_text(
        toml.read_text(encoding="utf-8")
        + '\n[[source.illustration]]\nfile = "cat.png"\nalt = "A cat on a mat."\n'
        + 'after = "The Cat sat"\n',
        encoding="utf-8",
    )
    text = directory / TEXT / "the-cat.xhtml"
    text.write_text(
        text.read_text(encoding="utf-8").replace(
            "\t\t\t<hr/>\n", FIGURE + "\t\t\t<hr/>\n"
        ),
        encoding="utf-8",
    )
    (directory / IMAGES / "cat.png").write_bytes(PNG)
    record(books)


def resolves(files: dict[str, bytes], page: str, link: str) -> bool:
    """True when `link`, on the page `page` of the site, goes to a file the site has and, when it has a fragment, to an element with that id, at both addresses the site is served at."""
    for base in BASES:
        url = urljoin(base + page, link)
        if not url.startswith(base):
            return False
        parts = urlsplit(url)
        local = unquote(parts.path[len(urlsplit(base).path) :])
        if local.endswith("/"):
            local += "index.html"
        if local not in files:
            return False
        if parts.fragment and f'id="{parts.fragment}"' not in files[local].decode(
            "utf-8"
        ):
            return False
    return True


def built(books: Path, out: Path) -> dict[str, bytes]:
    """Run the site command on `books` and return every file it wrote, by its path under `out`. The books' revision records are written again first, as `make books` would after a test changes a book."""
    record(books)
    assert site.main(["--out", str(out), "--books-dir", str(books)]) == 0
    return {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file()
    }


def page(files: dict[str, bytes], name: str) -> str:
    return files[name].decode("utf-8")


class Tags(HTMLParser):
    """Collects every start tag with its attributes, and fails on an end tag that closes another element or on an element left open."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.open: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))
        if tag not in site.VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        assert tag in site.VOID, f"<{tag}/> is not a void element"
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag: str) -> None:
        assert self.open and self.open[-1] == tag, f"</{tag}> closes {self.open[-1:]}"
        self.open.pop()


def tags(html: str) -> list[tuple[str, dict[str, str | None]]]:
    parser = Tags()
    parser.feed(html)
    parser.close()
    assert parser.open == [], f"left open: {parser.open}"
    return parser.tags


def references(path: Path) -> list[tuple[str, str]]:
    """Each URL a page or stylesheet refers to, with the element it is on: `url` for a stylesheet's url()."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".css":
        return [("url", ref) for ref in re.findall(r'url\("([^"]+)"\)', text)]
    return [
        (tag, value)
        for tag, attributes in tags(text)
        for name, value in attributes.items()
        if name in {"href", "src"} and value is not None
    ]


# --- the files ----------------------------------------------------------------


def test_each_book_has_a_contents_page_and_a_page_for_each_text_file(
    tmp_path: Path,
) -> None:
    files = built(layout(tmp_path), tmp_path / "out")
    # The front and back matter are on the contents page, so they have no pages of their own.
    assert sorted(files) == [
        "books/a-author/the-cat/a-author_the-cat.epub",
        "books/a-author/the-cat/cover.svg",
        "books/a-author/the-cat/index.html",
        "books/a-author/the-cat/local.css",
        "books/a-author/the-cat/the-cat/index.html",
        "books/assets/core.css",
        "books/assets/fonts/AbbotsMortonSpaceportMono-Regular.woff2",
        "books/assets/fonts/AbbotsMortonSpaceportSansSenior-Bold.woff2",
        "books/assets/fonts/AbbotsMortonSpaceportSansSenior-Regular.woff2",
        "books/assets/fonts/LICENSE-OFL-1.1.txt",
        "books/assets/gloss.js",
        "books/assets/web.css",
        "books/b-author/stories/b-author_stories.epub",
        "books/b-author/stories/cover.svg",
        "books/b-author/stories/index.html",
        "books/b-author/stories/the-bird/index.html",
        "books/b-author/stories/the-dog/index.html",
        "books/index.html",
    ]
    assert files["books/b-author/stories/cover.svg"] == COVER
    font = "AbbotsMortonSpaceportSansSenior-Regular.woff2"
    assert (
        files[f"books/assets/fonts/{font}"]
        == (REPO / "data" / "abbots-morton-spaceport" / font).read_bytes()
    )
    for name, data in files.items():
        if name.endswith(".html"):
            tags(data.decode("utf-8"))


# --- the text pages -----------------------------------------------------------


def test_a_text_page_is_html_in_quikscript_with_latin_metadata(tmp_path: Path) -> None:
    html = page(built(layout(tmp_path), tmp_path / "out"), CAT_PAGE)
    assert html.startswith('<!DOCTYPE html>\n<html lang="en-Qaas">\n')
    found = tags(html)
    assert '<title lang="en-US">The Cat by A. Author, in Quikscript</title>' in html
    assert (
        "meta",
        {"name": "viewport", "content": "width=device-width, initial-scale=1"},
    ) in found
    assert ("meta", {"charset": "utf-8"}) in found
    assert ("meta", {"property": "og:title", "content": "The Cat"}) in found
    # The story is the whole book, so the line at the top names it once, linked to the contents page.
    assert (
        '<header lang="en-US">\n'
        '\t\t\t<p><a href="../"><cite>The Cat</cite></a> by A. Author</p>'
    ) in html
    assert (
        '<nav lang="en-US">\n\t\t\t<a href="../" class="contents">Contents</a>\n'
        "\t\t</nav>"
    ) in html
    assert '<div id="gloss" popover lang="en-US"></div>' in html
    assert "standardebooks.org" not in html
    # The book's <body> becomes <main>, which the gloss script listens on.
    assert '<main data-epub-type="bodymatter z3998:fiction">\n\t\t\t<header>' in html
    assert [t for t, _ in found].count("main") == 1


def test_xhtml_attributes_are_written_as_html(tmp_path: Path) -> None:
    html = page(built(layout(tmp_path), tmp_path / "out"), CAT_PAGE)
    assert "xml:lang" not in html
    assert "epub:" not in html
    assert '<i lang="x-chthonic">' in html
    assert '<abbr data-epub-type="z3998:initialism">' in html
    assert '<section id="the-mat" data-epub-type="chapter">' in html
    assert '<h2 data-epub-type="z3998:ordinal z3998:roman">I</h2>' in html
    assert '<blockquote data-epub-type="z3998:verse">' in html
    # HTML reads <span/> as a start tag, so it gets an end tag; <br/> and <hr/> are void.
    assert "</abbr><span></span>." in html
    assert "\t\t\t\t<hr/>\n" in html
    assert "\t\t\t\t\t\t<br/>\n" in html
    assert "<!-- A comment is kept. -->" in html


def test_the_gloss_spans_are_copied_exactly(tmp_path: Path) -> None:
    books = layout(tmp_path)
    files = built(books, tmp_path / "out")
    pairs = [
        ("a-author_the-cat/text/the-cat.xhtml", CAT_PAGE),
        ("b-author_stories/text/the-dog.xhtml", DOG_PAGE),
    ]
    for text, html in pairs:
        spans = SPAN.findall((books / text).read_text(encoding="utf-8"))
        assert spans
        assert SPAN.findall(page(files, html)) == spans
    assert '<span title="A&amp;B">' in page(files, CAT_PAGE)
    # The contents page holds the matter's spans in the order of the book.
    contents = "".join(SPAN.findall(page(files, "books/b-author/stories/index.html")))
    matter = [
        "".join(
            SPAN.findall(
                (books / "b-author_stories" / TEXT / f"{name}.xhtml").read_text(
                    encoding="utf-8"
                )
            )
        )
        for name in ("imprint", "colophon", "uncopyright")
    ]
    assert all(matter)
    assert (
        contents.index(matter[0])
        < contents.index(matter[1])
        < contents.index(matter[2])
    )


def test_a_story_in_an_article_keeps_its_markup(tmp_path: Path) -> None:
    html = page(built(layout(tmp_path), tmp_path / "out"), DOG_PAGE)
    assert (
        '<main data-epub-type="bodymatter z3998:fiction">\n'
        '\t\t\t<article id="the-dog" data-epub-type="se:short-story">\n'
        "\t\t\t\t<header>\n"
        f'\t\t\t\t\t<h2 data-epub-type="title">{THE} {DOG}</h2>'
    ) in html
    assert '<h3 data-epub-type="z3998:ordinal z3998:roman">I</h3>' in html


def test_each_page_links_to_the_previous_the_next_and_the_contents(
    tmp_path: Path,
) -> None:
    files = built(layout(tmp_path), tmp_path / "out")
    dog = page(files, DOG_PAGE)
    assert (
        '<title lang="en-US">The Dog, from Stories by B. Author, in Quikscript' in dog
    )
    assert (
        '<p><cite>The Dog</cite>, from <a href="../"><cite>Stories</cite></a> by B. Author</p>'
    ) in dog
    # The links go between the stories only; the front and back matter are on the contents page.
    assert (
        '<nav lang="en-US">\n'
        '\t\t\t<a href="../" class="contents">Contents</a>\n'
        '\t\t\t<a href="../the-bird/" rel="next">The Bird →</a>\n'
        "\t\t</nav>"
    ) in dog
    last = page(files, "books/b-author/stories/the-bird/index.html")
    assert '<a href="../the-dog/" rel="prev">← The Dog</a>' in last
    assert 'rel="next"' not in last


# --- the contents pages and the index -------------------------------------------


def test_the_contents_page_of_an_extracted_story(tmp_path: Path) -> None:
    html = page(
        built(layout(tmp_path), tmp_path / "out"), "books/a-author/the-cat/index.html"
    )
    assert '<title lang="en-US">The Cat by A. Author, in Quikscript</title>' in html
    # The titlepage gives the book's title and its author's name in Quikscript.
    assert (
        '<main id="contents">\n'
        '\t\t\t<img class="cover" src="cover.svg?v='
        + hashlib.sha256(COVER).hexdigest()[:8]
        + '" alt="The cover of The Cat, by A. Author" lang="en-US" width="14" height="21">\n'
        "\t\t\t<header>\n"
        f"\t\t\t\t<h1>{THE} {CAT}</h1>\n"
        f'\t\t\t\t<p class="author">{AUTHOR}</p>\n'
        '\t\t\t\t<p class="latin" lang="en-US"><cite>The Cat</cite> by A. Author</p>\n'
        '\t\t\t\t<p class="latin" lang="en-US"><a href="a-author_the-cat.epub" '
        'type="application/epub+zip">EPUB edition</a></p>\n'
        "\t\t\t</header>\n"
        '\t\t\t<section id="imprint" data-epub-type="imprint">'
    ) in html
    assert (
        "\t\t\t\t\t<li>\n"
        f'\t\t\t\t\t\t<a href="the-cat/">{THE} {CAT}</a>\n'
        '\t\t\t\t\t\t<p class="latin" lang="en-US">The Cat</p>\n'
        "\t\t\t\t\t</li>\n"
        "\t\t\t\t</ol>"
    ) in html
    assert '<a href="../../">All books</a>' in html
    # The imprint and colophon link to the Standard Ebooks edition, so the footer does not.
    footer = html[html.index("<footer") :]
    assert "standardebooks.org" not in footer
    assert '<link rel="stylesheet" href="local.css?v=' in html


def test_the_contents_page_of_a_collection(tmp_path: Path) -> None:
    html = page(
        built(layout(tmp_path), tmp_path / "out"), "books/b-author/stories/index.html"
    )
    assert (
        f"\t\t\t\t<h1>{STORIES}</h1>\n"
        f'\t\t\t\t<p class="author">{AUTHOR}</p>\n'
        '\t\t\t\t<p class="latin" lang="en-US"><cite>Stories</cite> by B. Author</p>\n'
    ) in html
    links = re.findall(
        r'<a href="([^"]+)">(.*?)</a>\n\t+<p class="latin"[^>]*>(.*?)</p>', html
    )
    assert links == [
        ("the-dog/", f"{THE} {DOG}", "The Dog"),
        ("the-bird/", f"{THE} {BIRD}", "The Bird"),
    ]
    assert "local.css" not in html


def test_the_contents_page_holds_the_cover_title_matter_and_stories_in_order(
    tmp_path: Path,
) -> None:
    html = page(
        built(layout(tmp_path), tmp_path / "out"), "books/b-author/stories/index.html"
    )
    main = html[html.index('<main id="contents">') : html.index("</main>")]
    order = [
        '<img class="cover"',
        "<header>",
        '<section id="imprint" data-epub-type="imprint">',
        '<ol class="titles">',
        '<section id="colophon" data-epub-type="colophon">',
        '<section id="uncopyright" data-epub-type="copyright-page">',
    ]
    places = [main.index(marker) for marker in order]
    assert places == sorted(places)
    assert '<section id="titlepage"' not in main
    # The matter is indented as the content of <main>, and its attributes are written as HTML.
    assert f"\t\t\t\t{KEPT.replace('xml:lang', 'lang')}\n" in main
    assert f'\t\t\t\t<p>{THE} <a href="{EDITION}">{DOG}</a> {SAT}, ' in main
    assert (
        '<a href="https://example.com/" translate="no" lang="en-US">Ann Smith</a>'
        in main
    )
    # The imprint's link to the Uncopyright goes to its section on the same page.
    assert f'<a href="#uncopyright">{CAT}</a>' in main


def test_the_web_edition_has_its_own_sentences_and_not_the_epubs(
    tmp_path: Path,
) -> None:
    html = page(
        built(layout(tmp_path), tmp_path / "out"), "books/b-author/stories/index.html"
    )
    assert '<p translate="no" lang="en-US">Read it. Tap a word. Done.</p>' in html
    assert "data-edition" not in html
    assert 'example.com/">the web' not in html


def test_a_titlepage_without_a_heading_gives_a_latin_title(tmp_path: Path) -> None:
    books = layout(tmp_path)
    toml = books / "b-author_stories" / MANIFEST
    toml.write_text(
        toml.read_text(encoding="utf-8").replace('"Stories"', '"Tales"'),
        encoding="utf-8",
    )
    path = books / "b-author_stories" / TEXT / "titlepage.xhtml"
    path.write_text(
        re.sub(r"\t\t\t<h1.*</h1>\n", "", path.read_text(encoding="utf-8")),
        encoding="utf-8",
    )
    files = built(books, tmp_path / "out")
    contents = page(files, "books/b-author/tales/index.html")
    assert '\t\t\t\t<h1 lang="en-US">Tales</h1>\n' in contents
    index = page(files, "books/index.html")
    assert '<a href="b-author/tales/" lang="en-US">Tales</a>' in index


def test_the_index_lists_each_book_with_a_link_to_its_contents(tmp_path: Path) -> None:
    files = built(layout(tmp_path), tmp_path / "out")
    index = page(files, "books/index.html")
    assert index.startswith('<!DOCTYPE html>\n<html lang="en-Qaas">\n')
    cat = (
        f'<a href="a-author/the-cat/">{THE} {CAT}</a>\n'
        f'\t\t\t\t\t\t<p class="latin" lang="en-US"><cite>The Cat</cite> by A. Author</p>'
    )
    stories = (
        f'<a href="b-author/stories/">{STORIES}</a>\n'
        f'\t\t\t\t\t\t<p class="latin" lang="en-US"><cite>Stories</cite> by B. Author</p>'
    )
    assert cat in index
    assert stories in index
    assert index.index(cat) < index.index(stories)


def test_the_title_heading_falls_back_to_the_first_heading() -> None:
    text = HEAD.format(title="T") + (
        f"\t<body>\n\t\t<p>{SAT}</p>\n\t\t<h3>{CAT}</h3>\n\t\t<h2>{DOG}</h2>\n\t</body>\n</html>\n"
    )
    assert site.html_text(text, "t", "t.xhtml").heading == CAT
    plain = HEAD.format(title="T") + "\t<body>\n\t\t<p>Text.</p>\n\t</body>\n</html>\n"
    assert site.html_text(plain, "t", "t.xhtml").heading is None


def test_plain_reads_the_latin_of_a_heading() -> None:
    assert plain(f"{THE} {CAT}") == "The Cat"
    named = f"{gloss('Moreau', '·')} <abbr>{gloss('St.', '·See')}</abbr>"
    assert plain(named) == "Moreau St."
    assert plain(gloss("A&amp;B", "·Utter")) == "A&B"


def test_slugs_follow_standard_ebooks_urls() -> None:
    assert slug("H. G. Wells") == "h-g-wells"
    assert slug("The Time Machine") == "the-time-machine"
    assert slug("Émile Zola") == "emile-zola"
    assert slug("A Hunter’s Sketches") == "a-hunters-sketches"


# --- endnotes and illustrations ------------------------------------------------


def test_the_endnotes_are_on_the_contents_page_with_links_both_ways(
    tmp_path: Path,
) -> None:
    books = layout(tmp_path)
    add_endnotes(books)
    files = built(books, tmp_path / "out")
    dog = page(files, DOG_PAGE)
    assert '<a href="../#note-1" id="noteref-1" data-epub-type="noteref">1</a>' in dog
    contents_page = "books/b-author/stories/index.html"
    contents = page(files, contents_page)
    main = contents[contents.index('<main id="contents">') : contents.index("</main>")]
    # As in a Standard Ebooks book, the endnotes come after the stories and before the colophon.
    order = [
        '<ol class="titles">',
        '<section id="endnotes" data-epub-type="endnotes">',
        '<section id="colophon" data-epub-type="colophon">',
    ]
    places = [main.index(marker) for marker in order]
    assert places == sorted(places)
    assert '<li id="note-1" data-epub-type="endnote">' in main
    assert '<a href="the-dog/#noteref-1" data-epub-type="backlink">↩</a>' in main
    assert resolves(files, DOG_PAGE, "../#note-1")
    assert resolves(files, contents_page, "the-dog/#noteref-1")
    # The Cat has no notes, so its contents page has no endnotes.
    assert 'id="endnotes"' not in page(files, "books/a-author/the-cat/index.html")
    for name, data in files.items():
        if name.endswith(".html"):
            tags(data.decode("utf-8"))


def test_an_illustration_is_shown_on_its_story_page(tmp_path: Path) -> None:
    books = layout(tmp_path)
    add_illustration(books)
    files = built(books, tmp_path / "out")
    assert files["books/a-author/the-cat/images/cat.png"] == PNG
    html = page(files, CAT_PAGE)
    src = "../images/cat.png?v=" + hashlib.sha256(PNG).hexdigest()[:8]
    # The alt text is in Latin letters, in the language of the text kept in Latin letters.
    assert (
        '\t\t\t\t<figure id="illustration-1">\n'
        f'\t\t\t\t\t<img alt="A cat on a mat." src="{src}" lang="en-US" '
        'data-epub-type="z3998:illustration"/>\n'
        "\t\t\t\t</figure>\n"
    ) in html
    assert resolves(files, CAT_PAGE, src)
    # Only the book that has the picture gets an images/ directory.
    assert not any(name.startswith("books/b-author/stories/images/") for name in files)


def test_a_missing_picture_names_the_command_that_copies_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path)
    add_illustration(books)
    picture = books / "a-author_the-cat" / IMAGES / "cat.png"
    picture.unlink()
    assert site.main(["--out", str(tmp_path / "out"), "--books-dir", str(books)]) == 2
    assert f"{picture}: no such file; build the book with `make books`" in (
        capsys.readouterr().out
    )


def test_illustrations_fit_the_column_and_are_dimmed_and_not_inverted_in_dark_mode() -> (
    None
):
    web = (REPO / "books" / site.TEMPLATES / "web.css").read_text(encoding="utf-8")
    rules = re.sub(r"/\*.*?\*/", "", web, flags=re.DOTALL)
    assert re.search(r"figure > img\{[^}]*max-width: 100%;", rules)
    dark = rules[rules.index("@media (prefers-color-scheme: dark)") :]
    assert re.search(
        r'img\[data-epub-type~="z3998:illustration"\]\{\s*filter: brightness\(0\.85\);\s*\}',
        dark,
    )
    # core.css inverts only pictures Standard Ebooks marks as black on transparent, which an illustration is not.
    core = (REPO / "books" / site.TEMPLATES / "core.css").read_text(encoding="utf-8")
    assert "z3998:illustration" not in core
    assert "invert" not in rules
    epub_css = (REPO / "books" / site.TEMPLATES / "epub" / "epub.css").read_text(
        encoding="utf-8"
    )
    assert re.search(r"figure > img\{[^}]*max-width: 100%;", epub_css)


# --- the stylesheets ----------------------------------------------------------


def stylesheets() -> list[Path]:
    """The shared stylesheets and every book's local.css in the repository."""
    templates = sorted((REPO / "books" / site.TEMPLATES).rglob("*.css"))
    local = [
        REPO / "books" / name / LOCAL_STYLESHEET for name in discover(REPO / "books")
    ]
    return templates + [path for path in local if path.is_file()]


@pytest.mark.parametrize(
    "path", stylesheets(), ids=lambda p: p.relative_to(REPO).as_posix()
)
def test_font_sizes_are_multiples_of_11px_and_nothing_selects_epub_type(
    path: Path,
) -> None:
    rules = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    for size in re.findall(r"font-size:\s*([^;]+);", rules):
        match = re.fullmatch(r"(\d+)px", size.strip())
        assert match is not None and int(match.group(1)) % 11 == 0, size
    assert "small-caps" not in rules.replace("font-synthesis-small-caps", "")
    assert "epub|type" not in rules
    assert "@namespace" not in rules


@pytest.mark.parametrize(
    "path", stylesheets(), ids=lambda p: p.relative_to(REPO).as_posix()
)
def test_each_comment_in_a_stylesheet_is_closed_once(path: Path) -> None:
    # A path such as upstream/*/src inside a comment ends the comment early, and the rest of it hides the rule after it.
    text = path.read_text(encoding="utf-8")
    assert text.count("/*") == text.count("*/")


# --- links and caching ----------------------------------------------------------


def test_links_resolve_at_both_base_paths(tmp_path: Path) -> None:
    out = tmp_path / "out"
    built(layout(tmp_path), out)
    checked = 0
    for path in sorted((out / "books").rglob("*")):
        if path.suffix not in {".html", ".css"}:
            continue
        where = path.relative_to(out).as_posix()
        for tag, ref in references(path):
            if urlsplit(ref).scheme == "https":
                # A link to another site, such as the edition the book is made from: a page the reader can go to, not a file the page loads.
                assert tag == "a", (where, ref)
                continue
            assert not urlsplit(ref).scheme and not ref.startswith("/"), (where, ref)
            for base in BASES:
                url = urljoin(base + where, ref)
                assert url.startswith(base), (where, ref, base)
                local = unquote(urlsplit(url).path[len(urlsplit(base).path) :])
                if local.endswith("/"):
                    local += "index.html"
                assert (out / local).is_file(), (where, ref, base)
                checked += 1
    # The index has 4; each contents page has 9 (with its EPUB, and with The Cat's local.css or with a second story); The Cat's story page has 6, and so does each of the two story pages of Stories; web.css has the three fonts.
    assert checked == 2 * (4 + 9 + 9 + 6 + 6 * 2 + 3)


def test_asset_urls_carry_a_hash_of_their_content(tmp_path: Path) -> None:
    out = tmp_path / "out"
    built(layout(tmp_path), out)
    versioned = 0
    for path in sorted((out / "books").rglob("*")):
        if path.suffix not in {".html", ".css"}:
            continue
        for tag, ref in references(path):
            if tag == "a":
                continue
            parts = urlsplit(ref)
            target = (path.parent / unquote(parts.path)).resolve()
            digest = hashlib.sha256(target.read_bytes()).hexdigest()[:8]
            assert parts.query == f"v={digest}", (path, ref)
            versioned += 1
    # The Cat's contents page has five (with its local.css and cover) and its story page four; the contents page of Stories has four (with its cover) and each of its two story pages three; the index has two, and web.css has the three fonts.
    assert versioned == 5 + 4 + 4 + 3 * 2 + 2 + 3


def test_two_runs_give_the_same_bytes_whatever_the_hash_seed(tmp_path: Path) -> None:
    books = layout(tmp_path)
    runs = []
    for seed in ("0", "1"):
        out = tmp_path / f"out-{seed}"
        subprocess.run(
            [sys.executable, "-m", "qslex.books", "site", "--out", str(out)]
            + ["--books-dir", str(books)],
            check=True,
            capture_output=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
        runs.append(
            {
                p.relative_to(out).as_posix(): p.read_bytes()
                for p in sorted(out.rglob("*"))
                if p.is_file()
            }
        )
    assert runs[0] == runs[1]
    assert len(runs[0]) == 18


# --- what the site command needs ------------------------------------------------

# Runs `python -m qslex.books` with the rest of the command line, with spaCy and the modules of the build command made to fail on import. At exit it prints the modules it loaded that are neither the standard library's nor qslex's.
BLOCKED = """
import runpy, sys

class Blocked:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "spacy" or name in {
            "qslex.latin2qs", "qslex.fixups", "qslex.books.build", "qslex.books.cli"
        }:
            raise ImportError(f"{name} is not to be imported by the site command")
        return None

sys.meta_path.insert(0, Blocked())
sys.argv = ["qslex.books", *sys.argv[1:]]
try:
    runpy.run_module("qslex.books", run_name="__main__", alter_sys=True)
finally:
    print("other modules:", sorted(
        name for name in sys.modules
        if name.split(".")[0] not in sys.stdlib_module_names
        and name.split(".")[0] != "qslex" and name != "__main__"
    ))
"""


def test_the_site_command_needs_neither_spacy_nor_any_other_package(
    tmp_path: Path,
) -> None:
    books = layout(tmp_path)
    out = tmp_path / "out"
    # -S leaves site-packages off sys.path, as on a Python with no packages installed.
    finished = subprocess.run(
        [sys.executable, "-S", "-c", BLOCKED, "site", "--out", str(out)]
        + ["--books-dir", str(books)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": str(REPO / "src")},
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    assert "other modules: []" in finished.stdout
    assert (out / CAT_PAGE).is_file()


def test_the_repositorys_books_are_built_without_books_upstream(
    tmp_path: Path,
) -> None:
    books = tmp_path / "books"
    shutil.copytree(REPO / "books" / site.TEMPLATES, books / site.TEMPLATES)
    names = discover(REPO / "books")
    assert names
    for name in names:
        shutil.copytree(
            REPO / "books" / name, books / name, ignore=shutil.ignore_patterns("fixups")
        )
    assert not (books / "upstream").exists()
    out = tmp_path / "out"
    finished = subprocess.run(
        [sys.executable, "-m", "qslex.books", "site", "--out", str(out)]
        + ["--books-dir", str(books)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    for name in names:
        book = load_book(REPO / "books" / name)
        directory = out / "books" / slug(book.author) / slug(book.title)
        contents = (directory / "index.html").read_text(encoding="utf-8")
        tags(contents)
        assert (directory / COVER_NAME).read_bytes() == (
            REPO / "books" / name / IMAGES / COVER_NAME
        ).read_bytes()
        shown = MATTER + (("endnotes",) if epub.has_endnotes(book) else ())
        for matter in shown:
            text = (REPO / "books" / name / TEXT / f"{matter}.xhtml").read_text(
                encoding="utf-8"
            )
            spans = SPAN.findall(text)
            assert spans
            if matter != "titlepage":
                assert "".join(spans) in "".join(SPAN.findall(contents))
            assert not (directory / matter).exists()
        for source in book.sources:
            text = (REPO / "books" / name / TEXT / source.output).read_text(
                encoding="utf-8"
            )
            stem = PurePosixPath(source.output).stem
            html = (directory / stem / "index.html").read_text(encoding="utf-8")
            assert SPAN.findall(html) == SPAN.findall(text)
            tags(html)
        for illustration in book.illustrations:
            assert (directory / IMAGES / illustration.file).read_bytes() == (
                REPO / "books" / name / IMAGES / illustration.file
            ).read_bytes()


# --- errors -------------------------------------------------------------------


def test_an_existing_books_directory_is_not_written_into(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path)
    out = tmp_path / "out"
    (out / "books").mkdir(parents=True)
    assert site.main(["--out", str(out), "--books-dir", str(books)]) == 2
    assert f"{out / 'books'} already exists" in capsys.readouterr().out
    assert list((out / "books").iterdir()) == []


def test_a_missing_text_file_names_the_command_that_builds_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path)
    missing = books / "b-author_stories" / TEXT / "the-dog.xhtml"
    missing.unlink()
    assert site.main(["--out", str(tmp_path / "out"), "--books-dir", str(books)]) == 2
    out = capsys.readouterr().out
    assert f"{missing}: no such file" in out
    assert "make books" in out
    assert not (tmp_path / "out").exists()


def test_a_link_to_another_file_of_the_text_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = CAT_TEXT.replace(
        f"{SAT}, <abbr",
        f'{SAT}<a href="endnotes.xhtml#note-1" epub:type="noteref">1</a>, <abbr',
    )
    books = layout(tmp_path, text)
    assert site.main(["--out", str(tmp_path / "out"), "--books-dir", str(books)]) == 2
    assert (
        "links to endnotes.xhtml#note-1, which is not on the page or in the book"
        in capsys.readouterr().out
    )


def test_a_link_to_another_file_of_the_book_goes_to_its_page(tmp_path: Path) -> None:
    books = layout(tmp_path)
    dog = books / "b-author_stories" / TEXT / "the-dog.xhtml"
    dog.write_text(
        dog.read_text(encoding="utf-8").replace(
            f"<p>{THE} {DOG} {SAT}.</p>",
            f'<p>{THE} <a href="the-bird.xhtml#the-bird-1">{DOG}</a> '
            f'<a href="colophon.xhtml">{SAT}</a> <a href="titlepage.xhtml">{CAT}</a>.</p>',
        ),
        encoding="utf-8",
    )
    html = page(built(books, tmp_path / "out"), DOG_PAGE)
    assert f'<a href="../the-bird/#the-bird-1">{DOG}</a>' in html
    assert f'<a href="../#colophon">{SAT}</a>' in html
    assert f'<a href="../">{CAT}</a>' in html


def test_a_missing_cover_or_matter_file_names_the_command_that_builds_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path)
    for missing in (
        books / "b-author_stories" / IMAGES / COVER_NAME,
        books / "b-author_stories" / TEXT / "colophon.xhtml",
    ):
        saved = missing.read_bytes()
        missing.unlink()
        out = tmp_path / f"out-{missing.name}"
        assert site.main(["--out", str(out), "--books-dir", str(books)]) == 2
        message = capsys.readouterr().out
        assert f"{missing}: no such file; build the book with `make books`" in message
        missing.write_bytes(saved)


def test_two_books_with_the_same_url_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path)
    add_book(
        books,
        "a-author_the-cat-2",
        manifest("The Cat", "A. Author", ["the-cat.xhtml"], extract=True),
        {"the-cat.xhtml": CAT_TEXT},
        f"{THE} {CAT}",
    )
    assert site.main(["--out", str(tmp_path / "out"), "--books-dir", str(books)]) == 2
    assert "would both be written to books/a-author/the-cat/" in (
        capsys.readouterr().out
    )


def test_a_namespaced_attribute_html_lacks_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, CAT_TEXT.replace("<hr/>", '<hr epub:prefix="x: y"/>'))
    assert site.main(["--out", str(tmp_path / "out"), "--books-dir", str(books)]) == 2
    assert "<hr> has the attribute epub:prefix, which HTML does not have" in (
        capsys.readouterr().out
    )
