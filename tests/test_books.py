"""The book build (qslex.books), against a fake upstream collection and fake books written under tmp_path. Nothing here reads books/ in the repository."""

import ast
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytest.importorskip("spacy")

import qslex.books  # noqa: E402
from qslex.books import cli  # noqa: E402
from qslex.books.build import build_book, keep_latin  # noqa: E402
from qslex.books.manifest import ManifestError, load_book  # noqa: E402
from qslex.books.markup import latin_letters, transform  # noqa: E402
from qslex.fixups import FILES, Kind  # noqa: E402
from qslex.latin2qs import Transliterator  # noqa: E402
from qslex.letters import parse, render_qs  # noqa: E402

from tsv import write_tsv  # noqa: E402

UPSTREAM = "a-author_stories"
BOOK = "a-author_the-cat"
SOURCE = "src/epub/text/stories.xhtml"
OUTPUT = "stories.xhtml"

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
    source = books / "upstream" / UPSTREAM / SOURCE
    source.parent.mkdir(parents=True)
    source.write_text(collection(*paragraphs), encoding="utf-8")
    directory = books / BOOK
    directory.mkdir()
    (directory / "book.toml").write_text(
        f'title = "The Cat"\n'
        f'author = "A. Author"\n'
        f'upstream = "{UPSTREAM}"\n'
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
    # main() builds its own Transliterator, and loading spaCy again for each test is slow.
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
    assert cli.main(["--books-dir", str(books)]) == 1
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
    assert cli.main(["--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert "1 book-tier fix-up rules decided nothing" in out
    assert f"{books / BOOK / 'fixups' / 'names.tsv'}:2: unused name “zork”" in out
    assert not (books / BOOK / "text").exists()


def test_moved_markup_fails_the_build(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p><b>T</b>he cat sat.</p>")
    assert cli.main(["--books-dir", str(books)]) == 1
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
    assert cli.main(["--books-dir", str(books)]) == 1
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
    assert cli.main(["--books-dir", str(books), BOOK]) == 0
    out = capsys.readouterr().out
    assert "1 of 2 in the collection tier" in out
    assert "used by at least one book" not in out
    assert "unused name" not in out
    assert cli.main(["--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert "collection tier: 1 of 2 fix-up rules used by at least one book" in out
    assert "FAILED: 1 collection-tier fix-up rules decided nothing in any book" in out
    assert f"{books / 'fixups' / 'names.tsv'}:2: unused name “zork”" in out
    assert "spellings.tsv" not in out


def test_a_successful_build_writes_the_text_and_a_summary(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paragraph = '<p>The cat chanted <i xml:lang="x-chthonic">fhtagn</i>.</p>'
    books = layout(
        tmp_path, paragraph, book={"spelling": [["fhtagn", "·Fee·Tea·Ah·Gay·No", ""]]}
    )
    assert cli.main(["--books-dir", str(books)]) == 0
    out = capsys.readouterr().out
    assert f"wrote {books / BOOK / 'text' / OUTPUT}" in out
    assert (
        f"{BOOK}: 8 words in Quikscript; fix-up rules used: "
        f"0 of 0 in the collection tier, 1 of 1 in the book tier"
    ) in out
    assert "collection tier: 0 of 0 fix-up rules used by at least one book" in out
    assert unglossed(output(books)) == extracted(paragraph)


# --- drafting, --check and determinism ---------------------------------------


def test_draft_writes_the_marked_text_and_still_fails(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The xyzzy sat.</p>")
    assert cli.main(["--books-dir", str(books), "--draft"]) == 1
    out = capsys.readouterr().out
    assert "(draft, with proofreading marks)" in out
    assert "xyzzy✢" in output(books)


def test_check_reports_a_stale_file_and_writes_nothing(
    shared_spacy: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    text = books / BOOK / "text"

    assert cli.main(["--books-dir", str(books), "--check"]) == 1
    out = capsys.readouterr().out
    assert f"{text / OUTPUT} is missing" in out
    assert "FAILED: 1 file(s) out of date; run `make books`" in out
    assert not text.exists()

    assert cli.main(["--books-dir", str(books)]) == 0
    assert cli.main(["--books-dir", str(books), "--check"]) == 0
    assert "OK: 1 file(s) of 1 book(s) match a fresh build" in capsys.readouterr().out

    stale = output(books).replace("</p>", "</p> ", 1)
    (text / OUTPUT).write_text(stale, encoding="utf-8")
    (text / "old.xhtml").write_text("old", encoding="utf-8")
    before = sorted(p.name for p in text.iterdir())
    assert cli.main(["--books-dir", str(books), "--check"]) == 1
    out = capsys.readouterr().out
    assert f"{text / OUTPUT} differs from a fresh build" in out
    assert f"{text / 'old.xhtml'} is not produced by the build" in out
    assert output(books) == stale
    assert sorted(p.name for p in text.iterdir()) == before

    assert cli.main(["--books-dir", str(books)]) == 0
    assert not (text / "old.xhtml").exists()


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
        written.append((out / BOOK / "text" / OUTPUT).read_bytes())
    assert written[0] == written[1]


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
    assert cli.main(["--books-dir", str(books), "--check"]) == 2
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
    assert cli.main(["--books-dir", str(books)]) == 2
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
            'author = "A"\nupstream = "u"\n[[source]]\nfile = "a.xhtml"\n',
            "title is missing",
        ),
        (
            'title = "T"\nauthor = "A"\nupstream = "u"\nlanguage = "en"\n[[source]]\nfile = "a.xhtml"\n',
            "unknown key 'language'",
        ),
        (
            'title = "T"\nauthor = "A"\nupstream = "a/b"\n[[source]]\nfile = "a.xhtml"\n',
            "upstream 'a/b' must be the name of a directory",
        ),
        (
            'title = "T"\nauthor = "A"\nupstream = "u"\n[[source]]\nfile = "../a.xhtml"\n',
            "source 1: file '../a.xhtml' must be a path inside",
        ),
        (
            'title = "T"\nauthor = "A"\nupstream = "u"\n[[source]]\nfile = "a.html"\n',
            "must be an .xhtml file",
        ),
        (
            'title = "T"\nauthor = "A"\nupstream = "u"\nconvert-languages = ["en-GB"]\n[[source]]\nfile = "a.xhtml"\n',
            "'en-GB' is English",
        ),
        (
            'title = "T"\nauthor = "A"\nupstream = "u"\n[[source]]\nfile = "x/a.xhtml"\n[[source]]\nfile = "y/a.xhtml"\n',
            "would both be written to text/a.xhtml",
        ),
        (
            'title = "T"\nauthor = "A"\nupstream = "u"\nsource = []\n',
            "source must be one or more",
        ),
        ('title = "T"\n[[source]\n', "not valid TOML"),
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
    assert (book.name, book.title, book.author, book.upstream) == (
        BOOK,
        "The Cat",
        "A. Author",
        UPSTREAM,
    )
    assert book.convert_languages == frozenset({"x-chthonic"})
    assert [(s.file, s.extract, s.output) for s in book.sources] == [
        (SOURCE, "the-cat", OUTPUT)
    ]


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
