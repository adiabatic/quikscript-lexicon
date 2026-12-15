"""The book build (qslex.books), against a fake upstream collection and fake books written under tmp_path, with fake templates for the front and back matter. Nothing here reads books/ in the repository, except the test that fills in the repository's own templates."""

import ast
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

pytest.importorskip("spacy")

from test_books_site import PNG  # noqa: E402

import qslex.books  # noqa: E402
from qslex.books import cli, epub  # noqa: E402
from qslex.books.build import SENIOR, BookError, build_book, keep_latin  # noqa: E402
from qslex.books.manifest import TEXT, ManifestError, load_book  # noqa: E402
from qslex.books.markup import latin_letters, transform  # noqa: E402
from qslex.books.matter import (  # noqa: E402
    MatterError,
    colophon_credits,
    edition_identifier,
    fill,
    values,
)
from qslex.books.second import SKIP  # noqa: E402
from qslex.fixups import FILES, Kind  # noqa: E402
from qslex.latin2qs import Transliterator  # noqa: E402
from qslex.letters import parse, render_qs  # noqa: E402
from qslex.readlex import repo_root  # noqa: E402

from tsv import write_tsv  # noqa: E402

UPSTREAM = "a-author_stories"
BOOK = "a-author_the-cat"
SOURCE = "src/epub/text/stories.xhtml"
OUTPUT = "stories.xhtml"
EDITION = "https://standardebooks.org/ebooks/a-author/stories"

# The dates every fake manifest has. A test that revises a book writes a later revised.
DATES = "released = 2026-01-02\nrevised = 2026-01-02T03:04:05Z\n"

# The rest of a valid manifest, for the tests of its errors.
BASE = 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n'
SOURCE_TABLE = '[[source]]\nfile = "a.xhtml"\n'

HEAD = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/, se: https://standardebooks.org/vocab/1.0" xml:lang="en-US">
\t<head>
\t\t<title>The Cat</title>
\t\t<link href="../css/core.css" rel="stylesheet" type="text/css"/>
\t</head>
\t<body epub:type="bodymatter z3998:fiction">
"""

# The first paragraph of the story is on this line of the upstream file that `collection()` writes.
FIRST_LINE = 21


def collection(*paragraphs: str) -> str:
    """A collection file in Standard Ebooks' markup: another story, then the cat story, whose chapter holds `paragraphs`, one per line."""
    return (
        HEAD
        + '\t\t<article id="the-dog" epub:type="se:short-story">\n'
        + '\t\t\t<h2 epub:type="title">The Dog</h2>\n'
        + "\t\t\t<p>The dog barked.</p>\n"
        + "\t\t</article>\n"
        + '\t\t<article id="the-cat" epub:type="se:short-story">\n'
        + "\t\t\t<header>\n"
        + '\t\t\t\t<h2 epub:type="title">The Cat</h2>\n'
        + "\t\t\t</header>\n"
        + '\t\t\t<section id="the-mat" epub:type="chapter">\n'
        + "\t\t\t\t<hgroup>\n"
        + '\t\t\t\t\t<h3 epub:type="z3998:ordinal z3998:roman">I</h3>\n'
        + '\t\t\t\t\t<p epub:type="title">The Mat</p>\n'
        + "\t\t\t\t</hgroup>\n"
        + "".join(f"\t\t\t\t{p}\n" for p in paragraphs)
        + "\t\t\t</section>\n"
        + "\t\t</article>\n"
        + "\t</body>\n"
        + "</html>\n"
    )


def extracted(*paragraphs: str) -> str:
    """What the build makes of `collection(*paragraphs)` before its words are converted."""
    return (
        HEAD.replace('xml:lang="en-US">', 'xml:lang="en-Qaas">').replace(
            "<title>", '<title xml:lang="en-US">'
        )
        + "\t\t<header>\n"
        + '\t\t\t<h1 epub:type="title">The Cat</h1>\n'
        + "\t\t</header>\n"
        + '\t\t<section id="the-mat" epub:type="chapter">\n'
        + "\t\t\t<hgroup>\n"
        + '\t\t\t\t<h2 epub:type="z3998:ordinal z3998:roman">I</h2>\n'
        + '\t\t\t\t<p epub:type="title">The Mat</p>\n'
        + "\t\t\t</hgroup>\n"
        + "".join(f"\t\t\t{p}\n" for p in paragraphs)
        + "\t\t</section>\n"
        + "\t</body>\n"
        + "</html>\n"
    )


SPAN = re.compile(r'<span title="([^"]*)">[^<]*</span>')


def unglossed(output: str) -> str:
    """`output` with each gloss span replaced by its title, which gives back the Latin text of every glossed word."""
    return SPAN.sub(lambda m: m.group(1), output)


# Standard Ebooks' colophon, in the form the build reads the credits from.
UPSTREAM_COLOPHON = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/, se: https://standardebooks.org/vocab/1.0" xml:lang="en-US">
\t<head>
\t\t<title>Colophon</title>
\t</head>
\t<body epub:type="backmatter">
\t\t<section id="colophon" epub:type="colophon">
\t\t\t<p><i epub:type="se:name.publication.book">Stories</i><br/>
\t\t\twas written by<br/>
\t\t\tA. Author.</p>
\t\t\t<p>This ebook was produced for<br/>
\t\t\t<a href="https://standardebooks.org/">Standard Ebooks</a><br/>
\t\t\tby<br/>
\t\t\t<a href="https://example.com/">Ann Smith</a> and <b epub:type="z3998:personal-name">Bob Jones</b>,<br/>
\t\t\tand is based on a transcription produced in <time>2001</time> by<br/>
\t\t\t<b epub:type="z3998:personal-name">Carl Brown</b> for<br/>
\t\t\t<a href="https://www.gutenberg.org/ebooks/1">Project Gutenberg</a>.</p>
\t\t\t<p>The cover page is adapted from<br/>
\t\t\t<i epub:type="se:name.visual-art.painting">The Red Cat</i>,<br/>
\t\t\ta painting completed in <time>1900</time> by<br/>
\t\t\t<a href="https://example.com/painter">Dora Grey</a>.<br/>
\t\t\tThe cover and title pages feature the<br/>
\t\t\t<b epub:type="se:name.visual-art.typeface">League Spartan</b><br/>
\t\t\ttypeface created in <time>2014</time> by<br/>
\t\t\t<a href="https://www.theleagueofmoveabletype.com/">The League of Moveable Type</a>.</p>
\t\t</section>
\t</body>
</html>
"""

COVER = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 21"><image href="data:image/png;base64,AA=="/></svg>\n'

MATTER_HEAD = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/, se: https://standardebooks.org/vocab/1.0" xml:lang="en-US">
\t<head>
\t\t<title>{title}</title>
\t</head>
"""

# Fake templates for the front and back matter, which use every placeholder. The colophon's comment stands on lines of its own, so the build removes it.
TEMPLATES = {
    "titlepage": MATTER_HEAD.format(title="Titlepage")
    + """\t<body epub:type="frontmatter">
\t\t<section id="titlepage" epub:type="titlepage">
\t\t\t<h1 epub:type="title">__QS_TITLE__</h1>
\t\t\t<p>By <b epub:type="z3998:author z3998:personal-name">__QS_AUTHOR__</b>.</p>
\t\t</section>
\t</body>
</html>
""",
    "imprint": MATTER_HEAD.format(title="Imprint")
    + """\t<body epub:type="frontmatter">
\t\t<section id="imprint" epub:type="imprint">
\t\t\t<p translate="no" xml:lang="en-US">Kept in Latin letters.</p>
\t\t\t<p>The <a href="__QS_EDITION_URL__">edition</a> is free; see the <a href="uncopyright.xhtml">notes</a>.</p>
\t\t</section>
\t</body>
</html>
""",
    "colophon": MATTER_HEAD.format(title="Colophon")
    + """\t<body epub:type="backmatter">
\t\t<!-- A note for the template's editor,
\t\t     on two lines. -->
\t\t<section id="colophon" epub:type="colophon">
\t\t\t<p><i>__QS_TITLE__</i> is __QS_DESCRIPTION__ by __QS_AUTHOR__.</p>
\t\t\t<p>It was made by __QS_PRODUCERS__, and is based on __QS_SOURCES__.</p>
\t\t\t<p>The cover is from __QS_PAINTING__, a painting completed in __QS_YEAR__ by __QS_ARTIST__.</p>
\t\t</section>
\t</body>
</html>
""",
    "uncopyright": MATTER_HEAD.format(title="Uncopyright")
    + """\t<body epub:type="backmatter">
\t\t<section id="uncopyright" epub:type="copyright-page">
\t\t\t<p>The text is free.</p>
\t\t</section>
\t</body>
</html>
""",
}

MATTER_FILES = [f"{name}.xhtml" for name in TEMPLATES]


