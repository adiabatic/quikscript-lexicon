"""Latin text to Quikscript, ported from ReadLex’s latin2shaw.py.

The design is upstream’s: spaCy tokenization, Penn tags derived from C5 for heteronyms, dictionary lookup in the converter table, and affix fallbacks for words the lexicon lacks. The lookup values and the letter classes are changed for Quikscript. Unlike upstream, the converter replaces only words. Everything else is copied from the input as written, and XHTML and HTML are read with a scanner that copies the markup byte for byte. docs/latin2qs.md lists the differences from upstream.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import unicodedata
import warnings
from bisect import bisect_right
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import Enum
from html.entities import html5
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

import spacy
from spacy.language import Language
from spacy.matcher import PhraseMatcher
from spacy.tokenizer import Tokenizer
from spacy.tokens import Doc, Span, Token
from spacy.util import (
    compile_infix_regex,
    compile_prefix_regex,
    compile_suffix_regex,
    filter_spans,
)

from qslex.converter import FALLBACK, JOIN, converter, load_penn
from qslex.csur import CODEPOINT_OF
from qslex.fixups import (
    DOT_VALUES,
    PROPER_NOUN,
    Columns,
    FixupError,
    Fixups,
    Kind,
    Rule,
    dot_pattern,
    load_fixups,
    phrase_pattern,
)
from qslex.letters import parse, render_qs
from qslex.readlex import repo_root
from qslex.words import load_contractions

LEXICON_JSON = "quikscript-lexicon.json"

# The spaCy model the converter tokenizes, tags and finds named entities with.
MODEL = "en_core_web_sm"

SENIOR_COLUMN = "qs"
JUNIOR_COLUMN = "qs_junior"
X_COLUMN = "qs_x"

NAMER_DOT = "·"
CONSTRUCTED = "⚠️"
UNMATCHED = "✢"
APOSTROPHE = "’"

# The Manual’s angled parentheses, at the codepoints the CSUR proposal’s punctuation rows give them.
PARENTHESES = {"(": "\ue66e", ")": "\ue66f"}


def _qs(*names: str) -> str:
    return "".join(chr(CODEPOINT_OF[name]) for name in names)


# Letter classes that decide how 's and a constructed -s are voiced. After a sibilant, -s is a bare ·Zoo with no vowel before it (Jones's = ·Jay·Owe·No·Zoo·Zoo). After a voiceless letter, -s is ·See. After anything else, vowels included, it is ·Zoo.
SIBILANTS = frozenset(_qs(n) for n in ("See", "Zoo", "She", "J’ai", "Cheer", "Jay"))
VOICELESS = frozenset(
    _qs(n) for n in ("Pea", "Tea", "Key", "Fee", "Thaw", "See", "She", "Cheer", "Loch")
)
ZOO = _qs("Zoo")
SEE = _qs("See")

Rows = list[dict[str, str]]


def _s_suffix(last: str) -> str:
    if last in SIBILANTS:
        return ZOO
    if last in VOICELESS:
        return SEE
    return ZOO


# Spellings for the halves of a contraction that the tokenizer has split. Some opening halves have no lexicon entry (ca, sha). Others have an entry for a different word (ai) or with a different pronunciation (the verb do is ·Day·Ooze). The phrase list matches every contraction in it whole when the contraction is written solid, so these are used only when the halves are written apart, as in do n't. The clitics keep or drop the apostrophe as the Manual does: n't attaches solid, and the rest keep it (docs/word-signs.md, “Contractions, possessives, and the apostrophe”). The two clitic rows in contractions.tsv, n't and 'll, are read from that file instead of being repeated here.
CONTRACTION_START = {
    "ai": _qs("Eight"),
    "ca": _qs("Key", "Ah"),
    "do": _qs("Day", "Owe"),
    "does": _qs("Day", "Utter", "Zoo"),
    "did": _qs("Day", "It", "Day"),
    "sha": _qs("She", "Ah"),
    "wo": _qs("Way", "Owe"),
}
CONTRACTION_END = {
    "'ve": APOSTROPHE + _qs("Vie"),
    "'m": APOSTROPHE + _qs("May"),
    "'d": APOSTROPHE + _qs("Day"),
    "'re": APOSTROPHE + _qs("Utter", "Roe"),
}

# Words with a second pronunciation before “to”, and the spelling of that form: have and has when “have to” means must, used and unused when they mean accustomed or say what was once usual, and supposed in “be supposed to”. `Transliterator.before_to()` decides between the form and the word's usual spelling.
HAVE_TO = {
    "have": _qs("He", "At", "Fee"),
    "has": _qs("He", "At", "See"),
}
USED_TO = {
    "used": _qs("Ye", "Ooze", "See", "Tea"),
    "unused": _qs("Utter", "No", "Ye", "Ooze", "See", "Tea"),
}
SUPPOSED_TO = {"supposed": _qs("See", "Utter", "Pea", "Owe", "See", "Tea")}
BEFORE_TO = HAVE_TO | USED_TO | SUPPOSED_TO
# The IPA of each form, which no lexicon row has. A respelling names the form by it.
BEFORE_TO_IPA = {
    "have": "hæf",
    "has": "hæs",
    "used": "juːst",
    "unused": "ʌnˈjuːst",
    "supposed": "səˈpəʊst",
}

# The forms of be, get and have that the rules for the words before “to” look for, as lookup keys. A pronoun with a clitic is one token (I'm, it's, they're), which `_is_be()` reads by its ending.
BE_FORMS = frozenset(
    {
        "be",
        "been",
        "being",
        "am",
        "is",
        "are",
        "was",
        "were",
        "'m",
        "'s",
        "'re",
        "isn't",
        "aren't",
        "wasn't",
        "weren't",
        "ain't",
    }
)
BE_CLITICS = ("'m", "'re", "'s")
GET_FORMS = frozenset(
    {
        "get",
        "gets",
        "got",
        "gotten",
        "getting",
        "become",
        "becomes",
        "became",
        "becoming",
        "grow",
        "grows",
        "grew",
        "grown",
        "growing",
    }
)
HAVE_FORMS = frozenset({"have", "has", "had", "having", "'ve", "'d"})
# The tags of an adverb, which can stand between a word before “to” and the words the rules read.
ADVERB_TAGS = frozenset({"RB", "RBR", "RBS"})
NOUN_TAGS = frozenset({"NN", "NNS", "NNP", "NNPS"})
PROPER_TAGS = frozenset({"NNP", "NNPS"})
# The tags of the words inside a noun phrase before its noun.
NOUN_PHRASE_TAGS = NOUN_TAGS | {"JJ", "JJR", "JJS", "CD", "HYPH", "POS"}
# The tags of a word that can begin the object of a verb.
OBJECT_TAGS = NOUN_PHRASE_TAGS | {"DT", "PDT", "PRP", "PRP$"}
# The tags and the words before a subject that can stand for the object of its clause, which is then not after the verb: the books he used to read, what he has to say, all that the universe has to hold.
GAP_TAGS = NOUN_TAGS | {"WP", "WDT", "WP$"}
GAP_WORDS = frozenset({"that", "as", "than"})
QUANTIFIERS = frozenset({"all", "both", "each"})

# The Manual keeps the apostrophe in spoken contractions (they'll = ·They·Eight’·Low in the Junior Bo-peep). When a word ends in one of these clitics and its dictionary spelling ends in the clitic’s letters, the apostrophe is put back before those letters. Verbal 's and n't attach solid and are left as the dictionary spells them.
CLITIC_LETTERS = {
    "'d": _qs("Day"),
    "'ll": _qs("Low"),
    "'m": _qs("May"),
    "'ve": _qs("Vie"),
    "'re": _qs("Utter", "Roe"),
}

ORDINAL = re.compile(r"([0-9]+)(st|nd|rd|th|s)")
ORDINAL_SUFFIXES = {
    "st": _qs("See", "Tea"),
    "nd": _qs("No", "Day"),
    "rd": _qs("Roe", "Day"),
    "th": _qs("Thaw"),
    "s": _qs("Zoo"),
}

# Common prefixes and suffixes of new coinings, spelled by the Manual’s affix conventions instead of being transliterated from upstream’s Shavian strings. tests/test_latin2qs.py checks some of them against the spelling the lexicon uses inside real words. The productive de-, pre-, pro- and re- take the full stressed vowel of a new coining. The prefix rules’ reduced vowel is for the lexicalized Latinate stems they were written for. The o'er row never spells the bare word, which is in the lexicon. It is used for the o'er… compounds, which nothing else builds.
PREFIXES: dict[str, str] = {
    "anti": _qs("At", "No", "Tea", "It"),
    "counter": _qs("Key", "Out", "No", "Tea", "Utter", "Roe"),
    "de": _qs("Day", "Eat"),
    "dis": _qs("Day", "It", "See"),
    "hyper": _qs("He", "I", "Pea", "Utter", "Roe"),
    "hypo": _qs("He", "I", "Pea", "Owe"),
    "mega": _qs("May", "Et", "Gay", "Utter"),
    "meta": _qs("May", "Et", "Tea", "Utter"),
    "micro": _qs("May", "I", "Key", "Roe", "Owe"),
    "multi": _qs("May", "Utter", "Low", "Tea", "It"),
    "mis": _qs("May", "It", "See"),
    "neuro": _qs("No", "Ye", "Ooze", "Utter", "Roe", "Owe"),
    "non": _qs("No", "Ox", "No"),
    "o'er": _qs("Owe", "Utter", "Roe"),
    "out": _qs("Out", "Tea"),
    "over": _qs("Owe", "Vie", "Utter", "Roe"),
    "poly": _qs("Pea", "Ox", "Low", "It"),
    "post": _qs("Pea", "Owe", "See", "Tea"),
    "pre": _qs("Pea", "Roe", "Eat"),
    "pro": _qs("Pea", "Roe", "Owe"),
    "pseudo": _qs("See", "Ye", "Ooze", "Day", "Owe"),
    "re": _qs("Roe", "Eat"),
    "sub": _qs("See", "Utter", "Bay"),
    "super": _qs("See", "Ooze", "Pea", "Utter", "Roe"),
    "ultra": _qs("Utter", "Low", "Tea", "Roe", "Utter"),
    "un": _qs("Utter", "No"),
    "under": _qs("Utter", "No", "Day", "Utter", "Roe"),
}
# -ness and -less take ·Et, which the Manual uses to distinguish them from the -us, -ous terminal. A direct transliteration of upstream’s Shavian strings would give them ·Utter. Upstream put -esque in its prefixes dict, where startswith() can never match it. Here it is a suffix.
SUFFIXES: dict[str, str] = {
    "able": _qs("Utter", "Bay", "Low"),
    "bound": _qs("Bay", "Out", "No", "Day"),
    "esque": _qs("Et", "See", "Key"),
    "ful": _qs("Fee", "Utter", "Low"),
    "hood": _qs("He", "Foot", "Day"),
    "ish": _qs("It", "She"),
    "ism": _qs("It", "Zoo", "Utter", "May"),
    "less": _qs("Low", "Et", "See"),
    "like": _qs("Low", "I", "Key"),
    "ness": _qs("No", "Et", "See"),
}
# The Manual’s terminal -ful depends on the part of speech: the noun mouthful keeps ·Foot, and the adjective careful reduces it to ·Utter.
FUL_NOUN = _qs("Fee", "Foot", "Low")

NAMER_DOT_ENTS = frozenset(
    {"PERSON", "FAC", "ORG", "GPE", "LOC", "PRODUCT", "EVENT", "WORK_OF_ART", "LAW"}
)

# The single letters that are also words, and the Penn tag each has as a word: the article a, the pronoun I and the vocative O. With any other tag the token is the letter, written as the letter's name with a namer dot.
LETTER_WORDS = {"a": "DT", "i": "PRP", "o": "UH"}

# A title is one word, or a compound title of several words separated by single spaces, such as “second mate” (docs/latin2qs.md, “Titles”).
TITLES = frozenset(
    {
        "archbishop",
        "archdeacon",
        "baron",
        "baroness",
        "bishop",
        "brigadier general",
        "captain",
        "chief mate",
        "colonel commanding",
        "count",
        "countess",
        "cpt",
        "dame",
        "deacon",
        "doctor",
        "dr.",
        "dr",
        "duchess",
        "duke",
        "earl",
        "emperor",
        "empress",
        "first lieutenant",
        "first mate",
        "flight lieutenant",
        "gov.",
        "gov",
        "governor",
        "inspector general",
        "justice",
        "king",
        "lady",
        "lieutenant colonel",
        "lieutenant commander",
        "lieutenant general",
        "lieutenant governor",
        "lord",
        "major general",
        "marchioness",
        "marquess",
        "marquis",
        "miss",
        "missus",
        "mister",
        "mistress",
        "mr.",
        "mr",
        "mrs.",
        "mrs",
        "ms.",
        "ms",
        "mx.",
        "mx",
        "police inspector",
        "pope",
        "pres.",
        "pres",
        "president",
        "prince",
        "princess",
        "prof.",
        "prof",
        "professor",
        "queen",
        "rear admiral",
        "rev.",
        "rev",
        "reverend",
        "saint",
        "second lieutenant",
        "second mate",
        "sen.",
        "sen",
        "senator",
        "sergeant major",
        "sir",
        "st.",
        "st",
        "third mate",
        "vice admiral",
        "viscount",
        "viscountess",
    }
)

# The kinds of named entity that name a place. A word in one, which the lexicon has and no fix-up makes a name, is not the name after a title that is also an adjective: the Major of “Major London banks failed” (`Transliterator._title_name()`).
PLACE_ENTS = frozenset({"GPE", "LOC"})


def _compounds(titles: Iterable[str]) -> dict[str, list[tuple[tuple[str, ...], int]]]:
    """The compound titles of `titles`, which are those of more than one word, by each of their words: for each word, the compound titles it is a word of, each as its words and the word's position among them."""
    found: dict[str, list[tuple[tuple[str, ...], int]]] = {}
    for title in sorted(titles):
        words = tuple(title.split(" "))
        if len(words) > 1:
            for position, word in enumerate(words):
                found.setdefault(word, []).append((words, position))
    return found


# Letters with no Unicode decomposition, so NFKD leaves them unchanged. Each maps to the spelling English uses for it in borrowed words and names: encyclopædia and encyclopaedia, manœuvre and manoeuvre, Søren and Soren, Straße and Strasse, Łódź and Lodz, Guðrún and Gudrun, Þór and Thor. đ is a d with a stroke, as ł is an l with one.
FOLDED_LETTERS = {
    "æ": "ae",
    "Æ": "AE",
    "œ": "oe",
    "Œ": "OE",
    "ø": "o",
    "Ø": "O",
    "ß": "ss",
    "ẞ": "SS",
    "ł": "l",
    "Ł": "L",
    "đ": "d",
    "Đ": "D",
    "ð": "d",
    "Ð": "D",
    "þ": "th",
    "Þ": "TH",
}

# Substitutions in the copy of the input that spaCy tokenizes. spaCy's tokenizer exceptions (n't, 'll, o'clock, goin') and the text its tagger was trained on use straight quotes, so ’ and ʼ become '. In this project's input ‘ is an opening quote and never an apostrophe. As ' it would be read as the start of a clitic or an aphetic word (‘s’ as 's, ‘em as 'em), so it becomes the backtick instead, which spaCy splits from the word after it and tags as an opening quote. The zero width space marks a break between words, so it becomes a space. fixups.PHRASE_CHARACTERS repeats this table, and a test checks that the two are equal.
ANALYSIS_CHARACTERS = {
    "‘": "`",
    "’": "'",
    "ʼ": "'",
    "“": '"',
    "”": '"',
    "\u200b": " ",
}
# The analysis copy's opening single quote, and ‘ itself for a Doc that `Transliterator.tokenize()` made from text as given.
OPENING_QUOTES = frozenset({"`", "‘"})

# The phrasing elements of HTML that hold running text, with the obsolete ones that old files still use. A tag of any other element ends a block.
INLINE = frozenset(
    {
        "a",
        "abbr",
        "acronym",
        "b",
        "bdi",
        "bdo",
        "big",
        "br",
        "cite",
        "code",
        "data",
        "del",
        "dfn",
        "em",
        "font",
        "i",
        "img",
        "ins",
        "kbd",
        "mark",
        "q",
        "s",
        "samp",
        "small",
        "span",
        "strike",
        "strong",
        "sub",
        "sup",
        "time",
        "tt",
        "u",
        "var",
        "wbr",
    }
)
LINE_BREAK = "br"
# HTML lets script and style hold < and & as ordinary characters, so their content is not scanned for tags.
RAW_TEXT = frozenset({"script", "style"})
# Elements that HTML writes without an end tag. Their start tags do not open an element even without />.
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
        "param",
        "source",
        "track",
        "wbr",
    }
)

MARKUP_START = re.compile(r"[\ufeff\s]*<(?:\?xml|!doctype|html)\b", re.IGNORECASE)
XML_DECLARATION = re.compile(r"[\ufeff\s]*<\?xml\b")
TAG_NAME = re.compile(r"[A-Za-z_][^\s/>]*")
# Group 1 is the whitespace before the attribute. HTML's parsing rules take an attribute that follows a quoted value with no whitespace between them (class="a"title="b") as the next attribute, so the scanner does too, and otherwise requires whitespace.
ATTRIBUTE = re.compile(
    r"""(\s*)([^\s"'>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?"""
)
TAG_CLOSE = re.compile(r"\s*(/?)>")
END_TAG = re.compile(r"</([A-Za-z_][^\s/>]*)\s*>")
RAW_TEXT_END = {name: re.compile(rf"</{name}\s*>", re.IGNORECASE) for name in RAW_TEXT}
REFERENCE = re.compile(r"&(#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")

NO_ATTRIBUTES: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True)
class Options:
    """The grade, and the two Senior facilities whose defaults it sets.

    Senior uses the X-letters and the §III contractions by default. Junior uses neither. The grade sets these defaults but does not forbid either facility. The Manual’s Note on p.25 calls the Sections II and III facilities impossible as a first stage in children’s writing. That is advice about teaching children to write, and it does not limit what a converter may produce. So every combination of grade and facilities is allowed, and Junior with a facility turned on is spelled instead of refused.

    `x_letters` and `contractions` accept `None`, which means “use the grade’s default”. After construction both are plain booleans, so later code does not need to know how they were set.
    """

    junior: bool = False
    x_letters: bool | None = None
    contractions: bool | None = None

    def __post_init__(self) -> None:
        senior = not self.junior
        if self.x_letters is None:
            object.__setattr__(self, "x_letters", senior)
        if self.contractions is None:
            object.__setattr__(self, "contractions", senior)


