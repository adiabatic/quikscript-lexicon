"""The EPUB edition of the books (qslex.books.epub), against the fake books of tests/test_books_site.py and against a copy of the repository's books without books/upstream/. None of these tests needs spaCy.

epubveri checks what EPUB requires of the package, such as a manifest that lists every file, links that resolve and well-formed XHTML; `make validate-epub` runs it, and these tests do not repeat its checks. They test what it cannot know: that the bytes do not depend on the machine, that the text has no glosses, that the metadata is the book's, that each edition has its own sentences, and that the revision record is checked.
"""

import io
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_books_site import (
    BLOCKED,
    EDITION,
    PNG,
    REPO,
    add_endnotes,
    add_illustration,
    built,
    layout,
    page,
    record,
)

from qslex.books import epub, site
from qslex.books.manifest import TEXT, discover, load_book
from qslex.books.markup import (
    GLOSS,
    TransformError,
    for_edition,
    latin_letters,
    plain,
)

DC = "{http://purl.org/dc/elements/1.1/}"
OPF = "{http://www.idpf.org/2007/opf}"
XHTML = "{http://www.w3.org/1999/xhtml}"
EPUB_TYPE = "{http://www.idpf.org/2007/ops}type"

# Quikscript's letters (docs/conformance.md).
QUIKSCRIPT = re.compile("[-]")

STORIES_EPUB = "books/b-author/stories/b-author_stories.epub"
CAT_EPUB = "books/a-author/the-cat/a-author_the-cat.epub"


