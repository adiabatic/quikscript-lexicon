import html
import io
import sys
from collections.abc import Mapping
from pathlib import Path
from xml.etree import ElementTree

import pytest

pytest.importorskip("spacy")

from qslex import latin2qs  # noqa: E402
from qslex.converter import FALLBACK  # noqa: E402
from qslex.csur import NAME_OF  # noqa: E402
from qslex.latin2qs import (  # noqa: E402
    LETTER_WORDS,
    MODEL,
    PARENTHESES,
    PREFIXES,
    SUFFIXES,
    TAG_FALLBACKS,
    MarkupRules,
    Options,
    PhraseWord,
    Piece,
    Pronunciation,
    Run,
    Status,
    Transliterator,
    Verbatim,
    excerpt,
    fold_accents,
    is_markup,
    main,
    neighbor,
    pipeline,
    render,
    strict_report,
    unresolved,
)
from qslex.letters import parse, render_qs  # noqa: E402
from qslex.passages import SPECIMENS, load_passages  # noqa: E402


@pytest.fixture(scope="module")
def t() -> Transliterator:
    return Transliterator()


def qs(names: str) -> str:
    return render_qs(parse(names))


def decoded(text: str) -> str:
    return "".join("·" + NAME_OF[ord(c)] if ord(c) in NAME_OF else c for c in text)


def convert(t: Transliterator, text: str, **kwargs: bool) -> str:
    return t.transliterate(text, Options(**kwargs)).strip()


def words(t: Transliterator, text: str, **kwargs: bool) -> list[str]:
    return convert(t, text, **kwargs).split(" ")


def pieces(t: Transliterator, text: str, **kwargs: bool) -> list[Piece]:
    return t.transliteration(text, Options(**kwargs)).pieces()


def by_text(t: Transliterator, text: str, **kwargs: bool) -> dict[str, Piece]:
    return {piece.text: piece for piece in pieces(t, text, **kwargs)}


# --- heteronyms ---------------------------------------------------------------


def test_read_disambiguates_on_tense(t: Transliterator) -> None:
    present = words(t, "I read books for a living.")[1]
    past = words(t, "Last night I read a chapter to them.")[3]
    assert present == qs("·Roe·Eat·Day")
    assert past == qs("·Roe·Et·Day")


def test_lead_disambiguates_on_part_of_speech(t: Transliterator) -> None:
    verb = words(t, "You lead the way.")[1]
    assert verb == qs("·Low·Eat·Day")


def test_live_disambiguates_on_part_of_speech(t: Transliterator) -> None:
    verb = words(t, "They live here.")[1]
    adjective = words(t, "It was a live broadcast.")[3]
    assert verb == qs("·Low·It·Vie")
    assert adjective == qs("·Low·I·Vie")


def test_that_splits_demonstrative_from_conjunction(t: Transliterator) -> None:
    out = words(t, "I know that that man is here.")
    assert out[2] == qs("·They·Tea")
    assert out[3] == qs("·They·At·Tea")


SO_THAT = (
    "except that",
    "given that",
    "now that",
    "save that",
    "so that",
    "that is",
)


def test_a_phrase_that_only_chooses_between_rows_with_one_ipa_is_not_merged(
    t: Transliterator,
) -> None:
    assert t.phrases - t.merged_phrases == set(SO_THAT)
    out = by_text(t, "He did it so that the ends met.")
    assert (out["so"].spelling, out["that"].spelling) == (
        qs("·See"),
        qs("·They·Tea"),
    )
    assert "so that" not in out
    # The lexicon spells the phrase with the demonstrative's spelling, which is right at the Junior grade, where both rows of that are spelled so.
    assert t.rows_of["so that"][-1]["qs"] == qs("·See·Owe") + " " + qs("·They·At·Tea")
    junior = by_text(t, "He did it so that the ends met.", junior=True)
    assert (junior["so"].spelling, junior["that"].spelling) == (
        qs("·See·Owe"),
        qs("·They·At·Tea"),
    )


def test_the_tag_decides_that_before_is(t: Transliterator) -> None:
    relative = by_text(t, "It is an item that is in the public domain.")
    assert relative["that"].spelling == qs("·They·Tea")
    demonstrative = by_text(t, "That is why he left.")
    assert demonstrative["That"].spelling == qs("·They·At·Tea")


def test_a_phrase_still_decides_a_heteronym_whose_rows_differ_in_ipa(
    t: Transliterator,
) -> None:
    # Alone, the noun lead is ambiguous. The phrase's IPA says which lead a lead singer is.
    assert pieces(t, "It was the lead.")[3].status is Status.AMBIGUOUS
    (phrase,) = [p for p in pieces(t, "She is the lead singer.") if " " in p.key]
    assert "lead singer" in t.merged_phrases
    assert (phrase.status, phrase.spelling.split(" ")[0]) == (
        Status.MATCHED,
        qs("·Low·Eat·Day"),
    )


def test_relative_that_is_the_conjunction(t: Transliterator) -> None:
    out = words(t, "all the words that have been said")
    assert out[3] == qs("·They·Tea")


def test_use_splits_noun_from_verb(t: Transliterator) -> None:
    noun = words(t, "What is the use of it?")[3]
    verb = words(t, "You use it daily.")[1]
    assert noun == qs("·Ye·Ooze·See")
    assert verb == qs("·Ye·Ooze·Zoo")


def test_an_ambiguity_no_tag_resolves_is_written_as_both_spellings_joined(
    t: Transliterator,
) -> None:
    out = words(t, "They fought against the king.")[2]
    assert out == qs("·Utter·Gay·Et·No·See·Tea") + "⬌" + qs(
        "·Utter·Gay·Eight·No·See·Tea"
    )


# --- possessives and clitics --------------------------------------------------


def test_possessive_s_devoices_after_a_voiceless_final(t: Transliterator) -> None:
    assert words(t, "Jack's hat")[0] == "·" + qs("·Jay·At·Key·See")


def test_possessive_after_a_sibilant_is_bare_zoo(t: Transliterator) -> None:
    assert words(t, "Mr Jones's hat")[1] == qs("·Jay·Owe·No·Zoo·Zoo")


def test_possessive_s_is_voiced_elsewhere(t: Transliterator) -> None:
    assert words(t, "the dog's dinner")[1] == qs("·Day·Ox·Gay·Zoo")


def test_a_closing_quote_after_an_s_is_copied(t: Transliterator) -> None:
    closing = by_text(t, "He said ‘the boys’ and left.")["’"]
    assert (closing.tag, closing.status, closing.spelling) == (
        "POS",
        Status.COPIED,
        "’",
    )
    assert t.transliterate("He said ‘the boys’ and left.").count("’") == 1
    possessive = by_text(t, "the boys’ toys")["’"]
    assert (possessive.status, possessive.spelling) == (Status.MATCHED, "")
    # The ’ after boys closes the ‘, so it is copied, and the possessive keeps its apostrophe. The last ’ closes nothing and is copied too.
    inside = [p for p in pieces(t, "‘the boys’ toys are here’") if p.text == "’"]
    assert [(p.status, p.spelling) for p in inside] == [(Status.COPIED, "’")] * 2
    in_markup = t.transliterate("<p>“He said ‘the boys’ and left.”</p>", markup=True)
    assert in_markup.count("’") == 1


def test_an_opening_single_quote_is_never_read_as_an_apostrophe(
    t: Transliterator,
) -> None:
    for text in (
        "“The ‘S’ stands for Sam.”",
        "He typed ‘s’ twice.",
        "He wrote ‘d’ for died.",
        "She said ‘em all.",
        "“‘Twas brillig,” he said.",
        "he said—‘no’—and left",
        "‘word’ he said",
    ):
        got = pieces(t, text)
        opening = [p for p in got if "‘" in p.source]
        assert [(p.text, p.status) for p in opening] == [("‘", Status.COPIED)], text
        assert t.transliterate(text).count("‘") == 1, text
    letter = by_text(t, "He typed ‘s’ twice.")["s"]
    assert (letter.dot, letter.spelling) == ("·", t.letter_spellings["s"])
    assert by_text(t, "She said ‘em all.")["em"].status is Status.UNMATCHED
    assert by_text(t, "“‘Twas brillig,” he said.")["Twas"].key == "twas"


def test_a_bare_possessive_apostrophe_is_dropped(t: Transliterator) -> None:
    assert words(t, "the dogs' dinner")[1] == qs("·Day·Ox·Gay·Zoo")


def test_a_constructed_possessive_is_conditioned_too(t: Transliterator) -> None:
    assert words(t, "Aachen's cathedral")[0] == "·" + qs("·Ah·Key·Utter·No·Zoo")


def test_spoken_contractions_keep_the_apostrophe(t: Transliterator) -> None:
    out = words(
        t, "They'll say he'd gone; we're sure you've won, I'm told.", contractions=False
    )
    assert out[0] == qs("·They·Eight") + "’" + qs("·Low")
    assert out[2] == qs("·He·Eat") + "’" + qs("·Day")
    assert out[4] == qs("·Way·Eat") + "’" + qs("·Utter·Roe")
    assert out[6] == qs("·Ye·Ooze") + "’" + qs("·Vie")
    assert out[8] == qs("·I") + "’" + qs("·May")