class Status(Enum):
    """How the converter wrote one token. Each `Piece` has one.

    - `MATCHED`: spelled from the lexicon, from one of this module's fixed tables, or by a fix-up, with one spelling. This covers dictionary words, the §III contractions, both halves of a contraction written apart (the do and the n't of do n't), an 's the tokenizer split off, the forms before “to” (have to, used to), standalone letters, and ordinals. A standalone letter is spelled as the letter's name and takes a namer dot. An ordinal keeps its digits and has its suffix spelled (21st). A possessive apostrophe after a plural (the dogs' dinner) is matched too, with an empty spelling, because the Manual writes the possessive with no apostrophe. A ’ that closes a ‘ earlier in the Doc is a quotation mark and is copied, whatever spaCy tagged it.
    - `AMBIGUOUS`: a dictionary word, or a word with fix-up pronunciations, whose converter row holds more than one spelling, which the part-of-speech tag could not choose between; or have, has, used, unused or supposed before “to”, where the words around it do not say whether it is the form before “to” or the word's usual spelling (`Transliterator.before_to()`). The marked output writes the alternatives joined with ⬌.
    - `CONSTRUCTED`: built by the affix fallback (a prefix, a suffix, or a plural -s) from a root the lexicon has. The marked output writes ⚠️ after it.
    - `UNMATCHED`: a token with at least one letter in it that is not in the lexicon or the fix-ups and could not be constructed. This includes tokens that mix letters with other characters, such as AT&T, Ph.D., R'lyeh and y'. It is copied from the input in Latin letters, and the marked output writes ✢ after it.
    - `KEPT`: a token with a character inside an element that `MarkupRules.keep_latin` keeps in Latin letters. It is copied from the input unchanged, with no namer dot and no mark, and `unresolved()` does not return it. It is still tokenized and tagged with the text around it, and no fix-up changes it.
    - `COPIED`: every other token, which has no letter in it, copied from the input with its parentheses changed to the Manual's angled ones: punctuation, numbers without an ordinal suffix, symbols, and the whitespace tokens spaCy makes for extra spaces and tabs. The marked output gives these no mark, so `unresolved()` does not return them.
    """

    MATCHED = "matched"
    AMBIGUOUS = "ambiguous"
    CONSTRUCTED = "constructed"
    UNMATCHED = "unmatched"
    KEPT = "kept"
    COPIED = "copied"


MARKS = {Status.CONSTRUCTED: CONSTRUCTED, Status.UNMATCHED: UNMATCHED}

UNRESOLVED = frozenset({Status.AMBIGUOUS, Status.CONSTRUCTED, Status.UNMATCHED})

# The statuses whose `spelling` is copied from the input, as opposed to Quikscript.
LATIN = frozenset({Status.UNMATCHED, Status.KEPT, Status.COPIED})


class PhraseWord(NamedTuple):
    """One word of a phrase that is written word by word (`Piece.words`).

    - `text`: the word as written in the input, as `Piece.text` gives a token: without markup, with character references decoded, and without the format characters the analysis copy drops.
    - `alternatives`: the word's spelling in each of the piece's `alternatives`, in the same order.
    - `after`: the input between this word and the next word of the phrase, as written, or "" for the last word. The piece's own `markup` and `after` follow the last word.
    """

    text: str
    alternatives: tuple[str, ...]
    after: str


@dataclass(frozen=True, kw_only=True)
class Piece:
    """One spaCy token, where it is in the input, and what the converter writes for it.

    These fields describe the token and where it is in the input:

    - `text`: the token as written in the input, without the markup inside it, with character references decoded, and without the format characters the analysis copy drops (see `Transliterator.transliteration()`). spaCy tokenized a copy of the input in which some characters are substituted, such as ’ with ', but `text` keeps the input's characters.
    - `start`: the offset in the input where `source` begins.
    - `line`: the line of the input that `start` is on, counted from 1, with the input divided into lines as `str.splitlines()` divides it.
    - `source`: the input from the token's first character to its last, including any markup and format characters between them.
    - `after`: the input from the end of `source` to the start of the next piece of the same run, or to the end of the run for its last piece. It holds whitespace, format characters and markup, and is written unchanged.
    - `key`: the lowercase form the lexicon is looked up by, with ’ changed to a straight apostrophe. When the token as written has no lexicon or fix-up row and folding its accents changes it, `key` is the folded form (`fold_accents()`). When a fix-up alias or reading spelled the token, `key` is its headword.
    - `tag`: the spaCy (Penn) tag that chose between the lexicon's rows.

    These fields describe the output:

    - `status`: see `Status`.
    - `dot`: the namer dot (U+00B7), or "" when the piece takes none.
    - `spelling`: what the marked output writes in place of `source`, between the dot and the mark. It is Quikscript for a matched, ambiguous or constructed piece. For an unmatched, kept or copied piece it is `source`, with markup and character references as written, except that a copied piece's parentheses are changed to the Manual's angled ones. An ambiguous piece's spelling is its alternatives joined with ⬌. For a word constructed from an ambiguous root, `spelling` attaches the affix only to the alternative next to it: `spelling` is un·A⬌B while `alternatives` is (un·A, un·B).
    - `alternatives`: the complete spellings a proofreader can choose from, without marks. It is never empty, and it has more than one entry only for an ambiguous piece or for a piece constructed from an ambiguous root.
    - `markup`: the markup inside a word of `source`, in input order, when the piece is written in Quikscript. The Quikscript replaces all of the word's characters, so markup between them cannot stay where it was. It is written directly after the spelling and the mark. It is "" for a piece written in Latin letters, whose markup stays in place inside `spelling`. For a phrase of several words that is written word by word, it holds only the last word's markup, and the input between the words is part of `spelling`. `Transliteration.moved_markup()` lists the pieces for which it is not empty.
    - `replaced`: for a phrase of several words that cannot be written word by word, the input between its words, other than markup, which the spelling replaces: whitespace, character references and format characters. It is "" for every other piece. A phrase is written word by word when its spelling has a part for each word (see `Transliteration.rewritten()`).
    - `words`: for a phrase of several words that is written word by word, one `PhraseWord` for each word, in order: its text, its spelling in each alternative, and the input after it. Joining each word's spelling in alternative k and its `after` gives `alternatives[k]`. The dot is written before the first word, and the mark after the last. It is empty for every other piece.
    - `fixups`: the fix-up rules that decided the piece's spelling, its key or its namer dot, in no particular order. It is empty when the conversion had no fix-ups or none of them decided anything about this piece. A respelling is listed whenever its phrase matched and it chose the row, even when the tag would have chosen the same row, and a dot rule whenever its phrase matched and it set the dot, even when the namer-dot rules would have set the same dot. docs/fixups.md says when each kind of rule counts as used.
    """

    text: str
    start: int
    line: int
    source: str
    after: str
    key: str
    tag: str
    status: Status
    spelling: str
    alternatives: tuple[str, ...]
    dot: str = ""
    markup: str = ""
    replaced: str = ""
    words: tuple[PhraseWord, ...] = ()
    fixups: tuple[Rule, ...] = ()

    def __post_init__(self) -> None:
        if not self.alternatives:
            raise ValueError(f"{self.text!r}: a piece needs at least one alternative")

    @property
    def mark(self) -> str:
        """The proofreading mark written after `spelling`: ⚠️ for a constructed piece, ✢ for an unmatched one, and "" otherwise. An ambiguous piece's ⬌ is part of its `spelling`."""
        return MARKS.get(self.status, "")

    @property
    def end(self) -> int:
        """The offset in the input where `source` ends and `after` begins."""
        return self.start + len(self.source)

    def marked(self) -> str:
        """The piece as the marked output writes it: dot, spelling, mark, markup and after."""
        return self.dot + self.spelling + self.mark + self.markup + self.after

    def unmarked(self, choice: int = 0) -> str:
        """The piece with no proofreading marks: dot, `alternatives[choice]`, markup and after. Raises IndexError when `choice` is not an index of `alternatives`."""
        return self.dot + self.alternatives[choice] + self.markup + self.after


def render(pieces: Iterable[Piece], *, marks: bool = True) -> str:
    """The pieces written out in order and joined.

    With `marks`, each piece is written as `Piece.marked()` writes it. Without `marks`, each piece is written with its first alternative and no mark. To write another alternative, call `Piece.unmarked()` with its index, or use `Transliteration.render()`. A run's `before` is not a piece, so `Run.render()` is the way to write a whole run.
    """
    if marks:
        return "".join(piece.marked() for piece in pieces)
    return "".join(piece.unmarked() for piece in pieces)


def unresolved(pieces: Iterable[Piece]) -> list[Piece]:
    """The pieces a proofreader has to check, in their original order: those whose status is in `UNRESOLVED` (ambiguous, constructed and unmatched). These are the pieces the marked output writes ⬌, ⚠️ or ✢ for."""
    return [piece for piece in pieces if piece.status in UNRESOLVED]


def _written(piece: Piece, marks: bool, choice: Callable[[Piece], int] | None) -> str:
    if marks:
        return piece.marked()
    return piece.unmarked(choice(piece) if choice is not None else 0)


@dataclass(frozen=True)
class Run:
    """A part of the input that was tokenized as one spaCy Doc: one line of plain text, or one block of markup.

    A block is the input between two tags of elements that are not in `MarkupRules.inline`. It includes the text inside the inline elements between those tags, so the words on either side of an inline tag are tagged, matched as phrases and recognized as names together.

    - `start`: the offset in the input where the run begins.
    - `line`: the line of the input that `start` is on, counted from 1.
    - `before`: the input before the first piece, written unchanged: markup, and the whitespace and format characters the analysis copy drops. For a run with no pieces it is the whole run.
    - `pieces`: one `Piece` for each token, in order.
    - `analysis`: the copy of the run that spaCy tokenized. Each piece's token is in it, but its characters can differ from the input's (see `Transliterator.transliteration()`).
    - `doc`: the spaCy Doc the pieces were written from, with one token for each piece, in order. Its text is `analysis`. It has the tags and the adjusted named entities that the converter read, which a piece does not record, so a caller can say what a decision rests on, or write the run again from a changed copy with `Transliterator.pieces()`. It is not compared when two runs are compared.

    The run's input is `before` followed by each piece's `source` and `after`.
    """

    start: int
    line: int
    before: str
    pieces: tuple[Piece, ...]
    analysis: str
    doc: Doc = field(compare=False, repr=False)

    @property
    def source(self) -> str:
        """The run's input: `before` followed by each piece's `source` and `after`."""
        return self.before + "".join(p.source + p.after for p in self.pieces)

    def render(
        self, *, marks: bool = True, choice: Callable[[Piece], int] | None = None
    ) -> str:
        """The run's output: `before` followed by each piece written as `Transliteration.render()` writes it."""
        return self.before + "".join(_written(p, marks, choice) for p in self.pieces)


@dataclass(frozen=True)
class Verbatim:
    """Input that belongs to no run and is written unchanged: markup between blocks, the content of script, style and skipped elements, whitespace between blocks, and the line separators of plain text.

    - `start`: the offset in the input where `source` begins.
    - `source`: the input.
    """

    start: int
    source: str


@dataclass(frozen=True)
class Transliteration:
    """What `Transliterator.transliteration()` returns: the input, divided into segments that say how each part of it is written.

    - `source`: the input.
    - `markup`: True when the input was read as markup, False when it was read as plain text.
    - `segments`: the runs and the verbatim parts of the input, in order. Every character of `source` is in exactly one segment, so the segments' `source` joined in order is `source`.

    A `Verbatim` segment is written as its source. A `Run` is written as its `before` followed by its pieces.
    """

    source: str
    markup: bool
    segments: tuple[Run | Verbatim, ...]

    @property
    def text(self) -> str:
        """The output with proofreading marks: `render()`. This is what `Transliterator.transliterate()` returns."""
        return self.render()

    @property
    def runs(self) -> tuple[Run, ...]:
        """The segments that are runs, in order."""
        return tuple(s for s in self.segments if isinstance(s, Run))

    def pieces(self) -> list[Piece]:
        """Every piece of every run, in order."""
        return [piece for run in self.runs for piece in run.pieces]

    def unresolved(self) -> list[Piece]:
        """The ambiguous, constructed and unmatched pieces, in order: `unresolved(self.pieces())`."""
        return unresolved(self.pieces())

    def moved_markup(self) -> list[Piece]:
        """The pieces whose `markup` is not empty: the places where a tag or other markup fell inside a word that is written in Quikscript and was moved to after the word. `rewritten()` lists these and the pieces whose spelling replaced the whitespace between the words of a phrase."""
        return [piece for piece in self.pieces() if piece.markup]

    def rewritten(self) -> list[Piece]:
        """The pieces where input that is not a letter of a word was moved or replaced, in order: those whose `markup` or `replaced` is not empty.

        A tag inside a word is moved after the word (`markup`). A phrase of several words that the lexicon spells as one entry is written word by word, with the input between the words copied, when its spelling has a part for each word. Otherwise its spelling replaces the whitespace and character references between the words (`replaced`), and its markup is moved after it. A build that has to copy everything but words can fail on these pieces.
        """
        return [piece for piece in self.pieces() if piece.markup or piece.replaced]

    def used_fixups(self) -> frozenset[Rule]:
        """The fix-up rules that decided at least one piece: every piece's `fixups`, joined. `Fixups.unused()` takes the union of these over several conversions and returns the rules that none of them used."""
        return frozenset(rule for piece in self.pieces() for rule in piece.fixups)

    def render(
        self, *, marks: bool = True, choice: Callable[[Piece], int] | None = None
    ) -> str:
        """The output, written segment by segment.

        With `marks`, each piece is written with its proofreading marks, as `Piece.marked()` writes it. Without `marks`, each piece is written as `Piece.unmarked()` writes it, with the alternative whose index `choice(piece)` returns, or with its first alternative when `choice` is None. `choice` is called for every piece, and must return an index of that piece's `alternatives`. Passing `choice` with `marks` raises ValueError, because the marked output writes every alternative.
        """
        if marks and choice is not None:
            raise ValueError("choice needs marks=False")
        return "".join(
            segment.source
            if isinstance(segment, Verbatim)
            else segment.render(marks=marks, choice=choice)
            for segment in self.segments
        )


def lang_is_not_english(name: str, attributes: Mapping[str, str]) -> bool | None:
    """The default `MarkupRules.keep_latin`, which keeps the text of an element in a language other than English.

    It reads the element's `xml:lang` attribute, or its `lang` attribute when it has no `xml:lang`, as XHTML gives `xml:lang` precedence. It returns True when the attribute's primary subtag is not en, including an empty attribute, which marks the language as unknown. It returns False when the primary subtag is en, and None when the element has neither attribute. The primary subtag ends at a hyphen or an underscore, so en_US is English, as it is in POSIX locale names, although a language tag never has an underscore. Standard Ebooks marks foreign and invented words this way, as in `<i xml:lang="x-chthonic">`.
    """
    lang = attributes.get("xml:lang", attributes.get("lang"))
    if lang is None:
        return None
    return re.split(r"[-_]", lang.strip(), maxsplit=1)[0].casefold() != "en"


# The class that Standard Ebooks gives an abbreviation whose period also ends a clause or a sentence.
END_OF_CLAUSE = "eoc"


def class_is_eoc(name: str, attributes: Mapping[str, str]) -> bool:
    """The default `MarkupRules.ends_clause`: whether the element's `class` attribute has the class eoc, “end of clause”, which Standard Ebooks gives an abbreviation whose own period is also the period of its sentence, as in `<abbr class="eoc">p.m.</abbr>`."""
    return END_OF_CLAUSE in attributes.get("class", "").split()


@dataclass(frozen=True)
class MarkupRules:
    """How the markup path treats elements. Element names are compared in lowercase.

    - `inline`: the elements whose tags do not end a block. The start or end tag of any other element ends the block before it. The default is `INLINE`. A `<br>` start tag counts as a space between words.
    - `skip`: elements whose content is written unchanged and not converted. The content of script and style is never converted, whether or not they are listed. The default is empty. A caller converting a whole XHTML file can add head.
    - `keep_latin`: called with the name of each start tag, as written, and its attributes, with character references in the values decoded. True keeps the text inside the element in Latin letters (`Status.KEPT`), False converts it, and None gives the element the decision of the element that contains it. Text outside every element is converted. The default is `lang_is_not_english`. In input that does not begin with an XML declaration, the attribute names are given in lowercase, because HTML matches attribute names in any case and XML does not.
    - `ends_clause`: called as `keep_latin` is. True says that the element holds an abbreviation whose own period is also the period that ends its clause or sentence. A word written in Quikscript whose token ends with a period inside such an element, and whose spelling has no period at its end, is written with a period after its spelling, so the sentence keeps its period. The default is `class_is_eoc`, which reads Standard Ebooks' class eoc.

    An element ends at its own end tag, or at the end tag of an element that contains it. HTML's rules for end tags that may be left out, such as the `</p>` before the next `<p>`, are not applied, so the decisions of `keep_latin` follow the explicit tags only.
    """

    inline: frozenset[str] = INLINE
    skip: frozenset[str] = frozenset()
    keep_latin: Callable[[str, Mapping[str, str]], bool | None] = lang_is_not_english
    ends_clause: Callable[[str, Mapping[str, str]], bool] = class_is_eoc


