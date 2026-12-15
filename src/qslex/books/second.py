"""The second readings of a book's text that the check of doubtful words compares the converter's tags with (docs/books.md#doubtful-words): the tags and named entities of en_core_web_trf, and the dependency parse of en_core_web_sm, with the mapping from a dependency label to the spelling it implies.

The converter itself reads neither. qslex.latin2qs converts with en_core_web_sm's tagger and entity recognizer only, and imports no package that en_core_web_trf needs.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from typing import NamedTuple

from spacy.tokens import Doc, Token

from qslex.latin2qs import MODEL, pipeline

TRANSFORMER = "en_core_web_trf"

# The command that installs the transformer model and PyTorch, which are in the dev dependency group.
INSTALL = "uv sync"

# The option of `python -m qslex.books` that builds without the second readings.
SKIP = "--no-doubt-check"

VERB_TAGS = frozenset({"VB", "VBP", "VBD", "VBN", "VBZ", "VBG", "MD"})
NOUN_TAGS = frozenset({"NN", "NNS"})
ADJECTIVE_TAGS = frozenset({"JJ", "JJR", "JJS"})
# A pronoun has the dependency labels of a noun, so those labels do not choose between a word's noun row and its pronoun row: us is the pronoun in “told us”, and its noun rows spell the initialism US.
PRONOUN_TAGS = frozenset({"PRP", "WP"})

# The labels of a token that stands where a noun phrase can.
NOMINAL = frozenset(
    {
        "nsubj",
        "nsubjpass",
        "dobj",
        "pobj",
        "attr",
        "dative",
        "oprd",
        "appos",
        "conj",
        "ROOT",
        "npadvmod",
        "intj",
    }
)
RELATIVE = frozenset({"relcl", "acl"})
VERB_LABELS = frozenset(
    {
        "aux",
        "auxpass",
        "relcl",
        "advcl",
        "ccomp",
        "xcomp",
        "pcomp",
        "acl",
        "csubj",
        "csubjpass",
    }
)
VERB_CHILDREN = frozenset(
    {
        "nsubj",
        "nsubjpass",
        "dobj",
        "aux",
        "auxpass",
        "neg",
        "prt",
        "expl",
        "csubj",
        "agent",
        "dative",
    }
)
NOUN_LABELS = frozenset(
    {
        "nsubj",
        "nsubjpass",
        "dobj",
        "pobj",
        "dative",
        "attr",
        "appos",
        "compound",
        "poss",
        "npadvmod",
    }
)
NOUN_CHILDREN = frozenset({"det", "poss", "amod", "nummod", "case", "compound"})
ADJECTIVE_LABELS = frozenset({"amod", "acomp"})
HAVE = frozenset({"have", "has", "had", "having", "'ve"})
BE = frozenset(
    {
        "be",
        "is",
        "are",
        "was",
        "were",
        "been",
        "being",
        "am",
        "'s",
        "'re",
        "'m",
        "get",
        "gets",
        "got",
    }
)
THIRD_SINGULAR = frozenset({"he", "she", "it"})


class SecondOpinionError(Exception):
    """The second readings cannot be made, because en_core_web_trf or a package it needs is not installed. The message names the command that installs them."""


def not_loaded(error: object) -> SecondOpinionError:
    """The error for second readings that cannot be made, which says why (`error`) and names the command that installs what they need."""
    return SecondOpinionError(
        f"the check of doubtful words needs the spaCy model {TRANSFORMER} "
        f"and PyTorch, which could not be loaded ({error}). They are in "
        f"the dev dependency group. Install them with:\n"
        f"    {INSTALL}\n"
        f"{SKIP} runs without the check."
    )


class Reading(NamedTuple):
    """The second readings of one run's analysis copy.

    - `transformer`: the text as en_core_web_trf tokenizes, tags and finds named entities in it.
    - `parsed`: the text as en_core_web_sm tokenizes, tags and parses it.

    Both have the converter's tokenizer rules and no merged phrases, so a converter token that is not a merged phrase is found in either by its character offset and length (`at()`).
    """

    transformer: Doc
    parsed: Doc


class Implied(NamedTuple):
    """What the dependency parse says of one token of a word with several spellings.

    - `spelling`: the spelling it implies, or "" when it implies none.
    - `why`: the form and the labels it was read from, as the decisions file's evidence column writes them.
    """

    spelling: str
    why: str


def at(doc: Doc, token: Token) -> Token | None:
    """The token of `doc` that begins where `token` begins in its own Doc and has its length, or None. A merged phrase of the converter's Doc has no such token."""
    span = doc.char_span(token.idx, token.idx + len(token.text))
    return span[0] if span is not None and len(span) == 1 else None


