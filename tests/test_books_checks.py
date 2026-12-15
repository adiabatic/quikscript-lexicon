"""The convention checks of the book build, their exceptions (qslex.books.checks), and the reach report (qslex.books.reach), against the fake books of tests/test_books.py."""

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("spacy")

from test_books import (  # noqa: E402
    BIRDS,
    BOOK,
    FIRST_LINE,
    SOURCE,
    UPSTREAM,
    birds,
    layout,
    story_tier,
    tier,
    write_upstream,
)

from qslex.books import cli, reach  # noqa: E402
from qslex.books.build import BookBuild, build_book  # noqa: E402
from qslex.books.checks import (  # noqa: E402
    CHECKS,
    FAILS_ON,
    FOLDED,
    FOREIGN,
    HOMOPHONE,
    INITIALISM,
    NOTE_LEXICON,
    WIDE_RESPELLING,
    Lexicon,
    cited,
    foreign,
    places,
    root_spellings,
)
from qslex.books.manifest import load_book  # noqa: E402
from qslex.books.second import SKIP, Reading, SecondOpinion  # noqa: E402
from qslex.fixups import FixupError, Kind, load_fixups  # noqa: E402
from qslex.latin2qs import MODEL, Transliterator, pipeline  # noqa: E402
from qslex.readlex import repo_root  # noqa: E402

AAS = '<abbr epub:type="z3998:initialism">A.A.S.</abbr>'
SPELLED = ["a.a.s.", "·Utter.·Ah.·See.", ""]


@pytest.fixture(scope="module")
def t() -> Transliterator:
    return Transliterator()


@pytest.fixture(scope="module")
def lexicon(t: Transliterator) -> Lexicon:
    return Lexicon(t)


def build(t: Transliterator, books: Path) -> BookBuild:
    return build_book(load_book(books / BOOK), t, books)


def failed(result: BookBuild, check: str) -> list[str]:
    return [f.message for f in result.findings if f.check == check]


# --- the checks and the markup they read -----------------------------------------


def test_every_check_has_an_id_and_says_what_it_fails_on() -> None:
    assert list(CHECKS) == [
        INITIALISM,
        FOREIGN,
        FOLDED,
        WIDE_RESPELLING,
        NOTE_LEXICON,
        HOMOPHONE,
    ]
    # The checks about a place in the text take a phrase, and the checks about a rule take none.
    assert [check for check, place in CHECKS.items() if place] == [
        INITIALISM,
        FOREIGN,
        FOLDED,
    ]
    assert set(FAILS_ON) == set(CHECKS)


def test_places_give_the_language_and_the_initialism_of_an_offset() -> None:
    text = (
        '<html xml:lang="en-Qaas"><body><p>One <i xml:lang="fr">deux <b>trois</b></i> '
        'four <abbr epub:type="z3998:initialism z3998:place">U.N.</abbr> '
        '<abbr epub:type="z3998:initialism">N.Z.</abbr> six<br/> seven</p></body></html>'
    )
    at = places(text)
    assert at(text.index("One")).language == "en-qaas"
    assert at(text.index("deux")).language == at(text.index("trois")).language == "fr"
    assert at(text.index("four")) == at(text.index("seven"))
    assert at(text.index("four")).initialism == -1
    first, second = at(text.index("U.N.")), at(text.index("N.Z."))
    assert (
        first.initialism == text.index("<abbr") and second.initialism > first.initialism
    )
    assert at(text.index("N.") + 2) == first
    assert foreign("fr") and foreign("x-chthonic") and foreign("und")
    assert not foreign("") and not foreign("en-qaas") and not foreign("en_US")


# --- initialism ------------------------------------------------------------------


def test_an_initialism_written_by_the_convention_passes(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, f"<p>The 1908 {AAS} meeting was long.</p>")
    # The converter gives a token in capitals with a period after each letter its one namer dot, so the spelling row is all the initialism needs.
    story_tier(books, "stories", spelling=[SPELLED])
    result = build(t, books)
    assert result.ok and not result.findings