def test_an_aphetic_word_keeps_its_leading_apostrophe(t: Transliterator) -> None:
    assert words(t, "'Twas the night.")[0] == "’" + qs("·Tea·Way·Utter·Zoo")
    junior = words(t, "'Twas the night.", junior=True)[0]
    assert junior == "’" + qs("·Tea·Way·Ox·Zoo")


def test_nt_attaches_solid(t: Transliterator) -> None:
    assert words(t, "It wasn't here.", contractions=False)[1] == qs(
        "·Way·Utter·Zoo·No·Tea"
    )
    junior = words(t, "It wasn't here.", junior=True)[1]
    assert junior == qs("·Way·Ox·Zoo·Utter·No·Tea")
    assert words(t, "You can't win.", contractions=False)[1] == qs("·Key·Ah·No·Tea")


def test_verbal_s_attaches_solid(t: Transliterator) -> None:
    assert words(t, "It's here.", contractions=False)[0] == qs("·It·Tea·See")


def test_an_accept_only_contraction_is_not_transliterated(t: Transliterator) -> None:
    assert t.transliterate("It is done.", Options(junior=False)).strip() == (
        "\ue670 \ue65b \ue653\ue67a\ue666."
    )


def test_all_is_a_word_not_a_contraction_half(t: Transliterator) -> None:
    out = words(t, "I do all the work.", contractions=False)
    assert out[1] == qs("·Day·Ooze")
    assert out[2] == qs("·Awe·Low")


# --- the contraction layer ----------------------------------------------------


def test_the_grade_sets_the_facility_defaults_and_explicit_options_override_them() -> (
    None
):
    assert (Options().x_letters, Options().contractions) == (True, True)
    junior = Options(junior=True)
    assert (junior.x_letters, junior.contractions) == (False, False)
    explicit = Options(junior=True, x_letters=True, contractions=True)
    assert (explicit.x_letters, explicit.contractions) == (True, True)
    assert Options(contractions=False).x_letters is True


def test_listed_words_contract(t: Transliterator) -> None:
    out = words(t, "I think people can come.", contractions=True)
    assert out[1] == qs("·Thaw")
    assert out[2] == qs("·Pea·Pea·Low")
    assert out[3] == qs("·Key")


def test_a_contracted_stem_takes_its_clitics(t: Transliterator) -> None:
    out = words(t, "She's sure they'll say we'll go.", contractions=True)
    assert out[0] == qs("·She·Zoo")
    assert out[2] == qs("·They·Eight") + "’" + qs("·Low")
    assert out[4] == qs("·Way") + "’" + qs("·Low")


def test_nt_attaches_to_a_listed_stem_whose_nt_form_is_not_listed(
    t: Transliterator,
) -> None:
    assert words(t, "You shouldn't go.", contractions=True)[1] == qs("·She·Day·No·Tea")


def test_that_contracts_only_when_not_demonstrative(t: Transliterator) -> None:
    out = words(t, "I know that that man left.", contractions=True)
    assert out[2] == qs("·They·Tea")
    assert out[3] == qs("·They·At·Tea")


def test_a_word_of_a_merged_phrase_takes_its_contraction(t: Transliterator) -> None:
    # The lexicon spells the phrases “a little” and “a little more” from their IPA, with little in full and in two different ways.
    full = [t.rows_of[phrase][-1]["qs"].split(" ")[1] for phrase in PHRASES]
    assert full == [qs("·Low·It·Tea·Low"), qs("·Low·It·Tea·Utter·Low")]
    text = "He ate a little bread and a little more cheese."
    senior = pieces(t, text)
    assert [p.key for p in senior if " " in p.key] == list(PHRASES)
    assert [p.spelling.split(" ")[:2] for p in senior if " " in p.key] == [
        [qs("·Utter"), qs("·Low·It·Low")]
    ] * 2
    plain = pieces(t, text, contractions=False)
    assert [p.spelling.split(" ")[1] for p in plain if " " in p.key] == full
    assert words(t, "He is little.")[2] == qs("·Low·It·Low") + "."


def test_a_phrase_that_is_a_name_does_not_contract(t: Transliterator) -> None:
    (place,) = [
        p
        for p in pieces(t, "He lived at Radcliffe on Trent for a year.")
        if p.key == "radcliffe on trent"
    ]
    assert place.spelling.split(" ")[1] == qs("·Ox·No")
    assert words(t, "He sat on it.")[2] == qs("·Ox")


PHRASES = ("a little", "a little more")


def test_a_name_never_contracts(t: Transliterator) -> None:
    assert words(t, "Will Smith arrived.", contractions=True)[0] == "·" + qs(
        "·Way·It·Low"
    )


# --- the grades and their facilities ------------------------------------------


def test_junior_diverges_at_word_level_only(t: Transliterator) -> None:
    senior = words(t, "I know that it always was.", contractions=False)
    junior = words(t, "I know that it always was.", junior=True)
    assert senior[2] == qs("·They·Tea")
    assert junior[2] == qs("·They·At·Tea")
    assert senior[4] == qs("·Awe·Low·Way·Utter·Zoo")
    assert junior[4] == qs("·Awe·Low·Way·Eight·Zoo")
    assert senior[5].rstrip(".") == qs("·Way·Utter·Zoo")
    assert junior[5].rstrip(".") == qs("·Way·Ox·Zoo")


def test_senior_writes_x_letters_unless_x_letters_is_false(t: Transliterator) -> None:
    senior = words(t, "We expect taxes.")
    plain = words(t, "We expect taxes.", x_letters=False)
    assert senior[1] == qs("·Et·Excite·Pea·Et·Key·Tea")
    assert senior[2].rstrip(".") == qs("·Tea·At·Excite·Zoo")
    assert plain[1] == qs("·It·Key·See·Pea·Et·Key·Tea")
    assert plain[2].rstrip(".") == qs("·Tea·At·Key·See·Zoo")


def test_junior_writes_x_letters_only_when_x_letters_is_true(
    t: Transliterator,
) -> None:
    junior = words(t, "We expect taxes.", junior=True)
    with_x_letters = words(t, "We expect taxes.", junior=True, x_letters=True)
    assert junior[1] == qs("·It·Key·See·Pea·Et·Key·Tea")
    assert with_x_letters[1] == qs("·Et·Excite·Pea·Et·Key·Tea")


def test_the_junior_and_x_letter_columns_compose(t: Transliterator) -> None:
    out = words(t, "I know that it always was.", junior=True, x_letters=True)
    assert out[2] == qs("·They·At·Tea")
    assert out[4] == qs("·Awe·Low·Way·Eight·Zoo")
    assert words(t, "We expect taxes.", junior=True, x_letters=True)[1] == qs(
        "·Et·Excite·Pea·Et·Key·Tea"
    )


# --- the namer dot ------------------------------------------------------------


def test_three_name_dots_suffice(t: Transliterator) -> None:
    out = words(t, "At Rome, Jack met Mr Harold Jones")
    assert out[0] == qs("·At·Tea")
    assert out[1].startswith("·" + qs("·Roe"))
    assert out[2] == "·" + qs("·Jay·At·Key")
    assert out[4] == "·" + qs("·May·Roe")
    assert out[5] == qs("·He·At·Roe·Utter·Low·Day")
    assert out[6] == qs("·Jay·Owe·No·Zoo")


def test_the_pronoun_i_takes_no_dot(t: Transliterator) -> None:
    assert words(t, "I agree.")[0] == qs("·I")


def test_a_standalone_letter_takes_a_dot(t: Transliterator) -> None:
    out = words(t, "I need a b and a c now.")
    assert out[2] == qs("·Utter")
    assert out[3] == "·" + qs("·Bay·Eat")


def test_a_letter_that_continues_a_name_takes_no_second_dot(t: Transliterator) -> None:
    letter = qs("·Et·Key·See")
    out = words(t, "Mr. X came in, and Malcolm X left.")
    assert out[0].startswith("·")
    assert out[1] == letter
    assert out[5].startswith("·")
    assert out[6] == letter
    assert words(t, "The letter X is rare.")[2] == "·" + letter


def test_a_name_opening_with_all_takes_its_dot(t: Transliterator) -> None:
    assert words(t, "We met on All Souls Day.")[3] == "·" + qs("·Awe·Low")


def test_an_initialism_takes_one_dot(t: Transliterator) -> None:
    assert words(t, "the BBC reported it")[1] == "·" + qs("·Bay·Eat·Bay·Eat·See·Eat")


def test_an_initialism_no_entity_tags_takes_its_dot(t: Transliterator) -> None:
    assert words(t, "I watched TV last night.")[2] == "·" + qs("·Tea·Eat·Vie·Eat")


def test_an_all_caps_word_that_is_not_an_initialism_takes_no_dot(
    t: Transliterator,
) -> None:
    assert words(t, "PLEASE STOP")[0] == qs("·Pea·Low·Eat·Zoo")


