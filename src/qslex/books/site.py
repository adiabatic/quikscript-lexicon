"""The web edition of the books: for each book a contents page, which holds its cover and its front and back matter and links to the book's EPUB, and one page for each of its stories; an index of the books; and the stylesheets, script and fonts they share (docs/books.md#the-web-edition). Each book's EPUB, which qslex.books.epub makes, is written beside its contents page.

The pages are made from committed files only: each book's book.toml, its generated text/, images/ and revision.toml, and its local.css, the templates in books/templates/, and the vendored fonts. Nothing this module imports loads qslex.latin2qs, qslex.fixups or any third-party package, so the Pages workflow runs it with a Python that has no packages installed. qslex/books/__main__.py runs it for `python -m qslex.books site` before the build command's modules are imported.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from qslex.books.epub import EpubError, build_epub, file_name, has_endnotes
from qslex.books.manifest import (
    BACK_MATTER,
    ENDNOTES,
    FRONT_MATTER,
    IMAGES,
    LOCAL_STYLESHEET,
    MATTER,
    TEXT,
    Book,
    ManifestError,
    discover,
    load_book,
)
from qslex.books.markup import (
    ATTRIBUTE,
    WEB,
    Tag,
    TransformError,
    end_tag,
    find,
    for_edition,
    markup,
    plain,
    with_attribute,
)
from qslex.books.matter import COVER_NAME
from qslex.desk import FONT_DIR, FONT_LICENSE, FONTS, PageError, asset, substitute
from qslex.readlex import repo_root

BOOKS = "books"
TEMPLATES = "templates"
ASSETS = "assets"
FONT_FOLDER = "fonts"
INDEX = "index.html"

# Senior for the text, and Mono, which upstream recommends as the fallback for characters the Sans fonts lack. The keys are those of qslex.desk.FONTS and of the placeholders in web.css. The EPUB embeds the same fonts (qslex.books.epub.EPUB_FONTS).
WEB_FONTS = ("SANS_SENIOR_REGULAR", "SANS_SENIOR_BOLD", "MONO_REGULAR")

SHARED = ("core.css", "web.css", "gloss.js")
TEXT_TEMPLATE = "text.html"
CONTENTS_TEMPLATE = "contents.html"
INDEX_TEMPLATE = "index.html"

# Standard Ebooks' single-page HTML output makes the same two renames.
RENAMED = {"xml:lang": "lang", "epub:type": "data-epub-type"}

# The epub:type tokens Standard Ebooks marks a title heading and, on a titlepage, the author's name with.
TITLE = "title"
AUTHOR = "z3998:author"

# The file of the front matter that gives the book's title and author. The other files of the matter are shown on the contents page.
TITLEPAGE = "titlepage"

# HTML's void elements, the only ones that can be written as a self-closing tag.
VOID = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    }
)

VIEW_BOX = re.compile(r'viewBox="[-0-9.]+[ ,]+[-0-9.]+[ ,]+([0-9.]+)[ ,]+([0-9.]+)"')
HEADING = re.compile(r"h[1-6]")
SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

# Exit status for a site that cannot be built.
NOT_BUILT = 2


class SiteError(ValueError):
    """A book, text file or template the web edition cannot be made from. The message names the file."""


def version(data: bytes) -> str:
    """The cache-busting query for a file with the bytes `data`: the first eight hex digits of its SHA-256, so a browser fetches the file again when it changes."""
    return "?v=" + hashlib.sha256(data).hexdigest()[:8]


def html_tag(written: str, tag: Tag, where: str) -> str:
    """The tag `written`, as XHTML writes it, written as HTML.

    `xml:lang` becomes `lang` and `epub:type` becomes `data-epub-type`. A self-closing tag of an element that is not void, such as `<span/>`, gets an end tag, because HTML reads it as a start tag. Everything else stays as written, so a gloss span is copied byte for byte. Raises SiteError for any other attribute with a namespace prefix, which HTML has no name for, and for an attribute that would be written twice.
    """
    if tag.closing:
        return written
    out: list[str] = []
    names: list[str] = []
    position = 0
    for match in ATTRIBUTE.finditer(written, 1 + len(tag.name)):
        name = match.group(1)
        renamed = RENAMED.get(name, name)
        if ":" in renamed or renamed == "xmlns":
            raise SiteError(
                f"{where}: <{tag.name}> has the attribute {name}, which HTML does not have"
            )
        if renamed in names:
            raise SiteError(
                f"{where}: <{tag.name}> would have two {renamed} attributes"
            )
        names.append(renamed)
        out.append(written[position : match.start(1)])
        out.append(renamed)
        position = match.end(1)
    out.append(written[position:])
    converted = "".join(out)
    if tag.empty and tag.name not in VOID:
        converted = re.sub(r"\s*/>$", f"></{tag.name}>", converted)
    return converted


def _inner(content: str, test: Callable[[Tag], bool], where: str) -> str | None:
    """The content of the first element in `content` for which `test` is true, or None."""
    tag = find(content, lambda t: t.opening and test(t))
    if tag is None:
        return None
    try:
        return content[tag.end : end_tag(content, tag).start]
    except TransformError as error:
        raise SiteError(f"{where}: {error}") from error


def _types(tag: Tag) -> list[str]:
    return tag.attributes.get("data-epub-type", "").split()


@dataclass(frozen=True)
class Text:
    """One file of a book's text, written as HTML.

    - `name`: the file's name without .xhtml, which names the directory of a story's page.
    - `main`: the attributes of its `<body>`, written as HTML, which a story's page puts on `<main>`.
    - `content`: the content of its `<body>`, written as HTML and indented one more tab, because the page puts it inside `<main>`.
    - `language`: the `xml:lang` of its `<title>`, which the book build gives the language of the upstream file, the language of the text kept in Latin letters.
    - `title`: the text of its `<title>`, in Latin letters.
    - `heading`: the content of its title heading, with the gloss spans, or None when it has none. The title heading is the first element whose `epub:type` includes title, such as the `<h2>` of a story in a collection's `<article>`, the `<h1>` of a story the build extracted, or the `<h1>` of a titlepage; failing that, the first heading.
    - `author`: the content of the first element whose `epub:type` includes z3998:author, as a Standard Ebooks titlepage marks the author's name, or None.
    """

    name: str
    main: str
    content: str
    language: str
    title: str
    heading: str | None
    author: str | None


def html_text(
    source: str, name: str, where: str, links: Mapping[str, str] | None = None
) -> Text:
    """The file of a book's text `source`, which the book build wrote, as the parts of an HTML page.

    `links` maps the name of each other file of the book, such as uncopyright.xhtml, to its place in the web edition relative to the page this file is shown on: a URL, or a fragment such as #uncopyright for a file shown on the same page. A link to such a file is written to that place, with its own fragment, if it has one, in place of a fragment there. It also maps the path a story gives a picture of an illustration, such as ../images/omnilingual-1.png, to the picture's URL. The elements that only the EPUB has are removed first (`for_edition()`). Raises SiteError when the file has no `<title>` with an `xml:lang`, no `<body>`, markup that cannot be written as HTML, or a link to anything but a place on the page, an https: URL or a file in `links`."""
    links = links or {}
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    try:
        source = for_edition(source, WEB)
        title = find(source, lambda t: t.name == "title")
        body = find(source, lambda t: t.name == "body")
        if title is None or body is None or not body.opening:
            raise SiteError(f"{where}: no <title> or no <body> element")
        title_text = source[title.end : end_tag(source, title).start]
        body_end = end_tag(source, body)
    except TransformError as error:
        raise SiteError(f"{where}: {error}") from error
    language = title.attributes.get("xml:lang")
    if not language:
        raise SiteError(f"{where}: the <title> has no xml:lang attribute")

    body_tag = html_tag(source[body.start : body.end], body, where)
    main = body_tag[len("<body") : -1]

    out: list[str] = []
    position = body.end
    for tag in markup(source, body.end, body_end.start):
        out.append(source[position : tag.start])
        written = source[tag.start : tag.end]
        line = source.count("\n", 0, tag.start) + 1
        if tag.name:
            written = html_tag(written, tag, f"{where}, line {line}")
            for attribute in ("href", "src"):
                link = tag.attributes.get(attribute)
                if link is None or link.startswith(("#", "https://")):
                    continue
                file, _, fragment = link.partition("#")
                # Each file is on a page of its own or on the contents page, so a link to a file that is not one of the book's would point at nothing.
                if file not in links:
                    raise SiteError(
                        f"{where}, line {line}: <{tag.name}> links to {link}, which "
                        f"is not on the page or in the book"
                    )
                place = links[file]
                if fragment:
                    place = f"{place.partition('#')[0]}#{fragment}"
                written = with_attribute(written, attribute, place)
        elif not written.startswith("<!--"):
            raise SiteError(
                f"{where}, line {line}: {written[:40]!r} cannot be written as HTML"
            )
        out.append(written)
        position = tag.end
    out.append(source[position : body_end.start])
    content = "".join(out)

    heading = _inner(content, lambda t: TITLE in _types(t), where)
    if heading is None:
        heading = _inner(content, lambda t: bool(HEADING.fullmatch(t.name)), where)
    author = _inner(content, lambda t: AUTHOR in _types(t), where)

    lines = content.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    indented = "\n".join("\t" + line if line else line for line in lines)
    return Text(name, main, indented, language, plain(title_text), heading, author)