def pipeline(model: str = MODEL, *, parser: bool = False) -> Language:
    """The spaCy pipeline `model`, loaded as the converter loads its own: without the lemmatizer, without the parser unless `parser` is true, and with the converter's tokenizer rules, so that it divides a text into the tokens the converter does before the converter merges phrases.

    `Transliterator` converts with `pipeline()`. A caller that wants a second reading of the same text, such as another model's tags or the dependency parse, loads it here and finds a converter token in the other Doc by its character offset. Raises what `spacy.load()` raises for a model that is not installed: OSError, and ImportError or ValueError for a model whose components need a package that is not installed.
    """
    exclude = ["lemmatizer"] if parser else ["parser", "lemmatizer"]
    with warnings.catch_warnings():
        # spacy.load() imports every installed package that registers spaCy components. With spacy-curated-transformers installed, which en_core_web_trf needs, that import calls torch.jit.script, and PyTorch warns on stderr that it is deprecated, in every run, whichever model is loaded.
        warnings.filterwarnings(
            "ignore",
            message=r"`torch\.jit\.script` is deprecated",
            category=FutureWarning,
        )
        nlp = spacy.load(model, exclude=exclude)
    tokenizer = nlp.tokenizer
    assert isinstance(tokenizer, Tokenizer)
    prefixes = list(nlp.Defaults.prefixes or []) + [r"""^[-–—]+"""]
    tokenizer.prefix_search = compile_prefix_regex(prefixes).search
    # Square brackets are a separate alternative so that they split from the punctuation next to them, as in )[ and "[. Upstream spaced them apart in the text before tokenizing it, which the converter cannot do because it does not change the text it writes. A single quote beside a dash is split off too: spaCy strips quotes only from the ends of a whitespace-separated chunk, so in said—`no' (said—‘no’ in the input) the quote after the dash would stay on the word.
    infixes = list(nlp.Defaults.infixes or []) + [
        r"""[.,?!:;\-–—"~\(\)]+""",
        r"""[\[\]]""",
        r"""(?<=[-–—])['`]|['`](?=[-–—])""",
    ]
    tokenizer.infix_finditer = compile_infix_regex(infixes).finditer
    suffixes = list(nlp.Defaults.suffixes or []) + [r"""[-–—]+$"""]
    tokenizer.suffix_search = compile_suffix_regex(suffixes).search
    return nlp


def is_markup(text: str) -> bool:
    """True when `text` begins, after any byte order mark and whitespace, with `<?xml`, `<!doctype` or `<html`, in any case. `Transliterator.transliteration()` reads such input as markup by default."""
    return MARKUP_START.match(text) is not None


def fold_accents(word: str) -> str:
    """`word` with its accents removed, its compatibility ligatures split, and the letters in `FOLDED_LETTERS` replaced: café → cafe, ﬁnal → final, encyclopædia → encyclopaedia.

    `word` is returned unchanged when it has a character outside ASCII that is not a letter or a combining mark, so a symbol such as ™ or ² is never folded into letters. The converter folds a word's lookup key only when the key as written has no lexicon row.
    """
    if word.isascii() or any(
        not c.isascii() and unicodedata.category(c)[0] not in "LM" for c in word
    ):
        return word
    decomposed = unicodedata.normalize("NFKD", word)
    return "".join(
        FOLDED_LETTERS.get(c, c) for c in decomposed if unicodedata.category(c) != "Mn"
    )


def _contraction_qs(spelling: str) -> str:
    return render_qs(parse(spelling))


def _apostrophized(lower: str, spelling: str) -> str:
    if lower.startswith("'"):
        return APOSTROPHE + spelling
    for clitic, letters in CLITIC_LETTERS.items():
        if lower.endswith(clitic) and spelling.endswith(letters):
            return spelling[: -len(letters)] + APOSTROPHE + letters
    return spelling


def _key(token: Token) -> str:
    return token.lower_.replace(APOSTROPHE, "'")


def neighbor(token: Token, steps: int) -> Token | None:
    """The token `steps` tokens after `token`, or before it when `steps` is negative, not counting whitespace tokens. None when the Doc ends first.

    spaCy makes a whitespace token of every space after the first and of every tab, so in plain text “Mr.  Smith” with two spaces has a token between Mr. and Smith. The namer-dot rules, the initials rules, the forms before “to” and the halves of a contraction written apart take the words around a word from here, so the whitespace token is skipped.
    """
    doc = token.doc
    step = 1 if steps > 0 else -1
    remaining = abs(steps)
    i = token.i
    while remaining:
        i += step
        if not 0 <= i < len(doc):
            return None
        if not doc[i].is_space:
            remaining -= 1
    return doc[i]


def _capital(token: Token) -> bool:
    return len(token.text) == 1 and token.text.isalpha() and token.text.isupper()


def _initialism_before(token: Token) -> Token | None:
    """The letter before `token` in an initialism written with periods, or None when `token` is not a letter of one or is its first letter.

    An initialism written with periods is two or more single capital letters, each joined to the next by a period with no space on either side of it: U.N., A.A.S., H.P. spaCy makes a token of each letter and of each period. The period after the last letter is not part of the test, so it can be missing or be one token with the punctuation after it. The initials of a name are written with a space after each period (H. P. Lovecraft) and are not an initialism.
    """
    doc, i = token.doc, token.i
    if not _capital(token) or i < 2:
        return None
    period, letter = doc[i - 1], doc[i - 2]
    if period.text != "." or period.whitespace_ or letter.whitespace_:
        return None
    return letter if _capital(letter) else None


def _initialism_after(token: Token) -> Token | None:
    """The letter after `token` in an initialism written with periods (`_initialism_before()`), or None when `token` is not a letter of one or is its last letter."""
    doc, i = token.doc, token.i
    if i + 2 >= len(doc):
        return None
    return doc[i + 2] if _initialism_before(doc[i + 2]) is not None else None


def _in_initialism(token: Token) -> bool:
    """Whether `token` is a letter of an initialism written with periods (`_initialism_before()`)."""
    return _initialism_before(token) is not None or _initialism_after(token) is not None


# A token of capital letters with a period after each, such as A.A.S., which a fix-up key or a tokenizer exception of spaCy's makes one token. The last period can be missing.
PERIOD_INITIALISM = re.compile(r"(?:[^\W\d_]\.){2,}|(?:[^\W\d_]\.)+[^\W\d_]")


# The Penn tags that select the row of another tag when no row has their own. A proper noun is spelled as the common noun when the lexicon has no proper-noun row. spaCy tags relative that as WDT, and no converter row has that tag: ReadLex tags it CJT, the conjunction, which c5-to-penn.tsv maps to IN.
TAG_FALLBACKS = {"NNP": "NN", "NNPS": "NNS", "WDT": "IN"}


class TaggedRow(NamedTuple):
    """The converter row a Penn tag selects (`Transliterator.row_for()`).

    - `row`: the row.
    - `match`: the tag of the row when a tagged row was selected: the token's own tag, or the tag it falls back to (`TAG_FALLBACKS`). It is `FALLBACK`, "0", when no tagged row was selected and the row is the word's last row, which holds every spelling of the word.
    """

    row: dict[str, str]
    match: str


class Pronunciation(NamedTuple):
    """The C5 part-of-speech tag and the IPA of one lexicon entry or pronunciation fix-up row (`Transliterator.pronunciations()`)."""

    pos: str
    ipa: str


class BeforeTo(NamedTuple):
    """How a word directly before “to” is written (`Transliterator.before_to()`).

    - `form`: True for the form before “to” (`BEFORE_TO`: hæs, juːst, səˈpəʊst), False for the word's usual spelling, and None when the words around it do not settle it, so that both are written and the piece is ambiguous.
    - `reason`: what decided, in words, as a decisions file writes it.
    """

    form: bool | None
    reason: str


class _Subject(NamedTuple):
    """The subject that stands directly before a verb: its first token, and its kind, which is “wh” for a relative or interrogative pronoun, “pronoun” for a personal pronoun, “proper” for a proper noun and “common” for any other noun."""

    first: Token
    kind: str


def _is_be(token: Token) -> bool:
    key = _key(token)
    return key in BE_FORMS or (
        token.tag_ in ("PRP", "WP", "DT", "EX") and key.endswith(BE_CLITICS)
    )


def _shown(token: Token | None) -> str:
    return f"“{token.text}”, tagged {token.tag_}" if token is not None else "nothing"


def _past_adverbs(token: Token, step: int) -> Token | None:
    """The first token before `token` (`step` -1) or after it (`step` 1) that is not an adverb."""
    found = neighbor(token, step)
    while found is not None and found.tag_ in ADVERB_TAGS:
        found = neighbor(found, step)
    return found


def _subject(verb: Token) -> _Subject | None:
    """The subject directly before `verb`, read from the tags alone, or None when the word before `verb` is not the end of one. Adverbs before the verb are passed over, and so is all, both or each after a pronoun (we both used to)."""
    last = _past_adverbs(verb, -1)
    if last is not None and _key(last) in QUANTIFIERS:
        last = _past_adverbs(last, -1)
    if last is None:
        return None
    if last.tag_ in ("WP", "WDT"):
        return _Subject(last, "wh")
    if last.tag_ in ("PRP", "EX", "DT"):
        return _Subject(last, "pronoun")
    if last.tag_ not in NOUN_TAGS:
        return None
    kind = "proper" if last.tag_ in PROPER_TAGS else "common"
    first = last
    while (before := neighbor(first, -1)) is not None:
        if before.tag_ in ("DT", "PRP$"):
            return _Subject(before, kind)
        # A pronoun before the noun is the subject, and the noun says who it is: we boys, you Sword-Worlders.
        if before.tag_ == "PRP" and _key(before) in ("we", "you"):
            return _Subject(before, "pronoun")
        if before.tag_ not in NOUN_PHRASE_TAGS:
            break
        first = before
    return _Subject(first, kind)


def _gap_before(subject: _Subject) -> Token | None:
    """The token before `subject` that can stand for the object of the subject's clause, or None: a noun, a relative or interrogative pronoun that no preposition governs, that when it does not follow a verb, as or than. In “the courses in which nobody has to work”, which is governed by in and is no object, and in “he said that he used to walk”, that follows a verb and is the conjunction."""
    before = neighbor(subject.first, -1)
    if before is None:
        return None
    governed = neighbor(before, -1)
    if _key(before) == "that":
        verb = governed is not None and governed.tag_.startswith(("VB", "MD"))
        return None if verb else before
    if before.tag_ in ("WP", "WDT", "WP$"):
        return before if governed is None or governed.tag_ != "IN" else None
    if before.tag_ in GAP_TAGS or _key(before) in GAP_WORDS:
        return before
    return None


def _be_before(subject: _Subject) -> Token | None:
    """The form of be directly before `subject`, as in a question (“are you supposed to”), or None."""
    before = neighbor(subject.first, -1)
    return before if before is not None and _is_be(before) else None


class _DotChoice(NamedTuple):
    """What the dots.tsv rows that apply to one token decide, and the rules that decided it: `yes` is whether it takes the namer dot, or None when the rows kept are `rules` rows, which give the token back to the namer-dot rules."""

    yes: bool | None
    rules: tuple[Rule, ...]


class _Context(NamedTuple):
    """The facts about the other tokens of a Doc that the lookup of one token uses.

    - `fixups`: the compiled fix-ups of the conversion, or None.
    - `kept`: the indices of the tokens kept in Latin letters.
    - `respelled`: the indices of the tokens a respelling or a reading applies to.
    - `readings`: the headword of each token a reading applies to, by index. The namer-dot rules look the token up by its headword.
    - `closing_quotes`: the indices of the ’ tokens that close a ‘ earlier in the Doc.
    - `dotted`: the dots.tsv decision of each token written in Quikscript that a dots row applies to, by index. `Transliterator._pieces()` adds each token's entry after writing the token, so it holds the tokens before the one being written, which are the ones the namer-dot rules read.
    - `rows`: the dots.tsv decision of every token of the Doc that a dots row applies to, by index, whether or not the token has been written yet. The epithet rule reads it for the words after a word, which `dotted` does not hold yet.
    """

    fixups: CompiledFixups | None
    kept: frozenset[int] = frozenset()
    respelled: frozenset[int] = frozenset()
    readings: Mapping[int, str] = MappingProxyType({})
    closing_quotes: frozenset[int] = frozenset()
    dotted: Mapping[int, _DotChoice] = MappingProxyType({})
    rows: Mapping[int, _DotChoice] = MappingProxyType({})


def _closing_quotes(doc: Doc) -> frozenset[int]:
    """The indices of the ’ tokens of `doc` that close a ‘ earlier in it: each ’ token closes the latest ‘ that no ’ has closed yet.

    The converter drops the apostrophe of a plural possessive (the boys’ toys), and spaCy also tags as a possessive the ’ that closes a quotation ending in s (‘the boys’ and left). A ’ that closes a quotation is a quotation mark, which is copied whatever its tag.

    In ‘the boys’ toys are here’, the ’ after boys closes the ‘ and is copied, so that possessive keeps its apostrophe, and the last ’ closes nothing and is copied as well. The converter does not parse the sentence, so it cannot tell which ’ closes the quotation. Copying a possessive apostrophe leaves one character that the Manual would drop, while dropping the ’ of a quotation would leave the quotation without its closing mark.
    """
    opened = 0
    closing: set[int] = set()
    for token in doc:
        if token.text in OPENING_QUOTES:
            opened += 1
        elif opened and _key(token) == "'":
            opened -= 1
            closing.add(token.i)
    return frozenset(closing)


class _Title(NamedTuple):
    """A title at one place of a Doc (docs/latin2qs.md, “Titles”): its first and last words, which are one token for a title of one word, and the titles.tsv rule that makes it a title, if one does."""

    first: Token
    last: Token
    rules: tuple[Rule, ...]


class _Epithet(NamedTuple):
    """An epithet (docs/latin2qs.md, “Epithets”): its first word, which takes the namer dot, the fix-up name that ends it, and that name's name rows."""

    first: Token
    name: Token
    rules: tuple[Rule, ...]


class _Choice(NamedTuple):
    """What the lookup decided for one token. `spelling` is None for a status whose spelling is copied from the input. `key` is set when the lookup used a key other than `_key(token)`. `fixups` are the fix-up rules that decided its spelling and key, and `dotted` the ones that decided its namer dot, which a dots.tsv row replaces."""

    status: Status
    spelling: str | None = None
    alternatives: tuple[str, ...] = ()
    dot: str = ""
    key: str | None = None
    fixups: tuple[Rule, ...] = ()
    dotted: tuple[Rule, ...] = ()


def _spelled(
    status: Status,
    spelling: str,
    *,
    dot: str = "",
    alternatives: tuple[str, ...] | None = None,
    key: str | None = None,
    fixups: tuple[Rule, ...] = (),
    dotted: tuple[Rule, ...] = (),
) -> _Choice:
    return _Choice(
        status,
        spelling,
        alternatives if alternatives is not None else (spelling,),
        dot,
        key,
        fixups,
        dotted,
    )


def _row(columns: Columns) -> dict[str, str]:
    """`columns` as a converter row, with the sparse columns left out where they are empty, as `converter()` writes them."""
    row = {SENIOR_COLUMN: columns.qs, "tag": FALLBACK}
    if columns.qs_junior:
        row[JUNIOR_COLUMN] = columns.qs_junior
    if columns.qs_x:
        row[X_COLUMN] = columns.qs_x
    return row


def _columns(row: Mapping[str, str]) -> Columns:
    """A converter row's three spelling columns, with the sparse ones empty where the row lacks them."""
    return Columns(
        row[SENIOR_COLUMN], row.get(JUNIOR_COLUMN, ""), row.get(X_COLUMN, "")
    )


def _full(columns: Columns) -> Columns:
    """`columns` with its empty Junior and X-letter columns filled from the Senior one, so that two spellings can be compared column by column."""
    return Columns(
        columns.qs, columns.qs_junior or columns.qs, columns.qs_x or columns.qs
    )


class _Lines:
    """Line numbers of offsets in a text, with lines as `str.splitlines()` divides them."""

    def __init__(self, text: str) -> None:
        self.starts = [0]
        for line in text.splitlines(keepends=True):
            self.starts.append(self.starts[-1] + len(line))

    def __call__(self, offset: int) -> int:
        return bisect_right(self.starts, offset)


def _analysis_char(c: str, collapse: bool) -> str:
    if c in ANALYSIS_CHARACTERS:
        return ANALYSIS_CHARACTERS[c]
    if c.isspace():
        # spaCy attaches a single U+0020 to the token before it and makes any other whitespace a token of its own, which would separate Dr. from the name after a no-break space.
        return " " if collapse or not c.isascii() else c
    # Format characters (word joiner, soft hyphen, zero width no-break space, direction marks) are invisible. Standard Ebooks puts word joiners beside dashes and ellipses, and spaCy would keep them in the word's token.
    if unicodedata.category(c) == "Cf":
        return ""
    return c


def _decoded(reference: str) -> str | None:
    if reference.startswith("#"):
        digits = reference[1:]
        try:
            codepoint = int(digits[1:], 16) if digits[:1] in "xX" else int(digits)
        except ValueError:
            return None
        if codepoint == 0 or codepoint > 0x10FFFF or 0xD800 <= codepoint <= 0xDFFF:
            return None
        return chr(codepoint)
    # A few HTML entities stand for more than one code point, such as &fjlig; for f and j. All of them go into the analysis copy.
    return html5.get(reference + ";") or None


class _Analysis:
    """The copy of one run that spaCy tokenizes, and the input each of its characters comes from.

    The run's input, from `start` to `end`, is divided into units in order. A unit is one character, one character reference, or one piece of markup. A unit adds its characters to the copy, which is one character for a character of the input, all the code points of a reference that stands for several (&fjlig;), and none for markup, dropped format characters and collapsed whitespace. `chars[u]` is what unit u adds. `index[k]` is the unit that character k of the copy comes from. `decoded` is the unit's text with references decoded, `kept` says whether the unit is inside an element kept in Latin, and `clause_end` whether it is inside an element whose abbreviation ends a clause (`MarkupRules.ends_clause`).
    """

    def __init__(self, source: str, start: int, *, collapse: bool) -> None:
        self.source = source
        self.start = start
        self.end = start
        self.collapse = collapse
        self.starts: list[int] = []
        self.ends: list[int] = []
        self.chars: list[str] = []
        self.decoded: list[str] = []
        self.markup: list[bool] = []
        self.kept: list[bool] = []
        self.clause_end: list[bool] = []
        self.index: list[int] = []

    @classmethod
    def identity(cls, text: str) -> _Analysis:
        analysis = cls(text, 0, collapse=False)
        size = len(text)
        analysis.starts = list(range(size))
        analysis.ends = list(range(1, size + 1))
        analysis.chars = list(text)
        analysis.decoded = list(text)
        analysis.markup = [False] * size
        analysis.kept = [False] * size
        analysis.clause_end = [False] * size
        analysis.index = list(range(size))
        analysis.end = size
        return analysis

    @property
    def text(self) -> str:
        return "".join(self.chars)

    def _add(
        self,
        start: int,
        end: int,
        char: str,
        decoded: str,
        *,
        markup: bool = False,
        kept: bool = False,
        clause_end: bool = False,
    ) -> None:
        self.index.extend(len(self.starts) for _ in char)
        self.starts.append(start)
        self.ends.append(end)
        self.chars.append(char)
        self.decoded.append(decoded)
        self.markup.append(markup)
        self.kept.append(kept)
        self.clause_end.append(clause_end)
        self.end = end

    def _collapsed(self, pending: str = "") -> bool:
        """Whether a space added now would follow a space or begin the copy. `pending` is what the current unit has added so far."""
        # A browser displays a run of whitespace in markup as one space, and the copy does the same, so spaCy makes no whitespace tokens for the newlines and tabs that indent markup.
        if not self.collapse:
            return False
        if pending:
            return pending.endswith(" ")
        return not self.index or self.chars[self.index[-1]].endswith(" ")

    def characters(
        self,
        start: int,
        end: int,
        *,
        kept: bool,
        references: bool,
        clause_end: bool = False,
    ) -> None:
        source = self.source
        i = start
        while i < end:
            if (
                references
                and source[i] == "&"
                and (match := REFERENCE.match(source, i, end))
                and (decoded := _decoded(match.group(1)))
            ):
                self._character(i, match.end(), decoded, kept, clause_end)
                i = match.end()
            else:
                self._character(i, i + 1, source[i], kept, clause_end)
                i += 1

    def _character(
        self, start: int, end: int, decoded: str, kept: bool, clause_end: bool
    ) -> None:
        chars = ""
        for c in decoded:
            char = _analysis_char(c, self.collapse)
            if char != " " or not self._collapsed(chars):
                chars += char
        self._add(start, end, chars, decoded, kept=kept, clause_end=clause_end)

    def add_markup(self, start: int, end: int, *, space: bool = False) -> None:
        char = " " if space and not self._collapsed() else ""
        self._add(start, end, char, char, markup=True)

    def latin(self, first: int, final: int) -> str:
        """The input of units `first` to `final`, with each parenthesis changed to the Manual's angled one."""
        return "".join(
            PARENTHESES[self.chars[u]]
            if self.chars[u] in PARENTHESES and not self.markup[u]
            else self.source[self.starts[u] : self.ends[u]]
            for u in range(first, final + 1)
        )


