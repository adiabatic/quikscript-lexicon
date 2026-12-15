"""The decisions files and the check of doubtful words (qslex.books.decisions, qslex.books.second), against the fake books of tests/test_books.py.

Most tests here build with a stand-in for the second readings, `Second`, which reads each run with en_core_web_sm alone and changes the tags and entities a test names. So they need neither en_core_web_trf nor PyTorch, and they do not depend on what the transformer model says of a sentence. The tests at the end load the transformer model.
"""

import ast
import csv
import io
import tomllib
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

import pytest

pytest.importorskip("spacy")

from spacy.language import Language  # noqa: E402
from spacy.tokens import Doc, Token  # noqa: E402
from test_books import (  # noqa: E402
    BOOK,
    FIRST_LINE,
    SOURCE,
    UPSTREAM,
    layout,
    qs,
    story_tier,
)

from qslex.books import cli, second  # noqa: E402
from qslex.books.build import BookBuild, build_book  # noqa: E402
from qslex.books.decisions import HEADER, letter_names  # noqa: E402
from qslex.books.manifest import load_book  # noqa: E402
from qslex.books.second import (  # noqa: E402
    SKIP,
    Reading,
    SecondOpinion,
    SecondOpinionError,
    at,
    implied,
    tense,
    that_form,
    word_class,
)
from qslex.latin2qs import MODEL, Options, Transliterator, pipeline  # noqa: E402
from qslex.readlex import repo_root  # noqa: E402

FILE = "stories.tsv"
THAT_SIGN = "·They·Tea"
THAT_FULL = "·They·At·Tea"


@pytest.fixture(scope="module")
def t() -> Transliterator:
    return Transliterator()


@pytest.fixture(scope="module")
def parser() -> Language:
    return pipeline(MODEL, parser=True)


class Second(SecondOpinion):
    """A stand-in for the second readings. Its “transformer” reading is en_core_web_sm's own, so it agrees with the converter about every tag and entity, except that a token whose text is in `tags` gets the tag given there, and with `entities` false the reading has no named entity."""

    def __init__(
        self,
        parser: Language,
        tags: Mapping[str, str] | None = None,
        entities: bool = True,
    ) -> None:
        self.parser = parser
        self.tags = dict(tags or {})
        self.entities = entities

    def read(self, texts: Sequence[str]) -> list[Reading]:
        readings = []
        for text in texts:
            transformer = self.parser(text)
            for token in transformer:
                if token.text in self.tags:
                    token.tag_ = self.tags[token.text]
            if not self.entities:
                transformer.set_ents([], default="outside")
            readings.append(Reading(transformer, self.parser(text)))
        return readings


def rows(build: BookBuild, name: str = FILE) -> list[dict[str, str]]:
    """The rows of one of a build's decisions files."""
    reader = csv.DictReader(
        io.StringIO(build.decisions[name]), delimiter="\t", quoting=csv.QUOTE_NONE
    )
    assert tuple(reader.fieldnames or ()) == HEADER
    return list(reader)


def of(found: list[dict[str, str]], word: str, kind: str = "") -> list[dict[str, str]]:
    return [
        row
        for row in found
        if row["word"] == word and (not kind or row["kind"] == kind)
    ]


def build(
    t: Transliterator, books: Path, opinion: SecondOpinion | None = None
) -> BookBuild:
    return build_book(load_book(books / BOOK), t, books, second=opinion)


# --- the rows -----------------------------------------------------------------