def write_upstream(books: Path, files: dict[str, str]) -> None:
    """Write the upstream repository with the text files `files`, by path, and the content.opf, colophon and cover the build reads."""
    upstream = books / "upstream" / UPSTREAM
    for name, text in files.items():
        (upstream / name).parent.mkdir(parents=True, exist_ok=True)
        (upstream / name).write_text(text, encoding="utf-8")
    (upstream / "src/epub/content.opf").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="3.0">\n'
        '\t<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'\t\t<dc:identifier id="uid">{EDITION}</dc:identifier>\n'
        "\t</metadata>\n"
        "</package>\n",
        encoding="utf-8",
    )
    (upstream / "src/epub/text/colophon.xhtml").write_text(
        UPSTREAM_COLOPHON, encoding="utf-8"
    )
    (upstream / "src/epub/images").mkdir(parents=True, exist_ok=True)
    (upstream / "src/epub/images/cover.svg").write_bytes(COVER)
    templates = books / "templates" / "matter"
    templates.mkdir(parents=True, exist_ok=True)
    for name, text in TEMPLATES.items():
        (templates / f"{name}.xhtml").write_text(text, encoding="utf-8")
    # The build records the digest of each book's EPUB, which is made with the repository's stylesheet and EPUB templates.
    repository = repo_root() / "books" / "templates"
    shutil.copy(repository / "core.css", books / "templates" / "core.css")
    shutil.copytree(
        repository / "epub", books / "templates" / "epub", dirs_exist_ok=True
    )