@dataclass(frozen=True)
class WebBook:
    """A book as the web edition writes it.

    - `book`: its manifest.
    - `path`: its directory under books/ on the site, author/title, such as h-g-wells/the-time-machine.
    - `texts`: its stories as HTML, in manifest order. Each is one page.
    - `matter`: its front and back matter as HTML, by name without .xhtml, with its endnotes when it has them. The titlepage gives the book's title and author, and the others are shown on the contents page, the endnotes before the back matter.
    - `cover`: the bytes of its cover, an SVG.
    - `stylesheet`: the bytes of its local.css, or None when it has none.
    - `pictures`: the bytes of the picture of each of its illustrations, by file name.
    """

    book: Book
    path: str
    texts: tuple[Text, ...]
    matter: Mapping[str, Text]
    cover: bytes
    stylesheet: bytes | None
    pictures: Mapping[str, bytes]

    @property
    def language(self) -> str:
        """The language of the text kept in Latin letters, which the book build gives each file's `<title>`."""
        return self.matter[TITLEPAGE].language

    @property
    def heading(self) -> str | None:
        """The book's title in Quikscript: the title heading of its titlepage, or None."""
        return self.matter[TITLEPAGE].heading

    @property
    def author(self) -> str | None:
        """The author's name in Quikscript, as its titlepage marks it, or None."""
        return self.matter[TITLEPAGE].author


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise SiteError(f"{path}: no such file; build the book with `make books`")
    return path.read_text(encoding="utf-8")


