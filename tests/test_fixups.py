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


# --- respellings --------------------------------------------------------------

WIND = qs("·Way·It·No·Day")


def test_a_respelling_applies_inside_its_phrase_and_nowhere_else(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, respelling=[["wind", "the wind had", "wɪnd", ""]])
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
            ["wind", "the wind had", "wɪnd", ""],
            ["wind", "wind-rotor", "wɪnd", ""],
            ["tinged", "purple-tinged", "tɪndʒd", "from tinge"],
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
    fx = compiled(t, tmp_path, respelling=[["wind", "THE WIND HAD", "wɪnd", ""]])
    assert piece(t, "The wind had shifted.", "wind", fx).spelling == WIND


def test_a_respelling_with_no_phrase_applies_everywhere(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, respelling=[["against", "", "əˈɡenst", ""]])
    got = piece(t, "They fought against the king.", "against", fx)
    assert (got.status, got.alternatives) == (
        Status.MATCHED,
        (qs("·Utter·Gay·Et·No·See·Tea"),),
    )


def test_a_respelling_follows_the_options(t: Transliterator, tmp_path: Path) -> None:
    fx = compiled(
        t,
        tmp_path,
        respelling=[["axes", "ice axes", "ˈæksƏz", ""], ["always", "", "ˈɔːlweɪz", ""]],
    )
    text = "ice axes are always sharp"
    assert piece(t, text, "axes", fx).spelling == qs("·At·Excite·Zoo")
    assert piece(t, text, "axes", fx, x_letters=False).spelling == qs("·At·Key·See·Zoo")
    assert piece(t, text, "always", fx).spelling == qs("·Awe·Low·Way·Utter·Zoo")
    assert piece(t, text, "always", fx, junior=True).spelling == qs(
        "·Awe·Low·Way·Eight·Zoo"
    )


def test_a_respelling_counts_as_used_when_the_tag_agrees(
    t: Transliterator, tmp_path: Path
) -> None:
    text = "People used to keep them."
    assert piece(t, text, "used", None).spelling == qs("·Ye·Ooze·See·Tea")
    fx = compiled(
        t,
        tmp_path,
        respelling=[["used", "people used to keep", "juːzd", "employed"]],
    )
    got = piece(t, text, "used", fx)
    assert got.spelling == qs("·Ye·Ooze·Zoo·Day")
    fx = compiled(
        t, tmp_path / "again", respelling=[["lead", "you lead the way", "liːd", ""]]
    )
    lead = piece(t, "You lead the way.", "lead", fx)
    assert lead.spelling == piece(t, "You lead the way.", "lead", None).spelling
    assert kinds(lead) == {Kind.RESPELLING}


def test_a_respelling_applies_where_occurrences_of_its_phrase_overlap(
    t: Transliterator, tmp_path: Path
) -> None:
    fx = compiled(t, tmp_path, respelling=[["wind", "wind and wind", "waɪnd", ""]])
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
            ["wind", "the wind had", "wɪnd", ""],
            ["wind", "wind had shifted", "waɪnd", ""],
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
        tmp_path / "collection", respelling=[["wind", "the wind had", "waɪnd", ""]]
    )
    book = tier(tmp_path / "book", respelling=[["wind", "", "wɪnd", ""]])
    fx = t.compile(load_fixups([collection, book]))
    got = piece(t, "The wind had shifted.", "wind", fx)
    assert got.spelling == WIND
    assert [rule.tier for rule in got.fixups] == [1]


def test_a_missing_directory_is_an_empty_tier(tmp_path: Path) -> None:
    book = tier(tmp_path / "book", name=[["sid", ""]])
    fixups = load_fixups([tmp_path / "no-such-directory", book])
    assert [rule.tier for rule in fixups.rules] == [1]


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
            [["wind", "the gale had", "wɪnd", ""]],
            ":2: the phrase 'the gale had' does not contain",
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
            ["wind", "", "wiːnd", ""],
            "no row for 'wind' has the IPA 'wiːnd'",
        ),
        ("respelling", ["that", "", "ðæt", ""], "are spelled 2 ways"),
        ("title", ["captain", ""], "'captain' is already in TITLES"),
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
            ["wind", "the wind had", "wɪnd", ""],
            ["wind", "where wind and dust", "wɪnd", ""],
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
        respelling=[["wind", "the wind had", "wɪnd", ""]],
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
        respelling=[["wind", "", "wɪnd", ""]],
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
            ["wind", "the wind had", "wɪnd", ""],
            ["against", "", "əˈɡenst", ""],
        ],
        spelling=[["f.s.", "·Fee·Pea·See", ""]],
        alias=[["odor", "odour", ""], ["vise", "vice", ""]],
        name=[["sid", ""]],
        title=[["major", ""]],
        initial=[["H", "beam", "·He", ""]],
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