def test_an_initialism_written_with_periods_takes_one_dot(t: Transliterator) -> None:
    # spaCy makes a token of each letter and of each period. The first letter has the dot, and the periods are copied.
    out = t.transliterate("He joined the U.N. and saw the U.S.A. in 300 B.C.")
    assert "·" + qs("·Ye·Ooze") + "." + qs("·Et·No") + ". " in out
    # A letter of an initialism is the letter whatever its tag: the A is not the article ·Utter.
    assert "·" + qs("·Ye·Ooze") + "." + qs("·Et·See") + "." + qs("·Eight") + ". " in out
    assert "·" + qs("·Bay·Eat") + "." + qs("·See·Eat") + "." in out
    # The I is not the pronoun, which takes no dot.
    assert t.transliterate("an I.Q. test").split()[1] == (
        "·" + qs("·I") + "." + qs("·Key·Ye·Ooze") + "."
    )
    # The initials of a name are written with a space after each period, and each is a letter of its own.
    got = [(p.text, p.dot) for p in t.transliteration("by H. P. Robinson").pieces()]
    assert [dot for text, dot in got if text in ("H", "P")] == ["·", "·"]


def test_an_abbreviation_that_ends_a_clause_keeps_the_period(t: Transliterator) -> None:
    saint = qs("·See·Utter·No·Tea")
    text = '<p>He lived on Baker <abbr class="x eoc">St.</abbr> Then he moved.</p>'
    result = t.transliteration(text, markup=True)
    (piece,) = [p for p in result.pieces() if p.text == "St."]
    assert (piece.spelling, piece.alternatives) == (saint + ".", (saint + ".",))
    assert f'<abbr class="x eoc">{saint}.</abbr> ' in result.text
    assert "".join(s.source for s in result.segments) == text
    # Without the class the spelling replaces the period, as in plain text.
    plain = text.replace(' class="x eoc"', "")
    assert f"<abbr>{saint}</abbr> " in t.transliterate(plain, markup=True)
    # A caller's own rule decides which elements end a clause.
    never = MarkupRules(ends_clause=lambda name, attributes: False)
    assert f">{saint}</abbr> " in t.transliterate(text, markup=True, rules=never)
    # A token whose period is a token of its own loses nothing, and gets no second period.
    text = '<p>He left, <abbr class="eoc">etc.</abbr> And more.</p>'
    assert qs("·No·No·No") + ".</abbr>" in t.transliterate(text, markup=True)


# --- punctuation and ordinals -------------------------------------------------


def test_brackets_are_angled(t: Transliterator) -> None:
    out = convert(t, "yes (or no)")
    assert "\ue66e" in out and "\ue66f" in out
    assert "(" not in out and ")" not in out


def test_quotes_dashes_and_ellipses_pass_through_as_written(t: Transliterator) -> None:
    text = "“Yes,” he said—‘no’ -- \"maybe\" 'so'... or…"
    out = convert(t, text)
    marks = [c for c in out if not c.isspace() and ord(c) not in NAME_OF]
    assert "".join(marks) == "“,”—‘’--\"\"''...…"
    assert "‘" not in convert(t, '"yes," he said')


def test_etc_is_and_and_and(t: Transliterator) -> None:
    assert words(t, "cats, dogs, etc.")[2].rstrip(".") == qs("·No·No·No")


def test_ordinals_keep_the_numeral(t: Transliterator) -> None:
    out = words(t, "the 21st of May, the 2nd, the 3rd, the 4th, the 1960s")
    assert out[1] == "21" + qs("·See·Tea")
    assert out[5].rstrip(",") == "2" + qs("·No·Day")
    assert out[7].rstrip(",") == "3" + qs("·Roe·Day")
    assert out[9].rstrip(",") == "4" + qs("·Thaw")
    assert out[11] == "1960" + qs("·Zoo")


# --- words the lexicon lacks --------------------------------------------------


def test_an_unmatched_word_is_flagged(t: Transliterator) -> None:
    assert convert(t, "gorblimey xyzzy").endswith("xyzzy✢")


def test_a_constructed_plural_is_conditioned_and_flagged(t: Transliterator) -> None:
    assert (
        words(t, "three abatements here")[1]
        == qs("·Utter·Bay·Eight·Tea·May·No·Tea·See") + "⚠️"
    )


def test_a_constructed_affix_word_is_flagged(t: Transliterator) -> None:
    assert (
        words(t, "it was doglike")[2].rstrip(".") == qs("·Day·Ox·Gay·Low·I·Key") + "⚠️"
    )


def test_the_oer_prefix_builds_the_compounds(t: Transliterator) -> None:
    assert words(t, "the o'erhead beam")[1] == qs("·Owe·Utter·Roe·He·Et·Day") + "⚠️"


def test_affixes_match_what_the_lexicon_does_inside_words(
    t: Transliterator,
) -> None:
    embedded = {
        "anti": "antifreeze",
        "counter": "counterattack",
        "mis": "misspell",
        "non": "nonsense",
        "out": "outbound",
        "over": "overgrown",
        "sub": "subgroup",
        "un": "unhappy",
        "under": "underground",
    }
    for affix, word in embedded.items():
        spelling = t.rows_of[word][-1]["qs"]
        assert spelling.startswith(PREFIXES[affix]), (affix, word)
    embedded = {
        "bound": "outbound",
        "hood": "childhood",
        "ish": "selfish",
        "ism": "capitalism",
        "less": "hopeless",
        "like": "sportsmanlike",
        "ness": "goodness",
        "esque": "statuesque",
    }
    for affix, word in embedded.items():
        spelling = t.rows_of[word][-1]["qs"]
        assert spelling.endswith(SUFFIXES[affix]), (affix, word)


def test_ful_splits_on_the_part_of_speech(t: Transliterator) -> None:
    noun = t.rows_of["spoonful"][-1]["qs"]
    adjective = t.rows_of["careful"][-1]["qs"]
    assert noun.endswith(qs("·Fee·Foot·Low"))
    assert adjective.endswith(qs("·Fee·Utter·Low"))


def test_a_constructed_ful_splits_on_the_part_of_speech(t: Transliterator) -> None:
    assert "capful" not in t.rows_of and "rageful" not in t.rows_of
    noun = words(t, "He drank a capful of it.")[3]
    adjective = words(t, "It was a rageful moment.")[3]
    assert noun == qs("·Key·At·Pea·Fee·Foot·Low") + "⚠️"
    assert adjective == qs("·Roe·Eight·Jay·Fee·Utter·Low") + "⚠️"


# --- words that change before “to” --------------------------------------------


JUST, JUZD = qs("·Ye·Ooze·See·Tea"), qs("·Ye·Ooze·Zoo·Day")
HAS_TO, HAS = qs("·He·At·See"), qs("·He·At·Zoo")
SUPPOST, SUPPOZD = qs("·See·Utter·Pea·Owe·See·Tea"), qs("·See·Utter·Pea·Owe·Zoo·Day")
BOTH = "both"


def before_to(t: Transliterator, text: str, word: str) -> tuple[str, bool | None]:
    """The spelling of `word` in `text`, and what `before_to()` decides for it."""
    result = t.transliteration(text)
    (run,) = result.runs
    ((piece, token),) = [
        (p, tok) for p, tok in zip(run.pieces, run.doc, strict=True) if p.text == word
    ]
    decided = t.before_to(token)
    assert decided is not None and decided.reason
    assert (piece.status is Status.AMBIGUOUS) == (decided.form is None)
    return piece.spelling, decided.form


def test_have_to_devoices_before_an_infinitive(t: Transliterator) -> None:
    assert words(t, "I have to go now.", contractions=False)[1] == qs("·He·At·Fee")
    assert words(t, "I have two cats.", contractions=False)[1] == qs("·He·At·Vie")
    assert before_to(t, "He has to go.", "has") == (HAS_TO, True)
    assert before_to(t, "Anybody who has to work knows it.", "has") == (HAS_TO, True)
    # “to” before something that is no verb is the preposition.
    assert before_to(t, "She gave what she has to the poor.", "has") == (HAS, False)
    assert t.before_to(t.tokenize("He has two cats.")[1]) is None


@pytest.mark.parametrize(
    "text",
    [
        "He looked upon all that the universe has to hold of horror.",
        "You ought to hear what he has to say.",
        "That was a question every paratimer has to answer.",
    ],
)
def test_has_to_is_ambiguous_where_its_verbs_object_can_be_before_the_subject(
    t: Transliterator, text: str
) -> None:
    assert before_to(t, text, "has") == (HAS_TO + "⬌" + HAS, None)


def test_a_relative_pronoun_after_a_preposition_is_no_object(t: Transliterator) -> None:
    text = "They were courses in which nobody ever has to do any work."
    assert before_to(t, text, "has") == (HAS_TO, True)