def unzipped(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {info.filename: archive.read(info) for info in archive.infolist()}


def epub_command(books: Path, out: Path, **options: object) -> dict[str, bytes]:
    """Run `python -m qslex.books epub` in a new process with the subprocess `options`, and return the EPUBs it wrote by name."""
    finished = subprocess.run(
        [sys.executable, "-m", "qslex.books", "epub", "--out", str(out)]
        + ["--books-dir", str(books)],
        capture_output=True,
        text=True,
        check=False,
        **options,  # type: ignore[call-overload]
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    return {path.name: path.read_bytes() for path in sorted(out.glob("*.epub"))}


def repository_books(tmp_path: Path) -> Path:
    """A copy of the repository's books and templates without books/upstream/ and the fix-ups, as the Pages workflow has them."""
    books = tmp_path / "books"
    shutil.copytree(REPO / "books" / site.TEMPLATES, books / site.TEMPLATES)
    for name in discover(REPO / "books"):
        shutil.copytree(
            REPO / "books" / name, books / name, ignore=shutil.ignore_patterns("fixups")
        )
    return books


# --- the bytes ----------------------------------------------------------------


def test_the_bytes_do_not_depend_on_the_time_zone_umask_locale_or_directory(
    tmp_path: Path,
) -> None:
    books = layout(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    first = epub_command(
        books, tmp_path / "out-1", env={**os.environ, "TZ": "UTC"}, cwd=tmp_path
    )
    second = epub_command(
        books,
        tmp_path / "out-2",
        env={
            **os.environ,
            "TZ": "Pacific/Kiritimati",
            "LC_ALL": "fr_FR.UTF-8",
            "PYTHONHASHSEED": "1",
        },
        cwd=elsewhere,
        preexec_fn=lambda: os.umask(0o077),
    )
    assert sorted(first) == ["a-author_the-cat.epub", "b-author_stories.epub"]
    assert first == second
    # The site command writes the same EPUBs.
    files = built(books, tmp_path / "site")
    assert files[STORIES_EPUB] == first["b-author_stories.epub"]


def test_every_entry_is_stored_with_the_revision_and_fixed_metadata(
    tmp_path: Path,
) -> None:
    data = built(layout(tmp_path), tmp_path / "out")[STORIES_EPUB]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
    names = [info.filename for info in infos]
    assert names[0] == "mimetype"
    assert names[1:] == sorted(names[1:])
    for info in infos:
        assert info.compress_type == zipfile.ZIP_STORED, info.filename
        # The revision in book.toml, 2026-01-02T03:04:05Z; a zip timestamp counts seconds in twos.
        assert info.date_time == (2026, 1, 2, 3, 4, 4), info.filename
        assert info.create_system == 3, info.filename
        assert info.external_attr == 0o100644 << 16, info.filename
        assert info.extra == b"", info.filename
    assert data.endswith(b"\x00\x00")  # no archive comment


def test_the_revision_changes_only_the_modified_date_and_the_timestamps(
    tmp_path: Path,
) -> None:
    books = layout(tmp_path)
    book = load_book(books / "b-author_stories")
    texts, images = epub.committed(book)
    one = epub.epub_files(
        book, texts, images, books, REPO, datetime(2026, 1, 2, tzinfo=UTC)
    )
    two = epub.epub_files(
        book, texts, images, books, REPO, datetime(2027, 3, 4, 5, 6, 7, tzinfo=UTC)
    )
    assert [name for name in one if one[name] != two[name]] == ["epub/content.opf"]
    assert (
        one["epub/content.opf"].replace(
            b"2026-01-02T00:00:00Z", b"2027-03-04T05:06:07Z"
        )
        == two["epub/content.opf"]
    )


# --- the text -------------------------------------------------------------------


def kept(convert: frozenset[str]) -> Callable[[str, Mapping[str, str]], bool | None]:
    """Which elements the book build keeps in Latin letters, as qslex.books.build.keep_latin decides, which this module cannot import because it imports the converter."""

    def decide(name: str, attributes: Mapping[str, str]) -> bool | None:
        if attributes.get("translate") == "no":
            return True
        if "z3998:roman" in attributes.get("epub:type", "").split():
            return True
        lang = attributes.get("xml:lang")
        if lang is None:
            return None
        if lang.casefold() in convert:
            return False
        return re.split(r"[-_]", lang, maxsplit=1)[0].casefold() != "en"

    return decide


def test_the_epub_has_the_quikscript_text_without_the_glosses(tmp_path: Path) -> None:
    books = repository_books(tmp_path)
    for name in discover(books):
        book = load_book(books / name)
        files = unzipped(epub.build_epub(book, books, REPO))
        for text in book.reading_order(epub.has_endnotes(book)):
            committed = (books / name / TEXT / f"{text}.xhtml").read_text(
                encoding="utf-8"
            )
            written = files[f"epub/text/{text}.xhtml"].decode("utf-8")
            assert GLOSS.findall(committed)
            assert "<span title=" not in written
            assert "data-edition" not in written
            # The body is the committed body with each gloss span replaced by its Quikscript, but for the sentences of the web edition.
            body = written[written.index("<body") :]
            expected = GLOSS.sub(lambda m: m.group(2), for_edition(committed, "epub"))
            assert body == expected[expected.index("<body") :], text
            # No Latin letter is left outside the elements the book keeps in Latin letters, so no gloss's ordinary spelling is in the text.
            assert latin_letters(written, kept(book.convert_languages)) == [], text
            assert QUIKSCRIPT.search(body), text


def test_each_file_links_the_epubs_stylesheets(tmp_path: Path) -> None:
    files = unzipped(built(layout(tmp_path), tmp_path / "out")[CAT_EPUB])
    links = (
        '\t\t<link href="../css/core.css" rel="stylesheet" type="text/css"/>\n'
        '\t\t<link href="../css/epub.css" rel="stylesheet" type="text/css"/>\n'
        '\t\t<link href="../css/local.css" rel="stylesheet" type="text/css"/>\n'
        "\t</head>"
    )
    for name in ("titlepage", "imprint", "the-cat", "colophon", "uncopyright"):
        text = files[f"epub/text/{name}.xhtml"].decode("utf-8")
        assert links in text, name
        assert text.count("<link") == 3, name
    # The Stories book has no local.css.
    stories = unzipped(built(layout(tmp_path / "2"), tmp_path / "out-2")[STORIES_EPUB])
    assert "css/local.css" not in stories["epub/content.opf"].decode("utf-8")
    assert "local.css" not in stories["epub/text/the-dog.xhtml"].decode("utf-8")


def test_the_stylesheets_select_epub_type(tmp_path: Path) -> None:
    files = unzipped(built(layout(tmp_path), tmp_path / "out")[CAT_EPUB])
    for name in ("core.css", "epub.css", "local.css"):
        text = files[f"epub/css/{name}"].decode("utf-8")
        rules = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        # @namespace comes after @charset, if there is one, and before every rule.
        assert re.match(
            r'(@charset "utf-8";\s*)?@namespace epub "http://www\.idpf\.org/2007/ops";',
            rules.lstrip(),
        ), name
        assert "data-epub-type" not in rules, name
    epub_css = files["epub/css/epub.css"].decode("utf-8")
    assert '[epub|type~="imprint"]' in epub_css
    assert 'url("../fonts/AbbotsMortonSpaceportSansSenior-Regular.woff2")' in epub_css
    assert "__QS_" not in epub_css
    # The fonts are the vendored files, with their license.
    font = "AbbotsMortonSpaceportSansSenior-Regular.woff2"
    vendored = REPO / "data" / "abbots-morton-spaceport"
    assert files[f"epub/fonts/{font}"] == (vendored / font).read_bytes()
    assert (
        files["epub/fonts/LICENSE-OFL-1.1.txt"]
        == (vendored / "LICENSE-OFL-1.1.txt").read_bytes()
    )


def test_the_epub_fonts_are_the_web_editions() -> None:
    assert epub.EPUB_FONTS == site.WEB_FONTS


# --- the metadata and navigation ----------------------------------------------


def test_the_metadata_is_the_books_in_latin_letters(tmp_path: Path) -> None:
    files = unzipped(built(layout(tmp_path), tmp_path / "out")[STORIES_EPUB])
    opf = files["epub/content.opf"].decode("utf-8")
    assert not QUIKSCRIPT.search(opf)
    package = ET.fromstring(opf)
    metadata = package.find(f"{OPF}metadata")
    assert metadata is not None

    def text(tag: str) -> list[str | None]:
        return [element.text for element in metadata.iter(tag)]

    uid = package.get("unique-identifier")
    identifier = [e for e in metadata.iter(f"{DC}identifier") if e.get("id") == uid]
    assert [e.text for e in identifier] == [
        "https://library.quikscript.net/books/b-author/stories/"
    ]
    assert text(f"{DC}title") == ["Stories"]
    assert text(f"{DC}creator") == ["B. Author"]
    assert text(f"{DC}language") == ["en-Qaas"]
    assert text(f"{DC}source") == [EDITION]
    assert text(f"{DC}date") == ["2026-01-02"]
    assert text(f"{DC}publisher") == ["Quikscript Library"]
    modified = [
        e.text
        for e in metadata.iter(f"{OPF}meta")
        if e.get("property") == "dcterms:modified"
    ]
    assert modified == ["2026-01-02T03:04:05Z"]
    assert package.get("{http://www.w3.org/XML/1998/namespace}lang") == "en-US"
    summary = [
        e.text
        for e in metadata.iter(f"{OPF}meta")
        if e.get("property") == "schema:accessibilitySummary"
    ]
    assert summary and "screen readers and braille displays cannot read" in str(
        summary[0]
    )
    assert EDITION in str(summary[0])
    assert "library.quikscript.net" not in str(summary[0])
    sufficient = [
        e.text
        for e in metadata.iter(f"{OPF}meta")
        if e.get("property") == "schema:accessModeSufficient"
    ]
    assert sufficient == ["visual"]
    # The owner is not credited.
    assert "dc:contributor" not in opf


def test_the_navigation_labels_are_in_latin_letters(tmp_path: Path) -> None:
    files = unzipped(built(layout(tmp_path), tmp_path / "out")[STORIES_EPUB])
    nav = files["epub/toc.xhtml"].decode("utf-8")
    assert not QUIKSCRIPT.search(nav)
    root = ET.fromstring(nav)
    toc, landmarks = [element for element in root.iter(f"{XHTML}nav")]
    entries = [(a.get("href"), "".join(a.itertext())) for a in toc.iter(f"{XHTML}a")]
    assert entries == [
        ("text/titlepage.xhtml", "Titlepage"),
        ("text/imprint.xhtml", "Imprint"),
        ("text/the-dog.xhtml", "The Dog"),
        ("text/the-dog.xhtml#the-dog-1", "I: The Dog"),
        ("text/the-bird.xhtml", "The Bird"),
        ("text/the-bird.xhtml#the-bird-1", "I: The Bird"),
        ("text/colophon.xhtml", "Colophon"),
        ("text/uncopyright.xhtml", "Uncopyright"),
    ]
    marks = [
        (a.get("href"), a.get(EPUB_TYPE), a.text) for a in landmarks.iter(f"{XHTML}a")
    ]
    assert marks == [("text/the-dog.xhtml", "bodymatter", "Stories")]
    spine = [
        item.get("idref")
        for item in ET.fromstring(files["epub/content.opf"]).iter(f"{OPF}itemref")
    ]
    assert spine == [
        "text-titlepage.xhtml",
        "text-imprint.xhtml",
        "text-the-dog.xhtml",
        "text-the-bird.xhtml",
        "text-colophon.xhtml",
        "text-uncopyright.xhtml",
    ]


def test_the_repositorys_navigation_has_each_storys_chapters(tmp_path: Path) -> None:
    books = repository_books(tmp_path)
    for name in discover(books):
        book = load_book(books / name)
        nav = unzipped(epub.build_epub(book, books, REPO))["epub/toc.xhtml"]
        assert not QUIKSCRIPT.search(nav.decode("utf-8"))
        labels = ["".join(a.itertext()) for a in ET.fromstring(nav).iter(f"{XHTML}a")]
        for source in book.sources:
            text = (books / name / TEXT / source.output).read_text(encoding="utf-8")
            title = re.search(r"<title[^>]*>([^<]*)</title>", text)
            assert title is not None and title.group(1) in labels
    # The Call of Cthulhu's three chapters, as Standard Ebooks' table of contents gives them.
    assert "I: The Horror in Clay" in labels
    assert "III: The Madness from the Sea" in labels


# --- endnotes and illustrations ------------------------------------------------


def ids(xhtml: bytes) -> set[str | None]:
    return {element.get("id") for element in ET.fromstring(xhtml).iter()}


def test_the_endnotes_come_before_the_back_matter_with_links_both_ways(
    tmp_path: Path,
) -> None:
    books = layout(tmp_path)
    add_endnotes(books)
    files = unzipped(built(books, tmp_path / "out")[STORIES_EPUB])
    spine = [
        item.get("idref")
        for item in ET.fromstring(files["epub/content.opf"]).iter(f"{OPF}itemref")
    ]
    assert spine[-4:] == [
        "text-the-bird.xhtml",
        "text-endnotes.xhtml",
        "text-colophon.xhtml",
        "text-uncopyright.xhtml",
    ]
    root = ET.fromstring(files["epub/toc.xhtml"])
    toc, landmarks = [element for element in root.iter(f"{XHTML}nav")]
    entries = [(a.get("href"), "".join(a.itertext())) for a in toc.iter(f"{XHTML}a")]
    assert ("text/endnotes.xhtml", "Endnotes") in entries
    marks = [
        (a.get("href"), a.get(EPUB_TYPE), a.text) for a in landmarks.iter(f"{XHTML}a")
    ]
    assert marks == [
        ("text/the-dog.xhtml", "bodymatter", "Stories"),
        ("text/endnotes.xhtml", "backmatter endnotes", "Endnotes"),
    ]
    dog = files["epub/text/the-dog.xhtml"]
    notes = files["epub/text/endnotes.xhtml"]
    reference = next(
        a for a in ET.fromstring(dog).iter(f"{XHTML}a") if a.get(EPUB_TYPE) == "noteref"
    )
    file, _, fragment = str(reference.get("href")).partition("#")
    assert file == "endnotes.xhtml" and fragment in ids(notes)
    backlink = next(
        a
        for a in ET.fromstring(notes).iter(f"{XHTML}a")
        if a.get(EPUB_TYPE) == "backlink"
    )
    file, _, fragment = str(backlink.get("href")).partition("#")
    assert file == "the-dog.xhtml" and fragment in ids(dog)
    # Standard Ebooks' markup is kept, so a reading system can show the note as a pop-up.
    assert b'<section id="endnotes" epub:type="endnotes">' in notes
    assert b'<li id="note-1" epub:type="endnote">' in notes
    assert b"<span title=" not in notes


def test_a_book_without_notes_has_no_endnotes_in_its_epub(tmp_path: Path) -> None:
    files = unzipped(built(layout(tmp_path), tmp_path / "out")[STORIES_EPUB])
    assert "epub/text/endnotes.xhtml" not in files
    assert b"endnotes" not in files["epub/toc.xhtml"]
    assert b"endnotes" not in files["epub/content.opf"]


def test_the_pictures_are_in_the_package_and_its_manifest(tmp_path: Path) -> None:
    books = layout(tmp_path)
    add_illustration(books)
    files = unzipped(built(books, tmp_path / "out")[CAT_EPUB])
    assert files["epub/images/cat.png"] == PNG
    items = {
        item.get("href"): item.get("media-type")
        for item in ET.fromstring(files["epub/content.opf"]).iter(f"{OPF}item")
    }
    assert items["images/cat.png"] == "image/png"
    text = files["epub/text/the-cat.xhtml"].decode("utf-8")
    assert (
        '<img alt="A cat on a mat." src="../images/cat.png" xml:lang="en-US" '
        'epub:type="z3998:illustration"/>'
    ) in text
    # The Stories book has no illustrations, so its package has only the cover.
    stories = unzipped(built(layout(tmp_path / "2"), tmp_path / "out-2")[STORIES_EPUB])
    assert [name for name in stories if name.startswith("epub/images/")] == [
        "epub/images/cover.svg"
    ]


# --- the sentences for each edition ---------------------------------------------


def test_each_edition_has_its_own_imprint_sentence_and_not_the_others(
    tmp_path: Path,
) -> None:
    books = repository_books(tmp_path)
    files = site.build_site(books, REPO)
    for name in discover(books):
        book = load_book(books / name)
        imprint = (books / name / TEXT / "imprint.xhtml").read_text(encoding="utf-8")
        sentences = {
            edition: plain(text)
            for edition, text in re.findall(
                r'<span data-edition="(web|epub)">(.*?)</span>', imprint
            )
        }
        assert sorted(sentences) == ["epub", "web"]
        contents = plain(files[f"{book.path}/index.html"].decode("utf-8"))
        assert sentences["web"] in contents
        assert sentences["epub"] not in contents
        package = unzipped(files[f"{book.path}/{epub.file_name(book)}"])
        epub_imprint = plain(package["epub/text/imprint.xhtml"].decode("utf-8"))
        assert sentences["epub"] in epub_imprint
        assert sentences["web"] not in epub_imprint
        # The EPUB's sentence names the web edition's page of this book.
        assert book.url.removeprefix("https://").rstrip("/") in sentences["epub"]


def test_for_edition_keeps_the_content_of_its_own_and_removes_the_others() -> None:
    text = (
        '<p>A.<span data-edition="web"> B <i>c</i>.</span>'
        '<span data-edition="epub"> D <b data-edition="web">e</b>.</span> F.</p>'
    )
    assert for_edition(text, "web") == "<p>A. B <i>c</i>. F.</p>"
    assert for_edition(text, "epub") == "<p>A. D . F.</p>"
    with pytest.raises(TransformError, match="the editions are web, epub"):
        for_edition('<span data-edition="print">x</span>', "web")
    with pytest.raises(TransformError, match="has data-edition but no content"):
        for_edition('<br data-edition="web"/>', "web")


# --- the contents page ---------------------------------------------------------


def test_the_contents_page_links_to_the_epub_the_site_writes(tmp_path: Path) -> None:
    books = layout(tmp_path)
    files = built(books, tmp_path / "out")
    contents = page(files, "books/b-author/stories/index.html")
    found = re.findall(r'<a href="([^"]+)" type="application/epub\+zip">', contents)
    assert found == ["b-author_stories.epub"]
    data = files[f"books/b-author/stories/{found[0]}"]
    assert data == epub.build_epub(load_book(books / "b-author_stories"), books, REPO)
    assert unzipped(data)["mimetype"] == b"application/epub+zip"


# --- the revision record ------------------------------------------------------


def test_a_stale_or_missing_record_stops_the_site_and_epub_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path)
    story = books / "b-author_stories" / TEXT / "the-dog.xhtml"
    story.write_text(
        story.read_text(encoding="utf-8").replace("</p>", "</p> ", 1),
        encoding="utf-8",
    )
    record_path = books / "b-author_stories" / epub.RECORD
    for command in (site.main, epub.main):
        out = tmp_path / f"out-{command.__module__}"
        assert command(["--out", str(out), "--books-dir", str(books)]) == 2
        assert (
            f"{record_path} does not record the revision in "
            f"{books / 'b-author_stories' / 'book.toml'} and the EPUB made from the "
            f"committed files; run `make books`"
        ) in capsys.readouterr().out
        assert not (out / "books").exists()

    record(books)
    record_path.unlink()
    assert epub.main(["--out", str(tmp_path / "out"), "--books-dir", str(books)]) == 2
    assert f"{record_path}: no such file; run `make books`" in capsys.readouterr().out


def test_the_record_digest_leaves_out_the_revision(tmp_path: Path) -> None:
    books = layout(tmp_path)
    book = load_book(books / "b-author_stories")
    texts, images = epub.committed(book)
    digest = epub.contents(book, texts, images, books, REPO)
    files = epub.epub_files(book, texts, images, books, REPO, epub.PLACEHOLDER)
    assert digest == epub.digest(files)
    assert b"1980-01-01T00:00:00Z" in files["epub/content.opf"]
    toml = books / "b-author_stories" / "book.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8").replace("03:04:05Z", "03:04:06Z"),
        encoding="utf-8",
    )
    assert (
        epub.contents(load_book(books / "b-author_stories"), texts, images, books, REPO)
        == digest
    )


def test_the_record_is_read_back_as_written(tmp_path: Path) -> None:
    written = epub.Record(datetime(2026, 12, 14, 20, tzinfo=UTC), "0" * 64)
    assert "revised = 2026-12-14T20:00:00Z\n" in written.text()
    path = tmp_path / epub.RECORD
    path.write_text(written.text(), encoding="utf-8")
    assert epub.read_record(path) == written
    assert epub.read_record(tmp_path / "none.toml") is None


# --- what the epub command needs ------------------------------------------------


def test_the_epub_command_needs_neither_spacy_nor_any_other_package(
    tmp_path: Path,
) -> None:
    books = layout(tmp_path)
    out = tmp_path / "out"
    finished = subprocess.run(
        [sys.executable, "-S", "-c", BLOCKED, "epub", "--out", str(out)]
        + ["--books-dir", str(books)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": str(REPO / "src")},
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    assert "other modules: []" in finished.stdout
    assert (out / "b-author_stories.epub").is_file()
