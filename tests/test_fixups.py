import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("spacy")

from qslex import latin2qs  # noqa: E402
from qslex.fixups import (  # noqa: E402
    FILES,
    PHRASE_CHARACTERS,
    FixupError,
    Kind,
    Rule,
    load_fixups,
    normalized_phrase,
)
from qslex.latin2qs import (  # noqa: E402
    ANALYSIS_CHARACTERS,
    CompiledFixups,
    Options,
    Piece,
    Status,
    Transliterator,
    main,
)
from qslex.letters import parse, render_qs  # noqa: E402

from tsv import write_tsv  # noqa: E402


@pytest.fixture(scope="module")
def t() -> Transliterator:
    return Transliterator()


def qs(names: str) -> str:
    return render_qs(parse(names))


def tier(directory: Path, **files: list[list[str]]) -> Path:
    """Write one fix-up directory. Each keyword is a kind's value (pronunciation, alias, ...) and its rows, without the header."""
    directory.mkdir(parents=True, exist_ok=True)
    for kind, rows in files.items():
        name, header = FILES[Kind(kind)]
        write_tsv(directory / name, list(header), rows)
    return directory


def compiled(
    t: Transliterator, directory: Path, **files: list[list[str]]
) -> CompiledFixups:
    return t.compile(load_fixups([tier(directory, **files)]))


def pieces(
    t: Transliterator,
    text: str,
    fixups: CompiledFixups | None,
    markup: bool | None = None,
    **options: bool,
) -> list[Piece]:
    return t.transliteration(
        text, Options(**options), markup=markup, fixups=fixups
    ).pieces()


def piece(
    t: Transliterator,
    text: str,
    word: str,
    fixups: CompiledFixups | None,
    markup: bool | None = None,
    **options: bool,
) -> Piece:
    (found,) = [p for p in pieces(t, text, fixups, markup, **options) if p.text == word]
    return found


def kinds(p: Piece) -> set[Kind]:
    return {rule.kind for rule in p.fixups}


def dots(
    t: Transliterator, text: str, fixups: CompiledFixups | None, *words: str
) -> list[bool]:
    """Whether each of `words`, in order, has the namer dot in `text`."""
    return [bool(piece(t, text, word, fixups).dot) for word in words]


# --- each kind of rule --------------------------------------------------------


def test_the_s_form_of_a_fixup_word_is_matched_and_uses_its_row(
    t: Transliterator, tmp_path: Path
) -> None:
    assert "hittite" not in t.rows_of and "hittites" not in t.rows_of
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[
            ["hittite", "NN1", "ˈhɪtaɪt", ""],
            ["lattimer", "NP0", "ˈlætɪməR", "a surname"],
        ],
    )
    root = piece(t, "one Hittite came", "Hittite", fx)
    plural = piece(t, "two Hittites came", "Hittites", fx)
    # ·Tea is voiceless, so the -s is ·See.
    assert (plural.status, plural.spelling) == (
        Status.MATCHED,
        root.spelling + qs("·See"),
    )
    assert [rule.describe() for rule in plural.fixups] == [
        "pronunciation “hittite” NN1"
    ]
    assert t.transliteration("two Hittites came", fixups=fx).unresolved() == []
    # Without the row the word is not built at all.
    assert piece(t, "two Hittites came", "Hittites", None).status is Status.UNMATCHED

    # The -s form of a fix-up name is a name, and ·Roe is voiced, so the -s is ·Zoo.
    name = piece(t, "Then the Lattimers left.", "Lattimers", fx)
    assert (name.status, name.dot) == (Status.MATCHED, "·")
    assert name.spelling.endswith(qs("·Roe·Zoo"))


def test_a_prefix_or_suffix_on_a_fixup_word_is_constructed_and_uses_its_row(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, pronunciation=[["hittite", "NN1", "ˈhɪtaɪt", ""]])
    for word in ("unhittite", "hittitelike"):
        assert word not in t.rows_of
        built = piece(t, f"a {word} thing", word, fx)
        assert built.status is Status.CONSTRUCTED
        assert [rule.describe() for rule in built.fixups] == [
            "pronunciation “hittite” NN1"
        ]


def test_the_s_form_of_a_lexicon_word_stays_constructed(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, pronunciation=[["hittite", "NN1", "ˈhɪtaɪt", ""]])
    assert "quikscript" in t.rows_of and "quikscripts" not in t.rows_of
    assert piece(t, "two quikscripts", "quikscripts", fx).status is Status.CONSTRUCTED


def test_a_pronunciation_is_spelled_by_the_build_and_its_np0_makes_a_name(
    t: Transliterator, tmp_path: Path
) -> None:
    assert "lattimer" not in t.rows_of
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[
            ["lattimer", "NP0", "ˈlætɪməR", "a surname"],
            ["glasslike", "AJ0", "ˈɡlⱭːslaɪk", ""],
        ],
    )
    got = piece(t, "Then Lattimer left.", "Lattimer", fx)
    assert (got.status, got.spelling, got.dot) == (
        Status.MATCHED,
        qs("·Low·At·Tea·It·May·Utter·Roe"),
        "·",
    )
    assert [rule.describe() for rule in got.fixups] == ["pronunciation “lattimer” NP0"]
    # Without the row, the affix fallback builds glasslike from glass and -like.
    assert piece(t, "a glasslike sheen", "glasslike", None).status is Status.CONSTRUCTED
    assert piece(t, "a glasslike sheen", "glasslike", fx).status is Status.MATCHED


def test_an_alias_spells_a_word_as_its_headword(
    t: Transliterator, tmp_path: Path
) -> None:
    assert "odor" not in t.rows_of
    fx = compiled(t, tmp_path, alias=[["odor", "odour", "American spelling"]])
    got = piece(t, "a faint odor", "odor", fx)
    assert (got.status, got.key) == (Status.MATCHED, "odour")
    assert got.spelling == t.rows_of["odour"][-1]["qs"]
    assert piece(t, "a faint odor", "odor", None).status is Status.UNMATCHED


def test_a_spelling_merges_a_key_spacy_splits_into_one_token(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, spelling=[["f.s.", "·Fee·Pea·See", "feet per second"]])
    text = '<p>the 4000-<abbr epub:type="z3998:initialism">f.s.</abbr> bullet</p>'
    assert [p.text for p in pieces(t, text, None, markup=True)][3:5] == ["f.", "s."]
    got = piece(t, text, "f.s.", fx, markup=True)
    assert (got.status, got.spelling) == (Status.MATCHED, qs("·Fee·Pea·See"))
    assert qs("·Fee·Pea·See") + "</abbr>" in t.transliterate(
        text, markup=True, fixups=fx
    )


def test_tokenize_and_pieces_take_the_same_fixups(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, spelling=[["f.s.", "·Fee·Pea·See", ""]])
    doc = t.tokenize("the 4000-f.s. bullet", fx)
    got = {p.text: p for p in t.pieces(doc, Options(), fx)}
    assert got["f.s."].spelling == qs("·Fee·Pea·See")
    assert t.convert(doc, Options(), fx) == t.transliterate(
        "the 4000-f.s. bullet", fixups=fx
    )


def test_a_spelling_can_hold_punctuation_between_letter_names(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, spelling=[["and/or", "·No/·Awe·Roe", ""]])
    got = piece(t, "this and/or that", "and/or", fx)
    assert got.spelling == qs("·No") + "/" + qs("·Awe·Roe")


def test_a_clitic_row_attaches_the_clitic_and_keeps_its_apostrophe(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        clitic=[["level'll", "level", "'ll", ""], ["sabre's", "sabre", "'s", ""]],
    )
    level = t.rows_of["level"][-1]["qs"]
    got = piece(t, "Street level’ll be cleaned out.", "level’ll", fx)
    assert (got.status, got.spelling) == (Status.MATCHED, level + "’" + qs("·Low"))
    sabre = t.rows_of["sabre"][-1]["qs"]
    assert piece(t, "the sabre's edge", "sabre's", fx).spelling == sabre + qs("·Zoo")


def test_a_name_takes_the_dot_where_spacy_marks_no_entity(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "“Sid, you get the camera,” he said."
    assert piece(t, text, "Sid", None).dot == ""
    fx = compiled(t, tmp_path, name=[["sid", ""]])
    got = piece(t, text, "Sid", fx)
    assert got.dot == "·"
    assert kinds(got) == {Kind.NAME}
    # A lowercase word is not a name, whatever rows there are.
    assert piece(t, "a sid", "sid", fx).dot == ""


def test_a_word_spelled_through_accent_folding_takes_the_rows_name_role(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[["celeste", "NP0", "səˈlest", ""]],
        name=[["sid", ""]],
    )
    plain = piece(t, "Then Celeste came in with the tray.", "Celeste", fx)
    accented = piece(t, "Then Céleste came in with the tray.", "Céleste", fx)
    assert (accented.dot, accented.spelling) == (plain.dot, plain.spelling)
    assert (accented.dot, accented.key) == ("·", "celeste")
    assert kinds(accented) == {Kind.PRONUNCIATION}
    # A names.tsv row is found by the folded key too, when the lexicon spells the folded word.
    got = piece(t, "“Síd, you get the camera,” he said.", "Síd", fx)
    assert (got.dot, got.key, kinds(got)) == ("·", "sid", {Kind.NAME})
    # A word that a row spells as written is not folded.
    own = compiled(
        t,
        tmp_path / "own",
        pronunciation=[["síd", "NN1", "siːd", ""]],
        name=[["sid", ""]],
    )
    assert piece(t, "“Síd, you get the camera,” he said.", "Síd", own).dot == ""


def test_a_title_takes_the_dot_and_the_name_after_it_takes_none(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "And Major Smith left."
    assert [(p.text, p.dot) for p in pieces(t, text, None)][1:3] == [
        ("Major", ""),
        ("Smith", "·"),
    ]
    fx = compiled(t, tmp_path, title=[["major", "a rank"]])
    major, smith = pieces(t, text, fx)[1:3]
    assert (major.dot, smith.dot) == ("·", "")
    assert kinds(major) == kinds(smith) == {Kind.TITLE}


RANKS = [["colonel", ""], ["inspector", ""], ["lieutenant", ""], ["mate", ""]]


@pytest.mark.parametrize(
    ("text", "words"),
    [
        (
            "They were plug-uglies whom Police Inspector Cassidy had arrested.",
            ["Police", "Inspector", "Cassidy"],
        ),
        (
            "The flight was led by Flight Lieutenant Brown.",
            ["Flight", "Lieutenant", "Brown"],
        ),
        (
            "The remaining eight under Second Mate Smith proceeded to the yacht.",
            ["Second", "Mate", "Smith"],
        ),
        (
            "He wrote to Lieutenant Colonel Smith.",
            ["Lieutenant", "Colonel", "Smith"],
        ),
    ],
)
def test_a_compound_title_has_one_dot_on_its_first_word(
    t: Transliterator, tmp_path: Path, text: str, words: list[str]
) -> None:
    fx = compiled(t, tmp_path, title=RANKS)
    assert dots(t, text, fx, *words) == [True, False, False]


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("The Colonel Commanding sent for him.", ["Colonel", "Commanding"]),
        ("The Lieutenant Colonel was absent from parade.", ["Lieutenant", "Colonel"]),
        ("The Lieutenant Governor presided.", ["Lieutenant", "Governor"]),
        ("The Inspector General will see you now, sir.", ["Inspector", "General"]),
        ("The Major General inspected the troops.", ["Major", "General"]),
    ],
)
def test_a_compound_title_with_no_name_after_it_takes_no_dot(
    t: Transliterator, tmp_path: Path, text: str, words: list[str]
) -> None:
    # spaCy tags the second word of each as a proper noun, so the first word alone would be a title before a name.
    fx = compiled(t, tmp_path, title=[*RANKS, ["major", ""]])
    assert [tok.tag_ for tok in t.tokenize(text) if tok.text in words] == ["NNP", "NNP"]
    assert dots(t, text, fx, *words) == [False, False]