class _Item(NamedTuple):
    """One part of markup input: character data ("text"), a start tag ("start"), an end tag ("end"), the content of script or style ("raw"), or a comment, processing instruction, CDATA section or declaration ("other")."""

    kind: str
    start: int
    end: int
    name: str = ""
    attributes: Mapping[str, str] = NO_ATTRIBUTES
    closed: bool = False


def _declaration_end(text: str, i: int) -> int:
    # A doctype can hold quoted strings and an internal subset in brackets, either of which can contain >.
    quote = ""
    depth = 0
    for j in range(i + 2, len(text)):
        c = text[j]
        if quote:
            if c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif c == "[":
            depth += 1
        elif c == "]":
            depth = max(0, depth - 1)
        elif c == ">" and depth == 0:
            return j + 1
    return len(text)


def _markup_at(text: str, i: int) -> _Item | None:
    size = len(text)
    if text.startswith("<!--", i):
        close = text.find("-->", i + 4)
        return _Item("other", i, size if close < 0 else close + 3)
    if text.startswith("<![CDATA[", i):
        close = text.find("]]>", i + 9)
        return _Item("other", i, size if close < 0 else close + 3)
    if text.startswith("<!", i):
        return _Item("other", i, _declaration_end(text, i))
    if text.startswith("<?", i):
        close = text.find("?>", i + 2)
        if close >= 0:
            return _Item("other", i, close + 2)
        close = text.find(">", i + 2)
        return _Item("other", i, size if close < 0 else close + 1)
    if text.startswith("</", i):
        end_tag = END_TAG.match(text, i)
        if end_tag is None:
            return None
        return _Item("end", i, end_tag.end(), end_tag.group(1))
    name = TAG_NAME.match(text, i + 1)
    if name is None:
        return None
    attributes: dict[str, str] = {}
    j = name.end()
    quoted = False
    while (attribute := ATTRIBUTE.match(text, j)) and (attribute.group(1) or quoted):
        value = next((v for v in attribute.group(3, 4, 5) if v is not None), "")
        # HTML keeps the first of two attributes with one name. XML does not allow two.
        attributes.setdefault(attribute.group(2), html.unescape(value))
        quoted = attribute.group(3) is not None or attribute.group(4) is not None
        j = attribute.end()
    tag_close = TAG_CLOSE.match(text, j)
    if tag_close is None:
        return None
    return _Item(
        "start",
        i,
        tag_close.end(),
        name.group(),
        attributes,
        bool(tag_close.group(1)),
    )


def _scan(text: str) -> Iterator[_Item]:
    """Divide markup into items that cover it in order. A < that does not begin well-formed markup is character data, so malformed input is converted instead of refused."""
    i = 0
    data = 0
    size = len(text)
    while (i := text.find("<", i)) >= 0:
        item = _markup_at(text, i)
        if item is None:
            i += 1
            continue
        if data < i:
            yield _Item("text", data, i)
        yield item
        i = data = item.end
        name = item.name.lower()
        if item.kind == "start" and not item.closed and name in RAW_TEXT:
            end_tag = RAW_TEXT_END[name].search(text, i)
            stop = end_tag.start() if end_tag is not None else size
            if i < stop:
                yield _Item("raw", i, stop)
            i = data = stop
    if data < size:
        yield _Item("text", data, size)


def _append_verbatim(
    parts: list[Verbatim | _Analysis], source: str, start: int, end: int
) -> None:
    if start >= end:
        return
    previous = parts[-1] if parts else None
    if isinstance(previous, Verbatim):
        parts[-1] = Verbatim(previous.start, previous.source + source[start:end])
    else:
        parts.append(Verbatim(start, source[start:end]))


def _append_block(parts: list[Verbatim | _Analysis], block: _Analysis) -> None:
    if block.index:
        parts.append(block)
    else:
        _append_verbatim(parts, block.source, block.start, block.end)


def _markup_parts(text: str, rules: MarkupRules) -> list[Verbatim | _Analysis]:
    parts: list[Verbatim | _Analysis] = []
    block: _Analysis | None = None
    xml = XML_DECLARATION.match(text) is not None
    # Each open element: its lowercase name, whether its text is kept in Latin, whether its content is skipped, and whether it holds an abbreviation that ends a clause.
    stack: list[tuple[str, bool, bool, bool]] = []
    for item in _scan(text):
        kept, skipped, clause_end = stack[-1][1:] if stack else (False, False, False)
        name = item.name.lower()
        if skipped or item.kind == "raw":
            in_block = False
        elif item.kind == "text":
            in_block = True
        elif item.kind == "other":
            # A comment or processing instruction inside a paragraph does not end it.
            in_block = block is not None
        else:
            in_block = name in rules.inline
        if in_block:
            if block is None:
                block = _Analysis(text, item.start, collapse=True)
            if item.kind == "text":
                block.characters(
                    item.start,
                    item.end,
                    kept=kept,
                    references=True,
                    clause_end=clause_end,
                )
            else:
                block.add_markup(
                    item.start,
                    item.end,
                    space=item.kind == "start" and name == LINE_BREAK,
                )
        else:
            if block is not None:
                _append_block(parts, block)
                block = None
            _append_verbatim(parts, text, item.start, item.end)
        if item.kind == "start" and not item.closed and name not in VOID:
            attributes = item.attributes
            if not xml:
                lowered: dict[str, str] = {}
                for key, value in attributes.items():
                    lowered.setdefault(key.lower(), value)
                attributes = lowered
            decision = rules.keep_latin(item.name, attributes)
            stack.append(
                (
                    name,
                    kept if decision is None else decision,
                    skipped or name in rules.skip,
                    clause_end or rules.ends_clause(item.name, attributes),
                )
            )
        elif item.kind == "end":
            # An end tag closes the most recent open element with its name, and any elements left open inside it. An end tag with no open element is ignored.
            for depth in range(len(stack) - 1, -1, -1):
                if stack[depth][0] == name:
                    del stack[depth:]
                    break
    if block is not None:
        _append_block(parts, block)
    return parts


def _plain_parts(text: str) -> list[Verbatim | _Analysis]:
    parts: list[Verbatim | _Analysis] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        content = line.splitlines()[0]
        analysis = _Analysis(text, offset, collapse=False)
        analysis.characters(offset, offset + len(content), kept=False, references=False)
        parts.append(analysis)
        _append_verbatim(parts, text, offset + len(content), offset + len(line))
        offset += len(line)
    return parts


def _merge_split_units(doc: Doc, analysis: _Analysis) -> None:
    """Merge into one token the tokens that share a unit of the input, so that each piece covers whole units and the pieces' `source` joins back into the input.

    Only a character reference that stands for several code points can be shared. spaCy splits a few of them, which are a symbol and a combining mark: it tokenizes `a &nvlt; b` as a, <, U+20D2 and b, and `a&nrarrw;b` as a, ↝ and U+0338 joined to b.
    """
    groups: list[list[int]] = []
    for token in doc:
        if token.i and analysis.index[token.idx] == analysis.index[token.idx - 1]:
            groups[-1].append(token.i)
        else:
            groups.append([token.i])
    spans = [Span(doc, group[0], group[-1] + 1) for group in groups if len(group) > 1]
    if spans:
        with doc.retokenize() as retokenizer:
            for span in spans:
                retokenizer.merge(span)


WORD = re.compile(r"[^ ]+")
# A character that continues a word, as a phrase's pattern reads one (`qslex.fixups.phrase_pattern()`).
WORD_CHARACTER = re.compile(r"\w")


class _InPlace(NamedTuple):
    """How a token written in Quikscript is written in place of its input: the fields of its `Piece` with these names."""

    spelling: str
    alternatives: tuple[str, ...]
    markup: str
    replaced: str = ""
    words: tuple[PhraseWord, ...] = ()


def _in_place(
    analysis: _Analysis,
    token: Token,
    units: range,
    spelling: str,
    alternatives: tuple[str, ...],
) -> _InPlace:
    """A token written in Quikscript: its spelling, its alternatives, the markup moved after it, the input between its words that the spelling replaces (`Piece.replaced`), and for a phrase written word by word, its words (`Piece.words`).

    A token of one word is replaced whole, and any markup inside it is moved after it. A token of several words is a phrase that the lexicon or a fix-up spells as one entry, such as “a little”. It is written word by word when every alternative has one space-separated part for each word, no word but the last has markup inside it, and either it has one alternative or no markup lies between its words. Each part is then written in place of its word, the input between the words is copied, and only the last word's own markup is moved. Otherwise the phrase is replaced whole: all its markup is moved after it, and the rest of the input between its words is replaced by the spelling.
    """
    source = analysis.source

    def markup_of(span: Iterable[int]) -> str:
        return "".join(
            source[analysis.starts[u] : analysis.ends[u]]
            for u in span
            if analysis.markup[u]
        )

    words = [
        (
            analysis.index[token.idx + word.start()],
            analysis.index[token.idx + word.end() - 1],
        )
        for word in WORD.finditer(token.text)
    ]
    if len(words) < 2:
        return _InPlace(spelling, alternatives, markup_of(units))
    between = [range(words[k][1] + 1, words[k + 1][0]) for k in range(len(words) - 1)]
    marked_between = any(analysis.markup[u] for gap in between for u in gap)
    if (
        spelling == JOIN.join(alternatives)
        and all(len(a.split(" ")) == len(words) for a in alternatives)
        and not any(markup_of(range(first, final + 1)) for first, final in words[:-1])
        and (len(alternatives) == 1 or not marked_between)
    ):
        gaps = [
            source[analysis.ends[words[k][1]] : analysis.starts[words[k + 1][0]]]
            for k in range(len(words) - 1)
        ]
        written = tuple(
            "".join(
                part + gap for part, gap in zip(a.split(" "), [*gaps, ""], strict=True)
            )
            for a in alternatives
        )
        parts = [a.split(" ") for a in alternatives]
        phrase_words = tuple(
            PhraseWord(
                "".join(
                    analysis.decoded[u]
                    for u in range(first, final + 1)
                    if analysis.chars[u]
                ),
                tuple(part[k] for part in parts),
                gap,
            )
            for k, ((first, final), gap) in enumerate(
                zip(words, [*gaps, ""], strict=True)
            )
        )
        first, final = words[-1]
        return _InPlace(
            JOIN.join(written),
            written,
            markup_of(range(first, final + 1)),
            words=phrase_words,
        )
    replaced = "".join(
        source[analysis.starts[u] : analysis.ends[u]]
        for gap in between
        for u in gap
        if not analysis.markup[u]
    )
    return _InPlace(spelling, alternatives, markup_of(units), replaced)


class _WordFix(NamedTuple):
    """How a fix-up writes a word the lexicon lacks: the converter rows the word is spelled from, the key its piece records, and the rules that decide it."""

    rows: Rows
    key: str
    rules: tuple[Rule, ...]


class _Contextual(NamedTuple):
    """A respelling or reading rule, and what it writes where its phrase matches.

    - `rule`: the rule.
    - `pattern`: the pattern its phrase is found with, or None for an empty phrase.
    - `rows`: the converter rows the token is spelled from: for a respelling, one row with the spelling of the row its IPA chooses, and for a reading, the headword's rows.
    - `key`: the reading's headword, which the piece records as its key, or None for a respelling.
    - `rules`: the rules that decide the spelling: the rule, and the pronunciation rules of the row or the headword when a fix-up spells it.
    """

    rule: Rule
    pattern: re.Pattern[str] | None
    rows: Rows
    key: str | None
    rules: tuple[Rule, ...]


class _InContext(NamedTuple):
    """What the respellings or the reading that apply to one token decide: the rows the token is spelled from, the key its piece records (None to keep its own), and the rules that decided it."""

    rows: Rows
    key: str | None
    rules: tuple[Rule, ...]


class _Dot(NamedTuple):
    """A dots.tsv rule, the pattern its phrase is found with (None for an empty phrase), and whether the word takes the namer dot, or None for a `rules` row."""

    rule: Rule
    pattern: re.Pattern[str] | None
    yes: bool | None


class _Initial(NamedTuple):
    """An initials rule that applies at one token, and its spelling."""

    rule: Rule
    spelling: str