class SecondOpinion:
    """The two pipelines of the second readings, loaded once and used for every book.

    Raises SecondOpinionError when en_core_web_trf cannot be loaded.
    """

    def __init__(self) -> None:
        try:
            self.transformer = pipeline(TRANSFORMER)
        except (OSError, ImportError, ValueError) as error:
            raise not_loaded(error) from error
        self.parser = pipeline(MODEL, parser=True)

    def read(self, texts: Sequence[str]) -> list[Reading]:
        """The second readings of each of `texts`, in order. The texts are the analysis copies of a file's runs (`Run.analysis`)."""
        longest = max(map(len, texts), default=0)
        for nlp in (self.transformer, self.parser):
            # spaCy refuses a text longer than nlp.max_length. The converter raises its own pipeline's limit for a long block, so the same block is allowed here.
            nlp.max_length = max(nlp.max_length, longest)
        # The transformer pads every text of a batch to the longest one, so the texts are read in order of length, and each batch has texts of about one length. The order is the same on every run, so the batches are too.
        order = sorted(range(len(texts)), key=lambda i: (len(texts[i]), i))
        transformed = dict(
            zip(order, self.transformer.pipe([texts[i] for i in order]), strict=True)
        )
        # The parse is all that is read from the second en_core_web_sm pipeline, and its tags, which the tense of a verb is read from. Its entities would be the converter's own.
        parsed = self.parser.pipe(texts, disable=["ner"])
        return [Reading(transformed[i], parse) for i, parse in enumerate(parsed)]


def that_form(token: Token) -> tuple[str, str]:
    """`dem` for the demonstrative that, written in full, or `sign` for the conjunction, the relative and the adverb, written with the §III contraction, as the dependency label of `token` implies, and the labels it was read from. The form is "" for a label that implies neither.

    - `det`: the demonstrative.
    - `mark`: the contraction.
    - `advmod`, `amod`: the contraction, because contractions.tsv gives the adverb and adjective rows the contraction.
    - A label in `NOMINAL`: the contraction when the token is the first word of a relative clause, which is when its head, or its head's head when its head is a preposition, has the label `relcl` or `acl` and that clause's left edge is the token. Otherwise the demonstrative, which includes a subject or object of a `ccomp` or `advcl` (thinking that would be enough).
    """
    label = token.dep_
    if label == "det":
        return "dem", label
    if label == "mark":
        return "sign", label
    if label in {"advmod", "amod"}:
        return "sign", label
    if label in NOMINAL:
        head = token.head
        clause = head.head if head.dep_ == "prep" else head
        if (
            clause.i != token.i
            and clause.dep_ in RELATIVE
            and clause.left_edge.i == token.i
        ):
            return "sign", f"{label}, first word of a {clause.dep_}"
        return "dem", label
    return "", label


def word_class(token: Token) -> str:
    """`verb`, `noun` or `adjective` when the label of `token` and the labels of its children are evidence of exactly one of the three, and "" otherwise.

    A label in `VERB_LABELS` or a child with a label in `VERB_CHILDREN` is evidence of a verb. A label in `NOUN_LABELS` or a child with a label in `NOUN_CHILDREN` is evidence of a noun. A label in `ADJECTIVE_LABELS` is evidence of an adjective.
    """
    children = {child.dep_ for child in token.children}
    verb = token.dep_ in VERB_LABELS or bool(children & VERB_CHILDREN)
    noun = token.dep_ in NOUN_LABELS or bool(children & NOUN_CHILDREN)
    adjective = token.dep_ in ADJECTIVE_LABELS
    if verb + noun + adjective != 1:
        return ""
    return "verb" if verb else "noun" if noun else "adjective"