def test_a_titles_row_can_be_a_compound_title(
    t: Transliterator, tmp_path: Path
) -> None:
    before = "He asked Deputy Inspector Cassidy about it."
    alone = "The Deputy Inspector was absent."
    fx = compiled(t, tmp_path / "one", title=RANKS)
    assert dots(t, before, fx, "Deputy", "Inspector") == [False, True]
    assert dots(t, alone, fx, "Deputy", "Inspector") == [False, False]
    fx = compiled(t, tmp_path / "two", title=[*RANKS, ["deputy inspector", ""]])
    deputy, inspector, cassidy = pieces(t, before, fx)[2:5]
    assert (deputy.dot, inspector.dot, cassidy.dot) == ("·", "", "")
    (row,) = [r for r in fx.fixups.rules if r.word == "deputy inspector"]
    assert set(deputy.fixups) == set(inspector.fixups) == set(cassidy.fixups) == {row}
    assert dots(t, alone, fx, "Deputy", "Inspector") == [False, False]
    # The words of a compound title are capitalized and directly after one another.
    assert dots(t, "The deputy Inspector Cassidy spoke.", fx, "Inspector") == [True]
    doc = t.tokenize(before, fx)
    assert t.title(doc[2], fx) == t.title(doc[3], fx) == (doc[2], doc[3])
    assert t.title(doc[3]) is None
    assert t.title(doc[4], fx) is None


def test_a_title_before_a_place_is_not_before_a_name(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, title=[["major", ""], ["colonel", ""]])
    text = "Major London banks failed that year."
    assert [tok.ent_type_ for tok in t.tokenize(text)][:2] == ["", "GPE"]
    assert dots(t, text, fx, "Major", "London") == [False, True]
    # spaCy labels a surname it does not know as a place too, so the label counts only for a word the lexicon has.
    text = "Major Wyndham, a European-trained soldier, would scarcely do that."
    assert t.tokenize(text)[1].ent_type_ == "GPE"
    assert dots(t, text, fx, "Major") == [True]
    # It counts only after a title that is also an adjective, which colonel is not.
    text = "Colonel London banks at that branch."
    assert t.tokenize(text)[1].ent_type_ == "GPE"
    assert dots(t, text, fx, "Colonel", "London") == [True, False]
    # A fix-up name is a name whatever spaCy labels it.
    fx = compiled(
        t, tmp_path / "named", title=[["major", ""]], name=[["london", "a surname"]]
    )
    text = "Major London banks failed that year."
    assert dots(t, text, fx, "Major", "London") == [True, False]


def test_a_title_before_a_name_begins_a_new_name_after_a_name(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[
            ["princeton", "NP0", "ˈprɪnstən", ""],
            ["tobey", "NP0", "ˈtəʊbi", ""],
        ],
    )
    # spaCy marks the three words as one organization, so without the rule Dr. continues the name that Princeton begins.
    text = "At Princeton Dr. Tobey lectured."
    assert [tok.ent_iob_ for tok in t.tokenize(text, fx)][1:4] == ["B", "I", "I"]
    assert dots(t, text, fx, "Princeton", "Dr.", "Tobey") == [True, True, False]
    text = "At Boston Dr. Tobey lectured."
    assert dots(t, text, fx, "Boston", "Dr.", "Tobey") == [True, True, False]
    # A title after a title is the name after it, and begins no name of its own.
    text = "Captain Sir Percy Smith arrived."
    assert dots(t, text, fx, "Captain", "Sir", "Percy") == [True, False, False]
    # A capitalized word that is also a common word can be the first word of the title's own name, so the title continues the name that spaCy begins there.
    text = (
        "He was glancing across the room at Ranger Captain Nelson and catching his nod."
    )
    assert [tok.ent_iob_ for tok in t.tokenize(text, fx)][7:9] == ["B", "I"]
    assert dots(t, text, fx, "Ranger", "Captain", "Nelson") == [True, False, False]


def test_an_initial_is_written_as_its_rows_letter(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, initial=[["H", "beam", "·He", "Henry"]])
    h, period, beam = pieces(t, "H. Beam Piper wrote it.", fx)[:3]
    assert (h.status, h.dot, h.spelling) == (Status.MATCHED, "·", qs("·He"))
    assert period.text == "."
    assert beam.dot == ""
    assert kinds(h) == kinds(beam) == {Kind.INITIAL}
    other = pieces(t, "H. Smith wrote it.", fx)[0]
    assert other.spelling == t.letter_spellings["h"]


def dots_of(got: list[Piece], *words: str) -> list[tuple[str, str]]:
    return [(p.text, p.dot) for p in got if p.text in words]


def test_an_initial_inside_a_name_takes_no_second_dot(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        initial=[
            ["H", "a", "·He", ""],
            ["A", "wilcox", "·At", ""],
            ["R", "legrasse", "·Roe", ""],
        ],
        title=[["inspector", ""]],
        pronunciation=[
            ["wilcox", "NP0", "ˈwɪlkɒks", ""],
            ["legrasse", "NP0", "ləˈɡræs", ""],
        ],
    )
    # The first initial begins the name and takes its one dot. The second initial is the name after the first, and the surname is the name after the second.
    got = pieces(t, "Dream Work of H. A. Wilcox, 7 Thomas St.", fx)
    assert dots_of(got, "H", "A", "Wilcox") == [("H", "·"), ("A", ""), ("Wilcox", "")]
    assert next(p for p in got if p.text == "A").spelling == qs("·At")
    # An initial after a word that is part of a name continues that name.
    got = pieces(t, "Narrative of Inspector John R. Legrasse, 121 Bienville St.", fx)
    assert dots_of(got, "Inspector", "John", "R", "Legrasse") == [
        ("Inspector", "·"),
        ("John", ""),
        ("R", ""),
        ("Legrasse", ""),
    ]


# --- epithets -----------------------------------------------------------------

GOD = [["god", "capitalized God is a name"]]


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("I thought of the legend of Dagon, the Fish-God; but I gave up.", "Fish"),
        ("It was the supreme horror—the Unknown God of the Dead.", "Unknown"),
        ("He mentioned Fasif, Great God of Khift, in a shocking manner.", "Great"),
        ("He swore in the name of Mogga, Fire-God of Dool, in that tongue.", "Fire"),
        ("They served the Dark Silent God of the pit.", "Dark"),
    ],
)
def test_the_first_word_of_an_epithet_takes_the_dot_of_its_name(
    t: Transliterator, tmp_path: Path, text: str, first: str
) -> None:
    fx = compiled(t, tmp_path, name=GOD)
    assert dots(t, text, fx, first, "God") == [True, False]
    # Without the row, neither word is a name.
    assert dots(t, text, None, first, "God") == [False, False]
    assert kinds(piece(t, text, first, fx)) == {Kind.NAME}
    assert piece(t, text, "God", fx).fixups == ()
    if first == "Dark":
        assert dots(t, text, fx, "Silent") == [False]


@pytest.mark.parametrize(
    ("text", "before"),
    [
        ("God knows what he meant.", None),
        ("God of the sea, hear us.", None),
        # A capital that can be the one that starts a sentence or a quotation says nothing about the word.
        ("Oh God, what a night!", "Oh"),
        ("Thank God he came.", "Thank"),
        ("“Good God!” he cried.", "Good"),
        # O is capitalized wherever it stands.
        ("Hear us, O God of battles.", "O"),
    ],
)
def test_a_name_keeps_its_dot_where_no_epithet_begins_inside_a_sentence(
    t: Transliterator, tmp_path: Path, text: str, before: str | None
) -> None:
    fx = compiled(t, tmp_path, name=GOD)
    assert dots(t, text, fx, "God") == [True]
    if before is not None:
        assert dots(t, text, fx, before) == [False]


def test_no_word_of_an_epithet_but_its_first_takes_a_dot(
    t: Transliterator, tmp_path: Path
) -> None:
    # Lord is a title before the name God, so without the epithet it takes the dot.
    text = "He prayed to the Almighty Lord God for rain."
    assert dots(t, text, None, "Almighty", "Lord", "God") == [False, True, False]
    fx = compiled(t, tmp_path, name=GOD)
    assert dots(t, text, fx, "Almighty", "Lord", "God") == [True, False, False]
    assert kinds(piece(t, text, "Lord", fx)) == {Kind.NAME}