def tier(directory: Path, **files: list[list[str]]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for kind, rows in files.items():
        name, header = FILES[Kind(kind)]
        write_tsv(directory / name, list(header), rows)


def layout(
    tmp_path: Path,
    *paragraphs: str,
    convert: str = '["x-chthonic"]',
    book: dict[str, list[list[str]]] | None = None,
    shared: dict[str, list[list[str]]] | None = None,
) -> Path:
    """Write a books directory with one upstream collection and one book of its cat story, and return it."""
    books = tmp_path / "books"
    write_upstream(books, {SOURCE: collection(*paragraphs)})
    directory = books / BOOK
    directory.mkdir()
    (directory / "book.toml").write_text(
        f'title = "The Cat"\n'
        f'author = "A. Author"\n'
        f'upstream = "{UPSTREAM}"\n'
        f'edition-url = "{EDITION}"\n'
        f'description = "a story"\n'
        f"{DATES}"
        f"convert-languages = {convert}\n"
        f"\n"
        f"[[source]]\n"
        f'file = "{SOURCE}"\n'
        f'extract = "the-cat"\n',
        encoding="utf-8",
    )
    if book:
        tier(directory / "fixups", **book)
    if shared:
        tier(books / "fixups", **shared)
    return books


def qs(names: str) -> str:
    return render_qs(parse(names))


@pytest.fixture(scope="module")
def t() -> Transliterator:
    return Transliterator()


@pytest.fixture
def shared_spacy(t: Transliterator, monkeypatch: pytest.MonkeyPatch) -> None:
    # main() builds its own Transliterator, and loading spaCy again for each test is slow. The tests here pass SKIP to main(), which builds without the second readings of the check of doubtful words: loading the transformer model takes seconds, and tests/test_books_decisions.py tests the check.
    monkeypatch.setattr(cli, "Transliterator", lambda lexicon: t)


def output(books: Path) -> str:
    return (books / BOOK / "text" / OUTPUT).read_text(encoding="utf-8")


def built(t: Transliterator, books: Path) -> str:
    """The text of the book's one file, built in memory."""
    result = build_book(load_book(books / BOOK), t, books)
    return result.files[OUTPUT]


# --- the transformation -------------------------------------------------------


def test_the_story_is_extracted_with_its_headings_promoted(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The cat sat on the mat.</p>")
    out = built(t, books)
    assert unglossed(out) == extracted("<p>The cat sat on the mat.</p>")
    assert "The Dog" not in unglossed(out)
    assert "<article" not in out


def test_the_transformation_keeps_everything_else_as_written() -> None:
    source = collection("<p>The cat sat.</p>")
    document = transform(source, "the-cat")
    assert document.text == extracted("<p>The cat sat.</p>")
    # Without an id to extract, only the language attributes change.
    whole = transform(source, None)
    assert whole.text == source.replace(
        'xml:lang="en-US">', 'xml:lang="en-Qaas">'
    ).replace("<title>", '<title xml:lang="en-US">')


def test_lines_map_back_to_the_upstream_file() -> None:
    document = transform(collection("<p>One.</p>", "<p>Two.</p>"), "the-cat")
    lines = document.text.splitlines()
    assert lines.index("\t\t\t<p>Two.</p>") + 1 == 17
    assert document.lines(17) == FIRST_LINE + 1
    assert document.lines(4) == 4


def test_language_attributes(t: Transliterator, tmp_path: Path) -> None:
    out = built(t, layout(tmp_path, "<p>The cat sat.</p>"))
    root = ET.fromstring(out.encode("utf-8"))
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    assert root.get(xml_lang) == "en-Qaas"
    title = root.find(
        "{http://www.w3.org/1999/xhtml}head/{http://www.w3.org/1999/xhtml}title"
    )
    assert title is not None
    assert title.get(xml_lang) == "en-US"
    assert title.text == "The Cat"


def test_roman_numerals_and_other_languages_are_kept(
    t: Transliterator, tmp_path: Path
) -> None:
    paragraph = (
        '<p>The <i xml:lang="fr">chat</i> and the <i xml:lang="kl">tornasuk</i>.</p>'
    )
    out = built(t, layout(tmp_path, paragraph))
    assert '<h2 epub:type="z3998:ordinal z3998:roman">I</h2>' in out
    assert '<i xml:lang="fr">chat</i>' in out
    assert '<i xml:lang="kl">tornasuk</i>' in out


def test_a_language_the_manifest_lists_is_converted(
    t: Transliterator, tmp_path: Path
) -> None:
    paragraph = '<p>They chanted <i xml:lang="x-chthonic">fhtagn</i> at <i xml:lang="kl">tornasuk</i>.</p>'
    spelling = "·Fee·Tea·Ah·Gay·No"
    books = layout(tmp_path, paragraph, book={"spelling": [["fhtagn", spelling, ""]]})
    out = built(t, books)
    assert (
        f'<i xml:lang="x-chthonic"><span title="fhtagn">{qs(spelling)}</span></i>'
        in out
    )
    assert '<i xml:lang="kl">tornasuk</i>' in out


def test_keep_latin_decisions() -> None:
    keep = keep_latin(frozenset({"x-chthonic"}))
    assert keep("h2", {"epub:type": "z3998:ordinal z3998:roman"}) is True
    assert keep("a", {"translate": "no", "xml:lang": "en-US"}) is True
    assert keep("a", {"translate": "yes"}) is None
    assert keep("i", {"xml:lang": "X-Chthonic"}) is False
    assert keep("i", {"xml:lang": "kl"}) is True
    assert keep("html", {"xml:lang": "en-Qaas"}) is False
    assert keep("p", {}) is None


# --- gloss spans --------------------------------------------------------------


def test_each_word_is_glossed_and_nothing_else(
    t: Transliterator, tmp_path: Path
) -> None:
    out = built(t, layout(tmp_path, "<p>The cat sat, and the mat—“yes”—was red.</p>"))
    paragraph = out.splitlines()[-4]
    assert (
        unglossed(paragraph) == "\t\t\t<p>The cat sat, and the mat—“yes”—was red.</p>"
    )
    titles = SPAN.findall(paragraph)
    assert titles == ["The", "cat", "sat", "and", "the", "mat", "yes", "was", "red"]
    assert all(
        not re.search("[A-Za-z]", m) for m in re.findall(r">([^<]*)</span>", paragraph)
    )


def test_gloss_titles_are_escaped_and_decoded(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>The caf&#233; and AT&amp;T.</p>",
        book={"spelling": [["at&t", "·Eight·Tea·Ah·Tea", ""]]},
    )
    out = built(t, books)
    assert '<span title="café">' in out
    # The namer dot of an initialism is inside the span.
    assert f'<span title="AT&amp;T">·{qs("·Eight·Tea·Ah·Tea")}</span>' in out
    ET.fromstring(out.encode("utf-8"))


def test_a_word_inside_abbr_is_glossed_inside_it(
    t: Transliterator, tmp_path: Path
) -> None:
    out = built(t, layout(tmp_path, "<p>The cat saw <abbr>Mr.</abbr> Smith.</p>"))
    assert re.search(
        r'<abbr><span title="Mr\.">[^<]+</span></abbr> <span title="Smith">', out
    )


def test_compounds_clitics_and_phrases(t: Transliterator, tmp_path: Path) -> None:
    out = built(
        t,
        layout(
            tmp_path,
            "<p>A dog-cat, a bas-relief, the cat’s mat, and a&#160;little cat.</p>",
        ),
    )
    # A compound the lexicon lacks is split by the tokenizer and glossed as one word, as one the lexicon has is.
    assert re.search(r'<span title="dog-cat">[^<-]+-[^<-]+</span>,', out)
    assert re.search(r'<span title="bas-relief">[^<-]+-[^<-]+</span>,', out)
    assert re.search(r'<span title="cat’s">[^<]+</span> <span title="mat">', out)
    # A lexicon phrase gets one span for each word, and the input between them is copied outside the spans.
    assert re.search(
        r'<span title="a">[^<]+</span>&#160;<span title="little">[^<]+</span> <span title="cat">',
        out,
    )


def test_the_output_is_well_formed(t: Transliterator, tmp_path: Path) -> None:
    out = built(
        t,
        layout(
            tmp_path,
            "<p>The <em>cat</em> sat on <abbr>Mr.</abbr> Smith’s mat.</p>",
            '<blockquote epub:type="z3998:verse">\n\t\t\t\t\t<p>\n\t\t\t\t\t\t<span>The cat,</span>\n\t\t\t\t\t\t<br/>\n\t\t\t\t\t\t<span>the mat.</span>\n\t\t\t\t\t</p>\n\t\t\t\t</blockquote>',
        ),
    )
    ET.fromstring(out.encode("utf-8"))
    assert "⚠️" not in out and "✢" not in out and "⬌" not in out


# --- the checks ---------------------------------------------------------------


def test_unresolved_words_are_grouped_and_fail_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(
        tmp_path, "<p>The xyzzy saw the Xyzzy.</p>", "<p>A xyzzy sat on the mat.</p>"
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    source = books / "upstream" / UPSTREAM / SOURCE
    assert f"FAILED: {BOOK}" in out
    assert "1 unresolved words (3 occurrences); resolve them with fix-ups:" in out
    assert f"    {source}\n" in out
    assert re.search(
        rf"unmatched “xyzzy” ×3, lines {FIRST_LINE}, {FIRST_LINE + 1}: “The xyzzy saw the Xyzzy\.”",
        out,
    )
    assert not (books / BOOK / "text").exists()


def test_an_unused_book_rule_fails_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>", book={"name": [["zork", ""]]})
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert "1 book-tier fix-up rules decided nothing in any file of the book" in out
    assert f"{books / BOOK / 'fixups' / 'names.tsv'}:2: unused name “zork”" in out
    assert not (books / BOOK / "text").exists()


def test_moved_markup_fails_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p><b>T</b>he cat sat.</p>")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    source = books / "upstream" / UPSTREAM / SOURCE
    assert (
        f"{source}:{FIRST_LINE}: the markup '</b>' inside “The” was moved after the word"
        in out
    )


def test_latin_letters_outside_kept_elements_fail_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The converter copies the content of <style> unchanged, so its letters reach the output.
    books = layout(tmp_path, "<p>The cat sat.</p>", "<style>p { color: red }</style>")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    source = books / "upstream" / UPSTREAM / SOURCE
    assert (
        "1 lines with Latin letters outside the elements kept in Latin letters:" in out
    )
    assert f"{source}:{FIRST_LINE + 1}: Latin letters in “p {{ color: red }}”" in out


def test_latin_letters_skips_kept_text_attributes_and_markup() -> None:
    keep = keep_latin(frozenset())
    text = (
        '<html xml:lang="en-Qaas"><head><title>Title</title></head><body>'
        '<p title="Latin"><!-- note --><i xml:lang="fr">chat</i>  &#97;b</p>'
        "</body></html>"
    )
    found = latin_letters(text, keep)
    assert [text[i] for i in found] == ["&", "b"]
    assert latin_letters(text, keep, [(found[0], found[1] + 1)]) == []


def test_unused_collection_rules_fail_only_when_every_book_is_built(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(
        tmp_path,
        "<p>The xyzzy sat.</p>",
        shared={
            "spelling": [["xyzzy", "·Eat·Zoo·Ye", ""]],
            "name": [["zork", ""]],
        },
    )
    assert cli.main([SKIP, "--books-dir", str(books), BOOK]) == 0
    out = capsys.readouterr().out
    assert "1 of 2 in the collection tier" in out
    assert "used by at least one book" not in out
    assert "unused name" not in out
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert "collection tier: 1 of 2 fix-up rules used by at least one book" in out
    assert "FAILED: 1 collection-tier fix-up rules decided nothing in any book" in out
    assert f"{books / 'fixups' / 'names.tsv'}:2: unused name “zork”" in out
    assert "spellings.tsv" not in out


def test_a_successful_build_writes_the_text_and_a_summary(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paragraph = '<p>The cat chanted <i xml:lang="x-chthonic">fhtagn</i>.</p>'
    books = layout(tmp_path, paragraph, book={"spelling": [["xyzzy", "·Eat", ""]]})
    # A word of a converted language is decided in its story's tier (the check “foreign”).
    story_tier(books, "stories", spelling=[["fhtagn", "·Fee·Tea·Ah·Gay·No", ""]])
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    assert "unused spelling “xyzzy”" in capsys.readouterr().out
    (books / BOOK / "fixups" / "spellings.tsv").unlink()
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    out = capsys.readouterr().out
    assert f"wrote {books / BOOK / 'text' / OUTPUT}" in out
    # 8 words of the story, and 53 of the front and back matter.
    assert (
        f"{BOOK}: 61 words in Quikscript; fix-up rules used: "
        f"0 of 0 in the collection tier, 0 of 0 in the book tier, "
        f"1 of 1 in the story tiers"
    ) in out
    assert "collection tier: 0 of 0 fix-up rules used by at least one book" in out
    assert unglossed(output(books)) == extracted(paragraph)


# --- drafting, --check and determinism ---------------------------------------


def test_draft_writes_the_marked_text_and_still_fails(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The xyzzy sat.</p>")
    assert cli.main([SKIP, "--books-dir", str(books), "--draft"]) == 1
    out = capsys.readouterr().out
    assert "(draft, with proofreading marks)" in out
    assert "xyzzy✢" in output(books)


def test_check_reports_a_stale_file_and_writes_nothing(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    text = books / BOOK / "text"

    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 1
    out = capsys.readouterr().out
    assert f"{text / OUTPUT} is missing" in out
    assert f"{books / BOOK / 'images' / 'cover.svg'} is missing" in out
    assert f"{books / BOOK / 'revision.toml'} is missing" in out
    # The story, the four files of the front and back matter, the decisions file of each of the five, the cover, and the record of the EPUB's revision.
    assert "FAILED: 12 file(s) out of date; run `make books`" in out
    assert not text.exists()
    assert not (books / BOOK / "revision.toml").exists()

    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 0
    assert "OK: 12 file(s) of 1 book(s) match a fresh build" in capsys.readouterr().out

    stale = output(books).replace("</p>", "</p> ", 1)
    (text / OUTPUT).write_text(stale, encoding="utf-8")
    (text / "old.xhtml").write_text("old", encoding="utf-8")
    before = sorted(p.name for p in text.iterdir())
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 1
    out = capsys.readouterr().out
    assert f"{text / OUTPUT} differs from a fresh build" in out
    assert f"{text / 'old.xhtml'} is not produced by the build" in out
    assert output(books) == stale
    assert sorted(p.name for p in text.iterdir()) == before

    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert not (text / "old.xhtml").exists()


# --- the record of the EPUB's revision ------------------------------------------


def set_revised(books: Path, revised: str) -> None:
    manifest = books / BOOK / "book.toml"
    manifest.write_text(
        re.sub(
            r"^revised = .*$",
            f"revised = {revised}",
            manifest.read_text(encoding="utf-8"),
            flags=re.M,
        ),
        encoding="utf-8",
    )


def change_story(books: Path) -> None:
    """Change a word of the upstream story, which changes the book's text and so its EPUB."""
    source = books / "upstream" / UPSTREAM / SOURCE
    source.write_text(
        source.read_text(encoding="utf-8").replace("The cat sat.", "The cat ran."),
        encoding="utf-8",
    )


def recorded(books: Path) -> epub.Record | None:
    return epub.read_record(books / BOOK / "revision.toml")


def test_the_record_holds_the_revision_and_the_epubs_digest(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert f"wrote {books / BOOK / 'revision.toml'}" in capsys.readouterr().out
    book = load_book(books / BOOK)
    texts, images = epub.committed(book)
    record = recorded(books)
    assert record == epub.Record(
        datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        epub.contents(book, texts, images, books, repo_root()),
    )
    written = (books / BOOK / "revision.toml").read_bytes()
    assert b"revised = 2026-01-02T03:04:05Z\n" in written

    # Nothing changed, so the record is the same.
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert (books / BOOK / "revision.toml").read_bytes() == written


def test_a_changed_epub_without_a_later_revision_fails_and_writes_nothing(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    capsys.readouterr()
    record = (books / BOOK / "revision.toml").read_bytes()
    text = output(books)

    change_story(books)
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert f"FAILED: {BOOK}" in out
    assert (
        f"the EPUB has changed since the revision recorded in "
        f"{books / BOOK / 'revision.toml'}, 2026-01-02T03:04:05Z; set revised in "
        f"{books / BOOK / 'book.toml'} to the date and time of this revision, which "
        f"is later"
    ) in out
    assert output(books) == text
    assert (books / BOOK / "revision.toml").read_bytes() == record

    # A draft is written for the contributor to read, but the record is not.
    assert cli.main([SKIP, "--books-dir", str(books), "--draft"]) == 1
    assert output(books) != text
    assert (books / BOOK / "revision.toml").read_bytes() == record


def test_a_change_to_the_epub_alone_needs_a_later_revision(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    stylesheet = books / "templates" / "epub" / "epub.css"
    stylesheet.write_text(
        stylesheet.read_text(encoding="utf-8") + "\np{\n\tmargin: 0;\n}\n",
        encoding="utf-8",
    )
    capsys.readouterr()
    # The text is the same, so only the record is out of date.
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 1
    out = capsys.readouterr().out
    assert f"{books / BOOK / 'revision.toml'} differs from a fresh build" in out
    assert "FAILED: 1 file(s) out of date" in out
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    assert "the EPUB has changed since the revision" in capsys.readouterr().out


def test_a_later_revision_rewrites_the_record(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    before = recorded(books)
    change_story(books)
    set_revised(books, "2026-01-02T03:04:06Z")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    after = recorded(books)
    assert before is not None and after is not None
    assert after.revised == datetime(2026, 1, 2, 3, 4, 6, tzinfo=UTC)
    assert after.contents != before.contents
    assert "ran" in unglossed(output(books))
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 0

    # A later revision with nothing else changed is recorded too.
    set_revised(books, "2026-02-01T00:00:00Z")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    latest = recorded(books)
    assert latest == epub.Record(datetime(2026, 2, 1, tzinfo=UTC), after.contents)


def test_a_revision_earlier_than_the_record_fails(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    set_revised(books, "2026-03-01T00:00:00Z")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    capsys.readouterr()
    set_revised(books, "2026-02-01T00:00:00Z")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    assert (
        f"revised in {books / BOOK / 'book.toml'}, 2026-02-01T00:00:00Z, is earlier "
        f"than the revision recorded in {books / BOOK / 'revision.toml'}, "
        f"2026-03-01T00:00:00Z"
    ) in capsys.readouterr().out


def test_check_fails_when_the_record_does_not_match(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    # A new revision in book.toml that `make books` has not recorded yet.
    set_revised(books, "2026-01-03T00:00:00Z")
    capsys.readouterr()
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 1
    out = capsys.readouterr().out
    assert f"{books / BOOK / 'revision.toml'} differs from a fresh build" in out
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 0

    (books / BOOK / "revision.toml").write_text("revised = 1\n", encoding="utf-8")
    capsys.readouterr()
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 1
    assert f"{books / BOOK / 'revision.toml'} differs from a fresh build" in (
        capsys.readouterr().out
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 2
    assert "not a revision record as `make books` writes it" in (
        capsys.readouterr().out
    )


def test_two_builds_give_the_same_bytes(t: Transliterator, tmp_path: Path) -> None:
    books = layout(tmp_path, "<p>The cat sat on <abbr>Mr.</abbr> Smith’s mat.</p>")
    assert built(t, books) == built(t, books)


def test_the_output_does_not_depend_on_the_hash_seed(tmp_path: Path) -> None:
    books = layout(
        tmp_path, "<p>The cat sat on <abbr>Mr.</abbr> Smith’s mat in Rome.</p>"
    )
    written = []
    for seed in ("0", "1"):
        out = tmp_path / f"out-{seed}"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "qslex.books",
                "--books-dir",
                str(books),
                "--out",
                str(out),
            ],
            check=True,
            capture_output=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
        written.append(
            (
                (out / BOOK / "text" / OUTPUT).read_bytes(),
                (out / BOOK / "decisions" / "stories.tsv").read_bytes(),
            )
        )
    assert written[0] == written[1]
    # The decisions file has rows to compare: the dot of Rome rests on the entity recognizer, and the build ran the second readings.
    assert b"dot-entity" in written[0][1]


# --- errors -------------------------------------------------------------------


def test_an_upstream_that_is_not_checked_out_names_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    upstream = books / "upstream" / UPSTREAM
    for path in sorted(upstream.rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()

    def no_spacy(lexicon: object) -> object:
        raise AssertionError("spaCy was loaded")

    monkeypatch.setattr(cli, "Transliterator", no_spacy)
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 2
    out = capsys.readouterr().out
    assert f"{BOOK} cannot be built: {upstream} is not checked out." in out
    assert f"    git submodule update --init {upstream}\n" in out


def test_a_missing_element_is_reported_with_the_file(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    manifest = books / BOOK / "book.toml"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace('"the-cat"', '"the-bat"'),
        encoding="utf-8",
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 2
    out = capsys.readouterr().out
    source = books / "upstream" / UPSTREAM / SOURCE
    assert (
        f"{BOOK} cannot be built: {source}: no element with id “the-bat” in <body>"
        in out
    )


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        (
            DATES
            + 'author = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n[[source]]\nfile = "a.xhtml"\n',
            "title is missing",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\nlang = "en"\n[[source]]\nfile = "a.xhtml"\n',
            "unknown key 'lang'",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "a/b"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n[[source]]\nfile = "a.xhtml"\n',
            "upstream 'a/b' must be the name of a directory",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n[[source]]\nfile = "../a.xhtml"\n',
            "source 1: file '../a.xhtml' must be a path inside",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n[[source]]\nfile = "a.html"\n',
            "must be an .xhtml file",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\nconvert-languages = ["en-GB"]\n[[source]]\nfile = "a.xhtml"\n',
            "'en-GB' is English",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n[[source]]\nfile = "x/a.xhtml"\n[[source]]\nfile = "y/a.xhtml"\n',
            "would both be written to text/a.xhtml",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\nsource = []\n',
            "source must be one or more",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\n[[source]]\nfile = "a.xhtml"\n',
            "edition-url is missing",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://example.com/a/s"\n[[source]]\nfile = "a.xhtml"\n',
            "edition-url 'https://example.com/a/s' must be the URL of a Standard Ebooks edition",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n[[source]]\nfile = "a.xhtml"\n',
            "description is missing",
        ),
        (
            DATES
            + 'title = "T"\nauthor = "A"\nupstream = "u"\ndescription = "d"\nedition-url = "https://standardebooks.org/ebooks/a/s"\n[[source]]\nfile = "src/epub/text/colophon.xhtml"\n',
            "would be written to text/colophon.xhtml, which the build writes from books/templates/matter/colophon.xhtml",
        ),
        (
            DATES + BASE + '[[source]]\nfile = "src/epub/text/endnotes.xhtml"\n',
            "which the build writes from the notes the stories refer to",
        ),
        (
            DATES
            + BASE
            + SOURCE_TABLE
            + '[[source.illustration]]\nfile = "a.png"\nalt = "A."\nafter = "x"\nbefore = "y"\n',
            "give the picture's place as after or as before, and not both",
        ),
        (
            DATES
            + BASE
            + SOURCE_TABLE
            + '[[source.illustration]]\nfile = "a.gif"\nalt = "A."\nafter = "x"\n',
            "file 'a.gif' must be the name of a file in illustrations/",
        ),
        (
            DATES
            + BASE
            + SOURCE_TABLE
            + '[[source.illustration]]\nfile = "a.png"\nalt = ""\nafter = "x"\n',
            "source 1: illustration 1: alt must be a non-empty string",
        ),
        (
            DATES
            + BASE
            + SOURCE_TABLE
            + '[[source.illustration]]\nfile = "a.png"\nalt = "A."\nafter = "x"\n'
            + '[[source.illustration]]\nfile = "a.png"\nalt = "B."\nafter = "y"\n',
            "two illustrations are the picture 'a.png'",
        ),
        (
            DATES
            + BASE
            + SOURCE_TABLE
            + '[[language]]\nfile = "a.xhtml"\nlang = "x-a"\n',
            "language 1: words is missing",
        ),
        (
            DATES
            + BASE
            + SOURCE_TABLE
            + '[[language]]\nfile = "a.xhtml"\nlang = "x-a"\nwords = ["two words"]\n',
            "must be one word, without whitespace or markup",
        ),
        (
            DATES + BASE + "[additions]\nimprint = '<p>x</p>'\n" + SOURCE_TABLE,
            "additions: unknown key 'imprint'",
        ),
        ('title = "T"\n[[source]\n', "not valid TOML"),
        (
            DATES.replace("released = 2026-01-02", "released = 2026-01-02T00:00:00Z")
            + BASE
            + SOURCE_TABLE,
            "released must be a TOML date with no time",
        ),
        (
            DATES.replace("05Z", "05") + BASE + SOURCE_TABLE,
            "revised must be a TOML date-time in UTC to the second",
        ),
        (
            DATES.replace("05Z", "05-08:00") + BASE + SOURCE_TABLE,
            "revised must be a TOML date-time in UTC to the second",
        ),
        (
            DATES.replace("05Z", "05.5Z") + BASE + SOURCE_TABLE,
            "revised must be a TOML date-time in UTC to the second",
        ),
        (
            DATES.replace("01-02\n", "01-03\n") + BASE + SOURCE_TABLE,
            "revised 2026-01-02 is earlier than released 2026-01-03",
        ),
        (
            DATES + BASE.replace('title = "T"', 'title = "日本"') + SOURCE_TABLE,
            "title and author must each have an ASCII letter or digit",
        ),
    ],
)
def test_manifest_errors_name_the_file(
    tmp_path: Path, manifest: str, message: str
) -> None:
    (tmp_path / "book.toml").write_text(manifest, encoding="utf-8")
    with pytest.raises(ManifestError) as error:
        load_book(tmp_path)
    assert str(error.value).startswith(f"{tmp_path / 'book.toml'}: ")
    assert message in str(error.value)


def test_a_manifest_is_read(tmp_path: Path) -> None:
    book = load_book(layout(tmp_path, "<p>The cat sat.</p>") / BOOK)
    assert (book.name, book.title, book.author, book.upstream, book.edition_url) == (
        BOOK,
        "The Cat",
        "A. Author",
        UPSTREAM,
        EDITION,
    )
    assert book.description == "a story"
    assert book.released == date(2026, 1, 2)
    assert book.revised == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert book.path == "a-author/the-cat"
    assert book.url == "https://library.quikscript.net/books/a-author/the-cat/"
    assert book.convert_languages == frozenset({"x-chthonic"})
    assert [(s.file, s.extract, s.output) for s in book.sources] == [
        (SOURCE, "the-cat", OUTPUT)
    ]
    assert book.texts == ("titlepage", "imprint", "stories", "colophon", "uncopyright")


def test_a_manifest_with_illustrations_languages_and_additions_is_read(
    tmp_path: Path,
) -> None:
    (tmp_path / "book.toml").write_text(
        DATES
        + BASE
        + '[[language]]\nfile = "a.xhtml"\nlang = "x-a"\nwords = ["Ab", "cd"]\n'
        + "[additions]\ncolophon = '<p>x</p>'\n"
        + SOURCE_TABLE
        + '[[source.illustration]]\nfile = "a.png"\nalt = "A."\nbefore = "x"\n'
        + '[[source.illustration]]\nfile = "b.JPG"\nalt = "B."\nafter = "y"\n',
        encoding="utf-8",
    )
    book = load_book(tmp_path)
    assert [(i.file, i.alt, i.place, i.before) for i in book.illustrations] == [
        ("a.png", "A.", "x", True),
        ("b.JPG", "B.", "y", False),
    ]
    assert [(m.file, m.lang, m.words) for m in book.languages] == [
        ("a.xhtml", "x-a", ("Ab", "cd"))
    ]
    assert book.additions == {"colophon": "<p>x</p>"}
    assert book.reading_order(endnotes=True) == (
        "titlepage",
        "imprint",
        "a",
        "endnotes",
        "colophon",
        "uncopyright",
    )
    assert book.texts == book.reading_order(endnotes=False)


def test_the_site_reads_the_text_from_the_directory_the_build_writes() -> None:
    # qslex.books.site cannot import qslex.books.build, which imports the converter, so it names the directory itself.
    assert SENIOR.directory == TEXT


# --- a source without extract ---------------------------------------------------


BIRDS = "src/epub/text/birds.xhtml"


def birds(*paragraphs: str) -> str:
    """A story file of a collection as Standard Ebooks writes it, with the story in an <article>, its title an <h2> and its chapter heading an <h3>."""
    return (
        HEAD.replace("The Cat", "The Birds")
        + '\t\t<article id="the-birds" epub:type="se:short-story">\n'
        + '\t\t\t<h2 epub:type="title">The Birds</h2>\n'
        + '\t\t\t<section id="the-birds-1" epub:type="chapter">\n'
        + '\t\t\t\t<h3 epub:type="z3998:ordinal z3998:roman">I</h3>\n'
        + "".join(f"\t\t\t\t{p}\n" for p in paragraphs)
        + "\t\t\t</section>\n"
        + "\t\t</article>\n"
        + "\t</body>\n"
        + "</html>\n"
    )


def two_sources(tmp_path: Path, cat: str, bird: str) -> Path:
    """`layout()` with a second source, birds.xhtml, converted whole, after the cat story."""
    books = layout(tmp_path, cat)
    write_upstream(books, {BIRDS: birds(bird)})
    manifest = books / BOOK / "book.toml"
    manifest.write_text(
        manifest.read_text(encoding="utf-8") + f'\n[[source]]\nfile = "{BIRDS}"\n',
        encoding="utf-8",
    )
    return books


def test_a_source_without_extract_keeps_its_article_and_headings(
    t: Transliterator, tmp_path: Path
) -> None:
    books = two_sources(tmp_path, "<p>The cat sat.</p>", "<p>The birds sang.</p>")
    out = build_book(load_book(books / BOOK), t, books).files["birds.xhtml"]
    upstream = birds("<p>The birds sang.</p>")
    # Only the two language attributes differ from the upstream file.
    assert unglossed(out) == upstream.replace(
        'xml:lang="en-US">', 'xml:lang="en-Qaas">'
    ).replace("<title>", '<title xml:lang="en-US">')
    assert '<article id="the-birds" epub:type="se:short-story">' in out
    assert '<h3 epub:type="z3998:ordinal z3998:roman">I</h3>' in out


# --- the fix-up tiers ------------------------------------------------------------


def story_tier(books: Path, stem: str, **files: list[list[str]]) -> None:
    tier(books / BOOK / "fixups" / stem, **files)


def test_each_tier_overrides_the_one_before_and_a_story_tier_applies_to_its_story(
    t: Transliterator, tmp_path: Path
) -> None:
    books = two_sources(tmp_path, "<p>The xyzzy sat.</p>", "<p>The xyzzy sang.</p>")
    tier(books / "fixups", spelling=[["xyzzy", "·Eat", ""]])
    tier(books / BOOK / "fixups", spelling=[["xyzzy", "·Ah", ""]])
    story_tier(books, "stories", spelling=[["xyzzy", "·Owe", ""]])
    build = build_book(load_book(books / BOOK), t, books)
    assert f'<span title="xyzzy">{qs("·Owe")}</span>' in build.files[OUTPUT]
    assert f'<span title="xyzzy">{qs("·Ah")}</span>' in build.files["birds.xhtml"]
    assert build.ok
    assert build.summary().endswith(
        "fix-up rules used: 0 of 1 in the collection tier, 1 of 1 in the book tier, "
        "1 of 1 in the story tiers"
    )


def test_a_book_tier_rule_used_by_no_file_fails(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The xyzzy sat.</p>")
    tier(books / BOOK / "fixups", spelling=[["xyzzy", "·Ah", ""]])
    story_tier(books, "stories", spelling=[["xyzzy", "·Owe", ""]])
    build = build_book(load_book(books / BOOK), t, books)
    assert not build.ok
    assert build.failures() == [
        "1 book-tier fix-up rules decided nothing in any file of the book; "
        "remove them or fix their keys:",
        f"  {books / BOOK / 'fixups' / 'spellings.tsv'}:2: unused spelling “xyzzy”",
    ]


def test_an_unused_story_rule_fails_even_when_another_file_would_use_it(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = two_sources(tmp_path, "<p>The cat sat.</p>", "<p>The xyzzy sang.</p>")
    story_tier(books, "stories", spelling=[["xyzzy", "·Owe", ""]])
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert "1 story-tier fix-up rules decided nothing in their story" in out
    where = books / BOOK / "fixups" / "stories" / "spellings.tsv"
    assert f"{where}:2: unused spelling “xyzzy”" in out
    # The story tier of stories.xhtml does not apply to birds.xhtml.
    assert "unmatched “xyzzy”, line 12" in out


def test_a_story_tier_of_the_matter_applies_to_that_file(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    story_tier(books, "uncopyright", dot=[["the", "The text is free", "yes", ""]])
    build = build_book(load_book(books / BOOK), t, books)
    assert build.ok
    assert '<p><span title="The">·' in build.files["uncopyright.xhtml"]
    assert '<p><span title="The">·' not in build.files["imprint.xhtml"]


@pytest.mark.parametrize(
    ("directory", "message"),
    [
        (
            f"{BOOK}/fixups/the-dog",
            "no file of the book's text is named the-dog.xhtml; a story tier's "
            "directory has the name of its file without .xhtml",
        ),
        (f"{BOOK}/fixups/stories/more", "a story tier cannot have directories"),
        ("fixups/stories", "the collection tier cannot have directories"),
    ],
)
def test_a_fixup_directory_that_is_not_a_tier_stops_the_build(
    shared_spacy: None,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    directory: str,
    message: str,
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    (books / directory).mkdir(parents=True)
    assert cli.main([SKIP, "--books-dir", str(books)]) == 2
    assert f"{books / directory}: {message}" in capsys.readouterr().out


# --- the front and back matter -------------------------------------------------


def test_the_matter_is_its_template_filled_in_and_converted(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    build = build_book(load_book(books / BOOK), t, books)
    assert list(build.files) == [
        "titlepage.xhtml",
        "imprint.xhtml",
        OUTPUT,
        "colophon.xhtml",
        "uncopyright.xhtml",
    ]
    credits = colophon_credits(UPSTREAM_COLOPHON, "colophon.xhtml")
    chunks = values(load_book(books / BOOK), credits)
    for name, template in TEMPLATES.items():
        expected = fill(template, chunks, name).text
        expected = expected.replace('xml:lang="en-US">', 'xml:lang="en-Qaas">', 1)
        expected = expected.replace("<title>", '<title xml:lang="en-US">')
        assert unglossed(build.files[f"{name}.xhtml"]) == expected
        ET.fromstring(build.files[f"{name}.xhtml"].encode("utf-8"))
    titlepage = build.files["titlepage.xhtml"]
    assert (
        '<b epub:type="z3998:author z3998:personal-name"><span title="A">' in titlepage
    )
    imprint = build.files["imprint.xhtml"]
    assert '<p translate="no" xml:lang="en-US">Kept in Latin letters.</p>' in imprint
    assert f'<a href="{EDITION}"><span title="edition">' in imprint
    assert '<a href="uncopyright.xhtml"><span title="notes">' in imprint
    colophon = build.files["colophon.xhtml"]
    assert "<!--" not in colophon
    assert (
        '<a href="https://example.com/" translate="no" xml:lang="en-US">Ann Smith</a> '
        '<span title="and">'
    ) in colophon
    assert (
        '<b epub:type="z3998:personal-name" translate="no" xml:lang="en-US">Carl Brown</b>'
        in colophon
    )
    assert '<i epub:type="se:name.visual-art.painting"><span title="The">' in colophon
    assert (
        '<a href="https://example.com/painter" translate="no" xml:lang="en-US">Dora Grey</a>.'
        in colophon
    )
    assert "League Spartan" not in colophon


def test_a_word_in_a_template_is_reported_at_its_line_in_the_template(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    template = books / "templates" / "matter" / "colophon.xhtml"
    template.write_text(
        template.read_text(encoding="utf-8").replace("The cover", "The xyzzy cover"),
        encoding="utf-8",
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert f"    {template}\n" in out
    # The two lines of the comment are removed from the file, and the report counts them.
    assert "unmatched “xyzzy”, line 12:" in out
    assert "xyzzy" in template.read_text(encoding="utf-8").splitlines()[11]


def test_fill_removes_comments_on_lines_of_their_own_and_maps_the_lines() -> None:
    template = "a\n<!-- one\ntwo -->\nb __QS_X__\n\t<!-- three -->\nc <!-- kept -->\n"
    filled = fill(template, {"__QS_X__": "x\n  y"}, "t.xhtml")
    assert filled.text == "a\nb x y\nc <!-- kept -->\n"
    assert [filled.lines(n) for n in (1, 2, 3)] == [1, 4, 6]
    with pytest.raises(
        MatterError, match=r"t\.xhtml: unknown placeholders \['__QS_Y__'\]"
    ):
        fill("__QS_Y__", {"__QS_X__": ""}, "t.xhtml")


def test_the_repositorys_templates_are_well_formed_when_filled_in(
    tmp_path: Path,
) -> None:
    templates = repo_root() / "books" / "templates" / "matter"
    credits = colophon_credits(UPSTREAM_COLOPHON, "colophon.xhtml")
    book = load_book(layout(tmp_path, "<p>The cat sat.</p>") / BOOK)
    for name in ("titlepage", "imprint", "colophon", "uncopyright"):
        path = templates / f"{name}.xhtml"
        text = fill(
            path.read_text(encoding="utf-8"), values(book, credits), str(path)
        ).text
        root = ET.fromstring(text.encode("utf-8"))
        assert root.get("{http://www.w3.org/XML/1998/namespace}lang") == "en-US"
        assert "<!--" not in text
        # Every element kept in Latin letters says which language its text is in.
        for element in root.iter():
            if element.get("translate") == "no":
                assert element.get("{http://www.w3.org/XML/1998/namespace}lang"), name


def test_the_colophon_credits_are_read_from_standard_ebooks_colophon() -> None:
    credits = colophon_credits(UPSTREAM_COLOPHON, "colophon.xhtml")
    assert credits.producers == (
        '<a href="https://example.com/" translate="no" xml:lang="en-US">Ann Smith</a>',
        '<b epub:type="z3998:personal-name" translate="no" xml:lang="en-US">Bob Jones</b>',
    )
    assert (
        credits.producers_list() == f"{credits.producers[0]} and {credits.producers[1]}"
    )
    assert credits.sources == (
        'a transcription produced in <time>2001</time> by <b epub:type="z3998:personal-name" '
        'translate="no" xml:lang="en-US">Carl Brown</b> for '
        '<a href="https://www.gutenberg.org/ebooks/1">Project Gutenberg</a>'
    )
    assert credits.painting == (
        '<i epub:type="se:name.visual-art.painting">The Red Cat</i>'
    )
    assert credits.year == "<time>1900</time>"
    three = UPSTREAM_COLOPHON.replace(
        "Ann Smith</a> and",
        'Ann Smith</a>, <b epub:type="z3998:personal-name">Eve White</b>, and',
    )
    names = colophon_credits(three, "colophon.xhtml").producers_list()
    assert names.count(", ") == 2 and ", and <b" in names


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            ("This ebook was produced for", "This ebook was made for"),
            "expected one paragraph in the form “This ebook was produced for "
            "Standard Ebooks by NAMES, and is based on SOURCES.”, and found 0",
        ),
        (
            ("Ann Smith</a> and", "Ann Smith</a> with"),
            "are not a list of names",
        ),
        (
            ("a painting completed in", "a painting completed circa"),
            "is not in the form “The cover page is adapted from TITLE, a painting "
            "completed in YEAR by ARTIST.",
        ),
    ],
)
def test_a_colophon_in_another_form_is_reported(
    change: tuple[str, str], message: str
) -> None:
    with pytest.raises(MatterError) as error:
        colophon_credits(UPSTREAM_COLOPHON.replace(*change), "colophon.xhtml")
    assert str(error.value).startswith("colophon.xhtml: ")
    assert message in str(error.value)


def test_a_colophon_in_another_form_stops_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    colophon = books / "upstream" / UPSTREAM / "src/epub/text/colophon.xhtml"
    colophon.write_text(
        UPSTREAM_COLOPHON.replace("a painting", "an etching"), encoding="utf-8"
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 2
    assert f"{BOOK} cannot be built: {colophon}: the paragraph “The cover page" in (
        capsys.readouterr().out
    )


def test_an_edition_url_that_is_not_the_upstream_edition_stops_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    opf = books / "upstream" / UPSTREAM / "src/epub/content.opf"
    opf.write_text(
        opf.read_text(encoding="utf-8").replace("/stories<", "/tales<"),
        encoding="utf-8",
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 2
    assert (
        f"{BOOK} cannot be built: {books / BOOK / 'book.toml'}: edition-url {EDITION} "
        f"is not the URL of the upstream edition, "
        f"https://standardebooks.org/ebooks/a-author/tales, which is the "
        f"<dc:identifier> in {opf}"
    ) in capsys.readouterr().out


def test_the_edition_identifier_is_the_one_the_package_names() -> None:
    opf = (
        '<package unique-identifier="uid"><metadata>'
        '<dc:identifier id="other">urn:x</dc:identifier>'
        '<dc:identifier id="uid">https://standardebooks.org/ebooks/a/b</dc:identifier>'
        "</metadata></package>"
    )
    assert edition_identifier(opf, "c.opf") == "https://standardebooks.org/ebooks/a/b"
    with pytest.raises(MatterError, match="c.opf: no <dc:identifier>"):
        edition_identifier("<package></package>", "c.opf")


# --- the cover -----------------------------------------------------------------


def test_the_cover_is_copied_and_checked(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    cover = books / BOOK / "images" / "cover.svg"
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert f"wrote {cover}\n" in capsys.readouterr().out
    assert cover.read_bytes() == COVER
    cover.write_bytes(b"<svg/>")
    (cover.parent / "old.jpg").write_bytes(b"")
    (cover.parent / ".DS_Store").write_bytes(b"")
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 1
    out = capsys.readouterr().out
    assert f"{cover} differs from a fresh build" in out
    assert f"{cover.parent / 'old.jpg'} is not produced by the build" in out
    assert ".DS_Store" not in out
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert cover.read_bytes() == COVER
    assert sorted(p.name for p in cover.parent.iterdir()) == [".DS_Store", "cover.svg"]


def test_a_cover_that_needs_another_file_stops_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    upstream = books / "upstream" / UPSTREAM / "src/epub/images/cover.svg"
    upstream.write_bytes(b'<svg><image xlink:href="cover.jpg"/></svg>')
    assert cli.main([SKIP, "--books-dir", str(books)]) == 2
    assert (
        f"{upstream}: <image> refers to cover.jpg, which a copy of the cover would "
        f"not have"
    ) in capsys.readouterr().out
    assert not (books / BOOK / "images").exists()


# --- endnotes ------------------------------------------------------------------

NOTES = "src/epub/text/endnotes.xhtml"


def endnotes_file(*notes: tuple[str, str, str]) -> str:
    """Standard Ebooks' endnotes file for a collection, with one `<li>` for each (id, text, file its backlink links to)."""
    items = "".join(
        f'\t\t\t\t<li id="{note}">\n'
        f'\t\t\t\t\t<p>{text} <a href="{back}#noteref-{note.removeprefix("note-")}" '
        f'epub:type="backlink">↩</a></p>\n'
        f"\t\t\t\t</li>\n"
        for note, text, back in notes
    )
    return (
        MATTER_HEAD.format(title="Endnotes")
        + '\t<body epub:type="backmatter z3998:non-fiction">\n'
        + '\t\t<section id="endnotes" epub:type="endnotes">\n'
        + '\t\t\t<h2 epub:type="title">Notes</h2>\n'
        + "\t\t\t<ol>\n"
        + items
        + "\t\t\t</ol>\n"
        + "\t\t</section>\n"
        + "\t</body>\n"
        + "</html>\n"
    )


THREE_NOTES = endnotes_file(
    ("note-1", "The bird note.", "birds.xhtml"),
    ("note-2", "A note for another story.", "the-dog.xhtml"),
    ("note-3", "The cat note.", "stories.xhtml"),
)


def noteref(number: int) -> str:
    return (
        f'<a href="endnotes.xhtml#note-{number}" id="noteref-{number}" '
        f'epub:type="noteref">{number}</a>'
    )


def with_notes(tmp_path: Path, notes: str = THREE_NOTES) -> Path:
    """`two_sources()` whose cat story refers to the collection's third note and whose bird story refers to its first, with the collection's endnotes file of three notes."""
    books = two_sources(
        tmp_path,
        f"<p>The cat sat.{noteref(3)}</p>",
        f"<p>The birds sang.{noteref(1)}</p>",
    )
    write_upstream(books, {NOTES: notes})
    return books


def test_the_endnotes_hold_the_notes_the_stories_refer_to_in_reading_order(
    t: Transliterator, tmp_path: Path
) -> None:
    books = with_notes(tmp_path)
    build = build_book(load_book(books / BOOK), t, books)
    assert build.ok, build.failures()
    assert list(build.files) == [
        "titlepage.xhtml",
        "imprint.xhtml",
        OUTPUT,
        "birds.xhtml",
        "endnotes.xhtml",
        "colophon.xhtml",
        "uncopyright.xhtml",
    ]
    # The cat story comes first, so its note is now the first, and the bird story's the second.
    assert (
        '<a href="endnotes.xhtml#note-1" id="noteref-1" epub:type="noteref">1</a>'
        in build.files[OUTPUT]
    )
    assert (
        '<a href="endnotes.xhtml#note-2" id="noteref-2" epub:type="noteref">2</a>'
        in build.files["birds.xhtml"]
    )
    notes = build.files["endnotes.xhtml"]
    ET.fromstring(notes.encode("utf-8"))
    assert re.findall(r'<li id="([^"]+)" epub:type="endnote">', notes) == [
        "note-1",
        "note-2",
    ]
    assert re.findall(r'<a href="([^"]+)" epub:type="backlink">', notes) == [
        f"{OUTPUT}#noteref-1",
        "birds.xhtml#noteref-2",
    ]
    # Only the notes the book's stories refer to are kept, in the order of their references.
    assert unglossed(notes).index("The cat note.") < unglossed(notes).index(
        "The bird note."
    )
    assert "another story" not in unglossed(notes)
    assert '<span title="cat">' in notes


def test_a_book_whose_stories_refer_to_no_note_has_no_endnotes_file(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    write_upstream(books, {NOTES: THREE_NOTES})
    build = build_book(load_book(books / BOOK), t, books)
    assert build.ok
    assert "endnotes.xhtml" not in build.files
    # A story tier for the endnotes is a directory no file of the text is named after.
    story_tier(books, "endnotes", dot=[["cat", "", "no", ""]])
    with pytest.raises(BookError, match="no file of the book's text is named"):
        build_book(load_book(books / BOOK), t, books)


def test_an_endnote_has_its_own_story_tier_and_reports_upstream_lines(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    notes = endnotes_file(
        ("note-1", "The bird note.", "birds.xhtml"),
        ("note-2", "Unused.", "the-dog.xhtml"),
        ("note-3", "The xyzzy note.", "stories.xhtml"),
    )
    books = with_notes(tmp_path, notes)
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    where = books / "upstream" / UPSTREAM / NOTES
    # The xyzzy note is on line 17 of the upstream file, after the two notes before it, although it is the first note of the book's file.
    assert f"    {where}\n      unmatched “xyzzy”, line 17:" in out
    story_tier(books, "endnotes", spelling=[["xyzzy", "·Zoo·It·Zoo·It", ""]])
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    written = (books / BOOK / "text" / "endnotes.xhtml").read_text(encoding="utf-8")
    assert f'<span title="xyzzy">{qs("·Zoo·It·Zoo·It")}</span>' in written


@pytest.mark.parametrize(
    ("cat", "message"),
    [
        (
            f"<p>The cat sat.{noteref(1)}</p>",
            "the note “note-1” is referred to again, after",
        ),
        (
            f"<p>The cat sat.{noteref(9)}</p>",
            "no note with the id “note-9”, which a note reference in stories.xhtml links to",
        ),
        (
            '<p>The cat sat.<a href="endnotes.xhtml#note-3" epub:type="noteref">3</a></p>',
            "the note reference has no id, which the note's backlink links to",
        ),
    ],
)
def test_note_references_the_build_cannot_number_stop_it(
    t: Transliterator, tmp_path: Path, cat: str, message: str
) -> None:
    books = two_sources(tmp_path, cat, f"<p>The birds sang.{noteref(1)}</p>")
    write_upstream(books, {NOTES: THREE_NOTES})
    with pytest.raises(BookError, match=re.escape(message)):
        build_book(load_book(books / BOOK), t, books)


# --- words in another language ---------------------------------------------------


def add_to_manifest(books: Path, text: str) -> None:
    manifest = books / BOOK / "book.toml"
    manifest.write_text(manifest.read_text(encoding="utf-8") + text, encoding="utf-8")


def test_words_a_language_table_names_are_kept_in_latin_letters(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        '<p>The Zorbs met in Zorb, and the <i xml:lang="x-zorb">Zorb</i> sang.</p>',
    )
    add_to_manifest(
        books,
        f'\n[[language]]\nfile = "{SOURCE}"\nlang = "x-zorb"\nwords = ["Zorb"]\n',
    )
    build = build_book(load_book(books / BOOK), t, books)
    out = build.files[OUTPUT]
    # Zorbs is another word, which is unmatched and has its proofreading mark, and the Zorb already in x-zorb is left as it is.
    assert (
        '<p>The Zorbs✢ met in <span xml:lang="x-zorb">Zorb</span>, and the '
        '<i xml:lang="x-zorb">Zorb</i> sang.</p>'
    ) in unglossed(out)
    assert build.unresolved and {u.word for u in build.unresolved} == {"Zorbs"}
    assert build.latin == ()


@pytest.mark.parametrize(
    ("table", "message"),
    [
        (
            f'file = "{SOURCE}"\nlang = "x-zorb"\nwords = ["Zorb", "Quux"]\n',
            "language 1: “Quux” is not a word of src/epub/text/stories.xhtml",
        ),
        (
            'file = "src/epub/text/other.xhtml"\nlang = "x-zorb"\nwords = ["Zorb"]\n',
            "language 1: the book is not built from src/epub/text/other.xhtml",
        ),
    ],
)
def test_a_language_table_that_decides_nothing_stops_the_build(
    t: Transliterator, tmp_path: Path, table: str, message: str
) -> None:
    books = layout(tmp_path, "<p>The cat met Zorb.</p>")
    add_to_manifest(books, f"\n[[language]]\n{table}")
    with pytest.raises(BookError, match=re.escape(message)):
        build_book(load_book(books / BOOK), t, books)


# --- illustrations ---------------------------------------------------------------


def illustrated(tmp_path: Path, *tables: str, pictures: tuple[str, ...] = ()) -> Path:
    """`layout()` with three paragraphs, the illustration tables `tables` added to its source, and the pictures `pictures` in the book's illustrations/ directory."""
    books = layout(
        tmp_path, "<p>The cat sat.</p>", "<p>The dog sat.</p>", "<p>The cat ran.</p>"
    )
    add_to_manifest(books, "".join(f"\n[[source.illustration]]\n{t}" for t in tables))
    directory = books / BOOK / "illustrations"
    directory.mkdir()
    for name in pictures:
        (directory / name).write_bytes(PNG)
    return books


def test_an_illustration_is_put_next_to_its_place_in_standard_ebooks_markup(
    t: Transliterator, tmp_path: Path
) -> None:
    books = illustrated(
        tmp_path,
        'file = "b.png"\nalt = "A dog & a cat."\nafter = "The dog sat."\n',
        'file = "a.png"\nalt = "A cat."\nbefore = "The cat sat."\n',
        pictures=("a.png", "b.png"),
    )
    build = build_book(load_book(books / BOOK), t, books)
    assert build.ok, build.failures()
    out = build.files[OUTPUT]
    ET.fromstring(out.encode("utf-8"))
    # The figures are numbered in reading order, not manifest order, and indented as the paragraph next to them.
    assert (
        '\t\t\t<figure id="illustration-1">\n'
        '\t\t\t\t<img alt="A cat." src="../images/a.png" xml:lang="en-US" '
        'epub:type="z3998:illustration"/>\n'
        "\t\t\t</figure>\n"
        '\t\t\t<p><span title="The">'
    ) in out
    second = out.index('<figure id="illustration-2">')
    assert unglossed(out[:second]).rstrip().endswith("<p>The dog sat.</p>")
    # The alt text is an attribute, which is not converted, so it stays in Latin letters.
    assert 'alt="A dog &amp; a cat."' in out
    assert build.latin == ()
    assert build.images == {"cover.svg": COVER, "a.png": PNG, "b.png": PNG}


def test_the_build_copies_the_pictures_to_images(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = illustrated(
        tmp_path,
        'file = "a.png"\nalt = "A cat."\nafter = "The cat ran."\n',
        pictures=("a.png",),
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    images = books / BOOK / "images"
    assert (images / "a.png").read_bytes() == PNG
    assert sorted(p.name for p in images.iterdir()) == ["a.png", "cover.svg"]
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 0


def test_a_report_after_an_illustration_gives_the_upstream_line(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>", "<p>The xyzzy sat.</p>")
    add_to_manifest(
        books,
        '\n[[source.illustration]]\nfile = "a.png"\nalt = "A cat."\nafter = "The cat sat."\n',
    )
    (books / BOOK / "illustrations").mkdir()
    (books / BOOK / "illustrations" / "a.png").write_bytes(PNG)
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    assert f"unmatched “xyzzy”, line {FIRST_LINE + 1}:" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("table", "message"),
    [
        (
            'file = "a.png"\nalt = "A cat."\nafter = "The cow sat."\n',
            "its place “The cow sat.” is in 0 paragraphs or headings, and must be in exactly one",
        ),
        (
            'file = "a.png"\nalt = "A cat."\nafter = "sat."\n',
            "its place “sat.” is in 2 paragraphs or headings, and must be in exactly one",
        ),
        (
            'file = "a.png"\nalt = "A cat."\nbefore = "The Mat"\n',
            "its place is in an <hgroup>",
        ),
    ],
)
def test_an_illustration_whose_place_is_not_one_paragraph_stops_the_build(
    t: Transliterator, tmp_path: Path, table: str, message: str
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>", "<p>The dog sat.</p>")
    add_to_manifest(books, f"\n[[source.illustration]]\n{table}")
    (books / BOOK / "illustrations").mkdir()
    (books / BOOK / "illustrations" / "a.png").write_bytes(PNG)
    with pytest.raises(BookError, match=re.escape(message)):
        build_book(load_book(books / BOOK), t, books)


def test_a_picture_that_is_missing_or_that_no_illustration_names_stops_the_build(
    t: Transliterator, tmp_path: Path
) -> None:
    books = illustrated(
        tmp_path, 'file = "a.png"\nalt = "A cat."\nafter = "The cat ran."\n'
    )
    with pytest.raises(BookError, match=r"a\.png: no such file"):
        build_book(load_book(books / BOOK), t, books)
    (books / BOOK / "illustrations" / "a.png").write_bytes(PNG)
    (books / BOOK / "illustrations" / "z.png").write_bytes(PNG)
    with pytest.raises(
        BookError, match=r"z\.png: no illustration in .* names this file"
    ):
        build_book(load_book(books / BOOK), t, books)


# --- additions to the matter ----------------------------------------------------


def test_an_addition_is_put_in_the_colophon_and_a_book_without_one_is_unchanged(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    template = books / "templates" / "matter" / "colophon.xhtml"
    template.write_text(
        template.read_text(encoding="utf-8").replace(
            "\t\t</section>", "\t\t\t__QS_COLOPHON_ADDITION__\n\t\t</section>"
        ),
        encoding="utf-8",
    )
    plain = build_book(load_book(books / BOOK), t, books).files["colophon.xhtml"]
    assert "__QS_" not in plain and "\t\t\t\n" not in plain
    add_to_manifest(
        books,
        "\n[additions]\ncolophon = '''<p>The pictures are by\n"
        '<b translate="no" xml:lang="en-US">Ann Smith</b>.</p>\'\'\'\n',
    )
    added = build_book(load_book(books / BOOK), t, books).files["colophon.xhtml"]
    assert unglossed(added) == unglossed(plain).replace(
        "\t\t</section>",
        '\t\t\t<p>The pictures are by <b translate="no" xml:lang="en-US">Ann Smith</b>.</p>\n'
        "\t\t</section>",
    )


def test_an_addition_whose_markup_is_not_balanced_stops_the_build(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    add_to_manifest(books, "\n[additions]\nuncopyright = '<p>Open.'\n")
    with pytest.raises(BookError, match=r"additions\.uncopyright: <p> has no end tag"):
        build_book(load_book(books / BOOK), t, books)


def test_fill_removes_the_line_of_an_empty_placeholder_and_maps_the_lines() -> None:
    template = "a\n\t__QS_X__\nb\n\t__QS_Y__\nc\n"
    filled = fill(template, {"__QS_X__": "", "__QS_Y__": "<p>y</p>"}, "t.xhtml")
    assert filled.text == "a\nb\n\t<p>y</p>\nc\n"
    assert [filled.lines(n) for n in (1, 2, 3, 4)] == [1, 3, 4, 5]


def test_a_personal_name_with_initials_is_read_from_the_colophon() -> None:
    colophon = UPSTREAM_COLOPHON.replace(
        '<b epub:type="z3998:personal-name">Carl Brown</b>',
        '<b epub:type="z3998:personal-name"><abbr epub:type="z3998:given-name">C. D.</abbr> Brown</b>',
    )
    credits = colophon_credits(colophon, "colophon.xhtml")
    assert (
        '<b epub:type="z3998:personal-name" translate="no" xml:lang="en-US">'
        '<abbr epub:type="z3998:given-name">C. D.</abbr> Brown</b>'
    ) in credits.sources


# --- the public API -----------------------------------------------------------


def test_books_uses_only_the_converters_public_api() -> None:
    package = Path(qslex.books.__file__).parent
    modules = sorted(package.glob("*.py"))
    assert {p.name for p in modules} >= {
        "build.py",
        "cli.py",
        "manifest.py",
        "markup.py",
    }
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in {
                "qslex.latin2qs",
                "qslex.fixups",
            }:
                for alias in node.names:
                    assert not alias.name.startswith("_"), f"{path}: {alias.name}"
                    assert alias.name != "*", f"{path}: import *"
            if isinstance(node, ast.Attribute):
                private = node.attr.startswith("_") and not node.attr.startswith("__")
                assert not private, f"{path}:{node.lineno}: .{node.attr}"