@pytest.mark.parametrize(
    ("text", "form"),
    [
        # Accustomed to: “to” is a preposition, before a noun, a pronoun or a gerund.
        ("I am used to it.", True),
        ("He got used to walking.", True),
        ("They had been so used to hearing nothing but inanities.", True),
        ("He would become used to the proportional disparity.", True),
        ("It was a community used to their queer ways.", True),
        # What was once usual: before be, and with a pronoun or a proper noun as its subject.
        ("It used to be a big thing.", True),
        ("There is a little of what used to be called chauvinism.", True),
        ("He said that he used to walk there.", True),
        ("He was sure that he used to walk there.", None),
        ("Edward used to call almost every evening.", True),
        ("We boys used to overrun the place.", True),
        ("He saw the tunnels that used to undermine the hill.", True),
        # The passive of use: after a form of be, before a verb and its object.
        ("The word can be used to describe the entire business.", False),
        ("It was the power of the atom, being used to kindle a fire.", False),
        ("Everything that could be used to build a barricade was gone.", False),
        # Not settled: a noun before used can be the noun it describes, or the object of use.
        ("The room used to store grain was damp.", None),
        ("The women of the village, too, used to employ him.", None),
        ("We saw the shifts these people used to keep a civilization going.", None),
        ("He wondered what the Svants used to handle hot metal.", None),
        ("He remembered the strange old books he used to read.", None),
        ("Was it used to build the wall?", None),
        ("I am not particularly used to combat.", None),
    ],
)
def test_used_before_to_is_read_from_the_words_around_it(
    t: Transliterator, text: str, form: bool | None
) -> None:
    written = {True: JUST, False: JUZD, None: JUST + "⬌" + JUZD}[form]
    assert before_to(t, text, "used") == (written, form)


@pytest.mark.parametrize(
    ("text", "form"),
    [
        ("It was supposed to slide into the recess.", True),
        ("Which side are you supposed to be on?", True),
        ("He sent a message supposed to be from me.", True),
        ("It was what I had supposed to be a rock.", False),
        ("He found the rock they supposed to be a meteorite.", False),
        ("He found the man the police supposed to be guilty.", None),
    ],
)
def test_supposed_before_to_is_the_form_unless_it_is_the_verb_suppose(
    t: Transliterator, text: str, form: bool | None
) -> None:
    written = {True: SUPPOST, False: SUPPOZD, None: SUPPOST + "⬌" + SUPPOZD}[form]
    assert before_to(t, text, "supposed") == (written, form)


# --- HTML ---------------------------------------------------------------------


def test_html_markup_passes_through(t: Transliterator) -> None:
    out = t.transliterate("<!doctype html><p>the cat</p>")
    assert out.startswith("<!doctype html><p>")
    assert qs("·Key·At·Tea") in out
    assert out.endswith("</p>")


def test_a_tag_named_like_a_style_block_passes_through(t: Transliterator) -> None:
    body = qs("·They") + " " + qs("·Key·At·Tea")
    out = t.transliterate("<!doctype html><stylesheet></style><p>the cat</p>")
    assert out == "<!doctype html><stylesheet></style><p>" + body + "</p>"
    out = t.transliterate("<!doctype html><scripts><b>hi</b></script>")
    assert out == "<!doctype html><scripts><b>" + qs("·He·I") + "</b></script>"


def test_a_curly_apostrophe_is_read_as_a_straight_one_in_html(
    t: Transliterator,
) -> None:
    body = qs("·I") + " " + qs("·Day·Owe·No·Tea")
    out = t.transliterate("<!doctype html><p>I don’t</p>", Options(contractions=False))
    assert out == "<!doctype html><p>" + body + "</p>"
    (dont,) = [p for p in t.transliteration("<!doctype html><p>don’t</p>").pieces()]
    assert (dont.text, dont.key, dont.status) == ("don’t", "don't", Status.MATCHED)


# --- plain text is not HTML ---------------------------------------------------


def test_angle_brackets_are_not_escaped(t: Transliterator) -> None:
    out = convert(t, "1 < 2 and 3 > 2")
    assert out == "1 < 2 " + qs("·No") + " 3 > 2"


def test_an_ampersand_is_not_escaped(t: Transliterator) -> None:
    assert convert(t, "AT&T") == "AT&T✢"


def test_a_pseudo_tag_gains_no_closing_tag(t: Transliterator) -> None:
    assert convert(t, "a <xyzzy> b") == qs("·Utter") + " <xyzzy✢> ·" + qs("·Bay·Eat")


# --- pieces and their statuses ------------------------------------------------

AGAINST = (qs("·Utter·Gay·Et·No·See·Tea"), qs("·Utter·Gay·Eight·No·See·Tea"))
MIXED = "They fought against the xyzzy doglike AT&T army's (big) 2nd camp."


def test_each_kind_of_token_gets_its_status(t: Transliterator) -> None:
    got = by_text(t, "Jack saw xyzzy, a doglike dog against 21 walls.")
    assert got["saw"].status is Status.MATCHED
    assert got["against"].status is Status.AMBIGUOUS
    assert got["doglike"].status is Status.CONSTRUCTED
    assert got["xyzzy"].status is Status.UNMATCHED
    assert got[","].status is Status.COPIED
    assert got["21"].status is Status.COPIED


def test_spellings_from_the_fixed_tables_are_matched(t: Transliterator) -> None:
    got = by_text(t, "On the 21st, the dogs' b and Jack's hat.")
    assert got["21st"].spelling == "21" + qs("·See·Tea")
    assert got["'"].spelling == ""
    assert got["b"].spelling == qs("·Bay·Eat")
    assert got["'s"].spelling == qs("·See")
    for text in ("21st", "'", "b", "'s"):
        assert got[text].status is Status.MATCHED, text
    assert by_text(t, "people can come", contractions=True)["people"] == Piece(
        text="people",
        start=0,
        line=1,
        source="people",
        after=" ",
        key="people",
        tag="NNS",
        status=Status.MATCHED,
        spelling=qs("·Pea·Pea·Low"),
        alternatives=(qs("·Pea·Pea·Low"),),
    )


def test_a_contraction_written_apart_is_spelled_in_halves_and_keeps_its_space(
    t: Transliterator,
) -> None:
    _, do, nt, _ = pieces(t, "I do n’t know", contractions=False)
    assert (do.status, nt.status) == (Status.MATCHED, Status.MATCHED)
    assert (do.spelling, nt.spelling) == (qs("·Day·Owe"), qs("·No·Tea"))
    assert do.marked() + nt.marked() == qs("·Day·Owe") + " " + qs("·No·Tea") + " "


def test_the_namer_dot_is_kept_apart_from_the_spelling(t: Transliterator) -> None:
    got = by_text(t, "Jack needs a b now.")
    assert (got["Jack"].dot, got["Jack"].spelling) == ("·", qs("·Jay·At·Key"))
    assert (got["b"].dot, got["b"].spelling) == ("·", qs("·Bay·Eat"))
    assert got["needs"].dot == ""


def test_a_piece_records_its_token_and_its_lookup(t: Transliterator) -> None:
    text = "They’ll  read it, Mr Jones."
    got = pieces(t, text, contractions=False)
    assert "".join(piece.source + piece.after for piece in got) == text
    for piece in got:
        assert text[piece.start : piece.end] == piece.source == piece.text
    # The analysis copy has a straight apostrophe, so the phrase list matches they'll whole, while text keeps the input's ’.
    theyll = next(piece for piece in got if piece.text == "They’ll")
    assert (theyll.key, theyll.after) == ("they'll", " ")
    assert [p.text for p in got[:3]] == ["They’ll", " ", "read"]
    read = next(piece for piece in got if piece.text == "read")
    assert (read.key, read.tag, read.spelling) == ("read", "VB", qs("·Roe·Eat·Day"))


def test_a_separate_s_is_voiced_by_the_last_character_written_before_it(
    t: Transliterator,
) -> None:
    assert by_text(t, "Jack's hat")["'s"].spelling == qs("·See")
    # doglike ends in the voiceless ·Key, but its marked output ends in ⚠️.
    assert by_text(t, "the doglike's tail")["'s"].spelling == qs("·Zoo")


def test_unresolved_returns_the_marked_pieces_in_order(t: Transliterator) -> None:
    assert [(piece.text, piece.status) for piece in unresolved(pieces(t, MIXED))] == [
        ("against", Status.AMBIGUOUS),
        ("xyzzy", Status.UNMATCHED),
        ("doglike", Status.CONSTRUCTED),
        ("AT&T", Status.UNMATCHED),
    ]


# --- rendering pieces ---------------------------------------------------------


def test_rendering_with_marks_gives_the_converter_output(t: Transliterator) -> None:
    doc = t.tokenize(MIXED)
    got = t.pieces(doc, Options())
    assert render(got) == t.convert(doc, Options())
    unmarked = render(got, marks=False)
    for mark in ("⬌", "⚠️", "✢"):
        assert mark in render(got)
        assert mark not in unmarked


def test_an_ambiguous_piece_is_written_with_either_alternative(
    t: Transliterator,
) -> None:
    against = by_text(t, "They fought against the king.")["against"]
    assert against.alternatives == AGAINST
    assert against.marked() == AGAINST[0] + "⬌" + AGAINST[1] + " "
    assert against.unmarked() == AGAINST[0] + " "
    assert against.unmarked(1) == AGAINST[1] + " "