def _read_image(path: Path) -> bytes:
    if not path.is_file():
        raise SiteError(f"{path}: no such file; build the book with `make books`")
    return path.read_bytes()


def load_web_book(directory: Path) -> WebBook:
    """The book in `directory`, read from its book.toml, text/, images/ and local.css. Raises ManifestError for a manifest that is not valid, and SiteError for a missing text file, cover or picture, or a text file whose name cannot be a URL segment."""
    book = load_book(directory)
    stories = [source.stem for source in book.sources]
    for name in stories:
        if not SEGMENT.fullmatch(name):
            raise SiteError(
                f"{directory / TEXT / (name + '.xhtml')}: the file's name cannot be a "
                f"URL segment"
            )
    # Where each file of the text is shown, from a story's page and from the contents page: a story on its own page, the titlepage as the contents page's header, and the rest of the matter and the endnotes in sections whose ids are their names.
    shown_on_contents = MATTER + ((ENDNOTES,) if has_endnotes(book) else ())
    from_story = {f"{name}.xhtml": f"../{name}/" for name in stories}
    from_contents = {f"{name}.xhtml": f"{name}/" for name in stories}
    for name in shown_on_contents:
        place = "" if name == TITLEPAGE else f"#{name}"
        from_story[f"{name}.xhtml"] = f"../{place}"
        from_contents[f"{name}.xhtml"] = place or "#contents"
    # A story's page is one directory below the book's, as text/ is beside images/ in the book's directory, so a story's path to a picture is the picture's URL, with its cache-busting query added.
    pictures = {}
    for illustration in book.illustrations:
        data = _read_image(directory / IMAGES / illustration.file)
        pictures[illustration.file] = data
        src = f"../{IMAGES}/{illustration.file}"
        from_story[src] = src + version(data)

    texts = []
    for name in stories:
        path = directory / TEXT / f"{name}.xhtml"
        texts.append(html_text(_read_text(path), name, str(path), from_story))
    matter = {}
    for name in shown_on_contents:
        path = directory / TEXT / f"{name}.xhtml"
        matter[name] = html_text(_read_text(path), name, str(path), from_contents)
    stylesheet = directory / LOCAL_STYLESHEET
    return WebBook(
        book,
        book.path,
        tuple(texts),
        matter,
        _read_image(directory / IMAGES / COVER_NAME),
        stylesheet.read_bytes() if stylesheet.is_file() else None,
        pictures,
    )


