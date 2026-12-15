"""The decisions file of each file of a book's text: one row for each decision the converter made about a word without a proofreading mark, with what it rests on (docs/books.md#the-decisions-files), and the places where a second reading of the text disagrees with a decision, which the check of doubtful words fails on (docs/books.md#doubtful-words).

A decisions file is committed, so its rows rest only on what the text itself rests on: the tags and named entities of the converter's own model, the lexicon and the fix-ups. The second readings come from two more statistical models, whose output can differ between machines, so what they say is returned apart from the rows, as `Disagreement`s, and is never written to a decisions file.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from spacy.tokens import Doc, Span, Token
from spacy.util import filter_spans

from qslex.books.second import Reading, SecondOpinion, at, implied
from qslex.converter import FALLBACK, JOIN
from qslex.csur import NAME_OF
from qslex.fixups import PROPER_NOUN, Kind, Rule
from qslex.latin2qs import (
    APOSTROPHE,
    BEFORE_TO,
    BEFORE_TO_IPA,
    LETTER_WORDS,
    NAMER_DOT_ENTS,
    CompiledFixups,
    Options,
    Piece,
    Run,
    Status,
    Transliteration,
    Transliterator,
    fold_accents,
    neighbor,
)

HEADER = (
    "line",
    "word",
    "excerpt",
    "kind",
    "chosen",
    "alternatives",
    "evidence",
    "flags",
)

# The kinds of row that are not named after a fix-up file.
TAG = "tag"
DOT_ENTITY = "dot-entity"
DOT_TITLE = "dot-title"
NO_DOT_NNP = "no-dot-nnp"
NO_DOT_MID = "no-dot-mid"
NO_DOT_NORP = "no-dot-norp"
NO_DOT_INSIDE = "no-dot-inside"
BEFORE = "before-to"
LETTER = "letter"
DROPPED = "apostrophe"
FULL = "full-form"
FOLDED = "folded"

DOT_KINDS = frozenset(
    {DOT_ENTITY, DOT_TITLE, NO_DOT_NNP, NO_DOT_MID, NO_DOT_NORP, NO_DOT_INSIDE}
)

# The one flag of a row.
WIDE = "wide"

# The signals of a disagreement. TRF and PARSE are the two signals of the check of doubtful words, and a word the tag decided that has either is a doubtful word.
TRF = "trf"
PARSE = "parse"
TRF_ENTITY = "trf-entity"
SIGNALS = frozenset({TRF, PARSE})

# The number of words of the run shown on each side of the word in the excerpt column.
EXCERPT_WORDS = 6

# The statuses of a piece written in Quikscript.
QUIKSCRIPT = frozenset({Status.MATCHED, Status.AMBIGUOUS, Status.CONSTRUCTED})

WORD_KEYED = frozenset(
    {
        Kind.PRONUNCIATION,
        Kind.ALIAS,
        Kind.SPELLING,
        Kind.CLITIC,
        Kind.NAME,
        Kind.TITLE,
    }
)
CONTEXTUAL = frozenset({Kind.RESPELLING, Kind.READING})
# The kinds of rule that spell a word the lexicon lacks.
WORD_KINDS = frozenset({Kind.PRONUNCIATION, Kind.ALIAS, Kind.SPELLING, Kind.CLITIC})
# The kinds of rule that apply inside a phrase, or everywhere with an empty one. An initials row is neither these nor word-keyed: it applies only before its name.
PHRASED = frozenset({Kind.RESPELLING, Kind.READING, Kind.DOT})
PROPER_TAGS = frozenset({"NNP", "NNPS"})
NATIONALITY_LABELS = frozenset({"NORP", "LANGUAGE"})


@dataclass(frozen=True)
class Decision:
    """One row of a decisions file.

    - `line`: the line of the upstream file the word is on.
    - `word`: the word as written in the input.
    - `excerpt`: up to `EXCERPT_WORDS` words of the word's run on each side of it, with the word in square brackets.
    - `kind`: what decided: `TAG`, the name of a fix-up file's kind of rule, or one of the other kinds above.
    - `chosen`: what was written: for a spelling its IPA, its letter names and the C5 tags of its rows, and for a namer dot `dot` or `no dot`.
    - `alternatives`: what else could have been written, in the same form, joined with ` | `.
    - `evidence`: what the decision rests on, joined with `; `: the Penn tag, the named entity, and the rules' files and lines.
    - `flags`: `WIDE`, or nothing.
    """

    line: int
    word: str
    excerpt: str
    kind: str
    chosen: str
    alternatives: str
    evidence: str
    flags: tuple[str, ...] = ()

    def row(self) -> str:
        """The row as the file writes it, without the line ending."""
        fields = (
            str(self.line),
            self.word,
            self.excerpt,
            self.kind,
            self.chosen,
            self.alternatives,
            self.evidence,
            ",".join(self.flags),
        )
        return "\t".join(" ".join(field.split()) for field in fields)


@dataclass(frozen=True)
class Disagreement:
    """One decision that a second reading of the text would make another way (docs/books.md#doubtful-words). It is reported by the build and is not part of a decisions file.

    - `line`, `word`, `excerpt`, `kind` and `chosen`: as the decision's row has them.
    - `evidence`: the row's evidence, then what each disagreeing reading says, joined with `; `.
    - `signals`: the readings that disagree, in the order `TRF`, `PARSE`, `TRF_ENTITY`.
    """

    line: int
    word: str
    excerpt: str
    kind: str
    chosen: str
    evidence: str
    signals: tuple[str, ...]

    @property
    def doubtful(self) -> bool:
        """True for a word the tag decided that a signal of the check of doubtful words flags, which fails the build. A respelling or a reading that decides the word gives its row another kind, so it is not doubtful."""
        return self.kind == TAG and not SIGNALS.isdisjoint(self.signals)


class Decided(NamedTuple):
    """What `decide()` returns for one converted file: the rows of its decisions file, and the disagreements of the second readings, which are empty without them. Both are in the order of the file."""

    decisions: list[Decision]
    disagreements: list[Disagreement]


def table(decisions: Sequence[Decision]) -> str:
    """The text of a decisions file: the header and one line for each decision, each ending in a line feed."""
    lines = ["\t".join(HEADER), *(decision.row() for decision in decisions)]
    return "".join(line + "\n" for line in lines)


def letter_names(spelling: str) -> str:
    """A Quikscript spelling as ·-prefixed letter names, which a diff can show. Any other character is copied."""
    return "".join("·" + NAME_OF[ord(c)] if ord(c) in NAME_OF else c for c in spelling)


def excerpt(run: Run, index: int) -> str:
    """The piece `index` of `run` in square brackets, with up to `EXCERPT_WORDS` words of the run on each side, as the input writes them."""
    parts = [
        piece.text + token.whitespace_
        for piece, token in zip(run.pieces, run.doc, strict=True)
    ]
    before = "".join(parts[:index])
    after = run.doc[index].whitespace_ + "".join(parts[index + 1 :])
    left = before.split()[-EXCERPT_WORDS:]
    right = after.split()[:EXCERPT_WORDS]
    word = " ".join(run.pieces[index].text.split())
    return (
        " ".join(left)
        + (" " if left and before[-1:].isspace() else "")
        + f"[{word}]"
        + (" " if right and after[:1].isspace() else "")
        + " ".join(right)
    )


def sentence_initial(pieces: Sequence[Piece], index: int) -> bool:
    """Whether the piece `index` is the first word of its run, or follows a period, exclamation mark, question mark, ellipsis or opening quotation mark, with only quotation marks, brackets, dashes and spaces between. A word directly after a closing quotation mark is first too when the quotation ended with one of those marks or a dash."""
    j = index - 1
    while j >= 0:
        text = pieces[j].text.strip()
        if not text:
            j -= 1
            continue
        if text in {"“", "‘"}:
            return True
        if text in {"”", "’"} and j + 1 < index:
            k = j - 1
            while k >= 0 and not pieces[k].text.strip():
                k -= 1
            if k >= 0 and pieces[k].text.strip()[-1] in "—–.!?…":
                return True
        if text in {"”", "’", ")", "]", "(", "[", "—", "–"}:
            j -= 1
            continue
        if any(c.isalnum() for c in text):
            return False
        return text[-1] in ".!?…"
    return True


class _File:
    """What the rows of one file are written from: the transliterator, the file's fix-ups and options, and the words its fix-ups make names."""

    def __init__(
        self,
        transliterator: Transliterator,
        fixups: CompiledFixups,
        options: Options,
        wide: Callable[[Rule], bool],
    ) -> None:
        self.transliterator = transliterator
        self.fixups = fixups
        self.options = options
        self.wide_tier = wide
        rules = fixups.fixups.rules
        self.names = {r.word for r in rules if r.kind is Kind.NAME} | {
            r.word
            for r in rules
            if r.kind is Kind.PRONUNCIATION and r.fields["pos"] == PROPER_NOUN
        }

    def spellings(self, key: str) -> tuple[str, ...]:
        """The distinct spellings of the word's rows under the file's options, in row order."""
        rows = self.transliterator.rows(key, self.fixups) or []
        found = [
            spelling
            for row in rows
            for spelling in self.transliterator.row_spelling(row, self.options).split(
                JOIN
            )
        ]
        return tuple(dict.fromkeys(found))

    def tagged(self, key: str, tags: Collection[str]) -> tuple[str, ...]:
        """The distinct spellings of the word's rows with one of the Penn tags `tags`. The fallback row has none of them."""
        rows = self.transliterator.rows(key, self.fixups) or []
        found = [
            spelling
            for row in rows
            if row["tag"] in tags
            for spelling in self.transliterator.row_spelling(row, self.options).split(
                JOIN
            )
        ]
        return tuple(dict.fromkeys(found))

    def selected(self, key: str, tag: str) -> tuple[tuple[str, ...], str]:
        """The spellings of the row the Penn tag `tag` selects for the word, and the tag of that row, which is `FALLBACK` for the fallback row."""
        rows = self.transliterator.rows(key, self.fixups)
        assert rows is not None
        row, match = self.transliterator.row_for(rows, tag)
        spelling = self.transliterator.row_spelling(row, self.options)
        return tuple(spelling.split(JOIN)), match

    def alone(self, key: str, tag: str) -> str | None:
        """The one spelling the tag selects for a word that has several, or None when the word has one spelling, or the tag selects the fallback row or a row with several spellings."""
        if len(self.spellings(key)) < 2:
            return None
        spellings, match = self.selected(key, tag)
        return spellings[0] if match != FALLBACK and len(spellings) == 1 else None

    def described(self, key: str, spelling: str) -> str:
        """A spelling of the word `key` as the chosen and alternatives columns write it: the IPA of the rows that spell it so, its letter names, and those rows' C5 tags in parentheses. A spelling that no row has is its letter names alone."""
        names = letter_names(spelling)
        found = self.transliterator.pronunciations(
            key, spelling, self.options, self.fixups
        )
        if not found:
            return (
                BEFORE_TO_IPA[key] + " " + names if _before_to(key, spelling) else names
            )
        ipa = ", ".join(dict.fromkeys(p.ipa for p in found))
        pos = ", ".join(dict.fromkeys(p.pos for p in found))
        return f"{ipa} {names} ({pos})"

    def wide(self, rule: Rule) -> bool:
        """Whether `rule` is of the collection or book tier and has no phrase: a row of a word-keyed file, or a respelling, reading or dots row with an empty phrase."""
        return self.wide_tier(rule) and (
            rule.kind in WORD_KEYED or (rule.kind in PHRASED and not rule.phrase)
        )


def _before_to(key: str, spelling: str) -> bool:
    return BEFORE_TO.get(key) == spelling


def _plain(spelling: str) -> str:
    return spelling.replace(APOSTROPHE, "")


def _key(token: Token) -> str:
    return token.lower_.replace(APOSTROPHE, "'")


def folded_from(
    transliterator: Transliterator,
    fixups: CompiledFixups,
    piece: Piece,
    token: Token,
) -> str | None:
    """The folded key that the matched piece `piece`, written from `token`, was looked up by, or None when it was not looked up through accent folding (docs/latin2qs.md#accent-folding).

    The converter folds a key only when neither the lexicon nor a word fix-up spells it as written, and a respelling or a reading decides a word before any lookup.
    """
    own = _key(token)
    folded = fold_accents(own)
    if (
        folded == own
        or piece.status is not Status.MATCHED
        or any(rule.kind in CONTEXTUAL for rule in piece.fixups)
        or transliterator.rows(own, fixups) is not None
    ):
        return None
    return folded


def _locations(rules: Sequence[Rule]) -> str:
    return ", ".join(rule.location for rule in sorted(rules, key=_order))


def _order(rule: Rule) -> tuple[str, int]:
    return (rule.source, rule.line)


def _entity_text(entity: Span) -> str:
    return f"entity {entity.label_} “{entity.text}”"


def _with_entities(
    transliterator: Transliterator,
    fixups: CompiledFixups,
    doc: Doc,
    entities: Sequence[Span],
) -> Doc:
    """A copy of `doc` with the named entities `entities` of another Doc of the same text in place of its own, adjusted as the converter adjusts its own."""
    copy = doc.copy()
    spans = [
        span
        for entity in entities
        if (
            span := copy.char_span(
                entity.start_char,
                entity.end_char,
                label=entity.label_,
                alignment_mode="expand",
            )
        )
        is not None
    ]
    copy.set_ents(filter_spans(spans), default="outside")
    return transliterator.adjusted(copy, fixups)


def decide(
    transliterator: Transliterator,
    fixups: CompiledFixups,
    result: Transliteration,
    lines: Callable[[int], int],
    options: Options,
    wide: Callable[[Rule], bool],
    second: SecondOpinion | None = None,
) -> Decided:
    """The decisions of one converted file, in the order of the file: `result` is the file as `transliterator` converted it with `fixups` and `options`, `lines` maps a line of the converted text to the line of the upstream file, and `wide` says whether a rule is of the collection or book tier.

    The rows are the same with and without `second`. With it, the result also has each decision that a second reading would make another way, as a `Disagreement`. Without it there is none, and no word is doubtful.
    """
    file = _File(transliterator, fixups, options, wide)
    runs = [run for run in result.runs if run.pieces]
    readings: Sequence[Reading | None] = [None] * len(runs)
    if second is not None:
        readings = second.read([run.analysis for run in runs])
    found = Decided([], [])
    for run, reading in zip(runs, readings, strict=True):
        _run_decisions(file, run, reading, lines, found)
    return found


def _run_decisions(
    file: _File,
    run: Run,
    reading: Reading | None,
    lines: Callable[[int], int],
    found: Decided,
) -> None:
    transliterator, fixups, options = file.transliterator, file.fixups, file.options
    doc = run.doc
    pieces = run.pieces
    kept = frozenset(i for i, p in enumerate(pieces) if p.status is Status.KEPT)

    def written(changed: Doc) -> list[Piece]:
        return transliterator.pieces(changed, options, fixups, kept=kept)

    # The run written again from a copy of its Doc, and from copies whose entities are changed. A dot that the copy without entities lacks rests on the entity recognizer alone.
    same = written(doc.copy())
    bare_doc = doc.copy()
    bare_doc.set_ents([], default="outside")
    bare = written(bare_doc)
    other = (
        written(_with_entities(transliterator, fixups, doc, reading.transformer.ents))
        if reading is not None
        else None
    )
    facts = _Run(
        run,
        reading,
        same,
        bare,
        other,
        {token.i: entity for entity in doc.ents for token in entity},
    )
    for i, piece in enumerate(pieces):
        if piece.status in QUIKSCRIPT:
            _piece_decisions(file, facts, i, lines(piece.line), found)


class _Run(NamedTuple):
    """One run, and what its rows are read from besides its pieces: its second readings, or None; its pieces written again from a copy of its Doc (`same`), from a copy without named entities (`bare`), and from a copy with the transformer model's entities (`other`, or None); and the named entity of each of its tokens that is in one, by index."""

    run: Run
    reading: Reading | None
    same: list[Piece]
    bare: list[Piece]
    other: list[Piece] | None
    entity_of: Mapping[int, Span]


def _piece_decisions(file: _File, facts: _Run, i: int, line: int, out: Decided) -> None:
    """Add to `out` the rows of the piece `i` of a run, which is written in Quikscript and is on the upstream line `line`, and the disagreements of the second readings about them."""
    transliterator, options = file.transliterator, file.options
    run, reading, same, bare, other, entity_of = facts
    pieces = run.pieces
    piece, token = pieces[i], run.doc[i]
    found = out.decisions
    word = piece.text
    shown = excerpt(run, i)
    own = _key(token)
    contextual = sorted((r for r in piece.fixups if r.kind in CONTEXTUAL), key=_order)
    transformer = at(reading.transformer, token) if reading is not None else None
    parsed = at(reading.parsed, token) if reading is not None else None

    def add(
        kind: str,
        chosen: str,
        alternatives: Sequence[str],
        evidence: Sequence[str],
        flags: Collection[str] = (),
    ) -> None:
        found.append(
            Decision(
                line,
                word,
                shown,
                kind,
                chosen,
                " | ".join(alternatives),
                "; ".join(evidence),
                tuple(flag for flag in (WIDE,) if flag in flags),
            )
        )

    def differ(
        kind: str, chosen: str, evidence: Sequence[str], readings: Collection[str]
    ) -> None:
        """Record that the second readings named by `readings` would make this decision another way."""
        if readings:
            out.disagreements.append(
                Disagreement(
                    line,
                    word,
                    shown,
                    kind,
                    chosen,
                    "; ".join(evidence),
                    tuple(s for s in (TRF, PARSE, TRF_ENTITY) if s in readings),
                )
            )

    def signals(key: str, alone: str) -> tuple[list[str], set[str]]:
        """The evidence and the flags of the two signals, for a word whose tag alone selects the spelling `alone`."""
        evidence: list[str] = []
        flags: set[str] = set()
        if transformer is not None and transformer.tag_ != piece.tag:
            spellings, match = file.selected(key, transformer.tag_)
            if spellings != (alone,):
                flags.add(TRF)
                writes = (
                    f"writes {letter_names(spellings[0])}"
                    if match != FALLBACK and len(spellings) == 1
                    else "selects no one spelling"
                )
                evidence.append(f"trf tag {transformer.tag_} {writes}")
        if parsed is not None:
            spelling, why = implied(parsed, key, lambda tags: file.tagged(key, tags))
            if spelling and spelling != alone:
                flags.add(PARSE)
                evidence.append(f"parse {why} writes {letter_names(spelling)}")
        return evidence, flags

    def tag_evidence(key: str) -> str:
        match = file.selected(key, piece.tag)[1]
        return (
            f"tag {piece.tag}"
            if match == piece.tag
            else f"tag {piece.tag} (read as {match})"
        )

    # --- a word with several spellings --------------------------------
    if contextual:
        every = file.spellings(own)
        alone = file.alone(own, piece.tag)
        evidence = [_locations(contextual)]
        flags: set[str] = set()
        if any(file.wide(rule) for rule in contextual):
            flags.add(WIDE)
        more: list[str] = []
        flagged: set[str] = set()
        if alone is not None and contextual[0].kind is Kind.RESPELLING:
            evidence.append(f"{tag_evidence(own)} alone writes {letter_names(alone)}")
            more, flagged = signals(own, alone)
        chosen = file.described(piece.key, piece.spelling)
        add(
            contextual[0].kind.value,
            chosen,
            [
                file.described(own, s)
                for s in every
                if _plain(s) != _plain(piece.spelling)
            ],
            evidence,
            flags,
        )
        differ(contextual[0].kind.value, chosen, [*evidence, *more], flagged)
    elif piece.status is Status.MATCHED:
        alone = file.alone(piece.key, piece.tag)
        letter = transliterator.letter_spellings.get(piece.key)
        others = [
            s for s in file.spellings(piece.key) if _plain(s) != _plain(piece.spelling)
        ]
        if (
            alone is not None
            and _plain(alone) == _plain(piece.spelling)
            # A word of one letter whose only other spelling is the letter's name, which is the article a, is left out.
            and not (letter is not None and set(others) <= {letter})
        ):
            more, flagged = signals(piece.key, alone)
            chosen = file.described(piece.key, piece.spelling)
            add(
                TAG,
                chosen,
                [file.described(piece.key, s) for s in others],
                [tag_evidence(piece.key)],
            )
            differ(TAG, chosen, [tag_evidence(piece.key), *more], flagged)

    # --- a word looked up by its folded key -----------------------------
    folded = folded_from(transliterator, file.fixups, piece, token)
    if folded is not None:
        spelled = [r for r in piece.fixups if r.kind in WORD_KINDS]
        add(
            FOLDED,
            file.described(piece.key, piece.spelling),
            [],
            [
                f"“{own}” looked up as “{folded}”",
                _locations(spelled) if spelled else "the lexicon",
            ],
        )

    # --- rules of the collection and book tiers with no phrase --------
    by_kind: dict[Kind, list[Rule]] = {}
    for rule in piece.fixups:
        if rule.kind not in CONTEXTUAL and file.wide(rule):
            by_kind.setdefault(rule.kind, []).append(rule)
    for kind in Kind:
        rules = by_kind.get(kind)
        if not rules:
            continue
        if kind in {Kind.NAME, Kind.TITLE, Kind.DOT}:
            chosen, alternatives = (
                ("dot", ["no dot"]) if piece.dot else ("no dot", ["dot"])
            )
        else:
            chosen = file.described(piece.key, piece.spelling)
            alternatives = []
        add(kind.value, chosen, alternatives, [_locations(rules)], {WIDE})

    # --- namer dots that rest on spaCy alone --------------------------
    entity = entity_of.get(i)
    # A `rules` row gives the word back to the namer-dot rules, so it is not a row that sets the dot.
    dot_row = any(
        r.kind is Kind.DOT and r.fields["dot"] != "rules" for r in piece.fixups
    )
    capitalized = piece.text[:1].isupper()
    initial = sentence_initial(pieces, i)
    is_name = piece.key in file.names or (
        piece.key.endswith("s") and piece.key[:-1] in file.names
    )
    dot_kind = ""
    dot_evidence = [f"tag {piece.tag}"]
    if entity is not None:
        dot_evidence.insert(0, _entity_text(entity))
    if piece.dot and not dot_row:
        # The word after the title that the piece is the first word of. The converter looks a word that a reading writes up by its headword, so such a word is left out.
        title = (
            transliterator.title(token, file.fixups)
            if not any(r.kind is Kind.READING for r in piece.fixups)
            else None
        )
        named = (
            neighbor(title[1], 1)
            if title is not None and title[0].i == token.i
            else None
        )
        if same[i].dot and not bare[i].dot:
            dot_kind = DOT_ENTITY
            if piece.key in transliterator.common_words:
                dot_evidence.append("also a common word")
        elif (
            title is not None
            and named is not None
            and len(piece.text) > 1
            and named.tag_ in PROPER_TAGS
            and _key(named) not in file.names
            and named.ent_type_ not in NAMER_DOT_ENTS
        ):
            dot_kind = DOT_TITLE
            whole = run.doc[title[0].i : title[1].i + 1].text
            dot_evidence.append(
                f"a title before “{named.text}”, tagged {named.tag_}"
                if title[0].i == title[1].i
                else f"the title “{whole}” before “{named.text}”, tagged {named.tag_}"
            )
    elif (
        not piece.dot
        and capitalized
        and not dot_row
        and not is_name
        and len(piece.text) > 1
    ):
        if token.ent_type_ not in NAMER_DOT_ENTS:
            if entity is not None and entity.label_ in NATIONALITY_LABELS:
                dot_kind = NO_DOT_NORP
            elif piece.tag in PROPER_TAGS:
                dot_kind = NO_DOT_NNP
            elif not initial and not own.startswith("i'"):
                dot_kind = NO_DOT_MID
        elif (
            entity is not None
            and not transliterator.starts_entity(token)
            and any(
                not t.text[:1].isupper() and t.text != "-" for t in entity if t.i < i
            )
        ):
            dot_kind = NO_DOT_INSIDE
    if dot_kind:
        if initial:
            dot_evidence.append("first in its sentence")
        chosen, alternatives = ("dot", ["no dot"]) if piece.dot else ("no dot", ["dot"])
        add(dot_kind, chosen, alternatives, dot_evidence)
        if other is not None and other[i].dot != same[i].dot:
            assert reading is not None
            theirs = [
                e
                for e in reading.transformer.ents
                if e.start_char < token.idx + len(token.text) and token.idx < e.end_char
            ]
            said = "trf " + _entity_text(theirs[0]) if theirs else "trf no entity"
            differ(dot_kind, chosen, [*dot_evidence, said], {TRF_ENTITY})

    # --- other decisions that rest on a tag or an entity ---------------
    decided = transliterator.before_to(token)
    if decided is not None and not contextual and piece.status is Status.MATCHED:
        form = BEFORE_TO[own]
        usual = file.selected(own, piece.tag)[0][0]
        evidence = [decided.reason]
        if piece.spelling == form and usual != form:
            add(
                BEFORE,
                file.described(own, form),
                [file.described(own, usual)],
                evidence,
            )
        elif piece.spelling == usual and usual != form:
            add(
                BEFORE,
                file.described(own, usual),
                [file.described(own, form)],
                evidence,
            )
    if (
        len(piece.text) == 1
        and own in LETTER_WORDS
        and own in transliterator.letter_spellings
        and piece.tag != LETTER_WORDS[own]
        and not piece.fixups
        and piece.status is Status.MATCHED
    ):
        as_word = file.selected(own, LETTER_WORDS[own])[0][0]
        evidence = [f"tag {piece.tag}"]
        chosen = "the letter " + file.described(own, piece.spelling)
        add(LETTER, chosen, ["the word " + file.described(own, as_word)], evidence)
        if transformer is not None and transformer.tag_ == LETTER_WORDS[own]:
            said = f"trf tag {transformer.tag_} writes {letter_names(as_word)}"
            differ(LETTER, chosen, [*evidence, said], {TRF})
    if piece.spelling == "" and own == "'":
        add(DROPPED, "nothing", [piece.text], [f"tag {piece.tag}"])
    sign = transliterator.contraction_words.get((own, ""))
    if (
        options.contractions
        and sign is not None
        and not contextual
        and piece.status is Status.MATCHED
        and piece.spelling != sign
        and (token.ent_type_ in NAMER_DOT_ENTS or piece.tag in PROPER_TAGS)
    ):
        evidence = [f"tag {piece.tag}"]
        if entity is not None:
            evidence.insert(0, _entity_text(entity))
        add(
            FULL,
            file.described(piece.key, piece.spelling),
            [letter_names(sign)],
            evidence,
        )