def test_an_unmarked_piece_drops_its_mark(t: Transliterator) -> None:
    got = by_text(t, "the xyzzy doglike army")
    assert (got["xyzzy"].marked(), got["xyzzy"].unmarked()) == ("xyzzy✢ ", "xyzzy ")
    doglike = qs("·Day·Ox·Gay·Low·I·Key")
    assert got["doglike"].marked() == doglike + "⚠️ "
    assert got["doglike"].unmarked() == doglike + " "


def test_a_word_constructed_from_an_ambiguous_root_has_complete_alternatives(
    t: Transliterator,
) -> None:
    piece = by_text(t, "the reagainst")["reagainst"]
    prefix = qs("·Roe·Eat")
    assert piece.status is Status.CONSTRUCTED
    assert piece.marked() == prefix + AGAINST[0] + "⬌" + AGAINST[1] + "⚠️"
    assert piece.alternatives == (prefix + AGAINST[0], prefix + AGAINST[1])


# --- runs ---------------------------------------------------------------------


def test_each_plain_text_line_is_a_run(t: Transliterator) -> None:
    text = "the cat\r\n\nxyzzy said"
    result = t.transliteration(text)
    assert result.text == t.transliterate(text)
    assert [(run.source, run.start, run.line) for run in result.runs] == [
        ("the cat", 0, 1),
        ("", 9, 2),
        ("xyzzy said", 10, 3),
    ]
    assert [s.source for s in result.segments if isinstance(s, Verbatim)] == [
        "\r\n",
        "\n",
    ]


def test_plain_text_keeps_its_line_endings_and_adds_none(t: Transliterator) -> None:
    out = t.transliterate("the cat\r\n\n  sat")
    assert out == qs("·They") + " " + qs("·Key·At·Tea") + "\r\n\n  " + qs("·See·At·Tea")


def test_a_markup_block_is_one_run_across_inline_tags(t: Transliterator) -> None:
    text = "<!doctype html>\n<p>one <b>xyzzy</b>\nagainst</p>"
    result = t.transliteration(text)
    assert result.text == t.transliterate(text)
    (run,) = result.runs
    assert (run.start, run.line) == (text.index("one"), 2)
    assert text[run.start : run.start + len(run.source)] == run.source
    assert run.analysis == "one xyzzy against"
    located = {piece.text: (piece.start, piece.line) for piece in run.pieces}
    assert located["xyzzy"] == (text.index("xyzzy"), 2)
    assert located["against"] == (text.index("against"), 3)
    one, xyzzy, _ = run.pieces
    assert (one.after, xyzzy.after) == (" <b>", "</b>\n")


# --- the source is copied, and only words are replaced ------------------------


def test_accents_are_folded_only_when_the_word_as_written_has_no_row(
    t: Transliterator,
) -> None:
    got = by_text(t, "the café was naïve, a ﬁnal mediæval façade")
    assert (got["café"].key, got["café"].spelling) == (
        "cafe",
        t.rows_of["cafe"][-1]["qs"],
    )
    assert got["naïve"].key == "naive"
    assert got["ﬁnal"].key == "final"
    assert got["mediæval"].key == "mediaeval"
    for word in ("café", "naïve", "ﬁnal", "mediæval"):
        assert got[word].status is Status.MATCHED, word
        assert got[word].source == word
    assert "façade" in t.rows_of
    assert got["façade"].key == "façade"


def test_folding_leaves_symbols_alone() -> None:
    assert fold_accents("Straße") == "Strasse"
    assert fold_accents("þór") == "thor"
    assert fold_accents("x²") == "x²"
    assert fold_accents("™") == "™"


def test_em_dashes_and_word_joiners_are_copied(t: Transliterator) -> None:
    text = "things\u2060—in this case\u2060\u200a\u2060… gone"
    got = by_text(t, text)
    assert (got["things"].after, got["—"].after) == ("\u2060", "")
    assert got["case"].after == "\u2060\u200a\u2060"
    assert (got["things"].status, got["in"].status) == (Status.MATCHED, Status.MATCHED)
    out = t.transliterate(text)
    assert "\u2060—" in out and "\u2060\u200a\u2060… " in out


def test_a_no_break_space_is_copied_and_read_as_a_space(t: Transliterator) -> None:
    def read(text: str) -> list[tuple[str, Status, str, str]]:
        return [(p.text, p.status, p.dot, p.spelling) for p in pieces(t, text)]

    nbsp = pieces(t, "I met Dr.\u00a0Smith yesterday.")
    dr = next(p for p in nbsp if p.text == "Dr.")
    assert (dr.after, dr.dot) == ("\u00a0", "·")
    assert read("I met Dr.\u00a0Smith yesterday.") == read("I met Dr. Smith yesterday.")
    assert "\u00a0" in t.transliterate("I met Dr.\u00a0Smith yesterday.")


def test_a_format_character_inside_a_word_is_dropped_with_the_word(
    t: Transliterator,
) -> None:
    (piece,) = pieces(t, "won\u00adderful")
    assert (piece.text, piece.source, piece.status) == (
        "wonderful",
        "won\u00adderful",
        Status.MATCHED,
    )
    assert "\u00ad" not in piece.marked()


def test_square_brackets_split_from_the_punctuation_beside_them(
    t: Transliterator,
) -> None:
    got = [p.text for p in pieces(t, 'x)[y] And"[2]" z')]
    assert got == ["x", ")", "[", "y", "]", "And", '"', "[", "2", "]", '"', "z"]


def test_a_quote_beside_a_dash_is_split_from_the_word(t: Transliterator) -> None:
    got = by_text(t, "he said—‘no’—and left")
    assert got["no"].status is Status.MATCHED
    assert got["‘"].status is Status.COPIED


# “a little” as the Senior output writes it: the phrase's ·Utter, and little as its §III contraction.
A_LITTLE = qs("·Utter") + " " + qs("·Low·It·Low")


def test_a_phrase_is_written_word_by_word_with_the_input_between_its_words(
    t: Transliterator,
) -> None:
    assert len(t.rows_of["a little"][-1]["qs"].split(" ")) == 2
    utter, little = A_LITTLE.split(" ")
    for between in ("&#160;", "\n    ", " <b>", " <!-- c --> ", "<br/>"):
        text = f"<p>He ate a{between}little bread.</p>"
        result = t.transliteration(text, markup=True)
        (phrase,) = [p for p in result.pieces() if p.key == "a little"]
        assert phrase.spelling == utter + between + little, between
        assert (phrase.markup, phrase.replaced) == ("", ""), between
        assert utter + between + little in result.text, between
        assert result.rewritten() == []
    plain = t.transliteration("He ate a\u00a0little bread.")
    assert utter + "\u00a0" + little in plain.text


def test_a_phrase_written_word_by_word_lists_its_words(t: Transliterator) -> None:
    utter, little = A_LITTLE.split(" ")
    result = t.transliteration("<p>He ate a&#160;<b>little</b> bread.</p>", markup=True)
    (phrase,) = [p for p in result.pieces() if p.key == "a little"]
    assert phrase.words == (
        PhraseWord("a", (utter,), "&#160;<b>"),
        PhraseWord("little", (little,), ""),
    )
    assert (phrase.markup, phrase.after) == ("", "</b> ")
    assert (
        "".join(w.alternatives[0] + w.after for w in phrase.words)
        == (phrase.alternatives[0])
    )
    # A phrase spelled as one word, and a piece of one word, list no words.
    assert t.transliteration("Uh huh, he said.").pieces()[0].words == ()
    assert t.transliteration("He ate.").pieces()[0].words == ()


def test_a_phrase_spelled_as_one_word_is_listed_as_rewritten(
    t: Transliterator,
) -> None:
    assert " " not in t.rows_of["uh huh"][-1]["qs"]
    result = t.transliteration("Uh huh, he said.")
    (phrase,) = result.rewritten()
    assert (phrase.source, phrase.replaced, phrase.markup) == ("Uh huh", " ", "")
    tagged = t.transliteration("<p>Uh&#160;<b>huh</b>, he said.</p>", markup=True)
    (phrase,) = tagged.rewritten()
    assert (phrase.replaced, phrase.markup) == ("&#160;", "<b>")
    assert tagged.moved_markup() == [phrase]


def test_a_reference_for_several_code_points_gives_all_of_them_to_the_analysis(
    t: Transliterator,
) -> None:
    result = t.transliteration("<p>a &fjlig;ord</p>", markup=True)
    (run,) = result.runs
    assert run.analysis == "a fjord"
    fjord = run.pieces[1]
    assert (fjord.text, fjord.source, fjord.status) == (
        "fjord",
        "&fjlig;ord",
        Status.MATCHED,
    )
    # spaCy splits these into a symbol and a combining mark, and the converter merges the two tokens.
    text = "<p>a &nvlt; b (&bne;) a&nrarrw;b</p>"
    split = t.transliteration(text, markup=True)
    assert "".join(s.source for s in split.segments) == text
    assert [p.source for p in split.pieces()].count("&nvlt;") == 1