def _template(templates: Path, name: str) -> str:
    path = templates / name
    if not path.is_file():
        raise SiteError(f"{path}: no such template")
    return path.read_text(encoding="utf-8")


def _stylesheets(hrefs: list[str]) -> str:
    return "\n".join(
        f'\t\t<link rel="stylesheet" href="{html.escape(href)}">' for href in hrefs
    )


def _title_entry(
    href: str, heading: str | None, title: str, latin: str, language: str
) -> str:
    """An item of a list of titles: the Quikscript title `heading` as a link, with the HTML `latin` under it in small type. Without a Quikscript title the link is the Latin `title`."""
    link = (
        f'<a href="{html.escape(href)}">{heading}</a>'
        if heading is not None
        else f'<a href="{html.escape(href)}" lang="{html.escape(language)}">{html.escape(title)}</a>'
    )
    return (
        f"\t\t\t\t\t<li>\n"
        f"\t\t\t\t\t\t{link}\n"
        f'\t\t\t\t\t\t<p class="latin" lang="{html.escape(language)}">{latin}</p>\n'
        f"\t\t\t\t\t</li>"
    )


@dataclass(frozen=True)
class Shared:
    """The site paths of the shared files, with their cache-busting queries, from books/."""

    core: str
    web: str
    gloss: str


def _text_page(
    template: str, web_book: WebBook, index: int, shared: Shared, local: str | None
) -> str:
    book = web_book.book
    text = web_book.texts[index]
    language = html.escape(text.language)
    up = "../" * (len(web_book.path.split("/")) + 1)
    hrefs = [up + shared.core, up + shared.web]
    if local is not None:
        hrefs.append("../" + local)
    title, book_title, author = (
        html.escape(s) for s in (text.title, book.title, book.author)
    )
    if text.title.casefold() == book.title.casefold():
        page_title = f"{title} by {author}"
        top = f'<a href="../"><cite>{book_title}</cite></a> by {author}'
    else:
        page_title = f"{title}, from {book_title} by {author}"
        top = f'<cite>{title}</cite>, from <a href="../"><cite>{book_title}</cite></a> by {author}'
    links = []
    if index > 0:
        previous = web_book.texts[index - 1]
        links.append(
            f'\t\t\t<a href="../{previous.name}/" rel="prev">← {html.escape(previous.title)}</a>'
        )
    links.append('\t\t\t<a href="../" class="contents">Contents</a>')
    if index + 1 < len(web_book.texts):
        following = web_book.texts[index + 1]
        links.append(
            f'\t\t\t<a href="../{following.name}/" rel="next">{html.escape(following.title)} →</a>'
        )
    return substitute(
        template,
        {
            "__QS_LANGUAGE__": language,
            "__QS_PAGE_TITLE__": page_title,
            "__QS_TITLE__": title,
            "__QS_AUTHOR__": author,
            "__QS_STYLESHEETS__": _stylesheets(hrefs),
            "__QS_GLOSS__": html.escape(up + shared.gloss),
            "__QS_TOP__": top,
            "__QS_LINKS__": "\n".join(links),
            "__QS_MAIN__": text.main,
            "__QS_CONTENT__": text.content,
        },
    )