def test_only_a_name_that_is_also_a_common_word_ends_an_epithet(
    t: Transliterator, tmp_path: Path
) -> None:
    # The lexicon has god as a noun and abdul only as a proper noun, so Arab is not the first word of a name here.
    fx = compiled(t, tmp_path, name=[["abdul", ""]])
    text = "It was in the book of the mad Arab Abdul Alhazred."
    assert dots(t, text, fx, "Arab", "Abdul") == [False, True]


def test_a_dots_row_on_a_word_of_an_epithet_turns_the_rule_off(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "He mentioned Fasif, Great God of Khift, in a shocking manner."
    for word, dot in (("great", "no"), ("god", "yes")):
        fx = compiled(
            t, tmp_path / word, name=GOD, dot=[[word, "Great God of Khift", dot, ""]]
        )
        assert dots(t, text, fx, "Great", "God") == [False, True]


# --- readings -----------------------------------------------------------------


STREET = "street"


def test_a_reading_applies_inside_its_phrase_and_nowhere_else(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, reading=[["st.", "Thomas St.", STREET, "an address"]])
    text = "He lived at 7 Thomas St., near St. Louis."
    first, second = [p for p in pieces(t, text, fx) if p.text == "St."]
    assert (first.status, first.key, first.spelling) == (
        Status.MATCHED,
        STREET,
        t.rows_of[STREET][-1]["qs"],
    )
    assert kinds(first) == {Kind.READING}
    without = [p for p in pieces(t, text, None) if p.text == "St."][1]
    assert (second.key, second.spelling, second.fixups) == (
        "st.",
        without.spelling,
        (),
    )


def test_a_reading_merges_a_key_spacy_splits_only_inside_its_phrase(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, reading=[["w.", "W. Longitude", "west", ""]])
    text = "W. Scott sailed to 52° W. Longitude."
    assert [p.text for p in pieces(t, text, None) if p.text in ("W", "W.")] == [
        "W",
        "W",
    ]
    got = pieces(t, text, fx)
    assert [p.text for p in got][:2] == ["W", "."]
    assert (got[0].spelling, got[0].dot) == (t.letter_spellings["w"], "·")
    (west,) = [p for p in got if p.text == "W."]
    assert (west.key, west.spelling, west.dot) == (
        "west",
        t.rows_of["west"][-1]["qs"],
        "",
    )


def test_a_readings_namer_dot_follows_its_headword(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "We drove to New Orleans, LA, that day."
    # Without the reading, LA is the lexicon's ambiguous la.
    assert piece(t, text, "LA", None).status is Status.AMBIGUOUS
    fx = compiled(t, tmp_path, reading=[["la", "New Orleans, LA", "louisiana", ""]])
    got = piece(t, text, "LA", fx)
    # The initialism test compares the letters L and A with the headword's spelling, so LA is not read as an initialism. It takes the dot because spaCy marks it as a place.
    assert (got.status, got.key, got.dot) == (Status.MATCHED, "louisiana", "·")
    # A headword that a fix-up makes a name makes the word a name.
    zorbia = compiled(
        t,
        tmp_path / "name",
        reading=[["mo", "", "zorbia", ""]],
        pronunciation=[["zorbia", "NP0", "ˈzɔːbiə", ""]],
    )
    assert piece(t, "We saw Mo there.", "Mo", None).dot == ""
    assert piece(t, "We saw Mo there.", "Mo", zorbia).dot == "·"


def test_a_reading_needs_a_headword_something_spells(
    t: Transliterator, tmp_path: Path
) -> None:
    fixups = load_fixups([tier(tmp_path, reading=[["la", "", "xyzzy", ""]])])
    with pytest.raises(FixupError, match="neither the lexicon nor a pronunciation"):
        t.compile(fixups)
    fx = compiled(
        t,
        tmp_path / "pronounced",
        reading=[["mo", "", "zorbia", ""]],
        pronunciation=[["zorbia", "NP0", "ˈzɔːbiə", ""]],
    )
    got = piece(t, "We saw Mo there.", "Mo", fx)
    assert (got.key, got.spelling) == ("zorbia", qs("·Zoo·Awe·Bay·It·Utter"))
    assert kinds(got) == {Kind.READING, Kind.PRONUNCIATION}


def test_the_latest_tiers_reading_or_respelling_decides_a_word(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "The wind had shifted."
    breeze = t.rows_of["breeze"][-1]["qs"]
    collection = tier(tmp_path / "c1", respelling=[["wind", "", "wɪnd", "", ""]])
    book = tier(tmp_path / "b1", reading=[["wind", "the wind had", "breeze", ""]])
    got = piece(t, text, "wind", t.compile(load_fixups([collection, book])))
    assert (got.spelling, kinds(got)) == (breeze, {Kind.READING})
    collection = tier(tmp_path / "c2", reading=[["wind", "the wind had", "breeze", ""]])
    book = tier(tmp_path / "b2", respelling=[["wind", "", "wɪnd", "", ""]])
    got = piece(t, text, "wind", t.compile(load_fixups([collection, book])))
    assert (got.spelling, kinds(got)) == (WIND, {Kind.RESPELLING})
    # In one tier, a rule with a phrase decides before one without.
    one = compiled(
        t,
        tmp_path / "one",
        respelling=[["wind", "", "wɪnd", "", ""]],
        reading=[["wind", "the wind had", "breeze", ""]],
    )
    assert piece(t, text, "wind", one).spelling == breeze


def test_a_reading_and_a_respelling_that_both_decide_a_word_are_an_error(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        respelling=[["wind", "wind had shifted", "wɪnd", "", ""]],
        reading=[["wind", "the wind had", "breeze", ""]],
    )
    with pytest.raises(FixupError, match="a respelling and a reading cannot both"):
        t.transliterate("The wind had shifted.", fixups=fx)
    # With the same word and phrase, they share a key, so one tier cannot hold both.
    directory = tier(
        tmp_path / "same",
        respelling=[["wind", "the wind had", "wɪnd", "", ""]],
        reading=[["wind", "the wind had", "breeze", ""]],
    )
    assert error_of(directory) == (
        f"{directory / 'readings.tsv'}:2: reading “wind” in “the wind had” is "
        f"already in this tier at {directory / 'respellings.tsv'}:2"
    )


# --- dots ---------------------------------------------------------------------

KUKAN = ["kukan", "NP0", "ˈkuːkæn", "a name"]


def test_a_dot_row_sets_the_dot_whatever_the_rules_decide(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "At Rome, Jack met Mr Harold Jones."
    assert dots_of(pieces(t, text, None), "Rome", "Jack") == [
        ("Rome", "·"),
        ("Jack", "·"),
    ]
    fx = compiled(
        t,
        tmp_path,
        dot=[["rome", "At Rome", "no", ""], ["met", "Jack met", "yes", ""]],
    )
    got = pieces(t, text, fx)
    assert dots_of(got, "Rome", "met") == [("Rome", ""), ("met", "")]
    assert kinds(next(p for p in got if p.text == "Rome")) == {Kind.DOT}
    # A yes row applies only to a capitalized word, so the row for met did nothing.
    assert [
        str(r) for r in fx.unused(t.transliteration(text, fixups=fx).used_fixups())
    ] == [f"{tmp_path / 'dots.tsv'}:3: dot “met” in “Jack met”"]
    # A row is used whenever it sets the dot, even to the dot the rules would set.
    same = compiled(t, tmp_path / "same", dot=[["jack", "", "yes", ""]])
    jack = piece(t, text, "Jack", same)
    assert (jack.dot, kinds(jack)) == ("·", {Kind.DOT})


def test_a_dot_row_decides_whether_the_next_word_continues_a_name(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "We saw Kukan Sid there."

    def dots(directory: str, **files: list[list[str]]) -> list[tuple[str, str]]:
        fx = compiled(t, tmp_path / directory, pronunciation=[KUKAN], **files)
        return dots_of(pieces(t, text, fx), "Kukan", "Sid")

    assert dots("plain", name=[["sid", ""]]) == [("Kukan", "·"), ("Sid", "")]
    # A word with no dot is not part of a name, so the name after it takes the dot.
    no = [["kukan", "Kukan Sid", "no", ""]]
    assert dots("no", name=[["sid", ""]], dot=no) == [("Kukan", ""), ("Sid", "·")]
    # A word given the dot begins a name, which the name after it continues.
    yes = [["kukan", "Kukan Sid", "yes", ""], ["sid", "Kukan Sid", "yes", ""]]
    assert dots("yes", dot=yes[:1], name=[["sid", ""]]) == [
        ("Kukan", "·"),
        ("Sid", ""),
    ]
    assert dots("both", dot=yes) == [("Kukan", "·"), ("Sid", "·")]


def test_a_dot_row_with_a_longer_phrase_decides_a_word_inside_it(
    t: Transliterator, tmp_path: Path
) -> None:
    rows = [
        ["great", "Great Old Ones", "yes", ""],
        ["old", "Great Old Ones", "no", ""],
        ["old", "Old Ones", "yes", ""],
    ]
    fx = compiled(t, tmp_path, dot=rows)
    got = pieces(t, "The Great Old Ones and the Old Ones and the old ones slept.", fx)
    assert [(p.text, p.dot) for p in got if p.key in ("great", "old", "ones")] == [
        ("Great", "·"),
        ("Old", ""),
        ("Ones", ""),
        ("Old", "·"),
        ("Ones", ""),
        ("old", ""),
        ("ones", ""),
    ]
    disagree = compiled(
        t,
        tmp_path / "disagree",
        dot=[["old", "Old Ones", "yes", ""], ["old", "sees Old", "no", ""]],
    )
    with pytest.raises(FixupError, match="disagree about its namer dot"):
        t.transliterate("He sees Old Ones.", fixups=disagree)
    # A later tier decides before a longer phrase.
    collection = tier(tmp_path / "c", dot=[["old", "Great Old Ones", "no", ""]])
    book = tier(tmp_path / "b", dot=[["old", "", "yes", ""]])
    later = t.compile(load_fixups([collection, book]))
    assert piece(t, "The Great Old Ones slept.", "Old", later).dot == "·"


def test_a_dot_rows_phrase_is_matched_in_the_case_the_row_writes(
    t: Transliterator, tmp_path: Path
) -> None:
    rows = [
        ["great", "Great Old Ones", "yes", ""],
        ["old", "Great Old Ones", "no", ""],
        ["old", "Old Ones", "yes", ""],
        ["thing", "the Thing can not", "yes", ""],
        ["they", "They had shape", "yes", ""],
    ]
    fx = compiled(t, tmp_path, dot=rows)
    # The capital that only begins a sentence is on a word of a phrase whose other words are not capitalized, so no row applies.
    for text, word in [
        ("Great old ones they were, the elms of that avenue.", "Great"),
        ("Old ones and young ones alike crowded to the fair.", "Old"),
    ]:
        got = piece(t, text, word, fx)
        assert (got.dot, got.fixups) == ("", ())
    assert dots(t, "The Great Old Ones slept.", fx, "Great", "Old") == [True, False]
    assert dots(t, "Old Ones ruled the earth.", fx, "Old") == [True]
    # A phrase that begins with a small letter is also found with the capital that begins a sentence.
    assert dots(t, "He said that the Thing can not be described.", fx, "Thing") == [
        True
    ]
    assert dots(t, "The Thing can not be described.", fx, "Thing") == [True]
    # A phrase that begins with a capital is found only with it.
    assert piece(t, "And they had shape.", "they", fx).fixups == ()
    assert dots(t, "They had shape.", fx, "They") == [True]


def test_a_rules_row_gives_a_word_back_to_the_namer_dot_rules(
    t: Transliterator, tmp_path: Path
) -> None:
    breton = [["breton", "AJ0", "ˈbretən", ""]]
    text = "Then Ronald Breton laughed softly."
    plain = compiled(t, tmp_path / "plain", pronunciation=breton)
    assert dots(t, text, plain, "Ronald", "Breton") == [True, False]
    collection = tier(
        tmp_path / "collection",
        pronunciation=breton,
        dot=[["breton", "", "no", "a nationality word"]],
    )
    # A yes row in a later tier cannot undo the no row: the surname would take a second dot.
    yes = tier(tmp_path / "yes", dot=[["breton", "", "yes", ""]])
    fx = t.compile(load_fixups([collection, yes]))
    assert dots(t, text, fx, "Ronald", "Breton") == [True, True]
    book = tier(tmp_path / "book", dot=[["breton", "", "rules", "a surname here"]])
    fx = t.compile(load_fixups([collection, book]))
    got = piece(t, text, "Breton", fx)
    assert dots(t, text, fx, "Ronald", "Breton") == [True, False]
    assert [(r.tier, r.fields["dot"]) for r in got.fixups if r.kind is Kind.DOT] == [
        (1, "rules")
    ]
    # The row is used where its word is written, and unused where it is not.
    assert fx.unused(t.transliteration(text, fixups=fx).used_fixups()) == []
    assert [r.fields["dot"] for r in fx.unused([]) if r.kind is Kind.DOT] == ["rules"]
    # A rules row with a longer phrase takes a place out of a row of its own tier.
    rows = [["old", "Old Ones", "yes", ""], ["old", "Old Ones Road", "rules", ""]]
    fx = compiled(t, tmp_path / "longer", dot=rows)
    text = "The Old Ones slept under Old Ones Road."
    first, second = [p for p in pieces(t, text, fx) if p.text == "Old"]
    assert [r.fields["dot"] for r in first.fixups] == ["yes"]
    assert [r.fields["dot"] for r in second.fixups] == ["rules"]
    assert second.dot == [p for p in pieces(t, text, None) if p.text == "Old"][1].dot
    # A rules row and a yes row that are both kept disagree.
    rows = [["old", "Old Ones", "yes", ""], ["old", "sees Old", "rules", ""]]
    fx = compiled(t, tmp_path / "disagree", dot=rows)
    with pytest.raises(FixupError, match="disagree about its namer dot"):
        t.transliterate("He sees Old Ones.", fixups=fx)


def test_a_rules_row_that_cancels_nothing_is_an_error(
    t: Transliterator, tmp_path: Path
) -> None:
    fixups = load_fixups([tier(tmp_path, dot=[["breton", "", "rules", ""]])])
    with pytest.raises(FixupError) as raised:
        t.compile(fixups)
    assert str(raised.value) == (
        f"{tmp_path / 'dots.tsv'}:2: dot “breton”: no yes or no row for 'breton' "
        f"is in this tier or an earlier one, so the row cancels nothing; remove it"
    )
    # A row of a later tier does not count: a tier cannot cancel what comes after it.
    earlier = tier(tmp_path / "earlier", dot=[["breton", "", "rules", ""]])
    later = tier(tmp_path / "later", dot=[["breton", "a Breton", "no", ""]])
    with pytest.raises(FixupError, match="cancels nothing"):
        t.compile(load_fixups([earlier, later]))


def test_a_yes_dot_on_a_word_in_latin_letters_is_an_error(
    t: Transliterator, tmp_path: Path
) -> None:
    text = '<p>We saw <i xml:lang="x-martian">Kukan</i> Sid there.</p>'
    fx = compiled(t, tmp_path, dot=[["kukan", "", "yes", "a name"]])
    with pytest.raises(FixupError) as raised:
        t.transliterate(text, markup=True, fixups=fx)
    assert str(raised.value).startswith(
        f"{tmp_path / 'dots.tsv'}:2: dot “kukan”: “Kukan” in "
    )
    assert "is written in Latin letters" in str(raised.value)
    # A no row on such a word does nothing, and is reported as unused.
    fx = compiled(t, tmp_path / "no", dot=[["kukan", "", "no", ""]])
    result = t.transliteration(text, markup=True, fixups=fx)
    assert result.text == t.transliterate(text, markup=True)
    assert result.used_fixups() == frozenset()


# --- respellings --------------------------------------------------------------

WIND = qs("·Way·It·No·Day")


def test_a_respelling_applies_inside_its_phrase_and_nowhere_else(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, respelling=[["wind", "the wind had", "wɪnd", "", ""]])
    first, second = [
        p
        for p in pieces(t, "The wind had shifted. The wind rose.", fx)
        if p.key == "wind"
    ]
    assert (first.status, first.spelling) == (Status.MATCHED, WIND)
    assert kinds(first) == {Kind.RESPELLING}
    assert second.status is Status.AMBIGUOUS
    assert second.fixups == ()


def test_a_respelling_phrase_is_found_across_inline_tags_and_hyphens(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        respelling=[
            ["wind", "the wind had", "wɪnd", "", ""],
            ["wind", "wind-rotor", "wɪnd", "", ""],
            ["tinged", "purple-tinged", "tɪndʒd", "", "from tinge"],
        ],
    )
    text = "<p>The <i>wind</i> had shifted under a purple-tinged sky; the wind-rotor turned.</p>"
    got = [p for p in pieces(t, text, fx, markup=True) if p.key in ("wind", "tinged")]
    assert [(p.text, p.spelling) for p in got] == [
        ("wind", WIND),
        ("tinged", qs("·Tea·It·No·Jay·Day")),
        ("wind", WIND),
    ]
    assert all(p.status is Status.MATCHED for p in got)


def test_a_respelling_phrase_matches_in_any_case(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, respelling=[["wind", "THE WIND HAD", "wɪnd", "", ""]])
    assert piece(t, "The wind had shifted.", "wind", fx).spelling == WIND


def test_a_respelling_with_no_phrase_applies_everywhere(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, respelling=[["against", "", "əˈɡenst", "", ""]])
    got = piece(t, "They fought against the king.", "against", fx)
    assert (got.status, got.alternatives) == (
        Status.MATCHED,
        (qs("·Utter·Gay·Et·No·See·Tea"),),
    )


def test_a_respelling_follows_the_options(t: Transliterator, tmp_path: Path) -> None:
    fx = compiled(
        t,
        tmp_path,
        respelling=[
            ["axes", "ice axes", "ˈæksƏz", "", ""],
            ["always", "", "ˈɔːlweɪz", "", ""],
        ],
    )
    text = "ice axes are always sharp"
    assert piece(t, text, "axes", fx).spelling == qs("·At·Excite·Zoo")
    assert piece(t, text, "axes", fx, x_letters=False).spelling == qs("·At·Key·See·Zoo")
    assert piece(t, text, "always", fx).spelling == qs("·Awe·Low·Way·Utter·Zoo")
    assert piece(t, text, "always", fx, junior=True).spelling == qs(
        "·Awe·Low·Way·Eight·Zoo"
    )


THAT_IN_FULL = qs("·They·At·Tea")
THAT_SIGN = qs("·They·Tea")


def test_a_respellings_pos_chooses_between_rows_with_one_ipa(
    t: Transliterator, tmp_path: Path
) -> None:
    # Both lexicon rows of that have the IPA ðæt, so the IPA cannot say which one a row means.
    fx = compiled(
        t,
        tmp_path,
        respelling=[
            ["that", "always find that", "ðæt", "DT0", "the demonstrative"],
            ["that", "meant that sounds", "ðæt", "CJT", "the conjunction"],
        ],
    )
    text = "We always find that. It meant that sounds like these were letters."
    first, second = [p for p in pieces(t, text, fx) if p.key == "that"]
    assert (first.spelling, second.spelling) == (THAT_IN_FULL, THAT_SIGN)
    assert kinds(first) == kinds(second) == {Kind.RESPELLING}
    # The conjunction's row has a Junior column, which spells it in full.
    junior = [p for p in pieces(t, text, fx, junior=True) if p.key == "that"]
    assert [p.spelling for p in junior] == [THAT_IN_FULL, THAT_IN_FULL]


def test_a_respellings_pos_chooses_between_pronunciation_rows_with_one_ipa(
    t: Transliterator, tmp_path: Path
) -> None:
    # The Manual's terminal -ful depends on the part of speech, so these two rows have one IPA and two spellings.
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[
            ["zorbful", "NN1", "ˈzɔːbfʊl", ""],
            ["zorbful", "AJ0", "ˈzɔːbfʊl", ""],
        ],
        respelling=[["zorbful", "zorbful and", "ˈzɔːbfʊl", "NN1", ""]],
    )
    got = piece(t, "He was zorbful and glad.", "zorbful", fx)
    assert got.spelling == qs("·Zoo·Awe·Bay·Fee·Foot·Low")
    assert sorted(rule.describe() for rule in got.fixups) == [
        "pronunciation “zorbful” NN1",
        "respelling “zorbful” in “zorbful and”",
    ]


def test_a_respelling_counts_as_used_when_the_tag_agrees(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "He used to keep them."
    assert piece(t, text, "used", None).spelling == qs("·Ye·Ooze·See·Tea")
    fx = compiled(
        t,
        tmp_path,
        respelling=[["used", "he used to keep", "juːzd", "", "employed"]],
    )
    got = piece(t, text, "used", fx)
    assert got.spelling == qs("·Ye·Ooze·Zoo·Day")
    fx = compiled(
        t, tmp_path / "again", respelling=[["lead", "you lead the way", "liːd", "", ""]]
    )
    lead = piece(t, "You lead the way.", "lead", fx)
    assert lead.spelling == piece(t, "You lead the way.", "lead", None).spelling
    assert kinds(lead) == {Kind.RESPELLING}


def test_a_respelling_decides_a_word_before_to_by_either_ipa(
    t: Transliterator, tmp_path: Path
) -> None:
    form, usual = qs("·He·At·See"), qs("·He·At·Zoo")
    text = "You ought to hear what he has to say."
    got = piece(t, text, "has", None)
    assert (got.status, got.alternatives) == (Status.AMBIGUOUS, (form, usual))
    # hæs is the form of has before “to”, which no lexicon row has.
    for ipa, spelling in (("hæs", form), ("hæz", usual)):
        fx = compiled(
            t, tmp_path / ipa, respelling=[["has", "what he has to say", ipa, "", ""]]
        )
        got = piece(t, text, "has", fx)
        assert (got.status, got.spelling) == (Status.MATCHED, spelling)
        assert kinds(got) == {Kind.RESPELLING}
    fixups = load_fixups(
        [tier(tmp_path / "pos", respelling=[["has", "", "hæs", "VHZ", ""]])]
    )
    with pytest.raises(FixupError, match="is the form of 'has' before “to”"):
        t.compile(fixups)
    fixups = load_fixups(
        [tier(tmp_path / "bad", respelling=[["has", "", "hɑːz", "", ""]])]
    )
    with pytest.raises(FixupError, match=r"its rows have \[.*'hæs'.*\]"):
        t.compile(fixups)


def test_a_respelling_with_a_phrase_reaches_a_word_inside_a_lexicon_phrase(
    t: Transliterator, tmp_path: Path
) -> None:
    led, leed = qs("·Low·Et·Day"), qs("·Low·Eat·Day")
    assert "lead singer" in t.merged_phrases
    fx = compiled(
        t,
        tmp_path,
        respelling=[
            ["lead", "lead singer bowed", "led", "", "the metal"],
            ["read", "re-read the letter", "red", "", "the past tense"],
        ],
    )
    # The phrase is merged, and written with its own spelling, wherever the rule does not apply.
    doc = t.tokenize("The lead singer sang.", fx)
    assert [token.text for token in doc] == ["The", "lead singer", "sang", "."]
    # Where the rule applies, the phrase is left as its words, and the rule decides its word.
    doc = t.tokenize("The lead singer bowed.", fx)
    assert [token.text for token in doc][:3] == ["The", "lead", "singer"]
    got = piece(t, "The lead singer bowed.", "lead", fx)
    assert (got.spelling, kinds(got)) == (led, {Kind.RESPELLING})
    assert piece(t, "The lead singer bowed.", "singer", fx).status is Status.MATCHED
    # A hyphenated entry is a lexicon phrase too.
    assert piece(t, "He re-read the letter.", "read", fx).spelling == qs("·Roe·Et·Day")
    assert piece(t, "He will re-read it.", "re-read", fx).status is Status.MATCHED
    assert (
        fx.unused(
            t.transliteration(
                "The lead singer bowed. He re-read the letter.", fixups=fx
            ).used_fixups()
        )
        == []
    )
    # A rule with no phrase applies to its word where it stands alone, and leaves the phrases merged.
    every = compiled(t, tmp_path / "every", respelling=[["lead", "", "led", "", ""]])
    found = pieces(t, "The lead singer sold the lead.", every)
    assert [(p.text, p.spelling.split(" ")[0]) for p in found if "lead" in p.text] == [
        ("lead singer", leed),
        ("lead", led),
    ]
    # A reading reaches its word in the same way.
    reading = compiled(
        t, tmp_path / "reading", reading=[["lead", "lead singer bowed", "chief", ""]]
    )
    got = piece(t, "The lead singer bowed.", "lead", reading)
    assert (got.key, kinds(got)) == ("chief", {Kind.READING})


def test_a_respelling_applies_where_occurrences_of_its_phrase_overlap(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, respelling=[["wind", "wind and wind", "waɪnd", "", ""]])
    winds = [p for p in pieces(t, "Wind and wind and wind.", fx) if p.key == "wind"]
    assert [kinds(p) for p in winds] == [{Kind.RESPELLING}] * 3
    assert len({p.spelling for p in winds}) == 1


def test_phrases_are_normalized_as_the_analysis_copy_is() -> None:
    assert PHRASE_CHARACTERS == ANALYSIS_CHARACTERS
    assert normalized_phrase("‘wind’\u200bhad\u2060 it") == "`wind' had it"


def test_respellings_that_disagree_about_a_word_are_an_error(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        respelling=[
            ["wind", "the wind had", "wɪnd", "", ""],
            ["wind", "wind had shifted", "waɪnd", "", ""],
        ],
    )
    with pytest.raises(FixupError, match="both apply to “wind”"):
        t.transliterate("The wind had shifted.", fixups=fx)


# --- tiers --------------------------------------------------------------------


def test_a_later_tier_replaces_an_earlier_tiers_rule_for_the_same_word(
    t: Transliterator, tmp_path: Path
) -> None:
    collection = tier(
        tmp_path / "collection",
        alias=[["odor", "odour", ""]],
        name=[["sid", ""]],
    )
    book = tier(tmp_path / "book", spelling=[["odor", "·Owe·Day·Utter·Roe", ""]])
    fixups = load_fixups([collection, book])
    assert [rule.describe() for rule in fixups.overridden] == ["alias “odor”"]
    assert [(rule.describe(), rule.tier) for rule in fixups.rules] == [
        ("name “sid”", 0),
        ("spelling “odor”", 1),
    ]
    got = piece(t, "a faint odor", "odor", t.compile(fixups))
    assert got.spelling == qs("·Owe·Day·Utter·Roe")


def test_the_latest_tiers_respelling_decides_a_word(
    t: Transliterator, tmp_path: Path
) -> None:
    collection = tier(
        tmp_path / "collection", respelling=[["wind", "the wind had", "waɪnd", "", ""]]
    )
    book = tier(tmp_path / "book", respelling=[["wind", "", "wɪnd", "", ""]])
    fx = t.compile(load_fixups([collection, book]))
    got = piece(t, "The wind had shifted.", "wind", fx)
    assert got.spelling == WIND
    assert [rule.tier for rule in got.fixups] == [1]


def test_a_missing_directory_is_an_empty_tier(tmp_path: Path) -> None:
    book = tier(tmp_path / "book", name=[["sid", ""]])
    fixups = load_fixups([tmp_path / "no-such-directory", book])
    assert [rule.tier for rule in fixups.rules] == [1]


def test_a_directory_inside_a_tier_is_not_read(tmp_path: Path) -> None:
    # The book build keeps each story's tier inside the book's tier, and passes it to load_fixups() as a tier of its own.
    book = tier(tmp_path / "book", name=[["sid", ""]])
    story = tier(book / "story", name=[["kukan", ""]])
    write_tsv(story / "pronunciation.tsv", ["word", "pos", "ipa", "note"], [])
    fixups = load_fixups([book])
    assert [rule.word for rule in fixups.rules] == ["sid"]
    (story / "pronunciation.tsv").unlink()
    both = load_fixups([book, story])
    assert [(rule.word, rule.tier) for rule in both.rules] == [("sid", 0), ("kukan", 1)]


# --- errors -------------------------------------------------------------------


def error_of(*directories: Path) -> str:
    with pytest.raises(FixupError) as raised:
        load_fixups(list(directories))
    return str(raised.value)


def test_a_word_repeated_in_one_tier_is_an_error_naming_both_rows(
    tmp_path: Path,
) -> None:
    directory = tier(
        tmp_path,
        alias=[["odor", "odour", ""]],
        spelling=[["f.s.", "·Fee·Pea·See", ""], ["odor", "·Owe·Day·Utter·Roe", ""]],
    )
    spellings, aliases = directory / "spellings.tsv", directory / "aliases.tsv"
    assert error_of(directory) == (
        f"{spellings}:3: spelling “odor” is already in this tier at {aliases}:2"
    )


def test_two_pronunciations_need_different_parts_of_speech(tmp_path: Path) -> None:
    rows = [["terran", "AJ0", "ˈterən", ""], ["terran", "NN1", "ˈterən", ""]]
    load_fixups([tier(tmp_path / "ok", pronunciation=rows)])
    bad = tier(tmp_path / "bad", pronunciation=[*rows, ["terran", "AJ0", "ˈterən", ""]])
    assert error_of(bad).startswith(f"{bad / 'pronunciations.tsv'}:4: ")


@pytest.mark.parametrize(
    ("kind", "rows", "message"),
    [
        ("pronunciation", [["zorb", "NN1", "ˈzɔː§b", ""]], ":2: cannot spell"),
        ("pronunciation", [["zorb", "noun", "zɔːb", ""]], ":2: pos must be a C5 tag"),
        (
            "pronunciation",
            [["Zorb", "NN1", "zɔːb", ""]],
            ":2: word 'Zorb' must be lowercase",
        ),
        (
            "alias",
            [["level’ll", "level", ""]],
            "must be lowercase and use a straight apostrophe",
        ),
        ("spelling", [["fps", "·Fee·Pea·Se", ""]], ":2: unknown letter names ['Se']"),
        ("spelling", [["fps", "Fee", ""]], ":2: spelling must be ·-prefixed"),
        ("spelling", [["zork", "·No&·Awe", ""]], ":2: spelling '·No&·Awe' has ['&']"),
        (
            "spelling",
            [["zork", "·No<·Awe>", ""]],
            ":2: spelling '·No<·Awe>' has ['<', '>']",
        ),
        ("initial", [["H", "beam", "·He<", ""]], ":2: spelling '·He<' has ['<']"),
        ("pronunciation", [["zzq", "NN1", "ˈ", ""]], ":2: the IPA 'ˈ' spells no"),
        ("pronunciation", [["zzq", "NN1", "  ", ""]], ":2: the IPA '  ' spells no"),
        (
            "respelling",
            [["wind", "the gale had", "wɪnd", "", ""]],
            ":2: the phrase 'the gale had' does not contain",
        ),
        (
            "respelling",
            [["that", "", "ðæt", "conjunction", ""]],
            ":2: pos must be empty or a C5 tag",
        ),
        ("clitic", [["level'll", "level", "'l", ""]], ":2: clitic must be one of"),
        (
            "clitic",
            [["levels'll", "level", "'ll", ""]],
            ':2: word "levels\'ll" must be the stem',
        ),
        (
            "initial",
            [["h", "beam", "·He", ""]],
            ":2: initial must be one capital letter",
        ),
        ("name", [["sid"]], ":2: expected 2 fields, got 1"),
        (
            "title",
            [["deputy  inspector", ""]],
            ":2: the words of the compound title 'deputy  inspector' must be",
        ),
        (
            "reading",
            [["la", "", "la", ""]],
            ":2: a reading's headword must differ from its word",
        ),
        (
            "reading",
            [["la", "New Orleans, LA", "Louisiana", ""]],
            ":2: headword 'Louisiana' must be lowercase",
        ),
        (
            "reading",
            [["la", "New Orleans", "louisiana", ""]],
            ":2: the phrase 'New Orleans' does not contain",
        ),
        (
            "dot",
            [["old", "Old Ones", "maybe", ""]],
            ":2: dot must be yes, no or rules",
        ),
        ("dot", [["old", "Great Ones", "yes", ""]], ":2: the phrase 'Great Ones'"),
    ],
)
def test_a_bad_row_is_an_error_naming_its_file_and_line(
    tmp_path: Path, kind: str, rows: list[list[str]], message: str
) -> None:
    directory = tier(tmp_path, **{kind: rows})
    error = error_of(directory)
    assert error.startswith(str(directory / FILES[Kind(kind)].name))
    assert message in error


def test_a_clitic_on_a_pronunciation_that_spells_nothing_is_an_error(
    tmp_path: Path,
) -> None:
    directory = tier(
        tmp_path,
        pronunciation=[["zzq", "NN1", "ˈ", ""]],
        clitic=[["zzq's", "zzq", "'s", ""]],
    )
    assert error_of(directory).startswith(f"{directory / 'pronunciations.tsv'}:2: ")


def test_a_file_that_is_not_utf8_is_an_error_naming_its_file_and_line(
    tmp_path: Path,
) -> None:
    (tmp_path / "names.tsv").write_bytes(b"word\tnote\nsid\t\nz\xf6rbo\t\n")
    assert error_of(tmp_path).startswith(f"{tmp_path / 'names.tsv'}:3: not UTF-8")


def test_a_repeated_pronunciation_names_the_row_it_repeats(tmp_path: Path) -> None:
    rows = [
        ["terran", "NN1", "ˈterən", ""],
        ["terran", "AJ0", "ˈterən", ""],
        ["terran", "AJ0", "ˈterən", ""],
    ]
    directory = tier(tmp_path, pronunciation=rows)
    path = directory / "pronunciations.tsv"
    assert error_of(directory) == (
        f"{path}:4: pronunciation “terran” AJ0 is already in this tier at {path}:3"
    )


def test_an_unknown_tag_on_a_heteronym_names_its_own_row(tmp_path: Path) -> None:
    rows = [
        ["zzword", "NN1", "zæt", ""],
        ["zzword", "VVD", "zɪt", ""],
        ["zzword", "ZZZ", "zɒt", ""],
    ]
    directory = tier(tmp_path, pronunciation=rows)
    error = error_of(directory)
    assert error.startswith(f"{directory / 'pronunciations.tsv'}:4: ")
    assert "'ZZZ'" in error


def test_a_bad_header_and_an_unknown_file_are_errors(tmp_path: Path) -> None:
    headers = tmp_path / "headers"
    headers.mkdir()
    write_tsv(headers / "names.tsv", ["name", "note"], [["sid", ""]])
    assert error_of(headers).startswith(f"unexpected header in {headers / 'names.tsv'}")
    unknown = tmp_path / "unknown"
    unknown.mkdir()
    write_tsv(unknown / "pronunciation.tsv", ["word", "pos", "ipa", "note"], [])
    assert error_of(unknown).startswith(
        f"{unknown / 'pronunciation.tsv'}: not a fix-up file"
    )


@pytest.mark.parametrize(
    ("kind", "row", "message"),
    [
        (
            "pronunciation",
            ["cat", "NN1", "kæt", ""],
            "the lexicon already spells 'cat'",
        ),
        (
            "alias",
            ["odor", "xyzzy", ""],
            "neither the lexicon nor a pronunciation row spells 'xyzzy'",
        ),
        (
            "clitic",
            ["xyzzy'll", "xyzzy", "'ll", ""],
            "neither the lexicon nor a pronunciation row spells 'xyzzy'",
        ),
        (
            "respelling",
            ["wind", "", "wiːnd", "", ""],
            "no row for 'wind' has the IPA 'wiːnd'",
        ),
        (
            "respelling",
            ["that", "", "ðæt", "", ""],
            "are spelled 2 ways, so the IPA does not choose one; give the row's C5 tag "
            "in pos, which is one of ['AJ0', 'AV0', 'CJT', 'DT0']",
        ),
        (
            "respelling",
            ["that", "", "ðæt", "NN1", ""],
            "no row for 'that' with the IPA 'ðæt' has the pos 'NN1'; those rows have "
            "['AJ0', 'AV0', 'CJT', 'DT0']",
        ),
        (
            "respelling",
            ["wind", "", "wɪnd", "NN1", ""],
            "the rows for 'wind' with the IPA 'wɪnd' have one spelling, so the IPA "
            "chooses the row; leave pos empty",
        ),
        ("title", ["captain", ""], "'captain' is already in TITLES"),
        ("title", ["second mate", ""], "'second mate' is already in TITLES"),
    ],
)
def test_a_row_that_does_not_fit_the_lexicon_is_an_error_when_compiled(
    t: Transliterator, tmp_path: Path, kind: str, row: list[str], message: str
) -> None:
    fixups = load_fixups([tier(tmp_path, **{kind: [row]})])
    with pytest.raises(FixupError) as raised:
        t.compile(fixups)
    assert str(raised.value).startswith(f"{tmp_path / FILES[Kind(kind)].name}:2: ")
    assert message in str(raised.value)


def test_fixups_compiled_for_another_transliterator_are_refused(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, name=[["sid", ""]])
    other = object.__new__(Transliterator)
    with pytest.raises(ValueError, match="another Transliterator"):
        Transliterator.transliteration(other, "Sid", fixups=fx)


# --- usage --------------------------------------------------------------------


def test_the_rules_no_conversion_used_are_reported_with_file_and_line(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        respelling=[
            ["wind", "the wind had", "wɪnd", "", ""],
            ["wind", "where wind and dust", "wɪnd", "", ""],
        ],
        alias=[["odor", "odour", ""], ["vise", "vice", ""]],
        title=[["major", ""]],
    )
    first = t.transliteration("The wind had shifted.", fixups=fx)
    second = t.transliteration("a faint odor", fixups=fx)
    used = first.used_fixups() | second.used_fixups()
    unused = fx.unused(used)
    assert [str(rule) for rule in unused] == [
        f"{tmp_path / 'aliases.tsv'}:3: alias “vise”",
        f"{tmp_path / 'respellings.tsv'}:3: respelling “wind” in “where wind and dust”",
        f"{tmp_path / 'titles.tsv'}:2: title “major”",
    ]
    assert all(isinstance(rule, Rule) for rule in unused)


def test_a_name_spacy_already_dots_is_unused(t: Transliterator, tmp_path: Path) -> None:
    fx = compiled(t, tmp_path, name=[["jack", ""]])
    result = t.transliteration("At Rome, Jack met Mr Harold Jones", fixups=fx)
    assert next(p for p in result.pieces() if p.text == "Jack").dot == "·"
    assert result.used_fixups() == frozenset()


def test_a_name_that_makes_the_next_name_continue_it_is_used(
    t: Transliterator, tmp_path: Path
) -> None:
    text = '<p>We saw <i xml:lang="x-martian">Kukan</i> Sid there.</p>'

    def convert(directory: str, names: list[str]) -> tuple[str, list[str]]:
        fx = compiled(t, tmp_path / directory, name=[[n, ""] for n in names])
        result = t.transliteration(text, markup=True, fixups=fx)
        sid = next(p for p in result.pieces() if p.text == "Sid")
        return sid.dot, [rule.word for rule in fx.unused(result.used_fixups())]

    # Kukan, kept in Latin letters, is a name, so Sid continues its name and takes no dot. Without the sid row Sid takes no dot either, so that row decides nothing here.
    assert convert("both", ["kukan", "sid"]) == ("", ["sid"])
    assert convert("sid", ["sid"]) == ("·", [])


def test_a_title_before_a_hyphen_and_a_lowercase_word_is_unused(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, title=[["major", ""]])
    result = t.transliteration("He was a Major-general then.", fixups=fx)
    assert result.text == t.transliterate("He was a Major-general then.")
    assert result.used_fixups() == frozenset()


def test_the_letter_after_an_initial_a_row_writes_takes_no_second_dot(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, initial=[["H", "p", "·He", "Henry"]])
    h, _, p = pieces(t, "The photographs were by H. P. Robinson.", fx)[4:7]
    assert (h.spelling, h.dot) == (qs("·He"), "·")
    # The P has no row, so it is written as the letter's name. It is the name after the initial H.
    assert (p.spelling, p.dot) == (t.letter_spellings["p"], "")
    assert kinds(p) == {Kind.INITIAL}


def test_no_initials_row_writes_a_letter_of_an_initialism(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, initial=[["H", "p", "·He", "Henry"]])
    result = t.transliteration("He fitted a 40 H.P. engine to the launch.", fixups=fx)
    h, _, p = result.pieces()[4:7]
    assert (h.spelling, h.dot) == (t.letter_spellings["h"], "·")
    assert (p.spelling, p.dot) == (t.letter_spellings["p"], "")
    assert result.used_fixups() == frozenset()


def test_an_initialism_in_capitals_with_periods_takes_the_dot_whatever_its_row(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        spelling=[["a.a.s.", "·Utter.·Ah.·See.", "American Archeological Society"]],
        alias=[["p.m.", "pm", ""]],
        name=[["fleet", ""]],
    )
    got = piece(t, "the 1908 A.A.S. meeting", "A.A.S.", fx)
    assert (got.dot, got.spelling) == (
        "·",
        qs("·Utter") + "." + qs("·Ah") + "." + qs("·See") + ".",
    )
    assert kinds(got) == {Kind.SPELLING}
    # The row for the time of day also writes the initialism P.M., which then has the one dot that PM has.
    assert piece(t, "The P.M. was not amused.", "P.M.", fx).dot == "·"
    assert piece(t, "It began at ten p.m. that night.", "p.m.", fx).dot == ""
    # An initialism is a name of its own after a word that is part of another name.
    assert dots(t, "They met at Fleet H.Q. that night.", fx, "Fleet", "H", "Q") == [
        True,
        True,
        False,
    ]


def test_a_story_can_write_an_initialism_and_a_word_with_one_key_differently(
    t: Transliterator, tmp_path: Path
) -> None:
    # A key matches its word in any case, so the alias for the time of day also writes the initialism P.M.
    collection = tier(tmp_path / "collection", alias=[["p.m.", "pm", "the time"]])
    story = tier(
        tmp_path / "story",
        spelling=[["p.m.", "·Pea.·May.", "Prime Minister"]],
        reading=[["p.m.", "at ten p.m.", "pm", "the time"]],
    )
    fx = t.compile(load_fixups([collection, story]))
    text = "The P.M. was not amused. Our vigil began at ten p.m. that night."
    got = {p.text: p for p in pieces(t, text, fx)}
    assert (got["P.M."].dot, got["P.M."].spelling) == (
        "·",
        qs("·Pea") + "." + qs("·May") + ".",
    )
    assert (got["p.m."].dot, got["p.m."].spelling) == ("", qs("·Pea·Eat·Et·May"))
    assert fx.unused(t.transliteration(text, fixups=fx).used_fixups()) == []


def test_a_reading_of_an_initialism_is_dotted_by_its_headword(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "He wrote N.Y. on the card."

    def dot(fx: CompiledFixups) -> str:
        # spaCy marks N.Y. as a place, which would give the dot whatever the rows say.
        doc = t.tokenize(text, fx)
        doc.set_ents([], default="outside")
        (found,) = [p for p in t.pieces(doc, Options(), fx) if p.text == "N.Y."]
        return found.dot

    alias = compiled(t, tmp_path / "alias", alias=[["n.y.", "york", ""]])
    assert dot(alias) == "·"
    reading = compiled(
        t, tmp_path / "reading", reading=[["n.y.", "wrote N.Y. on", "york", ""]]
    )
    assert dot(reading) == ""


def test_an_initial_kept_in_latin_is_not_written_or_used(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, initial=[["H", "beam", "·He", ""]])
    text = '<p>By <i xml:lang="fr">H</i>. Beam Piper.</p>'
    result = t.transliteration(text, markup=True, fixups=fx)
    assert result.text == t.transliterate(text, markup=True)
    assert result.used_fixups() == frozenset()


def test_an_initial_is_found_across_whitespace_tokens(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, initial=[["H", "beam", "·He", ""]])
    h = pieces(t, "H.  Beam Piper wrote it.", fx)[0]
    assert (h.dot, h.spelling, kinds(h)) == ("·", qs("·He"), {Kind.INITIAL})


def test_using_fixups_leaves_the_transliterator_unchanged(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "<p>The wind had shifted; the 4000-f.s. bullet left an odor. Sid, Major Smith.</p>"
    before = t.transliterate(text, markup=True)
    fx = compiled(
        t,
        tmp_path,
        respelling=[["wind", "the wind had", "wɪnd", "", ""]],
        spelling=[["f.s.", "·Fee·Pea·See", ""]],
        alias=[["odor", "odour", ""]],
        name=[["sid", ""]],
        title=[["major", ""]],
    )
    with_fixups = t.transliterate(text, markup=True, fixups=fx)
    assert with_fixups != before
    assert t.transliterate(text, markup=True) == before
    assert t.transliterate(text, markup=True, fixups=fx) == with_fixups


def test_text_kept_in_latin_is_not_touched(t: Transliterator, tmp_path: Path) -> None:
    fx = compiled(
        t,
        tmp_path,
        alias=[["odor", "odour", ""]],
        respelling=[["wind", "wind", "wɪnd", "", ""]],
        # This reading and the respelling both apply to the kept wind and would be an error on a word written in Quikscript.
        reading=[["odor", "", "smell", ""], ["wind", "odor wind", "breeze", ""]],
    )
    text = '<p><i xml:lang="x-martian">odor wind</i> odor</p>'
    kept_odor, kept_wind, odor = pieces(t, text, fx, markup=True)
    assert (kept_odor.status, kept_wind.status) == (Status.KEPT, Status.KEPT)
    assert kept_odor.fixups == kept_wind.fixups == ()
    assert odor.status is Status.MATCHED


# --- the namer dot without fix-ups --------------------------------------------


def test_a_title_dots_a_name_spacy_marks_no_entity_for(t: Transliterator) -> None:
    got = [(p.text, p.dot) for p in pieces(t, "Yes, you have a word, Dr. Dane.", None)]
    assert ("Dr.", "·") in got and ("Dane", "") in got


def test_a_lowercase_word_is_not_dotted_as_a_name(t: Transliterator) -> None:
    doc = t.tokenize("the open spaces of park and plaza")
    assert doc[-1].ent_type_ == "GPE"
    assert piece(t, "the open spaces of park and plaza", "plaza", None).dot == ""


def test_the_dot_goes_on_the_first_capitalized_word_of_an_entity(
    t: Transliterator,
) -> None:
    text = "There is no Rosetta Stone, not anywhere on Mars."
    doc = t.tokenize(text)
    assert [(tok.text, tok.ent_iob_) for tok in doc][2:5] == [
        ("no", "B"),
        ("Rosetta", "I"),
        ("Stone", "I"),
    ]
    got = {p.text: p.dot for p in pieces(t, text, None)}
    assert (got["no"], got["Rosetta"], got["Stone"]) == ("", "·", "")


def test_von_begins_a_name_and_the_word_after_it_continues_it(
    t: Transliterator, tmp_path: Path
) -> None:
    got = {p.text: p.dot for p in pieces(t, "I met von Braun yesterday.", None)}
    assert got["von"] == "·"
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[
            ["selim", "NP0", "səˈliːm", ""],
            ["ohlmhorst", "NP0", "ˈəʊlmhɔːRst", ""],
        ],
    )
    # spaCy tags Old as a proper noun, but a proper-noun tag alone does not make a word part of a name.
    got = {p.text: p.dot for p in pieces(t, "Old Selim von Ohlmhorst nodded.", fx)}
    assert (got["Old"], got["Selim"], got["von"], got["Ohlmhorst"]) == ("", "·", "", "")
    got = {p.text: p.dot for p in pieces(t, "Von Ohlmhorst nodded.", fx)}
    assert (got["Von"], got["Ohlmhorst"]) == ("·", "")


def test_a_name_after_a_hyphen_continues_the_name_before_it(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[["crò", "NP0", "krəʊ", ""], ["magnon", "NP0", "ˈmæɡnən", ""]],
    )
    got = [(p.text, p.dot) for p in pieces(t, "the first Crò-Magnon cave", fx)]
    assert got[2:5] == [("Crò", "·"), ("-", ""), ("Magnon", "")]


# --- tokens that mix letters with other characters ----------------------------


@pytest.mark.parametrize("word", ["R’lyeh", "D’Iberville", "level’ll", "AT&T", "Ph.D."])
def test_a_token_with_a_letter_and_no_row_is_unmatched(
    t: Transliterator, tmp_path: Path, word: str
) -> None:
    got = piece(t, f"the {word} here", word, None)
    assert got.status is Status.UNMATCHED
    assert got.marked().startswith(word + "✢")
    key = word.lower().replace("’", "'")
    fx = compiled(t, tmp_path, spelling=[[key, "·Roe·Low·Et·Ye", ""]])
    assert piece(t, f"the {word} here", word, fx).status is Status.MATCHED


# --- the CLI ------------------------------------------------------------------


def run_main(
    t: Transliterator, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> int:
    monkeypatch.setattr(latin2qs, "Transliterator", lambda lexicon: t)
    return main(args)


def test_strict_fails_only_on_the_last_tiers_unused_rules(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    source.write_text("A faint odor.\n", encoding="utf-8")
    collection = tier(
        tmp_path / "collection", alias=[["odor", "odour", ""], ["vise", "vice", ""]]
    )
    book = tier(tmp_path / "book", name=[["sid", ""]])
    empty = tmp_path / "empty"
    empty.mkdir()

    args = [
        "--strict",
        "--fixups",
        str(collection),
        "--fixups",
        str(empty),
        str(source),
    ]
    assert run_main(t, monkeypatch, args) == 0
    out, err = capsys.readouterr()
    assert "✢" not in out
    assert err.splitlines() == [f"{collection / 'aliases.tsv'}:3: unused alias “vise”"]

    args = ["--strict", "--fixups", str(collection), "--fixups", str(book), str(source)]
    assert run_main(t, monkeypatch, args) == 1
    assert capsys.readouterr().err.splitlines() == [
        f"{collection / 'aliases.tsv'}:3: unused alias “vise”",
        f"{book / 'names.tsv'}:2: unused name “sid”",
    ]

    assert run_main(t, monkeypatch, ["--fixups", str(book), str(source)]) == 0
    assert capsys.readouterr().err == ""


def test_the_cli_reports_a_bad_fixup_file_and_a_missing_directory(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    source.write_text("the cat\n", encoding="utf-8")
    bad = tier(tmp_path / "bad", pronunciation=[["cat", "NN1", "kæt", ""]])
    assert run_main(t, monkeypatch, ["--fixups", str(bad), str(source)]) == 2
    err = capsys.readouterr().err
    assert re.fullmatch(
        rf"latin2qs: {re.escape(str(bad / 'pronunciations.tsv'))}:2: .*the lexicon already spells 'cat'.*\n",
        err,
    )
    with pytest.raises(SystemExit):
        run_main(t, monkeypatch, ["--fixups", str(tmp_path / "missing"), str(source)])


# --- determinism --------------------------------------------------------------

DETERMINISM_TEXT = (
    "<p>The wind had shifted; Sid and Major Smith left an odor at the 4000-f.s. "
    "mark. H. Beam Piper said ‘the boys’ and Lattimer left.</p>\n"
    "<p>They fought against the xyzzy.</p>\n"
)


def determinism_tier(directory: Path) -> Path:
    return tier(
        directory,
        pronunciation=[["lattimer", "NP0", "ˈlætɪməR", ""]],
        respelling=[
            ["wind", "the wind had", "wɪnd", "", ""],
            ["against", "", "əˈɡenst", "", ""],
        ],
        spelling=[["f.s.", "·Fee·Pea·See", ""]],
        alias=[["odor", "odour", ""], ["vise", "vice", ""]],
        name=[["sid", ""]],
        title=[["major", ""]],
        initial=[["H", "beam", "·He", ""]],
        reading=[["odor", "left an odor", "smell", ""]],
        dot=[["sid", "Sid and Major", "no", ""], ["smith", "Major Smith", "yes", ""]],
    )


def test_the_output_is_the_same_on_every_call_and_for_every_transliterator(
    t: Transliterator, tmp_path: Path
) -> None:
    fixups = load_fixups([determinism_tier(tmp_path)])

    def output(transliterator: Transliterator) -> tuple[str, list[str]]:
        fx = transliterator.compile(fixups)
        result = transliterator.transliteration(
            DETERMINISM_TEXT, markup=True, fixups=fx
        )
        return result.text, [str(rule) for rule in fx.unused(result.used_fixups())]

    first = output(t)
    assert output(t) == first
    assert output(t) == first
    assert output(Transliterator()) == first


def test_the_cli_output_does_not_depend_on_the_hash_seed(tmp_path: Path) -> None:
    directory = determinism_tier(tmp_path / "fixups")
    source = tmp_path / "in.html"
    source.write_text(DETERMINISM_TEXT, encoding="utf-8")
    args = ["--strict", "--markup", "--fixups", str(directory), str(source)]
    runs = [
        subprocess.run(
            [sys.executable, "-m", "qslex.latin2qs", *args],
            capture_output=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
            check=False,
        )
        for seed in ("1", "2")
    ]
    assert [run.returncode for run in runs] == [1, 1]
    assert runs[0].stdout and runs[0].stdout == runs[1].stdout
    assert runs[0].stderr and runs[0].stderr == runs[1].stderr


def test_rows_and_pronunciations_read_the_word_fixups(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(
        t,
        tmp_path,
        pronunciation=[
            ["zorf", "NN1", "zɔːRf", ""],
            ["zorf", "VVB", "zəˈRɒf", ""],
        ],
        alias=[["zorph", "zorf", ""]],
        clitic=[["zorf'll", "zorf", "'ll", ""]],
        spelling=[["f.s.", "·Fee·Pea·See", ""]],
    )
    assert t.rows("zorf") is None
    rows = t.rows("zorf", fx)
    assert rows is not None
    assert [row["tag"] for row in rows] == ["NN", "VBP", "0"]
    assert t.row_for(rows, "NN").match == "NN"
    # An alias has its headword's rows, a clitic its stem's with the clitic attached, and a spelling one row.
    assert t.rows("zorph", fx) == rows
    attached = t.rows("zorf'll", fx)
    assert attached is not None
    assert attached[0]["qs"] == rows[0]["qs"] + qs("·Low")
    spelled = t.rows("f.s.", fx)
    assert spelled is not None and [row["qs"] for row in spelled] == [
        qs("·Fee·Pea·See")
    ]
    noun = t.row_spelling(rows[0], Options())
    assert t.pronunciations("zorf", noun, Options()) == ()
    assert [(p.pos, p.ipa) for p in t.pronunciations("zorf", noun, Options(), fx)] == [
        ("NN1", "zɔːRf")
    ]
    with pytest.raises(ValueError, match="another Transliterator"):
        Transliterator().rows("zorf", fx)


# --- exceptions.tsv ---------------------------------------------------------------


def test_an_exception_is_read_in_every_tier_and_the_converter_applies_none(
    t: Transliterator, tmp_path: Path
) -> None:
    shared = tier(
        tmp_path / "shared",
        exception=[["wide-respelling", "again", "", "one word said two ways"]],
    )
    story = tier(
        tmp_path / "story",
        exception=[["initialism", "f.s.", "4000-f.s. bullet", "written as fps"]],
        spelling=[["f.s.", "·Fee·Pea·See", ""]],
    )
    loaded = load_fixups([shared, story])
    wide, narrow = loaded.of_kind(Kind.EXCEPTION)
    assert (wide.tier, wide.word, wide.phrase, wide.fields["reason"]) == (
        0,
        "again",
        "",
        "one word said two ways",
    )
    assert wide.describe() == "exception to “wide-respelling” for “again”"
    assert narrow.tier == 1 and narrow.phrase == "4000-f.s. bullet"
    assert narrow.describe() == (
        "exception to “initialism” for “f.s.” in “4000-f.s. bullet”"
    )
    # The converter writes the same text with and without the rows, and uses neither.
    fixups = t.compile(loaded)
    text = "The 4000-f.s. bullet struck again."
    result = t.transliteration(text, fixups=fixups)
    without = t.compile(
        load_fixups([tier(tmp_path / "plain", spelling=[["f.s.", "·Fee·Pea·See", ""]])])
    )
    assert result.text == t.transliteration(text, fixups=without).text
    assert not {r.kind for r in result.used_fixups()} & {Kind.EXCEPTION}
    assert {r.kind for r in fixups.unused(result.used_fixups())} == {Kind.EXCEPTION}


def test_an_exception_in_a_later_tier_replaces_one_with_its_check_word_and_phrase(
    tmp_path: Path,
) -> None:
    first = tier(
        tmp_path / "first",
        exception=[
            ["foreign", "non", "", "first"],
            ["folded", "non", "", "another check"],
            ["foreign", "non", "Non, non", "another phrase"],
        ],
    )
    second = tier(tmp_path / "second", exception=[["foreign", "non", "", "second"]])
    loaded = load_fixups([first, second])
    assert [r.fields["reason"] for r in loaded.of_kind(Kind.EXCEPTION)] == [
        "another check",
        "another phrase",
        "second",
    ]
    assert [r.fields["reason"] for r in loaded.overridden] == ["first"]
    repeated = tier(
        tmp_path / "repeated",
        exception=[["foreign", "non", "", "one"], ["foreign", "non", "", "two"]],
    )
    assert "is already in this tier at" in error_of(repeated)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (["initialism", "f.s.", "", ""], "reason must not be empty"),
        (["initialism", "f.s.", "", "  "], "reason must not be empty"),
        (["", "f.s.", "", "why"], "check must be the id of a check"),
        (["Initialism", "f.s.", "", "why"], "check must be the id of a check"),
        (["initialism", "F.S.", "", "why"], "must be lowercase"),
        (["initialism", "", "", "why"], "word must not be empty"),
        (["initialism", "f.s.", "the bullet", "why"], "does not contain the word"),
    ],
)
def test_a_bad_exception_is_an_error_naming_its_file_and_line(
    tmp_path: Path, row: list[str], message: str
) -> None:
    directory = tier(tmp_path / "t", exception=[row])
    error = error_of(directory)
    assert error.startswith(f"{directory / 'exceptions.tsv'}:2: ")
    assert message in error


def test_the_caller_that_runs_the_checks_names_them(tmp_path: Path) -> None:
    checks = {"initialism": True, "wide-respelling": False}
    directory = tier(
        tmp_path / "t",
        exception=[
            ["initialism", "f.s.", "4000-f.s.", "about a place, with a phrase"],
            ["wide-respelling", "again", "", "about a rule, with none"],
        ],
    )
    assert len(load_fixups([directory], checks).rules) == 2
    unknown = tier(tmp_path / "u", exception=[["initialisms", "f.s.", "", "why"]])
    # Without the checks any id is read, because this module has no checks of its own.
    assert len(load_fixups([unknown]).rules) == 1
    with pytest.raises(FixupError) as raised:
        load_fixups([unknown], checks)
    assert str(raised.value) == (
        f"{unknown / 'exceptions.tsv'}:2: unknown check 'initialisms'; the checks "
        f"are ['initialism', 'wide-respelling']"
    )
    phrased = tier(
        tmp_path / "p",
        exception=[["wide-respelling", "again", "came again", "why"]],
    )
    with pytest.raises(FixupError, match="its exceptions have an empty phrase"):
        load_fixups([phrased], checks)


def test_strict_does_not_list_an_exception_as_unused(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    source.write_text("He came again.\n", encoding="utf-8")
    book = tier(
        tmp_path / "book",
        exception=[["wide-respelling", "again", "", "one word said two ways"]],
        respelling=[["again", "", "əˈɡen", "", ""]],
    )
    assert (
        run_main(t, monkeypatch, ["--strict", "--fixups", str(book), str(source)]) == 0
    )
    assert capsys.readouterr().err == ""