def test_whitespace_tokens_are_skipped_when_a_rule_reads_the_next_or_last_word(
    t: Transliterator,
) -> None:
    def dots(text: str) -> list[tuple[str, str]]:
        return [(p.text, p.dot) for p in pieces(t, text) if p.text.strip()]

    single = dots("He saw Mr. Smith today.")
    assert ("Mr.", "·") in single and ("Smith", "") in single
    assert dots("He saw Mr.  Smith today.") == single
    assert dots("He saw Mr.\tSmith today.") == single
    has = qs("·He·At·See")
    assert by_text(t, "He has  to go.")["has"].spelling == has
    halves = by_text(t, "I do  n't know.", contractions=False)
    assert halves["do"].spelling == qs("·Day·Owe")


def test_a_block_longer_than_spacys_default_limit_is_converted(
    t: Transliterator,
) -> None:
    word = "x" * 1_000_001
    result = t.transliteration(f"<p>the {word}</p>", markup=True)
    assert [p.status for p in result.pieces()] == [Status.MATCHED, Status.UNMATCHED]


# --- markup -------------------------------------------------------------------

XHTML = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/" xml:lang="en-US">
\t<head>
\t\t<title>The Cat</title>
\t\t<style>p > i { font-style: normal; }</style>
\t</head>
\t<body epub:type="bodymatter z3998:fiction">
\t\t<section id="chapter-1" epub:type="chapter">
\t\t\t<h2 epub:type="title">The Cat</h2>
\t\t\t<!-- a comment that says "the cat" -->
\t\t\t<p>“The cat&#8217;s here,” said <abbr epub:type="z3998:name-title">Mr.</abbr>\u00a0Bennet\u2060—<i xml:lang="fr">mon chat</i> &amp; <em>read</em> (it).</p>
\t\t\t<p><![CDATA[x < y]]> <b>T</b>he end<br/>of <span xml:lang="la">it <span xml:lang="en">the cat</span></span>.</p>
\t\t</section>
\t</body>
</html>
"""


def structure(markup: str) -> list[tuple[str, dict[str, str]]]:
    root = ElementTree.fromstring(markup.encode("utf-8"))
    return [(element.tag, dict(element.attrib)) for element in root.iter()]


def test_xhtml_with_an_xml_declaration_is_markup(t: Transliterator) -> None:
    assert is_markup(XHTML)
    assert is_markup("\ufeff  <html><p>hi</p></html>")
    assert is_markup("<!DOCTYPE html><p>hi</p>")
    assert not is_markup("<p>hi</p>")
    assert not is_markup("the <html> element")
    result = t.transliteration(XHTML)
    assert result.markup
    kept = [p.text for p in result.pieces() if p.status is Status.KEPT]
    assert kept == ["mon", "chat", "it"]
    assert qs("·Key·At·Tea") in result.text


def test_xhtml_output_is_well_formed_with_the_same_elements_and_attributes(
    t: Transliterator,
) -> None:
    out = t.transliterate(XHTML)
    assert structure(out) == structure(XHTML)
    assert out.startswith('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n')
    for kept in (
        'epub:type="z3998:name-title"',
        'xml:lang="fr"',
        '<!-- a comment that says "the cat" -->',
        "<![CDATA[x < y]]>",
        "<style>p > i { font-style: normal; }</style>",
        "&amp;",
        "\u00a0",
        "\u2060—",
    ):
        assert kept in out, kept


def test_joining_the_segments_reconstructs_the_input(t: Transliterator) -> None:
    for text in (
        XHTML,
        "the cat\r\n\n  sat on (the) mat… “xyzzy”\n",
        "<p>a <b>broken</p> <i>tag & stray < sign\n<p>T<b>he</b>\u2060 end",
        "",
        "\ufeffno newline at the end",
    ):
        result = t.transliteration(text)
        assert "".join(segment.source for segment in result.segments) == text
        offset = 0
        for segment in result.segments:
            assert segment.start == offset
            if isinstance(segment, Run):
                assert segment.source == segment.before + "".join(
                    p.source + p.after for p in segment.pieces
                )
            offset += len(segment.source)
        for piece in result.pieces():
            assert text[piece.start : piece.end] == piece.source


def test_a_block_is_one_doc_across_inline_tags(t: Transliterator) -> None:
    said = t.transliteration(
        '<p>said <abbr epub:type="z3998:name-title">Mr.</abbr> Bennet</p>', markup=True
    )
    mr = next(p for p in said.pieces() if p.text == "Mr.")
    assert mr.dot == "·"
    has = by_text_markup(t, "<p>He has to <em>read</em> it.</p>")["has"]
    assert has.spelling == qs("·He·At·See")


def test_markup_is_not_counted_when_an_s_is_voiced(t: Transliterator) -> None:
    got = by_text_markup(t, "<p>the <i>Alert</i>’s crew</p>")
    assert got["’s"].spelling == qs("·See")


def by_text_markup(t: Transliterator, text: str) -> dict[str, Piece]:
    return {p.text: p for p in t.transliteration(text, markup=True).pieces()}


def test_character_references_are_decoded_for_reading_and_copied_for_writing(
    t: Transliterator,
) -> None:
    text = "<p>Jack&#8217;s hat &amp; AT&amp;T (1)&#160;dog&#x2019;s</p>"
    result = t.transliteration(text, markup=True)
    got = {p.source: p for p in result.pieces()}
    assert (got["&#8217;s"].text, got["&#8217;s"].key) == ("’s", "'s")
    assert got["&#8217;s"].spelling == qs("·See")
    assert (got["&amp;"].text, got["&amp;"].spelling) == ("&", "&amp;")
    assert (got["AT&amp;T"].status, got["AT&amp;T"].spelling) == (
        Status.UNMATCHED,
        "AT&amp;T",
    )
    assert got[")"].after == "&#160;"
    assert PARENTHESES["("] + "1" + PARENTHESES[")"] + "&#160;" in result.text


def test_comments_and_cdata_are_copied_and_do_not_end_a_block(
    t: Transliterator,
) -> None:
    result = t.transliteration(
        "<p>He has <!-- note --> to <![CDATA[ x ]]> go.</p>", markup=True
    )
    (run,) = result.runs
    assert "<!-- note -->" in result.text and "<![CDATA[ x ]]>" in result.text
    has = run.pieces[1]
    assert has.spelling == qs("·He·At·See")


def test_script_style_and_skipped_elements_are_not_converted(
    t: Transliterator,
) -> None:
    text = "<html><head><title>the cat</title><script>if (a < b) { the(); }</script></head><body><p>the cat</p></body></html>"
    out = t.transliterate(text)
    assert "<script>if (a < b) { the(); }</script>" in out
    assert "<title>" + qs("·They") in out
    skipped = t.transliterate(text, rules=MarkupRules(skip=frozenset({"head"})))
    assert "<title>the cat</title>" in skipped
    assert "<p>" + qs("·They") in skipped


def test_text_in_another_language_is_kept_in_latin(t: Transliterator) -> None:
    text = '<p>“<i xml:lang="x-chthonic">Cthulhu fhtagn</i>,” he said, <span lang="fr">mon <b>chat</b> <span xml:lang="en-GB">the cat</span></span>.</p>'
    result = t.transliteration(text, markup=True)
    got = {p.text: p for p in result.pieces()}
    for word in ("Cthulhu", "fhtagn", "mon", "chat"):
        assert got[word].status is Status.KEPT, word
        assert got[word].spelling == got[word].source == word
        assert got[word].dot == ""
    assert got["cat"].status is Status.MATCHED
    assert result.unresolved() == []
    assert '<i xml:lang="x-chthonic">Cthulhu fhtagn</i>,”' in result.text


def test_html_attributes_are_read_in_any_case_and_need_no_space_after_a_quote(
    t: Transliterator,
) -> None:
    def kept(text: str) -> list[str]:
        result = t.transliteration(text, markup=True)
        return [p.text for p in result.pieces() if p.status is Status.KEPT]

    assert kept('<p LANG="fr">bonjour monsieur</p> <p>the cat</p>') == [
        "bonjour",
        "monsieur",
    ]
    # XML matches attribute names by case, so LANG is not lang there.
    xml = '<?xml version="1.0"?><html><p LANG="fr">the cat</p></html>'
    assert kept(xml) == []
    assert kept('<p xml:lang="en_US">the cat</p>') == []
    text = '<p class="a"title="the cat">Hello <i class="x"lang="fr">chat</i></p>'
    result = t.transliteration(text, markup=True)
    assert result.segments[0] == Verbatim(0, '<p class="a"title="the cat">')
    assert [p.text for p in result.pieces()] == ["Hello", "chat"]
    assert result.pieces()[1].status is Status.KEPT


def test_the_keep_latin_predicate_is_the_callers(t: Transliterator) -> None:
    def keep_code(name: str, attributes: Mapping[str, str]) -> bool | None:
        return True if name == "code" else None

    result = t.transliteration(
        '<p>run <code>the cat</code> <i lang="fr">chat</i></p>',
        markup=True,
        rules=MarkupRules(keep_latin=keep_code),
    )
    got = {p.text: p for p in result.pieces()}
    assert got["the"].status is Status.KEPT
    assert got["chat"].status is not Status.KEPT


def test_a_tag_inside_a_word_is_moved_after_the_word(t: Transliterator) -> None:
    result = t.transliteration(
        "<p><b>T</b>he <i>ca</i>t and <b>X</b>yzzy</p>", markup=True
    )
    the, cat, _, xyzzy = result.pieces()
    assert the.source == "T</b>he" and the.markup == "</b>"
    assert the.marked() == qs("·They") + "</b> <i>"
    assert cat.markup == "</i>"
    assert result.text == (
        "<p><b>"
        + qs("·They")
        + "</b> <i>"
        + qs("·Key·At·Tea")
        + "</i> "
        + qs("·No")
        + " <b>X</b>yzzy✢</p>"
    )
    assert result.moved_markup() == [the, cat]
    assert (xyzzy.status, xyzzy.markup, xyzzy.spelling) == (
        Status.UNMATCHED,
        "",
        "X</b>yzzy",
    )
    structure("<r>" + result.text + "</r>")


def test_a_line_break_does_not_end_the_block(t: Transliterator) -> None:
    result = t.transliteration(
        "<p><span>He has to</span><br/><span>read it.</span></p>", markup=True
    )
    (run,) = result.runs
    assert run.analysis == "He has to read it."
    assert [p.text for p in run.pieces] == ["He", "has", "to", "read", "it", "."]
    assert run.pieces[1].spelling == qs("·He·At·See")
    assert "<br/>" in run.pieces[2].after


def test_whitespace_between_blocks_is_verbatim(t: Transliterator) -> None:
    text = "<div>\n\t<p>the cat</p>\n\t<p>\n\t</p>\n</div>"
    result = t.transliteration(text, markup=True)
    (run,) = result.runs
    assert (run.before, run.analysis) == ("", "the cat")
    assert [s.source for s in result.segments if isinstance(s, Verbatim)] == [
        "<div>\n\t<p>",
        "</p>\n\t<p>\n\t</p>\n</div>",
    ]


def test_an_unmarked_rendering_chooses_an_alternative_per_piece(
    t: Transliterator,
) -> None:
    result = t.transliteration("They fought against the xyzzy.")
    second = result.render(marks=False, choice=lambda p: len(p.alternatives) - 1)
    assert AGAINST[1] in second and "⬌" not in second and "✢" not in second
    assert AGAINST[0] in result.render(marks=False)
    with pytest.raises(ValueError):
        result.render(choice=lambda p: 0)


def test_a_title_attribute_can_be_wrapped_around_each_word(t: Transliterator) -> None:
    result = t.transliteration(XHTML)
    out = ""
    for segment in result.segments:
        if isinstance(segment, Verbatim):
            out += segment.source
            continue
        out += segment.before
        for p in segment.pieces:
            if p.status in (Status.MATCHED, Status.AMBIGUOUS, Status.CONSTRUCTED):
                title = html.escape(p.text, quote=True)
                out += f'<span title="{title}">{p.dot}{p.alternatives[0]}</span>'
                out += p.markup + p.after
            else:
                out += p.unmarked()
    assert len(structure(out)) > len(structure(XHTML))
    assert '<span title="cat">' in out


# --- the --strict flag --------------------------------------------------------


def run_main(
    t: Transliterator, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> int:
    # main() builds its own Transliterator, and loading spaCy again for each test is slow.
    monkeypatch.setattr(latin2qs, "Transliterator", lambda lexicon: t)
    return main(args)


def test_strict_lists_each_unresolved_word_and_fails(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    text = "The cat sat on the mat.\nThey fought against the xyzzy.\n"
    source.write_text(text, encoding="utf-8")
    assert run_main(t, monkeypatch, ["--strict", str(source)]) == 1
    out, err = capsys.readouterr()
    assert out == t.transliterate(text)
    assert err.splitlines() == [
        "line 2: ambiguous “against” in “They fought against the xyzzy.”",
        "line 2: unmatched “xyzzy” in “They fought against the xyzzy.”",
    ]


def test_strict_shortens_the_excerpt_of_a_long_line(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    source.write_text(
        "Far beyond the hills and rivers, the weary travelers met xyzzy at the "
        "old inn beside the long road.\n",
        encoding="utf-8",
    )
    assert run_main(t, monkeypatch, ["--strict", str(source)]) == 1
    assert capsys.readouterr().err.splitlines() == [
        "line 1: unmatched “xyzzy” in “…vers, the weary travelers met xyzzy "
        "at the old inn beside the lon…”",
    ]


def test_strict_reports_an_html_run_by_its_input_line(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.html"
    text = "<!doctype html>\n<p>one <b>xyzzy</b> &amp; two</p>\n"
    source.write_text(text, encoding="utf-8")
    assert run_main(t, monkeypatch, ["--strict", str(source)]) == 1
    out, err = capsys.readouterr()
    assert out == t.transliterate(text)
    assert err.splitlines() == [
        "line 2: unmatched “xyzzy” in “one xyzzy & two”",
    ]


def test_strict_report_and_excerpt_are_public(t: Transliterator) -> None:
    text = "<p>one <b>xyzzy</b> &amp; two</p>"
    result = t.transliteration(text, markup=True)
    (run,) = result.runs
    (piece,) = result.unresolved()
    assert strict_report(result, run, piece) == (
        "line 1: unmatched “xyzzy” in “one xyzzy & two”"
    )
    assert excerpt("<b>one</b> ", "xyzzy", " &amp; two", markup=True) == (
        "one xyzzy & two"
    )
    assert excerpt("<b>", "x", "", markup=False) == "<b>x"
    assert excerpt("a" * 31, "x", "b" * 31) == f"…{'a' * 30}x{'b' * 30}…"


def test_strict_passes_when_every_word_is_resolved(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    source.write_text("The cat sat on the mat.\n", encoding="utf-8")
    assert run_main(t, monkeypatch, ["--strict", str(source)]) == 0
    assert capsys.readouterr().err == ""


CRLF_TEXT = "the cat\r\nsat on\rthe mat\n"


def test_the_cli_keeps_crlf_and_cr_line_endings_of_a_file(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    source.write_bytes(CRLF_TEXT.encode("utf-8"))
    markup = tmp_path / "in.xhtml"
    xhtml = '<?xml version="1.0"?>\r\n<html>\r\n<p>the cat</p>\r</html>\r\n'
    markup.write_bytes(xhtml.encode("utf-8"))
    assert run_main(t, monkeypatch, [str(source)]) == 0
    out = capsys.readouterr().out
    assert out == t.transliterate(CRLF_TEXT)
    assert (out.count("\r\n"), out.count("\r")) == (1, 2)
    assert run_main(t, monkeypatch, [str(markup)]) == 0
    assert capsys.readouterr().out == t.transliterate(xhtml)


def test_the_cli_keeps_the_line_endings_of_stdin(
    t: Transliterator,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A text-mode stdin with universal newlines, as Windows gives, reads \r\n as \n.
    stdin = io.TextIOWrapper(io.BytesIO(CRLF_TEXT.encode("utf-8")), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)
    assert run_main(t, monkeypatch, []) == 0
    assert capsys.readouterr().out == t.transliterate(CRLF_TEXT)


def test_without_strict_unresolved_words_do_not_fail(
    t: Transliterator,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = tmp_path / "in.txt"
    text = "They fought against the xyzzy.\n"
    source.write_text(text, encoding="utf-8")
    assert run_main(t, monkeypatch, [str(source)]) == 0
    out, err = capsys.readouterr()
    assert out == t.transliterate(text)
    assert err == ""


# --- the Manual’s specimen passages -------------------------------------------

# Expected output for passage words the transliterator cannot write as the Manual does. no-how 38: the passage writes done as ·Day·No, an accept-only contraction, which the checker accepts but the transliterator does not write. gown-shop 24: Read writes whatever as the what-sign plus ever, a contraction his own list does not have. marys-lamb 30: manual-passages.tsv cannot record the leading apostrophe of 'twas. marys-lamb 32: the row policy keeps both RRPVar pronunciations of against, so the output joins both spellings with ⬌. rip-van-winkle 67: “the women of the village, too, used to employ him” has a common noun before used, where the words around it do not say whether used is the habitual one or the participle of use, so the output joins both spellings.
PASSAGE_EXPECTED_OUTPUTS = {
    ("no-how", 38): "·Day·Utter·No",
    ("gown-shop", 24): "·Why·Et·Vie",
    ("marys-lamb", 30): "’·Tea·Way·Ox·Zoo",
    ("marys-lamb", 32): "·Utter·Gay·Et·No·See·Tea⬌·Utter·Gay·Eight·No·See·Tea",
    ("rip-van-winkle", 67): "·Ye·Ooze·See·Tea⬌·Ye·Ooze·Zoo·Day",
}


@pytest.mark.parametrize("passage", sorted(SPECIMENS))
def test_the_transliterator_reproduces_the_specimen_passages(
    passage: str, t: Transliterator
) -> None:
    rows = [w for w in load_passages() if w.passage == passage]
    text = " ".join(w.latin for w in rows)
    options = Options(junior=SPECIMENS[passage].level == "junior")
    chunks = t.transliterate(text, options).strip().split(" ")
    assert len(chunks) == len(rows)
    for row, chunk in zip(rows, chunks, strict=True):
        if row.outcome == "absent":
            continue
        got = chunk.replace("·", "")
        expected = PASSAGE_EXPECTED_OUTPUTS.get((row.passage, row.index))
        if expected is not None:
            allowed = {render_qs(parse(expected)).replace("·", "")}
        elif row.outcome == "differs":
            allowed = {
                render_qs(parse(row.spelling)).replace("·", ""),
                render_qs(parse(row.ours)).replace("·", ""),
            }
        else:
            allowed = {render_qs(parse(row.spelling)).replace("·", "")}
        assert got in allowed, (
            f"{row.passage} {row.index} {row.latin}: "
            f"got {decoded(got)}, wanted {[decoded(a) for a in allowed]}"
        )


# --- what a decision rests on ---------------------------------------------------
# The public names a caller uses to say why a piece was written as it was, and to write a run again from a changed copy of its Doc. qslex.books.decisions is that caller.


def test_a_second_pipeline_tokenizes_as_the_converter_does(t: Transliterator) -> None:
    other = pipeline(MODEL, parser=True)
    assert "parser" in other.pipe_names and "parser" not in t.nlp.pipe_names
    assert "lemmatizer" not in other.pipe_names
    # The quote beside the dash and the square brackets are split by the converter's own tokenizer rules.
    text = "He said—`no'—and [left]."
    assert [x.text for x in other(text)] == [x.text for x in t.nlp(text)]
    assert "`" in [x.text for x in other(text)] and "[" in [x.text for x in other(text)]
    assert all(x.dep_ for x in other(text))


def test_a_model_that_is_not_installed_raises_oserror() -> None:
    with pytest.raises(OSError, match="en_core_web_none"):
        pipeline("en_core_web_none")


def test_a_run_has_the_doc_its_pieces_were_written_from(t: Transliterator) -> None:
    result = t.transliteration("At Rome, Jack ate a little.\nHe left.")
    first, second = result.runs
    assert first.doc.text == first.analysis
    assert [x.text for x in first.doc] == [p.text for p in first.pieces]
    assert [x.tag_ for x in first.doc] == [p.tag for p in first.pieces]
    # The Doc has the merged phrase as one token and the entities the namer dot was read from.
    assert "a little" in [x.text for x in first.doc]
    assert [(e.text, e.label_) for e in first.doc.ents][:1] == [("Rome", "GPE")]
    # Two runs with the same fields are equal whatever their Docs are.
    again = t.transliteration("At Rome, Jack ate a little.\nHe left.").runs[0]
    assert again == first and again.doc is not first.doc


def test_a_run_is_written_again_from_a_copy_of_its_doc(t: Transliterator) -> None:
    text = (
        '<p>At Rome, <i xml:lang="la">Jack veni</i> Jones read the '
        "<b>re</b>cord that Dr. Smith’s men kept.</p>"
    )
    (run,) = t.transliteration(text, markup=True).runs
    kept = [i for i, p in enumerate(run.pieces) if p.status is Status.KEPT]
    assert kept
    again = t.pieces(run.doc.copy(), Options(), kept=kept)
    for old, new in zip(run.pieces, again, strict=True):
        assert (new.status, new.dot, new.key, new.tag) == (
            old.status,
            old.dot,
            old.key,
            old.tag,
        )
        if old.status is not Status.KEPT:
            assert new.alternatives == old.alternatives
    # Without `kept`, the Latin words would be converted or unmatched.
    assert [p.status for p in t.pieces(run.doc.copy(), Options())] != [
        p.status for p in run.pieces
    ]


def test_a_changed_copy_shows_what_a_tag_or_an_entity_decided(
    t: Transliterator,
) -> None:
    (run,) = t.transliteration("At Rome, he said that it rained.").runs
    index = {p.text: i for i, p in enumerate(run.pieces)}
    assert run.pieces[index["Rome"]].dot == "·"
    assert run.pieces[index["that"]].spelling == qs("·They·Tea")

    bare = run.doc.copy()
    bare.set_ents([], default="outside")
    assert t.pieces(bare, Options())[index["Rome"]].dot == ""

    retagged = run.doc.copy()
    retagged[index["that"]].tag_ = "DT"
    assert t.pieces(retagged, Options())[index["that"]].spelling == qs("·They·At·Tea")
    # The run's own Doc and pieces are not changed.
    assert run.doc[index["that"]].tag_ == "IN" and run.doc.ents


def test_adjusted_gives_other_entities_the_converters_adjustments(
    t: Transliterator,
) -> None:
    (run,) = t.transliteration("Then the Dr. Jones of the story left.").runs
    doc = run.doc.copy()
    words = [x.text for x in doc]
    start = words.index("Jones")
    doc.set_ents(
        [doc[start : start + 1].char_span(0, 5, label="PERSON")], default="outside"
    )
    assert [e.text for e in doc.ents] == ["Jones"]
    assert t.adjusted(doc) is doc
    # A PERSON entity takes in the title before it, so the dot goes on the title.
    assert [e.text for e in doc.ents] == ["Dr. Jones"]
    written = {p.text: p.dot for p in t.pieces(doc, Options())}
    assert (written["Dr."], written["Jones"]) == ("·", "")


def test_row_for_says_how_the_tag_reached_its_row(t: Transliterator) -> None:
    that = t.rows("that")
    assert that is not None and that is t.rows_of["that"]
    assert t.row_for(that, "DT").match == "DT"
    # The relative's tag has no row and is read as the conjunction's.
    assert TAG_FALLBACKS["WDT"] == "IN"
    relative = t.row_for(that, "WDT")
    assert relative.match == "IN"
    assert t.row_spelling(relative.row, Options()) == qs("·They·Tea")
    # A tag with no row and no fallback selects the last row, which holds every spelling.
    other = t.row_for(that, "WRB")
    assert other.match == FALLBACK and other.row is that[-1]
    assert t.row_spelling(other.row, Options()) == qs("·They·Tea") + "⬌" + qs(
        "·They·At·Tea"
    )
    record = t.rows_of["record"]
    assert t.row_for(record, "NNP").match == "NN"
    assert t.rows("xyzzy") is None


def test_pronunciations_give_the_ipa_and_tags_of_a_spelling(t: Transliterator) -> None:
    senior = Options()
    assert t.pronunciations("that", qs("·They·At·Tea"), senior) == (
        Pronunciation("DT0", "ðæt"),
    )
    sign = t.pronunciations("that", qs("·They·Tea"), senior)
    assert {p.ipa for p in sign} == {"ðæt"}
    assert {p.pos for p in sign} == {"AJ0", "AV0", "CJT"}
    # At the Junior grade every row of that is written in full.
    assert len(t.pronunciations("that", qs("·They·At·Tea"), Options(junior=True))) == 4
    record = t.pronunciations("record", qs("·Roe·It·Key·Awe·Roe·Day"), senior)
    assert {p.ipa for p in record} == {"rɪˈkɔːRd"}
    # The converter puts ’ back into a contraction, and the lexicon's spelling has none.
    (piece,) = [p for p in pieces(t, "they’ll go") if p.text == "they’ll"]
    assert "’" in piece.spelling
    assert t.pronunciations("they'll", piece.spelling, senior)
    # A spelling no row has, such as the form of has before “to”.
    assert t.pronunciations("has", qs("·He·At·See"), senior) == ()
    assert t.pronunciations("xyzzy", "", senior) == ()


def test_neighbor_skips_whitespace_tokens(t: Transliterator) -> None:
    doc = t.tokenize("Mr.  Smith left")
    assert [x.text for x in doc][:3] == ["Mr.", " ", "Smith"]
    after = neighbor(doc[0], 1)
    assert after is not None and after.text == "Smith"
    before = neighbor(doc[2], -1)
    assert before is not None and before.text == "Mr."
    assert neighbor(doc[0], -1) is None


def test_starts_entity_is_the_first_capitalized_word_of_a_name(
    t: Transliterator,
) -> None:
    doc = t.tokenize("At Rome, Jack met Mr Harold Jones.")
    starts = {x.text: t.starts_entity(x) for x in doc}
    assert starts["Rome"] and starts["Jack"] and starts["Mr"]
    assert not starts["Harold"] and not starts["Jones"] and not starts["met"]


def test_the_letters_that_are_words_have_the_tags_of_the_words(
    t: Transliterator,
) -> None:
    assert LETTER_WORDS == {"a": "DT", "i": "PRP", "o": "UH"}
    assert "god" in t.common_words and "cthulhu" not in t.common_words