def tense(token: Token) -> tuple[str, str]:
    """`past` or `base` for a verb whose past and base forms are spelled differently, such as read, and what it was read from. The tense is "" when the parse implies neither.

    - An auxiliary before it that is a form of have or be: past, because the verb is a participle. Any other auxiliary (a modal, to, do): base.
    - No auxiliary, and a subject that is a singular noun or he, she or it: past, because the present would end in -s.
    - No auxiliary, and the verb is a conjunct: the tense of the verb it is joined to.
    - Otherwise the tense of the nearest verb above it, and for the root of a sentence the tense its clauses agree on.
    """
    auxiliaries = [
        c for c in token.children if c.dep_ in {"aux", "auxpass"} and c.i < token.i
    ]
    if any(c.lower_ in HAVE or c.lower_ in BE for c in auxiliaries):
        return "past", "after " + " ".join(c.lower_ for c in auxiliaries)
    if auxiliaries:
        return "base", "after " + " ".join(c.lower_ for c in auxiliaries)
    subjects = [c for c in token.children if c.dep_ == "nsubj"]
    if subjects and (
        subjects[0].tag_ in {"NN", "NNP"} or subjects[0].lower_ in THIRD_SINGULAR
    ):
        return "past", f"subject {subjects[0].text}"

    def of(verb: Token) -> str:
        if verb.tag_ == "VBD":
            return "past"
        if verb.tag_ in {"VBZ", "VBP"}:
            return "base"
        if verb.tag_ == "VBN" and token.dep_ == "conj":
            return "past"
        if verb.tag_ == "VB" and token.dep_ == "conj":
            return "base"
        return ""

    head = token.head
    while head.i != head.head.i and head.pos_ not in {"VERB", "AUX"}:
        head = head.head
    if head.i != token.i and head.pos_ in {"VERB", "AUX"}:
        found = of(head)
        return found, (f"{token.dep_} under {head.text} ({head.tag_})" if found else "")
    below = {
        of(c)
        for c in token.children
        if c.dep_ in {"conj", "ccomp", "advcl", "relcl", "parataxis"}
        and c.pos_ in {"VERB", "AUX"}
    } - {""}
    if len(below) == 1:
        return below.pop(), "the clauses under it"
    return "", ""


def implied(
    token: Token, key: str, tagged: Callable[[Collection[str]], Collection[str]]
) -> Implied:
    """The spelling the dependency parse implies for `token`, a token of the parsed Doc whose word has the lookup key `key` and several spellings. `tagged(tags)` gives the distinct spellings of the word's rows with one of the Penn tags `tags`.

    - that: the spelling of its `DT` row for the demonstrative, and of its `IN` row for the contraction (`that_form()`).
    - A word whose `VB` and `VBD` rows have one spelling each, and different ones: the spelling of the `VBD` row for the past and of the `VB` row for the base form (`tense()`), unless the labels are evidence of a noun or an adjective. With no evidence of any class, the token's tag has to be a verb's.
    - Any other word: the spelling that all its rows of one class have, where the class is `word_class()`: the verb tags, the noun tags or the adjective tags. Evidence of a noun implies nothing for a word that has a pronoun row (`PRONOUN_TAGS`), because a pronoun has the labels of a noun.

    The spelling is "" when the parse implies none: the label has no reading, or the rows of the class have no spelling or more than one.
    """

    def single(tags: Collection[str]) -> str:
        spellings = set(tagged(tags))
        return spellings.pop() if len(spellings) == 1 else ""

    if key == "that":
        form, why = that_form(token)
        if not form:
            return Implied("", why)
        return Implied(single({"DT"} if form == "dem" else {"IN"}), f"{form}: {why}")
    base, past = single({"VB"}), single({"VBD"})
    found = word_class(token)
    if base and past and base != past and found in {"verb", ""}:
        when, why = tense(token)
        if when and (found == "verb" or token.tag_ in VERB_TAGS):
            return Implied(past if when == "past" else base, f"{when}: {why}")
        return Implied("", why)
    if not found:
        return Implied("", token.dep_)
    if found == "noun" and tagged(PRONOUN_TAGS):
        return Implied("", f"{token.dep_}, which a pronoun has too")
    labels = ",".join(sorted({child.dep_ for child in token.children}))
    why = f"{found}: {token.dep_}" + (f" with {labels}" if labels else "")
    tags = {"verb": VERB_TAGS, "noun": NOUN_TAGS, "adjective": ADJECTIVE_TAGS}[found]
    return Implied(single(tags), why)