def test_a_word_the_tag_decided_has_a_row_with_what_was_chosen_and_the_alternative(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>He will record a record that they found.</p>")
    found = rows(build(t, books))
    verb, noun = of(found, "record", "tag")
    assert verb["line"] == str(FIRST_LINE)
    assert verb["excerpt"] == "He will [record] a record that they found."
    assert verb["chosen"].startswith("rɪˈkɔːRd ·Roe·It·Key·Awe·Roe·Day (")
    assert "VVI" in verb["chosen"]
    assert verb["alternatives"].startswith("ˈrekɔːRd ·Roe·Et·Key·Awe·Roe·Day (NN1")
    assert verb["evidence"] == "tag VB"
    assert verb["flags"] == ""
    assert noun["excerpt"] == "He will record a [record] that they found."
    assert noun["chosen"].startswith("ˈrekɔːRd ")
    assert noun["evidence"] == "tag NN"
    # The two rows of that have one IPA, so the letter names and the C5 tags are what tells them apart. spaCy tags the relative WDT, which is read as the conjunction's row.
    (that,) = of(found, "that", "tag")
    assert that["chosen"] == f"ðæt {THAT_SIGN} (AJ0, AV0, CJT)"
    assert that["alternatives"] == f"ðæt {THAT_FULL} (DT0)"
    assert that["evidence"] == "tag WDT (read as IN)"


def test_the_article_and_a_word_with_one_spelling_have_no_row(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>A cat sat on a mat.</p>")
    found = rows(build(t, books))
    assert not of(found, "A") and not of(found, "a")
    assert not of(found, "cat")
    # sat has a second spelling, the initialism SAT, so the tag decided it.
    assert [row["kind"] for row in of(found, "sat")] == ["tag"]


def test_an_ambiguous_word_has_no_row_because_the_build_reports_it(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The wind blew.</p>")
    result = build(t, books)
    assert [u.word for u in result.unresolved] == ["wind"]
    assert not of(rows(result), "wind")


def test_a_respelling_and_a_reading_have_rows_that_name_the_rule(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>The wind blew down Baker St. all night.</p>",
        book={"reading": [["st.", "Baker St.", "street", ""]]},
    )
    story_tier(books, "stories", respelling=[["wind", "The wind blew", "wɪnd", "", ""]])
    found = rows(build(t, books))
    (wind,) = of(found, "wind")
    assert wind["kind"] == "respelling"
    assert wind["chosen"].startswith("wɪnd ·Way·It·No·Day (")
    assert wind["alternatives"].startswith("waɪnd ·Way·I·No·Day (")
    assert wind["evidence"].endswith("fixups/stories/respellings.tsv:2")
    assert wind["flags"] == ""
    (street,) = of(found, "St.", "reading")
    assert street["chosen"].startswith("striːt ·See·Tea·Roe·Eat·Tea (")
    assert street["evidence"].endswith(f"{BOOK}/fixups/readings.tsv:2")
    # The reading has a phrase, so it is not a rule that applies wherever the word is.
    assert street["flags"] == ""


def test_a_rule_of_a_wide_tier_with_no_phrase_has_a_row_for_each_piece_it_decides(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>The zorf saw a blick again in the Glen.</p>",
        "<p>“Sid, you get the camera,” he said.</p>",
        shared={
            "pronunciation": [["zorf", "NN1", "zɔːRf", ""]],
            "respelling": [["again", "", "əˈɡen", "", ""]],
            "name": [["sid", ""]],
        },
        book={
            "dot": [["glen", "", "no", ""], ["zorf", "The zorf saw", "no", ""]],
        },
    )
    story_tier(books, "stories", pronunciation=[["blick", "NN1", "blɪk", ""]])
    found = rows(build(t, books))
    (zorf,) = of(found, "zorf")
    assert zorf["kind"] == "pronunciation"
    assert zorf["chosen"] == "zɔːRf ·Zoo·Awe·Roe·Fee (NN1)"
    assert zorf["evidence"].endswith("books/fixups/pronunciations.tsv:2")
    assert zorf["flags"] == "wide"
    (again,) = of(found, "again")
    assert (again["kind"], again["flags"]) == ("respelling", "wide")
    # spaCy marks no entity for this Sid, so the names row gives the dot.
    (name,) = of(found, "Sid")
    assert (name["kind"], name["flags"]) == ("name", "wide")
    assert (name["chosen"], name["alternatives"]) == ("dot", "no dot")
    assert name["evidence"].endswith("books/fixups/names.tsv:2")
    (glen,) = of(found, "Glen")
    assert (glen["kind"], glen["chosen"], glen["flags"]) == ("dot", "no dot", "wide")
    # A story-tier rule is written for its story, and a dots row with a phrase applies only there, so neither has a row.
    assert not of(found, "blick")


def test_an_initials_row_has_no_row_because_it_applies_only_before_its_name(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>He met H. Beam there.</p>",
        shared={"initial": [["H", "beam", "·He", ""]]},
    )
    assert not of(rows(build(t, books)), "H")


def test_namer_dots_that_rest_on_spacy_alone_have_rows(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>At Rome, Jack met Dr. Zorf and a French girl.</p>",
        "<p>Zorf laughed at the Martian sky.</p>",
        shared={"pronunciation": [["zorf", "NN1", "zɔːRf", ""]]},
    )
    found = rows(build(t, books))
    (rome,) = of(found, "Rome")
    assert (rome["kind"], rome["chosen"], rome["alternatives"]) == (
        "dot-entity",
        "dot",
        "no dot",
    )
    assert rome["evidence"] == "entity GPE “Rome”; tag NNP"
    (jack,) = of(found, "Jack")
    assert jack["kind"] == "dot-entity"
    # jack is also a common noun in the lexicon, so the entity is all that makes it a name.
    assert jack["evidence"] == "entity PERSON “Jack”; tag NNP; also a common word"
    assert [row["kind"] for row in of(found, "French")] == ["no-dot-norp"]
    (french,) = of(found, "French")
    assert (french["chosen"], french["alternatives"]) == ("no dot", "dot")
    assert french["evidence"] == "entity NORP “French”; tag JJ"


def test_a_capitalized_word_with_no_dot_and_no_rule_has_a_row(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>He joined the Service and read the notes each day.</p>",
        "<p>Then he left.</p>",
    )
    found = rows(build(t, books))
    paragraphs = {str(FIRST_LINE), str(FIRST_LINE + 1)}
    kinds = {
        row["word"]: row["kind"]
        for row in found
        if row["kind"].startswith("no-") and row["line"] in paragraphs
    }
    # spaCy tags Service a proper noun and puts it in no entity, so it has no dot, and nothing but the tag says whether it is a name.
    assert kinds == {"Service": "no-dot-nnp"}
    # He and Then begin their sentences and are not tagged as proper nouns, so their capitals say nothing.
    assert not of(found, "He") and not of(found, "Then")


def test_a_dots_row_or_a_name_row_takes_a_word_out_of_the_dot_rows(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>At Rome, he joined the Service.</p>",
        book={
            "dot": [
                ["rome", "At Rome", "yes", ""],
                ["service", "the Service", "no", ""],
            ]
        },
    )
    found = rows(build(t, books))
    assert not of(found, "Rome") and not of(found, "Service")


def test_a_word_a_rules_row_gives_back_has_the_row_of_what_the_rules_decide(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>At Rome, he joined the Service.</p>",
        shared={"dot": [["rome", "", "no", ""]]},
        book={"dot": [["rome", "", "rules", ""]]},
    )
    found = rows(build(t, books))
    # The entity gives the dot again, and the book tier's row with no phrase is listed as any wide row is.
    assert {
        (row["kind"], row["chosen"], row["flags"]) for row in of(found, "Rome")
    } == {
        ("dot-entity", "dot", ""),
        ("dot", "dot", "wide"),
    }


def test_a_title_dotted_for_the_tag_of_the_next_word_has_a_row(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>“You have a word, Dr. Dane.”</p>")
    found = rows(build(t, books))
    (title,) = of(found, "Dr.")
    if title["kind"] == "dot-title":
        assert title["evidence"] == "tag NNP; a title before “Dane”, tagged NNP"
    else:
        # spaCy can mark “Dr. Dane” as a person, and then the entity gives the dot.
        assert title["kind"] == "dot-entity"


def test_a_compound_title_has_its_row_on_its_first_word(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>The flight was led by Flight Lieutenant Brown.</p>")
    found = rows(build(t, books))
    (title,) = of(found, "Flight")
    assert (title["kind"], title["chosen"]) == ("dot-title", "dot")
    assert title["evidence"] == (
        "tag NNP; the title “Flight Lieutenant” before “Brown”, tagged NNP"
    )
    assert not of(found, "Lieutenant", "dot-title")


def test_the_forms_before_to_the_dropped_apostrophe_and_a_letter_have_rows(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>It was supposed to slide over the boys’ table.</p>",
    )
    found = rows(build(t, books))
    (supposed,) = of(found, "supposed")
    assert supposed["kind"] == "before-to"
    assert supposed["chosen"] == "səˈpəʊst ·See·Utter·Pea·Owe·See·Tea"
    assert supposed["alternatives"].startswith("səˈpəʊzd ·See·Utter·Pea·Owe·Zoo·Day (")
    assert supposed["evidence"] == "after a form of be, “was”, tagged VBD"
    (apostrophe,) = of(found, "’")
    assert apostrophe["kind"] == "apostrophe"
    assert apostrophe["excerpt"] == "supposed to slide over the boys[’] table."
    assert (apostrophe["chosen"], apostrophe["alternatives"]) == ("nothing", "’")


def test_a_letter_that_could_be_a_word_has_a_row(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>He wrote the letter A on the wall.</p>")
    found = rows(build(t, books))
    (letter,) = of(found, "A")
    assert letter["kind"] == "letter"
    assert letter["chosen"].endswith("·Eight (ZZ0)")
    assert letter["alternatives"].startswith("the word ə ·Utter (")


def test_a_word_written_in_full_for_its_tag_or_entity_has_a_row(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>He drove to Stratford on Avon by night.</p>")
    found = rows(build(t, books))
    on = of(found, "on")
    if on:
        assert on[0]["kind"] == "full-form"
        assert on[0]["alternatives"] == "·Ox"
    else:
        # Without the entity, on is the §III contraction, which is no decision.
        assert qs("·Ox") in build(t, books).files["stories.xhtml"]


def test_a_file_has_its_rows_in_the_order_of_the_text_and_the_upstream_lines(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>He will record it.</p>",
        "<p>They read the record.</p>",
    )
    result = build(t, books)
    found = [row for row in rows(result) if row["word"] == "record"]
    assert [row["line"] for row in found] == [str(FIRST_LINE), str(FIRST_LINE + 1)]
    # Every file of the text has a decisions file, the front and back matter included.
    assert set(result.decisions) == {
        name.replace(".xhtml", ".tsv") for name in result.files
    }
    for text in result.decisions.values():
        assert text.startswith("\t".join(HEADER) + "\n") and text.endswith("\n")
        assert all(line.count("\t") == len(HEADER) - 1 for line in text.splitlines())


def test_two_builds_give_the_same_decisions(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>At Rome, Jack said that he would record it.</p>")
    opinion = Second(parser, {"that": "DT"})
    assert build(t, books, opinion).decisions == build(t, books, opinion).decisions


def test_the_decisions_do_not_depend_on_the_second_readings(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    # A committed file has to be the same on every machine, and the second readings come from models whose output can differ between machines. So a reading that disagrees about a tag, a letter and every entity changes no byte of the file.
    books = layout(
        tmp_path,
        "<p>At Rome, Jack said that he would record it.</p>",
        "<p>He wrote the letter A on the wall, and read it again.</p>",
    )
    story_tier(
        books, "stories", respelling=[["read", "and read it", "red", "", "the past"]]
    )
    without = build(t, books)
    agreeing = build(t, books, Second(parser))
    differing = build(
        t, books, Second(parser, {"that": "DT", "A": "DT", "read": "VB"}, False)
    )
    assert without.decisions == agreeing.decisions == differing.decisions
    assert differing.doubtful and differing.disagreements
    assert not without.doubtful and not without.disagreements
    for text in without.decisions.values():
        assert "trf" not in text and "parse" not in text
    assert {row["flags"] for row in rows(without)} <= {"", "wide"}


def test_letter_names_are_written_for_private_use_letters_only() -> None:
    assert letter_names(qs("·They·At·Tea")) == "·They·At·Tea"
    assert letter_names("21" + qs("·See·Tea")) == "21·See·Tea"


# --- a word looked up by its folded key -----------------------------------------


def test_a_word_looked_up_by_its_folded_key_has_a_row(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(
        tmp_path,
        "<p>She sat in a café by the façade and held it in a visé.</p>",
        shared={"alias": [["vise", "vice", "American spelling"]]},
    )
    found = rows(build(t, books))
    # The lexicon has façade with its accent, so it is looked up as written and has no row.
    assert not of(found, "façade")
    (cafe,) = of(found, "café", "folded")
    assert cafe["chosen"].startswith("ˈkæfeɪ ·Key·At·Fee·Eight (")
    assert cafe["evidence"] == "“café” looked up as “cafe”; the lexicon"
    assert cafe["flags"] == ""
    (vise,) = of(found, "visé", "folded")
    assert vise["chosen"].startswith("vaɪs ·Vie·I·See (")
    assert vise["evidence"] == (
        f"“visé” looked up as “vise”; {books / 'fixups' / 'aliases.tsv'}:2"
    )
    # The alias is a rule of a wide tier with no phrase, so it has its own row too.
    assert of(found, "visé", "alias")[0]["flags"] == "wide"


# --- the check of doubtful words ----------------------------------------------


SAID_THAT = "<p>He said that it rained.</p>"


def test_without_the_second_readings_nothing_is_doubtful(
    t: Transliterator, tmp_path: Path
) -> None:
    books = layout(tmp_path, SAID_THAT)
    result = build(t, books)
    assert result.ok and not result.doubtful and not result.disagreements
    assert result.readings_summary() == "" and result.second_readings() == []


def test_a_word_the_other_tag_writes_another_way_is_doubtful(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, SAID_THAT)
    assert build(t, books, Second(parser)).ok
    result = build(t, books, Second(parser, {"that": "DT"}))
    # The row of the decisions file has the converter's own tag and nothing of the other reading.
    (that,) = of(rows(result), "that")
    assert (that["kind"], that["evidence"], that["flags"]) == ("tag", "tag IN", "")
    assert not result.ok
    (doubt,) = result.doubtful
    assert doubt.word == "that"
    assert doubt.written == f"ðæt {THAT_SIGN} (AJ0, AV0, CJT)"
    assert doubt.evidence == f"tag IN; trf tag DT writes {THAT_FULL}"
    assert doubt.places == ((FIRST_LINE, "He said [that] it rained."),)
    report = "\n".join(result.failures())
    assert "1 doubtful words (1 occurrences)" in report
    assert (
        f"“that”, written ðæt {THAT_SIGN} (AJ0, AV0, CJT): tag IN; trf tag DT" in report
    )
    assert f"line {FIRST_LINE}: “He said [that] it rained.”" in report
    assert "can differ between machines" in report
    assert "are in no committed file" in report


def test_a_tag_that_selects_no_one_spelling_is_a_disagreement(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, SAID_THAT)
    result = build(t, books, Second(parser, {"that": "WRB"}))
    (doubt,) = result.doubtful
    assert doubt.evidence == "tag IN; trf tag WRB selects no one spelling"


def test_a_tag_that_selects_the_same_spelling_is_no_disagreement(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, SAID_THAT)
    # The relative's tag is read as the conjunction's row, which is the row the converter's tag chose.
    result = build(t, books, Second(parser, {"that": "WDT"}))
    assert result.ok and not result.doubtful and not result.disagreements


def test_occurrences_written_and_flagged_alike_are_one_entry(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, SAID_THAT, "<p>She said that it snowed.</p>")
    result = build(t, books, Second(parser, {"that": "DT"}))
    (doubt,) = result.doubtful
    assert [line for line, _ in doubt.places] == [FIRST_LINE, FIRST_LINE + 1]
    assert doubt.lines()[0].startswith("“that” ×2, written ")
    assert "2 doubtful words" not in "\n".join(result.failures())


def test_a_respelling_clears_a_doubtful_word_and_the_disagreement_is_still_listed(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, SAID_THAT)
    story_tier(
        books, "stories", respelling=[["that", "said that it", "ðæt", "CJT", ""]]
    )
    result = build(t, books, Second(parser, {"that": "DT"}))
    # The respelling chooses what the tag chose, and it still counts as used and decides the word.
    assert result.ok and not result.doubtful
    (that,) = of(rows(result), "that")
    assert that["kind"] == "respelling"
    assert that["chosen"] == f"ðæt {THAT_SIGN} (AJ0, AV0, CJT)"
    # The row says what the converter's own tag would write, and nothing of the other reading.
    assert that["evidence"].endswith(
        f"respellings.tsv:2; tag IN alone writes {THAT_SIGN}"
    )
    assert that["flags"] == ""
    ((file, found),) = result.disagreements
    assert file.endswith(SOURCE)
    assert (found.kind, found.signals, found.doubtful) == (
        "respelling",
        ("trf",),
        False,
    )
    assert found.evidence.endswith(f"trf tag DT writes {THAT_FULL}")
    assert "0 namer dots" in result.readings_summary()
    assert "1 words that a respelling decided" in result.readings_summary()
    heading, where, line = result.second_readings()
    assert heading.startswith("1 places where a second reading disagrees")
    assert where.strip().endswith(SOURCE)
    assert line.strip().startswith(
        f"line {FIRST_LINE}: “that” in “He said [that] it rained.”: respelling, ðæt"
    )


def test_a_word_the_parse_reads_another_way_is_doubtful(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    # The converter's tag for separate is an adjective's. The parser of the same model gives it the label of a clause, which is evidence of a verb.
    books = layout(
        tmp_path, "<p>Totally separate and apart, its very material was a mystery.</p>"
    )
    result = build(t, books, Second(parser))
    (separate,) = of(rows(result), "separate")
    assert separate["kind"] == "tag"
    assert separate["chosen"].startswith("ˈsepərət ")
    assert "parse" not in separate["evidence"] and separate["flags"] == ""
    (doubt,) = result.doubtful
    assert doubt.word == "separate" and "parse verb: " in doubt.evidence


def test_a_letter_the_other_tag_reads_as_a_word_is_listed_and_does_not_fail(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>He wrote the letter A on the wall.</p>")
    result = build(t, books, Second(parser, {"A": "DT"}))
    (letter,) = of(rows(result), "A")
    assert (letter["kind"], letter["flags"]) == ("letter", "")
    assert result.ok
    # The A of “A. Author” in the front and back matter is listed too.
    (found,) = [d for file, d in result.disagreements if file.endswith(SOURCE)]
    assert (found.kind, found.signals) == ("letter", ("trf",))
    assert found.evidence.endswith("trf tag DT writes ·Utter")
    letters = sum(d.kind == "letter" for _, d in result.disagreements)
    assert f"{letters} letters that could be words" in result.readings_summary()


def test_a_dot_the_other_entities_would_change_is_listed_and_does_not_fail(
    t: Transliterator, parser: Language, tmp_path: Path
) -> None:
    books = layout(tmp_path, "<p>At Rome, Jack met a French girl.</p>")
    assert not build(t, books, Second(parser)).disagreements
    result = build(t, books, Second(parser, entities=False))
    (rome,) = of(rows(result), "Rome")
    assert rome["evidence"] == "entity GPE “Rome”; tag NNP" and rome["flags"] == ""
    assert result.ok
    # French has no dot with or without the entities, so the other reading changes nothing there.
    found = {d.word: d for _, d in result.disagreements}
    assert "French" not in found
    assert found["Rome"].signals == ("trf-entity",)
    assert found["Rome"].evidence == "entity GPE “Rome”; tag NNP; trf no entity"
    assert f"{len(found)} namer dots that" in result.readings_summary()


# --- the dependency parse -------------------------------------------------------


def parsed(
    parser: Language,
    words: list[str],
    tags: list[str],
    heads: list[int],
    deps: list[str],
    pos: list[str] | None = None,
) -> Doc:
    """A Doc with a dependency parse written by hand, so the mapping is tested without the parser."""
    return Doc(parser.vocab, words=words, tags=tags, heads=heads, deps=deps, pos=pos)


def spellings(t: Transliterator, key: str, tags: Collection[str]) -> list[str]:
    found = t.rows(key) or []
    return [t.row_spelling(row, Options()) for row in found if row["tag"] in tags]


def implies(t: Transliterator, token: Token, key: str) -> str:
    return letter_names(
        implied(token, key, lambda tags: spellings(t, key, tags)).spelling
    )


def test_the_form_of_that_follows_its_label(
    t: Transliterator, parser: Language
) -> None:
    # “that book fell”: a determiner.
    doc = parsed(
        parser,
        ["that", "book", "fell"],
        ["DT", "NN", "VBD"],
        [1, 2, 2],
        ["det", "nsubj", "ROOT"],
    )
    assert that_form(doc[0]) == ("dem", "det")
    assert implies(t, doc[0], "that") == THAT_FULL
    # “said that it rained”: a complementizer.
    doc = parsed(
        parser,
        ["said", "that", "it", "rained"],
        ["VBD", "IN", "PRP", "VBD"],
        [0, 3, 3, 0],
        ["ROOT", "mark", "nsubj", "ccomp"],
    )
    assert that_form(doc[1]) == ("sign", "mark")
    assert implies(t, doc[1], "that") == THAT_SIGN
    # “the storm that came”: the first word of a relative clause.
    doc = parsed(
        parser,
        ["the", "storm", "that", "came"],
        ["DT", "NN", "WDT", "VBD"],
        [1, 1, 3, 1],
        ["det", "ROOT", "nsubj", "relcl"],
    )
    assert that_form(doc[2]) == ("sign", "nsubj, first word of a relcl")
    assert implies(t, doc[2], "that") == THAT_SIGN
    # “thinking that would do”: the subject of a clause that is no relative clause is the pronoun.
    doc = parsed(
        parser,
        ["thinking", "that", "would", "do"],
        ["VBG", "DT", "MD", "VB"],
        [0, 3, 3, 0],
        ["ROOT", "nsubj", "aux", "ccomp"],
    )
    assert that_form(doc[1]) == ("dem", "nsubj")
    assert implies(t, doc[1], "that") == THAT_FULL
    # “wait that long”: contractions.tsv gives the adverb the contraction.
    doc = parsed(
        parser,
        ["wait", "that", "long"],
        ["VB", "RB", "RB"],
        [0, 2, 0],
        ["ROOT", "advmod", "advmod"],
    )
    assert that_form(doc[1]) == ("sign", "advmod")
    # A label with no reading implies nothing.
    doc = parsed(parser, ["that", "one"], ["DT", "CD"], [1, 1], ["dep", "ROOT"])
    assert that_form(doc[0]) == ("", "dep")
    assert implies(t, doc[0], "that") == ""


def test_the_class_of_a_word_follows_its_label_and_its_children(
    t: Transliterator, parser: Language
) -> None:
    # “the record fell”: a determiner under it is evidence of a noun.
    doc = parsed(
        parser,
        ["the", "record", "fell"],
        ["DT", "NN", "VBD"],
        [1, 2, 2],
        ["det", "nsubj", "ROOT"],
    )
    assert word_class(doc[1]) == "noun"
    assert implies(t, doc[1], "record") == "·Roe·Et·Key·Awe·Roe·Day"
    # “they record it”: a subject under it is evidence of a verb.
    doc = parsed(
        parser,
        ["they", "record", "it"],
        ["PRP", "VBP", "PRP"],
        [1, 1, 1],
        ["nsubj", "ROOT", "dobj"],
    )
    assert word_class(doc[1]) == "verb"
    assert implies(t, doc[1], "record") == "·Roe·It·Key·Awe·Roe·Day"
    # Evidence of two classes, or of none, implies nothing.
    doc = parsed(
        parser,
        ["the", "record", "it"],
        ["DT", "NN", "PRP"],
        [1, 1, 1],
        ["det", "ROOT", "dobj"],
    )
    assert word_class(doc[1]) == ""
    assert implies(t, doc[1], "record") == ""


def test_a_pronoun_with_the_label_of_a_noun_implies_nothing(
    t: Transliterator, parser: Language
) -> None:
    # “told us”: the object's label is a noun's, and the noun rows of us spell the initialism US. Without the rule for pronouns, the parse would imply that spelling for every us.
    doc = parsed(parser, ["told", "us"], ["VBD", "PRP"], [0, 0], ["ROOT", "dobj"])
    assert word_class(doc[1]) == "noun"
    found = implied(doc[1], "us", lambda tags: spellings(t, "us", tags))
    assert found.spelling == ""
    assert found.why == "dobj, which a pronoun has too"
    # The noun rows alone would have given one spelling, which is what the rule withholds.
    assert len(set(spellings(t, "us", {"NN", "NNS"}))) == 1


def test_the_tense_of_read_follows_its_auxiliary_and_its_subject(
    t: Transliterator, parser: Language
) -> None:
    past, base = "·Roe·Et·Day", "·Roe·Eat·Day"
    # “he had read it”: a form of have before it.
    doc = parsed(
        parser,
        ["he", "had", "read", "it"],
        ["PRP", "VBD", "VBN", "PRP"],
        [2, 2, 2, 2],
        ["nsubj", "aux", "ROOT", "dobj"],
        ["PRON", "AUX", "VERB", "PRON"],
    )
    assert tense(doc[2]) == ("past", "after had")
    assert implies(t, doc[2], "read") == past
    # “they will read it”: a modal before it.
    doc = parsed(
        parser,
        ["they", "will", "read", "it"],
        ["PRP", "MD", "VB", "PRP"],
        [2, 2, 2, 2],
        ["nsubj", "aux", "ROOT", "dobj"],
        ["PRON", "AUX", "VERB", "PRON"],
    )
    assert tense(doc[2]) == ("base", "after will")
    assert implies(t, doc[2], "read") == base
    # “she read it”: the present of a singular subject would be reads.
    doc = parsed(
        parser,
        ["she", "read", "it"],
        ["PRP", "VBP", "PRP"],
        [1, 1, 1],
        ["nsubj", "ROOT", "dobj"],
        ["PRON", "VERB", "PRON"],
    )
    assert tense(doc[1]) == ("past", "subject she")
    assert implies(t, doc[1], "read") == past
    # “the document I read was long”: a relative clause takes the tense of the verb above it.
    doc = parsed(
        parser,
        ["the", "document", "I", "read", "was", "long"],
        ["DT", "NN", "PRP", "VBP", "VBD", "JJ"],
        [1, 4, 3, 1, 4, 4],
        ["det", "nsubj", "nsubj", "relcl", "ROOT", "acomp"],
        ["DET", "NOUN", "PRON", "VERB", "AUX", "ADJ"],
    )
    assert tense(doc[3]) == ("past", "relcl under was (VBD)")
    assert implies(t, doc[3], "read") == past


def test_a_token_is_found_in_another_reading_by_its_offset(
    t: Transliterator, parser: Language
) -> None:
    text = "He ate a little of it."
    doc = t.tokenize(text)
    other = parser(text)
    merged = next(token for token in doc if token.text == "a little")
    assert at(other, merged) is None
    ate = at(other, doc[1])
    assert ate is not None and ate.text == "ate"


# --- the command line -----------------------------------------------------------


@pytest.fixture
def stand_in(
    t: Transliterator, parser: Language, monkeypatch: pytest.MonkeyPatch
) -> dict[str, str]:
    """main() with the test's Transliterator and with `Second` in place of the second readings. The tags the returned dict names are the ones the stand-in changes."""
    tags: dict[str, str] = {}
    monkeypatch.setattr(cli, "Transliterator", lambda lexicon: t)
    monkeypatch.setattr(cli, "SecondOpinion", lambda: Second(parser, tags))
    return tags


def test_a_doubtful_word_fails_the_build_and_a_draft_still_writes_the_text(
    stand_in: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, SAID_THAT)
    stand_in["that"] = "DT"
    assert cli.main(["--books-dir", str(books)]) == 1
    report = capsys.readouterr().out
    assert f"FAILED: {BOOK}" in report
    assert (
        "1 doubtful words (1 occurrences); decide each occurrence with a respelling"
        in report
    )
    assert f"{UPSTREAM}/{SOURCE}" in report
    assert f"line {FIRST_LINE}: “He said [that] it rained.”" in report
    assert "trf tag DT writes" in report
    assert not (books / BOOK / "text").exists()
    assert not (books / BOOK / "decisions").exists()

    assert cli.main(["--books-dir", str(books), "--draft"]) == 1
    capsys.readouterr()
    assert (books / BOOK / "text" / "stories.xhtml").is_file()
    written = (books / BOOK / "decisions" / FILE).read_text(encoding="utf-8")
    assert "\ttag\t" in written and "trf" not in written

    story_tier(
        books, "stories", respelling=[["that", "said that it", "ðæt", "CJT", ""]]
    )
    assert cli.main(["--books-dir", str(books)]) == 0
    assert cli.main(["--books-dir", str(books), "--check"]) == 0


def test_the_decisions_are_written_and_compared_as_the_text_is(
    stand_in: dict[str, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    books = layout(tmp_path, "<p>At Rome, he said that it rained.</p>")
    decisions = books / BOOK / "decisions"
    assert cli.main(["--books-dir", str(books)]) == 0
    assert {p.name for p in decisions.iterdir()} == {
        "titlepage.tsv",
        "imprint.tsv",
        FILE,
        "colophon.tsv",
        "uncopyright.tsv",
    }
    assert cli.main(["--books-dir", str(books), "--check"]) == 0
    assert "OK: 12 file(s) of 1 book(s) match a fresh build" in capsys.readouterr().out

    path = decisions / FILE
    fresh = path.read_text(encoding="utf-8")
    stale = fresh.replace("\tdot-entity\tdot\t", "\tdot-entity\tno dot\t")
    assert stale != fresh
    path.write_text(stale, encoding="utf-8")
    (decisions / "old.tsv").write_text("", encoding="utf-8")
    assert cli.main(["--books-dir", str(books), "--check"]) == 1
    report = capsys.readouterr().out
    assert f"decisions/{FILE} differs from a fresh build" in report
    # The rows that differ are shown, the committed one and the fresh one.
    assert "  - " in report and "\tdot-entity\tno dot\t" in report
    assert "  + " in report and "\tdot-entity\tdot\t" in report
    assert "decisions/old.tsv is not produced by the build" in report

    assert cli.main(["--books-dir", str(books)]) == 0
    assert path.read_text(encoding="utf-8") == fresh
    assert not (decisions / "old.tsv").exists()


def test_without_the_check_the_decisions_are_written_and_compared_all_the_same(
    t: Transliterator,
    parser: Language,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    books = layout(tmp_path, "<p>At Rome, he said that it rained.</p>")
    monkeypatch.setattr(cli, "Transliterator", lambda lexicon: t)

    def unused() -> SecondOpinion:
        raise AssertionError("the second readings were loaded")

    monkeypatch.setattr(cli, "SecondOpinion", unused)
    assert cli.main([SKIP, "--books-dir", str(books)]) == 0
    assert (books / BOOK / "text" / "stories.xhtml").is_file()
    written = (books / BOOK / "decisions" / FILE).read_bytes()
    assert cli.main([SKIP, "--books-dir", str(books), "--check"]) == 0
    assert "OK: 12 file(s) of 1 book(s)" in capsys.readouterr().out
    # A build with second readings that disagree about every entity compares the same files and finds them fresh.
    monkeypatch.setattr(cli, "SecondOpinion", lambda: Second(parser, entities=False))
    assert cli.main(["--books-dir", str(books), "--check"]) == 0
    assert (books / BOOK / "decisions" / FILE).read_bytes() == written


def test_the_build_counts_the_other_disagreements_and_an_option_lists_them(
    stand_in: dict[str, str],
    parser: Language,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    books = layout(tmp_path, "<p>At Rome, Jack met a French girl.</p>")
    monkeypatch.setattr(cli, "SecondOpinion", lambda: Second(parser, entities=False))
    assert cli.main(["--books-dir", str(books), "--check", "--out", str(tmp_path)]) == 1
    report = capsys.readouterr().out
    assert f"{BOOK}: second readings that fail nothing: " in report
    assert "--second-readings lists them" in report
    assert "trf no entity" not in report
    cli.main(["--books-dir", str(books), "--check", "--second-readings"])
    listed = capsys.readouterr().out
    assert "places where a second reading disagrees with a decision" in listed
    assert "“Rome” in “At [Rome], Jack met a French girl.”: dot-entity, dot; " in listed
    assert "trf no entity" in listed


def test_a_missing_transformer_model_stops_the_build_and_names_the_command(
    t: Transliterator,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def missing(model: str = MODEL, *, parser: bool = False) -> Language:
        raise OSError(f"[E050] Can't find model '{model}'.")

    monkeypatch.setattr(second, "pipeline", missing)
    with pytest.raises(SecondOpinionError) as raised:
        SecondOpinion()
    message = str(raised.value)
    assert "en_core_web_trf and PyTorch" in message
    assert "    uv sync\n" in message
    assert SKIP in message

    books = layout(tmp_path, SAID_THAT)
    monkeypatch.setattr(cli, "Transliterator", lambda lexicon: t)
    assert cli.main(["--books-dir", str(books)]) == 2
    report = capsys.readouterr().out
    assert "the books cannot be built" in report and "uv sync" in report
    assert not (books / BOOK / "text").exists()


# --- the dependency -------------------------------------------------------------


def test_the_transformer_model_is_a_development_dependency_only() -> None:
    project = tomllib.loads(
        (repo_root() / "pyproject.toml").read_text(encoding="utf-8")
    )
    runtime = [
        *project["project"]["dependencies"],
        *(
            d
            for extra in project["project"]["optional-dependencies"].values()
            for d in extra
        ),
    ]
    assert not any("trf" in d or "torch" in d for d in runtime)
    dev = project["dependency-groups"]["dev"]
    assert "en-core-web-trf" in dev
    assert "3.8.0" in project["tool"]["uv"]["sources"]["en-core-web-trf"]["url"]
    # Linux gets PyTorch's CPU-only build, which has no CUDA packages.
    (source,) = project["tool"]["uv"]["sources"]["torch"]
    assert source == {"index": "pytorch-cpu", "marker": "sys_platform == 'linux'"}
    lock = (repo_root() / "uv.lock").read_text(encoding="utf-8")
    assert "nvidia" not in lock and "triton" not in lock


def test_the_converter_imports_nothing_of_the_check() -> None:
    path = repo_root() / "src" / "qslex" / "latin2qs.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    for name in imported:
        assert not name.startswith(
            ("torch", "en_core_web_trf", "spacy_curated", "curated", "qslex.books")
        ), name


# --- the transformer model ------------------------------------------------------


@pytest.fixture(scope="module")
def real() -> SecondOpinion:
    pytest.importorskip("en_core_web_trf")
    return SecondOpinion()


def test_the_second_readings_tokenize_as_the_converter_does(
    t: Transliterator, real: SecondOpinion
) -> None:
    texts = ["He said—`no'—and [left] at 3 o'clock.", "A short one."]
    readings = real.read(texts)
    assert len(readings) == 2
    for text, reading in zip(texts, readings, strict=True):
        tokens = [token.text for token in t.nlp(text)]
        assert [token.text for token in reading.transformer] == tokens
        assert [token.text for token in reading.parsed] == tokens
        assert all(token.tag_ for token in reading.transformer)
        assert all(token.dep_ for token in reading.parsed)


def test_the_transformer_model_flags_a_past_tense_read(
    t: Transliterator, real: SecondOpinion, tmp_path: Path
) -> None:
    # One of the errors the census found in “The Call of Cthulhu”: en_core_web_sm tags this read as a present tense.
    books = layout(
        tmp_path,
        "<p>That was the document I read, and now I have placed it in the tin box.</p>",
    )
    result = build(t, books, real)
    (read,) = of(rows(result), "read")
    assert read["chosen"].startswith("riːd ")
    (doubt,) = result.doubtful
    assert doubt.word == "read" and "writes ·Roe·Et·Day" in doubt.evidence