def _cover(web_book: WebBook, src: str) -> str:
    """The cover's `<img>`, with its alt text in Latin letters. Its width and height are the SVG's viewBox's, so the browser keeps its place before it loads."""
    book = web_book.book
    alt = f"The cover of {book.title}, by {book.author}"
    size = ""
    found = VIEW_BOX.search(web_book.cover[:4096].decode("utf-8", "replace"))
    if found is not None:
        size = f' width="{found.group(1)}" height="{found.group(2)}"'
    return (
        f'\t\t\t<img class="cover" src="{html.escape(src)}" alt="{html.escape(alt)}" '
        f'lang="{html.escape(web_book.language)}"{size}>'
    )


def _contents_page(
    template: str,
    web_book: WebBook,
    shared: Shared,
    local: str | None,
    cover: str,
    epub: str,
) -> str:
    book = web_book.book
    language = html.escape(web_book.language)
    up = "../" * len(web_book.path.split("/"))
    hrefs = [up + shared.core, up + shared.web]
    if local is not None:
        hrefs.append(local)
    title, author = html.escape(book.title), html.escape(book.author)
    heading = web_book.heading
    lines = [
        f"\t\t\t\t<h1>{heading}</h1>"
        if heading is not None
        else f'\t\t\t\t<h1 lang="{language}">{title}</h1>'
    ]
    if web_book.author is not None:
        lines.append(f'\t\t\t\t<p class="author">{web_book.author}</p>')
    lines.append(
        f'\t\t\t\t<p class="latin" lang="{language}"><cite>{title}</cite> by {author}</p>'
    )
    lines.append(
        f'\t\t\t\t<p class="latin" lang="{language}"><a href="{html.escape(epub)}" '
        f'type="application/epub+zip">EPUB edition</a></p>'
    )
    entries = [
        _title_entry(
            f"{text.name}/",
            text.heading,
            text.title,
            html.escape(text.title),
            web_book.language,
        )
        for text in web_book.texts
    ]
    return substitute(
        template,
        {
            "__QS_LANGUAGE__": language,
            "__QS_TITLE__": title,
            "__QS_AUTHOR__": author,
            "__QS_STYLESHEETS__": _stylesheets(hrefs),
            "__QS_GLOSS__": html.escape(up + shared.gloss),
            "__QS_COVER__": _cover(web_book, cover),
            "__QS_HEADING__": "\n".join(lines),
            "__QS_FRONT__": "\n".join(
                web_book.matter[name].content
                for name in FRONT_MATTER
                if name != TITLEPAGE
            ),
            "__QS_PAGES__": "\n".join(entries),
            "__QS_BACK__": "\n".join(
                web_book.matter[name].content
                for name in (ENDNOTES, *BACK_MATTER)
                if name in web_book.matter
            ),
            "__QS_INDEX__": up,
        },
    )