def test_an_initialism_fails_for_its_letters_its_periods_and_its_dot(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, f"<p>The 1908 {AAS} meeting was long.</p>")
    # A dots row takes the initialism's one namer dot away.
    story_tier(books, "stories", spelling=[SPELLED], dot=[["a.a.s.", "", "no", ""]])
    (message,) = failed(build(t, books), INITIALISM)
    assert message == (
        "“A.A.S.” in “The 1908 [A.A.S.] meeting was long.” is written "
        "·Utter.·Ah.·See.: it has no namer dot"
    )
    # Letter names in place of first letters, and no periods.
    (books / BOOK / "fixups" / "stories" / "dots.tsv").unlink()
    story_tier(books, "stories", spelling=[["a.a.s.", "·Eight·Eight·Et·See", ""]])
    result = build(t, books)
    (message,) = failed(result, INITIALISM)
    assert message.endswith(
        "is written dot ·Eight·Eight·Et·See: it has 4 Quikscript letters where the "
        "source has 3 letters and “...”"
    )
    (finding,) = result.findings
    assert (finding.word, finding.line) == ("a.a.s.", FIRST_LINE)
    assert str(finding).startswith(
        f"{books / 'upstream' / UPSTREAM / SOURCE}:{FIRST_LINE}: “A.A.S.”"
    )
    report = "\n".join(result.failures())
    assert (
        "1 failure of the check “initialism”: an initialism that Standard Ebooks"
        in report
    )
    assert "record a deliberate departure with an exceptions.tsv row" in report


def test_an_initialism_the_converter_writes_as_letters_fails(
    t: Transliterator, tmp_path: Path
) -> None:
    # spaCy splits U.N. into letters and periods, and the converter writes each letter as its name, with no proofreading mark.
    books = layout(
        tmp_path,
        '<p>The <abbr epub:type="z3998:initialism">U.N.</abbr> met, and the '
        '<abbr epub:type="z3998:initialism">TV</abbr> was on.</p>',
    )
    result = build(t, books)
    assert not result.unresolved
    first, second = failed(result, INITIALISM)
    assert first.startswith("“U.N.” in “The [U].N. met, and the TV was")
    assert "no fix-up row spells it" in first
    assert (
        "it has 4 Quikscript letters where the source has 2 letters and “..”" in first
    )
    assert second.startswith("“TV” in ") and "no fix-up row spells it" in second
    assert [f.word for f in result.findings] == ["u.n.", "tv"]


def test_an_unresolved_or_kept_initialism_is_left_to_the_other_reports(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        '<p>In <abbr epub:type="z3998:initialism">N.Y.</abbr> the '
        '<abbr epub:type="z3998:initialism" translate="no">C.I.A.</abbr> sat.</p>',
    )
    result = build(t, books)
    assert [u.word for u in result.unresolved] == ["N.Y."]
    assert not result.findings


def test_an_exception_waives_an_initialism_inside_its_phrase(
    t: Transliterator, tmp_path: Path
) -> None:
    paragraph = (
        '<p>The 4000-<abbr epub:type="z3998:initialism">f.s.</abbr> bullet, and '
        'a slower <abbr epub:type="z3998:initialism">f.s.</abbr> figure.</p>'
    )
    books = layout(tmp_path, paragraph)
    rows = {"spelling": [["f.s.", "·Fee·Pea·See", ""]]}
    story_tier(books, "stories", **rows)
    assert len(failed(build(t, books), INITIALISM)) == 2
    # With a phrase, the exception waives the occurrence inside it and no other.
    story_tier(
        books,
        "stories",
        exception=[[INITIALISM, "f.s.", "4000-f.s. bullet", "written as fps"]],
    )
    result = build(t, books)
    (message,) = failed(result, INITIALISM)
    assert "a slower [f.s.] figure" in message
    # With an empty phrase it waives every occurrence in the files of its tier.
    story_tier(books, "stories", exception=[[INITIALISM, "f.s.", "", "written as fps"]])
    result = build(t, books)
    assert result.ok
    assert Kind.EXCEPTION in {rule.kind for rule in result.used}