class CompiledFixups:
    """Fix-ups checked against one `Transliterator`'s lexicon, in the form its conversion methods take as `fixups`. `Transliterator.compile()` makes it.

    It has its own tables and phrase matcher and changes nothing in the transliterator, so a call without fix-ups returns the same output before and after a call with them. It can be used for any number of calls to the transliterator that compiled it. Passing it to another transliterator raises ValueError.

    - `fixups`: the rules it was compiled from.
    - `transliterator`: the transliterator it was compiled for.
    """

    def __init__(self, transliterator: Transliterator, fixups: Fixups) -> None:
        self.fixups = fixups
        self.transliterator = transliterator
        rows_of = transliterator.rows_of

        def stale(rule: Rule) -> None:
            if rule.word in rows_of:
                raise FixupError(
                    f"{rule}: the lexicon already spells {rule.word!r}, so remove the row"
                )

        pronounced: dict[str, tuple[Rule, ...]] = {}
        for rule in fixups.of_kind(Kind.PRONUNCIATION):
            stale(rule)
            pronounced[rule.word] = pronounced.get(rule.word, ()) + (rule,)

        def spelled_word(rule: Rule, word: str) -> tuple[Rows, tuple[Rule, ...]]:
            if word in rows_of:
                return rows_of[word], ()
            if word in pronounced:
                return fixups.pronunciation_rows[word], pronounced[word]
            raise FixupError(
                f"{rule}: neither the lexicon nor a pronunciation row spells {word!r}"
            )

        self._words: dict[str, _WordFix] = {
            word: _WordFix(fixups.pronunciation_rows[word], word, rules)
            for word, rules in pronounced.items()
        }
        for rule in fixups.of_kind(Kind.SPELLING):
            stale(rule)
            row = _row(fixups.spellings[rule])
            self._words[rule.word] = _WordFix([row], rule.word, (rule,))
        for rule in fixups.of_kind(Kind.ALIAS):
            stale(rule)
            headword = rule.fields["headword"]
            rows, rules = spelled_word(rule, headword)
            self._words[rule.word] = _WordFix(rows, headword, (rule, *rules))
        for rule in fixups.of_kind(Kind.CLITIC):
            stale(rule)
            rows, rules = spelled_word(rule, rule.fields["stem"])
            clitic = rule.fields["clitic"]
            attached = [
                {
                    column: _attached(value, clitic, transliterator)
                    if column != "tag"
                    else value
                    for column, value in row.items()
                }
                for row in rows
            ]
            self._words[rule.word] = _WordFix(attached, rule.word, (rule, *rules))

        # A pronunciation row's NP0 makes the word a name. It is looked up before names.tsv, so a names.tsv row for the same word decides nothing and is reported as unused.
        self._names: dict[str, tuple[Rule, ...]] = {
            word: proper
            for word, rules in pronounced.items()
            if (proper := tuple(r for r in rules if r.fields["pos"] == PROPER_NOUN))
        }
        for rule in fixups.of_kind(Kind.NAME):
            self._names.setdefault(rule.word, (rule,))

        self._titles: dict[str, Rule] = {}
        for rule in fixups.of_kind(Kind.TITLE):
            if rule.word in TITLES:
                raise FixupError(
                    f"{rule}: {rule.word!r} is already in TITLES in latin2qs.py, "
                    f"so remove the row"
                )
            self._titles[rule.word] = rule
        self._title_compounds = _compounds(self._titles)

        self._initials: dict[tuple[str, str], tuple[Rule, str]] = {
            (rule.fields["initial"], rule.word): (rule, fixups.spellings[rule].qs)
            for rule in fixups.of_kind(Kind.INITIAL)
        }

        self._contextual: list[_Contextual] = []
        for rule in fixups.of_kind(Kind.RESPELLING):
            self._contextual.append(
                self._respelling(rule, pronounced.get(rule.word, ()))
            )
        for rule in fixups.of_kind(Kind.READING):
            headword = rule.fields["headword"]
            rows, rules = spelled_word(rule, headword)
            self._contextual.append(
                _Contextual(rule, _pattern(rule), rows, headword, (rule, *rules))
            )

        self._dots: list[_Dot] = [
            _Dot(
                rule,
                dot_pattern(rule.phrase) if rule.phrase else None,
                DOT_VALUES[rule.fields["dot"]],
            )
            for rule in fixups.of_kind(Kind.DOT)
        ]
        # A `rules` row gives a word back to the namer-dot rules where a row of its own tier or an earlier one would decide it. With no such row it cancels nothing.
        decided = {
            (rule.word, rule.tier)
            for rule in (*fixups.rules, *fixups.overridden)
            if rule.kind is Kind.DOT and DOT_VALUES[rule.fields["dot"]] is not None
        }
        for dot in self._dots:
            if dot.yes is None and not any(
                word == dot.rule.word and tier <= dot.rule.tier
                for word, tier in decided
            ):
                raise FixupError(
                    f"{dot.rule}: no yes or no row for {dot.rule.word!r} is in "
                    f"this tier or an earlier one, so the row cancels nothing; "
                    f"remove it"
                )

        # A key that spaCy splits into several tokens, such as f.s., is merged into one token, as the lexicon's phrases are. Its capitalized forms are added too, because spaCy's tokenizer exceptions are case-sensitive: it keeps Ph.D. whole and splits ph.d. A word fix-up's key is merged wherever it occurs. A reading's key is merged only inside an occurrence of one of its phrases, so that the W and the period of “W. Longitude” are merged while those of the initial in “W. Scott” are not.
        self._phrases: frozenset[str] = frozenset()
        self._reading_phrases: dict[str, list[re.Pattern[str] | None]] = {}
        self._matcher: PhraseMatcher | None = None
        patterns: list[Doc] = []
        phrases: set[str] = set()
        nlp = transliterator.nlp

        def split_forms(key: str) -> list[Doc]:
            variants = sorted({key, key.capitalize(), key.title(), key.upper()})
            return [doc for v in variants if len(doc := nlp.make_doc(v)) > 1]

        for key in self._words:
            if split := split_forms(key):
                phrases.add(key)
                patterns.extend(split)
        for contextual in self._contextual:
            if contextual.rule.kind is not Kind.READING:
                continue
            key = contextual.rule.word
            if key in phrases:
                continue
            if key not in self._reading_phrases:
                if not (split := split_forms(key)):
                    continue
                self._reading_phrases[key] = []
                patterns.extend(split)
            self._reading_phrases[key].append(contextual.pattern)
        if patterns:
            self._phrases = frozenset(phrases)
            self._matcher = PhraseMatcher(nlp.vocab, attr="LOWER")
            self._matcher.add("fixups", patterns)

    def _respelling(self, rule: Rule, pronunciations: tuple[Rule, ...]) -> _Contextual:
        word, ipa, pos = rule.word, rule.fields["ipa"], rule.fields["pos"]
        # The form of a word before “to” has no lexicon row, and a respelling names it by its IPA: juːst for used, hæs for has.
        if BEFORE_TO_IPA.get(word) == ipa:
            if pos:
                raise FixupError(
                    f"{rule}: the IPA {ipa!r} is the form of {word!r} before “to”, "
                    f"which has one spelling; leave pos empty"
                )
            row = _row(Columns(BEFORE_TO[word]))
            return _Contextual(rule, _pattern(rule), [row], None, (rule,))
        # The spellings of the word's rows with this IPA, by C5 tag: the lexicon's rows, and the word's pronunciation rows.
        by_pos: dict[str, set[Columns]] = {
            tag: set(columns)
            for tag, columns in self.transliterator._columns_by_ipa.get(
                (word, ipa), {}
            ).items()
        }
        decided = tuple(r for r in pronunciations if r.fields["ipa"] == ipa)
        for r in decided:
            by_pos.setdefault(r.fields["pos"], set()).add(self.fixups.spellings[r])
        if not by_pos:
            known = sorted(
                {i for (w, i) in self.transliterator._columns_by_ipa if w == word}
                | {r.fields["ipa"] for r in pronunciations}
                | ({BEFORE_TO_IPA[word]} if word in BEFORE_TO_IPA else set())
            )
            if not known:
                raise FixupError(
                    f"{rule}: neither the lexicon nor a pronunciation row spells {word!r}"
                )
            raise FixupError(
                f"{rule}: no row for {word!r} has the IPA {ipa!r}; its rows have {known}"
            )
        every = set().union(*by_pos.values())
        if not pos:
            found = every
            if len(found) > 1:
                raise FixupError(
                    f"{rule}: the rows for {word!r} with the IPA {ipa!r} are spelled "
                    f"{len(found)} ways, so the IPA does not choose one; give the "
                    f"row's C5 tag in pos, which is one of {sorted(by_pos)}"
                )
        elif pos not in by_pos:
            raise FixupError(
                f"{rule}: no row for {word!r} with the IPA {ipa!r} has the pos "
                f"{pos!r}; those rows have {sorted(by_pos)}"
            )
        elif len(every) == 1:
            raise FixupError(
                f"{rule}: the rows for {word!r} with the IPA {ipa!r} have one "
                f"spelling, so the IPA chooses the row; leave pos empty"
            )
        else:
            found = by_pos[pos]
            decided = tuple(r for r in decided if r.fields["pos"] == pos)
            if len(found) > 1:
                raise FixupError(
                    f"{rule}: the rows for {word!r} with the IPA {ipa!r} and the "
                    f"pos {pos!r} are spelled {len(found)} ways, so they do not "
                    f"choose one"
                )
        (columns,) = found
        return _Contextual(
            rule, _pattern(rule), [_row(columns)], None, (rule, *decided)
        )

    def unused(self, used: Iterable[Rule]) -> list[Rule]:
        """`self.fixups.unused(used)`: the rules in effect that are not in `used`."""
        return self.fixups.unused(used)

    def _phrase_spans(self, doc: Doc) -> list[Span]:
        """The spans of `doc` that are a fix-up key spaCy splits, spaced as the key is spaced. A reading's key is included only where it lies inside an occurrence of one of the reading's phrases, or everywhere for a reading with an empty phrase."""
        if self._matcher is None:
            return []
        spans = []
        for match_id, start, end in self._matcher(doc):
            span = Span(doc, start, end, label=match_id)
            key = span.text.lower()
            readings = self._reading_phrases.get(key, ())
            if key in self._phrases or any(
                pattern is None
                or _inside(span.start_char, span.end_char, pattern, doc.text)
                for pattern in readings
            ):
                spans.append(span)
        return spans

    def _contextual_at(self, doc: Doc) -> dict[int, list[_Contextual]]:
        """The respellings and readings that apply to each token of `doc`, by token index. `_chosen()` decides between them."""
        return _applying(doc, self._contextual)

    def _reached(self, doc: Doc) -> frozenset[int]:
        """The indices of the tokens of `doc`, before any phrase is merged, that a respelling or a reading with a phrase applies to as a whole word: no letter, digit or underscore is directly before or after the token, so the do of don't is not one. `Transliterator.adjusted()` does not merge a lexicon phrase that has such a token."""
        phrased = [entry for entry in self._contextual if entry.pattern is not None]
        text = doc.text
        whole: set[int] = set()
        for i in _applying(doc, phrased):
            start = doc[i].idx
            end = start + len(doc[i].text)
            before, after = text[start - 1 : start], text[end : end + 1]
            if not (WORD_CHARACTER.match(before) or WORD_CHARACTER.match(after)):
                whole.add(i)
        return frozenset(whole)

    def _dots_at(self, doc: Doc) -> dict[int, list[_Dot]]:
        """The dots.tsv rows that apply to each token of `doc`, by token index. `_dot_chosen()` decides between them.

        A phrase is matched in the case the row writes it in (`qslex.fixups.dot_pattern()`), so the row for Old in “Old Ones” does not apply in “Old ones and young ones alike”. A `yes` row applies only to a capitalized token, because a lowercase word never begins a name.
        """
        found = _applying(doc, self._dots)
        applying: dict[int, list[_Dot]] = {}
        for i, dots in found.items():
            capitalized = doc[i].text[:1].isupper()
            if kept := [dot for dot in dots if capitalized or dot.yes is not True]:
                applying[i] = kept
        return applying

    def _initial(self, token: Token, ctx: _Context) -> _Initial | None:
        """The initials rule that writes `token`: `token` is the rule's capital letter, the next token is a period, and the token after that has the rule's name as its key. spaCy splits the period from a single capital letter, as in H. Beam Piper.

        No rule writes a token that is kept in Latin letters or that a respelling or a reading applies to, because those are decided before the initials rules (docs/fixups.md, “Where fix-ups apply”).
        """
        if not self._initials or token.i in ctx.kept or token.i in ctx.respelled:
            return None
        # A letter joined to the next by a period alone is a letter of an initialism (H.P.), which no row writes.
        if len(token.text) != 1 or _in_initialism(token):
            return None
        period, name = neighbor(token, 1), neighbor(token, 2)
        if period is None or period.text != "." or name is None:
            return None
        found = self._initials.get((token.text, _key(name)))
        if found is None:
            return None
        return _Initial(*found)

    def _initial_before(self, token: Token, ctx: _Context) -> Rule | None:
        """The initials rule whose name is `token`: the rule that writes the initial two words before it, before the period. None also when a dots.tsv row gives that initial no dot, because such a row says the initial is not part of a name."""
        initial = neighbor(token, -2)
        found = self._initial(initial, ctx) if initial is not None else None
        if found is None:
            return None
        chosen = ctx.dotted.get(initial.i) if initial is not None else None
        if chosen is not None and not chosen.yes:
            return None
        return found.rule


def _pattern(rule: Rule) -> re.Pattern[str] | None:
    """The pattern a respelling's, reading's or dot's phrase is found with, or None for an empty phrase."""
    return phrase_pattern(rule.phrase) if rule.phrase else None


def _inside(start: int, end: int, pattern: re.Pattern[str], text: str) -> bool:
    """Whether the characters from `start` to `end` of `text` lie inside a match of `pattern`, counting matches that overlap."""
    return any(
        match.start() <= start and end <= match.end()
        for match in _overlapping(pattern, text)
    )


def _applying[T: _Contextual | _Dot](
    doc: Doc, entries: Iterable[T]
) -> dict[int, list[T]]:
    """The entries that apply to each token of `doc`, by token index, in the order of `entries`.

    An entry with a phrase applies to each token whose key is its rule's word and which lies inside a match of the phrase in `doc.text`. One with an empty phrase applies to every token whose key is its word.
    """
    by_key: dict[str, list[Token]] = {}
    for token in doc:
        by_key.setdefault(_key(token), []).append(token)
    applying: dict[int, list[T]] = {}
    matches: dict[str, list[re.Match[str]]] = {}
    for entry in entries:
        tokens = by_key.get(entry.rule.word)
        if not tokens:
            continue
        pattern = entry.pattern
        if pattern is None:
            inside = tokens
        else:
            if pattern.pattern not in matches:
                matches[pattern.pattern] = list(_overlapping(pattern, doc.text))
            found = matches[pattern.pattern]
            inside = [
                token
                for token in tokens
                if any(
                    match.start() <= token.idx
                    and token.idx + len(token.text) <= match.end()
                    for match in found
                )
            ]
        for token in inside:
            applying.setdefault(token.i, []).append(entry)
    return applying


def _overlapping(pattern: re.Pattern[str], text: str) -> Iterator[re.Match[str]]:
    """Every match of `pattern` in `text`, including matches that overlap. `finditer()` resumes after the end of each match, so in “Wind and wind and wind” it would find the phrase “wind and wind” at the first wind and miss it at the second."""
    position = 0
    while (match := pattern.search(text, position)) is not None:
        yield match
        position = match.start() + 1


def _attached(spelling: str, clitic: str, transliterator: Transliterator) -> str:
    """`spelling`, which can be alternatives joined with ⬌, with `clitic`'s letters after each alternative. The apostrophe is put back later, when the word is looked up, as it is for a lexicon word with a clitic."""
    if clitic == "'s":
        return JOIN.join(a + _s_suffix(a[-1]) for a in spelling.split(JOIN))
    letters = (
        transliterator.contraction_end[clitic]
        if clitic == "n't"
        else CLITIC_LETTERS[clitic]
    )
    return JOIN.join(a + letters for a in spelling.split(JOIN))


def _token_excerpt(token: Token) -> str:
    text = token.doc.text
    start, end = token.idx, token.idx + len(token.text)
    return excerpt(text[:start], token.text, text[end:])


def _chosen(token: Token, found: list[_Contextual]) -> _InContext:
    """What the respellings and readings that apply to `token` decide, and the rules that decided it. The rules from the latest tier are kept, and of those, the ones with a phrase are kept if there are any. Raises FixupError when the rules kept are a respelling and a reading, readings with different headwords, or respellings that choose different spellings."""
    latest = max(r.rule.tier for r in found)
    kept = [r for r in found if r.rule.tier == latest]
    kept = [r for r in kept if r.pattern is not None] or kept
    first = kept[0]
    for other in kept[1:]:
        if other.rule.kind is not first.rule.kind:
            problem = "and a respelling and a reading cannot both decide one word"
        elif other.key != first.key:
            problem = "and read it as different words"
        elif other.rows != first.rows:
            problem = "and choose different rows"
        else:
            continue
        raise FixupError(
            f"{first.rule} and {other.rule} both apply to “{token.text}” in "
            f"“{_token_excerpt(token)}” {problem}"
        )
    return _InContext(
        first.rows, first.key, tuple(rule for r in kept for rule in r.rules)
    )


def _dot_chosen(token: Token, found: list[_Dot]) -> _DotChoice:
    """What the dots.tsv rows that apply to `token` decide, and the rules that decided it. The rules from the latest tier are kept, and of those, the ones with the longest phrase, so that a row for a longer phrase decides a word inside it: Old in “Great Old Ones” is decided by a row for that phrase and not by one for “Old Ones”. An empty phrase is the shortest. When the rules kept are `rules` rows, the choice's `yes` is None, and the namer-dot rules decide the token as if no row applied. Raises FixupError when the rules kept disagree."""
    latest = max(d.rule.tier for d in found)
    kept = [d for d in found if d.rule.tier == latest]
    longest = max(len(d.rule.phrase) for d in kept)
    kept = [d for d in kept if len(d.rule.phrase) == longest]
    first = kept[0]
    for other in kept[1:]:
        if other.yes != first.yes:
            raise FixupError(
                f"{first.rule} and {other.rule} both apply to “{token.text}” in "
                f"“{_token_excerpt(token)}” and disagree about its namer dot"
            )
    return _DotChoice(first.yes, tuple(d.rule for d in kept))