def build_site(books: Path, root: Path) -> dict[str, bytes]:
    """Every file of the web edition of the books in `books`, by its path under books/ on the site, in path order. `root` is the repository, which holds the vendored fonts.

    Each book's EPUB is written beside its contents page (qslex.books.epub.build_epub).

    Raises SiteError, ManifestError, qslex.books.epub.EpubError or qslex.desk.PageError, each with a message that names the file at fault, when there are no books, a book or template cannot be read, two books would have the same URL, a font does not match its recorded SHA-256, or a book's EPUB cannot be made or does not match its record of the book's revision.
    """
    names = discover(books)
    if not names:
        raise SiteError(f"{books}: no books")
    templates = books / TEMPLATES
    files: dict[str, bytes] = {}

    placeholders: dict[str, str] = {}
    for key in WEB_FONTS:
        data = asset(FONT_DIR / FONTS[key], root)
        files[f"{ASSETS}/{FONT_FOLDER}/{FONTS[key]}"] = data
        placeholders[f"__QS_FONT_{key}__"] = (
            f"{FONT_FOLDER}/{FONTS[key]}{version(data)}"
        )
    # The OFL asks for the license to go with the fonts.
    files[f"{ASSETS}/{FONT_FOLDER}/{FONT_LICENSE}"] = (
        root / FONT_DIR / FONT_LICENSE
    ).read_bytes()

    urls: dict[str, str] = {}
    for name in SHARED:
        written = _template(templates, name)
        if name == "web.css":
            written = substitute(written, placeholders)
        data = written.encode("utf-8")
        files[f"{ASSETS}/{name}"] = data
        urls[name] = f"{ASSETS}/{name}{version(data)}"
    shared = Shared(urls["core.css"], urls["web.css"], urls["gloss.js"])

    web_books = [load_web_book(books / name) for name in names]
    paths: dict[str, Book] = {}
    for web_book in web_books:
        if web_book.path.split("/")[0] == ASSETS:
            raise SiteError(
                f"{web_book.book.directory / 'book.toml'}: the author's URL segment "
                f"{ASSETS} is the directory of the shared files"
            )
        if web_book.path in paths:
            raise SiteError(
                f"{paths[web_book.path].directory} and {web_book.book.directory} "
                f"would both be written to books/{web_book.path}/"
            )
        paths[web_book.path] = web_book.book

    text_template = _template(templates, TEXT_TEMPLATE)
    contents_template = _template(templates, CONTENTS_TEMPLATE)
    for web_book in web_books:
        local = None
        if web_book.stylesheet is not None:
            files[f"{web_book.path}/{LOCAL_STYLESHEET}"] = web_book.stylesheet
            local = LOCAL_STYLESHEET + version(web_book.stylesheet)
        files[f"{web_book.path}/{COVER_NAME}"] = web_book.cover
        cover = COVER_NAME + version(web_book.cover)
        for name, data in web_book.pictures.items():
            files[f"{web_book.path}/{IMAGES}/{name}"] = data
        epub = file_name(web_book.book)
        files[f"{web_book.path}/{epub}"] = build_epub(web_book.book, books, root)
        contents = _contents_page(
            contents_template, web_book, shared, local, cover, epub
        )
        files[f"{web_book.path}/{INDEX}"] = contents.encode("utf-8")
        for index, text in enumerate(web_book.texts):
            page = _text_page(text_template, web_book, index, shared, local)
            files[f"{web_book.path}/{text.name}/{INDEX}"] = page.encode("utf-8")

    entries = []
    for web_book in web_books:
        book = web_book.book
        latin = f"<cite>{html.escape(book.title)}</cite> by {html.escape(book.author)}"
        entries.append(
            _title_entry(
                f"{web_book.path}/",
                web_book.heading,
                book.title,
                latin,
                web_book.language,
            )
        )
    index_page = substitute(
        _template(templates, INDEX_TEMPLATE),
        {
            "__QS_STYLESHEETS__": _stylesheets([shared.core, shared.web]),
            "__QS_BOOKS__": "\n".join(entries),
        },
    )
    files[INDEX] = index_page.encode("utf-8")
    return dict(sorted(files.items()))


def main(argv: list[str] | None = None) -> int:
    """Run `python -m qslex.books site` with `argv`, the arguments after `site`, and return the exit status: 0 when the site is written, and 2 when it cannot be built."""
    parser = argparse.ArgumentParser(
        prog="python -m qslex.books site",
        description=(
            "Write the web edition of the books: DIR/books/index.html, a contents "
            "page for each book at DIR/books/<author>/<title>/index.html with a "
            "page for each of its text files and the book's EPUB under it, and the "
            "files they share under DIR/books/assets/"
        ),
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        metavar="DIR",
        help="the directory to write books/ in; DIR/books must not exist yet",
    )
    parser.add_argument(
        "--books-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="the directory that holds the books and templates/ (default: books/ in the repository)",
    )
    args = parser.parse_args(argv)

    root = repo_root()
    books = args.books_dir if args.books_dir is not None else root / BOOKS
    target = args.out / BOOKS
    # Writing into an existing directory could leave a removed book's files in the deploy, or write into the repository's own books/.
    if target.exists():
        print(f"{target} already exists; remove it or give another --out")
        return NOT_BUILT
    try:
        files = build_site(books, root)
    except (SiteError, ManifestError, EpubError, PageError) as error:
        print(f"the site cannot be built: {error}")
        return NOT_BUILT
    for name, data in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    pages = sum(1 for name in files if name.endswith(INDEX))
    print(f"wrote {target}: {pages} page(s) and {len(files) - pages} other file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