def test_an_exception_that_waives_nothing_fails_as_an_unused_rule(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    story_tier(books, "stories", exception=[[INITIALISM, "f.s.", "", "written as fps"]])
    tier(
        books / BOOK / "fixups",
        exception=[[FOLDED, "visé", "", "the tool"]],
    )
    result = build(t, books)
    assert not result.ok and not result.findings
    assert [rule.describe() for rule in result.unused] == [
        "exception to “folded” for “visé”",
        "exception to “initialism” for “f.s.”",
    ]
    report = "\n".join(result.failures())
    assert "1 book-tier fix-up rules decided nothing in any file of the book" in report
    assert "exceptions.tsv:2: unused exception to “initialism” for “f.s.”" in report


def test_an_unknown_check_stops_the_build(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    books = layout(tmp_path, "<p>The cat sat.</p>")
    story_tier(books, "stories", exception=[["initialisms", "f.s.", "", "why"]])
    with pytest.raises(FixupError, match="unknown check 'initialisms'; the checks are"):
        build(t, books)
    monkeypatch.setattr(cli, "Transliterator", lambda lexicon: t)
    assert cli.main([SKIP, "--books-dir", str(books)]) == 2
    out = capsys.readouterr().out
    assert (
        f"{BOOK} cannot be built: " in out and "exceptions.tsv:2: unknown check" in out
    )


# --- foreign ---------------------------------------------------------------------


NON = '<p>He said <i xml:lang="fr">non</i> and left.</p>'


def test_a_word_of_a_converted_language_written_from_the_lexicon_fails(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, NON, convert='["fr"]')
    result = build(t, books)
    (message,) = failed(result, FOREIGN)
    assert message == (
        "“non” in “He said [non] and left.”, in an element in fr, is written "
        "·No·Ox·No from the English lexicon"
    )
    assert result.findings[0].word == "non"
    # A language the book does not convert is kept in Latin letters, so nothing was written from anything.
    assert build(t, layout(tmp_path / "kept", NON)).ok


def test_a_word_of_a_converted_language_needs_a_row_of_its_story_tier(
    t: Transliterator, tmp_path: Path
) -> None:
    paragraph = '<p>They chanted <i xml:lang="x-chthonic">fhtagn</i> twice.</p>'
    row = ["fhtagn", "·Fee·Tea·Ah·Gay·No", ""]
    books = layout(tmp_path, paragraph, book={"spelling": [row]})
    (message,) = failed(build(t, books), FOREIGN)
    assert message.endswith(
        f"in an element in x-chthonic, is written ·Fee·Tea·Ah·Gay·No from "
        f"{books / BOOK / 'fixups' / 'spellings.tsv'}:2"
    )
    # The same row in the story's tier was written for this story's word.
    (books / BOOK / "fixups" / "spellings.tsv").unlink()
    story_tier(books, "stories", spelling=[row])
    assert build(t, books).ok


def test_a_story_tier_respelling_or_an_exception_passes_a_lexicon_word(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, NON, convert='["fr"]')
    story_tier(books, "stories", respelling=[["non", "said non", "nɒn", "", ""]])
    assert build(t, books).ok
    other = layout(tmp_path / "other", NON, convert='["fr"]')
    tier(
        other / "fixups",
        exception=[[FOREIGN, "non", "", "English says the French word this way"]],
    )
    result = build(t, other)
    assert result.ok and [rule.tier for rule in result.used] == [0]


# --- folded ----------------------------------------------------------------------


def test_an_accented_word_written_from_a_row_without_the_accent_fails(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>His passport bore the visé, and the café was shut.</p>",
        shared={"alias": [["vise", "vice", "American spelling"]]},
    )
    result = build(t, books)
    # café is folded to a lexicon word, which the decisions file lists and no check fails on.
    (message,) = failed(result, FOLDED)
    assert message == (
        f"“visé” in “His passport bore the [visé], and the café was shut.” is "
        f"written ·Vie·I·See from {books / 'fixups' / 'aliases.tsv'}:2, which it "
        f"reached by its folded key “vise”"
    )
    assert result.findings[0].word == "visé"
    tier(
        books / "fixups",
        exception=[[FOLDED, "visé", "", "the tool, misprinted"]],
    )
    assert build(t, books).ok


def test_an_accented_word_made_a_name_by_a_row_without_the_accent_fails(
    t: Transliterator, tmp_path: Path
) -> None:
    # The lexicon spells sid, so the accented word is folded to a lexicon word, and the names.tsv row for sid gives it the dot.
    books = layout(
        tmp_path,
        "<p>“Síd, you get the camera,” he said.</p>",
        shared={"name": [["sid", "a name"]]},
    )
    result = build(t, books)
    (message,) = failed(result, FOLDED)
    assert message.startswith("“Síd” in “")
    assert message.endswith(
        f"is written dot ·See·It·Day from {books / 'fixups' / 'names.tsv'}:2, which "
        f"it reached by its folded key “sid”"
    )


def test_a_row_keyed_with_the_accent_is_found_before_folding(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>His passport bore the visé.</p>",
        shared={
            "alias": [["vise", "vice", "American spelling"]],
            "pronunciation": [["visé", "NN1", "ˈviːzeɪ", ""]],
        },
    )
    result = build(t, books)
    assert not result.findings
    assert "aliases.tsv:2: unused alias" not in "\n".join(result.failures())


# --- wide-respelling ---------------------------------------------------------------


AGAIN = ["again", "", "əˈɡen", "", "one word said two ways"]


def test_a_respelling_with_no_phrase_in_a_wide_tier_fails(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>He came again.</p>", shared={"respelling": [AGAIN]})
    result = build(t, books)
    (finding,) = result.findings
    assert finding.check == WIDE_RESPELLING and finding.word == "again"
    assert str(finding) == (
        f"{books / 'fixups' / 'respellings.tsv'}:2: respelling “again” has no "
        f"phrase, so it decides every “again” of every story"
    )
    # The same in the book tier, and for a reading.
    other = layout(
        tmp_path / "other",
        "<p>He lived on Thomas St. again.</p>",
        book={"respelling": [AGAIN], "reading": [["st.", "", "street", ""]]},
    )
    assert [f.word for f in build(t, other).findings] == ["again", "st."]


def test_a_phrase_or_the_story_tier_makes_a_respelling_narrow(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>He came again.</p>",
        shared={"respelling": [["again", "came again", "əˈɡen", "", ""]]},
    )
    assert build(t, books).ok
    other = layout(tmp_path / "other", "<p>He came again.</p>")
    story_tier(other, "stories", respelling=[AGAIN])
    assert build(t, other).ok


def test_an_exception_to_a_rule_is_in_the_rules_own_tier(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>He came again.</p>", shared={"respelling": [AGAIN]})
    waiver = [WIDE_RESPELLING, "again", "", "one word said two ways, with one meaning"]
    # In the book tier it does not waive a rule of the collection tier, and it waives nothing.
    tier(books / BOOK / "fixups", exception=[waiver])
    result = build(t, books)
    assert [f.check for f in result.findings] == [WIDE_RESPELLING]
    assert [rule.describe() for rule in result.unused] == [
        "exception to “wide-respelling” for “again”"
    ]
    (books / BOOK / "fixups" / "exceptions.tsv").unlink()
    tier(books / "fixups", exception=[waiver])
    result = build(t, books)
    assert result.ok
    assert sorted(rule.kind.value for rule in result.used) == [
        "exception",
        "respelling",
    ]
    # The check is about a rule, so its exception has no phrase.
    tier(books / "fixups", exception=[[WIDE_RESPELLING, "again", "came again", "why"]])
    with pytest.raises(FixupError, match="its exceptions have an empty phrase"):
        build(t, books)


# --- note-lexicon ------------------------------------------------------------------


def test_the_words_a_note_cites_the_lexicon_for(lexicon: Lexicon) -> None:
    assert cited(lexicon, "-red as in the lexicon’s alfred ˈælfrɪd") == [
        ("alfred", "ˈælfrɪd")
    ]
    assert cited(lexicon, "said as the lexicon’s web") == [("web", "")]
    assert cited(lexicon, "with the stress of the lexicon’s audio-visual") == [
        ("audio-visual", "")
    ]
    assert cited(lexicon, "the lexicon’s space speɪs + port pɔːRt") == [
        ("space", "speɪs")
    ]
    assert cited(lexicon, "as the lexicon writes de facto and ipso facto") == [
        ("de facto", ""),
        ("ipso facto", ""),
    ]
    assert cited(
        lexicon, "as the lexicon spells restaurant ˈrestərɒnt and Rouen ˈruːɒn; nasal"
    ) == [("restaurant", "ˈrestərɒnt"), ("Rouen", "ˈruːɒn")]
    assert cited(lexicon, "as the lexicon spells tsunami, ju-jitsu and satsuma") == [
        ("tsunami", ""),
        ("ju-jitsu", ""),
        ("satsuma", ""),
    ]
    assert cited(lexicon, "+ -ly, as it writes slipperiness") == [("slipperiness", "")]
    assert cited(lexicon, "traversed as the lexicon spells it, stressed on -vers-") == [
        ("traversed", "")
    ]
    assert cited(lexicon, "end + notes as the lexicon has them (end, nəʊts)") == [
        ("end", ""),
        ("notes", "nəʊts"),
    ]
    assert cited(
        lexicon, "un- + glimpsed as the lexicon has it, as it writes unlit ʌnˈlɪt"
    ) == [
        ("unlit", "ʌnˈlɪt"),
        ("glimpsed", ""),
    ]
    assert cited(lexicon, "said as angel, as the lexicon has it") == [("angel", "")]
    assert cited(lexicon, "stressed as antiphony is") == [("antiphony", "")]
    # “the lexicon’s -ing rule” names no word, and neither does a note that cites nothing.
    assert cited(lexicon, "the lexicon’s -ing rule reads -ing as the affix") == []
    assert cited(lexicon, "a surname, said as English says it") == []


def test_a_note_that_cites_the_lexicon_wrongly_fails(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>The audiovisual planetwide zorkish show.</p>",
        shared={
            "pronunciation": [
                ["audiovisual", "AJ0", "ˌɔːdiəʊˈvɪʒuəl", "the lexicon’s audio-visual"],
                ["planetwide", "AJ0", "ˈplænItwaɪd", "the lexicon’s planet ˈplænɪt"],
                [
                    "zorkish",
                    "AJ0",
                    "ˈzɔːRkɪʃ",
                    "-ish as in the lexicon’s english ˈɪŋɡlɪʃ",
                ],
            ]
        },
    )
    result = build(t, books)
    first, second = failed(result, NOTE_LEXICON)
    assert first == (
        "the note of pronunciation “audiovisual” AJ0 cites the lexicon for "
        "“audio-visual”, which the lexicon lacks"
    )
    assert second == (
        "the note of pronunciation “planetwide” AJ0 gives the lexicon’s “planet” as "
        "ˈplænɪt, and the lexicon has ˈplænIt"
    )
    assert [f.line for f in result.findings] == [2, 3]
    tier(
        books / "fixups",
        exception=[
            [NOTE_LEXICON, "audiovisual", "", "the note quotes an older lexicon"],
            [NOTE_LEXICON, "planetwide", "", "the note writes ɪ for the lexicon’s I"],
        ],
    )
    assert build(t, books).ok


def test_the_notes_of_a_story_tier_are_checked_with_its_story(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The zorkish show.</p>")
    row = ["zorkish", "AJ0", "ˈzɔːRkɪʃ", "as the lexicon’s zork"]
    story_tier(books, "stories", pronunciation=[row])
    (finding,) = build(t, books).findings
    assert finding.check == NOTE_LEXICON and "“zork”, which the lexicon lacks" in str(
        finding
    )
    story_tier(books, "stories", exception=[[NOTE_LEXICON, "zorkish", "", "a joke"]])
    assert build(t, books).ok


# --- homophone ---------------------------------------------------------------------


def test_a_pronunciation_with_the_sounds_of_a_lexicon_word_is_spelled_as_it_is(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>Professor Angell met Webb.</p>",
        shared={
            "pronunciation": [
                ["angell", "NP0", "ˈeɪndʒəl", ""],
                ["webb", "NP0", "web", ""],
                ["zorkish", "AJ0", "ˈzɔːRkɪʃ", ""],
            ],
        },
    )
    result = build(t, books)
    # webb is spelled as the lexicon's web, and no lexicon word is said as zorkish.
    (message,) = failed(result, HOMOPHONE)
    assert message == (
        "pronunciation “angell” NP0 ˈeɪndʒəl is spelled ·Eight·No·Jay·Utter·Low, and "
        "the lexicon spells the same sounds another way: angel ·Eight·No·Jay·Low"
    )


def test_the_stress_marks_are_not_compared(lexicon: Lexicon) -> None:
    assert set(lexicon.said("eɪndʒəl")) == {"angel"}
    assert lexicon.said("ˈeɪnˌdʒəl") == lexicon.said("eɪndʒəl")
    assert lexicon.ipas("planet") == {"ˈplænIt"}
    assert lexicon.has("de facto") and not lexicon.has("audio-visual")


# --- the report and the command line -----------------------------------------------


def test_a_failed_check_fails_the_build_and_writes_nothing(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    books = layout(tmp_path, NON, convert='["fr"]', shared={"respelling": [AGAIN]})
    monkeypatch.setattr(cli, "Transliterator", lambda lexicon: t)
    assert cli.main([SKIP, "--books-dir", str(books)]) == 1
    out = capsys.readouterr().out
    assert f"FAILED: {BOOK}" in out
    # The checks are reported in the order of CHECKS, each under its own heading.
    assert out.index("1 failure of the check “foreign”") < out.index(
        "1 failure of the check “wide-respelling”"
    )
    assert "unused respelling “again”" in out
    assert not (books / BOOK / "text").exists()
    tier(
        books / "fixups",
        exception=[
            [FOREIGN, "non", "", "English says it so"],
            [WIDE_RESPELLING, "again", "", "one word said two ways"],
        ],
        respelling=[AGAIN],
    )
    (books / "fixups" / "respellings.tsv").unlink()
    (books / "fixups" / "exceptions.tsv").write_text(
        "check\tword\tphrase\treason\nforeign\tnon\t\tEnglish says it so\n",
        encoding="utf-8",
    )
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert "collection tier: 1 of 1 fix-up rules used" in capsys.readouterr().out


def test_the_committed_books_pass_with_the_exceptions_they_record(
    t: Transliterator,
) -> None:
    root = repo_root() / "books"
    if not any((root / "upstream").glob("*/src")):
        pytest.skip("the upstream repositories are not checked out")
    exceptions = load_fixups([root / "fixups"], CHECKS).of_kind(Kind.EXCEPTION)
    assert all(len(rule.fields["reason"]) > 40 for rule in exceptions)
    # The owner's first case: f.s. written as the modern fps.
    piper = root / "h-beam-piper_short-fiction" / "fixups" / "omnilingual"
    (fs,) = load_fixups([piper], CHECKS).of_kind(Kind.EXCEPTION)
    assert (fs.fields["check"], fs.word, fs.phrase) == (INITIALISM, "f.s.", "")


# --- the advice of the reach report ------------------------------------------------


def test_root_spellings_compare_a_row_with_the_lexicon_word_it_contains(
    lexicon: Lexicon, tmp_path: Path
) -> None:
    directory = tmp_path / "t"
    tier(
        directory,
        pronunciation=[
            ["gamogenetic", "AJ0", "ˌɡæməʊdʒəˈnetɪk", ""],
            ["gamogenetics", "NN2", "ˌɡæməʊdʒɪˈnetɪks", ""],
            ["beryllo", "AJ0", "bəˈrɪləʊ", "said as the lexicon’s beryllium"],
            ["cloudiness", "NN1", "ˈklaʊdɪnəs", "cloudy + -ness"],
        ],
    )
    loaded = load_fixups([directory])
    found = root_spellings(lexicon, loaded, loaded.rules)
    assert [rule.word for rule, _ in found] == ["gamogenetic", "beryllo"]
    assert found[0][1] == (
        "pronunciation “gamogenetic” AJ0 ˌɡæməʊdʒəˈnetɪk is spelled "
        "·Gay·At·May·Owe·Jay·Utter·No·Et·Tea·It·Key, and its word ends with the "
        "lexicon’s “genetic”, which is spelled ·Jay·It·No·Et·Tea·It·Key"
    )
    # The note names beryllium, so beryllo is compared with it and not with beryl, the longest lexicon word it begins with.
    assert "begins as the lexicon’s “beryllium” does" in found[1][1]
    assert "·Bay·It·Roe" in found[1][1] and "·Bay·Utter·Roe" in found[1][1]


# --- the reach report --------------------------------------------------------------


def reaching(tmp_path: Path) -> Path:
    """A book of the cat story, whose upstream collection also has a story of birds and a story of fish that the book does not build."""
    books = layout(
        tmp_path,
        "<p>The mate came again.</p>",
        convert='["fr"]',
        shared={
            "respelling": [AGAIN],
            "exception": [[WIDE_RESPELLING, "again", "", "one word said two ways"]],
            "name": [["zork", ""]],
        },
        book={"respelling": [["mate", "", "meɪt", "", "the ship’s officer"]]},
    )
    tier(
        books / BOOK / "fixups",
        exception=[[WIDE_RESPELLING, "mate", "", "always the English word"]],
    )
    write_upstream(
        books,
        {
            BIRDS: birds(
                "<p>The birds drank mate again and again.</p>",
                '<p>One said <i xml:lang="fr">non</i> to the xyzzy.</p>',
            ),
            "src/epub/text/fish.xhtml": birds("<p>The first mate fished.</p>").replace(
                "Birds", "Fish"
            ),
            "src/epub/text/endnotes.xhtml": birds("<p>A note, again.</p>"),
            "src/epub/text/imprint.xhtml": birds("<p>An imprint, again.</p>"),
        },
    )
    return books


def test_the_unbuilt_stories_are_the_other_text_files_of_the_upstream_repository(
    tmp_path: Path,
) -> None:
    books = reaching(tmp_path)
    book = load_book(books / BOOK)
    # The source, the endnotes and the files of the front and back matter are left out.
    assert [path.name for path in reach.unbuilt(books, book)] == [
        "birds.xhtml",
        "fish.xhtml",
    ]


def test_a_story_is_converted_with_the_two_wide_tiers_and_its_decisions_are_counted(
    t: Transliterator, tmp_path: Path
) -> None:
    books = reaching(tmp_path)
    book = load_book(books / BOOK)
    fixups = t.compile(load_fixups(reach.tiers(books, book), CHECKS))
    story = reach.story_reach(
        t, book, fixups, books / "upstream" / UPSTREAM / BIRDS, excerpts=1
    )
    assert (story.story, story.unresolved, story.occurrences) == ("birds", 1, 1)
    assert story.doubtful is None
    assert story.findings == {FOREIGN: 1}
    again = f"{books / 'fixups' / 'respellings.tsv'}:2"
    mate = f"{books / BOOK / 'fixups' / 'respellings.tsv'}:2"
    assert story.counts == {again: 2, mate: 1}
    (hit,) = story.hits[mate]
    # The drink, written as the English word: the sentence that shows the rule is too wide.
    assert hit.excerpt == "The birds drank [mate] again and again."
    assert hit.written == "no dot ·May·Eight·Tea" and hit.line == 12
    assert len(story.hits[again]) == 1


def test_with_the_second_readings_a_storys_doubtful_words_are_counted(
    t: Transliterator, tmp_path: Path
) -> None:
    books = reaching(tmp_path)
    write_upstream(
        books,
        {
            BIRDS: birds(
                "<p>He said that it rained.</p>", "<p>She said that it snowed.</p>"
            )
        },
    )
    book = load_book(books / BOOK)
    fixups = t.compile(load_fixups(reach.tiers(books, book), CHECKS))
    parser = pipeline(MODEL, parser=True)

    class Second(SecondOpinion):
        """A stand-in for the second readings that tags every that as a determiner."""

        def __init__(self) -> None:
            pass

        def read(self, texts):  # type: ignore[no-untyped-def]
            found = []
            for text in texts:
                doc = parser(text)
                for token in doc:
                    if token.text == "that":
                        token.tag_ = "DT"
                found.append(Reading(doc, parser(text)))
            return found

    path = books / "upstream" / UPSTREAM / BIRDS
    assert reach.story_reach(t, book, fixups, path).doubtful is None
    story = reach.story_reach(t, book, fixups, path, second=Second())
    assert story.doubtful == 2
    lines = reach.book_report(book, fixups.fixups, [story])
    assert (
        "  story: words, unresolved words (occurrences), doubtful words, initialism, foreign, folded"
        in lines
    )
    assert lines[-2:] == [
        "    birds: 12, 0 (0), 2, 0, 0, 0",
        "    total: 12, 0 (0), 2, 0, 0, 0",
    ]


def test_the_report_lists_each_rule_with_its_stories_and_each_story_with_its_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = reaching(tmp_path)
    assert reach.main([SKIP, "--books-dir", str(books), "--jobs", "1"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == (
        f"{BOOK}: 2 unbuilt stories, converted with the collection tier and the "
        f"book tier; 2 of 3 rules decide a word in one"
    )
    assert out[1] == (
        f"  {books / 'fixups' / 'respellings.tsv'}:2: respelling “again”: 2 words "
        f"in 1 stories: birds ×2"
    )
    assert out[2] == (
        "    birds:12: “The birds drank mate [again] and again.” written "
        "no dot ·Utter·Gay·Et·No"
    )
    assert "respelling “mate”: 2 words in 2 stories: birds ×1, fish ×1" in out[4]
    assert (
        "    fish:12: “The first [mate] fished.” written no dot ·May·Eight·Tea" in out
    )
    table = out[
        out.index(
            "  story: words, unresolved words (occurrences), initialism, foreign, folded"
        ) :
    ]
    assert table[1:] == [
        "    birds: 15, 1 (1), 0, 1, 0",
        "    fish: 6, 0 (0), 0, 0, 0",
        "    total: 21, 1 (1), 0, 1, 0",
    ]


def test_the_report_can_be_limited_to_rules_and_stories(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = reaching(tmp_path)
    args = [SKIP, "--books-dir", str(books), "--jobs", "1"]
    assert (
        reach.main([*args, "--rule", "mate", "--story", "fish", "--excerpts", "0"]) == 0
    )
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith(
        "1 unbuilt stories, converted with the collection tier and the book tier; 1 of 1 rules decide a word in one"
    )
    assert "respelling “mate”: 1 words in 1 stories: fish ×1" in out[1]
    assert out[2].startswith("  story: words")
    assert reach.main([*args, "--rule", "respellings.tsv:2", BOOK]) == 0
    assert capsys.readouterr().out.count("respelling “") == 2


def test_the_report_cannot_be_made_without_the_upstream_repository(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = reaching(tmp_path)
    assert reach.main([SKIP, "--books-dir", str(books), "missing"]) == 2
    assert "the reach report cannot be made: " in capsys.readouterr().out
    (books / "fixups" / "exceptions.tsv").write_text(
        "check\tword\tphrase\treason\nnope\tagain\t\twhy\n", encoding="utf-8"
    )
    assert reach.main([SKIP, "--books-dir", str(books)]) == 2
    assert "unknown check 'nope'" in capsys.readouterr().out


def test_reach_is_a_command_of_the_package_and_not_part_of_make_check() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "qslex.books", "reach", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "usage: python -m qslex.books reach" in done.stdout
    assert "--rule" in done.stdout and "--story" in done.stdout
    makefile = (repo_root() / "Makefile").read_text(encoding="utf-8")
    assert "reach" not in makefile