class Transliterator:
    """The spaCy pipeline and the lookup tables, loaded once and reused.

    The converter table (Latin word to tagged spellings) is rebuilt here from the lexicon JSON instead of being read from a file of its own. It contains nothing the lexicon JSON does not. Its Penn tags are the lexicon’s C5 tags mapped through `c5-to-penn.tsv`, which this module also uses to tag the contractions. A separate file would duplicate that data. Building the table at startup takes a fraction of a second.
    """

    def __init__(self, lexicon: Path | None = None) -> None:
        lexicon = lexicon if lexicon is not None else repo_root() / "lexicon"
        lexicon_json = json.loads((lexicon / LEXICON_JSON).read_text(encoding="utf-8"))
        penn = load_penn()
        entries = [
            entry for group in lexicon_json["entries"].values() for entry in group
        ]
        self.rows_of: dict[str, Rows] = converter(
            (
                (
                    entry["Latn"],
                    entry["pos"],
                    entry["qs"],
                    entry.get("qs_junior", ""),
                    entry.get("qs_x", ""),
                )
                for entry in entries
            ),
            penn,
        )
        # The spellings of each lowercase word and IPA, by C5 tag, which a fix-up respelling chooses a row by.
        self._columns_by_ipa: dict[tuple[str, str], dict[str, set[Columns]]] = {}
        for entry in entries:
            self._columns_by_ipa.setdefault(
                (entry["Latn"].lower(), entry["ipa"]), {}
            ).setdefault(entry["pos"], set()).add(
                Columns(entry["qs"], entry.get("qs_junior", ""), entry.get("qs_x", ""))
            )
        # The C5 tag, IPA and spelling of each lexicon entry, by lowercase word, which `pronunciations()` describes a spelling with.
        self._entries_of: dict[str, list[tuple[str, str, Columns]]] = {}
        for entry in entries:
            self._entries_of.setdefault(entry["Latn"].lower(), []).append(
                (
                    entry["pos"],
                    entry["ipa"],
                    Columns(
                        entry["qs"], entry.get("qs_junior", ""), entry.get("qs_x", "")
                    ),
                )
            )
        # The words the lexicon has with a part of speech other than proper noun. A fix-up name that is one of them, such as God, can end an epithet (`_epithet()`).
        self.common_words: frozenset[str] = frozenset(
            entry["Latn"].lower() for entry in entries if entry["pos"] != PROPER_NOUN
        )
        # The words the lexicon has as an adjective. A title that is one of them, as major is, can be the adjective before a place (`_title_name()`).
        self.adjectives: frozenset[str] = frozenset(
            entry["Latn"].lower() for entry in entries if entry["pos"].startswith("AJ")
        )
        self.phrases: frozenset[str] = frozenset(lexicon_json["phrases"])
        # The phrases that are merged into one token: all but those whose words are written the same way apart (`_composes_by_ipa()`).
        spellings: dict[str, list[set[Columns]]] = {}
        for (word, _), by_pos in self._columns_by_ipa.items():
            spellings.setdefault(word, []).append(
                {_full(c) for found in by_pos.values() for c in found}
            )
        self.merged_phrases: frozenset[str] = frozenset(
            phrase
            for phrase in self.phrases
            if not self._composes_by_ipa(phrase, spellings)
        )

        self.contraction_words: dict[tuple[str, str], str] = {}
        self.contraction_end: dict[str, str] = dict(CONTRACTION_END)
        for entry in load_contractions():
            if not entry.transliterated:
                continue
            spelling = _contraction_qs(entry.contraction)
            if entry.kind == "clitic":
                self.contraction_end[entry.word] = spelling
            else:
                tag = penn[entry.pos].penn if entry.pos else ""
                self.contraction_words[(entry.word, tag)] = spelling

        self.letter_spellings: dict[str, str] = {
            letter: self._letter_row(letter)
            for letter in "abcdefghijklmnopqrstuvwxyz"
            if letter in self.rows_of
        }

        self._title_compounds = _compounds(TITLES)

        self.nlp = pipeline()

        self.phrase_matcher = PhraseMatcher(self.nlp.vocab, attr="LOWER")
        self.phrase_matcher.add(
            "phrases",
            [self.nlp.make_doc(phrase) for phrase in sorted(self.merged_phrases)],
        )

    def _composes_by_ipa(
        self, phrase: str, spellings: Mapping[str, list[set[Columns]]]
    ) -> bool:
        """Whether `phrase` is a lexicon phrase of several words whose words are written the same way apart, except for a choice between rows of one word that have one IPA. Such a phrase is not merged. `spellings` gives, for each lexicon word, the spellings of its rows, grouped by IPA. docs/latin2qs.md gives the conditions under “Lexicon phrases”.

        The build lists a phrase when its spelling is not its words' fallback spellings joined, and the fallback of a word with two spellings is both of them, so a phrase with such a word is always listed. The lexicon spells a phrase from the phrase's IPA. Where a word's rows differ in IPA, the phrase's IPA is that of one row (the lead of lead singer), and merging the phrase keeps that row's spelling. Where two rows share one IPA, as the two spellings of that /ðæt/ do, the phrase's IPA fits both, and the word's own tag has to choose. Merging the phrase would write the spelling the lexicon gave it, which for “so that” is the demonstrative's.
        """
        words = phrase.split(" ")
        rows = self.rows_of.get(phrase)
        if len(words) < 2 or rows is None or len(rows) != 1:
            return False
        parts = [column.split(" ") for column in _full(_columns(rows[0]))]
        if any(len(column) != len(words) for column in parts):
            return False
        undecided = False
        for k, word in enumerate(words):
            part = Columns(*(column[k] for column in parts))
            groups = spellings.get(word)
            if groups is None:
                return False
            same = [group for group in groups if part in group]
            if not same or len(same) != len(groups):
                return False
            undecided = undecided or any(len(group) > 1 for group in same)
        return undecided

    def _letter_row(self, letter: str) -> str:
        rows = self.rows_of[letter]
        for row in rows:
            if row["tag"] == "SYM":
                return row["qs"]
        return rows[-1]["qs"]

    def compile(self, fixups: Fixups) -> CompiledFixups:
        """`fixups` checked against this transliterator's lexicon, in the form `transliteration()` and the other conversion methods take as `fixups`.

        Raises FixupError, naming the row's file and line, when a pronunciation, alias, spelling or clitic row is for a word the lexicon already spells; when an alias's or a reading's headword or a clitic's stem is spelled by neither the lexicon nor a pronunciation row; when a respelling's IPA matches no row of its word, or matches rows that are spelled differently and the row gives no pos; when a respelling's pos is the tag of no row with its IPA, or is given where the IPA alone chooses the row; when a title row is for a word or a compound title that `TITLES` already has; and when a `rules` dots row has no yes or no row for its word in its own tier or an earlier one to cancel.
        """
        return CompiledFixups(self, fixups)

    def tokenize(self, text: str, fixups: CompiledFixups | None = None) -> Doc:
        """`text` tokenized and tagged by spaCy, with the lexicon's phrases in `merged_phrases` merged into single tokens and the named entities adjusted for the namer dot. A fix-up key that spaCy splits into several tokens is merged too. `text` is tokenized as given: the substitutions of the analysis copy are made by `transliteration()`, not here."""
        self._check(fixups)
        self._allow(len(text))
        return self.adjusted(self.nlp(text), fixups)

    def _allow(self, length: int) -> None:
        # spaCy refuses a text longer than nlp.max_length (error E088). The limit is there for the memory that the parser and the entity recognizer use on one long Doc, not because a longer text is tokenized or tagged differently, so it is raised to the length of the text at hand and a long block is converted instead of refused. The parser is excluded from this pipeline, but the entity recognizer is not: with en_core_web_sm 3.8, a Doc of 1.2 million characters used about 4.5 GB of memory at its peak, and one of 100,000 characters about 0.5 GB.
        if length > self.nlp.max_length:
            self.nlp.max_length = length

    def _check(self, fixups: CompiledFixups | None) -> None:
        if fixups is not None and fixups.transliterator is not self:
            raise ValueError("these fix-ups were compiled for another Transliterator")

    def adjusted(self, doc: Doc, fixups: CompiledFixups | None = None) -> Doc:
        """`doc`, changed in place as `tokenize()` and `transliteration()` change each Doc before its pieces are written: the lexicon's phrases in `merged_phrases` and the fix-up keys that spaCy splits are merged into single tokens, and the named entities are adjusted for the namer dot, so that a PERSON entity takes in the title before it and an entity of a kind that takes the dot leaves out a leading “the”.

        `tokenize()` calls it, so a Doc from there needs no second call. It is public for a caller that gives a Doc other named entities, such as another model's, with `Doc.set_ents()`, and has to adjust them before `pieces()` reads them. A token that is already merged is not matched again.
        """
        # PhraseMatcher compares tokens and ignores the whitespace between them, so it would match do n't as don't. A match is merged only when it is spaced as the phrase list spaces it.
        spans = [
            Span(doc, start, end, label=match_id)
            for match_id, start, end in self.phrase_matcher(doc)
            if doc[start:end].text.lower() in self.merged_phrases
        ]
        if fixups is not None:
            if spans:
                # A respelling or a reading with a phrase names one word in one place. Where it applies to a word of a lexicon phrase, the phrase is left as separate words there, so the rule reaches its word.
                reached = fixups._reached(doc)
                spans = [
                    span
                    for span in spans
                    if not any(token.i in reached for token in span)
                ]
            spans.extend(fixups._phrase_spans(doc))
        with doc.retokenize() as retokenizer:
            for span in filter_spans(spans):
                retokenizer.merge(span)

        new_ents: list[Span] = []
        for ent in doc.ents:
            if ent.label_ == "PERSON" and ent.start != 0:
                title = neighbor(doc[ent.start], -1)
                if title is not None and title.lower_ in TITLES:
                    new_ents.append(Span(doc, title.i, ent.end, label=ent.label))
                else:
                    new_ents.append(ent)
            elif ent.label_ in NAMER_DOT_ENTS:
                if doc[ent.start].lower_ == "the":
                    new_ents.append(Span(doc, ent.start + 1, ent.end, label=ent.label))
                else:
                    new_ents.append(ent)
            else:
                new_ents.append(ent)
        doc.ents = tuple(filter_spans(new_ents))
        return doc

    def rows(self, key: str, fixups: CompiledFixups | None = None) -> Rows | None:
        """The converter rows the word with the lookup key `key` is spelled from: the lexicon's, or else, with `fixups`, those of a word fix-up for it, which are a pronunciation's rows, a spelling's one row, an alias's headword's rows, or a clitic's stem's rows with the clitic attached. None when neither spells the word. The last row is the fallback row, whose tag is `0`."""
        rows = self.rows_of.get(key)
        if rows is None and fixups is not None:
            self._check(fixups)
            fixed = fixups._words.get(key)
            if fixed is not None:
                rows = fixed.rows
        return rows

    def row_for(self, rows: Rows, tag: str) -> TaggedRow:
        """The row of `rows` that the Penn tag `tag` selects, and how the tag reached it: the first row with that tag, or with the tag that `tag` falls back to (`TAG_FALLBACKS`), and otherwise the last row, which is the fallback row for every tag."""
        for row in rows:
            if row["tag"] == tag:
                return TaggedRow(row, tag)
            if TAG_FALLBACKS.get(tag) == row["tag"]:
                return TaggedRow(row, row["tag"])
        return TaggedRow(rows[-1], FALLBACK)

    def pronunciations(
        self,
        key: str,
        spelling: str,
        options: Options,
        fixups: CompiledFixups | None = None,
    ) -> tuple[Pronunciation, ...]:
        """The C5 tag and IPA of each row that spells the word with the lookup key `key` as `spelling` under `options`, sorted and without repeats: the lexicon's entries, and with `fixups` the word's pronunciation rows. `spelling` is compared without the ’ that the converter puts back into a contraction. Empty for a spelling that no row has, such as a §III contraction or a form before “to”.

        Two rows of a word can have one IPA and different spellings, as those of that do, and then the C5 tag is what a respelling's `pos` column names (docs/fixups.md).
        """
        plain = spelling.replace(APOSTROPHE, "")
        found = {
            Pronunciation(pos, ipa)
            for pos, ipa, columns in self._entries_of.get(key, ())
            if self.row_spelling(_row(columns), options) == plain
        }
        if fixups is not None:
            self._check(fixups)
            for rule in fixups.fixups.of_kind(Kind.PRONUNCIATION):
                columns = fixups.fixups.spellings[rule]
                if (
                    rule.word == key
                    and self.row_spelling(_row(columns), options) == plain
                ):
                    found.add(Pronunciation(rule.fields["pos"], rule.fields["ipa"]))
        return tuple(sorted(found))

    def row_spelling(self, row: Mapping[str, str], options: Options) -> str:
        # No row has both qs_x and qs_junior. An X-letter needs an x in the word, and no word with a junior spelling has one. So the order of these two checks does not matter.
        if options.x_letters and (x_letter := row.get(X_COLUMN)):
            return x_letter
        if options.junior and (junior := row.get(JUNIOR_COLUMN)):
            return junior
        return row[SENIOR_COLUMN]

    def _fallback_spelling(
        self, word: str, options: Options, ctx: _Context
    ) -> tuple[str, tuple[Rule, ...]] | None:
        """The spelling of `word` as the root of an affix construction, and the fix-up rules it comes from: none for a lexicon root, and the word fix-up's rules for a root only the fix-ups spell. None when neither spells `word`."""
        rows = self.rows_of.get(word)
        rules: tuple[Rule, ...] = ()
        if rows is None and ctx.fixups is not None:
            fixed = ctx.fixups._words.get(word)
            if fixed is not None:
                rows, rules = fixed.rows, fixed.rules
        if rows is None:
            return None
        return self.row_spelling(rows[-1], options), rules

    def _dot(
        self, token: Token, spelling: str, ctx: _Context
    ) -> tuple[str, tuple[Rule, ...]]:
        """The namer dot for a word written in Quikscript, and the fix-up rules that decided it. docs/latin2qs.md gives the rules under “The namer dot”. A dots.tsv row that applies to the word replaces this decision (`_pieces()`).

        A word takes the dot when it begins a name and does not continue the name before it. The rules returned are the fix-up rules without which the word's dot would be different: for a word that takes the dot, the rules that made it begin a name, and for a word that begins a name but takes no dot, the rules that made it continue the name before it. A word that does not begin a name takes no dot whatever fix-ups there are, so no rule is returned for it.

        Each predicate below returns None when it is false, and the fix-up rules that made it true otherwise, so an empty tuple means it is true without any fix-up. The words before and after the word are found with `neighbor()`, which skips whitespace tokens. A word a reading writes is looked up by its headword, and `spelling` is the headword's spelling.
        """
        fixups = ctx.fixups
        marked = bool(token.text[:1].isupper()) and (
            self.starts_entity(token) or self._is_initialism(token, spelling, ctx)
        )
        begins = () if marked else self._starts_name(token, ctx)
        if begins is None:
            return "", ()
        if fixups is not None and (initial := fixups._initial_before(token, ctx)):
            return "", (initial,)
        before = neighbor(token, -1)
        if before is None:
            return NAMER_DOT, begins
        # A word that a dots.tsv row gives the dot begins a name, and a word that begins a name directly after it continues that name, even when spaCy marks it as the start of an entity of its own.
        if (chosen := ctx.dotted.get(before.i)) is not None and chosen.yes:
            return "", chosen.rules
        if (titled := self._after_title(token, before, marked, ctx)) is not None:
            return "", titled
        if (joined := self._joined(before, ctx)) is not None:
            return "", joined
        if not marked and (in_name := self._in_name(before, ctx)) is not None:
            # A title before a name begins a name of its own after a word that ends the name before it: the Dr. of “At Princeton Dr. Tobey lectured”.
            own = self._title_of(token, ctx)
            opens = (
                own is not None
                and own.first.i == token.i
                and self._title_name(own, ctx) is not None
            )
            if not (opens and self._ends_name(before, ctx)):
                return "", in_name
        if (epithet := self._epithet_of(token, ctx)) is not None and (
            epithet.first.i != token.i
        ):
            # The epithet's first word has the dot. Without the name row that makes the epithet, its name would take the dot only if it is marked, and any other word of it that begins a name would take one.
            named = epithet.name.i == token.i
            return "", () if named and not marked else epithet.rules
        return NAMER_DOT, begins

    def _lookup(self, token: Token, ctx: _Context) -> str:
        """The key the namer-dot rules look `token` up by: the headword of a reading that writes it, or else the key it is spelled by, which is its own key, or its own key with the accents folded when neither the lexicon nor a word fix-up spells it as written (`_word_piece()`). So a word that takes a row's spelling through folding takes the row's name role too: with an NP0 row for celeste, Céleste is a name as Celeste is."""
        if headword := ctx.readings.get(token.i):
            return headword
        key = _key(token)
        if key.isascii() or key in self.rows_of:
            return key
        if ctx.fixups is not None and key in ctx.fixups._words:
            return key
        return fold_accents(key)

    def _dotted_no(self, token: Token, ctx: _Context) -> bool:
        """Whether a dots.tsv row gives `token` no dot, which also means that it is not part of a name for the word after it."""
        chosen = ctx.dotted.get(token.i)
        return chosen is not None and not chosen.yes

    def _title_word(self, token: Token, word: str, ctx: _Context) -> bool:
        """Whether `token` can be the word `word` of a title: it is capitalized, `word` is the key it is looked up by, and no dots.tsv row gives it no dot."""
        return (
            token.text[:1].isupper()
            and self._lookup(token, ctx) == word
            and not self._dotted_no(token, ctx)
        )

    def _title_of(self, token: Token, ctx: _Context) -> _Title | None:
        """The title that `token` is a word of: a capitalized word in `TITLES` or in a titles.tsv fix-up, or a run of capitalized words, each directly after the one before, that are the words of a compound title in either. The longest compound title that has `token` among its words is taken, and of two of one length the one that begins first. A word of a compound title is not also a title on its own."""
        if not token.text[:1].isupper() or self._dotted_no(token, ctx):
            return None
        key = self._lookup(token, ctx)
        fixups = ctx.fixups
        candidates: list[tuple[tuple[tuple[str, ...], int], tuple[Rule, ...]]] = [
            (compound, ()) for compound in self._title_compounds.get(key, ())
        ]
        if fixups is not None:
            candidates += [
                (compound, (fixups._titles[" ".join(compound[0])],))
                for compound in fixups._title_compounds.get(key, ())
            ]
        found: _Title | None = None
        size = 0
        for (words, position), rules in candidates:
            tokens: list[Token] = []
            for k, word in enumerate(words):
                other = neighbor(token, k - position) if k != position else token
                if other is None or not self._title_word(other, word, ctx):
                    break
                tokens.append(other)
            else:
                if (
                    found is None
                    or len(words) > size
                    or (len(words) == size and tokens[0].i < found.first.i)
                ):
                    found, size = _Title(tokens[0], tokens[-1], rules), len(words)
        if found is not None:
            return found
        if key in TITLES:
            return _Title(token, token, ())
        if fixups is not None and (rule := fixups._titles.get(key)):
            return _Title(token, token, (rule,))
        return None

    def _title_name(self, title: _Title, ctx: _Context) -> tuple[Rule, ...] | None:
        """Whether the title `title` is before a name: the word after its last word is a name (`_name_like()`), and the title is not an adjective before a place, as the Major of “Major London banks failed” is. The rules returned are the ones that make that word a name."""
        after = neighbor(title.last, 1)
        if after is None:
            return None
        # spaCy also labels surnames as places, with the title outside the entity (Lord Koreff, Colonel Wyndham). So the label counts only after a title that the lexicon also has as an adjective and for a word the lexicon has, and a fix-up name is a name whatever its label.
        if (
            title.first.i == title.last.i
            and self._lookup(title.first, ctx) in self.adjectives
            and after.ent_type_ in PLACE_ENTS
            and self._lookup(after, ctx) in self.rows_of
            and self._named(after, ctx) is None
        ):
            return None
        return self._name_like(after, ctx)

    def _ends_name(self, token: Token, ctx: _Context) -> bool:
        """Whether `token`, which is part of a name, ends that name for a title before a name that follows it, so that the title begins a name of its own: `token` is a punctuation mark, or a capitalized word that the lexicon does not have as a common word, such as the Princeton of “At Princeton Dr. Tobey lectured”. A capitalized word that is also a common word can be the first word of the title's own name, as the Ranger of “Ranger Captain Nelson” is, and a lowercase word inside a name joins the words on either side of it."""
        if not any(c.isalnum() for c in token.text):
            return True
        return (
            token.text[:1].isupper()
            and self._lookup(token, ctx) not in self.common_words
        )

    def _after_title(
        self, token: Token, before: Token, marked: bool, ctx: _Context
    ) -> tuple[Rule, ...] | None:
        """Whether `token`, which follows `before`, continues the name that a title before a name begins: it is the name directly after the title, or a word of the title after its first. The rules returned are the ones without which it would not."""
        title = self._title_of(before, ctx)
        if title is None:
            return None
        name = self._title_name(title, ctx)
        if name is None:
            return None
        if title.last.i >= token.i:
            return title.rules
        # A word that is not marked begins a name only because a fix-up makes it a name, and that fix-up is what makes it a name after the title too. Without the fix-up it would take no dot either way.
        return title.rules + (name if marked else ())

    def title(
        self, token: Token, fixups: CompiledFixups | None = None
    ) -> tuple[Token, Token] | None:
        """The first and the last word of the title that `token` is a word of, or None when it is a word of none. Both are `token` for a title of one word. A title is a capitalized word in `TITLES` or in a titles.tsv row of `fixups`, or the capitalized words of a compound title in either, such as second mate, each directly after the one before."""
        self._check(fixups)
        found = self._title_of(token, _Context(fixups))
        return (found.first, found.last) if found is not None else None

    def _named(self, token: Token, ctx: _Context) -> tuple[Rule, ...] | None:
        """Whether `token` is a fix-up name: a capitalized word in names.tsv or with an NP0 pronunciation, or such a word with -s added."""
        fixups = ctx.fixups
        if fixups is None or not token.text[:1].isupper():
            return None
        key = self._lookup(token, ctx)
        if (rules := fixups._names.get(key)) is not None:
            return rules
        # The -s form of a fix-up name is that name too (the Lattimers), unless the lexicon or a fix-up spells the -s form as a word of its own.
        if key.endswith("s") and key not in self.rows_of and key not in fixups._words:
            return fixups._names.get(key[:-1])
        return None

    def _name_like(self, token: Token, ctx: _Context) -> tuple[Rule, ...] | None:
        """Whether `token` is a name: tagged as a proper noun, an initial that an initials.tsv row writes, or a fix-up name."""
        if token.tag_ in ("NNP", "NNPS"):
            return ()
        # spaCy tags some initials as common nouns (the A of H. A. Wilcox is NN), and a title before such an initial begins a name all the same.
        if ctx.fixups is not None and (initial := ctx.fixups._initial(token, ctx)):
            return (initial.rule,)
        return self._named(token, ctx)

    def _in_name(self, token: Token, ctx: _Context) -> tuple[Rule, ...] | None:
        """Whether `token` is part of a name, so that a name word after it continues that name. A proper-noun tag alone does not count, because spaCy tags many capitalized words NNP at the start of a sentence (the Old of Old Selim). A dots.tsv row decides it for a word it applies to."""
        if (chosen := ctx.dotted.get(token.i)) is not None:
            return chosen.rules if chosen.yes else None
        if token.ent_type_ in NAMER_DOT_ENTS:
            return ()
        if (title := self._title_of(token, ctx)) is not None:
            return title.rules
        return self._named(token, ctx)

    def _joined(self, before: Token, ctx: _Context) -> tuple[Rule, ...] | None:
        """Whether the word after `before` is joined to the name before it: `before` is von, or a hyphen that follows part of a name (Crò-Magnon)."""
        if before.lower_ == "von" and not self._dotted_no(before, ctx):
            return ()
        if before.text == "-" and (name := neighbor(before, -1)) is not None:
            return self._in_name(name, ctx)
        return None

    def _word_before(self, token: Token) -> Token | None:
        """The word that `token` follows, directly or after a hyphen: the Fish of Fish-God for God, and the Great of Great God."""
        before = neighbor(token, -1)
        if before is not None and before.text == "-":
            return neighbor(before, -1)
        return before

    def _word_after(self, token: Token) -> Token | None:
        """The word that follows `token`, directly or after a hyphen."""
        after = neighbor(token, 1)
        if after is not None and after.text == "-":
            return neighbor(after, 1)
        return after

    def _epithet_word(self, token: Token, ctx: _Context) -> bool:
        """Whether `token` can be a word of an epithet before its fix-up name: a capitalized word of two letters or more, all of them letters, that is not kept in Latin letters and that no dots.tsv row applies to. One letter is left out because O and I are capitalized wherever they stand (“hear us, O God”)."""
        text = token.text
        return (
            len(text) > 1
            and text[:1].isupper()
            and text.isalpha()
            and token.i not in ctx.kept
            and token.i not in ctx.rows
        )

    def _epithet(self, name: Token, ctx: _Context) -> Token | None:
        """The first word of the epithet that the fix-up name `name` ends, or None when `name` is not a fix-up name that ends one. docs/latin2qs.md defines an epithet under “Epithets”.

        The epithet is `name` and the unbroken run of epithet words before it, each joined to the next by a space or a hyphen. `name` has to be a word the lexicon also has as a common word, as God is, with no dots.tsv row on it. The epithet counts only when the token before its first word is a word, a comma or a semicolon. Anywhere else the capital of the first word can be the capital that starts a sentence or a quotation (“Oh God”, “Thank God”), and the name keeps its dot.
        """
        if (
            name.i in ctx.rows
            or self._named(name, ctx) is None
            or self._lookup(name, ctx) not in self.common_words
        ):
            return None
        first: Token | None = None
        word = self._word_before(name)
        while word is not None and self._epithet_word(word, ctx):
            first = word
            word = self._word_before(word)
        if first is None:
            return None
        before = neighbor(first, -1)
        if before is None:
            return None
        if before.text in (",", ";") or any(c.isalnum() for c in before.text):
            return first
        return None

    def _epithet_of(self, token: Token, ctx: _Context) -> _Epithet | None:
        """The epithet that `token` is a word of, or None when it is a word of none: `token` is the fix-up name that ends the epithet, or an epithet word with nothing but epithet words between it and that name."""
        word: Token | None = token
        while word is not None:
            first = self._epithet(word, ctx)
            if first is not None and first.i <= token.i:
                return _Epithet(first, word, self._named(word, ctx) or ())
            if not self._epithet_word(word, ctx):
                return None
            word = self._word_after(word)
        return None

    def starts_entity(self, token: Token) -> bool:
        """Whether `token` is the first capitalized word of a named entity of a kind that takes the namer dot. A lowercase word that spaCy puts at the start of an entity, such as the de of de Gaulle or the magenta of a magenta ball, is skipped."""
        if token.ent_type_ not in NAMER_DOT_ENTS:
            return False
        doc = token.doc
        i = token.i
        while doc[i].ent_iob_ == "I":
            i -= 1
            if doc[i].text[:1].isupper():
                return False
        return True

    def _starts_name(self, token: Token, ctx: _Context) -> tuple[Rule, ...] | None:
        """Whether `token` begins a name that spaCy did not mark: a capitalized title before a name, von before a name, an initial that an initials.tsv row writes, or a fix-up name."""
        after = neighbor(token, 1)
        if (title := self._title_of(token, ctx)) is not None:
            if (name := self._title_name(title, ctx)) is not None:
                return title.rules + name
            return None
        if token.lower_ == "von":
            return self._name_like(after, ctx) if after is not None else None
        if ctx.fixups is not None and (initial := ctx.fixups._initial(token, ctx)):
            return (initial.rule,)
        if (named := self._named(token, ctx)) is not None:
            return named
        # The first word of an epithet begins a name because of the name row of the fix-up name that ends the epithet.
        if (epithet := self._epithet_of(token, ctx)) is not None and (
            epithet.first.i == token.i
        ):
            return epithet.rules
        return None

    def _is_initialism(self, token: Token, spelling: str, ctx: _Context) -> bool:
        """Whether `token`, written as `spelling`, is an initialism, which takes one namer dot: a token in capitals with a period after each letter, whatever its spelling, or a token of capital letters alone whose spelling is its letters' names. A token that a reading writes is tested by its spelling alone, because the reading says it is another word."""
        lower = token.lower_
        if not token.text.isupper():
            return False
        if PERIOD_INITIALISM.fullmatch(token.text) and token.i not in ctx.readings:
            return True
        if len(lower) < 2 or not lower.isalpha():
            return False
        try:
            letters = "".join(self.letter_spellings[c] for c in lower)
        except KeyError:
            return False
        return letters == spelling

    def before_to(self, token: Token) -> BeforeTo | None:
        """How `token` is written when it is have, has, used, unused or supposed directly before “to”, and None for any other token. docs/latin2qs.md gives the rules under “The words before to”.

        The decision is read from the tags and the words around the token. Where they do not settle it, `form` is None, and the converter writes both spellings, so that a respelling has to decide.
        """
        lower = _key(token)
        following = neighbor(token, 1)
        if lower not in BEFORE_TO or following is None or following.lower_ != "to":
            return None
        before = _past_adverbs(token, -1)
        after = _past_adverbs(following, 1)
        subject = _subject(token)
        gap = _gap_before(subject) if subject is not None else None
        inverted = _be_before(subject) if subject is not None else None
        if lower in SUPPOSED_TO:
            if before is not None and _is_be(before):
                return BeforeTo(True, f"after a form of be, {_shown(before)}")
            if inverted is not None:
                return BeforeTo(
                    True, f"after a form of be, {_shown(inverted)}, and its subject"
                )
            if before is not None and _key(before) in HAVE_FORMS:
                return BeforeTo(False, f"the verb suppose, after {_shown(before)}")
            if subject is not None and subject.kind == "pronoun":
                return BeforeTo(
                    False,
                    f"the verb suppose, with the subject “{subject.first.text}”",
                )
            if subject is not None and gap is not None:
                return BeforeTo(
                    None,
                    f"after a noun that can be its subject, because {_shown(gap)} "
                    f"before it can be the object of suppose",
                )
            return BeforeTo(True, f"after {_shown(before)}, with be left out")
        verb = after is not None and after.tag_ in ("VB", "VBP")
        if lower in HAVE_TO:
            if not verb:
                return BeforeTo(False, f"“to” is before {_shown(after)}, not a verb")
            if subject is not None and subject.kind != "wh" and gap is not None:
                return BeforeTo(
                    None,
                    f"“to” is before the verb {_shown(after)}, and {_shown(gap)} "
                    f"before the subject can be that verb's object",
                )
            return BeforeTo(True, f"“to” is before the verb {_shown(after)}")
        if not verb:
            return BeforeTo(True, f"“to” is before {_shown(after)}, not a verb")
        assert after is not None
        if after.lower_ == "be":
            return BeforeTo(True, "“to” is before be")
        if before is not None and _is_be(before):
            object_ = neighbor(after, 1)
            if object_ is not None and object_.tag_ in OBJECT_TAGS:
                return BeforeTo(
                    False,
                    f"the passive of use: after a form of be, {_shown(before)}, "
                    f"and before the verb {_shown(after)} and its object",
                )
            return BeforeTo(
                None,
                f"after a form of be, {_shown(before)}, and before "
                f"{_shown(after)}, which has no object after it",
            )
        if before is not None and _key(before) in GET_FORMS:
            return BeforeTo(None, f"after {_shown(before)} and before a verb")
        if inverted is not None:
            return BeforeTo(
                None,
                f"after {_shown(inverted)} and its subject, and before a verb",
            )
        if subject is not None and subject.kind == "wh":
            return BeforeTo(True, f"its subject is {_shown(subject.first)}")
        if gap is not None:
            return BeforeTo(
                None,
                f"before the verb {_shown(after)}, and {_shown(gap)} before "
                f"the subject can be the object of use",
            )
        if subject is not None and subject.kind != "common":
            return BeforeTo(
                True,
                f"before the verb {_shown(after)}, with the subject "
                f"“{subject.first.text}”",
            )
        # After a common noun, or with no subject directly before it, used can be the participle of “the room used to store grain was damp”. spaCy tags that used VBD and the used of “the women, too, used to employ him” VBN, so the tag does not say which it is.
        return BeforeTo(
            None,
            f"before the verb {_shown(after)}, with no pronoun or proper noun "
            f"as its subject directly before it",
        )

    def _letter_dot(
        self, token: Token, ctx: _Context, *, initialism: bool = False
    ) -> tuple[str, tuple[Rule, ...]]:
        """The namer dot for a standalone letter, and the fix-up rules that decided it. With `initialism`, the letter is the first letter of an initialism written with periods.

        A letter takes the dot unless it continues a name that already has one: the X of Mr. X and of Malcolm X. After a title the letter takes no dot only when it is tagged as a proper noun or is a fix-up name, because that is the condition under which `_dot()` gives the title the dot. Without that check a letter after a title that took no dot would leave the name with no dot at all. An initialism is a name of its own, as a word in capitals that is one is, so its first letter takes the dot after a word that is part of another name: the H of “Army H.Q.”.
        """
        before = neighbor(token, -1)
        if before is None:
            return NAMER_DOT, ()
        # The letter after an initial that a row writes is the name after that initial, as a word there is: the P of “H. P. Robinson”, with a row for H before p.
        fixups = ctx.fixups
        if fixups is not None and (initial := fixups._initial_before(token, ctx)):
            return "", (initial,)
        if (chosen := ctx.dotted.get(before.i)) is not None and chosen.yes:
            return "", chosen.rules
        if (title := self._title_of(before, ctx)) is not None:
            if self._name_like(token, ctx) is not None:
                return "", title.rules
            return NAMER_DOT, ()
        if not initialism and (in_name := self._in_name(before, ctx)) is not None:
            return "", in_name
        return NAMER_DOT, ()

    def _is_standalone_letter(self, token: Token) -> bool:
        lower = token.lower_
        if len(token.text) != 1 or not token.text.isalpha():
            return False
        if lower not in self.letter_spellings:
            return False
        return LETTER_WORDS.get(lower) != token.tag_

    def _contracted(self, token: Token) -> str | None:
        """What the §III contraction layer writes for `token`, or None when it does not contract it. It never contracts a proper noun or a token inside a named entity of a kind that takes the namer dot."""
        if token.ent_type_ in NAMER_DOT_ENTS or token.tag_ in ("NNP", "NNPS"):
            return None
        return self._sign(token.lower_.replace(APOSTROPHE, "'"), token.tag_)

    def _sign(self, lower: str, tag: str) -> str | None:
        """The §III contraction of the word `lower` with the Penn tag `tag`, or None when contractions.tsv does not list it or a stem of it. With an empty `tag`, only the rows that have no tag are used."""
        exact = self.contraction_words.get((lower, tag)) or self.contraction_words.get(
            (lower, "")
        )
        if exact is not None:
            return exact
        if lower.endswith("n't"):
            stem = self.contraction_words.get((lower[:-3], ""))
            if stem is not None:
                return stem + self.contraction_end["n't"]
        for clitic in ("'s", "'ll", "'d", "'re", "'ve", "'m"):
            if not lower.endswith(clitic):
                continue
            stem = self.contraction_words.get((lower[: -len(clitic)], ""))
            if stem is None:
                continue
            if clitic == "'s":
                return stem + _s_suffix(stem[-1])
            return stem + self.contraction_end[clitic]
        return None

    def _phrase_contracted(self, token: Token, phrase: str, spelling: str) -> str:
        """`spelling`, the lexicon's spelling of the merged phrase `phrase`, with each part whose word the §III layer contracts replaced by the contraction.

        The lexicon spells a phrase from the phrase's IPA, so its spelling never has a contraction: the little of “a little” is spelled in full, where little alone is ·Low·It·Low. Only a spelling with one part for each word is changed, and a phrase that is a proper noun or lies in a named entity is not, as for a word (`_contracted()`). A merged word has no tag of its own, so the rows of contractions.tsv that have a tag, which are those of that, are not applied. The phrases with that are not merged (`_composes_by_ipa()`).
        """
        words = phrase.split(" ")
        if len(words) < 2 or phrase not in self.merged_phrases:
            return spelling
        if token.ent_type_ in NAMER_DOT_ENTS or token.tag_ in ("NNP", "NNPS"):
            return spelling
        signs = [self._sign(word, "") for word in words]
        alternatives = [a.split(" ") for a in spelling.split(JOIN)]
        if not any(signs) or any(len(parts) != len(words) for parts in alternatives):
            return spelling
        written = [
            " ".join(
                sign if sign is not None else part
                for sign, part in zip(signs, parts, strict=True)
            )
            for parts in alternatives
        ]
        return JOIN.join(dict.fromkeys(written))

    def convert(
        self, doc: Doc, options: Options, fixups: CompiledFixups | None = None
    ) -> str:
        """The marked output for `doc`: `render(self.pieces(doc, options, fixups))`."""
        return render(self.pieces(doc, options, fixups))

    def pieces(
        self,
        doc: Doc,
        options: Options,
        fixups: CompiledFixups | None = None,
        *,
        kept: Collection[int] = (),
    ) -> list[Piece]:
        """One `Piece` for each token of `doc`, in order, with `doc.text` as the input.

        `doc` must come from `tokenize()`, which merges the lexicon's phrases and adjusts the entities that decide the namer dot, or be a `Run.doc` or a copy of one. Pass the same `fixups` to both, because `tokenize()` merges the fix-up keys that spaCy splits. Offsets and lines count in `doc.text`, and each piece's `after` is its token's trailing whitespace. `transliteration()` is the way to convert input with markup, or input with the characters the analysis copy substitutes.

        `kept` gives the indices of the tokens to keep in Latin letters (`Status.KEPT`), as `transliteration()` keeps the tokens of an element that `MarkupRules.keep_latin` keeps. `doc.text` has no markup to say which they are. With the indices of a run's kept pieces, `pieces(run.doc.copy(), options, fixups, kept=…)` gives each token the status, spelling, alternatives, dot and fix-ups of the run's own piece, so a caller can change the copy's tags or entities first and see which pieces change.

        A piece can depend on the tokens around it. The opening half of a contraction written apart depends on the next token, and have and used depend on the next one or two. A separate 's is voiced by the last character that the earlier pieces of the same Doc write when marked, with markup left out. That character can be a letter, a mark, punctuation or whitespace, and anything but a voiceless Quikscript letter gives ·Zoo. Changing an earlier piece afterwards does not change a later 's.
        """
        self._check(fixups)
        return self._pieces(
            doc,
            options,
            _Analysis.identity(doc.text),
            _Lines(doc.text),
            fixups,
            frozenset(kept),
        )

    def _pieces(
        self,
        doc: Doc,
        options: Options,
        analysis: _Analysis,
        lines: _Lines,
        fixups: CompiledFixups | None,
        also_kept: frozenset[int] = frozenset(),
    ) -> list[Piece]:
        source = analysis.source
        bounds = [
            (analysis.index[token.idx], analysis.index[token.idx + len(token.text) - 1])
            for token in doc
        ]
        kept = also_kept | frozenset(
            token.i
            for token, (first, final) in zip(doc, bounds, strict=True)
            if any(
                analysis.kept[u] and analysis.chars[u] for u in range(first, final + 1)
            )
        )
        # No respelling or reading changes a token kept in Latin letters, so rules that disagree about one are not an error.
        contextual = {
            i: _chosen(doc[i], found)
            for i, found in (
                fixups._contextual_at(doc) if fixups is not None else {}
            ).items()
            if i not in kept
        }
        chosen_dots = {
            i: _dot_chosen(doc[i], found)
            for i, found in (fixups._dots_at(doc) if fixups is not None else {}).items()
        }
        dots = {i: found for i, found in chosen_dots.items() if found.yes is not None}
        # The tokens that a `rules` row gives back to the namer-dot rules, each with those rows. Nothing below treats such a token as having a dots row.
        released = {
            i: found.rules for i, found in chosen_dots.items() if found.yes is None
        }
        dotted: dict[int, _DotChoice] = {}
        ctx = _Context(
            fixups,
            kept=kept,
            respelled=frozenset(contextual),
            readings={
                i: decided.key
                for i, decided in contextual.items()
                if decided.key is not None
            },
            closing_quotes=_closing_quotes(doc),
            dotted=dotted,
            rows=dots,
        )
        out: list[Piece] = []
        last = ""
        for token in doc:
            first, final = bounds[token.i]
            units = range(first, final + 1)
            start, end = analysis.starts[first], analysis.ends[final]
            if token.i + 1 < len(doc):
                following = analysis.starts[bounds[token.i + 1][0]]
            else:
                following = analysis.end
            if token.i in ctx.kept:
                choice = _Choice(Status.KEPT)
            else:
                choice = self._token_piece(
                    token, options, last, ctx, contextual.get(token.i)
                )
            if (chosen := dots.get(token.i)) is not None:
                if choice.spelling is not None:
                    choice = choice._replace(
                        dot=NAMER_DOT if chosen.yes else "", dotted=chosen.rules
                    )
                    dotted[token.i] = chosen
                elif chosen.yes:
                    raise FixupError(
                        f"{chosen.rules[0]}: “{token.text}” in “{_token_excerpt(token)}” "
                        f"is written in Latin letters, so it cannot take the namer dot"
                    )
            if (
                choice.spelling is not None
                and analysis.clause_end[final]
                and token.text.endswith(".")
                and not choice.spelling.endswith(".")
            ):
                # The token's period is also the period of its sentence, and the spelling that replaces the token has none.
                ended = tuple(a + "." for a in choice.alternatives)
                joined = choice.spelling == JOIN.join(choice.alternatives)
                choice = choice._replace(
                    spelling=JOIN.join(ended) if joined else choice.spelling + ".",
                    alternatives=ended,
                )
            if choice.spelling is None:
                if choice.status is Status.COPIED:
                    spelling = analysis.latin(first, final)
                else:
                    spelling = source[start:end]
                written_in_place = _InPlace(spelling, (spelling,), "")
            else:
                written_in_place = _in_place(
                    analysis, token, units, choice.spelling, choice.alternatives
                )
            piece = Piece(
                text="".join(analysis.decoded[u] for u in units if analysis.chars[u]),
                start=start,
                line=lines(start),
                source=source[start:end],
                after=source[end:following],
                key=choice.key or _key(token),
                tag=token.tag_,
                status=choice.status,
                spelling=written_in_place.spelling,
                alternatives=written_in_place.alternatives,
                dot=choice.dot,
                markup=written_in_place.markup,
                replaced=written_in_place.replaced,
                words=written_in_place.words,
                fixups=tuple(
                    dict.fromkeys(
                        choice.fixups
                        + choice.dotted
                        + (released.get(token.i, ()) if choice.spelling else ())
                    )
                ),
            )
            out.append(piece)
            # A separate 's is voiced by the last character written before it, so a piece in Latin letters counts as its token's characters, and markup is not counted.
            word = token.text if choice.spelling is None else choice.spelling
            if written := choice.dot + word + piece.mark + token.whitespace_:
                last = written[-1]
        return out

    def _token_piece(
        self,
        token: Token,
        options: Options,
        last: str,
        ctx: _Context,
        in_context: _InContext | None,
    ) -> _Choice:
        lower = _key(token)
        fixups = ctx.fixups

        # A respelling names the lexicon row its phrase means, and a reading the word, so they are applied before the contraction layer and the forms before “to”, which would otherwise write that word another way.
        if in_context is not None:
            spelling = self.row_spelling(
                self.row_for(in_context.rows, token.tag_).row, options
            )
            alternatives = tuple(spelling.split(JOIN))
            if "'" in lower:
                spelling = _apostrophized(lower, spelling)
                alternatives = tuple(_apostrophized(lower, a) for a in alternatives)
            dot, dotted = self._dot(token, spelling, ctx)
            return _spelled(
                Status.AMBIGUOUS if len(alternatives) > 1 else Status.MATCHED,
                spelling,
                dot=dot,
                alternatives=alternatives,
                key=in_context.key,
                fixups=in_context.rules,
                dotted=dotted,
            )
        if fixups is not None and (initial := fixups._initial(token, ctx)) is not None:
            dot, dotted = self._dot(token, initial.spelling, ctx)
            return _spelled(
                Status.MATCHED,
                initial.spelling,
                dot=dot,
                fixups=(initial.rule,),
                dotted=dotted,
            )

        # A letter of an initialism written with periods is a letter whatever its tag: the A of U.S.A. is not the article. The initialism has one dot, on its first letter.
        if _in_initialism(token) and token.lower_ in self.letter_spellings:
            letter = self.letter_spellings[token.lower_]
            if _initialism_before(token) is not None:
                return _spelled(Status.MATCHED, letter)
            dot, dotted = self._letter_dot(token, ctx, initialism=True)
            return _spelled(Status.MATCHED, letter, dot=dot, dotted=dotted)

        if options.contractions:
            contracted = self._contracted(token)
            if contracted is not None:
                return _spelled(Status.MATCHED, contracted)

        following = neighbor(token, 1)
        if (
            lower in CONTRACTION_START
            and following is not None
            and _key(following) in self.contraction_end
        ):
            return _spelled(Status.MATCHED, CONTRACTION_START[lower])
        if lower in self.contraction_end:
            return _spelled(Status.MATCHED, self.contraction_end[lower])
        if lower == "'s":
            return _spelled(Status.MATCHED, _s_suffix(last))
        # The apostrophe of a plural possessive is dropped, as the Manual writes the possessive without one. A ’ that closes a ‘ is a quotation mark, and the steps below copy it.
        if lower == "'" and token.tag_ == "POS" and token.i not in ctx.closing_quotes:
            return _spelled(Status.MATCHED, "")
        if (decided := self.before_to(token)) is not None:
            if decided.form:
                return _spelled(Status.MATCHED, BEFORE_TO[lower])
            usual = self._word_piece(token, options, ctx)
            if decided.form is False or usual.spelling is None:
                return usual
            # The words around it do not settle it, so the piece has both spellings, and a respelling decides.
            alternatives = tuple(dict.fromkeys((BEFORE_TO[lower], *usual.alternatives)))
            return usual._replace(
                status=Status.AMBIGUOUS,
                spelling=JOIN.join(alternatives),
                alternatives=alternatives,
            )
        if match := ORDINAL.fullmatch(lower):
            number, suffix = match.groups()
            return _spelled(Status.MATCHED, number + ORDINAL_SUFFIXES[suffix])
        return self._word_piece(token, options, ctx)

    def _word_piece(self, token: Token, options: Options, ctx: _Context) -> _Choice:
        if self._is_standalone_letter(token):
            letter = self.letter_spellings[token.lower_]
            dot, dotted = self._letter_dot(token, ctx)
            return _spelled(Status.MATCHED, letter, dot=dot, dotted=dotted)

        # The fix-ups are looked up after the lexicon, by the key as written and then by its folded form, so a fix-up for résumé is used before the lexicon's resume is looked up by the folded key.
        fixups = ctx.fixups
        key = _key(token)
        rows = self.rows_of.get(key)
        fixed = fixups._words.get(key) if rows is None and fixups is not None else None
        if rows is None and fixed is None and (folded := fold_accents(key)) != key:
            key = folded
            rows = self.rows_of.get(key)
            if rows is None and fixups is not None:
                fixed = fixups._words.get(key)
        looked_up = key
        decided: tuple[Rule, ...] = ()
        if fixed is not None:
            rows, key, decided = fixed
        if rows is not None:
            spelling = self.row_spelling(self.row_for(rows, token.tag_).row, options)
            if options.contractions and fixed is None:
                spelling = self._phrase_contracted(token, looked_up, spelling)
            alternatives = tuple(spelling.split(JOIN))
            if "'" in looked_up:
                spelling = _apostrophized(looked_up, spelling)
                alternatives = tuple(_apostrophized(looked_up, a) for a in alternatives)
            status = Status.AMBIGUOUS if len(alternatives) > 1 else Status.MATCHED
            dot, dotted = self._dot(token, spelling, ctx)
            return _spelled(
                status,
                spelling,
                dot=dot,
                alternatives=alternatives,
                key=key,
                fixups=decided,
                dotted=dotted,
            )

        constructed = self._constructed_piece(token, options, key, ctx)
        if constructed is not None:
            return constructed

        if any(c.isalpha() for c in token.text):
            return _Choice(Status.UNMATCHED, key=key)
        return _Choice(Status.COPIED, key=key)

    def _constructed_piece(
        self,
        token: Token,
        options: Options,
        lower: str,
        ctx: _Context,
    ) -> _Choice | None:
        # A root's fallback row can hold ⬌-joined alternatives. The marked spelling attaches the affix to the joined string, which keeps the marked output as it was, so only the alternative next to the affix gets it. The alternatives are built one at a time so that each is a complete word.
        for affix, spelling in PREFIXES.items():
            if not lower.startswith(affix):
                continue
            root = self._fallback_spelling(lower[len(affix) :], options, ctx)
            if root is not None:
                rest, rooted = root
                dot, dotted = self._dot(token, rest, ctx)
                return _spelled(
                    Status.CONSTRUCTED,
                    spelling + rest,
                    dot=dot,
                    alternatives=tuple(spelling + r for r in rest.split(JOIN)),
                    key=lower,
                    fixups=rooted,
                    dotted=dotted,
                )
        for affix, spelling in SUFFIXES.items():
            if not lower.endswith(affix):
                continue
            if affix == "ful" and token.tag_.startswith("NN"):
                spelling = FUL_NOUN
            root = self._fallback_spelling(lower[: -len(affix)], options, ctx)
            if root is not None:
                rest, rooted = root
                dot, dotted = self._dot(token, rest, ctx)
                return _spelled(
                    Status.CONSTRUCTED,
                    rest + spelling,
                    dot=dot,
                    alternatives=tuple(r + spelling for r in rest.split(JOIN)),
                    key=lower,
                    fixups=rooted,
                    dotted=dotted,
                )

        if lower.endswith("s"):
            root = self._fallback_spelling(lower[:-1], options, ctx)
            if root is not None:
                stem, rooted = root
                dot, dotted = self._dot(token, stem, ctx)
                alternatives = tuple(s + _s_suffix(s[-1]) for s in stem.split(JOIN))
                # The -s of a fix-up word is matched, not constructed: the fix-up's author chose the root's spelling, and the letter the -s takes follows from the root's last letter alone, so a proofreader has nothing left to decide. A lexicon root's -s stays constructed, because the lexicon lists the plurals of the words it has, and a missing one can mean the word is something else.
                plural = bool(rooted) and len(alternatives) == 1
                return _spelled(
                    Status.MATCHED if plural else Status.CONSTRUCTED,
                    stem + _s_suffix(stem[-1]),
                    dot=dot,
                    alternatives=alternatives,
                    key=lower,
                    fixups=rooted,
                    dotted=dotted,
                )
        return None

    def transliterate(
        self,
        text: str,
        options: Options | None = None,
        *,
        markup: bool | None = None,
        rules: MarkupRules | None = None,
        fixups: CompiledFixups | None = None,
    ) -> str:
        """`text` in Quikscript, with proofreading marks: `self.transliteration(text, options, markup=markup, rules=rules, fixups=fixups).text`."""
        return self.transliteration(
            text, options, markup=markup, rules=rules, fixups=fixups
        ).text

    def transliteration(
        self,
        text: str,
        options: Options | None = None,
        *,
        markup: bool | None = None,
        rules: MarkupRules | None = None,
        fixups: CompiledFixups | None = None,
    ) -> Transliteration:
        """Convert `text` to Quikscript, and return the output together with the runs and pieces it was written from.

        `markup` says how `text` is read. None, the default, reads it as markup when `is_markup(text)` is true and as plain text otherwise. True reads it as XHTML or HTML, which is how to convert a fragment with no XML declaration or doctype. False reads it as plain text. `rules` applies to markup only and defaults to `MarkupRules()`. `options` defaults to `Options()`, which is Senior.

        `fixups`, from `compile()`, applies fix-up rules to this call only (docs/fixups.md). It must have been compiled by this transliterator, or ValueError is raised. FixupError is raised when the respellings and readings, or the dots.tsv rows, that decide one word disagree, and when a `yes` dots.tsv row applies to a word written in Latin letters. Each piece's `fixups` lists the rules that decided it, and `Transliteration.used_fixups()` joins them.

        The output is the input with each word replaced by its spelling. Everything else is copied as written: markup, whitespace of every kind, quotes, dashes, ellipses, digits and symbols. docs/latin2qs.md lists the exceptions under “What is not copied”: the characters inside a word, the apostrophe of a plural possessive, the parentheses, which become the Manual's angled ones, and the places `Transliteration.rewritten()` lists. No punctuation is educated: straight quotes, -- and ... stay as they are.

        Plain text is converted line by line, and each line, empty or not, is one `Run`. Markup is divided into blocks at the tags of elements that are not in `rules.inline`, and each block that has text other than whitespace is one `Run`. Markup, the content of script, style and `rules.skip` elements, and whitespace-only blocks are `Verbatim` segments.

        spaCy tokenizes an analysis copy of each run, not the input. In the copy, ’ and ʼ become ', ‘ becomes `, “ and ” become ", the zero width space and every whitespace character outside ASCII become a space, and the other format characters (Unicode category Cf, such as the word joiner and the soft hyphen) are dropped. In markup, character references are also decoded, markup is dropped, a `<br>` start tag counts as a space, and whitespace is collapsed to single spaces with any leading whitespace dropped. Each character of the copy comes from one character or one character reference of the input, so each token maps back to a span of the input. A reference that stands for several code points, such as &fjlig;, gives all of them, and tokens that spaCy splits inside one reference are merged.
        """
        self._check(fixups)
        options = options if options is not None else Options()
        if markup is None:
            markup = is_markup(text)
        if markup:
            parts = _markup_parts(text, rules if rules is not None else MarkupRules())
        else:
            parts = _plain_parts(text)
        lines = _Lines(text)
        texts = [part.text for part in parts if isinstance(part, _Analysis)]
        self._allow(max(map(len, texts), default=0))
        docs = self.nlp.pipe(texts)
        segments: list[Run | Verbatim] = []
        for part in parts:
            if isinstance(part, Verbatim):
                segments.append(part)
                continue
            doc = next(docs)
            _merge_split_units(doc, part)
            doc = self.adjusted(doc, fixups)
            pieces = self._pieces(doc, options, part, lines, fixups)
            first = pieces[0].start if pieces else part.end
            segments.append(
                Run(
                    start=part.start,
                    line=lines(part.start),
                    before=text[part.start : first],
                    pieces=tuple(pieces),
                    analysis=doc.text,
                    doc=doc,
                )
            )
        return Transliteration(source=text, markup=markup, segments=tuple(segments))


EXCERPT_CHARS = 30
TAG_PATTERN = re.compile(r"<[^>]*>")


def _displayed(markup: str) -> str:
    return html.unescape(TAG_PATTERN.sub("", markup))


def excerpt(before: str, word: str, after: str, *, markup: bool = False) -> str:
    """`word` with up to `EXCERPT_CHARS` characters of `before` and of `after` around it, as strict mode shows a word: whitespace collapsed to single spaces, and … where the text was shortened. With `markup`, tags are left out of `before` and `after` and character references are decoded first, so that tags do not use up the characters."""
    if markup:
        before, after = _displayed(before), _displayed(after)
    shown = " ".join((before[-EXCERPT_CHARS:] + word + after[:EXCERPT_CHARS]).split())
    if len(before) > EXCERPT_CHARS:
        shown = "…" + shown
    if len(after) > EXCERPT_CHARS:
        shown += "…"
    return shown


def strict_report(result: Transliteration, run: Run, piece: Piece) -> str:
    """The line strict mode writes for `piece`, one of `run`'s pieces in `result`: its line, its status, the word, and an `excerpt()` of the word's run, which is its line in plain text and its block in markup.

    ```text
    line 2: ambiguous “against” in “They fought against the xyzzy.”
    ```
    """
    source = run.source
    offset = piece.start - run.start
    shown = excerpt(
        source[:offset],
        piece.text,
        source[offset + len(piece.source) :],
        markup=result.markup,
    )
    return f"line {piece.line}: {piece.status.value} “{piece.text}” in “{shown}”"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Transliterate Latin-alphabet English text to Quikscript"
    )
    parser.add_argument("files", nargs="*", type=Path)
    grade = parser.add_mutually_exclusive_group()
    grade.add_argument(
        "--senior",
        dest="junior",
        action="store_false",
        default=None,
        help="Senior Quikscript: X-letters and the §III contractions, the default",
    )
    grade.add_argument(
        "--junior",
        dest="junior",
        action="store_true",
        default=None,
        help="Junior Quikscript: neither facility unless it is asked for",
    )
    parser.add_argument(
        "--x-letters",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="the ·Excite/·Exam X-letter spellings (senior takes them, junior does not)",
    )
    parser.add_argument(
        "--contractions",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="the Manual’s §III Senior contractions (senior takes them, junior does not)",
    )
    parser.add_argument(
        "--markup",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="read the input as XHTML or HTML, or with --no-markup as plain text (by default, input that begins with <?xml, <!doctype or <html is markup)",
    )
    parser.add_argument("--lexicon", type=Path, default=None)
    parser.add_argument(
        "--fixups",
        type=Path,
        action="append",
        default=[],
        metavar="DIR",
        help="a directory of fix-up files (docs/fixups.md); repeat it for each tier, from the most general to the most specific",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="after writing the output, list each ambiguous, constructed or unmatched word and each fix-up rule that decided nothing on stderr, and exit with status 1 if there is any word, or any such rule from the last --fixups directory",
    )
    args = parser.parse_args(argv)
    for directory in args.fixups:
        if not directory.is_dir():
            parser.error(f"--fixups {directory}: not a directory")

    options = Options(
        junior=bool(args.junior),
        x_letters=args.x_letters,
        contractions=args.contractions,
    )
    transliterator = Transliterator(args.lexicon)
    # The input is read and the output written as UTF-8 bytes. Text-mode reading applies universal newlines, which turns \r\n and \r into \n: Path.read_text() always does, and sys.stdin does on Windows. Reading the bytes keeps every line ending as written.
    if args.files:
        text = "\n".join(f.read_bytes().decode("utf-8") for f in args.files)
    else:
        text = sys.stdin.buffer.read().decode("utf-8")
    try:
        compiled = (
            transliterator.compile(load_fixups(args.fixups)) if args.fixups else None
        )
        result = transliterator.transliteration(
            text, options, markup=args.markup, fixups=compiled
        )
    except FixupError as error:
        print(f"latin2qs: {error}", file=sys.stderr)
        return 2
    sys.stdout.flush()
    sys.stdout.buffer.write(result.text.encode("utf-8"))
    sys.stdout.buffer.flush()
    if not args.strict:
        return 0
    status = 0
    for run in result.runs:
        for piece in unresolved(run.pieces):
            print(strict_report(result, run, piece), file=sys.stderr)
            status = 1
    if compiled is not None:
        # A collection-wide rule is normally unused by any one text, so only the most specific tier's unused rules fail the run.
        last = len(args.fixups) - 1
        for rule in compiled.unused(result.used_fixups()):
            # An exceptions.tsv row waives a check of the caller that runs it, and this command runs none.
            if rule.kind is Kind.EXCEPTION:
                continue
            print(f"{rule.location}: unused {rule.describe()}", file=sys.stderr)
            if rule.tier == last:
                status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
